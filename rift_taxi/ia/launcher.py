"""Windows and CLI launcher for a single opt-in IA, independent of Tk.

The window calls start() only on the explicit launch button. The normal CLI
owns all admission, game input and release. This module only checks the
local add-on, starts that CLI, requests cancellation and reads its receipt.
Importing the module never starts anything or touches the desktop.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from contextlib import suppress
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from . import installation, runs
# Retain the original launcher imports for scripts using the 0.6 API.
from .installation import addon_matches, source_files
from .runs import Message, outcome


@dataclass(frozen=True)
class Stage:
    """Human progress during an owned child process. Never authorizes input."""
    name: str
    title: str
    detail: str
    remaining: int | None = None


def stage(path: Path) -> Stage:
    """Distinguish process startup, focus check, user gesture and admission.

    Files are written at phase boundaries before the control loop. Ignore
    partial writes and never make a control decision from the display.
    """
    try:
        if (path/"STOP").exists():
            return Stage("stopping", "Stop requested", "Wait for the input release report.")
        if (path/"trial"/"result.json").exists():
            return Stage("ending", "Checking the result", "Waiting for the controller to exit.")
        if (path/"admission.json").is_file():
            events = path/"trial"/"events.jsonl"
            if events.is_file():
                with events.open("rb") as stream:
                    first = stream.readline(2048)
                if first.endswith(b"\n") and json.loads(first).get("event") == "start":
                    return Stage("running", "Adventure in progress", "Keep RIFT in front. Hold F12 to stop.")
            return Stage("checking", "Checking the adventure", "Stay still while Taxi verifies the controls.")
        if (path/"departure.json").is_file():
            return Stage("travel", "Checking IA travel", "Leave the travel prompt open and stay still.")
        if (path/"clicked.json").is_file():
            return Stage("reading", "Reading the IA link", "Keep the pointer still.")
        if (path/"link.json").is_file():
            left = math.ceil(runs.record(path/"link.json")["deadline"]-time.monotonic())
            if 0 < left <= 25:
                return Stage("link", "Click IA link once", "Release on the button, then keep the pointer still.", left)
            return Stage("ending", "Link window closed", "Waiting for the controller to exit.")
        if (path/"launch.json").is_file():
            left = math.ceil(5 + runs.record(path/"launch.json")["started"]-time.monotonic())
            if 0 < left <= 5:
                return Stage("switch", "Switch to RIFT now", "Leave IA link off until the countdown ends.", left)
            return Stage("focus", "Checking the game window", "Keep RIFT in front and leave IA link off.")
    except (OSError, KeyError, AttributeError, ValueError, TypeError, OverflowError, RecursionError):
        return Stage("waiting", "Waiting for status", "Hold F12 to stop if needed.")
    return Stage("opening", "Starting the controller", "Switch to RIFT and leave IA link off.")


def character_name(value: str) -> str:
    """Do not guess missing shards or normalize an explicit player pin."""
    if (not isinstance(value, str) or value.count("@") != 1 or not value.isprintable()
            or value.startswith("-") or any(not x or x != x.strip() for x in value.split("@"))):
        raise ValueError("Use the exact Character@Shard or omit --character.")
    return value


def new_session() -> Session:
    """Use the same import root as this package, never a caller's arbitrary cwd."""
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    return Session(Path(__file__).resolve().parents[2], python, directory=installation.run_directory())


def _development(fresh, teleport, facing, sight):
    """Fingerprint selected policy sources once, before launching the child.

    Record the companion that matched on disk and the requested modes.
    Neither fact proves what a running client loaded. No git command,
    active game query, private path or per-frame work is involved.
    Missing optional metadata must never affect the launch decision.
    """
    result = dict(freshRequested=bool(fresh or teleport), teleportRequested=bool(teleport),
                  facingRequested=bool(facing), sightRequested=bool(sight))
    with suppress(ValueError, OSError):
        result["addonOnDisk"] = installation.version()
        digest = hashlib.sha256()
        for name in ("cover", "driver", "evidence", "facing", "guard", "link",
                     "navigation", "policy", "teleport", "trial"):
            body = Path(__file__).with_name(name+".py").read_bytes()
            digest.update(name.encode()+b"\0"+hashlib.sha256(body).digest())
        result["policySHA256"] = digest.hexdigest()
    return result


class Session:
    """Own one foreground-character request. Poll never relaunches a run."""

    def __init__(self, root: Path, interpreter: Path, *, directory: Path | None = None):
        self.root = root.resolve()
        self.directory = directory or self.root/"artifacts"/"ia-runs"
        self.interpreter = interpreter.resolve()
        self.path: Path | None = None
        self._child = None
        self._errors = None

    @property
    def busy(self) -> bool:
        return self._child is not None

    def start(self, addon: Path, seconds: int, scale: float, *, character: str | None = None,
              fresh: bool = False, teleport: bool = False, facing: bool = False, sight: bool = False) -> None:
        if self.busy:
            raise RuntimeError("A trial is already pending.")
        if (type(seconds) is not int or not 1 <= seconds <= 600
                or type(scale) not in (float, int) or not .5 <= scale <= 2.):
            raise ValueError("Select 1 to 600 seconds and a UI scale from 0.5 to 2.")
        if character is not None:
            character_name(character)
        setup = installation.inspect_addon(addon)
        if not setup.matched:
            raise ValueError("Check the installed add-on. "+setup.detail)
        if not self.interpreter.is_file():
            raise ValueError("Cannot find python.exe beside the launcher interpreter.")
        self._development = _development(fresh, teleport, facing, sight)
        # The CLI insists on creating its own empty directory. Avoid a
        # timestamp-only collision across launches and concurrent windows.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = self.directory/f"{stamp}-{uuid4().hex[:12]}"
        args = [str(self.interpreter), "-E", "-s", "-B", "-m", "rift_taxi.ia",
                "--start-current", str(path), "--seconds", str(seconds), "--ui-scale", str(scale),
                "--watch-launcher"]
        if character is not None:
            args.extend(["--character", character])
        if fresh is True:
            args.append("--fresh")
        if teleport is True:
            args.append("--teleport")
        if facing is True:
            args.append("--facing")
        if sight is True:
            args.append("--sight")
        # Never send a command over stdin. The launcher owns its sole
        # writer so the controller sees EOF if we crash. stdout/stderr
        # cannot block when the GUI or the terminal stops draining them.
        errors = tempfile.TemporaryFile()
        try:
            child = subprocess.Popen(
                args, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                stderr=errors, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except BaseException:
            errors.close()
            raise
        self._child, self._errors, self.path = child, errors, path

    def stop(self) -> None:
        """Leave release to the CLI and independent supervisor, even on close."""
        if self.busy:
            # Signal even when the file system is full or read-only. Keep
            # polling and try the persistent marker even on a pipe error.
            with suppress(OSError):
                self._child.stdin.close()
            # If this beats the CLI to mkdir, exclusive creation fails
            # there and no sender can be created. Either ordering cancels.
            self.path.mkdir(parents=True, exist_ok=True)
            runs.request_stop(self.path)

    def poll(self) -> Message | None:
        """Return a final message once. Do not trust incomplete run files."""
        if not self.busy or (code := self._child.poll()) is None:
            return None
        with suppress(OSError):
            self._child.stdin.close()
        errors = self._errors
        self._child = self._errors = None
        try:
            errors.seek(0)
            detail = errors.read(512).decode(errors="replace").strip().removeprefix("RIFT Taxi: ")
        except OSError:
            detail = ""
        finally:
            errors.close()
        # Persist the actual exit status outside the controller's immutable
        # receipt. A subsequent history lookup must honor a failed child.
        if not self.path.is_dir():
            return Message("Trial did not start", runs.clean(detail) or "No launch folder was created.")
        try:
            if self.path.resolve().parent != self.directory.resolve():
                return runs.uncertain()
            with (self.path/"exit.json").open("x", encoding="utf-8") as output:
                json.dump({"code": code, "reason": runs.clean(detail), "development": self._development},
                          output)
        except (OSError, RuntimeError):
            # The child's own release evidence is still the first concern.
            # Never conceal an unsuccessful exit behind stale history.
            return runs.uncertain()
        return runs.read_run(self.path, code=code, error=detail)
