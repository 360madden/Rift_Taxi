"""Run a local preview, then optionally one supervised RIFT adventure.

    python -m rift_taxi.ia --pid PID --observe NEW_FOLDER
    python -m rift_taxi.ia --trial NEW_FOLDER --character Name@Shard --seconds 300

Run on the game machine with an unobstructed foreground client, ordinary
W/A/D bindings, no active text field, clear terrain and the opt-in grid.
Only --trial can create senders, reposition the cursor and issue inputs.
Hold F12 or create NEW_FOLDER/STOP to interrupt. Private JSON receipts are
exclusive and contain process and location information. No game memory,
network, admin rights or external dependencies are used.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import ntpath
import sys
import time
from dataclasses import asdict
from pathlib import Path

from ..key_observation import Win32KeySnapshot
from ..release_supervisor import ExternalReleaseSupervisor
from ..win32_identity import DesktopCandidate, Win32DesktopProbe, inspect_desktop, sha256_file
from ..win32_input import Win32ScanSender
from ..win32_mouse import Win32MouseSender
from .driver import Driver
from .guard import Guard, Scope, Stop
from .link import Frame, InvalidFrame, fingerprint
from .screen import GridReader


class WindowsControls:
    """Own only W/A/D and the primary mouse button. Never type or send text."""

    # Detect common user takeovers including Esc, Enter, Tab, slash, movement
    # modifiers, the secondary mouse button and either Windows key. Do not
    # log keystrokes. The high bit is current state, not a keyboard hook.
    _manual = (0x1B, 0x0D, 0x09, 0xBF, 0x10, 0x11, 0x12, 0x02, 0x5B, 0x5C,
               0x20, 0x53, 0x51, 0x45, 0x25, 0x26, 0x27, 0x28)

    def __init__(self, stop: Path):
        self.stop_file = stop
        self.keys = Win32KeySnapshot()
        self.keyboard = Win32ScanSender()
        self.mouse = Win32MouseSender()
        self._read = ctypes.WinDLL("user32", use_last_error=True).GetAsyncKeyState
        self._read.argtypes, self._read.restype = [ctypes.c_int], ctypes.c_short
        self._stopped = bool(self._read(0x7B) & 0x8000)

    def pressed(self) -> set[str]:
        result = {k for k, down in self.keys.snapshot().items() if down}
        if self.mouse.left_pressed():
            result.add("MOUSE_LEFT")
        return result

    def stopping(self) -> bool:
        # The low bit of F12 is only a supplementary, conservative stop.
        # It is shared and can be missed. Hold it down or use the STOP file.
        if (self._read(0x7B) & 0x8001 or self.stop_file.exists()
                or any(self._read(vk) & 0x8000 for vk in self._manual)):
            self._stopped = True
        return self._stopped

    def position(self, x: int, y: int) -> bool:
        return self.mouse.position_cursor(x, y)

    def send(self, key: str, down: bool) -> bool:
        sender = self.mouse if key == "MOUSE_LEFT" else self.keyboard
        return sender.send(key, down)


def _check_desktop(expected: DesktopCandidate) -> DesktopCandidate:
    """Rehash RIFT on admission and after shutdown. Never follow a new PID."""
    if (expected.foreground is not True
            or ntpath.basename(expected.executable_path).casefold() != "rift_x64.exe"):
        raise ValueError("a foreground RIFT desktop pin is required")
    return inspect_desktop(expected.pid, expected_executable_path=expected.executable_path,
                           expected_executable_sha256=expected.executable_sha256,
                           expected_start_utc_ticks=expected.start_utc_ticks,
                           expected_window_handle=expected.window_handle,
                           expected_host=expected.host, require_foreground=True)


def _json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2, sort_keys=True, allow_nan=False)


def _preview(screen: GridReader) -> Frame:
    """Obtain two consecutive advancing observations of the same scene."""
    end = time.monotonic()+2.
    previous = None
    while time.monotonic() < end:
        try:
            frame = screen.read()
        except InvalidFrame:
            previous = None
        else:
            if (previous and Scope.from_frame(previous) == Scope.from_frame(frame)
                    and (frame.sequence-previous.sequence) % 65536 == 1
                    and 0 < (frame.clock-previous.clock) % 2**24 <= 25):
                return frame
            previous = frame
        time.sleep(.02)
    raise Stop("no stable Taxi status, check IA link and UI scale")


def observe(args: argparse.Namespace) -> int:
    """Default operation is read-only. No native input object is constructed."""
    if args.pin:
        pin = json.loads(args.pin.read_text(encoding="utf-8"))
        pin.setdefault("observed_monotonic_s", 0.)
        desktop = _check_desktop(DesktopCandidate(**pin))
    elif args.pid:
        api = Win32DesktopProbe()
        process = api.process(args.pid)
        if ntpath.basename(process.executable_path).casefold() != "rift_x64.exe":
            raise ValueError("PID is not RIFT")
        desktop = inspect_desktop(process.pid, api=api,
                                  expected_executable_path=process.executable_path,
                                  expected_executable_sha256=sha256_file(process.executable_path),
                                  expected_start_utc_ticks=process.start_utc_ticks)
    else:
        raise ValueError("observation requires --pin or --pid")
    with GridReader(desktop, args.ui_scale) as screen:
        frame = _preview(screen)
        screen.verify()
        if args.character and fingerprint(args.character) != frame.character:
            raise Stop("unexpected character")
        proof = dict(desktop=asdict(desktop), layout=asdict(screen.layout),
                     scope=asdict(Scope.from_frame(frame)), observed=time.monotonic(),
                     frame=asdict(frame))
    args.observe.mkdir(parents=True, exist_ok=False)
    _json(args.observe/"admission.json", proof)
    print(json.dumps(proof["frame"], sort_keys=True))
    return 0


def _admit(path: Path, character: str, seconds: int) -> tuple[dict, Scope, DesktopCandidate]:
    """Limit the preview to the same local clock epoch and a new run directory."""
    if not character or not 1 <= seconds <= 600:
        raise ValueError("--trial requires --character Name@Shard and 1..600 seconds")
    if (path/"trial").exists() or (path/"STOP").exists():
        raise Stop("preview already consumed or stopped")
    proof = json.loads((path/"admission.json").read_text(encoding="utf-8"))
    scope = Scope(**proof["scope"])
    scope.require(character)
    if not 0 <= time.monotonic()-proof["observed"] <= 90:
        raise Stop("preview has expired")
    desktop = _check_desktop(DesktopCandidate(**proof["desktop"]))
    return proof, scope, desktop


def execute(path: Path, character: str, seconds: int) -> int:
    """Explicitly armed, single-use execution with a private verification trail."""
    proof, scope, desktop = _admit(path, character, seconds)
    out = path/"trial"
    out.mkdir(exist_ok=False)
    result = dict(completed=False, released=False, foreground=False, actions=0)
    driver = None
    with (out/"events.jsonl").open("x", encoding="utf-8") as events:
        def log(event: str, **fields) -> None:
            row = dict(event=event, at=time.monotonic(), **fields)
            events.write(json.dumps(row, allow_nan=False, separators=(",", ":"))+"\n")
            events.flush()

        try:
            with GridReader(desktop, proof["layout"]["scale"]) as screen:
                if asdict(screen.layout) != proof["layout"]:
                    raise Stop("client geometry changed after preview")
                frame = _preview(screen)
                if (Scope.from_frame(frame) != scope or frame.blocked or not frame.health
                        or frame.finished != scope.finished):
                    raise Stop("preview no longer matches an available player and adventure")
                controls = WindowsControls(path/"STOP")
                if controls.stopping() or controls.pressed():
                    raise Stop("stop or user input before admission")
                with ExternalReleaseSupervisor.start_ia_trial(
                    desktop, audit_path=str(out/"release.jsonl"), dry_run=False
                ) as worker:
                    try:
                        start = time.monotonic()
                        if not 0 <= start-proof["observed"] <= 90:
                            raise Stop("preview expired during worker startup")
                        guard = Guard(scope, character, start=start, seconds=seconds)
                        driver = Driver(guard, screen, controls, worker, log)
                        log("start", scope=asdict(scope), deadline=guard.deadline)
                        while True:
                            driver.tick()
                            time.sleep(.023)
                    finally:
                        # Independent STOP precedes even slow final inspection.
                        status = worker.stop()
                        result["released"] = (status["stopped"] is True
                                              and status["possibleHeld"] == []
                                              and not controls.pressed())
                        log("stop", status=status, released=result["released"])
        except Stop as stopped:
            result.update(completed=stopped.completed, reason=str(stopped))
        except (KeyboardInterrupt, Exception) as exc:
            result.update(reason=f"{type(exc).__name__}: {exc}")
        finally:
            if driver:
                result.update(actions=driver.actions, invalid=driver.invalid,
                              selections=driver.pilot.selections, casts=driver.pilot.casts,
                              interactions=driver.pilot.interactions,
                              missed=driver.pilot.missed, recoveries=driver.pilot.nav.recoveries,
                              observedTravel=round(driver.pilot.nav.travelled, 3))
            try:
                result["foreground"] = _check_desktop(desktop).foreground
            except (OSError, RuntimeError, ValueError) as exc:
                result["desktopError"] = str(exc)
            _json(out/"result.json", result)
            print(json.dumps(result, sort_keys=True))
    return 0 if result["completed"] and result["released"] and result["foreground"] else 1


def main(argv: list[str] | None = None) -> int:
    """Exactly one preview or one run. No queueing, chaining or automatic restart."""
    parser = argparse.ArgumentParser(description="Preview the IA link or run one bounded adventure")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--observe", type=Path, metavar="NEW_DIRECTORY")
    mode.add_argument("--trial", type=Path, metavar="PREVIEW_DIRECTORY",
                      help="Enable real movement and mouse input for the observed IA")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--pin", type=Path, help="Expected desktop JSON for observation")
    source.add_argument("--pid", type=int, help="Explicit RIFT process for observation")
    parser.add_argument("--ui-scale", type=float, default=1.)
    parser.add_argument("--character", help="Exact Character@Shard, mandatory for a trial")
    parser.add_argument("--seconds", type=int, default=300, help="Wall time bound, maximum 600")
    args = parser.parse_args(argv)
    try:
        if args.observe:
            return observe(args)
        if args.pin or args.pid or args.ui_scale != 1.:
            raise ValueError("the trial must use its existing preview settings")
        return execute(args.trial, args.character, args.seconds)
    except (OSError, RuntimeError, KeyError, TypeError, ValueError) as exc:
        print(f"RIFT Taxi: {exc}", file=sys.stderr)
        return 2
