// Simulation tab (docs/SIMULATION_PLAN.md, step S3).
//
// Runs the behaviour of an architecture on a virtual clock: pick the part to simulate,
// start, then step, play (at a chosen speed) or run to a time. Inject events and set
// attributes while it runs. The left list shows every instance with the state of its
// state machines; the centre draws the selected instance's machines with the active
// state highlighted, and a timeline of states over time for every machine. The right
// panel holds the event injector, the attribute watch list, coverage and scenario
// results; the trace runs along the bottom. "Show on canvas" highlights the instance.
//
// Backend: /api/sim/* (webapp/routes/simulation.py). Simulating never changes the model.

const ACCENT = "#d97706";
const SPEEDS = [["1", "1×"], ["10", "10×"], ["60", "60×"], ["600", "600×"], ["max", "Max"]];
const TICK_MS = 250;
const LS_SPEED = "sim.speed";

const STYLE = `
#tab-simulation { background:#f8fafc; }
.sim-bar { display:flex; flex-wrap:wrap; align-items:center; gap:.35rem; padding:.35rem .6rem; background:#fff; border-bottom:1px solid #e2e8f0; font-size:.75rem; }
.sim-bar .sep { width:1px; height:1.4rem; background:#e2e8f0; margin:0 .2rem; }
.sim-bar select, .sim-bar input { border:1px solid #cbd5e1; border-radius:.25rem; padding:.1rem .3rem; font-size:.75rem; background:#fff; }
.sim-bar button { border:1px solid #e2e8f0; background:#fff; color:#334155; border-radius:.25rem; padding:.15rem .5rem; font-size:.75rem; }
.sim-bar button:hover:not([disabled]) { background:#fef3c7; border-color:#fcd34d; }
.sim-bar button[disabled] { opacity:.4; cursor:default; }
.sim-bar button.primary { background:${ACCENT}; color:#fff; border-color:${ACCENT}; }
.sim-bar button.primary:hover { background:#b45309; }
.sim-clock { font-family:ui-monospace,monospace; font-size:.8rem; color:#0f172a; padding:.1rem .45rem; background:#fffbeb; border:1px solid #fde68a; border-radius:.25rem; }
.sim-msg { color:#64748b; }
.sim-msg.warn { color:#b45309; }
.sim-body { flex:1; display:flex; min-height:0; }
.sim-left { width:15rem; flex:none; background:#fff; border-right:1px solid #e2e8f0; overflow:auto; }
.sim-center { flex:1; min-width:0; display:flex; flex-direction:column; }
.sim-right { width:19rem; flex:none; background:#fff; border-left:1px solid #e2e8f0; overflow:auto; }
.sim-title { font-size:.62rem; text-transform:uppercase; letter-spacing:.07em; color:#64748b; font-weight:600; padding:.4rem .6rem; border-bottom:1px solid #e2e8f0; background:#f8fafc; }
.sim-inst { padding:.3rem .6rem; border-bottom:1px solid #f1f5f9; cursor:pointer; font-size:.78rem; }
.sim-inst:hover { background:#f8fafc; }
.sim-inst.sel { background:#fef3c7; }
.sim-inst:focus-visible { outline:2px solid #2563eb; }
.sim-inst .path { color:#0f172a; font-weight:500; }
.sim-badge { display:inline-block; margin:.1rem .2rem 0 0; padding:0 .35rem; border-radius:999px; font-size:.66rem; background:#ecfdf5; color:#047857; border:1px solid #a7f3d0; }
.sim-badge.done { background:#f1f5f9; color:#475569; border-color:#cbd5e1; }
.sim-diagrams { flex:1; min-height:8rem; overflow:auto; padding:.5rem; display:flex; flex-wrap:wrap; gap:.5rem; align-content:flex-start; }
.sim-card { background:#fff; border:1px solid #e2e8f0; border-radius:.4rem; }
.sim-card h4 { font-size:.72rem; font-weight:600; color:#334155; padding:.3rem .5rem; border-bottom:1px solid #f1f5f9; margin:0; }
.sim-timeline { max-height:9.5rem; flex:none; overflow:auto; background:#fff; border-top:1px solid #e2e8f0; }
.sim-trace { height:11rem; flex:none; display:flex; flex-direction:column; background:#fff; border-top:1px solid #e2e8f0; }
.sim-trace .tbar { display:flex; align-items:center; gap:.4rem; padding:.2rem .5rem; border-bottom:1px solid #f1f5f9; font-size:.7rem; color:#64748b; }
.sim-trace .tbar input, .sim-trace .tbar select { border:1px solid #cbd5e1; border-radius:.25rem; padding:.05rem .3rem; font-size:.7rem; }
.sim-trace pre { flex:1; overflow:auto; margin:0; padding:.25rem .5rem; font-size:.7rem; line-height:1.25; color:#1e293b; }
.sim-trace .k-error { color:#b91c1c; } .sim-trace .k-warning { color:#b45309; }
.sim-trace .k-transition { color:#1d4ed8; } .sim-trace .k-expect { color:#7c3aed; }
.sim-trace .k-discard { color:#94a3b8; }
.sim-sec { padding:.45rem .6rem; border-bottom:1px solid #f1f5f9; font-size:.75rem; }
.sim-sec label { display:block; color:#64748b; font-size:.68rem; margin-top:.25rem; }
.sim-sec input, .sim-sec select, .sim-sec textarea { width:100%; border:1px solid #cbd5e1; border-radius:.25rem; padding:.15rem .35rem; font-size:.75rem; background:#fff; }
.sim-sec textarea { font-family:ui-monospace,monospace; height:3.2rem; }
.sim-sec button { margin-top:.35rem; border:1px solid #e2e8f0; background:#fff; border-radius:.25rem; padding:.15rem .55rem; font-size:.73rem; }
.sim-sec button:hover { background:#fef3c7; }
.sim-kv { display:grid; grid-template-columns:1fr auto; gap:.1rem .5rem; font-size:.74rem; }
.sim-kv .v { font-family:ui-monospace,monospace; color:#0f172a; text-align:right; }
.sim-kv .v.changed { color:${ACCENT}; font-weight:600; }
.sim-cov { font-size:.72rem; margin-bottom:.3rem; }
.sim-bar-meter { height:.35rem; background:#f1f5f9; border-radius:999px; overflow:hidden; margin-top:.1rem; }
.sim-bar-meter > span { display:block; height:100%; background:#10b981; }
.sim-exp { font-size:.72rem; display:flex; gap:.3rem; }
.sim-exp .ok { color:#047857; font-weight:600; } .sim-exp .ko { color:#b91c1c; font-weight:600; }
.sim-empty { margin:3rem auto; max-width:30rem; text-align:center; color:#64748b; font-size:.85rem; line-height:1.5; }
`;

function hashColor(text) {
  let h = 0;
  for (const c of String(text)) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `hsl(${h % 360} 65% 78%)`;
}

export default function install(studio) {
  const esc = studio.escapeHtml;
  const st = {
    pane: null, visible: false, roots: [], rootId: "", status: null, structure: [],
    trace: [], traceNext: 0, playing: false, timer: null, busy: false,
    speed: (() => { try { return localStorage.getItem(LS_SPEED) || "10"; } catch { return "10"; } })(),
    selPath: null, prevAttrs: {}, scenario: null, scenarioResult: null,
    filterText: "", filterKind: "", modelChanged: false,
  };
  const $ = (sel) => st.pane.querySelector(sel);

  // --- backend -------------------------------------------------------------
  async function call(method, path, body) {
    try { return await studio.api(method, path, body); }
    catch (e) { setMsg(e.message, true); return null; }
  }

  function setMsg(text, warn = false) {
    const el = $("[data-sim-msg]");
    if (el) { el.textContent = text || ""; el.classList.toggle("warn", warn); }
  }

  async function loadRoots() {
    const r = await call("GET", "/api/sim/roots");
    if (!r) return;
    st.roots = r.roots;
    if (!st.roots.some((x) => x.id === st.rootId)) st.rootId = r.default || st.roots[0]?.id || "";
    renderBar();
  }

  async function refresh({ structure = false } = {}) {
    const s = await call("GET", "/api/sim/status");
    if (!s || s.running === false) { st.status = null; renderAll(); return; }
    applyStatus(s);
    if (structure || !st.structure.length) {
      const r = await call("GET", "/api/sim/structure");
      st.structure = r?.behaviours || [];
    }
    await fetchTrace();
    renderAll();
  }

  function applyStatus(s) {
    if (st.status) {
      st.prevAttrs = Object.fromEntries(st.status.instances.map((i) => [i.path, i.attributes]));
    }
    st.status = s;
    if (!st.selPath || !s.instances.some((i) => i.path === st.selPath)) {
      st.selPath = (s.instances.find((i) => i.behaviours.length) || s.instances[0])?.path || null;
    }
  }

  async function fetchTrace() {
    for (let guard = 0; guard < 20; guard++) {
      const r = await call("GET", `/api/sim/trace?since=${st.traceNext}&limit=2000`);
      if (!r) return;
      st.trace.push(...r.entries);
      st.traceNext = r.next;
      if (r.next >= r.total) return;
    }
  }

  function resetLocal() {
    stopPlaying();
    st.trace = []; st.traceNext = 0; st.structure = []; st.prevAttrs = {};
    st.scenarioResult = null; st.modelChanged = false;
  }

  async function start() {
    if (!st.rootId) { setMsg("Nothing to simulate: add a part with a state machine first.", true); return; }
    resetLocal();
    const s = await call("POST", "/api/sim/start", { root: st.rootId });
    if (!s) return;
    studio.log(`Simulation started: ${s.instances.length} instances`, "info");
    setMsg("");
    await refresh({ structure: true });
  }

  async function advance(body) {
    if (st.busy) return;
    st.busy = true;
    try {
      const s = await call("POST", "/api/sim/run", body);
      if (!s) { stopPlaying(); return; }
      applyStatus(s);
      await fetchTrace();
      if (s.stopped) { setMsg(`Stopped: ${s.stopped}`, true); stopPlaying(); }
      else if (st.playing && s.next_time === null && st.speed === "max") {
        setMsg("Nothing left to happen."); stopPlaying();
      }
      renderAll();
    } finally { st.busy = false; }
  }

  function step() { return advance({ steps: 1 }); }

  function togglePlay() {
    if (st.playing) { stopPlaying(); renderBar(); return; }
    if (!st.status) return;
    st.playing = true;
    st.timer = setInterval(() => {
      if (!st.visible) return;
      if (st.speed === "max") advance({ steps: 500 });
      else advance({ duration: Number(st.speed) * TICK_MS / 1000 });
    }, TICK_MS);
    renderBar();
  }

  function stopPlaying() {
    st.playing = false;
    if (st.timer) { clearInterval(st.timer); st.timer = null; }
  }

  async function runTo() {
    const v = Number($("[data-sim-until]").value);
    if (!Number.isFinite(v) || v < 0) { setMsg("Run to: enter a time in seconds.", true); return; }
    await advance({ until: v });
  }

  async function send() {
    const event = $("[data-sim-event]").value.trim();
    const to = $("[data-sim-to]").value;
    const delay = Number($("[data-sim-delay]").value || 0);
    let payload = {};
    const raw = $("[data-sim-payload]").value.trim();
    if (raw) {
      try { payload = JSON.parse(raw); } catch { setMsg("Payload must be JSON, e.g. {\"speed\": 0}", true); return; }
    }
    if (!event) { setMsg("Enter an event name.", true); return; }
    const s = await call("POST", "/api/sim/send", { event, to, payload, delay });
    if (!s) return;
    // Deliver it now (and anything it causes at the same time) without advancing the clock.
    await advance({ until: s.time + Math.max(0, delay) });
  }

  async function setAttr() {
    const ref = $("[data-sim-attr]").value;
    const text = $("[data-sim-value]").value.trim();
    if (!ref) return;
    let value = text;
    try { value = JSON.parse(text); } catch { /* keep text */ }
    const s = await call("POST", "/api/sim/set", { values: { [ref]: value } });
    if (!s) return;
    applyStatus(s);
    await fetchTrace();
    renderAll();
  }

  async function stop() {
    resetLocal();
    await call("POST", "/api/sim/stop");
    st.status = null;
    renderAll();
  }

  // --- scenarios ------------------------------------------------------------
  function scenarioTemplate() {
    const root = st.roots.find((r) => r.id === st.rootId);
    return JSON.stringify({
      root: root?.qualified_name || root?.name || "", until: 60,
      steps: [{ at: 1, send: "start", to: st.selPath?.split(".").slice(1).join(".") || "" },
              { at: 10, expect: { state: {} } }],
    }, null, 2);
  }

  async function editScenario() {
    const text = st.scenario || scenarioTemplate();
    const v = await studio.dialog("Simulation scenario",
      `<p class="text-xs text-slate-500">Steps run at their time in seconds:
        <code>send</code> an event <code>to</code> an instance (with an optional <code>payload</code>),
        <code>set</code> attributes, or <code>expect</code> states and attribute values.</p>
       <textarea name="scenario" class="input" style="font-family:ui-monospace,monospace;height:16rem">${esc(text)}</textarea>`,
      { ok: "Run scenario" });
    if (!v) return;
    st.scenario = v.scenario;
    await runScenario();
  }

  function loadScenario() {
    studio.openFile(".json,application/json", (text) => { st.scenario = text; editScenario(); });
  }

  async function runScenario() {
    let spec;
    try { spec = JSON.parse(st.scenario); } catch (e) { setMsg(`Scenario is not valid JSON: ${e.message}`, true); return; }
    resetLocal();
    const r = await call("POST", "/api/sim/scenario", spec);
    if (!r) return;
    st.scenarioResult = r;
    const failed = r.expectations.filter((x) => !x.passed).length;
    studio.log(`Scenario ${r.passed ? "passed" : "failed"}: ${r.expectations.length} expectations, ${failed} failed`,
               r.passed ? "info" : "warning");
    setMsg(r.passed ? "Scenario passed." : `Scenario failed: ${failed} expectation(s).`, !r.passed);
    await refresh({ structure: true });
  }

  // --- rendering -----------------------------------------------------------
  function renderAll() { renderBar(); renderInstances(); renderDiagrams(); renderTimeline(); renderSide(); renderTrace(); }

  function renderBar() {
    const bar = $(".sim-bar");
    if (!bar) return;
    const s = st.status;
    const running = !!s;
    bar.querySelector("[data-sim-root]").innerHTML = st.roots.length
      ? st.roots.map((r) => `<option value="${esc(r.id)}" ${r.id === st.rootId ? "selected" : ""}>${esc(r.name)}${r.machines ? "" : " (no state machine)"}</option>`).join("")
      : `<option value="">No part to simulate</option>`;
    bar.querySelector("[data-sim-start]").textContent = running ? "Restart" : "Start";
    for (const b of bar.querySelectorAll("[data-needs-sim]")) b.disabled = !running;
    const play = bar.querySelector("[data-sim-play]");
    play.textContent = st.playing ? "⏸ Pause" : "▶ Play";
    play.setAttribute("aria-pressed", st.playing ? "true" : "false");
    bar.querySelector("[data-sim-speed]").value = st.speed;
    bar.querySelector("[data-sim-clock]").textContent = running
      ? `t = ${s.time.toFixed(3)} s · ${s.steps} steps${s.next_time !== null ? ` · next ${s.next_time.toFixed(3)} s` : ""}`
      : "not running";
  }

  function renderInstances() {
    const el = $("[data-sim-instances]");
    if (!st.status) { el.innerHTML = ""; return; }
    el.innerHTML = st.status.instances.map((i) => {
      const depth = i.path.split(".").length - 1;
      const badges = i.behaviours.map((b) =>
        `<span class="sim-badge ${b.done ? "done" : ""}" title="${esc(b.name)}">${esc(b.state ?? "—")}</span>`).join("");
      return `<div class="sim-inst ${i.path === st.selPath ? "sel" : ""}" tabindex="0" role="option"
                   aria-selected="${i.path === st.selPath}" data-path="${esc(i.path)}" style="padding-left:${0.6 + depth * 0.8}rem">
        <div class="path">${esc(i.name)}</div>${badges}</div>`;
    }).join("");
  }

  // States left to right; transitions to a later state arc above, to an earlier one below,
  // self-transitions loop over the state. Compact enough to sit above the timeline.
  function machineSvg(m, status) {
    const n = m.states.length;
    if (!n) return `<div class="sim-msg" style="padding:.5rem">No states.</div>`;
    const W = 120, H = 34, GAP = 70, PAD = 28;
    const above = m.transitions.filter((t) => t.source !== t.target).length ? 70 : 40;
    const cy = PAD + above;
    const idx = Object.fromEntries(m.states.map((s, k) => [s.name, k]));
    const cxOf = (k) => PAD + 16 + W / 2 + k * (W + GAP);
    const active = status?.state;
    let lanesUp = 0, lanesDown = 0;
    const edges = m.transitions.map((t) => {
      const a = idx[t.source], b = idx[t.target];
      if (a === undefined || b === undefined) return "";
      const label = esc((t.trigger || "") + (t.guard ? ` [${t.guard}]` : ""));
      if (a === b) {
        const x = cxOf(a), y = cy - H / 2;
        return `<path d="M ${x - 18} ${y} C ${x - 30} ${y - 34}, ${x + 30} ${y - 34}, ${x + 18} ${y}" fill="none" stroke="#94a3b8" marker-end="url(#sim-arrow)"/>
                <text x="${x}" y="${y - 30}" font-size="10" text-anchor="middle" fill="#475569">${label}</text>`;
      }
      const forward = b > a;
      const lane = forward ? ++lanesUp : ++lanesDown;
      const x1 = cxOf(a) + (forward ? 20 : -20), x2 = cxOf(b) + (forward ? -20 : 20);
      const y = forward ? cy - H / 2 : cy + H / 2;
      const lift = (forward ? -1 : 1) * (22 + 14 * Math.min(lane, 4) + 6 * Math.abs(b - a));
      const mx = (x1 + x2) / 2;
      return `<path d="M ${x1} ${y} Q ${mx} ${y + 2 * lift}, ${x2} ${y}" fill="none" stroke="#94a3b8" marker-end="url(#sim-arrow)"/>
              <text x="${mx}" y="${y + lift + (forward ? -2 : 10)}" font-size="10" text-anchor="middle" fill="#475569" paint-order="stroke" stroke="#fff" stroke-width="3">${label}</text>`;
    }).join("");
    const nodes = m.states.map((s, k) => {
      const x = cxOf(k);
      const on = s.name === active;
      const fill = on ? "#fbbf24" : "#fff";
      const stroke = on ? "#b45309" : (s.final ? "#0f172a" : "#64748b");
      return `<g data-state="${esc(s.name)}">
        <rect x="${x - W / 2}" y="${cy - H / 2}" width="${W}" height="${H}" rx="8" fill="${fill}" stroke="${stroke}" stroke-width="${on ? 2.5 : 1.2}"/>
        ${s.final ? `<rect x="${x - W / 2 + 3}" y="${cy - H / 2 + 3}" width="${W - 6}" height="${H - 6}" rx="6" fill="none" stroke="${stroke}"/>` : ""}
        ${s.initial ? `<circle cx="${x - W / 2 - 14}" cy="${cy}" r="5" fill="#0f172a"/><line x1="${x - W / 2 - 9}" y1="${cy}" x2="${x - W / 2}" y2="${cy}" stroke="#0f172a"/>` : ""}
        <text x="${x}" y="${cy + 4}" font-size="12" text-anchor="middle" font-weight="${on ? 700 : 500}" fill="#0f172a">${esc(s.name)}</text></g>`;
    }).join("");
    const w = cxOf(n - 1) + W / 2 + PAD;
    const h = cy + H / 2 + (lanesDown ? 40 + 14 * Math.min(lanesDown, 4) + 6 * n : 12);
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="State machine ${esc(m.name)}${active ? `, in state ${esc(active)}` : ""}">
      <defs><marker id="sim-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#94a3b8"/></marker></defs>
      ${edges}${nodes}</svg>`;
  }

  function renderDiagrams() {
    const el = $("[data-sim-diagrams]");
    if (!st.status) {
      el.innerHTML = `<div class="sim-empty">
        <p><b>Simulate the behaviour of an architecture.</b></p>
        <p>Pick the part to simulate and press <b>Start</b>. Every part instance runs the state machines
        of its definition. Then <b>Step</b>, <b>Play</b> or <b>Run to</b> a time, and inject events on the right.</p>
        <p>Triggers: an event name, <code>after 5 [s]</code>, <code>at 60</code>, <code>when speed &gt; 100</code>.
        Actions: <code>count += 1</code>, <code>send Go(x=1) to other</code>, <code>send Data(v=x) via port</code>.</p></div>`;
      return;
    }
    const inst = st.status.instances.find((i) => i.path === st.selPath);
    const machines = st.structure.filter((m) => m.instance === st.selPath && m.kind === "state_machine");
    if (!machines.length) {
      el.innerHTML = `<div class="sim-empty">${esc(inst?.name || "")} has no state machine. Select an instance with a badge on the left.</div>`;
      return;
    }
    el.innerHTML = machines.map((m) => {
      const status = inst?.behaviours.find((b) => b.element_id === m.element_id);
      return `<div class="sim-card"><h4>${esc(inst.name)} · ${esc(m.name)}${status?.done ? " (finished)" : ""}</h4>${machineSvg(m, status)}</div>`;
    }).join("");
  }

  function renderTimeline() {
    const el = $("[data-sim-timeline]");
    if (!st.status) { el.innerHTML = ""; return; }
    const lanes = new Map();
    for (const e of st.trace) {
      if (e.kind !== "enter" || !e.data?.machine) continue;
      const key = `${e.instance}|${e.data.machine}`;
      if (!lanes.has(key)) lanes.set(key, []);
      lanes.get(key).push([e.time, e.data.state]);
    }
    if (!lanes.size) { el.innerHTML = `<div class="sim-msg" style="padding:.5rem">No state changes yet.</div>`; return; }
    const end = Math.max(st.status.time, 1e-9);
    const L = 170, W = Math.max(500, el.clientWidth - L - 20), rowH = 20;
    const x = (t) => L + (t / end) * W;
    let rows = "", k = 0;
    for (const [key, segs] of lanes) {
      const [inst, machine] = key.split("|");
      const y = 18 + k * rowH;
      rows += `<text x="4" y="${y + 13}" font-size="10" fill="#334155">${esc(inst.split(".").slice(1).join(".") || inst)} · ${esc(machine)}</text>`;
      segs.forEach(([t, state], i) => {
        const t2 = i + 1 < segs.length ? segs[i + 1][0] : end;
        const w = Math.max(1, x(t2) - x(t));
        rows += `<rect x="${x(t)}" y="${y}" width="${w}" height="${rowH - 4}" fill="${hashColor(state)}" stroke="#fff"><title>${esc(state)}: ${t}–${t2} s</title></rect>`;
        if (w > 36) rows += `<text x="${x(t) + 3}" y="${y + 12}" font-size="10" fill="#0f172a">${esc(state)}</text>`;
      });
      k++;
    }
    let ticks = "";
    for (let i = 0; i <= 5; i++) {
      const t = (end * i) / 5;
      ticks += `<text x="${x(t)}" y="11" font-size="9" fill="#94a3b8" text-anchor="middle">${t.toFixed(t < 10 ? 2 : 0)} s</text>`;
    }
    el.innerHTML = `<svg width="${L + W + 10}" height="${22 + k * rowH}" role="img" aria-label="State timeline">${ticks}${rows}</svg>`;
  }

  function renderSide() {
    const el = $("[data-sim-side]");
    const s = st.status;
    if (!s) { el.innerHTML = ""; return; }
    const inst = s.instances.find((i) => i.path === st.selPath);
    const relPath = (p) => p.split(".").slice(1).join(".") || p;
    const prev = st.prevAttrs[st.selPath] || {};
    const attrs = Object.entries(inst?.attributes || {});
    const allAttrRefs = s.instances.flatMap((i) => Object.keys(i.attributes).map((a) => `${relPath(i.path) === i.path ? "" : relPath(i.path) + "."}${a}`));
    const cov = (s.coverage || []).filter((c) => c.kind === "state_machine");
    const keepEvent = $("[data-sim-event]")?.value || "";
    const keepPayload = $("[data-sim-payload]")?.value || "";
    const r = st.scenarioResult;
    el.innerHTML = `
      <div class="sim-title">Inject</div>
      <div class="sim-sec">
        <label>Event</label><input data-sim-event list="sim-events" value="${esc(keepEvent)}" placeholder="e.g. start">
        <datalist id="sim-events">${[...new Set(st.structure.flatMap((m) => (m.transitions || []).map((t) => t.trigger)).filter((t) => t && !/^(after|at|when) /.test(t)).map((t) => t.replace(/^accept\s+/, "").split(/\s/)[0]))].map((t) => `<option value="${esc(t)}">`).join("")}</datalist>
        <label>To instance</label>
        <select data-sim-to>${s.instances.map((i) => `<option value="${esc(i.path)}" ${i.path === st.selPath ? "selected" : ""}>${esc(i.path)}</option>`).join("")}</select>
        <label>Payload (JSON, optional)</label><textarea data-sim-payload placeholder='{"speed": 0}'>${esc(keepPayload)}</textarea>
        <label>Delay (s)</label><input data-sim-delay type="number" min="0" step="any" value="0">
        <button data-sim-send>Send event</button>
      </div>
      <div class="sim-sec">
        <label>Set attribute</label>
        <select data-sim-attr>${allAttrRefs.map((a) => `<option value="${esc(a)}">${esc(a)}</option>`).join("") || "<option value=''>no attributes</option>"}</select>
        <label>Value (JSON or text)</label><input data-sim-value placeholder="true, 42, &quot;Nominal&quot;">
        <button data-sim-set>Set</button>
      </div>
      <div class="sim-title">Watch · ${esc(inst?.name || "")}</div>
      <div class="sim-sec">${attrs.length ? `<div class="sim-kv">${attrs.map(([k, v]) =>
        `<span>${esc(k)}</span><span class="v ${JSON.stringify(prev[k]) !== JSON.stringify(v) && k in prev ? "changed" : ""}">${esc(JSON.stringify(v))}</span>`).join("")}</div>`
        : `<span class="sim-msg">No attributes.</span>`}</div>
      <div class="sim-title">Coverage</div>
      <div class="sim-sec">${cov.map((c) => {
        const pct = c.states_total ? Math.round((100 * c.states_visited) / c.states_total) : 0;
        const tp = c.transitions_total ? Math.round((100 * c.transitions_fired) / c.transitions_total) : 0;
        return `<div class="sim-cov" title="${esc([...c.unvisited_states.map((x) => "not visited: " + x), ...c.unfired_transitions.map((x) => "not fired: " + x)].join("\n"))}">
          <b>${esc(relPath(c.instance))}</b> · ${esc(c.machine)}<br>
          states ${c.states_visited}/${c.states_total}<div class="sim-bar-meter"><span style="width:${pct}%"></span></div>
          transitions ${c.transitions_fired}/${c.transitions_total}<div class="sim-bar-meter"><span style="width:${tp}%"></span></div></div>`;
      }).join("") || `<span class="sim-msg">No state machines.</span>`}</div>
      ${r ? `<div class="sim-title">Scenario · ${r.passed ? "passed" : "failed"}</div>
        <div class="sim-sec">${r.expectations.map((x) => `<div class="sim-exp"><span class="${x.passed ? "ok" : "ko"}">${x.passed ? "PASS" : "FAIL"}</span>
          <span>t=${x.time} ${esc(x.check)} ${esc(x.target)} = ${esc(JSON.stringify(x.expected))}${x.passed ? "" : ` (was ${esc(JSON.stringify(x.actual))}) ${esc(x.message || "")}`}</span></div>`).join("") || "No expectations."}</div>` : ""}`;
  }

  function renderTrace() {
    const el = $("[data-sim-trace]");
    if (!el) return;
    const text = st.filterText.toLowerCase();
    const rows = st.trace.filter((e) => (!st.filterKind || e.kind === st.filterKind)
      && (!text || `${e.instance} ${e.text}`.toLowerCase().includes(text)));
    const shown = rows.slice(-1500);
    const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 4;
    el.innerHTML = shown.map((e) => `<span class="k-${esc(e.kind)}">${e.time.toFixed(3).padStart(10)}  ${esc(e.instance.padEnd(28))} ${esc(e.kind.padEnd(10))} ${esc(e.text)}</span>`).join("\n");
    if (atBottom) el.scrollTop = el.scrollHeight;
    $("[data-sim-trace-count]").textContent = `${rows.length} of ${st.trace.length} entries`;
  }

  function exportTrace() {
    const lines = ["time,instance,kind,text"];
    for (const e of st.trace) lines.push([e.time, e.instance, e.kind, e.text].map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","));
    studio.download("simulation-trace.csv", lines.join("\n") + "\n");
  }

  function showOnCanvas() {
    const inst = st.status?.instances.find((i) => i.path === st.selPath);
    if (!inst) return;
    studio.emit("highlight", { ids: [inst.element_id], color: ACCENT, reason: "simulation" });
    studio.emit("navigate", { id: inst.element_id });
  }

  // --- mount ---------------------------------------------------------------
  function mount(pane) {
    st.pane = pane;
    const style = document.createElement("style");
    style.textContent = STYLE;
    document.head.appendChild(style);
    pane.innerHTML = `
      <div class="sim-bar" role="toolbar" aria-label="Simulation">
        <label>Simulate <select data-sim-root aria-label="Part to simulate"></select></label>
        <button class="primary" data-sim-start>Start</button>
        <button data-sim-stop data-needs-sim title="Discard this run">Stop</button>
        <span class="sep"></span>
        <button data-sim-step data-needs-sim title="Run the next scheduled item">Step</button>
        <button data-sim-play data-needs-sim aria-pressed="false">▶ Play</button>
        <label>Speed <select data-sim-speed aria-label="Speed">${SPEEDS.map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select></label>
        <label>Run to <input data-sim-until type="number" min="0" step="any" style="width:5rem" aria-label="Run to time (s)"> s</label>
        <button data-sim-runto data-needs-sim>Go</button>
        <span class="sim-clock" data-sim-clock aria-live="polite">not running</span>
        <span class="sep"></span>
        <button data-sim-scenario title="Write or paste a scenario and run it">Scenario…</button>
        <button data-sim-load title="Load a scenario file (.json)">Load…</button>
        <button data-sim-export data-needs-sim title="Download the trace as CSV">Trace CSV</button>
        <button data-sim-canvas data-needs-sim title="Highlight the selected instance on the canvas">Show on canvas</button>
        <span class="sim-msg" data-sim-msg role="status"></span>
      </div>
      <div class="sim-body">
        <div class="sim-left"><div class="sim-title">Instances</div><div data-sim-instances role="listbox" aria-label="Instances"></div></div>
        <div class="sim-center">
          <div class="sim-diagrams" data-sim-diagrams></div>
          <div class="sim-timeline" data-sim-timeline></div>
          <div class="sim-trace">
            <div class="tbar"><b>Trace</b>
              <input data-sim-filter placeholder="Filter" aria-label="Filter trace">
              <select data-sim-kind aria-label="Entry kind"><option value="">all kinds</option>${["event", "transition", "enter", "exit", "set", "send", "timer", "action", "discard", "expect", "warning", "error"].map((k) => `<option>${k}</option>`).join("")}</select>
              <span data-sim-trace-count></span></div>
            <pre data-sim-trace tabindex="0" aria-label="Trace"></pre>
          </div>
        </div>
        <div class="sim-right" data-sim-side></div>
      </div>`;
    pane.addEventListener("click", (e) => {
      const t = e.target.closest("button,[data-path]");
      if (!t) return;
      if (t.dataset.path) { st.selPath = t.dataset.path; renderInstances(); renderDiagrams(); renderSide(); return; }
      if (t.matches("[data-sim-start]")) start();
      else if (t.matches("[data-sim-stop]")) stop();
      else if (t.matches("[data-sim-step]")) step();
      else if (t.matches("[data-sim-play]")) togglePlay();
      else if (t.matches("[data-sim-runto]")) runTo();
      else if (t.matches("[data-sim-scenario]")) editScenario();
      else if (t.matches("[data-sim-load]")) loadScenario();
      else if (t.matches("[data-sim-export]")) exportTrace();
      else if (t.matches("[data-sim-canvas]")) showOnCanvas();
      else if (t.matches("[data-sim-send]")) send();
      else if (t.matches("[data-sim-set]")) setAttr();
    });
    pane.addEventListener("keydown", (e) => {
      const item = e.target.closest?.("[data-path]");
      if (item && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); item.click(); }
      if (item && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        (e.key === "ArrowDown" ? item.nextElementSibling : item.previousElementSibling)?.click();
        $(`[data-path="${CSS.escape(st.selPath)}"]`)?.focus();
      }
    });
    pane.addEventListener("change", (e) => {
      if (e.target.matches("[data-sim-root]")) st.rootId = e.target.value;
      if (e.target.matches("[data-sim-speed]")) {
        st.speed = e.target.value;
        try { localStorage.setItem(LS_SPEED, st.speed); } catch { /* private mode */ }
      }
      if (e.target.matches("[data-sim-kind]")) { st.filterKind = e.target.value; renderTrace(); }
    });
    pane.addEventListener("input", (e) => {
      if (e.target.matches("[data-sim-filter]")) { st.filterText = e.target.value; renderTrace(); }
    });
    renderAll();
  }

  studio.registerTab({
    id: "simulation", title: "Simulation", order: 70, mount,
    async onShow() { st.visible = true; await loadRoots(); await refresh(); },
  });
  studio.on("tab-shown", (id) => { st.visible = id === "simulation"; if (!st.visible) { stopPlaying(); renderBar(); } });
  studio.on("model-changed", () => {
    if (st.status && !st.modelChanged) {
      st.modelChanged = true;
      setMsg("The model changed: press Restart to simulate the new version.", true);
    }
    if (st.visible) loadRoots();
  });
  studio.on("project-changed", () => { resetLocal(); st.status = null; st.roots = []; if (st.visible) { loadRoots(); renderAll(); } });
  // Entry point next to the state machine commands of the Advanced menu (the toolstrip
  // stays one row); its "show-tab" command opens the tab.
  const menu = document.querySelector("#advanced-menu");
  if (menu) {
    const head = document.createElement("div");
    head.className = "rb-menu-h"; head.textContent = "Simulation";
    const item = document.createElement("button");
    item.type = "button"; item.setAttribute("role", "menuitem");
    item.dataset.cmd = "show-tab"; item.dataset.showTab = "simulation"; item.dataset.pluginButton = "simulation";
    item.textContent = "Simulate state machines…";
    menu.append(head, item);
  }
}
