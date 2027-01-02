"""Portable tests of the Windows launcher's settings and state transitions.

Import without Tk, a desktop, a running game or a clipboard. The same
parser must understand every copied PowerShell command. Fakes exercise
busy/closing behavior without sending keys or starting child processes.
"""
import importlib
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

class WindowTests(TestCase):
    def setUp(self):
        self.window = importlib.import_module("rift_taxi.ia.window")

    def test_preview_and_start_copy_the_exact_active_settings(self):
        for verb in ("preview", "start"):
            with self.subTest(verb=verb):
                task = self.window.request(verb, "Birch@World", "80%", "3 min", "5 s", None)
                self.assertEqual(task.args.command, verb)
                self.assertEqual(task.args.character, "Birch@World")
                self.assertAlmostEqual(task.args.scale, .8)
                self.assertIn("ia "+verb+" ", task.command)
                self.assertIn("--scale 80", task.command)
                self.assertIn("--character", task.command)
                if verb == "start":
                    self.assertEqual(task.args.seconds, 180)
                    self.assertIn("--minutes 3", task.command)
                    self.assertNotIn("--delay", task.command)
                else:
                    self.assertEqual(task.args.delay, 5)
                    self.assertNotIn("--minutes", task.command)

    def test_windows_shortcut_opens_without_console_streams(self):
        # The .lnk invokes pythonw. Unlike python.exe --check, it may have
        # no sys.stdout or sys.stderr during the entire lifetime of the GUI.
        cmd = self.window.commands
        with patch("sys.stdout", None), patch("sys.stderr", None), \
                patch.object(cmd, "windows", return_value=True), \
                patch.object(self.window, "open_window", return_value=0) as show:
            self.assertEqual(cmd.run(["ui"]), 0)
            show.assert_called_once_with(check=False, folder=None)
            show.side_effect = RuntimeError("Tk unavailable")
            self.assertEqual(cmd.run(["ui", "--check"]), 2)

    def test_copied_command_is_literal_powershell_and_portable_between_directories(self):
        ui = self.window
        folder = Path("RIFT $x 'quoted' (old) & copy")
        with patch.object(ui.installation, "checkout", return_value=Path("folder with spaces")):
            command = ui.request("start", "Ash O'Neil@World", "100", "1 min", "5 s", folder).command
            self.assertIn("taxi.py'", command)
            self.assertIn("--character 'Ash O''Neil@World'", command)
            self.assertIn("--addon 'RIFT $x ''quoted'' (old) & copy'", command)
        with patch.object(ui.installation, "checkout", return_value=None):
            command = ui.request("start", "", "100", "1 min", "5 s", None).command
            self.assertTrue(command.startswith("rift-taxi ia start "))
            self.assertNotIn("--character", command)
        for invalid in ("a\nb", "a\tb", "a\rb", "a\0b", "a’b"):
            with self.assertRaises(ValueError):
                ui.powershell_arg(invalid)

    def test_no_empty_or_out_of_bounds_settings_can_be_copied(self):
        for verb, name, scale, length in (("preview", "Z@", "100", "1 min"),
                                          ("start", "", "nan", "3 min"),
                                          ("start", "", "50 %%", "5 min"),
                                          ("start", "", "80", "11 min"),
                                          ("start", "", "200.1", "1 min"),
                                          ("status", "", "100", "5 min")):
            with self.assertRaises(ValueError):
                self.window.request(verb, name, scale, length, "5 s", None)

    def test_copied_history_commands_are_always_inert(self):
        ui = self.window
        example = "20261223-211012-123abc456def"
        self.assertTrue(ui.history_command(None).endswith("ia history"))
        self.assertTrue(ui.history_command(Path(example)).endswith("ia last "+example))
        with self.assertRaises(ValueError):
            ui.history_command(Path("start"))

    def test_practice_page_uses_the_cli_and_never_needs_an_addon_or_live_session(self):
        # Even a stale character selection or missing RIFT folder must not
        # affect the rehearsal or produce a command that starts a trial.
        ui = self.window
        app = ui.Window.__new__(ui.Window)
        app.mode = "practice"
        app.session = Mock(busy=False)
        app.preview = None
        app._setup, app.show = Mock(), Mock()
        app.reach, app.scenario = Mock(), Mock()
        for outcome, scenario, totals in (
                ("Standard", "standard", ("4 hits",)),
                ("Supply run", "supplies", ("8 hits", "10 interactions")),
                ("Drilling for Gems", "drill", ("8 placements", "gem x 8")),
                ("Gnar Gems", "probe", ("20 hits", "bellygem x 10")),
                ("Planar Defense", "defense", ("8 hits", "0 on named targets")),
                ("Goblin War Council", "council", ("6 hits", "4 on named targets")),
                ("Winterguard Assassins", "winterguard", ("16 hits", "16 on named targets")),
                ("Rimetaloned Gustriders", "gustriders", ("68 hits", "60 on named targets")),
                ("Murdantix", "murdantix", ("4 hits", " m ")),
                ("Hammerknell group", "hammerknell-group", ("5 quest events", "5 credited", "synthetic XP")),
                ("Hammerknell chain", "hammerknell-chain", ("5 quest events", "5 credited", "synthetic XP")),
                ("Movement", "movement", ("running turns", "released")),
                ("No quest credit", "missing-credit", ("4 hits",))):
            app.reach.get.return_value = "Melee"
            app.scenario.get.return_value = outcome
            job = app.practice_settings()
            self.assertIn("ia practice", job.command)
            self.assertEqual("--style melee" in job.command, scenario not in ("drill", "movement"))
            self.assertNotIn("--character", job.command)
            self.assertEqual(job.args.scenario, scenario)
            if scenario != "standard":
                self.assertIn("--scenario "+scenario, job.command)
            app.perform()
            self.assertIn("Simulation", app.show.call_args.args[0])
            for total in totals:
                self.assertIn(total, app.show.call_args.args[1])
            self.assertEqual("stopped" in app.show.call_args.args[0], scenario == "missing-credit")
            self.assertEqual(app.session.method_calls, [])
            app._setup.assert_not_called()
        app.scenario.get.return_value = "obsolete"
        with self.assertRaises(ValueError):
            app.practice_settings()

    def test_practice_badge_does_not_require_game_files(self):
        ui = self.window
        app = ui.Window.__new__(ui.Window)
        app.mode, app.badge = "practice", Mock()
        with patch.object(ui.installation, "inspect_addon") as check:
            app._setup()
        check.assert_not_called()
        self.assertIn("Offline", app.badge.configure.call_args.kwargs["text"])

    def test_missing_or_stale_files_show_setup_only_and_keep_start_inactive(self):
        ui = self.window
        app = ui.Window.__new__(ui.Window)
        app.mode, app.session, app.preview = "start", Mock(busy=False), None
        app.default_folder = app.folder = Path("Documents/Interface/AddOns/RiftTaxi")
        app.command = "old command"
        app.primary, app.show, app._set_command, app._hint = Mock(), Mock(), Mock(), Mock()
        app.settings = Mock(return_value=ui.request("start", "", "100", "5 min", "5 s", None))
        app._setup = Mock()
        for state, option in (("missing", ""), ("changed", " --update"), ("unreadable", " --help")):
            app.setup = ui.installation.Installation(state, "check files")
            app.perform()
            command = app._set_command.call_args.args[0]
            self.assertTrue(command.endswith("install-addon"+option), command)
            self.assertNotIn("ia start", command)
            self.assertEqual(app.primary.configure.call_args.kwargs["state"], "disabled")
            self.assertEqual(app.primary.configure.call_args.kwargs["bg"], app.edge)
        app.folder = Path("Wrong folder")
        app.setup = ui.installation.Installation("missing", "check files")
        app.perform()
        self.assertTrue(app._set_command.call_args.args[0].endswith("install-addon --help"))
        app.folder = Path("Custom Addons/Interface/AddOns/RiftTaxi")
        app.perform()
        self.assertIn("--addon '", app._set_command.call_args.args[0])
        app.settings.assert_not_called()
        app.session.start.assert_not_called()

    def test_history_label_shows_utc_outcome_and_disambiguates_the_same_second(self):
        ui = self.window
        a = ui.history_label(Path("20261223-211012-123abc456def"), "Run stopped")
        b = ui.history_label(Path("20261223-211012-456abcabc123"), "Run stopped")
        self.assertIn("2026-12-23", a)
        self.assertIn("21:10:12", a)
        self.assertIn("Run stopped", a)
        self.assertNotEqual(a, b)

    def test_no_launch_side_effect_from_malformed_settings_or_help_like_text(self):
        for name in ("--help", " --seconds@Shard", "A@S\n--help"):
            with self.assertRaises(ValueError):
                self.window.request("start", name, "100%", "2 min", "5 s", None)
        for length in ("", "0 min", "--help"):
            with self.assertRaises(ValueError):
                self.window.request("start", "", "100%", length, "5 s", None)

    def test_preview_result_has_no_raw_game_ids_or_claims_of_completion(self):
        for active in (False, True):
            data = dict(active=active, combat=True, blocked=False, bound=True, health=70,
                        characterMatched=True, done=2, total=6, objective="kill", actor=123456789)
            heading, detail = self.window.preview_message(data)
            self.assertIn("70%", detail)
            self.assertIn("combat", detail.lower())
            if active:
                self.assertIn("2/6", heading+detail)
            else:
                self.assertIn("No active", heading)
            self.assertNotIn("123456789", heading+detail)
            self.assertNotIn("completed", heading.lower())

    def test_stop_failure_leaves_window_open_and_directs_operator_to_f12(self):
        app = self.window.Window.__new__(self.window.Window)
        app.root, app.session, app.show = Mock(), Mock(), Mock()
        app.session.busy = True
        app.session.stop.side_effect = OSError("denied")
        app.session.poll.return_value = None
        app.preview, app.cancelling = None, False
        app.close()
        self.assertFalse(app.closing)
        self.assertIn("F12", app.show.call_args.args[0])
        with patch.object(self.window.launcher, "stage") as stage:
            app.refresh()
            stage.assert_not_called()
        self.assertIn("F12", app.show.call_args.args[0])
        app.root.after.assert_called_once()
        app.root.destroy.assert_not_called()

    def test_preview_names_the_available_control_and_the_specific_blocker(self):
        data = dict(active=True, combat=False, blocked=False, bound=True, health=70,
                    characterMatched=None, done=2, total=6, objective="kill", control="Slot 3",
                    reach=25, targetSource="objective")
        title, detail = self.window.preview_message(data)
        self.assertIn("Slot 3", detail)
        self.assertIn("25", detail)
        self.assertLessEqual(len(detail.splitlines()), 3)
        title, detail = self.window.preview_message(dict(data, huntInProgress=True))
        self.assertIn("already started", title.lower())
        self.assertIn("Slot 3", detail)
        title, detail = self.window.preview_message(dict(data, done=0, otherObjectivesClear=False))
        self.assertIn("another objective", detail.lower())
        title, detail = self.window.preview_message(dict(data, done=0, otherObjectivesClear=None))
        self.assertIn("0.7.8", detail)
        title, detail = self.window.preview_message(dict(data, blocked=True,
                                                        blockedReason="Multiple Instant Adventures"))
        self.assertIn("Multiple", title+detail)
        self.assertNotIn("Slot 3", detail)
        title, detail = self.window.preview_message(dict(data, objective="unknown",
            objectiveNote="Unrecognized objective.", areaDistance=45, targetSource="marker", control=None))
        self.assertIn("Unrecognized", detail)
        self.assertIn("45", detail)
        self.assertNotIn("Controls bound", detail)
        self.assertLessEqual(len(detail.splitlines()), 3)

    def test_preview_blocked_and_unreadable_are_visually_distinct_from_a_usable_sample(self):
        ui = self.window
        for blocked, active in ((True, True), (False, True), (False, False)):
            app = ui.Window.__new__(ui.Window)
            app.preview, app.cancelling = object(), False
            app.future, app.set_busy, app.show = Mock(), Mock(), Mock()
            app.future.result.return_value = dict(active=active, combat=False, blocked=blocked,
                bound=True, health=60, characterMatched=None, done=1, total=4, objective="kill")
            app.refresh()
            self.assertEqual(app.show.call_args.args[2],
                             app.amber if blocked else app.green if active else app.blue)
            self.assertIsNone(app.preview)
        app.preview, app.future = object(), Mock()
        app.future.result.side_effect = OSError("could not read")
        app.refresh()
        self.assertEqual(app.show.call_args.args[2], app.red)
