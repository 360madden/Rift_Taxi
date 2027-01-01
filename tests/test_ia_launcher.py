"""Test the optional launcher without creating a window or a child process.

Temporary folders mimic an installed add-on and a private run directory.
No user files, actual RIFT processes or native input APIs are accessed.
"""
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch

from rift_taxi.ia import launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        # Hosted Windows can hand us a short 8.3 spelling of TEMP. The
        # launcher resolves both paths before passing them to CreateProcess.
        self.root = Path(scratch.name).resolve(strict=True)
        # Session's working directory alone does not choose the private
        # map used for the install check. Isolate that lookup too, keeping
        # the real byte-for-byte launch gate active on the scratch files.
        self.enterContext(patch.object(launcher.installation, "run_directory",
                                       return_value=self.root/"artifacts"/"ia-runs"))
        self.game = self.root/"game interface"/"AddOns"/"RiftTaxi"
        self.game.mkdir(parents=True)
        for item in launcher.source_files():
            (self.game/item.name).write_bytes(item.read_bytes())
        self.interpreter = self.root/"custom python"/"python.exe"
        self.interpreter.parent.mkdir()
        self.interpreter.touch()
        self.process = Mock()
        self.process.poll.return_value = None
        mock = patch.object(launcher.subprocess, "Popen", return_value=self.process)
        self.start = mock.start()
        self.addCleanup(mock.stop)
        # Exercise normalization even on systems without short paths.
        alias = self.interpreter.parent/".."
        self.session = launcher.Session(alias, alias/"custom python"/"python.exe")
        self.addCleanup(self.session.stop)

    def test_never_starts_without_an_explicit_command_and_matching_files(self):
        self.start.assert_not_called()
        self.assertTrue(launcher.addon_matches(self.game))
        self.assertEqual({path.name for path in launcher.source_files()},
                         {"RiftAddon.toc", "objectives.lua", "tasks.lua", "mapdata.lua", "map.lua",
                          "model.lua", "combat.lua",
                          "utility.lua", "recovery.lua", "experience.lua", "client.lua", "discovery.lua", "survey.lua",
                          "actions.lua", "link.lua", "panel.lua"})
        file = self.game/"tasks.lua"
        file.write_text("changed")
        with self.assertRaisesRegex(ValueError, "add-on"):
            self.session.start(self.game, 300, 1.)
        file.unlink()
        self.assertFalse(launcher.addon_matches(self.game))
        self.start.assert_not_called()
        self.assertIsNone(self.session.path)

    def test_only_the_scratch_profile_can_change_launch_eligibility(self):
        # The bundled fixture starts blank. Selecting an optional profile
        # must disarm launch until the corresponding data file is installed.
        from rift_taxi.ia import installer
        from test_ia_map_profile import encode, example
        self.assertTrue(launcher.addon_matches(self.game))
        profile = self.root/"artifacts"/"ia-map.json"
        profile.parent.mkdir(exist_ok=True)
        profile.write_bytes(encode(example()))
        with self.assertRaisesRegex(ValueError, "mapdata.lua"):
            self.session.start(self.game, 60, 1.)
        self.start.assert_not_called()
        installer.install(self.game, update=True)
        self.assertTrue(launcher.addon_matches(self.game))
        profile.unlink()
        self.assertFalse(launcher.addon_matches(self.game))
        self.start.assert_not_called()

    def test_current_player_only_with_private_paths_and_no_restart(self):
        self.session.start(self.game, 120, .8)
        first = self.session.path
        argv = self.start.call_args.args[0]
        self.assertEqual(argv[:6], [str(self.interpreter), "-E", "-s", "-B", "-m", "rift_taxi.ia"])
        self.assertEqual(argv[6:], ["--start-current", str(first), "--seconds", "120", "--ui-scale", "0.8",
                                    "--watch-launcher"])
        self.assertEqual(self.start.call_args.kwargs["stdin"], launcher.subprocess.PIPE)
        self.assertEqual(first.parent, self.root/"artifacts"/"ia-runs")
        self.assertFalse(first.exists())
        self.assertEqual(self.start.call_args.kwargs["cwd"], self.root)
        self.assertFalse(self.start.call_args.kwargs.get("shell"))
        with self.assertRaises(RuntimeError):
            self.session.start(self.game, 60, 1.)
        self.assertIsNone(self.session.poll())
        self.start.assert_called_once()
        # Stop can race with the child creating its receipt. Always
        # prevent admission and never terminate the release worker.
        self.session.stop()
        self.session.stop()
        self.process.stdin.close.assert_called()
        self.assertTrue((first/"STOP").is_file())
        self.process.terminate.assert_not_called()
        self.process.kill.assert_not_called()
        self.process.poll.return_value = 2
        self.start.call_args.kwargs["stderr"].write(b"RIFT Taxi: cancelled before foreground check\n")
        message = self.session.poll()
        self.assertIn("cancelled", message.detail)
        # Compare future runs by the actual policy bundle seen before
        # launch. This metadata belongs outside the input/worker process.
        meta = json.loads((first/"exit.json").read_text())["development"]
        self.assertEqual(meta["addonOnDisk"], launcher.installation.version())
        self.assertRegex(meta["policySHA256"], "^[0-9a-f]{64}$")
        self.assertEqual(meta["freshRequested"], False)
        self.assertNotIn("character", meta)
        self.assertFalse(message.success)
        self.assertIsNone(self.session.poll())
        self.start.assert_called_once()
        self.session.start(self.game, 60, 1.)
        self.assertNotEqual(self.session.path, first)
        self.session.poll()

    def test_teleport_requires_an_explicit_flag_and_still_watches_parent(self):
        self.session.start(self.game, 360, 1., teleport=True, facing=True, sight=True)
        command = self.start.call_args.args[0]
        self.assertIn("--teleport", command)
        self.assertIn("--facing", command)
        self.assertIn("--sight", command)
        self.assertIn("--watch-launcher", command)
        # The mock has no real process to exit on STOP. Complete the
        # lifecycle here so poll closes the child's temporary stderr.
        self.process.poll.return_value = 2
        self.session.poll()
        self.assertTrue(self.start.call_args.kwargs["stderr"].closed)

    def test_invalid_options_cannot_start(self):
        for seconds, scale in ((0, 1.), (601, 1.), (True, 1.), (300, .49), (60, float("nan")),
                               (300, 2.01), (60, True)):
            with self.assertRaises(ValueError):
                self.session.start(self.game, seconds, scale)
        self.start.assert_not_called()

    def test_parent_channel_closes_even_when_stop_marker_is_denied(self):
        self.session.start(self.game, 30, 1.)
        with patch.object(launcher.runs, "request_stop", side_effect=PermissionError("denied")):
            with self.assertRaises(PermissionError):
                self.session.stop()
        self.process.stdin.close.assert_called_once()
        self.assertTrue(self.session.busy)
        self.process.poll.return_value = 1
        self.assertFalse(self.session.poll().success)
        self.assertFalse(self.session.busy)

    def test_group_credit_and_actual_participation_are_reported_separately(self):
        self.session.start(self.game, 60, 1.)
        folder = self.session.path/"trial"
        folder.mkdir(parents=True)
        data = dict(completed=True, released=True, foreground=True, actions=2,
                    observations=dict(playerHits=0, objectiveHits=0, lastDone=7, lastTotal=8))
        (folder/"result.json").write_text(json.dumps(data), encoding="utf-8")
        self.process.poll.return_value = 0
        message = self.session.poll()
        self.assertTrue(message.success)
        self.assertIn("group", message.title.lower())
        self.assertIn("7/8", message.detail)
        self.assertIn("0 player hits", message.detail)
        self.assertFalse(self.session.busy)

    def test_no_input_does_not_promote_group_progress_to_a_successful_run(self):
        data = dict(completed=True, released=True, foreground=True, admitted=True, actions=0,
                    observations=dict(playerHits=0, objectiveHits=0, firstDone=3, firstTotal=10,
                                      lastDone=9, lastTotal=10))
        for code in (0, 1):
            report = launcher.outcome(data, code)
            self.assertFalse(report.success)
            self.assertIn("no input", report.title.lower())
            self.assertIn("3/10", report.detail)
            self.assertIn("9/10", report.detail)

    def test_failures_and_late_events_never_appear_as_success(self):
        cases = [
            (dict(completed=False, lateQuestEvent=True, released=True, foreground=True), "late"),
            (dict(completed=True, released=False, foreground=True), "release"),
            (dict(completed=True, released=True, foreground=False), "foreground"),
            (dict(completed=True, released=True, foreground=True), "stopped"),
        ]
        for data, word in cases:
            with self.subTest(word=word):
                message = launcher.outcome(data, 1)
                self.assertFalse(message.success)
                self.assertIn(word, (message.title+" "+message.detail).lower())

    def test_zero_action_rejection_identifies_startup_without_claiming_release(self):
        rejected = dict(admitted=False, completed=False, actions=0, released=False,
                        reason="operator input during worker startup")
        message = launcher.outcome(rejected, 1)
        self.assertEqual(message.title, "Trial did not start")
        self.assertEqual(message.detail, rejected["reason"])
        self.assertFalse(message.success or message.release_unknown)
        for change in (dict(admitted=True), dict(actions=1), dict(completed=True), dict(actions=False)):
            self.assertTrue(launcher.outcome({**rejected, **change}, 1).release_unknown)
        contradictory = dict(rejected, completed=True, released=True, foreground=True)
        self.assertFalse(launcher.outcome(contradictory, 0).success)

    def test_missing_or_invalid_receipt_cannot_claim_release(self):
        for contents in (None, "incomplete", "[]", '{"completed":true}'):
            self.session.start(self.game, 60, 1.)
            folder = self.session.path/"trial"
            folder.mkdir(parents=True)
            if contents:
                (folder/"result.json").write_text(contents)
            self.process.poll.return_value = 1
            message = self.session.poll()
            self.assertFalse(message.success)
            self.assertIn("release", message.title.lower())
            self.assertTrue(message.release_unknown)

    def test_closing_the_window_requests_stop_and_waits_for_the_receipt(self):
        # Load only the class. No Tk instance, native desktop, child
        # process or wall clock is required on the Linux CI runners.
        script = Path(__file__).resolve().parents[1]/"scripts"/"start_adventure.pyw"
        window = runpy.run_path(str(script))["Window"]
        for released in (True, False):
            app = window.__new__(window)
            app.root, app.session, app.show = Mock(), Mock(), Mock()
            app.set_busy = Mock()
            for name in ("primary", "length_box", "scale_box", "browse", "open_files"):
                setattr(app, name, Mock())
            app.session.busy = True
            app.session.path = self.root
            app.close()
            app.session.stop.assert_called_once()
            app.root.destroy.assert_not_called()
            app.session.busy = False
            app.finish(launcher.outcome(dict(completed=False, released=released, foreground=True), 1))
            self.assertEqual(app.root.destroy.called, released)
            self.assertEqual(app.root.bell.called, not released)
            if not released:
                self.assertIn("unconfirmed", app.show.call_args.args[0])

    def test_cli_spawn_failure_does_not_leave_an_active_session(self):
        self.start.side_effect = OSError("spawn denied")
        with self.assertRaisesRegex(OSError, "denied"):
            self.session.start(self.game, 60, 1.)
        self.assertFalse(self.session.busy)
        self.assertTrue(self.start.call_args.kwargs["stderr"].closed)
        self.assertIsNone(self.session.path)
