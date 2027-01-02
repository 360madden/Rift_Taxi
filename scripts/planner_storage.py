"""Measure and optionally compress generated Watch simulator reports only.

Run python -B -m scripts.planner_storage for a read-only JSON estimate.
Add --compact on a local NTFS volume to request standard, transparent
file compression. No report is deleted, moved, repacked or rewritten.
Course originals, planner routes, dependencies and captures are excluded.
This script never runs a simulator or contacts a client.
"""

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time


_ROOT = Path(__file__).absolute().parents[1]
_FOLDERS = ("artifacts/Watch-Dynamics", "artifacts/watch-simulator/artifacts")
_MIN_BYTES = 64 * 1024
_MIN_AGE_NS = 3600 * 10**9
# A name alone cannot distinguish a generated report from a source file.
# Check the corresponding simulator header under the same handle as the
# compression request. In particular watch.json is a course, not a report.
_TABLE = re.compile(r"(?:[0-9]-|long-)?(?:coast|convoy|development|faults|holdout|stress|train)\.(?:json|csv)")
_FILES = {"replay.html", "journey.json", "control.json", "comparison.json",
          "without-recovery.json", "convoy-without-recovery.json"}
_EXCLUDED = re.compile(r"original|backup|archive|capture|source|raw|input|builddeps|venv|site-packages", re.I)


def _report(name, head):
    """Match observed report formats, leaving unrelated JSON, CSV and HTML alone."""
    if name == "replay.html":
        return (head.startswith(b"<!doctype html>") and
                any(title.encode() in head for title in (
                    "<title>Watch · Journey replay</title>", "<title>Rift Taxi · Watch rehearsal</title>")))
    if name.endswith(".csv"):
        header = head.partition(b"\n")[0]
        return (header.startswith(b"policyId,seed,scene,") and b",passed,status,reason,contacts," in header
                and b",minTrafficClearance,quietSeconds" in header)
    return (head.startswith((b"{", b"[{")) and b'"OFFLINE_SIMULATION_ONLY"' in head
            and (b'"courseSHA256"' in head or b'"taxi.watch-replay/1"' in head))


def _plain(info, cutoff):
    """Require an old single-link regular file, never a cloud placeholder."""
    flags = getattr(info, "st_file_attributes", 0)
    allowed = (stat.FILE_ATTRIBUTE_ARCHIVE | stat.FILE_ATTRIBUTE_NORMAL |
               stat.FILE_ATTRIBUTE_NOT_CONTENT_INDEXED | stat.FILE_ATTRIBUTE_COMPRESSED)
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size > _MIN_BYTES
            and max(info.st_mtime_ns, getattr(info, "st_birthtime_ns", info.st_ctime_ns)) < cutoff
            and not flags & ~allowed)


def _snapshot(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


if os.name == "nt":
    import ctypes as ct
    from ctypes import wintypes as wt
    import msvcrt

    _kernel = ct.WinDLL("kernel32", use_last_error=True)

    def _api(name, result, *arguments):
        func = getattr(_kernel, name)
        func.argtypes, func.restype = arguments, result
        return func

    _open = _api("CreateFileW", wt.HANDLE, wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID,
                 wt.DWORD, wt.DWORD, wt.HANDLE)
    _close = _api("CloseHandle", wt.BOOL, wt.HANDLE)
    _final = _api("GetFinalPathNameByHandleW", wt.DWORD, wt.HANDLE, wt.LPWSTR, wt.DWORD, wt.DWORD)
    _drive = _api("GetDriveTypeW", wt.UINT, wt.LPCWSTR)
    _space = _api("GetDiskFreeSpaceW", wt.BOOL, wt.LPCWSTR, wt.LPDWORD, wt.LPDWORD, wt.LPDWORD, wt.LPDWORD)
    _volume_name = _api("GetVolumeInformationW", wt.BOOL, wt.LPCWSTR, wt.LPWSTR, wt.DWORD,
                        wt.LPDWORD, wt.LPDWORD, wt.LPDWORD, wt.LPWSTR, wt.DWORD)
    _info = _api("GetFileInformationByHandleEx", wt.BOOL, wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD)
    _control = _api("DeviceIoControl", wt.BOOL, wt.HANDLE, wt.DWORD, wt.LPVOID, wt.DWORD,
                    wt.LPVOID, wt.DWORD, wt.LPDWORD, wt.LPVOID)

    _nt = ct.WinDLL("ntdll")
    _lznt1 = _nt.RtlCompressBuffer
    _lznt1.argtypes = (wt.WORD, wt.LPVOID, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.LPDWORD, wt.LPVOID)
    _work, _fragment = wt.DWORD(), wt.DWORD()
    if _nt.RtlGetCompressionWorkSpaceSize(2, ct.byref(_work), ct.byref(_fragment)) != 0:
        raise RuntimeError("native LZNT1 estimation unavailable")

    @contextmanager
    def _handle(path, *, directory=False, compact=False):
        """Hold each ancestor against rename and open reports exclusively.

        OPEN_EXISTING with OPEN_REPARSE_POINT never follows a redirected
        leaf. Compare the final path before reading even the report header.
        Access on a directory is limited to FILE_READ_ATTRIBUTES.
        """
        flags = 0x00200000 | (0x02000000 if directory else 0)
        access = 0x80 if directory else (0xC0000000 if compact else 0x80000000)
        h = _open(str(path), access, 3 if directory else 0, None, 3, flags, None)
        if h == wt.HANDLE(-1).value:
            raise ct.WinError(ct.get_last_error())
        try:
            dest = ct.create_unicode_buffer(32768)
            count = _final(h, dest, len(dest), 0)
            if not 0 < count < len(dest) or dest.value != "\\\\?\\" + str(path):
                raise OSError("redirected path")
            if directory:
                # Recheck FileAttributeTagInfo after opening. A junction
                # substituted between lstat and CreateFile must never be
                # handed to iterdir, even if its displayed path is unchanged.
                tag = (wt.DWORD * 2)()
                if (not _info(h, 9, tag, ct.sizeof(tag))
                        or tag[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        or not tag[0] & stat.FILE_ATTRIBUTE_DIRECTORY):
                    raise OSError("directory was replaced")
                yield None
            else:
                fd = msvcrt.open_osfhandle(h, os.O_RDONLY | os.O_BINARY)
                h = None  # The descriptor now owns the kernel handle.
                with os.fdopen(fd, "rb", buffering=0) as stream:
                    yield stream
        finally:
            if h is not None:
                _close(h)

    def _disk_size(stream):
        """Obtain actual storage from FileCompressionInfo on the pinned file."""
        h = msvcrt.get_osfhandle(stream.fileno())
        info = (ct.c_int64 * 2)()
        if not _info(h, 8, info, ct.sizeof(info)):
            raise ct.WinError(ct.get_last_error())
        # Uncompressed files report logical length here. Account for the
        # final partial cluster on the verified 4 KiB volume.
        return (info[0] + 4095) // 4096 * 4096

    def _compress(stream):
        """FSCTL_SET_COMPRESSION with COMPRESSION_FORMAT_DEFAULT, never WOF."""
        mode, returned = wt.WORD(1), wt.DWORD()
        if not _control(msvcrt.get_osfhandle(stream.fileno()), 0x9C040, ct.byref(mode),
                        ct.sizeof(mode), None, 0, ct.byref(returned), None):
            raise ct.WinError(ct.get_last_error())

    def _check_volume(root):
        # Require a fixed local NTFS disk before opening any report for
        # writing. Compression units are 16 clusters on this 4 KiB volume.
        fs = ct.create_unicode_buffer(32)
        if (len(root.drive) != 2 or _drive(root.anchor) != 3
                or not _volume_name(root.anchor, None, 0, None, None, None, fs, len(fs))
                or fs.value != "NTFS"):
            raise RuntimeError("requires a local fixed NTFS volume")
        sectors, sector_bytes, free, count = (wt.DWORD() for _ in range(4))
        if not _space(root.anchor, sectors, sector_bytes, free, count) or sectors.value*sector_bytes.value != 4096:
            raise RuntimeError("requires 4096-byte NTFS clusters")

    def _estimate(sample, size):
        """Estimate savings from the first 16 clusters with native LZNT1.

        This is a sample, not measured disk usage. Actual savings after
        --compact always come from FileCompressionInfo instead.
        """
        used = wt.DWORD()
        buffer = ct.create_string_buffer(_MIN_BYTES)
        code = _lznt1(2, sample, len(sample), buffer, len(buffer), 4096,
                      ct.byref(used), ct.create_string_buffer(_work.value))
        if code != 0:
            return 0
        saved = max(0, 16 - (used.value + 4095)//4096)
        return size * saved // 16
else:
    def _check_volume(root):
        pass

    @contextmanager
    def _handle(path, *, directory=False, compact=False):
        if compact:
            raise RuntimeError("NTFS compression requires Windows")
        if directory:
            yield None
        else:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                yield stream

    def _disk_size(stream):
        return os.fstat(stream.fileno()).st_blocks * 512


def _plain_directory(stack, path):
    """Pin normal directories one level at a time, including root ancestors."""
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("directory is redirected")
    stack.enter_context(_handle(path, directory=True))


def _reports(folder, depth=0):
    """Visit the known shallow run folders only, never root-level originals."""
    for path in folder.iterdir():
        if path.name.startswith(".") or _EXCLUDED.search(path.name):
            continue
        try:
            meta = path.lstat()
            if stat.S_ISDIR(meta.st_mode) and depth < 5:
                with ExitStack() as pins:
                    _plain_directory(pins, path)
                    yield from _reports(path, depth + 1)
            elif depth and (path.name in _FILES or _TABLE.fullmatch(path.name)):
                yield path, meta
        except OSError:
            continue


def _digest(stream):
    stream.seek(0)
    return hashlib.file_digest(stream, "sha256").digest()


def _inspect(stream, path, snapshot, cutoff, compact, totals, *, approved_sha=None):
    """Check identity after locking, then hash around the FSCTL.

    The report command always requires its own strict name/header match
    and age cutoff. The separate survey command knows each complete file
    digest from a pinned index. It passes that stronger check explicitly.
    """
    actual = os.fstat(stream.fileno())
    if not _plain(actual, cutoff) or _snapshot(actual) != _snapshot(snapshot):
        totals["skipped"] += 1
        return
    sample = stream.read(_MIN_BYTES)
    if (len(sample) != _MIN_BYTES or
            (_digest(stream).hex() != approved_sha if approved_sha is not None
             else not _report(path.name, sample[:4096]))):
        totals["skipped"] += 1
        return
    before = _disk_size(stream)
    size = actual.st_size
    if getattr(actual, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_COMPRESSED:
        totals["alreadyCompressed"] += 1
        totals["existingSavingsBytes"] += max(0, (size + 4095) // 4096 * 4096 - before)
        return

    totals["candidateFiles"] += 1
    totals["candidateBytes"] += size
    if not compact:
        if os.name == "nt":
            totals["estimatedSavingsBytes"] += _estimate(sample, size)
        return

    # No other file is held while this runs. Never proceed to the next
    # report when compression or either integrity check fails.
    try:
        digest = bytes.fromhex(approved_sha) if approved_sha is not None else _digest(stream)
        if _snapshot(os.fstat(stream.fileno())) != _snapshot(snapshot):
            totals["skipped"] += 1
            return
        try:
            _compress(stream)
        finally:
            if _digest(stream) != digest or os.fstat(stream.fileno()).st_size != size:
                raise RuntimeError(f"report integrity check failed: {path}")
        if not os.fstat(stream.fileno()).st_file_attributes & stat.FILE_ATTRIBUTE_COMPRESSED:
            raise RuntimeError(f"NTFS did not confirm compression: {path}")
        totals["savedBytes"] += before - _disk_size(stream)
        totals["verifiedFiles"] += 1
    except OSError as error:
        raise RuntimeError(f"compression could not be verified for {path}: {error}") from error


def _totals(compact):
    totals = dict(candidateFiles=0, candidateBytes=0, skipped=0,
                  alreadyCompressed=0, existingSavingsBytes=0)
    if compact:
        totals.update(verifiedFiles=0, savedBytes=0)
    elif os.name == "nt":
        totals["estimatedSavingsBytes"] = 0
    return totals


def inventory(*, compact=False):
    """Report per-root totals. Missing or busy files do not qualify."""
    if compact and os.name != "nt":
        raise RuntimeError("NTFS compression requires Windows")
    _check_volume(_ROOT)
    cutoff = time.time_ns() - _MIN_AGE_NS
    results = {}
    for name in _FOLDERS:
        totals = results[name] = _totals(compact)
        root = _ROOT / name
        with ExitStack() as pins:
            try:
                for folder in (*reversed(root.parents), root):
                    if folder != Path(root.anchor):
                        _plain_directory(pins, folder)
            except OSError:
                totals["unavailable"] = True
                continue
            for path, snapshot in _reports(root):
                if not _plain(snapshot, cutoff):
                    totals["skipped"] += 1
                    continue
                try:
                    with _handle(path, compact=compact) as stream:
                        _inspect(stream, path, snapshot, cutoff, compact, totals)
                except OSError:
                    totals["skipped"] += 1
    return dict(mode="compact" if compact else "dry-run", folders=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--compact", action="store_true", help="Apply verified NTFS compression.")
    args = parser.parse_args()
    try:
        print(json.dumps(inventory(compact=args.compact), indent=2))
    except (OSError, RuntimeError) as error:
        parser.exit(2, f"Storage check stopped: {error}\n")


if __name__ == "__main__":
    main()
