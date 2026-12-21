"""Synthetic 2×2 map export. No real imagery, source archives or network."""
import base64
import hashlib
import io
import json
from pathlib import Path
import random
import tempfile
import unittest

from scripts import pack_planner_tiles as tiles

try:
    from PIL import Image
except ImportError:
    Image = None  # Optional offline packer dependency, never a runtime import.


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

    @unittest.skipUnless(Image, "Pillow is needed to encode synthetic tiles")
    def test_overview_registration_and_lossless_detail(self):
        # North-west is red, south-west blue. A noisy pair tests both the
        # retained detail PNG and the optional smaller browser JPEG.
        noisy = Image.frombytes("RGB", (256, 256), random.Random(8).randbytes(256 * 256 * 3))
        cells = [self.source(512, 1024, Image.new("RGB", (256, 256), "red")),
                 self.source(768, 1024, noisy),
                 self.source(512, 1280, Image.new("RGB", (256, 256), "blue")),
                 self.source(768, 1280, noisy)]
        doc = json.loads(self.pack(cells, [cells[1]]))
        self.assertEqual(doc["tiles"][1], cells[1])
        self.assertTrue(doc["tiles"][3]["src"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(doc["tiles"][3]["sha256"], cells[3]["sha256"])
        view = doc["overview"]
        self.assertEqual([view[k] for k in ("xMin", "zMin", "xMax", "zMax")], [512, 1024, 1024, 1536])
        raw = base64.b64decode(view["src"].split(",")[1])
        self.assertEqual(view["sha256"], hashlib.sha256(raw).hexdigest())
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(image.size, (64, 64))
            self.assertEqual(image.getpixel((8, 8)), (255, 0, 0))
            self.assertEqual(image.getpixel((8, 40)), (0, 0, 255))

    @unittest.skipUnless(Image, "Pillow is needed to encode synthetic tiles")
    def test_detail_requires_both_source_identity_and_pixels(self):
        cell = self.source(0, 0, Image.new("RGB", (256, 256), "red"))
        blue = self.source(0, 0, Image.new("RGB", (256, 256), "blue"))
        for invalid in (blue, dict(cell, sha256="f" * 64), dict(cell, src="file:///not-opened")):
            with self.assertRaises(ValueError):
                self.pack([cell], [invalid])
