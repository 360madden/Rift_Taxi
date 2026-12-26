"""Read Taxi's opt-in strip and an optional central IA question from pinned RIFT.

Use GridReader as a context manager on the sampling thread. It temporarily
uses physical monitor pixels, copies the strip into a top-down DIB and emits
a checked Frame. No disk captures, game handles for memory access, hooks,
input or third-party dependencies. Layout and decode_pixels are portable.
"""
from __future__ import annotations

import ctypes as ct
import ntpath
import struct
import sys
from contextlib import ExitStack
from ctypes import wintypes as wt
from dataclasses import dataclass

from ..win32_identity import DesktopCandidate, IdentityUnavailable, Win32DesktopProbe
from .link import COLS, ROWS, Frame, InvalidFrame, read_grid


@dataclass(frozen=True)
class Layout:
    """Physical client bounds, with game UI scale separate from Windows DPI."""

    x: int
    y: int
    width: int
    height: int
    scale: float = 1.0

    def __post_init__(self) -> None:
        if not .5 <= self.scale <= 2 or (self.width < round(914*self.scale)
                                         or self.height < round(518*self.scale)):
            raise ValueError("unusable RIFT UI scale or client bounds")

    def _point(self, x: int, y: int) -> tuple[int, int]:
        return self.x + round(x*self.scale), self.y + round(y*self.scale)

    @property
    def grid(self) -> tuple[int, int, int, int]:
        # See installLink in link.lua. Align both outside edges separately
        # to avoid losing a pixel when the UI scale is fractional.
        x, y = self._point(393, 430)
        right, bottom = self._point(393 + COLS*10, 430 + ROWS*10)
        return x, y, right-x, bottom-y

    @property
    def question(self) -> tuple[int, int, int, int]:
        """Central question area. Share the status DIB's exact pixel stride."""
        width, height = self.grid[2], round(240*self.scale)
        return (self.x+(self.width-width)//2, self.y+(self.height-height)//2, width, height)

    def control(self, index: int) -> tuple[int, int]:
        """Centers only. Actual hover from the next client tick is mandatory."""
        if type(index) is not int or not 1 <= index <= 10:
            raise ValueError("invalid Taxi control")
        if index <= 4:
            return self._point(449 + 116*(index-1), 325)
        return self._point(*{5: (885, 325), 6: (507, 365), 7: (671, 365), 8: (759, 365),
                             9: (521, 499), 10: (781, 499)}[index])

    def on_link(self, point: tuple[int, int]) -> bool:
        """Inside the manual toggle, inset from adjacent Interact and Stop.

        This is deliberately separate from control(). The driver can
        observe an operator's click here but cannot issue one itself.
        """
        left, top = self._point(805, 350)
        right, bottom = self._point(909, 380)
        return left <= point[0] < right and top <= point[1] < bottom


def decode_pixels(layout: Layout, pixels: bytes | bytearray) -> Frame:
    """Sample away from cell edges. DIB rows are naturally aligned at 32 bpp."""
    _, _, width, height = layout.grid
    if len(pixels) != width*height*4:
        raise InvalidFrame("incomplete status strip")
    offsets = (4*(int((row+.5)*height/ROWS)*width + int((col+.5)*width/COLS))
               for row in range(ROWS) for col in range(COLS))
    return read_grid((pixels[i+2], pixels[i+1], pixels[i]) for i in offsets)


def _require(value):
    if not value:
        raise ct.WinError(ct.get_last_error())
    return value


class GridReader:
    """A single-use, single-thread Windows status reader bound at admission.

    The caller obtains a fresh fully hashed DesktopCandidate. Re-check the
    cheaper process epoch, executable path, window ownership and geometry at
    each sample. A focus change is terminal, even for a previously good frame.
    """

    def __init__(self, pin: DesktopCandidate, scale: float = 1.0) -> None:
        if sys.platform != "win32":
            raise OSError("live RIFT grid requires Windows")
        if ntpath.basename(pin.executable_path).lower() != "rift_x64.exe" or pin.foreground is not True:
            raise IdentityUnavailable("require pinned foreground RIFT client")
        self.pin, self.scale = pin, scale
        self.probe = Win32DesktopProbe()
        self._stack = ExitStack()
        self._open = False
        self._u = u = ct.WinDLL("user32", use_last_error=True)
        self._g = g = ct.WinDLL("gdi32", use_last_error=True)
        # Handles and DPI contexts must survive a 64-bit round trip.
        handle, ptr, integer = wt.HANDLE, ct.c_void_p, ct.c_int
        for fn, result, args in (
            (u.SetThreadDpiAwarenessContext, handle, [handle]),
            (u.GetClientRect, wt.BOOL, [handle, ct.POINTER(wt.RECT)]),
            (u.ClientToScreen, wt.BOOL, [handle, ct.POINTER(wt.POINT)]),
            (u.WindowFromPoint, handle, [wt.POINT]),
            (u.GetDC, handle, [handle]),
            (u.ReleaseDC, integer, [handle, handle]),
            (u.GetCursorPos, wt.BOOL, [ct.POINTER(wt.POINT)]),
            (g.CreateCompatibleDC, handle, [handle]),
            (g.CreateDIBSection, handle, [handle, ptr, wt.UINT, ct.POINTER(ptr), handle, wt.DWORD]),
            (g.SelectObject, handle, [handle, handle]),
            (g.BitBlt, wt.BOOL, [handle, integer, integer, integer, integer,
                                 handle, integer, integer, wt.DWORD]),
            (g.GdiFlush, wt.BOOL, []),
            (g.DeleteObject, wt.BOOL, [handle]),
            (g.DeleteDC, wt.BOOL, [handle]),
        ):
            fn.argtypes, fn.restype = args, result

    def _layout(self) -> Layout:
        origin, rect = wt.POINT(), wt.RECT()
        _require(self._u.GetClientRect(self.pin.window_handle, ct.byref(rect)))
        _require(self._u.ClientToScreen(self.pin.window_handle, ct.byref(origin)))
        return Layout(origin.x, origin.y, rect.right, rect.bottom, self.scale)

    def __enter__(self) -> GridReader:
        u, g = self._u, self._g
        with ExitStack() as stack:
            previous = _require(u.SetThreadDpiAwarenessContext(-4))  # per-monitor V2
            stack.callback(u.SetThreadDpiAwarenessContext, previous)
            self.layout = self._layout()
            self.verify()
            # Only read the first few rows for the grid. The optional
            # question scan uses the same DIB between status observations.
            _, _, w, h = self.layout.question
            self._desktop = _require(u.GetDC(None))
            stack.callback(u.ReleaseDC, None, self._desktop)
            self._dest = _require(g.CreateCompatibleDC(self._desktop))
            stack.callback(g.DeleteDC, self._dest)
            # BITMAPINFOHEADER, negative height for top-down rows, BI_RGB.
            info = ct.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32,
                                                        0, w*h*4, 0, 0, 0, 0))
            self._bits = ct.c_void_p()
            bitmap = _require(g.CreateDIBSection(self._desktop, info, 0, ct.byref(self._bits), None, 0))
            stack.callback(g.DeleteObject, bitmap)
            _require(self._bits.value)
            old = _require(g.SelectObject(self._dest, bitmap))
            stack.callback(g.SelectObject, self._dest, old)
            self._stack = stack.pop_all()
            self._open = True
        return self

    def __exit__(self, *exc) -> None:
        self._open = False
        self._stack.close()

    def cursor(self) -> tuple[int, int]:
        point = wt.POINT()
        _require(self._u.GetCursorPos(ct.byref(point)))
        return point.x, point.y

    def over_link(self) -> bool:
        """Require RIFT itself to own the actual manual click position."""
        pt = self.cursor()
        return (self.layout.on_link(pt)
                and self._u.WindowFromPoint(wt.POINT(*pt)) == self.pin.window_handle)

    def verify(self, control: int = 0) -> None:
        """Check the desktop immediately before capture and before any input."""
        p, api = self.pin, self.probe
        process = api.process(p.pid)
        if (process.start_utc_ticks != p.start_utc_ticks
                or ntpath.normcase(process.executable_path) != ntpath.normcase(p.executable_path)
                or not api.window_belongs_to_pid(p.window_handle, p.pid)
                or api.foreground_root() != p.window_handle or self._layout() != self.layout):
            raise IdentityUnavailable("RIFT identity, foreground or geometry changed")
        x, y, w, h = self.layout.grid
        points = [(x, y), (x+w-1, y+h-1)]
        if control:
            points.append(self.layout.control(control))
        if any(self._u.WindowFromPoint(wt.POINT(*pt)) != p.window_handle for pt in points):
            raise IdentityUnavailable("RIFT status or control covered by another window")

    def read(self) -> Frame:
        if not self._open:
            raise RuntimeError("reader is closed")
        self.verify()
        x, y, w, h = self.layout.grid
        _require(self._g.BitBlt(self._dest, 0, 0, w, h, self._desktop, x, y, 0x00CC0020))
        _require(self._g.GdiFlush())
        return decode_pixels(self.layout, ct.string_at(self._bits, w*h*4))

    def question(self, point: tuple[int, int] | None = None) -> bytes:
        """Return a transient green channel crop, never text from another app.

        Check ownership at the center, edges and eventual button position.
        RIFT's gold and white text stand out in green against its dark panels.
        No other client area is copied or sent to the local text reader.
        """
        if not self._open:
            raise RuntimeError("reader is closed")
        self.verify()
        x, y, w, h = self.layout.question
        if point and not (x <= point[0] < x+w and y <= point[1] < y+h):
            raise IdentityUnavailable("question control outside RIFT panel")
        points = [(a, b) for a in (x, x+w//2, x+w-1) for b in (y, y+h//2, y+h-1)]
        if point:
            points.append(point)
        if any(self._u.WindowFromPoint(wt.POINT(*p)) != self.pin.window_handle for p in points):
            raise IdentityUnavailable("RIFT question covered by another window")
        _require(self._g.BitBlt(self._dest, 0, 0, w, h, self._desktop, x, y, 0x00CC0020))
        _require(self._g.GdiFlush())
        return ct.string_at(self._bits, w*h*4)[1::4]
