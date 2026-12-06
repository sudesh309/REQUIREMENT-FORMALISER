// Assistant tab: point it at a scripted fake Ollama server (started here), ask it to build
// and simulate a heater, check the tool cards, the answer, the model tree, the Simulation
// tab and that one undo removes everything the message did.
import http from "node:http";

const SCRIPT = [
  ["I'll build the heater.", [
    ["sysml_create_element", { kind: "PartDefinition", name: "Heater" }],
    ["sysml_create_element", { kind: "AttributeUsage", name: "temp", parent: "Heater", properties: { default_value: 20 } }],
    ["sysml_attach_state_machine", { part: "Heater", name: "Control" }]]],
  ["", [
    ["sysml_add_state", { state_machine: "Heater::Control", name: "Off", is_initial: true }],
    ["sysml_add_state", { state_machine: "Heater::Control", name: "Heating", entry: "temp += 5" }],
    ["sysml_add_transition", { state_machine: "Heater::Control", source: "Off", target: "Heating", trigger: "on" }]]],
  ["", [["sysml_sim_run_scenario", { scenario: { root: "Heater", until: 5, steps: [
    { at: 1, send: "on", to: "" },
    { at: 2, expect: { state: { Heater: "Heating" }, attr: { "Heater.temp": 25 } } }] } }]]],
  ["Built Heater; the scenario passed.", []],
];

function fakeOllama() {
  const script = [...SCRIPT];
  const server = http.createServer((req, res) => {
    let raw = "";
    req.on("data", (c) => { raw += c; });
    req.on("end", () => {
      res.setHeader("Content-Type", "application/json");
      if (req.url === "/api/tags") { res.end(JSON.stringify({ models: [{ name: "fake:7b" }] })); return; }
      const [text, calls] = script.shift() || ["(end)", []];
      const message = { role: "assistant", content: text };
      if (calls.length) message.tool_calls = calls.map(([name, args]) => ({ function: { name, arguments: args } }));
      res.end(JSON.stringify({ message, done: true }));
    });
  });
  return new Promise((resolve) => server.listen(0, "127.0.0.1", () => resolve(server)));
}

export default async function ({ page, api, fresh, waitReady, expect }) {
  const server = await fakeOllama();
  try {
    await fresh("AssistantUi");
    await waitReady();
    // Opened from the Advanced menu.
    await page.click('[data-cmd="advanced-menu"]');
    await page.click('#advanced-menu [data-plugin-button="assistant"]');
    await page.waitForSelector("#tab-assistant .as-empty");

    await page.selectOption("#tab-assistant [data-as-provider]", "ollama");
    await page.fill("#tab-assistant [data-as-url]", `http://127.0.0.1:${server.address().port}`);
    await page.fill("#tab-assistant [data-as-model]", "fake:7b");
    await page.click("#tab-assistant [data-as-save]");
    await page.waitForFunction(() => document.querySelector("#tab-assistant [data-as-status]")?.textContent.includes("1 model"));

    await page.fill("#tab-assistant [data-as-input]", "Build a heater and simulate it.");
    await page.press("#tab-assistant [data-as-input]", "Control+Enter");
    await page.waitForSelector('#tab-assistant .as-answer:has-text("scenario passed")');
    expect(await page.locator("#tab-assistant .as-tool").count() === 7, "seven tool cards");
    expect(await page.locator("#tab-assistant .as-tool .ko").count() === 0, "no failed tool call");
    await page.waitForSelector('#tree .row:has-text("Heater")');

    // The scenario the assistant ran is in the Simulation tab.
    await page.click('.tab[data-tab="simulation"]');
    await page.waitForSelector('#tab-simulation .sim-inst .sim-badge:text-is("Heating")');

    // One undo removes everything the message did.
    const state = await api("GET", "/api/undo/state");
    expect(state.undo_label === "Assistant: Build a heater and simulate it.", `undo label: ${state.undo_label}`);
    await api("POST", "/api/undo");
    const tree = await api("GET", "/api/tree");
    expect(!JSON.stringify(tree).includes("Heater"), "undo removed the heater");
  } finally {
    server.close();
  }
}
