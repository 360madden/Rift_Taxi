"""Run installed commands with the standard library alone, outside the checkout.

Invoke python -I -S -B tests/check_local_runtime.py [WHEEL_INSTALL_DIRECTORY].
Only the app package from the wheel is copied into a fresh temporary tree.
A process-local Python audit hook rejects network and process launch events,
including attempts silently handled by the app. This is a dependency test,
not a general OS sandbox. No game, Tk root, credentials or live input needed.
"""
from __future__ import annotations

from contextlib import chdir, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import sys
import sysconfig
from tempfile import TemporaryDirectory


def forbid_external_calls() -> list[str]:
    """Guard only this interpreter. Do not record any arguments or secrets."""
    attempted: list[str] = []

    def audit(event, _args):
        if event.startswith(("socket.", "http.client.", "urllib.", "subprocess.",
                             "os.startfile", "os.system", "os.exec", "os.spawn", "os.fork")):
            attempted.append(event)
            raise AssertionError("Unexpected external operation: "+event)

    sys.addaudithook(audit)
    return attempted


def exercise(runtime: Path):
    """Check CLI routing, direction changes, casts, recovery and credit."""
    from rift_taxi import cli
    from rift_taxi.ia import installation, launcher

    def run(*args, expected=0):
        output = io.StringIO()
        with redirect_stdout(output):
            code = cli.main(list(args))
        assert code == expected, (args, code)
        return output.getvalue()

    assert Path(cli.__file__).resolve().parent.parent == runtime
    assert installation.checkout() is None
    assert launcher.new_session().root == runtime
    assert "ia practice" in run()
    assert "ia practice" in run("commands", "practice")
    assert "RIFT Taxi" in run("--version")
    # Install into a separate, simulated Documents tree. Production
    # profile discovery is not called in this portable installation test.
    addon = runtime.parent/"My Games"/"Interface"/"AddOns"/"RiftTaxi"
    addon.parent.mkdir(parents=True)
    first = json.loads(run("install-addon", "--addon", str(addon), "--json"))
    assert first["state"] == "installed" and first["filesChanged"] == len(installation.source_files())
    assert (addon/"tasks.lua").is_file()
    repeat = json.loads(run("install-addon", "--addon", str(addon), "--json"))
    assert repeat["state"] == "matched" and not repeat["filesChanged"]
    setup = json.loads(run("status", "--addon", str(addon), "--json"))
    assert setup["addon"]["state"] == "matched" and setup["latest"] is None
    assert setup["addon"]["installedVersion"] == installation.version()
    assert json.loads(run("doctor"))["schema"] == "taxi.doctor/1"
    journey = json.loads(run("local", "journey", "--start", "entrance", "--destination", "bank"))
    assert journey["status"] == "model-arrived"
    for style in ("melee", "ranged"):
        report = json.loads(run("ia", "practice", "--style", style, "--json"))
        assert report["modelCompleted"] and not report["gameInputSent"]
        assert report["travel"] > 20 and report["turns"] and report["recoveries"]
        assert report["objectiveHits"] == 4 and report["heals"] and report["interactions"]
    supply = json.loads(run("ia", "practice", "--scenario", "supplies", "--json"))
    assert supply["modelCompleted"] and not supply["gameInputSent"]
    assert supply["objectiveHits"] == 8 and supply["interactions"] == 10
    assert supply["itemsHeld"] == {}
    council = json.loads(run("ia", "practice", "--scenario", "council", "--json"))
    assert council["modelCompleted"] and not council["gameInputSent"]
    assert (council["playerHits"], council["objectiveHits"]) == (6, 4)
    hunt = json.loads(run("ia", "practice", "--scenario", "winterguard", "--json"))
    assert hunt["modelCompleted"] and hunt["released"] and not hunt["gameInputSent"]
    assert (hunt["firstDone"], hunt["killStepsWithHits"], hunt["objectiveHits"]) == (0, 8, 16)
    # No local surveys in the test installation. The practice client
    # independently resolves every shot against its own analytical wall.
    snow = json.loads(run("ia", "practice", "--scenario", "snow-furies", "--sight", "--facing", "--json"))
    assert snow["modelCompleted"] and snow["released"] and not snow["gameInputSent"]
    assert snow["firstDone"] == 0 and snow["killStepsWithHits"] == 8
    assert snow["casts"] == snow["objectiveHits"] == 80 and snow["sight"]["openings"] > 0
    village = json.loads(run("ia", "practice", "--scenario", "gustriders", "--json"))
    assert village["modelCompleted"] and village["released"] and not village["gameInputSent"]
    assert (village["firstTotal"], village["lastTotal"], village["distinctObjectiveTargets"]) == (6, 1, 7)
    assert village["playerHits"] == 68 and village["objectiveHits"] == 60
    assert village["killStageCounts"] == [6, 1]
    # Exercise the two-level approach and a separate zero-action chain
    # in the installed standard-library-only package, outside the checkout.
    boss = json.loads(run("ia", "practice", "--scenario", "murdantix", "--json"))
    assert boss["modelCompleted"] and not boss["gameInputSent"] and boss["defeated"] == ["Murdantix"]
    assert boss["replans"] > 0 and boss["objectiveHits"] > 0 and boss["contacts"] == 0
    group = json.loads(run("ia", "practice", "--scenario", "hammerknell-group", "--json"))
    assert group["modelCompleted"] and not group["gameInputSent"] and group["personalActions"] == 0
    assert group["credit"]["chainCredited"] and group["credit"]["xpReconciled"]
    for name, held in (("drill", {"gem": 8}), ("probe", {"bellygem": 10}), ("defense", {})):
        field = json.loads(run("ia", "practice", "--scenario", name, "--json"))
        assert field["modelCompleted"] and not field["gameInputSent"] and field["itemsHeld"] == held
    timeout = json.loads(run("ia", "practice", "--scenario", "missing-credit", "--json", expected=1))
    assert not timeout["modelCompleted"] and not timeout["gameInputSent"]
    movement = json.loads(run("ia", "practice", "--scenario", "movement", "--json"))
    assert movement["modelCompleted"] and not movement["gameInputSent"] and movement["released"]
    assert movement["forwardPresses"] == 1 and movement["runningTurns"] >= 3
    assert not json.loads(run("ia", "history", "--json"))["runs"]
    # Archive queries must work outside the checkout without the offline
    # development scripts, a game, optional libraries or a writable home.
    history = json.loads(run("ia", "research", "--json"))
    assert history["totals"]["attempts"] == history["totals"]["journalEvents"] == 0
    saved = runtime.parent/"practice.lua"
    saved.write_text('RiftTaxiJournal={version=2,player={id="A",name="B",shard="C"},'
                     'completions={{id="q0000000300000004",zone="z0000000100000002",name="Example",'
                     'source="Event.Quest.Complete",started=1,at=2,hits=0,damage=0}}}', encoding="utf8")
    args = ("ia", "research", "--journal", str(saved), "--outcome")
    group = json.loads(run(*args, "--json"))
    assert not group["gameInputSent"] and "credit" not in group and len(group["events"]) == 1
    notes = runtime.parent/"notes.json"
    notes.write_text(json.dumps(dict(snapshot=group["snapshot"], first=1, last=1,
                                     bars=[[2, 9, 10], [3, 6, 20]])), encoding="utf8")
    observed = json.loads(run(*args, str(notes), "--json"))["credit"]
    assert observed["xpGained"] == 7 and observed["questsCredited"] == 0 and not observed["chainCompleted"]
    earlier = runtime.parent/"earlier.lua"
    earlier.write_bytes(saved.read_bytes()+b"\n")
    paired = json.loads(run(*args, "--since-journal", str(earlier), "--json"))
    assert paired["retained"] == 1 and not paired["events"] and paired["snapshot"] == group["snapshot"]
    notes.write_text(json.dumps(dict(snapshot=paired["snapshot"], baseline=paired["baseline"],
                                     bars=[[3, 6, 20], [3, 10, 20]], barTimes=[10, 70])), encoding="utf8")
    observed = json.loads(run(*args, str(notes), "--since-journal", str(earlier), "--json"))
    assert observed["timing"]["xpPerMinute"] == 4 and observed["credit"]["questsCompleted"] == 0
    assert not (installation.run_directory().parent/"ia-research.sqlite3").exists()
    # The self-contained report must use only files bundled in the wheel.
    report = runtime.parent/"empty.html"
    run("ia", "research", "--report", str(report))
    assert 'id="evidence"' in report.read_text(encoding="utf-8")
    assert not installation.run_directory().exists()
    for name, module in tuple(sys.modules.items()):
        if name == "rift_taxi" or name.startswith("rift_taxi."):
            assert Path(module.__file__).resolve().is_relative_to(runtime), name


def main():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("Run this test with python -I -S -B and assertions enabled.")
    if len(sys.argv) > 2:
        raise RuntimeError("Expected at most one wheel installation directory.")
    installed = Path(sys.argv[1] if len(sys.argv) == 2 else sysconfig.get_path("purelib")).resolve()
    if installed == Path(__file__).resolve().parents[1] or not list(installed.glob("rift_taxi-*.dist-info")):
        raise RuntimeError("Install the wheel into a separate directory first.")
    # A fresh home isolates status/history from any real launches. Only
    # the shuffled runtime directory is added to isolated Python's path.
    with TemporaryDirectory(prefix="Taxi standalone ") as directory:
        base = Path(directory).resolve()
        runtime, work = base/"runtime", base/"working folder"
        work.mkdir()
        shutil.copytree(installed/"rift_taxi", runtime/"rift_taxi",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        os.environ["USERPROFILE"] = os.environ["HOME"] = str(work)
        sys.path.insert(0, str(runtime))
        with chdir(work):
            attempted = forbid_external_calls()
            exercise(runtime)
            assert not attempted, attempted
            assert not list(work.iterdir()), "An offline command left local state behind."
    print("Standalone CLI passed. No network calls, subprocesses, site packages or run history.")


if __name__ == "__main__":
    main()
