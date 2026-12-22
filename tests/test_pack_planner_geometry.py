"""Synthetic planner-mesh tests. No local game exports are required."""
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import pack_planner_geometry as geometry


# Grid cells run from X 10 to 16 and Z 20 to 24. Distinct heights
# expose accidental transposition, reflection and changes to the Y axis.
NODES = b"".join(f"v {10+2*i} {10*j+i} {20+2*j}\n".encode()
                 for j in range(3) for i in range(4))


class TerrainCoverageTests(unittest.TestCase):
    def grid(self, faces, nodes=NODES):
        heights, cells = geometry.terrain_mesh(nodes + faces)
        return geometry.terrain_grid(heights, cells, 10, 20, 4, 3)

    def test_both_diagonals_count_and_holes_use_cell_stride(self):
        # Top left and bottom right have complete but opposite diagonals.
        # The middle lower cell has all four corners but only one triangle.
        grid = self.grid(b"f 1 2 5\nf 2 6 5\nf 7 8 12\nf 7 12 11\nf 6 7 10\n")
        self.assertEqual(grid["heights"], [0, 1, 2, 3, 10, 11, 12, 13, 20, 21, 22, 23])
        self.assertEqual(grid["invalidCells"], [1, 2, 3, 4])

    def test_missing_vertex_is_unknown_and_no_cells_are_invented(self):
        grid = self.grid(b"f 7 8 11\n", NODES.rsplit(b"v ", 1)[0])
        self.assertIsNone(grid["heights"][-1])
        self.assertEqual(grid["invalidCells"], list(range(6)))

    def test_duplicate_or_overlapping_faces_cannot_complete_a_cell(self):
        for second in (b"f 5 2 1\n", b"f 1 2 6\n"):
            with self.subTest(second=second), self.assertRaises(ValueError):
                self.grid(b"f 1 2 5\n" + second)

    def test_duplicate_seam_vertices_must_agree(self):
        grid = self.grid(b"f 1 2 5\nf 2 6 5\n", NODES + b"v 10 0 20\n")
        self.assertNotIn(0, grid["invalidCells"])
        with self.assertRaises(ValueError):
            self.grid(b"", NODES + b"v 10 0.1 20\n")

    def test_refuse_out_of_grid_faces_and_invalid_indices(self):
        for face in (b"f 1 3 6\n", b"f 1 2 0\n", b"f 1 2 13\n", b"f 1 2 2\n"):
            with self.subTest(face=face), self.assertRaises(ValueError):
                self.grid(face)

    def test_diagonal_pattern_matches_source_faces_and_mask(self):
        # Even cells share the (0,0) to (2,2) diagonal. Odd cells share
        # the other diagonal. Each set below records the two omitted corners.
        even, odd = {(0, 2), (2, 0)}, {(0, 0), (2, 2)}
        grid = dict(xMin=8, zMin=20, step=2, cols=3, rows=3, invalidCells=[2, 3])
        faces = {(8, 20): even, (10, 20): odd, (8, 22): {(0, 0)}}
        self.assertEqual(geometry.diagonal_counts(grid, faces),
                         {"even": 1, "odd": 1, "partial": 1, "empty": 1})
        for key, wrong in [((8, 20), odd), ((10, 20), even), ((8, 22), {(2, 0)})]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "diagonal"):
                geometry.diagonal_counts(grid, {**faces, key: wrong})
        for mask in ([3], [2], [1, 2, 3]):
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, "mask"):
                geometry.diagonal_counts(dict(grid, invalidCells=mask), faces)

    def test_read_only_check_refuses_changed_output_before_opening_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "geometry.json"
            base.write_bytes(b"edited")
            with (patch.object(geometry, "OUTPUT", base),
                  patch("sys.argv", ["pack", "world", "patch", "--verify-diagonals"]),
                  patch("sys.stderr", StringIO()) as err, self.assertRaises(SystemExit)):
                geometry.main()
            self.assertIn("changed", err.getvalue())
            self.assertEqual(base.read_bytes(), b"edited")

    def test_extended_option_is_separate_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve() / "geometry.json"
            extra = base.with_name("geometry-extended.json")
            base.write_bytes(b"original")
            data = {"features": []}
            with (patch.object(geometry, "OUTPUT", base),
                  patch.object(geometry, "pack", return_value=data) as pack,
                  patch.object(geometry, "extend_terrain") as extend,
                  patch("sys.argv", ["pack", "world", "patch", "--extended"]),
                  patch("sys.stdout", StringIO()), patch("sys.stderr", StringIO())):
                geometry.main()
                with self.assertRaises(SystemExit) as refused:
                    geometry.main()
                self.assertEqual(refused.exception.code, 2)
                pack.assert_called_once_with(Path("world"), Path("patch"))
                extend.assert_called_once_with(Path("world"), data)
            self.assertEqual(base.read_bytes(), b"original")
            self.assertEqual(extra.read_bytes(), b'{"features":[]}')

    def test_extension_requires_the_reviewed_source_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / geometry.SIX[0] / "scenes" / "test"
            folder.mkdir(parents=True)
            (folder / "scene.obj").write_bytes(NODES)
            with self.assertRaisesRegex(ValueError, "changed"):
                geometry.extend_terrain(Path(tmp), {})
