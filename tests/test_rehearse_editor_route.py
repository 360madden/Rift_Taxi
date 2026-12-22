"""Exercise the .pyw launch boundary with synthetic plans and no desktop.

Tk and the default browser are always mocked. The real editor may only build
temporary local HTML in these tests. Run python -m unittest discover -s tests
-p test_rehearse_editor_route.py from the repository root.
"""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from rift_taxi.route_plan import save_plan


# A .pyw is a regular Python source file, even on hosts without a GUI.
loader = SourceFileLoader("rehearse_editor_route", str(
    Path(__file__).resolve().parents[1] / "scripts/rehearse_editor_route.pyw"))
launcher = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(launcher)


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve() / "Taxi test"
        self.root.mkdir()
        self.replays = self.root / "artifacts/route-planner/replays"
        self.enterContext(patch.object(launcher, "ROOT", self.root))
        self.ui = Mock()
        self.enterContext(patch.dict(sys.modules, {"tkinter": self.ui}))
        self.open = self.enterContext(patch.object(launcher.webbrowser, "open_new_tab", return_value=True))

    def plan(self, fight=False):
        path = self.root / "A short route.route.json"
        save_plan(path, dict(schema="taxi.route-plan/1", name="A short route", zone="Synthetic",
                             mapId="telara-world", mapSha256=None, intent="travel_and_defend",
                             axisOrder=["x", "y", "z"], upAxis="y", requiresFreshQualification=True,
                             executionEligible=False, points=[
            dict(name="Start", kind="guide", xyz=[0, 1, 0], action="travel", radius=None),
            dict(name="Finish", kind="destination", xyz=[0, 1, 6],
                 action="fight" if fight else "travel", radius=3 if fight else None),
        ]))
        return path

    def replay(self):
        url = self.open.call_args.args[0]
        path, = (p for p in self.replays.glob("*.html") if p.as_uri() == url)
        text = path.read_text(encoding="utf-8")
        return json.loads(re.search(r'id="local-data">(.*?)</script>', text, re.S)[1])["model"]

    def test_picker_opens_a_closed_local_file_and_skips_unplanned_fights(self):
        self.ui.filedialog.askopenfilename.return_value = str(self.plan())
        self.assertEqual(launcher.main([]), 0)
        self.ui.simpledialog.askstring.assert_not_called()
        self.ui.Tk.return_value.destroy.assert_called_once()
        self.assertEqual(self.replay()["status"], "arrived")
        self.assertIn("%20", self.open.call_args.args[0])

    def test_passing_one_plan_keeps_both_replays_and_the_original(self):
        source = self.plan(fight=True)
        original = source.read_bytes()
        for choice, status in ((0, "paused"), (1, "arrived"), (6, "arrived")):
            self.ui.simpledialog.askstring.return_value = str(choice)
            self.assertEqual(launcher.main([str(source)]), 0)
            report = self.replay()
            self.assertEqual(report["status"], status)
            self.assertEqual(len(report["simulatedActions"]), (choice+1)//2)
            self.assertFalse(report["gameInputSent"] or report["executionEligible"])
        self.ui.filedialog.askopenfilename.assert_not_called()
        self.assertEqual(len(list(self.replays.glob("*.html"))), 3)
        self.assertEqual(source.read_bytes(), original)

    def test_cancel_at_either_dialog_writes_and_opens_nothing(self):
        self.ui.filedialog.askopenfilename.return_value = ""
        self.assertEqual(launcher.main([]), 0)
        self.ui.simpledialog.askstring.return_value = None
        self.assertEqual(launcher.main([str(self.plan(fight=True))]), 0)
        self.open.assert_not_called()
        self.ui.messagebox.showerror.assert_not_called()
        self.assertFalse(self.replays.exists())

    def test_successive_groups_at_planned_fight(self):
        source = self.plan(fight=True)
        self.ui.simpledialog.askstring.return_value = "4 × 3"
        self.assertEqual(launcher.main([str(source)]), 0)
        report = self.replay()
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(len(report["waves"]), 3)
        self.assertEqual(len(report["simulatedActions"]), 6)

    def test_damage_rate_in_group_picker(self):
        self.ui.simpledialog.askstring.return_value = "4x5 @ 7"
        self.assertEqual(launcher.main([str(self.plan(fight=True))]), 0)
        report = self.replay()
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["damagePerSecond"], 7)
        self.assertEqual([d["healthAfter"] for d in report["defenses"]], [95, 95])

    def test_missed_heal_in_group_picker(self):
        self.ui.simpledialog.askstring.return_value = "4x3 @ 7!"
        self.assertEqual(launcher.main([str(self.plan(fight=True))]), 0)
        report = self.replay()
        self.assertEqual(report["status"], "arrived")
        self.assertFalse(report["healResponse"])
        self.assertEqual([e["reason"] for e in report["emergencies"]], ["recovery-unconfirmed"])

    def test_shield_failure_and_expiry_in_picker(self):
        path = self.plan(fight=True)
        for choice, reason in (("4x3 @ 7!!", "emergency-health-loss"), ("4x4 @ 7!", "emergency-expired")):
            with self.subTest(choice=choice):
                self.ui.simpledialog.askstring.return_value = choice
                self.assertEqual(launcher.main([str(path)]), 0)
                report = self.replay()
                self.assertEqual(report["status"], "arrived")
                self.assertEqual(report["lastStands"][0]["reason"], reason)

    def test_late_group_in_picker(self):
        self.ui.simpledialog.askstring.return_value = "4x3 @ 7!! +2"
        self.assertEqual(launcher.main([str(self.plan(fight=True))]), 0)
        report = self.replay()
        self.assertEqual(report["status"], "arrived")
        self.assertEqual(report["reinforcements"][0]["remaining"], 4)
        self.assertEqual(report["minimumHealth"], 35)

    def test_multiple_late_pairs_include_a_same_plan_comparison(self):
        self.ui.simpledialog.askstring.return_value = "2x7 @ 5!! +2x4"
        self.assertEqual(launcher.main([str(self.plan(fight=True))]), 0)
        page, = self.replays.glob("*.html")
        data = json.loads(re.search(r'id="local-data">(.*?)</script>', page.read_text(encoding="utf-8"), re.S)[1])
        first, second = data["model"], data["singlePairModel"]
        self.assertEqual(first["planSha256"], second["planSha256"])
        self.assertEqual(first["lateDelays"], second["lateDelays"])
        self.assertEqual(first["status"], "arrived")
        self.assertEqual(len(first["reinforcements"]), 4)
        self.assertEqual(second["status"], "stopped")
        self.assertEqual(len(second["reinforcements"]), 1)

    def test_six_waves_enable_prolonged_rehearsal(self):
        self.ui.simpledialog.askstring.return_value = "4x6"
        self.assertEqual(launcher.main([str(self.plan(fight=True))]),0)
        report = self.replay()
        self.assertEqual(report["status"],"arrived")
        self.assertTrue(report["prolonged"])
        self.assertGreater(report["holds"][0]["seconds"],12)
        self.assertEqual(len(report["simulatedActions"]),12)

    def test_invalid_plan_is_reported_without_a_browser(self):
        path = self.root / "invalid.json"
        path.write_text("{}", encoding="utf-8")
        self.assertEqual(launcher.main([str(path)]), 1)
        self.ui.messagebox.showerror.assert_called_once()
        self.open.assert_not_called()
        self.assertFalse(self.replays.exists())

    def test_browser_failure_reports_the_reopenable_local_path(self):
        self.open.return_value = False
        self.assertEqual(launcher.main([str(self.plan())]), 1)
        path, = self.replays.glob("*.html")
        self.assertIn(str(path), self.ui.messagebox.showerror.call_args.args[1])
