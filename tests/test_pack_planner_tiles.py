"""Test the offline map packer with temporary synthetic tiles.

Run with unittest discovery, including under Python -S. The portable codec
uses a private test format. When Pillow is installed, the same assertions
also exercise real PNG/JPEG encoding. No production imagery or network.
"""
import base64
from contextlib import nullcontext
from functools import wraps
import hashlib
import io
import json
from pathlib import Path
import random
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from scripts import pack_planner_tiles as tiles

try:
    from PIL import Image
except ModuleNotFoundError as exc:
    if exc.name != "PIL":
        raise  # A broken installation should fail the real integration check.
    Image = None


class SyntheticImage:
    """Small RGB(A) raster for exercising the packer without native codecs.

    Header and compressed pixels travel through the real layer files and
    data URLs. Only the image API is substituted. In particular, sizing,
    placement, alpha decisions and detail comparisons remain in tiles.pack.
    """

    is_animated = False
    header = struct.Struct(">4sHHB")

    def __init__(self, mode, size, pixels):
        self.mode, self.size = mode, size
        self.pixels = bytearray(pixels)
        if mode not in ("RGB", "RGBA") or len(pixels) != size[0] * size[1] * len(mode):
            raise ValueError("invalid synthetic raster")

    @classmethod
    def new(cls, mode, size, color=(0, 0, 0)):
        return cls(mode, size, bytes(color) * (size[0] * size[1]))

    @classmethod
    def frombytes(cls, mode, size, pixels):
        return cls(mode, size, pixels)

    def save(self, stream, *, format, **options):
        if format == "PNG":
            stream.write(self.header.pack(b"TEST", *self.size, len(self.mode)))
            stream.write(zlib.compress(self.pixels, options.get("compress_level", 6)))
        elif format == "JPEG" and self.mode == "RGB":
            # Quantization makes noisy RGB smaller. The packer still has
            # to compare encoded sizes before replacing the original.
            stream.write(zlib.compress(bytes(v & 0xc0 for v in self.pixels)))
        else:
            raise ValueError("unsupported synthetic encoding")

    @classmethod
    def open(cls, stream, formats=None):
        magic, w, h, channels = cls.header.unpack(stream.read(cls.header.size))
        if magic != b"TEST" or formats not in (None, ["PNG"]):
            raise ValueError("unexpected synthetic format")
        return nullcontext(cls("RGBA"[:channels], (w, h), zlib.decompress(stream.read())))

    def convert(self, mode):
        if mode == self.mode:
            return self
        pixels = bytearray([255]) * (self.size[0] * self.size[1] * len(mode))
        for c in range(3):
            pixels[c::len(mode)] = self.pixels[c::len(self.mode)]
        return type(self)(mode, self.size, pixels)

    def getextrema(self):
        channels = (self.pixels[c::len(self.mode)] for c in range(len(self.mode)))
        return tuple((min(band), max(band)) for band in channels)

    def tobytes(self):
        return bytes(self.pixels)

    def getpixel(self, point):
        x, y = point
        i = (y * self.size[0] + x) * len(self.mode)
        return tuple(self.pixels[i:i + len(self.mode)])

    def reduce(self, factor):
        # Sampling suffices for registration. The colored corners are
        # constant and no test assumes Pillow's exact filtering kernel.
        w, h = self.size
        data = b"".join(bytes(self.getpixel((x, y)))
                        for y in range(0, h, factor) for x in range(0, w, factor))
        return type(self)(self.mode, (w // factor, h // factor), data)

    def paste(self, image, origin):
        x, y = origin
        stride = image.size[0] * len(image.mode)
        for row in range(image.size[1]):
            i = ((y + row) * self.size[0] + x) * len(self.mode)
            self.pixels[i:i + stride] = image.pixels[row * stride:(row + 1) * stride]


def with_codecs(check):
    """Scope the synthetic module to the packer's lazy imports in one case."""
    @wraps(check)
    def run(self):
        with self.subTest(codec="portable"), patch.dict(sys.modules, {"PIL": SimpleNamespace(Image=SyntheticImage)}):
            check(self, SyntheticImage)
        if Image is not None:
            with self.subTest(codec="Pillow"):
                check(self, Image)
    return run


def row(x, z, value=1):
    return dict(xMin=x, zMin=z, xMax=x + 256, zMax=z + 256, top="minZ",
                src=tiles.PNG, sha256=f"{value:064x}")


class MapPackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def write(self, name, cells):
        data = json.dumps(dict(schema=tiles.SCHEMA, tiles=cells)).encode()
        (self.folder / name).write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def pack(self, world, detail):
        return tiles.pack(
            self.folder, world_sha256=self.write("tiles-world-lossless.json", world),
            detail_sha256=self.write("tiles-silverwood.json", detail),
        )

    def test_grid_fails_closed_before_pixel_decoding(self):
        # Every test environment can check pins, gaps, duplicate cells, map
        # orientation and conflicting geographic extents without Pillow.
        a, b = row(0, 0), row(256, 0)
        for world, detail in (([a, a], [a]), ([a, row(512, 0)], [a]), ([a], [b]),
                              ([dict(a, top="maxZ")], [a]), ([dict(a, xMax=128)], [a])):
            with self.subTest(world=world), self.assertRaises(ValueError):
                self.pack(world, detail)
        with self.assertRaisesRegex(ValueError, "changed layer"):
            tiles.pack(self.folder)

    @staticmethod
    def source(x, z, image):
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        cell = row(x, z, 1 + x + z * 10)
        cell["src"] += base64.b64encode(stream.getvalue()).decode("ascii")
        return cell

    @with_codecs
    def test_overview_registration_and_lossless_detail(self, codec):
        # North-west is red, south-west blue. A noisy pair tests both the
        # retained detail PNG and the optional smaller browser JPEG.
        noisy = codec.frombytes("RGB", (256, 256), random.Random(8).randbytes(256 * 256 * 3))
        cells = [self.source(512, 1024, codec.new("RGB", (256, 256), (255, 0, 0))),
                 self.source(768, 1024, noisy),
                 self.source(512, 1280, codec.new("RGB", (256, 256), (0, 0, 255))),
                 self.source(768, 1280, noisy)]
        doc = json.loads(self.pack(cells, [cells[1]]))
        self.assertEqual(doc["tiles"][0], cells[0])  # Small solid PNG.
        self.assertEqual(doc["tiles"][1], cells[1])
        self.assertTrue(doc["tiles"][3]["src"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(doc["tiles"][3]["sha256"], cells[3]["sha256"])
        view = doc["overview"]
        self.assertEqual([view[k] for k in ("xMin", "zMin", "xMax", "zMax")], [512, 1024, 1024, 1536])
        raw = base64.b64decode(view["src"].split(",")[1])
        self.assertEqual(view["sha256"], hashlib.sha256(raw).hexdigest())
        with codec.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.size, (64, 64))
            self.assertEqual(image.getpixel((8, 8)), (255, 0, 0))
            self.assertEqual(image.getpixel((8, 40)), (0, 0, 255))
            self.assertEqual(image.getpixel((40, 40)), noisy.reduce(8).getpixel((8, 8)))

    @with_codecs
    def test_large_translucent_tile_stays_lossless_outside_detail(self, codec):
        # A noisy tile would normally get the smaller lossy encoding.
        # Varying alpha makes this unsafe even outside the pinned detail.
        first = self.source(0, 0, codec.new("RGB", (256, 256)))
        noisy = codec.frombytes("RGBA", (256, 256), random.Random(9).randbytes(256 * 256 * 4))
        translucent = self.source(256, 0, noisy)
        doc = json.loads(self.pack([first, translucent], [first]))
        self.assertEqual(doc["tiles"][1], translucent)

    @with_codecs
    def test_detail_requires_both_source_identity_and_pixels(self, codec):
        cell = self.source(0, 0, codec.new("RGB", (256, 256), (255, 0, 0)))
        blue = self.source(0, 0, codec.new("RGB", (256, 256), (0, 0, 255)))
        for invalid in (blue, dict(cell, sha256="f" * 64)):
            with self.assertRaisesRegex(ValueError, "detail does not match world"):
                self.pack([cell], [invalid])
        with self.assertRaisesRegex(ValueError, "embedded lossless PNG"):
            self.pack([cell], [dict(cell, src="file:///not-opened")])
        with self.assertRaisesRegex(ValueError, "256-square PNG"):
            self.pack([cell], [self.source(0, 0, codec.new("RGB", (256, 128)))])
