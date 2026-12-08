// "State machines" section of the Property Inspector, for parts and components.
//
// Select an architecture, part definition or component (on the canvas or in the tree): the
// section lists its state machines with their states and transitions, and lets you add a
// machine, add states (the first one becomes the initial state) and add transitions with
// drop-downs for source and target, delete states, transitions and machines, open the
// machine as a diagram, or simulate it. A component typed by a definition also shows the
// definition's machines (they run in every instance and are edited on the definition).
// The canvas's context menu ("State machines…") opens this section for a component.
//
// Backend: /api/sm/* (webapp/server.py), sysmlv2.state_machines.

const STYLE = `
.smx-card { border:1px solid #e2e8f0; border-radius:.4rem; margin:.4rem 0; background:#fff; }
.smx-head { display:flex; align-items:center; gap:.35rem; padding:.3rem .5rem; border-bottom:1px solid #f1f5f9; font-size:.8rem; }
.smx-head b { color:#0f172a; }
.smx-head .sp { flex:1; }
.smx-body { padding:.35rem .5rem; font-size:.78rem; }
.smx-row { display:flex; align-items:center; gap:.35rem; padding:.12rem 0; }
.smx-row .nm { font-weight:500; color:#0f172a; }
.smx-row .meta { color:#64748b; font-size:.72rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.smx-row .x { margin-left:auto; color:#94a3b8; border:0; background:none; cursor:pointer; padding:0 .25rem; }
.smx-row .x:hover { color:#dc2626; }
.smx-tag { font-size:.62rem; padding:0 .3rem; border-radius:999px; border:1px solid #cbd5e1; color:#475569; }
.smx-tag.init { border-color:#6ee7b7; color:#047857; background:#ecfdf5; }
.smx-tag.fin { border-color:#94a3b8; background:#f1f5f9; }
.smx-sub { font-size:.65rem; text-transform:uppercase; letter-spacing:.06em; color:#94a3b8; margin:.4rem 0 .15rem; }
.smx-form { display:grid; grid-template-columns:1fr 1fr; gap:.25rem .35rem; margin-top:.3rem; padding:.35rem; background:#f8fafc; border-radius:.3rem; }
.smx-form .full { grid-column:1 / -1; }
.smx-form input, .smx-form select { width:100%; border:1px solid #cbd5e1; border-radius:.25rem; padding:.12rem .3rem; font-size:.75rem; background:#fff; }
.smx-form label.chk { display:flex; align-items:center; gap:.25rem; font-size:.72rem; color:#475569; }
.smx-form label.chk input { width:auto; }
.smx-note { font-size:.74rem; color:#64748b; margin:.2rem 0 .35rem; }
.smx-err { font-size:.74rem; color:#b91c1c; }
`;

const TRIGGER_HINT = "event, after 5 [s], at 60, when x > 1 (empty: completion)";

export default function install(studio) {
  const esc = studio.escapeHtml;
  const style = document.createElement("style");
  style.textContent = STYLE;
  document.head.appendChild(style);

  // The inspector can re-render the section while a request runs (or just after it), so the
  // last error is kept until the next action and every render of the section shows it.
  let lastError = { partId: null, text: "" };

  function showError() {
    const line = document.querySelector('#inspector-sections [data-section="state-machines"] [data-smx-err]');
    if (line) line.textContent = lastError.text;
    return line;
  }

  async function act(box, partId, fn) {
    lastError = { partId, text: "" };
    showError();
    try {
      await fn();
    } catch (e) {
      lastError = { partId, text: e.message };
      showError()?.scrollIntoView({ block: "nearest" });
      return;
    }
    await studio.refreshTree();
    if (box.isConnected) load(box, partId);
  }

  function machineCard(m, readonly) {
    const names = m.states.map((s) => s.name);
    const opts = names.map((n) => `<option>${esc(n)}</option>`).join("");
    const states = m.states.map((s) => `
      <div class="smx-row"><span class="nm">${esc(s.name)}</span>
        ${s.initial ? '<span class="smx-tag init">initial</span>' : ""}${s.final ? '<span class="smx-tag fin">final</span>' : ""}
        <span class="meta" title="${esc([s.entry && `entry: ${s.entry}`, s.do && `do: ${s.do}`, s.exit && `exit: ${s.exit}`].filter(Boolean).join("\n"))}">
          ${esc([s.entry && `entry/ ${s.entry}`, s.do && `do/ ${s.do}`, s.exit && `exit/ ${s.exit}`].filter(Boolean).join(" · "))}</span>
        ${readonly ? "" : `<button type="button" class="x" data-smx-del="${esc(s.id)}" data-what="state ${esc(s.name)} and its transitions" title="Delete state">×</button>`}</div>`).join("")
      || `<div class="smx-note">No states yet${readonly ? "" : ": add the first one (it becomes the initial state)"}.</div>`;
    const transitions = m.transitions.map((t) => `
      <div class="smx-row"><span class="nm">${esc(t.source ?? "?")} → ${esc(t.target ?? "?")}</span>
        <span class="meta">${esc(t.trigger || "(completion)")}${t.guard ? ` [${esc(t.guard)}]` : ""}${t.effect ? ` / ${esc(t.effect)}` : ""}</span>
        ${readonly ? "" : `<button type="button" class="x" data-smx-del="${esc(t.id)}" data-what="this transition" title="Delete transition">×</button>`}</div>`).join("")
      || `<div class="smx-note">No transitions yet.</div>`;
    const forms = readonly ? "" : `
      <form class="smx-form" data-smx-add-state="${esc(m.id)}">
        <input name="name" placeholder="New state name" aria-label="New state name" required>
        <div style="display:flex;gap:.5rem;align-items:center">
          <label class="chk"><input type="checkbox" name="is_initial">initial</label>
          <label class="chk"><input type="checkbox" name="is_final">final</label></div>
        <input name="entry" placeholder="entry action, e.g. count += 1" aria-label="Entry action">
        <input name="exit" placeholder="exit action" aria-label="Exit action">
        <input class="full" name="do" placeholder="do action" aria-label="Do action">
        <button class="btn-action full" type="submit">Add state</button>
      </form>
      ${names.length ? `<form class="smx-form" data-smx-add-transition="${esc(m.id)}">
        <select name="source" aria-label="Source state">${opts}</select>
        <select name="target" aria-label="Target state">${opts}</select>
        <input class="full" name="trigger" placeholder="${TRIGGER_HINT}" aria-label="Trigger">
        <input name="guard" placeholder="guard, e.g. speed == 0" aria-label="Guard">
        <input name="effect" placeholder="effect, e.g. send Go() to other" aria-label="Effect">
        <button class="btn-action full" type="submit">Add transition</button>
      </form>` : ""}`;
    return `<div class="smx-card" data-sm="${esc(m.id)}">
      <div class="smx-head"><b>${esc(m.name)}</b>${m.from ? `<span class="smx-tag">from ${esc(m.from)}</span>` : ""}<span class="sp"></span>
        <button type="button" class="btn-action" data-smx-diagram="${esc(m.id)}" title="Show as a state machine diagram">Diagram</button>
        <button type="button" class="btn-action" data-smx-simulate title="Open the Simulation tab">Simulate</button>
        ${readonly ? `<button type="button" class="btn-action" data-smx-goto="${esc(m.from_id)}" title="Edit it on the definition">Edit on ${esc(m.from)}</button>`
                   : `<button type="button" class="x" data-smx-del="${esc(m.id)}" data-what="state machine ${esc(m.name)}" title="Delete state machine">×</button>`}</div>
      <div class="smx-body"><div class="smx-sub">States</div>${states}<div class="smx-sub">Transitions</div>${transitions}${forms}</div></div>`;
  }

  async function load(box, partId) {
    let d;
    try { d = await studio.api("GET", `/api/sm/of/${encodeURIComponent(partId)}`); }
    catch (e) { box.innerHTML = `<div class="smx-err">${esc(e.message)}</div>`; return; }
    if (!d.can_own) { box.closest(".inspector-section")?.remove(); return; }
    const isComponent = d.part.kind !== "PartDefinition";
    box.innerHTML = `
      <div class="smx-err" data-smx-err role="alert">${lastError.partId === partId ? esc(lastError.text) : ""}</div>
      <div class="smx-note">${isComponent
        ? `Machines here run in this component only${d.inherited.length ? "; its definition's machines run too" : ""}.`
        : "Machines here run in every instance of this part."}</div>
      ${d.machines.map((m) => machineCard(m, false)).join("")}
      ${d.inherited.map((m) => machineCard(m, true)).join("")}
      <form class="smx-form" data-smx-add-machine>
        <input name="name" placeholder="New state machine name" aria-label="New state machine name" value="${d.machines.length ? "" : "Modes"}" required>
        <button class="btn-action" type="submit">Add state machine</button>
      </form>`;

    box.onsubmit = (e) => {
      e.preventDefault();
      const f = e.target;
      const v = Object.fromEntries(new FormData(f).entries());
      if (f.matches("[data-smx-add-machine]")) {
        act(box, partId, () => studio.api("POST", "/api/sm/attach", { part: partId, name: v.name }));
      } else if (f.dataset.smxAddState) {
        act(box, partId, () => studio.api("POST", "/api/sm/state", {
          state_machine: f.dataset.smxAddState, name: v.name, entry: v.entry, do: v.do, exit: v.exit,
          is_initial: v.is_initial === "on", is_final: v.is_final === "on" }));
      } else if (f.dataset.smxAddTransition) {
        act(box, partId, () => studio.api("POST", "/api/sm/transition", {
          state_machine: f.dataset.smxAddTransition, source: v.source, target: v.target,
          trigger: v.trigger, guard: v.guard, effect: v.effect }));
      }
    };
    box.onclick = async (e) => {
      const b = e.target.closest("button");
      if (!b || b.closest("form")) return;            // form buttons submit (handled above)
      if (b.dataset.smxDel) {
        const ok = await studio.dialog("Delete", `<p>Delete ${esc(b.dataset.what)}?</p>`, { ok: "Delete", danger: true });
        if (ok) act(box, partId, () => studio.api("DELETE", `/api/element/${encodeURIComponent(b.dataset.smxDel)}`));
      } else if (b.dataset.smxDiagram) {
        await studio.selectElement(b.dataset.smxDiagram);
        studio.switchTab("diagram");
        document.querySelector('.diag-mode[data-mode="statemachine"]')?.click();
      } else if (b.matches("[data-smx-simulate]")) {
        studio.switchTab("simulation");
      } else if (b.dataset.smxGoto) {
        studio.emit("navigate", { id: b.dataset.smxGoto });
      }
    };
  }

  studio.registerInspectorSection({
    id: "state-machines", title: "State machines", order: 40,
    render(el, box) {
      const partId = (el.kind === "PartDefinition" || el.kind === "PartUsage") ? el.id
        : el.kind === "StateMachineDefinition" ? el.owner_id : null;
      if (!partId) return false;
      box.innerHTML = `<div class="smx-note">Loading…</div>`;
      load(box, partId);
      return undefined;
    },
  });
  // The canvas context menu ("State machines…") calls this for a component.
  studio.stateMachines = {
    async open(id) {
      await studio.selectElement(id);
      studio.switchTab("properties");
      document.querySelector('#inspector-sections [data-section="state-machines"]')?.scrollIntoView({ block: "start" });
    },
  };
}
