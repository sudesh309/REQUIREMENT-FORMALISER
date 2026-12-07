// State machines on a component, the way a user does it: right-click the component on the
// canvas -> "State machines…", add a machine, states and a transition with the inspector's
// forms (drop-downs for source and target), see them listed, delete a transition, then
// simulate the architecture and see the component's machine running.
export default async function ({ page, api, fresh, waitReady, expect, errors }) {
  await fresh("SmEditor");
  const root = await api("POST", "/api/arch/architecture", { name: "Plant" });
  await api("POST", "/api/arch/component", { composition: root.id, name: "Pump", layout: { x: 80, y: 80 } });
  await waitReady();
  await page.waitForSelector('.arch-block[data-name="Pump"]');

  const b = await page.locator('.arch-block[data-name="Pump"] .arch-body').boundingBox();
  await page.mouse.click(b.x + 14, b.y + b.height - 12, { button: "right" });
  await page.waitForSelector('.arch-menu [data-menu-cmd="state-machines"]');
  await page.click('.arch-menu [data-menu-cmd="state-machines"]');

  const sec = '#inspector-sections [data-section="state-machines"]';
  await page.waitForSelector(`${sec} [data-smx-add-machine]`);
  await page.fill(`${sec} [data-smx-add-machine] [name="name"]`, "Modes");
  await page.click(`${sec} [data-smx-add-machine] button`);
  await page.waitForSelector(`${sec} .smx-card .smx-head b:text-is("Modes")`);

  for (const name of ["Idle", "Running"]) {
    await page.fill(`${sec} [data-smx-add-state] [name="name"]`, name);
    await page.click(`${sec} [data-smx-add-state] button`);
    await page.waitForSelector(`${sec} .smx-row .nm:text-is("${name}")`);
  }
  expect(await page.locator(`${sec} .smx-tag.init`).count() === 1, "the first state is the initial one");

  await page.selectOption(`${sec} [data-smx-add-transition] [name="source"]`, "Idle");
  await page.selectOption(`${sec} [data-smx-add-transition] [name="target"]`, "Running");
  await page.fill(`${sec} [data-smx-add-transition] [name="trigger"]`, "start");
  await page.click(`${sec} [data-smx-add-transition] button`);
  await page.waitForSelector(`${sec} .smx-row .nm:text-is("Idle → Running")`);
  await page.fill(`${sec} [data-smx-add-transition] [name="trigger"]`, "after 5 [s]");
  await page.selectOption(`${sec} [data-smx-add-transition] [name="source"]`, "Running");
  await page.selectOption(`${sec} [data-smx-add-transition] [name="target"]`, "Idle");
  await page.click(`${sec} [data-smx-add-transition] button`);
  await page.waitForSelector(`${sec} .smx-row .nm:text-is("Running → Idle")`);

  // A duplicate state name is refused inside the section.
  await page.fill(`${sec} [data-smx-add-state] [name="name"]`, "Idle");
  await page.click(`${sec} [data-smx-add-state] button`);
  await page.waitForFunction((s) => document.querySelector(`${s} [data-smx-err]`)?.textContent.includes("already has a state"), sec);
  errors.length = 0;          // the refused request's 400 is expected

  // Delete a transition (with confirmation).
  await page.click(`${sec} .smx-row:has(.nm:text-is("Running → Idle")) .x`);
  await page.click("[data-modal-submit]");
  await page.waitForFunction((s) => ![...document.querySelectorAll(`${s} .smx-row .nm`)].some((n) => n.textContent === "Running → Idle"), sec);
  expect(await page.locator(`${sec} .smx-row .nm:text-is("Idle → Running")`).count() === 1, "the other transition stays");

  // Simulate: the architecture runs the component's machine.
  await page.click(`${sec} [data-smx-simulate]`);
  await page.waitForFunction(() => [...document.querySelectorAll("#tab-simulation [data-sim-root] option")].some((o) => o.textContent.startsWith("Plant")));
  await page.selectOption("#tab-simulation [data-sim-root]", { label: "Plant" });
  await page.click("#tab-simulation [data-sim-start]");
  await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Idle")');
  await page.fill("#tab-simulation [data-sim-event]", "start");
  await page.selectOption("#tab-simulation [data-sim-to]", "Plant.Pump");
  await page.click("#tab-simulation [data-sim-send]");
  await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Running")');
}
