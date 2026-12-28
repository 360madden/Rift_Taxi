"""Run a local preview, then optionally one supervised RIFT adventure.

    python -m rift_taxi.ia --start-current NEW_FOLDER --seconds 300

Or use a separate read-only preview and trial.

    python -m rift_taxi.ia --observe NEW_FOLDER
    python -m rift_taxi.ia --trial NEW_FOLDER --character Name@Shard --seconds 300

Run on the game machine with an unobstructed foreground client, ordinary
W/A/D bindings, no active text field, clear terrain and the opt-in grid.
Only --trial and --start-current can create senders and issue inputs.
Hold F12 or create NEW_FOLDER/STOP to interrupt. Private JSON receipts are
exclusive and contain process and location information. Only explicit
--facing opens a read-only session on a known client. No writes to the
game, admin rights, network or external dependencies are used.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import math
import ntpath
import os
import stat
import sys
import threading
import time
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path

from ..ability_facing import IA_FACING_BUILD
from ..key_observation import Win32KeySnapshot
from ..native_memory import ProcessPin, ReadOnlyNativeSession
from ..release_supervisor import ExternalReleaseSupervisor
from ..win32_identity import DesktopCandidate, Win32DesktopProbe, inspect_desktop, sha256_file
from ..win32_input import Win32ScanSender
from ..win32_mouse import Win32MouseSender
from . import sight_map
from .cover import SightGuide
from .driver import Driver
from .facing import Facing
from .guard import Guard, Scope, Stop, health_stop, require_zero
from .link import Frame, InvalidFrame, Point, fingerprint
from .navigation import ApproachStop
from .policy import COMBAT_TIMING, unsupported_objective
from .screen import GridReader


def _watch_launcher(fd: int) -> threading.Event:
    """Latch cancellation on loss of the private launcher's write handle.

    Neither a PID nor a timestamp is a liveness guarantee. The pipe has
    just one writer and carries no commands. Read a single byte on a
    separate thread so a blocked or absent GUI cannot stall key release.
    EOF, unexpected data and read failure are all terminal. Unbuffered
    os.read avoids holding a Python buffered stream lock during shutdown.
    """
    if not stat.S_ISFIFO(os.fstat(fd).st_mode):
        raise ValueError("Expected a launcher pipe.")
    lost = threading.Event()

    def watch():
        try:
            os.read(fd, 1)
        except OSError:
            pass
        finally:
            lost.set()

    threading.Thread(target=watch, daemon=True, name="TaxiLauncherWatch").start()
    return lost


class InputState:
    """Read-only checks for cancellation and the operator's launch gesture."""

    # Detect common user takeovers including Esc, Enter, Tab, slash, movement
    # modifiers, the secondary mouse button and either Windows key. Do not
    # log keystrokes. The high bit is current state, not a keyboard hook.
    _manual = (0x1B, 0x0D, 0x09, 0xBF, 0x10, 0x11, 0x12, 0x02, 0x5B, 0x5C,
               0x20, 0x53, 0x51, 0x45, 0x25, 0x26, 0x27, 0x28)

    def __init__(self, stop: Path, launcher_lost: threading.Event | None = None):
        self.stop_file = stop
        self.launcher_lost = launcher_lost
        self.keys = Win32KeySnapshot()
        self._read = ctypes.WinDLL("user32", use_last_error=True).GetAsyncKeyState
        self._read.argtypes, self._read.restype = [ctypes.c_int], ctypes.c_short
        self._stopped = bool(self._read(0x7B) & 0x8000)

    def pressed(self) -> set[str]:
        result = {k for k, down in self.keys.snapshot().items() if down}
        if self._read(0x01) & 0x8000:
            result.add("MOUSE_LEFT")
        return result

    def stopping(self) -> bool:
        # The low bit of F12 is only a supplementary, conservative stop.
        # It is shared and can be missed. Hold it down or use the STOP file.
        if ((self.launcher_lost is not None and self.launcher_lost.is_set())
                or self._read(0x7B) & 0x8001 or self.stop_file.exists()
                or any(self._read(vk) & 0x8000 for vk in self._manual)):
            self._stopped = True
        return self._stopped


class WindowsControls(InputState):
    """Own only W/A/D and the primary mouse button. Never type or send text."""

    def __init__(self, stop: Path, launcher_lost: threading.Event | None = None):
        super().__init__(stop, launcher_lost)
        self.keyboard = Win32ScanSender()
        self.mouse = Win32MouseSender()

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


def _preview(screen: GridReader, pointer: tuple[int, int] | None = None, *,
             stationary: Point | None = None, fresh: bool = False) -> Frame:
    """Obtain two consecutive advancing observations of the same scene."""
    end = time.monotonic()+2.
    previous = None
    opening = None
    while time.monotonic() < end:
        if pointer is not None and screen.cursor() != pointer:
            raise Stop("manual pointer movement during preview")
        try:
            frame = screen.read()
        except InvalidFrame:
            previous = None
        else:
            # A launch cannot wait through a death and acquire a later
            # healthy frame. Read-only preview still reports either state.
            if pointer is not None and (reason := health_stop(frame)):
                raise Stop(reason)
            # The first half of the pair may already show progress.
            # Do not replace it with a later zero, even across a torn grid.
            if fresh:
                opening = opening or frame
                require_zero(frame, opening)
                # A stable pair after a link reload or party transition
                # cannot attest to the zero seen on the original actor.
                if Scope.from_frame(frame) != Scope.from_frame(opening):
                    raise Stop("player, link, zone or adventure changed during the fresh preview")
            # A read-only observation can follow a moving player. An
            # active launch must start at rest, including the interval
            # between the operator's click and the identity recheck.
            if pointer is not None:
                if stationary is None:
                    stationary = frame.position
                elif not math.dist(stationary, frame.position) <= Guard.max_idle_displacement:
                    raise Stop("uncommanded movement during preview")
            if (previous and Scope.from_frame(previous) == Scope.from_frame(frame)
                    and (frame.sequence-previous.sequence) % 65536 == 1
                    and 0 < (frame.clock-previous.clock) % 2**24 <= 25):
                return frame
            previous = frame
        time.sleep(.02)
    raise Stop("no stable Taxi status, close windows covering the grid and check IA link and UI scale")


def _select_desktop(args: argparse.Namespace) -> DesktopCandidate:
    """Discover only the current foreground client unless explicitly pinned."""
    if args.pin:
        pin = json.loads(args.pin.read_text(encoding="utf-8"))
        pin.setdefault("observed_monotonic_s", 0.)
        return _check_desktop(DesktopCandidate(**pin))
    api = Win32DesktopProbe()
    pid, hwnd = api.foreground_owner() if args.pid is None else (args.pid, None)
    if pid <= 0:
        raise ValueError("invalid RIFT PID")
    process = api.process(pid)
    if ntpath.basename(process.executable_path).casefold() != "rift_x64.exe":
        raise ValueError("the selected foreground process is not RIFT")
    return inspect_desktop(pid, api=api, expected_window_handle=hwnd,
                           expected_executable_path=process.executable_path,
                           expected_executable_sha256=sha256_file(process.executable_path),
                           expected_start_utc_ticks=process.start_utc_ticks)


def read_current(scale: float = 1.) -> Frame:
    """Read two matching frames without a sender or a reusable trial receipt."""
    desktop = _select_desktop(argparse.Namespace(pin=None, pid=None))
    with GridReader(desktop, scale) as screen:
        frame = _preview(screen)
        screen.verify()
        return frame


def read_facing(scale: float = 1.) -> tuple[Frame, float]:
    """One input-free facing preview, checked against two current grid reads."""
    desktop = _select_desktop(argparse.Namespace(pin=None, pid=None))
    with GridReader(desktop, scale) as screen, ExitStack() as resources:
        frame = _preview(screen)
        _, sample = _stationary_reader(resources, desktop, frame)
        latest = screen.read()
        screen.verify()
        if Scope.from_frame(frame) != Scope.from_frame(latest):
            raise Stop("player or adventure changed during facing preview")
        return latest, sample.course(latest, desktop.executable_sha256, time.monotonic())


def _switch_delay(path: Path, launcher_lost: threading.Event | None = None) -> None:
    """Give the operator time to switch from a terminal to the intended game.

    There is exactly one foreground lookup afterwards. A wrong window
    cancels the command instead of waiting for the next login or switch.
    """
    print("Switch to RIFT within 5 seconds. Leave IA link off. In 5 to 30 seconds, "
          "click IA link once to start this adventure. Hold F12 to stop.", flush=True)
    end = time.monotonic()+5
    while time.monotonic() < end:
        if (launcher_lost is not None and launcher_lost.is_set()) or (path/"STOP").exists():
            raise Stop("cancelled before foreground check")
        time.sleep(.05)


def _await_link(screen: GridReader, path: Path, *, announce=False,
                launcher_lost: threading.Event | None = None) -> None:
    """Observe one deliberate click from the operator before acquiring input.

    A grid already visible at startup cannot start play. A click outside
    the toggle, a drag, timeout or loss of the foreground cancels. A real
    live grid and two advancing samples are independently required next.
    """
    state = InputState(path/"STOP", launcher_lost)
    deadline = time.monotonic()+25
    held = None
    saw_off = False
    if state.pressed():
        raise Stop("release controls before starting the link")
    while time.monotonic() < deadline:
        screen.verify()
        if state.stopping():
            raise Stop("launch cancelled")
        keys = state.pressed()
        if keys or held is not None:
            if not saw_off:
                raise Stop("click started before checking the IA link")
            if (keys - {"MOUSE_LEFT"} or not screen.over_link()
                    or held is not None and time.monotonic()-held > 1.5):
                raise Stop("expected a single IA link click")
            if not keys:
                return
            if held is None:
                held = time.monotonic()
        else:
            try:
                screen.read()
            except InvalidFrame:
                # Absence of a grid can mean the link is off or obscured.
                # It is never sufficient to arm. The gesture and a real,
                # fresh, stable packet are both required afterwards.
                if not saw_off and announce:
                    # Publish readiness only after the game owns the
                    # foreground and the link has first been observed off.
                    _json(path/"link.json", {"deadline": deadline})
                saw_off = True
            else:
                raise Stop("turn off the existing IA link before launching")
        time.sleep(.012)
    raise Stop("no IA link click during launch window")


def _stationary_reader(stack: ExitStack, desktop: DesktopCandidate, frame: Frame):
    """Open one pinned self-only reader and verify it before further setup.

    Reopen after a teleport. The old zone's reader and its last heading
    do not follow the player through loading or across trials.
    """
    if desktop.executable_sha256 != IA_FACING_BUILD or not desktop.foreground:
        raise Stop("Stationary facing requires the supported foreground RIFT build")
    pin = ProcessPin(desktop.pid, desktop.start_utc_ticks, desktop.executable_path, IA_FACING_BUILD)
    source = stack.enter_context(ReadOnlyNativeSession.open(pin))

    def sample():
        return Facing.read(source)

    initial = sample()
    initial.course(frame, desktop.executable_sha256, time.monotonic())
    return sample, initial


def observe(args: argparse.Namespace, *, launcher_lost: threading.Event | None = None) -> tuple[int, int] | None:
    """Capture a read-only preview. Carry a launch gesture only in memory."""
    pointer = None
    path = args.start_current or args.observe
    if args.start_current:
        path.mkdir(parents=True, exist_ok=False)
        # Observe the child's clock, not when the launcher called Popen.
        # Windows process startup can exceed the entire switch countdown.
        # Record intent before the gesture. An early refusal can leave
        # an unanswered offer even without a departure or travel receipt.
        _json(path/"launch.json", {"started": time.monotonic(), "utc": time.time(),
                                  "seconds": args.seconds, "teleport": args.teleport})
        _switch_delay(path, launcher_lost)
    desktop = _select_desktop(args)
    with GridReader(desktop, args.ui_scale) as screen:
        if args.start_current:
            _await_link(screen, path, announce=True, launcher_lost=launcher_lost)
            pointer = screen.cursor()
            _json(path/"clicked.json", {"at": time.monotonic()})
        # A separate departure preview is only valid for a zero-start
        # teleport. Apply the same check from its very first good sample.
        # Ordinary read-only observations can still show partial progress.
        frame = _preview(screen, pointer, fresh=args.teleport or args.fresh)
        screen.verify()
        if args.character and fingerprint(args.character) != frame.character:
            raise Stop("unexpected character")
        proof = dict(desktop=asdict(desktop), layout=asdict(screen.layout),
                     scope=asdict(Scope.from_frame(frame)), observed=time.monotonic(),
                     frame=asdict(frame))
        if args.facing and not args.start_current:
            with ExitStack() as resources:
                _, initial = _stationary_reader(resources, desktop, frame)
                screen.verify()
                proof["facing"] = asdict(initial)
    if not args.start_current:
        path.mkdir(parents=True, exist_ok=False)
    # Read-only travel previews cannot authorize an ordinary movement run.
    _json(path/("departure.json" if args.teleport else "admission.json"), proof)
    print(json.dumps(proof["frame"], sort_keys=True))
    return pointer


def _admit(path: Path, character: str | None, seconds: int, *,
           current: bool = False, departure: bool = False) -> tuple[dict, Scope, DesktopCandidate]:
    """Limit the preview to the same local clock epoch and a new run directory."""
    if (current is not True and not character) or (current and character is not None):
        raise ValueError("select either --character Name@Shard or --current-character")
    if type(seconds) is not int or not 1 <= seconds <= 600:
        raise ValueError("trial duration must be 1..600 seconds")
    if (path/"trial").exists() or (path/"STOP").exists():
        raise Stop("preview already consumed or stopped")
    if departure and ((path/"travel").exists() or (path/"admission.json").exists()):
        raise Stop("departure already consumed")
    proof = json.loads((path/("departure.json" if departure else "admission.json")).read_text(encoding="utf-8"))
    scope = Scope(**proof["scope"])
    # Cross-check receipt fields for inconsistency. The file cannot
    # grant authority by itself. Recheck against fresh samples in execute.
    scope.require(Frame(**proof["frame"]))
    if not current:
        scope.require(character)
    if not 0 <= time.monotonic()-proof["observed"] <= 90:
        raise Stop("preview has expired")
    desktop = _check_desktop(DesktopCandidate(**proof["desktop"]))
    return proof, scope, desktop


def _travel(path: Path, character: str | None, seconds: int, *, current: bool, facing: bool = False,
            sight: bool = False,
            launch_pointer: tuple[int, int] | None, launcher_lost: threading.Event | None) -> int:
    """Consume one departure ticket. Only a real arrival creates a normal trial."""
    from .teleport import Crossing

    proof, scope, desktop = _admit(path, character, seconds, current=current, departure=True)
    first = Frame(**proof["frame"])
    require_zero(first, first)
    # Charge verification to this same trip. Recheck the stationary
    # preview and offer after disk access, before any input worker.
    start = time.monotonic()
    if sight:
        if desktop.executable_sha256 != IA_FACING_BUILD:
            raise Stop("Local sight predictions require the supported RIFT build 1185")
        sight_map.check_installation()
    out = path/"travel"
    out.mkdir(exist_ok=False)
    deadline = start+seconds
    result = dict(started=start, deadline=deadline, attempted=False, clicked=False, arrived=False, released=False)
    try:
        with GridReader(desktop, proof["layout"]["scale"]) as screen:
            if asdict(screen.layout) != proof["layout"]:
                raise Stop("RIFT layout changed before travel")
            pointer = screen.cursor() if launch_pointer is None else launch_pointer
            frame = _preview(screen, pointer, stationary=first.position, fresh=True)
            scope.require(frame)
            require_zero(frame, first)
            if reason := unsupported_objective(frame):
                raise Stop(reason)
            if facing:
                # Refuse an unsupported build before leaving the origin.
                with ExitStack() as resources:
                    _stationary_reader(resources, desktop, frame)
            controls = WindowsControls(path/"STOP", launcher_lost)
            trip = Crossing(screen, controls, frame, pointer, deadline)
            offer, pixels = trip.identify()
            trip.check_origin()
            with ExternalReleaseSupervisor.start_ia_trial(
                desktop, audit_path=str(out/"release.jsonl"), dry_run=False,
                check_startup=trip.check_origin,
            ) as worker:
                try:
                    trip.press(worker, offer, pixels)
                    result.update(clicked=True, clickedAt=time.monotonic())
                finally:
                    result["attempted"] = trip.attempted
                    result["hoverVerified"] = trip.hover_verified
                    status = worker.stop()
                    result["released"] = (status.get("stopped") is True
                                          and status.get("possibleHeld") == []
                                          and not controls.pressed())
            if not result["released"]:
                raise Stop("IA travel release unconfirmed")
            # No release worker or held input during loading. The arrival
            # ticket is new. Do not mutate or relax the origin's zone guard.
            # Shared progress can invalidate the fresh start after the
            # mouse is up. Preserve the destination and first changed
            # sample even on that stop. Never issue a movement ticket
            # from these diagnostic fields or restart the travel clock.
            try:
                arrived = trip.arrive()
            finally:
                if trip.lost_zero is not None:
                    result["lostZero"] = asdict(trip.lost_zero)
                if trip.landing is not None:
                    result.update(arrived=True, arrivedAt=time.monotonic(), prior=asdict(trip.prior),
                                  origin=asdict(frame), landing=asdict(trip.landing),
                                  distance=round(math.dist(first.position, trip.landing.position), 3))
            proof.update(scope=asdict(Scope.from_frame(arrived)), observed=time.monotonic(),
                         frame=asdict(arrived), teleport=True)
            proof.pop("facing", None)
            _json(path/"admission.json", proof)
    except (KeyboardInterrupt, Exception) as exc:
        result["reason"] = str(exc) or type(exc).__name__
        raise
    finally:
        _json(out/"result.json", result)
        print(json.dumps(result, sort_keys=True), flush=True)
    # Rehash the executable, recheck layout and acquire a separate input
    # worker at the destination. Time spent loading is charged to this run.
    return execute(path, character, seconds, current=current, fresh=True, launch_pointer=trip.pointer,
                   launcher_lost=launcher_lost, deadline=deadline, facing=facing, sight=sight)


def execute(path: Path, character: str | None, seconds: int, *, current: bool = False,
            fresh: bool = False, facing: bool = False, sight: bool = False,
            deadline: float | None = None,
            launch_pointer: tuple[int, int] | None = None,
            launcher_lost: threading.Event | None = None) -> int:
    """Explicitly armed, single-use execution with a private verification trail."""
    if deadline is None and (path/"travel").exists():
        raise Stop("a travel arrival cannot be restarted with a new deadline")
    proof, scope, desktop = _admit(path, character, seconds, current=current)
    opening = Frame(**proof["frame"]) if fresh else None
    if opening is not None:
        require_zero(opening, opening)
    out = path/"trial"
    out.mkdir(exist_ok=False)
    result = dict(admitted=False, completed=False, lateQuestEvent=False, released=False,
                  foreground=False, actions=0, combatTiming=COMBAT_TIMING)
    driver = None
    with (out/"events.jsonl").open("x", encoding="utf-8") as events:
        def log(event: str, **fields) -> None:
            row = dict(event=event, at=time.monotonic(), **fields)
            events.write(json.dumps(row, allow_nan=False, separators=(",", ":"))+"\n")
            events.flush()

        try:
            # Load only the admitted destination before observing the
            # current scene. A slow disk must not age an actionable frame
            # or stall a lease. The proof cannot select an input file.
            guide = None
            if sight:
                if desktop.executable_sha256 != IA_FACING_BUILD:
                    raise Stop("Local sight predictions require the supported RIFT build 1185")
                layer = sight_map.load(scope.zone, tuple(proof["frame"]["position"]))
                guide = SightGuide(layer, scope.zone)
            with GridReader(desktop, proof["layout"]["scale"]) as screen, ExitStack() as resources:
                if asdict(screen.layout) != proof["layout"]:
                    raise Stop("client geometry changed after preview")
                # For a single-command launch, retain the point at which
                # the operator released the toggle even across rehashing
                # and reopening the screen. Separate previews are inert.
                pointer = screen.cursor() if launch_pointer is None else launch_pointer
                stationary = tuple(proof["frame"]["position"]) if launch_pointer is not None else None
                frame = _preview(screen, pointer, stationary=stationary, fresh=fresh)
                if (Scope.from_frame(frame) != scope or frame.blocked or not frame.health
                        or frame.finished != scope.finished):
                    raise Stop("preview no longer matches an available player and adventure")
                if opening is not None:
                    require_zero(frame, opening)
                if reason := unsupported_objective(frame):
                    raise Stop(reason)
                if launcher_lost is not None and launcher_lost.is_set():
                    raise Stop("launcher disconnected before admission")
                sensor = _stationary_reader(resources, desktop, frame)[0] if facing else None
                controls = WindowsControls(path/"STOP", launcher_lost)
                if controls.stopping() or controls.pressed():
                    raise Stop("stop or user input before admission")
                start = time.monotonic()
                remaining = seconds if deadline is None else min(seconds, deadline-start)
                if remaining < 1:
                    raise Stop("trial expired during travel")
                guard = Guard(scope, frame if current else character, start=start, seconds=remaining,
                              fresh=opening)
                guard.accept(frame, start)

                def check_startup() -> None:
                    # Startup consumes the trial budget. Monitor identity,
                    # focus and manual takeover while the independent
                    # process has no reservations. An event during this
                    # phase belongs to the group, outside the active run.
                    if controls.stopping() or controls.pressed() or screen.cursor() != pointer:
                        raise Stop("operator input during worker startup")
                    if not 0 <= time.monotonic()-proof["observed"] <= 90:
                        raise Stop("preview expired during worker startup")
                    current_frame = screen.read()
                    if Scope.from_frame(current_frame) != scope:
                        raise Stop("player or adventure changed during worker startup")
                    guard.accept(current_frame, time.monotonic())

                check_startup()
                with ExternalReleaseSupervisor.start_ia_trial(
                    desktop, audit_path=str(out/"release.jsonl"), dry_run=False,
                    check_startup=check_startup,
                ) as worker:
                    try:
                        # Driver reads the cursor when constructed. Compare
                        # it with the original preview before authorizing
                        # the first tick, including that final handover.
                        driver = Driver(guard, screen, controls, worker, log, facing=sensor, sight=guide)
                        check_startup()
                        # Require two new updates after worker readiness.
                        # A first tick can repeat this last startup sample.
                        # Replay must preserve its age and confirmation gate.
                        guard.gap(time.monotonic())
                        result["admitted"] = True
                        log("start", scope=asdict(scope), deadline=guard.deadline, facing=facing,
                            startup=dict(frame=asdict(guard.last), observed=guard.last_change),
                            sight=sight_map.PIN if sight else None, combatTiming=COMBAT_TIMING)
                        while True:
                            driver.tick()
                            time.sleep(.023)
                    except ApproachStop as stopped:
                        # Preserve this terminal reason even if group credit
                        # arrives immediately after a safety cutoff.
                        result["reason"] = str(stopped)
                    finally:
                        # Independent STOP precedes even slow final inspection.
                        status = worker.stop()
                        result["released"] = (status["stopped"] is True
                                              and status["possibleHeld"] == []
                                              and not controls.pressed())
                        log("stop", status=status, released=result["released"])
                # Only the handled movement stop reaches this point. The
                # release worker has exited and there is no path to tick().
                if driver and result["released"]:
                    event = driver.observe_settlement()
                    if event is not None:
                        result["lateQuestEvent"] = True
                        log("lateQuestEvent", sequence=event.sequence, clock=event.clock,
                            completed=event.completed, finished=event.finished)
        except Stop as stopped:
            result.update(completed=stopped.completed, reason=str(stopped))
        except (KeyboardInterrupt, Exception) as exc:
            result.update(reason=f"{type(exc).__name__}: {exc}")
        finally:
            if driver:
                if driver.pilot.sight:
                    result["sight"] = driver.pilot.sight.summary()
                if result["completed"] and driver.observations.combat_at_completion is not None:
                    result["combatAtCompletion"] = driver.observations.combat_at_completion
                result.update(actions=driver.actions, invalid=driver.invalid,
                              observations=driver.observations.summary(completed=result["completed"]),
                              selections=driver.pilot.selections, casts=driver.pilot.casts,
                              interactions=driver.pilot.interactions,
                              heals=driver.pilot.heals, placements=driver.pilot.placements,
                              missed=driver.pilot.missed, recoveries=driver.pilot.nav.recoveries,
                              observedTravel=round(driver.pilot.nav.travelled, 3))
            try:
                result["foreground"] = _check_desktop(desktop).foreground
            except (OSError, RuntimeError, ValueError) as exc:
                result["desktopError"] = str(exc)
            _json(out/"result.json", result)
            print(json.dumps(result, sort_keys=True))
    return 0 if (result["completed"] and result["actions"] > 0
                 and result["observations"].get("killStepsWithHits", 1)
                 and result["released"] and result["foreground"]) else 1


def _check_release_entrypoint() -> None:
    """Refuse an unspawnable script before waiting for the link or taking a ticket.

    With spawn, Python reopens the parent's script in the child. A piped
    program can read the link and still fail at this step. Module launches
    use the module name instead. A command string has no file to reopen.
    """
    main = sys.modules["__main__"]
    if getattr(getattr(main, "__spec__", None), "name", None) or getattr(sys, "frozen", False):
        return
    filename = getattr(main, "__file__", None)
    if filename is None:
        return
    try:
        available = Path(filename).is_file()
    except (OSError, ValueError):
        available = False
    if not available:
        raise Stop("The release worker cannot reopen this script. "
                   "Use python -m rift_taxi.ia from a terminal or a saved Python launcher.")


def main(argv: list[str] | None = None) -> int:
    """Exactly one preview or one run. No queueing, chaining or automatic restart."""
    parser = argparse.ArgumentParser(
        description="Advanced IA controls. For everyday use run python -m rift_taxi ia.",
        allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--observe", type=Path, metavar="NEW_DIRECTORY",
                      help="Read the visible IA link and save a single-use preview. No input.")
    mode.add_argument("--trial", type=Path, metavar="PREVIEW_DIRECTORY",
                      help="Enable real movement and mouse input for the observed IA")
    mode.add_argument("--start-current", type=Path, metavar="NEW_DIRECTORY",
                      help="Switch to RIFT, then click IA link once to start real input on this character")
    parser.add_argument("--watch-launcher", action="store_true",
                        help="For the local launcher only. Require its cancellation pipe.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--pin", type=Path, help="Expected desktop JSON for observation")
    source.add_argument("--pid", type=int, help="Explicit RIFT process for observation")
    parser.add_argument("--ui-scale", type=float, default=1.)
    owner = parser.add_mutually_exclusive_group()
    owner.add_argument("--character", help="Pin an exact Character@Shard")
    owner.add_argument("--current-character", action="store_true",
                       help="Bind --trial to the exact player and actor from the preview")
    parser.add_argument("--seconds", type=int, default=300, help="Wall time bound, maximum 600")
    parser.add_argument("--fresh", action="store_true",
                        help="Require a counted IA at zero through the first action")
    parser.add_argument("--teleport", action="store_true",
                        help="Expect a fresh IA travel question. With --observe only save a departure preview.")
    parser.add_argument("--facing", action="store_true",
                        help="Use the read-only player orientation on the supported build 1185 client.")
    parser.add_argument("--sight", action="store_true",
                        help="Check local static cover on build 1185. Load the destination after travel.")
    args = parser.parse_args(argv)
    try:
        if args.fresh and args.observe:
            raise ValueError("--fresh applies to a run")
        if args.watch_launcher and not args.start_current:
            raise ValueError("--watch-launcher applies only to --start-current")
        if args.current_character and not args.trial:
            raise ValueError("--current-character applies only to --trial")
        if args.trial or args.start_current:
            _check_release_entrypoint()
        if args.start_current:
            if not 1 <= args.seconds <= 600:
                raise ValueError("trial duration must be 1..600 seconds")
            lost = _watch_launcher(0) if args.watch_launcher else None
            pointer = observe(args, launcher_lost=lost)
            if args.teleport:
                return _travel(args.start_current, args.character, args.seconds,
                               current=args.character is None, launch_pointer=pointer, launcher_lost=lost,
                               facing=args.facing, sight=args.sight)
            return execute(args.start_current, args.character, args.seconds,
                           current=args.character is None, launch_pointer=pointer, launcher_lost=lost,
                           fresh=args.fresh, facing=args.facing, sight=args.sight)
        if args.observe:
            observe(args)
            return 0
        if args.pin or args.pid is not None or args.ui_scale != 1.:
            raise ValueError("the trial must use its existing preview settings")
        if args.teleport:
            return _travel(args.trial, args.character, args.seconds, current=args.current_character,
                           launch_pointer=None, launcher_lost=None, facing=args.facing, sight=args.sight)
        return execute(args.trial, args.character, args.seconds, current=args.current_character,
                       fresh=args.fresh, facing=args.facing, sight=args.sight)
    except (OSError, RuntimeError, KeyError, TypeError, ValueError) as exc:
        print(f"RIFT Taxi: {exc}", file=sys.stderr)
        return 2
