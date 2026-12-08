"""Headless smoke run of the desktop GUI (gui/app.py); run by tests/test_gui_smoke.py.

Answers the Tk dialogs automatically, launches the app, opens a realistic project,
selects one element of every kind, draws every diagram mode, builds parts, a component
and state machines through the menus, saves, reopens and imports. Prints "OK" or the
failures (including exceptions raised inside Tk callbacks) and exits non-zero on any.
"""
import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tkinter import filedialog, messagebox, simpledialog  # noqa: E402

answers: list = []
paths: dict = {}
errors_shown: list = []
simpledialog.askstring = lambda title, prompt, **kw: answers.pop(0) if answers else None
messagebox.askyesno = lambda *a, **k: True
messagebox.showinfo = messagebox.showwarning = lambda *a, **k: None
messagebox.showerror = lambda title, msg, **k: errors_shown.append(f"{title}: {msg}")
filedialog.askopenfilename = lambda **k: paths.get("open")
filedialog.asksaveasfilename = lambda **k: paths.get("save")

from engine import to_json  # noqa: E402
from engine.avionics import templates  # noqa: E402
from gui.app import SysMLApp  # noqa: E402
from sysmlv2.definitions import PartDefinition, PartUsage  # noqa: E402

failures: list = []
app = SysMLApp()
app.report_callback_exception = lambda exc, val, tb: failures.append(
    "callback: " + "".join(traceback.format_exception(exc, val, tb))[-800:])


def step(name, fn, *, expect_error=None):
    errors_shown.clear()
    try:
        fn()
        app.update()
    except Exception:  # noqa: BLE001 - report every failing step
        failures.append(f"{name}: {traceback.format_exc()[-800:]}")
        return
    if expect_error is None and errors_shown:
        failures.append(f"{name}: unexpected error dialog {errors_shown}")
    if expect_error is not None and not any(expect_error in m for m in errors_shown):
        failures.append(f"{name}: expected an error containing {expect_error!r}, got {errors_shown}")


def find(name):
    return next(e for e in app.element_by_iid.values() if e.name == name)


def select(name):
    app._select_in_tree(find(name))
    app.update()
    app._on_select()
    app.update()


def all_diagrams():
    for mode in ("BDD", "IBD", "Requirements", "StateMachine"):
        app.diagram._mode.set(mode)
        app.diagram.refresh()
        app.update()


tmp = tempfile.mkdtemp()
tid = next(t["id"] for t in templates.list_templates() if t["id"] != "blank")
paths["open"] = os.path.join(tmp, "project.json")
with open(paths["open"], "w", encoding="utf-8") as f:
    f.write(to_json(templates.create_project(tid)))
step("open a project", app.cmd_open_json)
step("diagrams without selection", all_diagrams)
step("expand all", lambda: app._expand_all(True))
seen = set()
for e in list(app.element_by_iid.values()):
    if e.kind not in seen:
        seen.add(e.kind)
        step(f"select {e.kind}", lambda e=e: (app._select_in_tree(e), app._on_select()))
step("validate", app.cmd_validate)

answers[:] = ["Demo"]
step("new project", app.cmd_new)
answers[:] = ["Pump"]
step("add part definition", lambda: app.cmd_add_element(PartDefinition, "Part Def"))
select("Pump")
answers[:] = ["impeller"]
step("add component", lambda: app.cmd_add_element(PartUsage, "Part"))
select("Pump")
answers[:] = ["Modes"]
step("machine on a part definition", app.cmd_attach_state_machine)
select("impeller")
answers[:] = ["Spin"]
step("machine on a component", app.cmd_attach_state_machine)
select("impeller")
answers[:] = ["Spin"]
step("duplicate machine name refused", app.cmd_attach_state_machine, expect_error="already has")
select("Modes")
answers[:] = ["Idle", "", "", "", "initial"]
step("add state", app.cmd_add_state)
select("Modes")
answers[:] = ["Run", "", "", "", ""]
step("add second state", app.cmd_add_state)
select("Modes")
answers[:] = ["Idle", "Run", "start", "", ""]
step("add transition", app.cmd_add_transition)
select("Modes")
answers[:] = ["start", ""]
step("fire event", app.cmd_fire_event)
select("impeller")
step("diagrams on a component", all_diagrams)
paths["save"] = os.path.join(tmp, "demo.json")
app.current_path = None
step("save", app.cmd_save_json)
paths["open"] = paths["save"]
step("reopen", app.cmd_open_json)
step("reopened model has both machines", lambda: (find("Modes"), find("Spin")))
paths["open"] = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "examples", "vehicle.sysml")
step("import .sysml", app.cmd_import_sysml)
app.destroy()

if failures:
    print("\n\n".join(failures))
    sys.exit(1)
print("OK")
