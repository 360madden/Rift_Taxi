"""Portable checks for the user-facing terminal and its offline routes.

These exercise the same main() as the installed script. No native probe,
sender, Tk root or running game is needed, even when reading the help for
commands that can deliberately enable physical input.
"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from unittest import TestCase
from unittest.mock import patch

from rift_taxi import cli


def invoke(*argv, width=80):
    out, err = io.StringIO(), io.StringIO()
    with patch.dict(os.environ, {"COLUMNS": str(width)}), redirect_stdout(out), redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exited:
            code = exited.code
    return code, out.getvalue(), err.getvalue()


class TerminalTests(TestCase):
    def test_home_is_short_actionable_and_read_only_even_without_arguments(self):
        with patch.object(cli, "run_forward_probe") as forward:
            for args in ((), ("--help",), ("-h",), ("help",)):
                with self.subTest(args=args):
                    code, output, err = invoke(*args)
                    self.assertEqual((code, err), (0, ""))
                    self.assertIn("RIFT TAXI", output)
                    for label in ("status", "ia preview", "ia start", "ia last",
                                  "ia stop", "commands", "planner", "F12"):
                        self.assertIn(label, output)
                    self.assertNotIn("probe-w-forward", output)
                    self.assertNotIn("\033", output)
                    self.assertLessEqual(len(output.splitlines()), 25)
                    self.assertLessEqual(max(map(len, output.splitlines())), 80)
            forward.assert_not_called()

    def test_no_unwrapped_command_soup_and_no_escape_sequences_in_a_pipe(self):
        for args in ((), ("commands",), ("ia",)):
            code, output, err = invoke(*args, width=48)
            self.assertEqual((code, err), (0, ""))
            self.assertNotIn("\033", output)
            self.assertLessEqual(max(map(len, output.splitlines())), 48)

    def test_index_and_help_are_inert_and_research_commands_remain_discoverable(self):
        with patch.object(cli, "run_forward_probe") as forward:
            code, output, err = invoke("commands")
            self.assertEqual((code, err), (0, ""))
            for name in ("doctor", "study-delay-factors", "probe-w-forward",
                         "observe-native-series", "simulate-route", "ia start"):
                self.assertIn(name, output)
            self.assertIn("real input", output.lower())
            filtered = invoke("commands", "BEARING")[1]
            self.assertIn("analyze-forward-bearing", filtered)
            self.assertNotIn("probe-w-forward", filtered)
            self.assertEqual(invoke("commands", "no-such-tool")[0], 2)
            self.assertIn("--", invoke("help", "probe-w-forward")[1])
            forward.assert_not_called()

    def test_mistyped_command_suggests_without_executing_or_dumping_the_index(self):
        for args, expected in ((("statsu",), "status"), (("ia", "stat"), "start")):
            code, out, err = invoke(*args)
            self.assertEqual((code, out), (2, ""))
            self.assertIn(expected, err)
            self.assertLess(len(err), 280)

    def test_legacy_machine_output_and_nested_offline_tools_still_work(self):
        code, out, err = invoke("doctor")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["schema"], "taxi.doctor/1")
        self.assertIn("Demo bank", invoke("local", "destinations")[1])
        for name in ("local", "world", "planner"):
            code, out, err = invoke(name, "--help")
            self.assertEqual((code, err), (0, ""))
            self.assertIn("rift-taxi "+name, out)
        code, out, err = invoke("local", "journey", "--start", "entrance", "--destination", "bank")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out)["status"], "model-arrived")

    def test_version_distinguishes_desktop_and_addon(self):
        code, out, err = invoke("--version")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("RIFT Taxi", out)
        self.assertIn("add-on", out.lower())

    def test_usage_works_when_invoked_by_path_outside_the_source_tree(self):
        from rift_taxi.console import program
        from pathlib import Path
        script = Path.cwd()/"a separate folder"/"taxi.py"
        with patch("sys.argv", [str(script)]):
            self.assertIn(str(script), program())
            self.assertIn("'", program())
        with patch("sys.argv", [str(Path.cwd()/"taxi.py")]):
            self.assertEqual(program(), "python taxi.py")
