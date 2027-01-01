"""Everyday IA commands for the rift-taxi terminal.

Only 'ia start' creates the same supervised child as the optional window.
Practice feeds synthetic data to the local policy. Preview reads the
visible grid and cannot start a trial. Status, history
and last read local files. Research can index private receipts offline.
Install-addon writes only local add-on files
and any backup. Stop writes a marker, never a game input.
Human output is the default. --json produces one bounded document after
the command ends. Native details, private IDs and raw packets stay local.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from itertools import islice
import json
import math
from pathlib import Path
import sys
from time import sleep as pause

from ..console import Terminal, program
from . import installation, launcher, runs, trial
from .guard import health_stop
from .link import Frame, Kind, Source
from .navigation import area_distance
from .policy import Click, permits, unsupported_objective


# Leaving an adventure can remove a level boost before the return
# teleport. Even a fresh out-of-combat sample cannot establish safety.
LEAVE_HINT = "Get clear of enemies before leaving the party. Your level may drop."


# One list drives console validation, the simulation title and the
# optional window. The window copies the same inert tokens it executes.
PRACTICE_SCENARIOS = {
    "standard": ("Standard", "Get around a blocked path, fight two enemies, heal and rescue a captive."),
    "supplies": ("Supply run", "Collect and deliver supplies, destroy a den, use a tool and defeat the commander."),
    "drill": ("Drilling for Gems", "Place a drill and collect a gem at each of eight sites."),
    "probe": ("Gnar Gems", "Use the Gnar Probe, defeat ten monarchs and loot their drops."),
    "defense": ("Planar Defense", "Assist an ally through four waves and wait for rift closure."),
    "council": ("Goblin War Council", "Face a surprise attacker, defend yourself and resume the two-leader hunt."),
    "winterguard": ("Winterguard Assassins", "Clear an angled wall and find all eight enemies from a standing start."),
    "gustriders": ("Rimetaloned Gustriders", "Clear a wildcat, round cover, defeat six enemies and the empowered target."),
    "snow-furies": ("Snow Furies", "Close on an out-of-range patrol, get past cover and defeat eight enemies."),
    "murdantix": ("Murdantix", "Use a side approach, wait for the door, descend the stairs and face the boss."),
    "hammerknell": ("Hammerknell", "Practice each known Intrepid assignment and room variant independently."),
    "hammerknell-chain": ("Hammerknell chain", "Follow an example quest sequence through a modeled finale."),
    "hammerknell-group": ("Hammerknell group", "Check shared completions and synthetic XP with zero actions."),
    "movement": ("Movement", "Follow a guide around three bends while holding forward."),
    "missing-credit": ("No quest credit", "Withhold quest credit after the rescue to check the timeout."),
}


class Options(argparse.ArgumentParser):
    """Let human and machine modes handle validation failures consistently."""

    def error(self, message):
        raise ValueError(f"{message}. Try {self.prog} --help.")


def windows() -> bool:
    return sys.platform == "win32"


def scale(value: str) -> float:
    """User-facing values are percentages. Low-level grid geometry uses a ratio."""
    try:
        percent = float(value.strip().removesuffix("%"))
    except ValueError:
        percent = math.nan
    if not 50 <= percent <= 200:
        raise ValueError("Use the in-game UI percentage from 50 to 200, for example --scale 80.")
    return percent/100


def options(argv: list[str]) -> argparse.Namespace:
    """Parse one exact verb. argparse never expands a prefix into real input."""
    command, rest = (argv[1], argv[2:]) if argv[0] == "ia" else (argv[0], argv[1:])
    descriptions = {
        "status": "Check the add-on on disk and review the last launch. No game access.",
        "install-addon": ("Copy the bundled RiftTaxi files to your local AddOns folder. "
                          "Use --update to back up existing Taxi files before replacement. "
                          "Finish any live run before updating. Reload the UI afterward."),
        "practice": ("Rehearse supplies, combat, healing, rescue or movement. "
                     "Uses the local adventure policy. No game, desktop or network access."),
        "last": "Review the newest attempt or one exact ID from ia history. No game access.",
        "history": "Show recent attempts in UTC, newest first. No game access.",
        "objects": ("Inspect static scenery offline at XYZ or a saved point and its map highlights. "
                    "Uses a private build 1185 catalog. No live object or route confirmation."),
        "research": ("Review IA cases and completion evidence offline. Only explicit imports "
                     "write the local index. Contains private coordinates."),
        "stop": "Request a stop. Hold F12 in RIFT for an immediate stop. Review release separately.",
        "preview": "Enable IA link in RIFT first. Read the current objective and health without input.",
        "start": ("Start one Windows Instant Adventure with real input. Join first. Accept travel "
                  "yourself or leave the initial IA offer open for --teleport. "
                  "Leave IA link off. Switch to RIFT within five seconds. Click IA link once in "
                  "the next 25 seconds. Hold F12 to stop. Gameplay automation risks account penalties."),
        "ui": "Open the optional Windows launcher. Opening the window sends no game input.",
    }
    path = "ia "+command if argv[0] == "ia" else command
    parser = Options(prog=program()+" "+path, description=descriptions[command], allow_abbrev=False)
    parser.set_defaults(command=command, json=False, addon=None)
    if command != "ui":
        parser.add_argument("--json", action="store_true", help="write one machine-readable result")
    if command in ("start", "status", "ui", "install-addon"):
        parser.add_argument("--addon", metavar="FOLDER", help="installed RiftTaxi folder under Interface/AddOns")
    if command == "install-addon":
        parser.add_argument("--update", action="store_true", help="back up and replace changed Taxi files")
    if command == "ui":
        parser.add_argument("--check", action="store_true", help="verify setup without showing the window")
    if command == "practice":
        parser.add_argument("--sight", action="store_true",
                            help="predict cover on the simulated Snow Furies map")
        parser.add_argument("--facing", action="store_true",
                            help="simulate stationary facing with --scenario snow-furies")
        parser.add_argument("--style", choices=("ranged", "melee"), default="ranged",
                            help="compare ranged and melee attacks in combat scenarios (default ranged)")
        parser.add_argument("--scenario", choices=tuple(PRACTICE_SCENARIOS),
                            default="standard", help="try supplies, gems, defense, an ambush or a winter hunt")
    if command in ("start", "preview"):
        parser.add_argument("--sight", action="store_true",
                            help="predict enemy cover with the private local sight maps")
        parser.add_argument("--facing", action="store_true",
                            help="read this character's stationary facing on RIFT build 1185 (read-only)")
        parser.add_argument("--scale", default="100", metavar="PERCENT",
                            help="RIFT UI scale, 50 to 200 (default 100)")
        parser.add_argument("--character", metavar="NAME@SHARD",
                            help="require this exact player (default is the active character)")
    if command == "preview":
        parser.add_argument("--delay", type=int, default=5, metavar="SECONDS",
                            help="time to switch to RIFT, 0 to 15 (default 5)")
    if command == "start":
        parser.add_argument("--fresh", action="store_true", help="require a zero start across the IA journal")
        parser.add_argument("--teleport", action="store_true",
                            help="accept one recognized English IA travel offer at zero before starting")
        limit = parser.add_mutually_exclusive_group()
        limit.add_argument("--minutes", type=int, metavar="N", help="1 to 10 minutes (default 5)")
        limit.add_argument("--seconds", type=int, metavar="N", help="alternative limit of 1 to 600 seconds")
    if command in ("last", "stop"):
        source = parser.add_mutually_exclusive_group()
        source.add_argument("run_id", nargs="?", metavar="RUN_ID", help="full ID from ia history")
        if command == "last":
            parser.add_argument("--sight", action="store_true",
                                help="review attack lines offline using the private sight maps")
            source.add_argument("--folder", type=Path, help="read an older run folder without importing it")
            parser.add_argument("--verify", action="store_true",
                                help="check a completed run against recorded frames and releases offline")
            parser.add_argument("--verify-hunt", action="store_true",
                                help="also require each kill counter from zero with hits on every step")
    if command == "history":
        parser.add_argument("--limit", type=int, default=5, help="show 1 to 50 runs (default 5)")
    if command == "objects":
        from .objects import options as object_options
        object_options(parser)
    if command == "research":
        parser.add_argument("--journal", type=Path, action="append", default=[],
                            help="index a saved character journal without running Lua (repeatable)")
        parser.add_argument("--folder", type=Path, action="append", default=[],
                            help="index one original field or transfer folder (repeatable)")
        parser.add_argument("--sync", action="store_true", help="index finished launcher attempts")
        parser.add_argument("--check", action="store_true",
                            help="compare original receipts and replay with the index, read only")
        detail = parser.add_mutually_exclusive_group()
        detail.add_argument("--outcome", nargs="?", type=Path, const=True, metavar="NOTES.json",
                            help="read one --journal without importing, optionally apply private XP notes")
        parser.add_argument("--since-journal", type=Path, metavar="BEFORE.lua",
                            help="with --outcome, restrict results to new events since an earlier saved copy")
        detail.add_argument("--case", type=int, metavar="ID", help="show one route, targets and actions")
        detail.add_argument("--survey", type=int, metavar="ID",
                            help="show one survey snapshot, search evidence and saved locations")
        detail.add_argument("--stage", type=int, metavar="ID",
                            help="show saved player positions and counters for one exact stage")
        parser.add_argument("--before-point", type=int, metavar="ID",
                            help="read older positions for --stage, excluding this sample ID")
        parser.add_argument("--report", type=Path, metavar="NEW.html",
                            help="save a private offline map and timeline for this page and linked records")
        parser.add_argument("--limit", type=int, default=20, help="1 to 128 items per list (default 20)")
        parser.add_argument("--offset", type=int, default=0, help="skip items in each list")
    args = parser.parse_args(rest)
    if command == "last" and args.verify_hunt:
        args.verify = True
    if args.addon is not None:
        if not args.addon.strip():
            raise ValueError("Choose the installed RiftTaxi folder.")
        args.addon = Path(args.addon).expanduser()
    if command in ("start", "preview"):
        args.scale = scale(args.scale)
        if args.character is not None:
            launcher.character_name(args.character)
    if command == "start":
        if args.minutes is not None:
            args.seconds = args.minutes*60
        if args.seconds is None:
            args.seconds = 300
        if not 1 <= args.seconds <= 600:
            raise ValueError("Choose 1 to 10 minutes or 1 to 600 seconds.")
    if command == "preview" and not 0 <= args.delay <= 15:
        raise ValueError("Choose a preview delay of 0 to 15 seconds.")
    if command == "history" and not 1 <= args.limit <= 50:
        raise ValueError("Choose a history limit of 1 to 50 runs.")
    return args


def _show(report: dict | None, term: Terminal, *, compact=False):
    if report is None:
        term.line("No runs in launcher history.", indent=2)
        return
    term.line(report["title"], code="1;32" if report["success"] else "1;33")
    term.line(report["id"], indent=2)
    for line in report["detail"].splitlines():
        term.line(line, indent=2)
    if not compact:
        counts = report["stats"]
        fields = ("actions", "objectiveHits", "casts", "interactions", "placements", "heals", "recoveries")
        names = ("Inputs", "Objective hits", "Casts", "Interactions", "Placements", "Heals", "Recoveries")
        term.rows({name: str(counts[k]) for k, name in zip(fields, names) if k in counts})


def _show_verification(check: dict, term: Terminal) -> None:
    term.heading("Offline verification")
    fields = {"Elapsed": f"{check['seconds']:.2f} seconds",
              "Inputs": f"{check['releasedInputs']} decisions and releases matched"}
    if "teleportSeconds" in check:
        fields["IA teleport"] = f"One released click and stable arrival in {check['teleportSeconds']:.2f} seconds"
    if check["forwardPresses"]:
        n = check["forwardPresses"]
        fields["Forward"] = f"{check['forwardSeconds']:.2f} seconds in {n} {'hold' if n == 1 else 'holds'}"
        fields["Running turns"] = str(check["runningTurns"])
        fields["Travel"] = f"{check['observedTravel']:.1f} units, {check['recoveries']} detours"
    if check["allKillStepsMatched"] is not None:
        if stages := check.get("killStageCounts"):
            fields["Kill steps"] = ", ".join(f"{n}/{n}" for n in stages)+" with direct hits"
        else:
            fields["Kill steps"] = f"{check['killStepsWithHits']}/{check['firstTotal']} with direct hits"
        fields["Coverage"] = ("From zero through the quest event" if check["allKillStepsMatched"]
                              else "Partial evidence")
    if "interactionStepsMatched" in check:
        fields["Use steps"] = (f"{check['interactionStepsMatched']}/{check['interactionStepTotal']} "
                               "with a distinct use before shared progress")
        fields["Coverage"] = ("From zero through the quest event" if check["allInteractionStepsMatched"]
                              else "Partial evidence")
    term.rows(fields)
    if check["combatAtCompletion"]:
        term.line("RIFT reported combat at the finish. Check before teleporting.", indent=2)


def _review(args, term: Terminal) -> dict:
    """Only sanitized counts and result text cross into the human or JSON report."""
    if args.command == "history":
        reports = [runs.read_run(path).report(path) for path in islice(runs.recent(), args.limit)]
        if not args.json:
            term.line("RIFT TAXI    /    Recent adventures (UTC)", code="1;33")
            if not reports:
                _show(None, term)
            for report in reports:
                term.line()
                _show(report, term, compact=True)
            if reports:
                term.line(f"Details   {program()} ia last RUN_ID")
        return {"runs": reports}
    if getattr(args, "folder", None) is not None:
        path = args.folder.expanduser()
        if not any((path/phase/"result.json").is_file() for phase in ("trial", "travel")):
            raise ValueError("Choose the run folder containing trial/result.json or travel/result.json.")
    elif getattr(args, "run_id", None) is not None:
        path = runs.directory(args.run_id)
    else:
        path = next(runs.recent(), None)
    last = runs.read_run(path).report(path) if path else None
    if args.command == "last":
        data = {"run": last}
        if args.sight:
            from .audit import review_sight
            if not path:
                raise ValueError("No saved run to review.")
            # A travel stop can have a final receipt but no destination
            # trial. Preserve its click and release status in both formats.
            travel_only = (path/"travel"/"result.json").is_file() and not (path/"trial").exists()
            data["sight"] = None if travel_only else review_sight(path)
        if args.verify:
            from .audit import verify
            if not path:
                raise ValueError("No saved run to verify.")
            data["verification"] = verify(path)
        if not args.json:
            if args.verify:
                term.heading("Original report")
            _show(last, term)
            if args.sight and data["sight"] is None:
                term.line("No trial to review for line of sight.", indent=2)
            elif args.sight:
                sight = data["sight"]
                term.heading("Predicted lines at attack time")
                term.rows({"Damage attempts": str(sight["attacks"]),
                           "Open": str(sight["open"]), "Blocked": str(sight["blocked"]),
                           "Uncertain": str(sight["uncertain"]), "Unknown": str(sight["unknown"])})
                if sight["blocked"]:
                    kinds = ", ".join(f"{v} {k}" for k, v in sight["obstacles"].items())
                    term.line(f"Modeled cover    {kinds}")
                    term.line(f"Hit counter rose within 2s on {sight['blockedWithCounterRise']} of "
                              f"{sight['blocked']} blocked attempts. Another cast intervened on "
                              f"{sight['risesAfterAnotherCast']}. Incomplete samples on "
                              f"{sight['blockedWithoutFollowup']}.")
                term.line("Static estimates only. The game may use different collision or aim points.")
            if args.verify:
                _show_verification(data["verification"], term)
                if args.verify_hunt and data["verification"]["allKillStepsMatched"] is not True:
                    term.line("Full hunt unverified. This requires each kill counter from zero "
                              "with a direct hit on every step.", code="1;33")
            if not last:
                term.line(f"Older attempts   {program()} ia last --folder RUN_FOLDER", indent=2)
        return data
    directory = args.addon or installation.addon_directory()
    setup = installation.inspect_addon(directory)
    version = installation.version()
    installed = installation.installed_version(directory)
    if not args.json:
        term.line("RIFT TAXI    /    Setup    /    No game access", code="1;33")
        term.heading("Local files")
        term.rows({"Bundled": version, "Installed": f"{installed or 'Unknown'}  /  {setup.state}",
                   "Folder": str(directory or "Unavailable"),
                   "Runs": str(installation.run_directory())})
        term.line(setup.detail, indent=2)
        if not setup.matched:
            term.line(f"Setup   {program()} install-addon --help", indent=2)
        term.heading("Latest adventure")
        _show(last, term, compact=True)
        if not windows():
            term.line("Windows is required for the game window. Offline tools are available here.")
        elif setup.matched:
            term.line(f"Read only   {program()} ia preview", indent=2)
    return {"addon": dict(asdict(setup), version=version, installedVersion=installed,
                          folder=str(directory) if directory else None),
            "runDirectory": str(installation.run_directory()), "latest": last, "windows": windows()}


def practice_data(args: argparse.Namespace) -> dict:
    """Run the same in-memory controller for either local presentation."""
    if getattr(args, "facing", False) and args.scenario != "snow-furies":
        raise ValueError("simulated --facing requires --scenario snow-furies")
    if getattr(args, "sight", False) and args.scenario != "snow-furies":
        raise ValueError("simulated --sight requires --scenario snow-furies")
    if args.scenario == "movement":
        from .motion_lab import MotionLab
        return MotionLab().run()
    if args.scenario == "winterguard":
        from .winterguard import Winterguard
        return Winterguard(args.style).run()
    if args.scenario == "gustriders":
        from .gustriders import Gustriders
        return Gustriders(args.style).run()
    if args.scenario in ("murdantix", "hammerknell", "hammerknell-chain", "hammerknell-group"):
        from .hammer_lab import rehearse
        return rehearse(args.style, args.scenario)
    if args.scenario == "snow-furies":
        from .snow_furies import SnowFuries
        return SnowFuries(args.style, facing=getattr(args, "facing", False),
                          sight=getattr(args, "sight", False)).run()
    from .practice import rehearse
    return rehearse(args.style, args.scenario)


def items_held(result: dict) -> str:
    """Display only the simulated inventory left after deliveries."""
    return ", ".join(f"{item} x {n}" for item, n in result["itemsHeld"].items()) or "None"


def _practice(args, term):
    """Keep simulated outcomes completely separate from launcher history."""
    result = practice_data(args)
    if args.scenario == "movement":
        if not args.json:
            term.line("RIFT TAXI    /    Simulated movement    /    No game input", code="1;33")
            term.line(result["reason"])
            term.rows({"Travel": f"{result['travel']:.1f} units in {result['seconds']:.2f} s",
                       "Forward": (f"{result['forwardPresses']} "
                                   f"{'press' if result['forwardPresses'] == 1 else 'presses'}, "
                                   f"{result['forwardDuty']:.1%} of travel time"),
                       "Running turns": str(result["runningTurns"]),
                       "Final gap": f"{result['finalGap']:.2f} units from the guide",
                       "Inputs released": "Yes" if result["released"] else "No"})
        return (0 if result["modelCompleted"] else 1), result
    if not args.json:
        title = PRACTICE_SCENARIOS[args.scenario][0]
        style = "" if args.scenario == "drill" else args.style.title()+"    /    "
        term.line("RIFT TAXI    /    Simulation    /    "+style+title, code="1;33")
        term.line("Local decisions. No game input. Times are simulated.")
        term.line()
        for entry in result["timeline"]:
            term.line(f"{entry['seconds']:5.1f}s   {entry['event']}", indent=2)
        if stages := result.get("killStageCounts"):
            term.line("Direct hits by objective    "+", ".join(f"{n}/{n}" for n in stages), indent=2)
        term.line()
        label = "Simulation complete" if result["modelCompleted"] else "Simulation stopped"
        term.line(label+"    /    "+result["reason"], code="1;32" if result["modelCompleted"] else "1;33")
        if sight := result.get("sight"):
            term.line(f"Predicted cover    {sight['plans']} plans, {sight['openings']} openings")
        if book := result.get("credit"):
            term.rows({"Quest events": str(book["questsCompleted"]),
                       "Personal credit": str(book["questsCredited"]),
                       "Chain credit": book["chainCredit"].capitalize(),
                       "Example XP": str(book["xpGained"])+" (synthetic)",
                       "From quests": str(book["questXPAttributed"]),
                       "From chain": str(book["chainXP"]) if book["chainXP"] is not None else "Unknown"})
        unit = result.get("distanceUnit", "units")
        term.rows({"Travel": f"{result['travel']:.1f} {unit}, {result['turns']} turns",
                   "Combat": f"{result['casts']} casts, {result['playerHits']} hits, "
                             f"{result['objectiveHits']} on named targets",
                   "Placements": str(result["placements"]),
                   "Interactions": str(result["interactions"]),
                   "Items held": items_held(result),
                   "Detours": str(result["recoveries"]),
                   "Self-heals": str(result["heals"])})
    return (0 if result["modelCompleted"] else 1), result


def _blocked_reason(frame: Frame) -> str | None:
    """Translate the add-on's unavailable bits, including ambiguous IA state."""
    reasons = [message for bit, message in (
        (4, "Player is AFK"), (8, "PvP is active"), (16, "Multiple Instant Adventures"),
        (32, "Check open service windows"),
    ) if frame.flags & bit]
    if reason := health_stop(frame):
        reasons.insert(0, reason)
    return " / ".join(reasons) or None


def _reported_control(frame: Frame) -> str | None:
    """Describe a single observation. Never plan an action or predict a hit.

    The status grid carries slot numbers, not spell names. Reuse the
    independent policy check so a blocked or stale ability recommendation
    cannot appear as available for an unrelated target.
    """
    if health_stop(frame):
        return None
    number = 9 if frame.recovery_ready else frame.action
    if not number or not permits(frame, Click(number, "preview")):
        return None
    return {6: "Interrupt", 8: "Interact", 9: "Self-heal", 10: "Quest tool"}.get(number, f"Slot {number}")


def preview_context(data: dict) -> str:
    """Public descriptions shared by the two views. No coordinates or IDs."""
    source = {"marker": "Quest marker", "nearby": "Nearby NPC", "objective": "Objective target",
              "attacker": "Attacker", "assist": "Ally's target", "interaction": "Interaction",
              "escort": "Escort"}.get(data.get("targetSource"), "No target")
    fields = [source]
    if data.get("areaDistance") is not None:
        fields.append(f"{data['areaDistance']} to edge" if data["areaDistance"] else "Inside area")
    if data.get("reach"):
        fields.append(f"Reach {data['reach']}")
    if data.get("control"):
        fields.append(data["control"])
    return "   /   ".join(fields)


def preview_data(args):
    """One read for both interfaces. Never persist a preview or send inputs."""
    orientation = {}
    if getattr(args, "facing", False):
        frame, direction = trial.read_facing(args.scale)
        angle = None
        if frame.target and frame.destination and frame.source >= Source.OBJECTIVE:
            dx, dz = (frame.destination[i]-frame.position[i] for i in (0, 2))
            if math.hypot(dx, dz) >= 1.5:
                angle = round(abs(math.degrees(math.remainder(math.atan2(dz, dx)-direction, math.tau))), 1)
        orientation = dict(facingDegrees=round(math.remainder(math.degrees(direction)-90., 360.), 2),
                           targetAngleDegrees=angle, lineOfSight=None)
    else:
        frame = trial.read_current(args.scale)
    if args.character and trial.fingerprint(args.character) != frame.character:
        raise ValueError("The active character does not match --character. Check the name and shard.")
    if getattr(args, "sight", False):
        from . import sight_map
        from .cover import prediction
        scene = sight_map.load(frame.zone, frame.position)
        view = prediction(scene, frame.zone, frame)
        # Preserve the existing null field for server-confirmed vision.
        orientation.update(lineOfSight=None, sight=asdict(view))
    objective = frame.kind.name.lower() if frame.quest else "idle"
    gap = area_distance(frame)
    note = frame.waiting_for or unsupported_objective(frame)
    if (frame.interaction_goal and frame.source in (Source.NONE, Source.MARKER)
            and not frame.combat):
        note = ("Waiting for a verified target. A marker alone cannot be used." if frame.named_interaction
                else "No named interaction. The marker provides guidance only.")
    return dict(objective=objective, health=frame.health, blocked=frame.blocked or not frame.health,
                otherObjectivesClear=frame.other_objectives_clear,
                huntInProgress=bool(frame.kind == Kind.KILL and frame.objective and frame.total
                                    and frame.done is not None and frame.done > 0),
                objectiveNote=note, areaDistance=math.ceil(gap) if gap is not None else None,
                active=bool(frame.quest), combat=frame.combat, bound=frame.bound,
                blockedReason=_blocked_reason(frame), control=_reported_control(frame),
                reach=frame.reach if frame.objective else None,
                targetSource="escort" if frame.following else frame.source.name.lower(),
                done=frame.done, total=frame.total, characterMatched=True if args.character else None,
                **orientation)


def _preview(args, term):
    if not args.json:
        term.line(f"Switch to RIFT with IA link on in {args.delay} seconds. No game input.", code="1;33")
        term.stream.flush()
    pause(args.delay)
    data = preview_data(args)
    if not args.json:
        term.heading("IA link  /  Read only")
        state = ("Unavailable" if data["blocked"] or not data["health"]
                 else "In combat" if data["combat"] else "Out of combat")
        summary = {"Character": f"{data['health']}% health  /  {state}"}
        if "facingDegrees" in data:
            summary["Facing"] = f"{data['facingDegrees']:.2f} degrees from +Z toward -X"
            if data["targetAngleDegrees"] is not None:
                summary["Target angle"] = f"{data['targetAngleDegrees']:.1f} degrees off center"
                summary["Line of sight"] = "Unknown"
        if view := data.get("sight"):
            detail = view["reason"]
            if view["distance"] is not None:
                detail += f" at {view['distance']:.1f} units"
            summary["Line of sight"] = f"Predicted {view['state']}  /  {detail}"
        if data["blockedReason"]:
            summary["Check"] = data["blockedReason"]
        elif data["active"]:
            summary["Adventure"] = data["objective"].title()
            summary["Observed"] = preview_context(data)
            if data["objectiveNote"]:
                summary["Check"] = data["objectiveNote"]
            else:
                summary["Controls"] = "Bound" if data["bound"] else "Unavailable"
        else:
            summary["Adventure"] = "No active Instant Adventure"
        if data["done"] is not None and data["total"]:
            summary["Progress"] = f"{data['done']}/{data['total']} shared"
        if data["huntInProgress"] and not data["blockedReason"]:
            summary["Hunt"] = "Already started. A full hunt check requires a zero start."
        elif note := fresh_note(data):
            summary["Fresh start"] = note
        if args.character:
            summary["Player"] = "Matches the requested name and shard"
        term.rows(summary)
        if data["active"]:
            term.line(LEAVE_HINT, code="1;33")
        term.line("Turn IA link off before a separate start.")
    return data


def fresh_note(data: dict) -> str | None:
    """Share the same explanation for an ambiguous zero in both previews."""
    if data.get("active") and data.get("done") == 0 and not data.get("blocked"):
        if data.get("otherObjectivesClear") is False:
            return "Cannot confirm zero on another objective."
        if data.get("otherObjectivesClear") is None:
            return "Update to 0.7.8 and reload the RIFT UI to check all counters."


def _start(args, term):
    """Ctrl+C asks the same child to stop. Keep ownership until it exits."""
    session = launcher.new_session()
    if not args.json:
        term.line("ONE ADVENTURE    /    Real game input    /    Hold F12 to stop", code="1;33")
        term.line("Gameplay automation risks account penalties. Leave IA link off.")
        if args.teleport:
            term.line("Leave the fresh IA travel prompt open. Travel counts toward the time limit.")
        if args.facing:
            term.line("Stationary facing uses a read-only connection to your RIFT character.")
        if args.sight:
            term.line("Local maps predict cover. Unmapped areas use ordinary targeting.")
        term.line("Switch to RIFT within 5 seconds. Click IA link once after the countdown.")
        term.stream.flush()
    options = {}
    if args.fresh:
        options["fresh"] = True
    if args.teleport:
        options["teleport"] = True
    if args.facing:
        options["facing"] = True
    if args.sight:
        options["sight"] = True
    session.start(args.addon or installation.addon_directory(), args.seconds, args.scale,
                  character=args.character, **options)
    previous = None
    display_failed = False
    need_stop = warned = False
    while True:
        try:
            if need_stop:
                try:
                    session.stop()
                    need_stop = False
                except OSError:
                    # A transient write failure must never cause us to
                    # abandon a hidden controller. Retry at the poll rate.
                    if not warned:
                        warned = True
                        Terminal(sys.stderr).line("Could not request stop. Hold F12 in RIFT now. Retrying.",
                                                  code="1;31")
            result = session.poll()
            if result is not None:
                break
            if not args.json and not display_failed:
                if previous is None:
                    term.line("Run   "+session.path.name, code="1;36")
                stage = launcher.stage(session.path)
                if stage.name != previous:
                    previous = stage.name
                    remaining = f" ({stage.remaining} s)" if stage.remaining else ""
                    term.line(stage.title+remaining+"   "+stage.detail)
                    term.stream.flush()
            pause(.12)
        except (KeyboardInterrupt, OSError) as exc:
            # The controller is a separate windowless process. A closed
            # terminal or a user interrupt must not leave it unattended.
            # Signal cancellation and still consume its final receipt.
            display_failed |= isinstance(exc, OSError)
            need_stop = True
    report = result.report(session.path)
    if display_failed:
        raise OSError("Terminal lost. Stop requested. Check ia last for input release.")
    if not args.json:
        term.line()
        _show(report, term)
        term.line(LEAVE_HINT, code="1;33")
    return (0 if result.success else 1), {"run": report}


def run(argv: list[str]) -> int:
    """Return 0 on command success, 1 on a stopped trial, 2 on invalid setup."""
    term = Terminal()
    try:
        args = options(argv)
        if args.command in ("preview", "start", "ui") and not windows():
            raise ValueError("A Windows desktop is required for this command.")
        code = 0
        if args.command in ("last", "history", "status"):
            data = _review(args, term)
            # A faithful replay can still show only partial participation.
            # Keep the evidence in both outputs when the stricter check fails.
            if (args.command == "last" and args.verify_hunt
                    and data["verification"]["allKillStepsMatched"] is not True):
                code = 1
        elif args.command == "research" and (args.outcome is not None or args.since_journal is not None):
            from .results import review
            data = review(args, term)
        elif args.command == "objects":
            from .objects import review
            data = review(args, term)
        elif args.command == "research":
            from .research import review
            data = review(args, term)
        elif args.command == "install-addon":
            from .installer import install
            data = install(args.addon or installation.addon_directory(), update=args.update)
            if not args.json:
                term.line(f"RIFT TAXI    /    Add-on {data['version']}    /    {data['state']}", code="1;32")
                term.rows({"Folder": data["folder"], "Changed": str(data["filesChanged"])})
                if data["backup"]:
                    term.rows({"Backup": data["backup"]})
                term.line("Enable RIFT Taxi in Addons and reload the game UI after an update.")
                term.line(f"Check   {program()} status")
        elif args.command == "practice":
            code, data = _practice(args, term)
        elif args.command == "stop":
            path = runs.stop(args.run_id)
            data = {"requested": True, "id": path.name}
            if not args.json:
                term.line("Stop requested for "+path.name+". Hold F12 in RIFT if needed.")
                term.line(f"Verify release with {program()} ia last {path.name}")
        elif args.command == "preview":
            data = _preview(args, term)
        elif args.command == "start":
            code, data = _start(args, term)
        else:
            from .window import open_window
            return open_window(check=args.check, folder=args.addon)
        if args.json:
            print(json.dumps({"schema": f"taxi.{args.command}/1", **data}, allow_nan=False))
        return code
    except (OSError, ValueError, RuntimeError, ImportError, KeyboardInterrupt) as error:
        message = runs.clean(str(error)) or "Cancelled."
        if "--json" in argv:
            print(json.dumps({"schema": "taxi.error/1", "error": message}))
        else:
            Terminal(sys.stderr).line("RIFT Taxi   "+message, code="1;31")
        return 2
