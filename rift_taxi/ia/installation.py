"""Read-only helpers shared by the IA console and optional Windows window.

Inspect the packaged manifest and its listed files. Never execute Lua, ask
for a game window, change add-on files or assume the game reloaded them.
A source checkout keeps the existing ignored artifacts location. Installed
copies share a per-user run directory even when launched from another cwd.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import re
import sys


def checkout() -> Path | None:
    base = Path(__file__).resolve().parents[2]
    if (base/"pyproject.toml").is_file() and (base/"scripts"/"start_adventure.pyw").is_file():
        return base
    return None


def run_directory() -> Path:
    root = checkout()
    return (root/"artifacts" if root else Path.home()/".rift-taxi")/"ia-runs"


def addon_directory() -> Path | None:
    """Follow redirected Windows Documents, including OneDrive."""
    if sys.platform != "win32":
        return None
    folder = ctypes.create_unicode_buffer(260)
    api = ctypes.WinDLL("shell32").SHGetFolderPathW
    api.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p]
    api.restype = ctypes.c_long
    if api(None, 5, None, 0, folder) != 0 or not folder.value:
        return None
    return Path(folder.value)/"RIFT"/"Interface"/"AddOns"/"RiftTaxi"


def manifest() -> Path:
    return Path(__file__).resolve().parents[1]/"addon"/"RiftTaxi"/"RiftAddon.toc"


def version() -> str:
    found = re.search(r'^Version\s*=\s*"([0-9.]+)"', manifest().read_text(encoding="utf-8"), re.M)
    if not found:
        raise ValueError("Missing RIFT Taxi add-on version.")
    return found[1]


def installed_version(directory: Path | None) -> str | None:
    """Read a label from a small local manifest, never execute it as Lua.

    This label is informative only. Launch eligibility still needs the
    exact byte check of every file in inspect_addon().
    """
    if directory is None:
        return None
    try:
        toc = directory/manifest().name
        if not toc.is_file():
            return None
        with toc.open("rb") as stream:
            data = stream.read(8193)
    except OSError:
        return None
    labels = re.findall(rb'(?m)^Version[ \t]*=[ \t]*"([0-9.]{1,32})"[ \t]*\r?$', data)
    return labels[0].decode("ascii") if len(labels) == 1 and len(data) <= 8192 else None


def source_files() -> tuple[Path, ...]:
    toc = manifest()
    text = toc.read_text(encoding="utf-8")
    match = re.search(r"^RunOnStartup\s*=\s*\{([^}]+)\}", text, re.M)
    names = re.findall(r'"([a-zA-Z0-9_]+\.lua)"', match[1]) if match else []
    if not names or len(names) != len(set(names)):
        raise ValueError("Cannot read the Taxi add-on manifest.")
    return (toc, *(toc.with_name(name) for name in names))


def source_bytes(src: Path) -> bytes:
    """Derive the same private data slot for installation and verification."""
    if src.name == "mapdata.lua":
        from .map_profile import local_bytes
        return local_bytes(run_directory().parent/"ia-map.json", src)
    return src.read_bytes()


@dataclass(frozen=True)
class Installation:
    state: str
    detail: str

    @property
    def matched(self) -> bool:
        return self.state == "matched"


def inspect_addon(directory: Path | None) -> Installation:
    """Report the first concrete mismatch, including files of equal size."""
    if directory is None:
        return Installation("unavailable", "Select the installed RiftTaxi folder on Windows.")
    try:
        if not directory.is_dir():
            return Installation("missing", "RiftTaxi folder not found. Check the add-on folder.")
        for src in source_files():
            dst = directory/src.name
            if not dst.is_file():
                return Installation("missing", f"Missing {src.name}. Install the complete add-on.")
            expected = source_bytes(src)
            if dst.stat().st_size != len(expected) or dst.read_bytes() != expected:
                return Installation("changed", f"{src.name} differs. Update the add-on and reload the UI.")
    except ValueError:
        return Installation("unreadable", "Invalid local IA map or add-on manifest. Check the source files.")
    except OSError:
        return Installation("unreadable", "Cannot read the add-on files. Check folder permissions.")
    return Installation("matched", "Files match on disk. Reload the game UI after an update.")


def addon_matches(directory: Path) -> bool:
    return inspect_addon(directory).matched
