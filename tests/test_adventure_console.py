"""Exercise the public IA commands with an inert worker and captured output.

All launch and display calls are intercepted. Fake frames carry synthetic
identifiers specifically to catch leaks in the CLI and JSON formats.
"""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_console import invoke
from test_ia_policy import combat
from rift_taxi.ia import launcher, trial
from rift_taxi.ia.link import Kind, Source


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.session.path = self.root/"20261223-122301-abcdefabcdef"
        self.session.poll.return_value = launcher.Message("Group quest confirmed", "Inputs released", True)
        for module, name, value in (
            ("commands", "windows", True), ("commands", "pause", None),
            ("installation", "addon_directory", self.root),
            ("launcher", "new_session", self.session),
            ("trial", "read_current", combat(actor=284715465, zone=473533588, character=73266703)),
        ):
            mocked = patch("rift_taxi.ia."+module+"."+name, return_value=value)
            setattr(self, name, mocked.start())
            self.addCleanup(mocked.stop)

    def test_preview_gives_human_values_not_actor_identifiers_or_commands(self):
        code, out, err = invoke("ia", "preview", "--scale", "80%", "--delay", "0", "--json")
        self.assertEqual((code, err), (0, ""))
        self.read_current.assert_called_once_with(.8)
        frame = json.loads(out)
        self.assertEqual(frame["objective"], "kill")
        self.assertEqual(frame["health"], self.read_current.return_value.health)
        for value in ("284715465", "473533588", "73266703"):
            self.assertNotIn(value, out)
        self.read_current.return_value = combat(kind=Kind.IDLE, quest=0, objective=0)
        code, text, _ = invoke("ia", "preview")
        self.assertEqual(code, 0)
        self.assertIn("No active", text)
        self.assertIn("IA link", text)
        self.new_session.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_opt_in_stationary_preview_distinguishes_facing_from_sight(self):
        # +X is -90 degrees from the client's +Z. Put the NPC at +Z,
        # 90 degrees from the player, without implying a clear shot.
        f = combat(flags=0, position=(1., 2., 3.), destination=(1., 2., 10.),
                   source=Source.OBJECTIVE, actor=34628952, target=95834651)
        with patch.object(trial, "read_facing", return_value=(f, 0.)):
            code, out, err = invoke("ia", "preview", "--facing", "--json")
            self.assertEqual(code, 0, (out, err))
            status = json.loads(out)
            self.assertEqual(status["facingDegrees"], -90.)
            self.assertEqual(status["targetAngleDegrees"], 90.)
            self.assertIsNone(status["lineOfSight"])
            self.assertNotIn(str(f.actor), out)
            self.assertNotIn(str(f.target), out)
            self.assertIn("Line of sight", invoke("ia", "preview", "--facing")[1])
        self.session.start.assert_not_called()

    def test_sight_preview_marks_predicted_cover_without_units_or_live_authority(self):
        from test_ia_sight import flat, wall
        from test_ia_sight_policy import ready
        f = ready()
        self.read_current.return_value = f
        with patch("rift_taxi.ia.sight_map.load", return_value=flat(*wall(4.))):
            code, out, err = invoke("ia", "preview", "--sight", "--json")
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertIsNone(data["lineOfSight"])
            self.assertEqual(data["sight"]["state"], "blocked")
            self.assertAlmostEqual(data["sight"]["distance"], 4.)
            self.assertNotIn("destination", data)
            self.assertIn("Predicted", invoke("ia", "preview", "--sight")[1])
        self.session.start.assert_not_called()

    def test_sight_mode_requires_an_explicit_flag(self):
        code, out, err = invoke("ia", "start", "--sight", "--json")
        self.assertEqual(code, 0, err)
        self.assertIs(self.session.start.call_args.kwargs["sight"], True)
        self.assertNotIn("facing", self.session.start.call_args.kwargs)

    def test_one_launch_one_result_and_consistent_machine_output(self):
        code, out, err = invoke("ia", "start", "--minutes", "2", "--scale", "80",
                                "--character", "Birch@World", "--json")
        self.assertEqual((code, err), (0, ""), out)
        self.session.start.assert_called_once_with(self.root, 120, .8, character="Birch@World")
        self.assertEqual(json.loads(out)["run"]["id"], self.session.path.name)
        self.assertTrue(json.loads(out)["run"]["success"])
        self.session.stop.assert_not_called()
        self.read_current.assert_not_called()

    def test_preview_explains_the_current_target_and_reported_control_without_acting(self):
        for action, expected, source, reach in (
            (2, "Slot 2", Source.OBJECTIVE, 25),
            (6, "Interrupt", Source.ATTACKER, 4),
            (8, "Interact", Source.INTERACTION, 3),
        ):
            flags = 1 if action == 6 else 0
            kind = Kind.INTERACT if action == 8 else Kind.KILL
            self.read_current.return_value = combat(flags=flags, action=action, reach=reach, kind=kind,
                source=source, controls=5, position=(1., 3., 4.), destination=(3., 3., 4.))
            data = json.loads(invoke("ia", "preview", "--json")[1])
            self.assertEqual(data["reach"], reach)
            self.assertEqual(data["targetSource"], source.name.lower())
            self.assertEqual(data["control"], expected)
            self.assertNotIn("position", data)
            self.assertNotIn("target", data)
            self.assertIn(expected, invoke("ia", "preview")[1])
        self.session.start.assert_not_called()

    def test_preview_warns_when_the_group_has_started_a_counted_hunt(self):
        for done, partial in ((0, False), (4, True), (None, False)):
            self.read_current.return_value = combat(flags=0, kind=Kind.KILL, done=done, total=11)
            data = json.loads(invoke("ia", "preview", "--json")[1])
            self.assertEqual(data["huntInProgress"], partial)
            result = invoke("ia", "preview")[1]
            self.assertEqual("already started" in result.lower(), partial)
            self.assertIn("level", result.lower())
        self.session.start.assert_not_called()

    def test_preview_explains_when_zero_is_only_for_the_selected_goal(self):
        for clear, message in ((False, "another objective"), (None, "0.7.8")):
            self.read_current.return_value = combat(flags=0, done=0, total=9, other_objectives_clear=clear)
            data = json.loads(invoke("ia", "preview", "--json")[1])
            self.assertIs(data["otherObjectivesClear"], clear)
            self.assertIn(message, invoke("ia", "preview")[1].lower())
        self.session.start.assert_not_called()

    def test_preview_never_implies_readiness_while_blocked_or_without_an_objective(self):
        for flag, expected in ((4, "AFK"), (8, "PvP"), (16, "Multiple"), (32, "service"),
                               (64, "health")):
            self.read_current.return_value = combat(flags=flag, action=3)
            data = json.loads(invoke("ia", "preview", "--json")[1])
            self.assertIn(expected, data["blockedReason"])
            self.assertIsNone(data["control"])
            self.assertIn(expected, invoke("ia", "preview")[1])
        self.read_current.return_value = combat(flags=16, kind=Kind.IDLE, objective=0, quest=0, action=0)
        self.assertNotIn("No active", invoke("ia", "preview")[1])
        self.read_current.return_value = combat(flags=0, kind=Kind.IDLE, objective=0, quest=0, action=0)
        self.assertIsNone(json.loads(invoke("ia", "preview", "--json")[1])["control"])
        self.session.start.assert_not_called()

    def test_preview_separates_unrecognized_tasks_from_bound_combat_slots(self):
        for kind, reach, message in ((Kind.UNKNOWN, 35, "unrecognized objective"),
                                     (Kind.INTERACT, 3, "verified target")):
            self.read_current.return_value = combat(flags=0, kind=kind, source=Source.MARKER,
                action=0, controls=133 if kind == Kind.INTERACT else 5, target=0, radius=200,
                reach=reach, done=0, total=10,
                position=(0., 20., 0.), destination=(245., 12., 0.))
            data = json.loads(invoke("ia", "preview", "--json")[1])
            self.assertTrue(data["bound"])
            self.assertIn(message, data["objectiveNote"].lower())
            self.assertEqual(data["areaDistance"], 45)
            self.assertIn(message, invoke("ia", "preview")[1].lower())
            self.assertIn("45", invoke("ia", "preview")[1])
        self.session.start.assert_not_called()

    def test_ctrl_c_requests_stop_once_and_waits_for_the_real_receipt(self):
        self.session.poll.side_effect = [KeyboardInterrupt, None, launcher.Message("Run stopped", "inputs released")]
        code, text, _ = invoke("ia", "start", "--seconds", "30")
        self.assertEqual(code, 1)
        self.session.stop.assert_called_once()
        self.session.start.assert_called_once_with(self.root, 30, 1., character=None)
        self.assertIn("inputs released", text)
        self.assertIn("F12", text)
        self.assertEqual(self.session.poll.call_count, 3)

    def test_stale_short_options_invalid_time_and_invalid_scale_never_launch(self):
        for tail in (("--min", "2"), ("--minutes", "11"), ("--seconds", "0"),
                     ("--seconds", "1", "--minutes", "1"), ("--scale", "1.0"),
                     ("--scale", "nan"), ("--scale", "1e100"), ("--scale", "125%%"),
                     ("--addon", ""), ("--character", "Birch"), ("--character", ""),
                     ("--character", " Birch@World"), ("--character", "@World")):
            with self.subTest(tail=tail):
                code, out, err = invoke("ia", "start", *tail)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)
        self.session.start.assert_not_called()
        self.read_current.assert_not_called()

    def test_platform_and_output_errors_do_not_fall_through(self):
        self.windows.return_value = False
        for verb in ("preview", "start"):
            code, out, err = invoke("ia", verb, "--json")
            self.assertEqual((code, err), (2, ""))
            self.assertIn("Windows", json.loads(out)["error"])
        self.session.start.assert_not_called()
        self.read_current.assert_not_called()

    def test_lost_terminal_after_launch_stops_the_hidden_child_and_waits(self):
        self.session.poll.side_effect = [None, launcher.Message("Run stopped", "inputs released")]
        with patch.object(launcher, "stage", side_effect=BrokenPipeError("terminal closed")):
            self.assertNotEqual(invoke("ia", "start")[0], 0)
        self.session.stop.assert_called_once()
        self.assertEqual(self.session.poll.call_count, 2)

    def test_a_failed_stop_write_does_not_orphan_the_controller(self):
        self.session.poll.side_effect = [None, KeyboardInterrupt, None,
                                         launcher.Message("Run stopped", "inputs released")]
        self.session.stop.side_effect = [OSError("write failed"), None]
        code, out, err = invoke("ia", "start")
        self.assertIn(self.session.path.name, out.split("Starting the controller")[0])
        self.assertEqual(code, 1)
        self.assertIn("F12", err)
        self.assertEqual(self.session.poll.call_count, 4)
        self.assertEqual(self.session.stop.call_count, 2)
        self.assertIn("inputs released", out)

    def test_preview_can_confirm_only_a_requested_player_without_printing_the_tag(self):
        with patch.object(trial, "fingerprint", return_value=73266703):
            data = invoke("ia", "preview", "--character", "Birch@World", "--json")
            self.assertEqual(data[0], 0)
            self.assertTrue(json.loads(data[1])["characterMatched"])
        code, out, err = invoke("ia", "preview", "--character", "Other@World")
        self.assertEqual(code, 2)
        self.assertIn("character", err.lower())
        self.session.start.assert_not_called()

    def test_help_does_not_launch_or_inspect_any_window(self):
        for verb in ("start", "last", "history", "stop", "preview", "practice"):
            code, out, err = invoke("help", "ia", verb)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("ia "+verb, out)
        self.assertIn("real input", invoke("ia", "start", "--help")[1].lower())
        self.session.start.assert_not_called()
        self.read_current.assert_not_called()

    def test_misspelled_json_command_is_a_machine_readable_error(self):
        code, out, err = invoke("ia", "sta", "--json")
        self.assertEqual((code, err), (2, ""))
        data = json.loads(out)
        self.assertEqual(data["schema"], "taxi.error/1")
        self.assertIn("ia start --help", data["error"])
        self.session.start.assert_not_called()

    def test_legacy_start_flag_cannot_be_abbreviated(self):
        with patch.object(trial, "observe") as observe, patch.object(trial, "execute") as execute, \
                patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit) as rejected:
                trial.main(["--sta", "ignored"])
            self.assertEqual(rejected.exception.code, 2)
            observe.assert_not_called()
            execute.assert_not_called()
