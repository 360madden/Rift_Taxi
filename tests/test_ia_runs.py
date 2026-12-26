"""File-only IA console and launcher regressions.

Every fixture is temporary. Receipts here can be damaged, incomplete
or user edited. Never start an interpreter, a monitor or a game.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from test_console import invoke
from rift_taxi.ia import installation, launcher


class RunFolderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.runs = self.root/"folder with spaces"/"ia-runs"
        self.addon = self.root/"RiftTaxi"
        self.addon.mkdir()
        for file in installation.source_files():
            (self.addon/file.name).write_bytes(file.read_bytes())
        for name, value in (("addon_directory", self.addon), ("run_directory", self.runs)):
            item = patch.object(installation, name, return_value=value)
            item.start()
            self.addCleanup(item.stop)
        no_child = patch.object(launcher.subprocess, "Popen", side_effect=AssertionError("spawn"))
        no_child.start()
        self.addCleanup(no_child.stop)

    def folder(self, n=1):
        path = self.runs/f"20261223-2200{n:02d}-123456abcdef"
        path.mkdir(parents=True)
        return path

    @staticmethod
    def active(path, *, age=0):
        (path/"launch.json").write_text(json.dumps({
            "started": time.monotonic()-age, "utc": time.time()-age, "seconds": 300,
        }))

    def result(self, path, **fields):
        folder = path/"trial"
        folder.mkdir()
        data = dict(admitted=True, completed=True, released=True, foreground=True, actions=6,
                    lateQuestEvent=False, observations=dict(playerHits=9, objectiveHits=6,
                                                           lastDone=7, lastTotal=8))
        data.update(fields)
        (folder/"result.json").write_text(json.dumps(data), encoding="utf-8")

    def read_json(self, *args, expected=0):
        code, out, err = invoke(*args, "--json")
        self.assertEqual((code, err), (expected, ""), out)
        self.assertNotIn("\033", out)
        return json.loads(out)

    def test_status_is_offline_uses_redirected_documents_and_creates_nothing(self):
        data = self.read_json("status")
        self.assertEqual(data["addon"]["state"], "matched")
        self.assertIsNone(data["latest"])
        self.assertFalse(self.runs.exists())
        self.assertIn("No runs", invoke("ia", "last")[1])
        self.assertEqual(self.read_json("ia", "history")["runs"], [])
        self.assertFalse(self.runs.exists())
        file = self.addon/"panel.lua"
        content = file.read_bytes()
        file.write_bytes(b"1"+content[1:])
        self.assertIn("panel.lua", invoke("status")[1])
        self.assertEqual(self.read_json("status")["addon"]["state"], "changed")
        file.unlink()
        self.assertEqual(self.read_json("status", "--addon", str(self.addon))["addon"]["state"], "missing")

    def test_history_is_newest_first_preserves_separate_group_and_player_evidence(self):
        first, latest = self.folder(1), self.folder(2)
        self.result(latest, completed=False, lateQuestEvent=True, reason="unexpected displacement")
        self.result(first)
        (self.runs/"some-other-taxi-data").mkdir()
        outcome = self.read_json("ia", "last")["run"]
        self.assertEqual(outcome["id"], latest.name)
        self.assertFalse(outcome["success"])
        self.assertIn("late", outcome["title"].lower())
        self.assertEqual(outcome["stats"]["objectiveHits"], 6)
        early = self.read_json("ia", "last", first.name)["run"]
        self.assertTrue(early["success"])
        self.assertIn("group", early["title"].lower())
        self.assertEqual(early["stats"]["playerHits"], 9)
        self.assertIn("7/8", early["detail"])
        self.assertEqual(self.read_json("status")["latest"], outcome)
        self.assertEqual([r["id"] for r in self.read_json("ia", "history")["runs"]],
                         [latest.name, first.name])
        self.assertEqual(len(self.read_json("ia", "history", "--limit", "1")["runs"]), 1)
        self.assertEqual(invoke("ia", "history", "--limit", "10000")[0], 2)

    def test_corrupted_or_contradictory_records_cannot_claim_success(self):
        cases = ("{", "[]", " "*17000, '{"completed":true,"released":false,"released":true,'
                 '"foreground":true,"actions":1}', '{"released":1,"completed":true,"foreground":true}',
                 '{"actions":true,"released":true,"completed":true,"foreground":true}',
                 '{"admitted":false,"completed":true,"actions":0,"released":true,"foreground":true}')
        for n, text in enumerate(cases):
            with self.subTest(n=n):
                root = self.folder(n)
                (root/"trial").mkdir()
                (root/"trial"/"result.json").write_text(text)
                report = self.read_json("ia", "last")["run"]
                self.assertFalse(report["success"])
                self.assertTrue(report["releaseUnknown"])

    def test_same_second_launches_are_ordered_by_actual_start_instead_of_random_id(self):
        older = self.runs/"20261223-220006-ffffffffffff"
        older.mkdir(parents=True)
        self.active(older, age=.5)
        newer = self.runs/"20261223-220006-000000000000"
        newer.mkdir()
        self.active(newer, age=.1)
        self.assertEqual(self.read_json("ia", "last")["run"]["id"], newer.name)
        self.assertEqual([r["id"] for r in self.read_json("ia", "history")["runs"]],
                         [newer.name, older.name])

    def test_legacy_trial_is_reviewable_without_importing_or_writing(self):
        legacy = self.root/"old manual run"
        legacy.mkdir()
        self.result(legacy, completed=False, observations={}, reason="stopped while walking")
        report = self.read_json("ia", "last", "--folder", str(legacy))["run"]
        self.assertFalse(report["success"])
        self.assertIn("unknown", report["detail"].lower())
        self.assertIn("stopped while walking", report["detail"])
        self.assertFalse(self.runs.exists())
        self.assertEqual(invoke("ia", "last", "--folder", str(self.root))[0], 2)
        self.assertEqual(invoke("ia", "last", "--folder", str(legacy), legacy.name)[0], 2)
        self.assertEqual({f.name for f in legacy.rglob("*")}, {"trial", "result.json"})

    def test_launcher_reads_child_phase_instead_of_assuming_its_startup_time(self):
        path = self.folder()
        with patch.object(launcher.time, "monotonic", return_value=100.):
            self.assertEqual(launcher.stage(path).name, "opening")
            file = path/"launch.json"
            file.write_text("{")
            self.assertEqual(launcher.stage(path).name, "waiting")
            file.write_text(json.dumps({"started": 99.5}))
            self.assertEqual(launcher.stage(path).remaining, 5)
            file.write_text(json.dumps({"started": 94.}))
            self.assertEqual(launcher.stage(path).name, "focus")
            (path/"link.json").write_text(json.dumps({"deadline": 124.1}))
            self.assertEqual(launcher.stage(path).remaining, 25)
            (path/"clicked.json").touch()
            self.assertEqual(launcher.stage(path).name, "reading")
            (path/"admission.json").touch()
            self.assertEqual(launcher.stage(path).name, "checking")
            (path/"trial").mkdir()
            log = path/"trial"/"events.jsonl"
            log.write_text('{"event":"start"}')
            self.assertEqual(launcher.stage(path).name, "checking")
            log.write_text('{"event":"start"}\n')
            self.assertEqual(launcher.stage(path).name, "running")
            (path/"STOP").touch()
            self.assertEqual(launcher.stage(path).name, "stopping")

    def test_early_teleport_refusal_warns_even_before_a_departure_is_written(self):
        # No question was examined. Only explicit travel intent justifies
        # the warning. Never present the warning as a confirmed action.
        for i, intent in enumerate((False, True, 1, None), 1):
            path = self.folder(i)
            (path/"launch.json").write_text(json.dumps(dict(teleport=intent)))
            (path/"exit.json").write_text('{"code":2,"reason":"shared progress"}')
            run = self.read_json("ia", "last", path.name)["run"]
            self.assertIn("shared progress", run["detail"])
            self.assertEqual("group now" in run["detail"], intent is True)
            self.assertEqual(run["title"], "Trial did not start")

    def test_unaccepted_offer_always_flags_the_pending_group_decision(self):
        # A technical failure message used to hide the travel warning.
        # The game can remove an inactive player while the offer sits open.
        path = self.folder()
        (path/"travel").mkdir()
        data = dict(attempted=False, clicked=False, arrived=False, released=False,
                    reason="IA question changed or closed on hover")
        (path/"travel"/"result.json").write_text(json.dumps(data))
        run = self.read_json("ia", "last")["run"]
        self.assertIn("hover", run["detail"])
        self.assertIn("group", run["detail"].lower())
        self.assertIn("now", run["detail"].lower())
        self.assertFalse(run["success"] or run["releaseUnknown"])

    def test_teleport_stops_report_the_click_even_if_no_trial_started(self):
        path = self.folder()
        (path/"travel").mkdir()
        (path/"STOP").touch()
        (path/"exit.json").write_text('{"code":2}')

        def review(**fields):
            data = dict(attempted=False, clicked=False, arrived=False, released=False,
                        reason="Check the RIFT prompt now")
            (path/"travel"/"result.json").write_text(json.dumps(dict(data, **fields)))
            return self.read_json("ia", "last")["run"]

        skipped = review()
        self.assertIn("prompt", skipped["detail"])
        self.assertFalse(skipped["releaseUnknown"])
        with patch("rift_taxi.ia.sight_map.load", side_effect=AssertionError("no map needed")):
            data = self.read_json("ia", "last", "--sight", "--folder", str(path))
            self.assertEqual(data["run"], skipped)
            self.assertIsNone(data["sight"])
            code, out, err = invoke("ia", "last", "--sight")
            self.assertEqual(code, 0, err)
            self.assertIn(skipped["title"], out)
            self.assertIn("No trial to review", out)
            self.assertNotIn("Damage attempts", out)
            self.assertEqual(invoke("ia", "last", "--sight", "--verify-hunt")[0], 2)
        self.assertTrue(review(attempted=True)["releaseUnknown"])
        self.assertTrue(self.read_json("ia", "last", "--sight")["run"]["releaseUnknown"])
        waiting = review(attempted=True, clicked=True, released=True)
        self.assertIn("Teleport", waiting["detail"])
        self.assertIn("arrival", waiting["title"].lower())
        self.assertNotIn("before game input", waiting["detail"])
        self.assertFalse(waiting["success"] or waiting["releaseUnknown"])
        landed = review(attempted=True, clicked=True, arrived=True, released=True)
        self.assertIn("arrived", landed["title"].lower())
        self.assertFalse(landed["success"])
        self.assertEqual(self.read_json("ia", "last", "--sight")["run"], landed)
        self.result(path)
        self.assertTrue(review(attempted=True, clicked=True, arrived=True)["releaseUnknown"])
        # Once there is a trial, missing or damaged evidence still fails review.
        self.assertEqual(invoke("ia", "last", "--sight")[0], 2)

    def test_history_uses_the_child_exit_code_and_never_prints_raw_identifiers(self):
        path = self.folder()
        self.result(path, reason="server\n\033[2J", actor=12344321, device="private-id")
        (path/"exit.json").write_text(json.dumps({"code": 1}))
        result = self.read_json("ia", "last")["run"]
        self.assertFalse(result["success"])
        self.assertNotIn("private-id", json.dumps(result))
        self.assertNotIn("12344321", json.dumps(result))
        self.assertNotIn("\033", invoke("ia", "last")[1])

    def test_managed_result_needs_a_matching_successful_exit_before_success(self):
        # A controller can finish writing its result and still fail during
        # shutdown. There must be no transient green result in that window.
        path = self.folder()
        self.active(path)
        self.result(path)
        pending = self.read_json("ia", "last")["run"]
        self.assertFalse(pending["success"])
        self.assertIn("exit", pending["title"].lower())
        self.assertEqual(pending["stats"]["playerHits"], 9)
        (path/"exit.json").write_text('{"code":0}')
        self.assertTrue(self.read_json("ia", "last")["run"]["success"])

    def test_stop_is_scoped_idempotent_and_never_claims_release(self):
        path = self.folder()
        self.active(path)
        stage = self.read_json("ia", "last")["run"]
        self.assertFalse(stage["success"])
        code, text, err = invoke("ia", "stop")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("requested", text.lower())
        self.assertNotIn("inputs released", text.lower())
        self.assertTrue((path/"STOP").is_file())
        (path/"STOP").write_text("already stopped")
        self.assertEqual(invoke("ia", "stop", path.name)[0], 0)
        self.assertEqual((path/"STOP").read_text(), "already stopped")

    def test_no_ambiguous_outside_or_stale_cancellation(self):
        one, two, old, done = [self.folder(i) for i in range(4)]
        self.active(one)
        self.active(two)
        self.active(old, age=3600)
        self.active(done)
        self.result(done)
        self.assertEqual(invoke("ia", "stop")[0], 2)
        for value in ("..", "../..", str(self.addon), old.name, done.name, one.name+"x"):
            self.assertEqual(invoke("ia", "stop", value)[0], 2)
        self.assertFalse(list(self.root.rglob("STOP")))
        self.assertEqual(invoke("ia", "stop", two.name)[0], 0)
        self.assertEqual(list(self.root.rglob("STOP")), [two/"STOP"])

    def test_an_empty_explicit_id_cannot_turn_into_an_implicit_stop(self):
        path = self.folder()
        self.active(path)
        self.assertEqual(invoke("ia", "stop", "")[0], 2)
        self.assertFalse((path/"STOP").exists())

    def test_links_never_redirect_stop_or_history(self):
        outside = self.root/"other"
        outside.mkdir()
        self.active(outside)
        link = self.folder()
        link.rmdir()
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            # Reproduce a junction's resolved parent even on a Windows
            # runner without permission to create a real symlink.
            link.mkdir()
            self.active(link)
            resolve = Path.resolve
            def redirected(path, *args, **kwargs):
                return outside if path == link else resolve(path, *args, **kwargs)
            with patch.object(Path, "resolve", redirected):
                self.assertEqual(invoke("ia", "stop", link.name)[0], 2)
                self.assertEqual(self.read_json("ia", "history")["runs"], [])
            self.assertFalse((link/"STOP").exists())
            return
        self.assertEqual(invoke("ia", "stop", link.name)[0], 2)
        self.assertFalse((outside/"STOP").exists())
        self.assertEqual(self.read_json("ia", "history")["runs"], [])
