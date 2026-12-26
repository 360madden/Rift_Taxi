"""Private IA review generator tests. Uses no real journal or source geometry."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.ia_field.review import publish


class ReportTests(unittest.TestCase):
    def test_embedded_samples_are_inert_and_json_is_lossless(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = "</script><script>unexpected()</script>\u2028"
            case = dict(passed=True, spells=[marker], rate=2.4, heading=70)
            receipts = dict(runs=[case], checks=[], comparisons=[], matrix=[case],
                            facingMatrix=[dict(case, trace="private-matrix-only")])
            page = publish(root, "run-1", receipts)
            self.assertEqual(json.loads(page.with_name("results.json").read_text("utf8")), receipts)
            content = page.read_text("utf8")
            self.assertNotIn("</script><script>unexpected()", content)
            self.assertNotIn("private-matrix-only", content)
            self.assertNotIn("https://", content)
            self.assertNotIn("http://", content)
            self.assertIn("Content-Security-Policy", content)
            with self.assertRaises(FileExistsError):
                publish(root, "run-1", receipts)
            for tag in ("", ".", "..", "a/../b", "C:/outside", "../sibling"):
                with self.assertRaises(ValueError):
                    publish(root, tag, receipts)
