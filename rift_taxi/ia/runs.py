"""Inspect private one-adventure records and request cancellation.

Used by the CLI and Tk. Never open the game, execute saved content, replay
input or resolve a user-supplied path outside the managed run directory.
The sole control is a new empty STOP file. Its presence says nothing about
whether the independent worker observed release.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import groupby
import json
import math
from pathlib import Path
import re
import stat
import time

from . import installation

RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{12}")
LIMIT = 16384
_OFFER_HINT = "Check the RIFT prompt and group now. Inactivity can remove you from the IA."


@dataclass(frozen=True)
class Message:
    """A small, presentation-safe subset of one attempt. No actor or PID."""
    title: str
    detail: str
    success: bool = False
    release_unknown: bool = False
    stats: dict[str, int] = field(default_factory=dict)

    def report(self, path: Path) -> dict:
        return dict(id=clean(path.name), title=self.title, detail=self.detail, success=self.success,
                    releaseUnknown=self.release_unknown, stats=self.stats)


def clean(text: object, limit=180) -> str:
    """Suppress terminal escape codes, control characters and huge diagnostics."""
    if not isinstance(text, str):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in text[:512]).split())[:limit]


def uncertain() -> Message:
    return Message("Input release unconfirmed",
                   "Check W, A, D and the left mouse button in RIFT. Review the run files.",
                   release_unknown=True)


def _metrics(data: dict) -> dict[str, int]:
    answer = {}
    for source, keys in (
        (data, ("actions", "selections", "casts", "interactions", "heals", "placements", "recoveries")),
        (data.get("observations", {}), ("playerHits", "objectiveHits", "distinctObjectiveTargets",
                                        "firstDone", "firstTotal", "lastDone", "lastTotal",
                                        "killStepsWithHits")),
    ):
        if not isinstance(source, dict):
            raise ValueError("Unexpected run metrics.")
        for key in keys:
            value = source.get(key)
            if value is not None:
                if type(value) is not int or not 0 <= value < 2**32:
                    raise ValueError("Invalid run count.")
                answer[key] = value
    for part, total in (("objectiveHits", "playerHits"), ("firstDone", "firstTotal"),
                        ("lastDone", "lastTotal")):
        if total in answer and answer.get(part, 0) > answer[total]:
            raise ValueError("Conflicting run counts.")
    if "killStepsWithHits" in answer:
        steps = answer["killStepsWithHits"]
        first, total = answer.get("firstDone"), answer.get("firstTotal")
        last = answer.get("lastDone", -1)
        final = data.get("completed") is True and not data.get("lateQuestEvent") and last+1 == total
        if (first is None or not total or answer.get("lastTotal") != total
                or not first <= last <= total or steps > last-first+int(final)
                or any(steps > answer.get(k, 0)
                       for k in ("objectiveHits", "distinctObjectiveTargets", "casts", "actions"))):
            raise ValueError("Contradictory kill evidence.")
    return answer


def outcome(data: dict, code: int) -> Message:
    """Separate a group event from a cast, personal hits and late credit.

    Older legitimate reports omit admitted or lateQuestEvent. A failed
    child, contradictory fields or unknown release never earns success.
    """
    if not isinstance(data, dict) or type(code) is not int:
        return uncertain()
    try:
        stats = _metrics(data)
    except ValueError:
        return uncertain()
    flags = ("admitted", "completed", "lateQuestEvent", "released", "foreground", "combatAtCompletion")
    if any(type(data[key]) is not bool for key in flags if key in data):
        return uncertain()
    reason = clean(data.get("reason"))
    if data.get("admitted") is False:
        if stats.get("actions") == 0 and data.get("completed") is False and not data.get("lateQuestEvent"):
            return Message("Trial did not start", reason or "Check the game window.")
        return uncertain()
    if data.get("released") is not True:
        return uncertain()
    if data.get("foreground") is not True:
        return Message("Foreground check failed", "Inputs released. Check the RIFT window and player.",
                       stats=stats)
    hits = stats.get("playerHits")
    parts = ["Player hits unknown" if hits is None else f"{hits} player hit" + ("" if hits == 1 else "s")]
    if "firstDone" in stats and stats.get("firstTotal"):
        parts.append(f"start {stats['firstDone']}/{stats['firstTotal']}")
    if "lastDone" in stats and stats.get("lastTotal"):
        parts.append(f"last count {stats['lastDone']}/{stats['lastTotal']}")
    measured = "killStepsWithHits" in data.get("observations", {})
    if "killStepsWithHits" in stats:
        parts.append(f"{stats['killStepsWithHits']}/{stats['firstTotal']} kill steps with hits")
    elif measured:
        parts.append("kill steps unverified")
    parts.append("inputs released")
    detail = "  /  ".join(parts)
    if data.get("combatAtCompletion"):
        detail += "\nRIFT reported combat at the finish. Check before teleporting."
    late = data.get("lateQuestEvent")
    if data.get("completed") is True and not late and stats.get("actions") == 0:
        return Message("Group credit only  /  No input from Taxi", detail, stats=stats)
    if data.get("completed") is True and not late and measured and not stats.get("killStepsWithHits"):
        return Message("Group quest confirmed  /  Kill contribution unverified", detail, stats=stats)
    if code == 0 and data.get("completed") is True and not late and "actions" in stats:
        return Message("Group quest confirmed", detail, True, stats=stats)
    title = "Run stopped  /  Group credit arrived late" if late else "Run stopped"
    return Message(title, (reason or "Check the run files.")+"\n"+detail, stats=stats)


def _plain(path: Path, *, folder=False) -> bool:
    """Reject links and Windows junctions, including parents of writable files."""
    info = path.lstat()
    wanted = stat.S_ISDIR if folder else stat.S_ISREG
    return (wanted(info.st_mode)
            and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate record field.")
        result[name] = value
    return result


def _invalid(value):
    raise ValueError("Non-finite number in run record.")


def _decode(payload: bytes) -> dict:
    if len(payload) > LIMIT:
        raise ValueError("Oversized run record.")
    data = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid)
    if not isinstance(data, dict):
        raise ValueError("Expected a run record.")
    return data


def record(path: Path) -> dict:
    """Bound even a growing receipt. Do not open devices or follow links."""
    if not _plain(path):
        raise ValueError("Expected an ordinary run file.")
    with path.open("rb") as stream:
        return _decode(stream.read(LIMIT+1))


def records(path: Path):
    """Stream a bounded trial log with the same checks as a single receipt."""
    if not _plain(path):
        raise ValueError("Expected an ordinary trial log.")
    # At most ten minutes of 10 Hz publication and 600 issued inputs.
    with path.open("rb") as stream:
        for _ in range(24_000):
            line = stream.readline(LIMIT+1)
            if not line:
                return
            if not line.endswith(b"\n") or stream.tell() > 16*1024*1024:
                break
            yield _decode(line)
    raise ValueError("Incomplete or oversized trial log.")


def directory(run_id: str) -> Path:
    if not RUN_ID.fullmatch(run_id):
        raise ValueError("Use a run ID from ia history, not a path.")
    root = installation.run_directory()
    path = root/run_id
    if not _plain(root, folder=True) or not _plain(path, folder=True) or path.resolve().parent != root.resolve():
        raise ValueError("Unsafe run folder.")
    return path


def _started(path: Path) -> float:
    """Break a same-second tie using the child's UTC clock when available."""
    try:
        value = record(path/"launch.json").get("utc")
        if type(value) in (float, int) and math.isfinite(value) and value >= 0:
            return value
    except (ValueError, OSError, OverflowError, RecursionError):
        pass
    return 0.


def recent():
    """Newest UTC run names first. Never use untrusted directory names as paths."""
    root = installation.run_directory()
    if not root.exists():
        return
    if not _plain(root, folder=True):
        raise ValueError("Check the run folder. Links are unsupported.")
    names = sorted((p.name for p in root.iterdir() if RUN_ID.fullmatch(p.name)), reverse=True)
    # UUID suffixes prevent collisions but cannot determine order. Only
    # read additional receipts if multiple paths share a wall-clock second.
    for _, group in groupby(names, key=lambda name: name[:15]):
        paths = []
        for name in group:
            try:
                paths.append(directory(name))
            except (OSError, ValueError, RuntimeError):
                continue
        if len(paths) > 1:
            paths.sort(key=_started, reverse=True)
        yield from paths


def pending(path: Path) -> bool:
    """Identify recent unfinished launches, never assume a process is alive.

    Require both clocks. A reboot, an implausible timestamp, a completed
    process or a receipt from an old day must not select the stop target.
    """
    try:
        if (path/"exit.json").exists() or (path/"trial"/"result.json").exists():
            return False
        info = record(path/"launch.json")
        duration = info["seconds"]
        if type(duration) is not int or not 1 <= duration <= 600:
            return False
        ages = [current-info[key] for current, key in
                ((time.monotonic(), "started"), (time.time(), "utc"))
                if type(info[key]) in (int, float) and math.isfinite(info[key])]
        return (len(ages) == 2 and abs(ages[0]-ages[1]) < 5
                and all(0 <= age < duration+120 for age in ages))
    except (KeyError, TypeError, OSError, OverflowError, RecursionError, ValueError):
        return False


def _travel_stop(path: Path, trial: Path, error: str) -> Message | None:
    """A departure click can precede a STOP or failed admission by many seconds."""
    travel = path/"travel"
    if not _plain(travel, folder=True):
        return uncertain()
    data = record(travel/"result.json")
    flags = tuple(data.get(k) for k in ("attempted", "clicked", "arrived", "released"))
    if not all(type(v) is bool for v in flags):
        return uncertain()
    attempted, clicked, arrived, released = flags
    if (attempted and not released) or (clicked and not attempted) or (arrived and not clicked):
        return uncertain()
    if trial.exists():
        return None if arrived and "lostZero" not in data else uncertain()
    reason = clean(data.get("reason")) or clean(error)
    if arrived:
        return Message("Arrived in RIFT  /  Trial did not start",
                       "Teleport released. Check your position and group. "+reason)
    if attempted:
        action = "Teleport clicked" if clicked else "Teleport attempted"
        return Message("IA arrival unconfirmed",
                       action+". Button released. Check the RIFT prompt and group now. "+reason)
    # A technical stop does not close RIFT's question or leave the
    # party. Keep the time-sensitive decision visible alongside the cause.
    return Message("No teleport click", _OFFER_HINT+("\n"+reason if reason else ""))


def read_run(path: Path, *, code: int | None = None, error: str = "") -> Message:
    """Use the same evidence priority at process exit and in later reviews."""
    try:
        if not _plain(path, folder=True):
            return uncertain()
        if code is None and (path/"exit.json").exists():
            ended = record(path/"exit.json")
            code, error = ended.get("code"), clean(ended.get("reason"))
            if type(code) is not int:
                return uncertain()
        trial = path/"trial"
        if code is None and pending(path):
            if (path/"STOP").exists():
                return Message("Stop requested", "Awaiting input release. Hold F12 in RIFT.")
            return Message("Run pending", "Awaiting a final report. Hold F12 in RIFT to stop.")
        travelled = (path/"travel").exists()
        if travelled:
            if message := _travel_stop(path, trial, error):
                return message
        elif (path/"departure.json").exists() and trial.exists():
            return uncertain()
        if not trial.exists():
            if code is None:
                return Message("No final report", "No trial record. Check RIFT before starting again.")
            if (path/"STOP").exists():
                error = "Launch cancelled before game input."
            reason = clean(error) or "Check the IA link and game window."
            # In managed mode a failed zero check can precede even the
            # departure preview. Intent warrants a warning, never credit.
            launch = path/"launch.json"
            if launch.exists() and record(launch).get("teleport") is True:
                reason = _OFFER_HINT+"\n"+reason
            return Message("Trial did not start", reason)
        if not _plain(trial, folder=True):
            return uncertain()
        result = record(trial/"result.json")
        # A managed launch still needs the parent's exit receipt. If the
        # parent crashed, never promote this result to success by age.
        # Original single-run receipts predate the launch and exit files.
        if code is None and RUN_ID.fullmatch(path.name) and (path/"launch.json").exists():
            report = outcome(result, 1)
            if report.release_unknown or not report.stats:
                return report
            return Message("Controller exit unconfirmed", "Check again for the final result.\n"+report.detail,
                           stats=report.stats)
        report = outcome(result, code if code is not None else 0)
        if travelled and not report.release_unknown:
            return Message(report.title, "Teleport released. Arrival recorded.\n"+report.detail,
                           report.success, stats=report.stats)
        return report
    except (OSError, ValueError, RecursionError):
        return uncertain()


def request_stop(path: Path):
    """Only signal the child. Never terminate it or mutate an existing file."""
    if not _plain(path, folder=True):
        raise OSError("Invalid run directory.")
    marker = path/"STOP"
    try:
        with marker.open("xb"):
            pass
    except FileExistsError:
        if not _plain(marker):
            raise OSError("Unsafe STOP marker.")


def stop(run_id: str | None) -> Path:
    """Refuse to guess between two simultaneous launch windows."""
    if run_id is not None:
        path = directory(run_id)
    else:
        candidates = [p for p in recent() if pending(p)]
        if len(candidates) > 1:
            raise ValueError("Multiple unfinished runs. Use ia stop RUN_ID or hold F12 in RIFT.")
        if not candidates:
            raise ValueError("No recent unfinished launch. Hold F12 in RIFT if needed.")
        path = candidates[0]
    if not pending(path):
        raise ValueError("That run already ended or is too old. Hold F12 in RIFT if needed.")
    request_stop(path)
    return path
