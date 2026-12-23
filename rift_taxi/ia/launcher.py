"""Windows launcher backend for a single opt-in IA, independent of Tk.

The window calls start() only on the explicit launch button. The normal CLI
owns all admission, game input and release. This module only checks the
local add-on, starts that CLI, requests cancellation and reads its receipt.
Importing the module never starts anything or touches the desktop.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4


def source_files() -> tuple[Path, ...]:
    """Resolve the same files RIFT loads, without executing the add-on."""
    manifest = Path(__file__).resolve().parents[1]/"addon"/"RiftTaxi"/"RiftAddon.toc"
    text = manifest.read_text(encoding="utf-8")
    match = re.search(r"^RunOnStartup\s*=\s*\{([^}]+)\}", text, re.M)
    names = re.findall(r'"([a-zA-Z0-9_]+\.lua)"', match[1]) if match else []
    if not names or len(names) != len(set(names)):
        raise ValueError("Cannot read the Taxi add-on manifest.")
    return (manifest, *(manifest.with_name(name) for name in names))


def addon_matches(directory: Path) -> bool:
    """Check disk contents only. The current UI may still need a reload."""
    try:
        for src in source_files():
            dst = directory/src.name
            if (not dst.is_file() or dst.stat().st_size != src.stat().st_size
                    or dst.read_bytes() != src.read_bytes()):
                return False
    except (OSError, ValueError):
        return False
    return True


@dataclass(frozen=True)
class Message:
    title: str
    detail: str
    success: bool = False
    release_unknown: bool = False


def outcome(data: dict, code: int) -> Message:
    """Show the strongest supported result. Failing release has priority."""
    if (isinstance(data, dict) and data.get("admitted") is False
            and type(data.get("actions")) is int and data["actions"] == 0
            and data.get("completed") is False):
        return Message("Trial did not start", str(data.get("reason") or "Check the game window.")[:200])
    if not isinstance(data, dict) or data.get("released") is not True:
        return Message("Input release unconfirmed",
                       "Check W, A, D and the left mouse button in RIFT. Review the run files.",
                       release_unknown=True)
    if data.get("foreground") is not True:
        return Message("Foreground check failed", "Inputs released. Check the RIFT window and player.")
    stats = data.get("observations") or {}
    if not isinstance(stats, dict):
        return Message("Run stopped", "Unexpected observation data. Check the run files.")
    hits = stats.get("playerHits")
    parts = [f"{hits} player hit" + ("" if hits == 1 else "s") if type(hits) is int else "Player hits unknown"]
    done, total = stats.get("lastDone"), stats.get("lastTotal")
    if type(done) is int and type(total) is int and total > 0:
        parts.append(f"last count {done}/{total}")
    parts.append("inputs released")
    detail = "   ·   ".join(parts)
    if (code == 0 and data.get("admitted", True) is True
            and data.get("completed") is True and not data.get("lateQuestEvent")):
        return Message("Group quest confirmed", detail, True)
    title = "Run stopped  ·  Group credit arrived late" if data.get("lateQuestEvent") else "Run stopped"
    return Message(title, str(data.get("reason") or "Check the run files.")[:155]+"\n"+detail)


class Session:
    """Own one foreground-character request. Poll never relaunches a run."""

    def __init__(self, root: Path, interpreter: Path):
        self.root = root.resolve()
        self.interpreter = interpreter.resolve()
        self.path: Path | None = None
        self._child = None
        self._errors = None

    @property
    def busy(self) -> bool:
        return self._child is not None

    def start(self, addon: Path, seconds: int, scale: float) -> None:
        if self.busy:
            raise RuntimeError("A trial is already pending.")
        if (type(seconds) is not int or not 1 <= seconds <= 600
                or type(scale) not in (float, int) or not .5 <= scale <= 2.):
            raise ValueError("Select 1 to 600 seconds and a UI scale from 0.5 to 2.")
        if not addon_matches(addon):
            raise ValueError("Check the installed RiftTaxi add-on folder and reload the game UI.")
        if not self.interpreter.is_file():
            raise ValueError("Cannot find python.exe beside the launcher interpreter.")
        # The CLI insists on creating its own empty directory. Avoid a
        # timestamp-only collision across launches and concurrent windows.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = self.root/"artifacts"/"ia-runs"/f"{stamp}-{uuid4().hex[:12]}"
        args = [str(self.interpreter), "-E", "-s", "-B", "-m", "rift_taxi.ia",
                "--start-current", str(path), "--seconds", str(seconds), "--ui-scale", str(scale)]
        # Never block an active trial on a full pipe or temporarily
        # unresponsive GUI. The child writes full private records itself.
        errors = tempfile.TemporaryFile()
        try:
            child = subprocess.Popen(
                args, cwd=self.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=errors, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except BaseException:
            errors.close()
            raise
        self._child, self._errors, self.path = child, errors, path

    def stop(self) -> None:
        """Leave release to the CLI and independent supervisor, even on close."""
        if self.busy:
            # If this beats the CLI to mkdir, exclusive creation fails
            # there and no sender can be created. Either ordering cancels.
            self.path.mkdir(parents=True, exist_ok=True)
            (self.path/"STOP").touch(exist_ok=True)

    def poll(self) -> Message | None:
        """Return a final message once. Do not trust incomplete run files."""
        if not self.busy or (code := self._child.poll()) is None:
            return None
        errors = self._errors
        self._child = self._errors = None
        trial = self.path/"trial"
        try:
            if not trial.exists():
                errors.seek(0)
                reason = errors.read(512).decode(errors="replace").strip()
                return Message("Trial did not start", reason.removeprefix("RIFT Taxi: ")[:200]
                               or "No adventure was admitted. Check the link and active window.")
            report = trial/"result.json"
            if report.stat().st_size > 16384:
                raise ValueError("Oversized receipt")
            return outcome(json.loads(report.read_text(encoding="utf-8")), code)
        except (OSError, ValueError, RecursionError):
            return outcome({}, code)
        finally:
            errors.close()
