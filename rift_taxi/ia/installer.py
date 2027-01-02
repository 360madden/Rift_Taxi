"""Install the bundled RiftTaxi add-on from a local, explicit CLI request.

Destination must be the RiftTaxi child of an existing AddOns folder.
Only manifest-listed files are touched. Refuse updates by default. With
--update, preserve prior bytes outside AddOns before any replacement,
write the manifest last and roll back a failed install. Never reload the
game, start the companion, access other add-ons or fetch a dependency.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import uuid4

from . import installation


def _ordinary(path: Path, *, directory: bool = False) -> bool:
    """Return False for absence. Reject redirects, devices and wrong types."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Check {path.name}. Links and special files are unsupported.")
    return True


def _read(path: Path) -> bytes | None:
    if not _ordinary(path):
        return None
    # Limit what an unexpected file can make us buffer during preflight.
    with path.open("rb") as stream:
        content = stream.read(1_048_577)
    if len(content) > 1_048_576:
        raise ValueError(f"Unexpectedly large add-on file {path.name}.")
    return content


def _backup(before: dict[str, bytes | None]) -> Path:
    """Only the previous Taxi files are stored, never adjacent game data."""
    parent = installation.run_directory().parent/"addon-backups"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    directory = parent/f"{stamp}-{uuid4().hex[:12]}"
    directory.mkdir(parents=True, exist_ok=False)
    for name, content in before.items():
        if content is not None:
            dest = directory/name
            with dest.open("xb") as output:
                output.write(content)
            if _read(dest) != content:
                raise OSError("Add-on backup did not verify.")
    return directory


def publish(path: Path, content: bytes, expected: bytes | None) -> None:
    """Commit one file from the same volume. Never truncate a live file.

    Stage with an unrelated suffix and recheck immediately before the
    swap. Windows rename and POSIX link both refuse an unexpected new
    destination. Replace is used only for an explicitly authorized update.
    """
    staged = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".taxi-", suffix=".part",
                                         delete=False) as temporary:
            staged = Path(temporary.name)
            temporary.write(content)
        if _read(staged) != content:
            raise OSError(f"Could not verify {path.name}.")
        if not _ordinary(path.parent, directory=True) or _read(path) != expected:
            raise OSError(f"{path.name} changed during installation.")
        if expected is not None:
            os.replace(staged, path)
        elif os.name == "nt":
            os.rename(staged, path)
        else:
            os.link(staged, path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def install(directory: Path | None, *, update: bool = False) -> dict:
    """Publish only changed files. Preserve all unrelated files on every path."""
    if directory is None or directory.name != "RiftTaxi" or directory.parent.name.lower() != "addons":
        raise ValueError("Choose the RiftTaxi folder inside Interface/AddOns with --addon.")
    directory = directory.absolute()
    if not _ordinary(directory.parent, directory=True):
        raise ValueError("Cannot find AddOns. Check the RIFT installation or use --addon.")
    existing = _ordinary(directory, directory=True)
    manifest, *scripts = installation.source_files()
    wanted = {f.name: installation.source_bytes(f) for f in [*scripts, manifest]}
    before = {name: _read(directory/name) for name in wanted}
    changes = [name for name in wanted if wanted[name] != before[name]]
    result = dict(folder=str(directory), version=installation.version(), backup=None,
                  state="matched", filesChanged=len(changes))
    if not changes:
        return result
    previous = before[manifest.name]
    replacing = any(before[name] is not None for name in changes)
    if replacing:
        if not update:
            raise ValueError("Files differ. Use install-addon --update to back up and replace Taxi files.")
        # An unrelated, partial or ambiguous manifest cannot authorize
        # replacing a folder simply because its name happens to match.
        names = re.findall(rb'(?m)^[ \t]*Identifier[ \t]*=[ \t]*([^\r\n]*)', previous or b"")
        if [name.strip() for name in names] != [b'"RiftTaxi"']:
            raise ValueError("Cannot verify the previous RiftTaxi manifest. No files changed.")
        result["backup"] = str(_backup(before))
    if not existing:
        directory.mkdir(exist_ok=False)
    published = []
    try:
        # Python preserves insertion order. All required scripts must
        # have arrived before the game can see the new version number.
        for name in changes:
            publish(directory/name, wanted[name], before[name])
            published.append(name)
        if not installation.addon_matches(directory):
            raise OSError("Final add-on comparison failed.")
    except (OSError, ValueError, KeyboardInterrupt) as error:
        restored = True
        for name in reversed(published):
            path = directory/name
            try:
                # Do not destroy another edit made since our own write.
                if _read(path) != wanted[name]:
                    restored = False
                elif before[name] is None:
                    path.unlink()
                else:
                    publish(path, before[name], wanted[name])
            except (OSError, ValueError):
                restored = False
        if not existing:
            try:
                directory.rmdir()  # Empty only. Never remove user files.
            except OSError:
                restored = False
        message = "Previous files restored." if restored else "Rollback incomplete. Check the add-on folder."
        backup = " Backup   "+result["backup"] if result["backup"] else ""
        raise OSError(f"{message}{backup} {error}") from error
    result["state"] = "updated" if replacing else "installed"
    return result
