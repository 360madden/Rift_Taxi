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


def _hover_limits(layout: Layout, label: Word) -> tuple[int, int]:
    """Maximum center drift and enlarged width, both in physical pixels.

    Use the same limits when isolating the lit label and validating OCR.
    A wider scan can turn the pulsing side bevel into another word.
    """
    return max(1, round(2*layout.scale)), math.ceil(label.w*1.2)


@dataclass(frozen=True)
class Offer:
    """One OCR result. Recheck every word against current pixels before DOWN."""
    layout: Layout
    words: tuple[Word, ...]
    point: tuple[int, int]
    highlighted: bool = False

    def still_visible(self, before: bytes, now: bytes) -> bool:
        """Require stable individual glyph masks, including the cancel button.

        A large static border can hide a changed word in an average of the
        whole image. Compare the light pixels separately for each word.
        Small background changes from the 3-D scene are expected.
        """
        return self._matches(before, now, allow_highlight=False)

    def can_read_hover(self, before: bytes, now: bytes) -> bool:
        """Allow a second OCR scan only for a lit positive button.

        This never authorizes input. RIFT replaces the small gold font with
        a larger white one on hover. All other words must remain in place.
        """
        return not self.highlighted and self._matches(before, now, allow_highlight=True)

    def _matches(self, before: bytes, now: bytes, *, allow_highlight: bool) -> bool:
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
            positive = word == self.words[-2]
            if positive and allow_highlight:
                # A real highlight brightened a substantial part of the
                # word from a peak of 207 to 252. One bright pixel or a
                # blank rectangle must not trigger another recognition.
                bright = max(old)+12
                if max(new)-min(new) < 55 or sum(n > bright for n in new) < len(old)//12:
                    return False
                continue
            # The bevel pulses underneath the enlarged lettering. Compare
            # the white stroke cores independently of the lower-contrast
            # pixels kept for OCR. The recorded peaks were 252-253 and
            # more than 15% of the box stayed bright at this cutoff.
            minimum = 3
            if positive and self.highlighted:
                cutoff = round(max(old)*.95)
                minimum = max(minimum, len(old)//12)
            elif word in self.words[-2:]:
                cutoff = round(max(old)*.76)
            else:
                cutoff = (max(old)+min(old))//2
            ink = sum(n > cutoff for n in old)
            if ink < minimum or sum((a > cutoff) != (b > cutoff) for a, b in zip(old, new)) > ink*.19:
                return False
        return True

    def confirm_hover(self, candidate: Offer | None) -> Offer | None:
        """Bind a second exact reading to the first point, never retarget it.

        Require the same question and controls, with only the positive
        label growing around its original center. OCR boxes have integer
        edges, so allow two UI units for rounding and font alignment.
        """
        if (candidate is None or candidate.layout != self.layout or self.highlighted
                or len(self.words) != len(candidate.words)):
            return None
        old, new = self.words[-2], candidate.words[-2]
        tolerance, max_width = _hover_limits(self.layout, old)
        for first, second in zip(self.words, candidate.words):
            if (first.word != second.word or abs(first.center[0]-second.center[0]) > tolerance
                    or abs(first.center[1]-second.center[1]) > tolerance):
                return None
        x, y, _, _ = self.layout.question
        if (not old.w <= new.w <= max_width
                or not old.h <= new.h <= math.ceil(old.h*1.25)
                or (old.w, old.h) == (new.w, new.h)
                or not x+new.x <= self.point[0] < x+new.x+new.w
                or not y+new.y <= self.point[1] < y+new.y+new.h):
            return None
        return Offer(self.layout, (*self.words[:-2], new, self.words[-1]), self.point, highlighted=True)


# Whole messages only. No fuzzy substring search, free-form destination,
# generic Yes button, paid confirmation, return trip or party summon.
_OUTBOUND = re.compile(
    r"(?:would you like to )?teleport to (?:the |your )?(?:instant )?adventure\?"
)
# The English client announces an IA by name rather than asking a
# question. Accept a short proper place name only within the whole phrase.
_PLACE = r"[A-Z][A-Za-z'\-]{1,26}"
# The cross-shard Iron Pine offer wrapped immediately after "on". Join
# centered OCR lines as usual and allow just one named shard at the end
# of the destination. Keep every word for pixel and hover comparisons.
_ANNOUNCEMENT = re.compile(
    rf"Your Adventure in {_PLACE}(?: (?:of |of the |the )?{_PLACE}){{0,4}}"
    rf"(?: on {_PLACE})? awaits!"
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
    ordered = tuple(v for row in rows for v in sorted(row, key=lambda v: v.x))
    message = " ".join(v.word for v in ordered)
    if not (_OUTBOUND.fullmatch(message.casefold().replace(" ?", "?"))
            or _ANNOUNCEMENT.fullmatch(message.replace(" !", "!"))):
        return None
    # The in-game cursor extends down and right, potentially obscuring
    # the label needed by the final check. Use the lower-right interior
    # of the confirmed text, never an assumed width of a native control.
    point = (x+yes.x+yes.w-max(1, round(2*scale)), y+yes.y+yes.h-max(1, round(3*scale)))
    return Offer(layout, (*ordered, yes, no), point)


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


def _pixels(layout: Layout, pixels: bytes, *, hover: Word | None = None) -> tuple[int, bytes]:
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
    # Keep the gap above the dot in "awaits!" light enough to separate
    # it from the stem. On Kingsward the gap measured green 56. A title
    # ceiling of 150 maps that to 198 while keeping thin strokes at 78
    # (green 91). Never repair an uncertain title by guessing punctuation.
    # In the label band, fade from background at 155 to solid ink at
    # 181. Keeping the dim bevel made Windows split "Teleport" when the
    # same glyphs moved a few rows. Keep the exact two-word button check.
    gray = (b"\xff"*top + pixels[top:middle].translate(contrast(0, 150))
            + pixels[middle:bottom].translate(contrast(142, 193)) + b"\xff"*(w*h-bottom))
    if hover is not None:
        # Only after an exact unlit reading. The illuminated frame is as
        # bright as the label, so exclude the bevel using the measured
        # text box, including space for the larger font and its descender.
        # The entire title and right half are processed exactly as before.
        # Union of all possible accepted boxes. Word.center rounds down
        # so an odd width includes one more pixel on the right. On the
        # observed 49 px label the old half-width padding admitted a
        # 19x3 flash which Windows sometimes recognized as "=" or "e".
        drift, max_width = _hover_limits(layout, hover)
        center = hover.center[0]
        left = max(0, center-drift-max_width//2)
        right = min(w//2, center+drift+(max_width+1)//2)
        # The cap line stays put. Including just one row above it can
        # merge the "T" into the animated edge at peak brightness.
        top_row = hover.y
        end_row = hover.y+hover.h+max(1, round(layout.scale))
        # The glow can still reach the text box. Discard it below 228
        # but keep antialiasing leading up to the white stroke cores.
        lit = contrast(218, 254)
        panel = bytearray(gray)
        for row in range(middle//w, bottom//w):
            start = row*w
            panel[start:start+w//2] = b"\xff"*(w//2)
            if top_row <= row < end_row:
                span = slice(start+left, start+right)
                panel[span] = pixels[span].translate(lit)
        gray = bytes(panel)
    # Expanding slices in C keeps the UI sampling thread responsive.
    data = bytearray(w*h*factor)
    for column in range(factor):
        data[column::factor] = gray
    stride = w*factor
    raw = b"".join(data[i:i+stride]*factor for i in range(0, len(data), stride))
    return factor, int.to_bytes(w*factor, 4, "little")+int.to_bytes(h*factor, 4, "little")+raw


def read_words(layout: Layout, pixels: bytes, *, hover: Word | None = None) -> list[Word]:
    """One bounded, offline OCR call on Windows. Never logs untrusted text."""
    if sys.platform != "win32":
        raise OSError("RIFT prompt recognition requires Windows English OCR")
    exe = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    factor, data = _pixels(layout, pixels, hover=hover)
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
