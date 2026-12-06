// Simulation tab: start a heater model, inject an event, run to a time, check the active
// state badge, diagram, watch list, timeline and trace; run a scenario with expectations;
// "Show on canvas" highlights the instance; simulating creates no undo step.
export default async function ({ page, api, fresh, waitReady, expect }) {
  await fresh("SimUi");
  const heater = await api("POST", "/api/element", { kind: "PartDefinition", name: "Heater" });
  await api("POST", "/api/element", { kind: "AttributeUsage", name: "temp", parent: heater.id,
                                      properties: { default_value: 20 } });
  const sm = await api("POST", "/api/sm/attach", { part: heater.id, name: "Control" });
  await api("POST", "/api/sm/state", { state_machine: sm.id, name: "Off", is_initial: true });
  await api("POST", "/api/sm/state", { state_machine: sm.id, name: "Heating", entry: "temp += 5" });
  const tr = (source, target, trigger) => api("POST", "/api/sm/transition",
                                              { state_machine: sm.id, source, target, trigger });
  await tr("Off", "Heating", "on");
  await tr("Heating", "Heating", "after 10");
  await tr("Heating", "Off", "when temp >= 30");
  await waitReady();
  const undoBefore = await api("GET", "/api/undo/state");

  // The Analysis group of the ribbon has a Simulation button; open the tab.
  expect(await page.locator('#ribbon [data-plugin-button="simulation"]').count() === 1, "ribbon button");
  await page.click('.tab[data-tab="simulation"]');
  await page.waitForSelector("#tab-simulation .sim-empty");
  await page.waitForFunction(() => [...document.querySelectorAll("#tab-simulation [data-sim-root] option")]
    .some((o) => o.textContent.startsWith("Heater")));

  // Start: the instance shows its initial state, the diagram highlights it.
  await page.click("#tab-simulation [data-sim-start]");
  await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Off")');
  await page.waitForSelector('#tab-simulation .sim-card svg g[data-state="Off"] rect[stroke="#b45309"]');
  expect(await page.locator("#tab-simulation .sim-card svg g[data-state]").count() === 2, "two states drawn");

  // Inject "on": Heating, temp 25.
  await page.fill("#tab-simulation [data-sim-event]", "on");
  await page.click("#tab-simulation [data-sim-send]");
  await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Heating")');
  await page.waitForFunction(() => document.querySelector("#tab-simulation .sim-kv")?.textContent.includes("25"));

  // Run to t = 30: after 10 s temp reaches 30 and the change trigger switches it Off.
  await page.fill("#tab-simulation [data-sim-until]", "30");
  await page.click("#tab-simulation [data-sim-runto]");
  await page.waitForFunction(() => document.querySelector("#tab-simulation [data-sim-clock]")?.textContent.startsWith("t = 30.000"));
  await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Off")');
  expect(await page.locator("#tab-simulation [data-sim-timeline] rect").count() >= 3, "timeline segments");
  const cov = await page.locator("#tab-simulation .sim-cov").first().textContent();
  expect(cov.includes("states 2/2") && cov.includes("transitions 3/3"), `coverage: ${cov}`);

  // Trace filter.
  await page.selectOption("#tab-simulation [data-sim-kind]", "transition");
  const lines = (await page.locator("#tab-simulation [data-sim-trace]").textContent()).trim().split("\n");
  expect(lines.length === 3 && lines.every((l) => l.includes("transition")), `filtered trace: ${lines}`);

  // Show on canvas emits a highlight of the instance.
  await page.evaluate(() => { window.__hl = null; window.studio.on("highlight", (p) => { window.__hl = p; }); });
  await page.click("#tab-simulation [data-sim-canvas]");
  expect(await page.evaluate((id) => window.__hl?.ids?.[0] === id, heater.id), "highlight emitted");
  await page.click('.tab[data-tab="simulation"]');

  // Scenario with expectations, through the dialog.
  await page.click("#tab-simulation [data-sim-scenario]");
  await page.waitForSelector('#modal-form [name="scenario"]');
  await page.fill('#modal-form [name="scenario"]', JSON.stringify({
    root: "Heater", until: 40, steps: [
      { at: 1, send: "on", to: "" },
      { at: 2, expect: { state: { Heater: "Heating" }, attr: { "Heater.temp": 25 } } },
      { at: 12, expect: { state: { Heater: "Off" } } }] }));
  await page.click("[data-modal-submit]");
  await page.waitForFunction(() => document.querySelector("#tab-simulation [data-sim-msg]")?.textContent === "Scenario passed.");
  expect(await page.locator("#tab-simulation .sim-exp .ok").count() === 3, "three passing expectations");

  // Simulating never changes the model: no undo steps.
  const undoAfter = await api("GET", "/api/undo/state");
  expect(JSON.stringify(undoAfter) === JSON.stringify(undoBefore), "no undo step from simulation");
}
