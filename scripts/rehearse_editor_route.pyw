"""Double-click to rehearse a saved route, or pass one local .route.json file.

From the Taxi root use pythonw scripts/rehearse_editor_route.pyw [PLAN].
Requires standard Python with Tk. Each launch creates a private HTML file
under artifacts/route-planner/replays and opens only its local file URL.
No server, network service or game input. Keep generated maps outside Git.
"""
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile
import webbrowser

# Explorer can start us with any working directory. Keep both code and
# generated files anchored to this copy of Taxi, independent of the plan.
ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from rift_taxi.route_editor import build, build_trial
from rift_taxi.route_plan import load_plan


def _save(plan, scenario, hostiles, waves, damage, failures, late, pairs, *, trial=False):
    layers = ROOT / "artifacts" / "route-planner"
    guide = layers.parent / "watch-guide-1182-v1.json"
    folder = layers / "replays"
    if folder.resolve() != folder:
        raise ValueError("The private replay folder is redirected.")
    guide = guide if guide.is_file() else None
    if trial:
        page = build_trial(plan, layers=layers, guide=guide)
    else:
        page = build(layers=layers, guide=guide, plan=plan,
                     scenario=scenario, hostiles=hostiles, waves_per_fight=waves, prolonged=waves>3 or pairs>1,
                     damage_per_second=damage, emergency=bool(damage), heal_response=not failures,
                     emergency_response=failures < 2, last_stand=bool(failures),
                     reinforce=bool(late), late_hostiles=late, repeated=pairs>1,
                     late_delays=tuple(.25+i for i in range(pairs)) if pairs>1 else ())

    # Exclusive random names prevent collisions and keep plan names out of
    # filenames. Close the file before handing it to the Windows browser.
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=folder, prefix="RiftTaxi-", suffix=".html",
            delete=False) as stream:
        stream.write(page)
    return Path(stream.name)


def main(argv=None):
    """Show native dialogs only for an explicit launch. Cancellation is inert."""
    from tkinter import Tk, filedialog, messagebox, simpledialog

    parent = Tk()
    parent.withdraw()
    title = "RiftTaxi · Offline rehearsal"
    try:
        args = sys.argv[1:] if argv is None else argv
        if len(args) > 1:
            raise ValueError("Choose one exported route at a time.")
        selected = args[0] if args else filedialog.askopenfilename(
            parent=parent, title="Choose a RiftTaxi route or blocked section trial",
            initialdir=str(Path.home() / "Downloads"),
            filetypes=(("RiftTaxi routes and trials", ("*.route.json", "*.trial*.json")), ("JSON files", "*.json")))
        if not selected:
            return 0
        if PureWindowsPath(selected).drive.startswith("\\\\"):
            raise ValueError("Choose a local route file.")
        plan = Path(selected)
        # Browsers add a numbered suffix on duplicate downloads. Both
        # paths still require the expected schema, independently of name.
        trial = bool(re.search(r"\.trial(?: \([0-9]+\))?\.json$", plan.name, re.I))
        # Planned fights are explicit stop actions. A general preference to
        # defend while traveling does not imply a fight or a reason to prompt.
        scenario = "pause"
        hostiles = waves = 1
        damage = 0
        failures = 0
        late = 0
        pairs = 0
        if not trial and any(point["action"] == "fight" for point in load_plan(plan)["points"]):
            choice = simpledialog.askstring(
                title, "Attackers per planned fight (1–6), or 0 to pause.\n"
                "For successive waves enter attackers × waves.\n"
                "4x6 simulates six waves of four. With 4–9 waves,\n"
                "progress can extend a fight up to 30 seconds.\n"
                "4x4 @ 6 adds 6 damage per second and backup protection.\n"
                "4x4 @ 7! tests a missed heal and shield expiry.\n"
                "4x3 @ 7!! tests both heal and shield failure.\n"
                "Add +2 for two late attackers or +2x4 for four pairs.\n"
                "Try 2x7 @ 5!! +2x4 to compare both defenses.", parent=parent, initialvalue="0")
            if choice is None:
                return 0
            match = re.fullmatch(r"([0-6])(?:\s*[xX×]\s*([1-9]))?"
                                 r"(?:\s*@\s*([0-9]{1,3})(!{1,2}(?:\s*\+([2-6])(?:[xX×]([2-4]))?)?)?)?", choice.strip())
            if (not match or ((match[2] or match[3]) and int(match[1]) < 2)
                    or match[3] and not 1 <= int(match[3]) <= 100 or match[6] and match[5] != "2"):
                raise ValueError("Use 0–6 or 2–6 attackers in 1–9 waves with 1–100 damage. "
                                 "Repeat up to four late pairs as in 2x7 @ 5!! +2x4.")
            if match[1] != "0":
                scenario = "recovered"
                hostiles, waves = int(match[1]), int(match[2] or 1)
                damage = int(match[3] or 0)
                failures = (match[4] or "").count("!")
                late = int(match[5] or 0)
                pairs = int(match[6] or bool(late))
        replay = _save(plan, scenario, hostiles, waves, damage, failures, late, pairs, trial=trial)
        if not webbrowser.open_new_tab(replay.as_uri()):
            raise OSError(f"The browser could not open the saved replay.\n\n{replay}")
        return 0
    except Exception as error:
        # A double-clicked .pyw has no console to display a traceback.
        messagebox.showerror(title, str(error), parent=parent)
        return 1
    finally:
        parent.destroy()


if __name__ == "__main__":
    raise SystemExit(main())
