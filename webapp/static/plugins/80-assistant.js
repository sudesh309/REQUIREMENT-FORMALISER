// Assistant tab: a local LLM (Ollama or any OpenAI-compatible server) that builds and
// simulates the open model by calling the studio's tools.
//
// The settings row picks the provider, server URL, model and tool set; the conversation
// shows the user's messages, the assistant's answers and every tool it called (expand a
// card to see arguments and result). Each message is one undo step. Simulations the
// assistant runs appear in the Simulation tab.
//
// Backend: /api/assistant/* (webapp/routes/assistant.py, package sysml_agent).

const STYLE = `
#tab-assistant { background:#f8fafc; }
.as-bar { display:flex; flex-wrap:wrap; align-items:center; gap:.4rem; padding:.35rem .6rem; background:#fff; border-bottom:1px solid #e2e8f0; font-size:.75rem; }
.as-bar select, .as-bar input { border:1px solid #cbd5e1; border-radius:.25rem; padding:.1rem .3rem; font-size:.75rem; background:#fff; }
.as-bar button, .as-foot button { border:1px solid #e2e8f0; background:#fff; color:#334155; border-radius:.25rem; padding:.15rem .55rem; font-size:.75rem; }
.as-bar button:hover, .as-foot button:hover:not([disabled]) { background:#eef2ff; border-color:#c7d2fe; }
.as-status { color:#64748b; }
.as-status.warn { color:#b45309; }
.as-log { flex:1; overflow:auto; padding:.8rem 1rem; display:flex; flex-direction:column; gap:.5rem; }
.as-msg { max-width:52rem; padding:.5rem .7rem; border-radius:.5rem; font-size:.85rem; line-height:1.45; white-space:pre-wrap; }
.as-user { align-self:flex-end; background:#4f46e5; color:#fff; }
.as-answer { align-self:flex-start; background:#fff; border:1px solid #e2e8f0; color:#0f172a; }
.as-thought { align-self:flex-start; color:#64748b; font-size:.78rem; font-style:italic; padding:.1rem .7rem; }
.as-error { align-self:flex-start; background:#fef2f2; border:1px solid #fecaca; color:#991b1b; }
.as-tool { align-self:flex-start; max-width:52rem; font-size:.75rem; border:1px solid #e2e8f0; border-radius:.35rem; background:#fff; }
.as-tool summary { cursor:pointer; padding:.2rem .5rem; display:flex; gap:.4rem; align-items:center; }
.as-tool summary .ok { color:#047857; font-weight:700; } .as-tool summary .ko { color:#b91c1c; font-weight:700; }
.as-tool summary code { color:#334155; }
.as-tool pre { margin:0; padding:.35rem .5rem; border-top:1px solid #f1f5f9; max-height:14rem; overflow:auto; font-size:.7rem; color:#1e293b; }
.as-empty { margin:2rem auto; max-width:40rem; color:#475569; font-size:.85rem; line-height:1.55; }
.as-chips { display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.6rem; }
.as-chip { border:1px solid #c7d2fe; background:#eef2ff; color:#3730a3; border-radius:999px; padding:.15rem .6rem; font-size:.75rem; cursor:pointer; }
.as-foot { display:flex; gap:.5rem; align-items:flex-end; padding:.5rem .8rem; background:#fff; border-top:1px solid #e2e8f0; }
.as-foot textarea { flex:1; border:1px solid #cbd5e1; border-radius:.4rem; padding:.4rem .55rem; font-size:.85rem; min-height:3rem; max-height:10rem; resize:vertical; }
.as-foot .send { background:#4f46e5; color:#fff; border-color:#4f46e5; padding:.35rem .9rem; }
.as-foot .send:hover:not([disabled]) { background:#4338ca; }
.as-foot button[disabled] { opacity:.5; cursor:default; }
`;

const EXAMPLES = [
  "Describe the model that is open: parts, state machines and their states.",
  "Build a TrafficLight part with states Red, Green and Yellow that cycle every 30 s, 25 s and 5 s, then simulate 2 minutes and report the states reached.",
  "Add a Heater part with attribute temp = 20 and a state machine Off/Heating: 'on' starts heating, temp rises by 5 every 10 s, and it switches off when temp >= 30. Verify it with a scenario.",
  "Run a simulation of the selected part for 60 s and tell me which states and transitions were never reached.",
];

export default function install(studio) {
  const esc = studio.escapeHtml;
  const st = { pane: null, config: null, models: [], busy: false, items: [] };
  const $ = (sel) => st.pane.querySelector(sel);

  function setStatus(text, warn = false) {
    const el = $("[data-as-status]");
    el.textContent = text || ""; el.classList.toggle("warn", warn);
  }

  async function loadConfig() {
    try { st.config = await studio.api("GET", "/api/assistant/config"); }
    catch { return; }
    renderBar();
    await loadModels(true);
  }

  async function loadModels(quiet = false) {
    try {
      const data = await studio.api("GET", "/api/assistant/models");
      if (!data.reachable) throw new Error(data.error || "not reachable");
      st.models = data.models;
      setStatus(st.models.length ? `${st.models.length} model(s) on the server` : "The server has no models: pull one first (ollama pull qwen2.5:7b)", !st.models.length);
    } catch (e) {
      st.models = [];
      setStatus(`Model server not reachable: ${e.message.split(":").slice(-1)[0].trim() || e.message}. Start it, or change the URL.`, true);
      if (!quiet) studio.log(`Assistant: ${e.message}`, "warning");
    }
    renderBar();
  }

  async function saveConfig() {
    const body = {
      provider: $("[data-as-provider]").value,
      base_url: $("[data-as-url]").value.trim(),
      model: $("[data-as-model]").value.trim(),
      toolset: $("[data-as-toolset]").value,
    };
    try {
      st.config = await studio.api("POST", "/api/assistant/config", body);
      studio.log(`Assistant: ${st.config.provider} at ${st.config.base_url}, model ${st.config.model || "(none)"}`, "info");
      await loadModels();
    } catch (e) { setStatus(e.message, true); }
  }

  function renderBar() {
    const c = st.config;
    if (!c) return;
    $("[data-as-provider]").innerHTML = c.providers.map((p) =>
      `<option value="${p}" ${p === c.provider ? "selected" : ""}>${p === "ollama" ? "Ollama" : "OpenAI-compatible"}</option>`).join("");
    $("[data-as-url]").value = c.base_url;
    $("[data-as-model]").value = c.model;
    $("#as-models").innerHTML = st.models.map((m) => `<option value="${esc(m)}">`).join("");
    $("[data-as-toolset]").innerHTML = c.toolsets.map((t) =>
      `<option value="${t}" ${t === c.toolset ? "selected" : ""}>${t} tools</option>`).join("");
    $("[data-as-tools]").textContent = `${c.tools.length} tools`;
    $("[data-as-tools]").title = c.tools.join("\n");
  }

  function renderLog() {
    const log = $("[data-as-log]");
    if (!st.items.length) {
      log.innerHTML = `<div class="as-empty">
        <p><b>Build and simulate the model by asking.</b> The assistant runs on a local model server
        (Ollama, LM Studio, llama.cpp, vLLM ...) and uses the studio's own tools on the open project.
        Every message is one undo step.</p>
        <p>With Ollama: <code>ollama pull qwen2.5:7b</code>, then pick the model above. Models with
        tool calling work best (Qwen 2.5/3, Llama 3.1+, Mistral, Granite).</p>
        <div class="as-chips">${EXAMPLES.map((e, i) => `<button class="as-chip" data-as-example="${i}">${esc(e.slice(0, 70))}${e.length > 70 ? "…" : ""}</button>`).join("")}</div></div>`;
      return;
    }
    log.innerHTML = st.items.map((it) => {
      if (it.type === "user") return `<div class="as-msg as-user">${esc(it.text)}</div>`;
      if (it.type === "answer") return `<div class="as-msg as-answer">${esc(it.text || "(no answer)")}</div>`;
      if (it.type === "thought") return `<div class="as-thought">${esc(it.text)}</div>`;
      if (it.type === "error") return `<div class="as-msg as-error">${esc(it.text)}</div>`;
      if (it.type === "pending") return `<div class="as-thought">Working… local models can take a while.</div>`;
      if (it.type === "tool") {
        const args = JSON.stringify(it.arguments);
        const res = JSON.stringify(it.result, null, 2);
        return `<details class="as-tool"><summary><span class="${it.ok ? "ok" : "ko"}">${it.ok ? "✓" : "✗"}</span>
          <code>${esc(it.name)}</code><span class="as-status">${esc(args.length > 90 ? args.slice(0, 90) + "…" : args)}</span></summary>
          <pre>${esc("arguments: " + JSON.stringify(it.arguments, null, 2))}</pre><pre>${esc("result: " + (res.length > 6000 ? res.slice(0, 6000) + "\n…" : res))}</pre></details>`;
      }
      return "";
    }).join("");
    log.scrollTop = log.scrollHeight;
  }

  async function send(text) {
    text = (text ?? $("[data-as-input]").value).trim();
    if (!text || st.busy) return;
    st.busy = true;
    $("[data-as-input]").value = "";
    st.items.push({ type: "user", text }, { type: "pending" });
    renderLog(); renderFoot();
    try {
      const r = await studio.api("POST", "/api/assistant/chat", { message: text });
      st.items.pop();
      st.items.push(...r.events);
      const tools = r.events.filter((e) => e.type === "tool");
      if (tools.length) studio.log(`Assistant used ${tools.length} tool call(s)`, "info");
      if (tools.some((e) => e.name.startsWith("sysml_sim_"))) {
        st.items.push({ type: "thought", text: "The simulation is in the Simulation tab." });
      }
      await studio.refreshTree();
    } catch (e) {
      st.items.pop();
      st.items.push({ type: "error", text: e.message });
    } finally {
      st.busy = false;
      renderLog(); renderFoot();
      $("[data-as-input]").focus();
    }
  }

  async function reset() {
    try { await studio.api("POST", "/api/assistant/reset"); } catch { /* logged */ }
    st.items = [];
    renderLog();
  }

  function renderFoot() {
    $("[data-as-send]").disabled = st.busy;
    $("[data-as-send]").textContent = st.busy ? "Working…" : "Send";
  }

  function mount(pane) {
    st.pane = pane;
    const style = document.createElement("style");
    style.textContent = STYLE;
    document.head.appendChild(style);
    pane.innerHTML = `
      <div class="as-bar" role="toolbar" aria-label="Assistant settings">
        <label>Provider <select data-as-provider aria-label="Provider"></select></label>
        <label>Server <input data-as-url style="width:15rem" aria-label="Server URL"></label>
        <label>Model <input data-as-model list="as-models" style="width:11rem" aria-label="Model" placeholder="e.g. qwen2.5:7b"></label>
        <datalist id="as-models"></datalist>
        <select data-as-toolset aria-label="Tool set"></select>
        <button data-as-save>Apply</button>
        <button data-as-refresh title="Ask the server for its models">Models</button>
        <span class="as-status" data-as-tools></span>
        <span class="as-status" data-as-status role="status"></span>
      </div>
      <div class="as-log" data-as-log aria-live="polite"></div>
      <div class="as-foot">
        <textarea data-as-input placeholder="Ask the assistant to build, change or simulate the model (Ctrl+Enter to send)" aria-label="Message"></textarea>
        <div style="display:flex;flex-direction:column;gap:.3rem">
          <button class="send" data-as-send>Send</button>
          <button data-as-reset title="Forget the conversation (the model is not changed)">New chat</button>
        </div>
      </div>`;
    pane.addEventListener("click", (e) => {
      const t = e.target.closest("button");
      if (!t) return;
      if (t.matches("[data-as-save]")) saveConfig();
      else if (t.matches("[data-as-refresh]")) loadModels();
      else if (t.matches("[data-as-send]")) send();
      else if (t.matches("[data-as-reset]")) reset();
      else if (t.dataset.asExample !== undefined) {
        $("[data-as-input]").value = EXAMPLES[Number(t.dataset.asExample)];
        $("[data-as-input]").focus();
      }
    });
    pane.addEventListener("keydown", (e) => {
      if (e.target.matches("[data-as-input]") && e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault(); send();
      }
    });
    renderLog(); renderFoot();
  }

  studio.registerTab({
    id: "assistant", title: "Assistant", order: 80, mount,
    onShow() { if (!st.config) loadConfig(); },
  });
  // The toolstrip stays one row at common widths, so the entry point is in the Advanced menu
  // (its "show-tab" command opens the tab).
  const menu = document.querySelector("#advanced-menu");
  if (menu) {
    const head = document.createElement("div");
    head.className = "rb-menu-h"; head.textContent = "Assistant";
    const item = document.createElement("button");
    item.type = "button"; item.setAttribute("role", "menuitem");
    item.dataset.cmd = "show-tab"; item.dataset.showTab = "assistant"; item.dataset.pluginButton = "assistant";
    item.textContent = "Build and simulate with a local LLM…";
    menu.append(head, item);
  }
}
