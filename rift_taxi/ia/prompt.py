"""Recognize the centered English IA travel question, with no input authority.

The processor sees only the small question patch supplied by GridReader.
Windows' installed English text reader receives raw brightness bytes via a
private pipe. No screenshots on disk, cloud service, dependency download or
external script files. Use recognize() with synthetic Word objects on any OS.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .screen import Layout


@dataclass(frozen=True)
class Word:
    """Text and a half-open bounding rectangle in physical patch pixels."""
    word: str
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x+self.w//2, self.y+self.h//2


@dataclass(frozen=True)
class Offer:
    """One OCR result. Recheck every word against current pixels before DOWN."""
    layout: Layout
    words: tuple[Word, ...]
    point: tuple[int, int]

    def still_visible(self, before: bytes, now: bytes) -> bool:
        """Require stable individual glyph masks, including the cancel button.

        A large static border can hide a changed word in an average of the
        whole image. Compare the light pixels separately for each word.
        Small background changes from the 3-D scene are expected.
        """
        _, _, width, height = self.layout.question
        if len(before) != width*height or len(now) != len(before):
            return False
        for word in self.words:
            starts = [row*width+word.x for row in range(word.y, word.y+word.h)]
            old, new = (b"".join(image[i:i+word.w] for i in starts)
                        for image in (before, now))
            # A completely flat word box cannot be a button or question.
            if max(old)-min(old) < 55:
                return False
            # The button's teal bevel brightens on hover. Compare its
            # brighter gold lettering, not that changing background.
            cutoff = round(max(old)*.76) if word in self.words[-2:] else (max(old)+min(old))//2
            ink = sum(n > cutoff for n in old)
            if ink < 3 or sum((a > cutoff) != (b > cutoff) for a, b in zip(old, new)) > ink*.19:
                return False
        return True


# Whole messages only. No fuzzy substring search, free-form destination,
# generic Yes button, paid confirmation, return trip or party summon.
_OUTBOUND = re.compile(
    r"(?:would you like to )?teleport to (?:the |your )?(?:instant )?adventure\?"
)
# The English client announces an IA by name rather than asking a
# question. Accept a short proper place name only within the whole phrase.
_PLACE = r"[A-Z][A-Za-z'\-]{1,26}"
_ANNOUNCEMENT = re.compile(
    rf"Your Adventure in {_PLACE}(?: (?:of |of the |the )?{_PLACE}){{0,4}} awaits!"
)


def recognize(layout: Layout, words: list[Word]) -> Offer | None:
    """Resolve only the left Teleport label beside a distinct right Ignore.

    The center and vertical tolerances are in RIFT UI units. Never use
    these bands as click coordinates. Both positions come from the text.
    """
    x, y, w, h = layout.question
    scale = layout.scale
    if not 3 <= len(words) <= 32:
        return None
    if any(not (0 <= v.x < v.x+v.w <= w and 0 <= v.y < v.y+v.h <= h)
           or not v.word.isascii() or not v.word.isprintable() for v in words):
        return None

    def offset(v):
        return (v.center[0]-w/2)/scale, (v.center[1]-h/2)/scale

    visible = [v for v in words if -96 <= offset(v)[1] <= 63]
    buttons = sorted((v for v in visible if 5 <= offset(v)[1] <= 58), key=lambda v: v.x)
    if [v.word.casefold() for v in buttons] != ["teleport", "ignore"]:
        return None
    yes, no = buttons
    a, b = offset(yes), offset(no)
    if (not -115 <= a[0] <= -52 or not 52 <= b[0] <= 115
            or abs(a[0]+b[0]) > 15 or abs(a[1]-b[1]) > 4
            or not 29 <= yes.w/scale <= 99 or not 20 <= no.w/scale <= 94
            or any(not 7 <= v.h/scale <= 27 for v in buttons)):
        return None
    title = [v for v in visible if v not in buttons]
    if not title or any(v.y+v.h > min(yes.y, no.y) for v in title):
        return None
    # Group centered lines, tolerating OCR variation on ascenders/descenders.
    rows = []
    for v in sorted(title, key=lambda v: v.center[1]):
        if not rows or v.center[1]-rows[-1][0].center[1] > 7*scale:
            rows.append([])
        rows[-1].append(v)
    if len(rows) > 3 or any(abs(min(v.x for v in row)+max(v.x+v.w for v in row)-w)
                            > 45*scale for row in rows):
        return None
    message = " ".join(v.word for row in rows for v in sorted(row, key=lambda v: v.x))
    if not (_OUTBOUND.fullmatch(message.casefold().replace(" ?", "?"))
            or _ANNOUNCEMENT.fullmatch(message.replace(" !", "!"))):
        return None
    # The in-game cursor extends down and right, potentially obscuring
    # the label needed by the final check. Use the lower-right interior
    # of the confirmed text, never an assumed width of a native control.
    point = (x+yes.x+yes.w-max(1, round(2*scale)), y+yes.y+yes.h-max(1, round(3*scale)))
    return Offer(layout, (*title, yes, no), point)


# Windows PowerShell 5.1 supplies the .NET WinRT projection without pip
# packages. The command is constant. Only dimensions and pixels flow over
# stdin, and only word boxes flow back. The helper has no window APIs.
_OCR = r"""
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$ocr = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$lang = [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime]::new("en-US")
$engine = $ocr::TryCreateFromLanguage($lang)
if (!$engine) { throw 'English OCR unavailable' }
$buffer = [Windows.Security.Cryptography.CryptographicBuffer, Windows.Security.Cryptography, ContentType=WindowsRuntime]
$bitmap = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
$fmt = [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Foundation, ContentType=WindowsRuntime]::Gray8
$resultType = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Length -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}
$method = $asTask.MakeGenericMethod($resultType)
function Read-Words([byte[]]$data, [int]$w, [int]$h) {
    if ($data.Length -ne $w * $h) { throw 'Bad bitmap' }
    $create = $bitmap.GetMethods() | Where-Object { $_.Name -eq 'CreateCopyFromBuffer' -and $_.GetParameters().Length -eq 4 }
    $source = $buffer::CreateFromByteArray($data)
    $image = $create.Invoke($null, @($source, $fmt, $w, $h))
    try {
        $op = $engine.RecognizeAsync($image)
        $result = $method.Invoke($null, @($op)).GetAwaiter().GetResult()
        foreach ($line in $result.Lines) {
            foreach ($word in $line.Words) {
                $box = $word.BoundingRect
                [PSCustomObject]@{word=$word.Text;x=$box.X;y=$box.Y;w=$box.Width;h=$box.Height}
            }
        }
    } finally { $image.Dispose() }
}
$stream = [Console]::OpenStandardInput()
$reader = [IO.BinaryReader]::new($stream)
$w = $reader.ReadInt32()
$h = $reader.ReadInt32()
$bytes = $reader.ReadBytes($w*$h)
$words = @(Read-Words $bytes $w $h)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::WriteLine((ConvertTo-Json -InputObject $words -Compress))
"""


def _pixels(layout: Layout, pixels: bytes) -> tuple[int, bytes]:
    """Enlarge the small UI font and present dark ink on light background."""
    _, _, w, h = layout.question
    if len(pixels) != w*h:
        raise ValueError("short question scan")
    factor = max(1, round(3/layout.scale))
    def contrast(low, high):
        # Windows reads the thin white "in" as "tn" if too much of the
        # stroke is lost. The button text needs the opposite treatment to
        # suppress its teal background. Both bands share the same origin.
        return bytes(max(0, min(255, (194-round(255*(n-low)/(high-low)))*2))
                     for n in range(256))
    top, middle, bottom = (round(h*row/240)*w for row in (64, 120, 174))
    # In the label band, fade from background at 155 to solid ink at
    # 181. Keeping the dim bevel made Windows split "Teleport" when the
    # same glyphs moved a few rows. Keep the exact two-word button check.
    gray = (b"\xff"*top + pixels[top:middle].translate(contrast(0, 140))
            + pixels[middle:bottom].translate(contrast(142, 193)) + b"\xff"*(w*h-bottom))
    # Expanding slices in C keeps the UI sampling thread responsive.
    data = bytearray(w*h*factor)
    for column in range(factor):
        data[column::factor] = gray
    stride = w*factor
    raw = b"".join(data[i:i+stride]*factor for i in range(0, len(data), stride))
    return factor, int.to_bytes(w*factor, 4, "little")+int.to_bytes(h*factor, 4, "little")+raw


def read_words(layout: Layout, pixels: bytes) -> list[Word]:
    """One bounded, offline OCR call on Windows. Never logs untrusted text."""
    if sys.platform != "win32":
        raise OSError("RIFT prompt recognition requires Windows English OCR")
    exe = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    factor, data = _pixels(layout, pixels)
    try:
        result = subprocess.run([str(exe), "-NoLogo", "-NoProfile", "-NonInteractive",
                                 "-Command", _OCR], input=data, capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=8, check=True)
        words = json.loads(result.stdout.decode("utf-8-sig"))
        if not isinstance(words, list) or len(words) > 128:
            raise ValueError("unexpected question shape")
        return [Word(v["word"], *(round(v[k]/factor) for k in ("x", "y")),
                     *(math.ceil(v[k]/factor) for k in ("w", "h"))) for v in words]
    except (subprocess.SubprocessError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise OSError("Cannot read IA question. Check Windows English OCR.") from exc
