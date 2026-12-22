"""Launcher checks with no build, browser, dialog or subprocess."""
from contextlib import redirect_stderr, redirect_stdout
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from io import StringIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


path = Path(__file__).resolve().parents[1] / "scripts" / "start_planner.pyw"
spec = spec_from_loader("start_planner", SourceFileLoader("start_planner", str(path)))
launcher = module_from_spec(spec)
spec.loader.exec_module(launcher)


class StartPlannerTests(unittest.TestCase):
    def setUp(self):
        self.python = launcher.ROOT / "Python interpreter" / "python.exe"
        self.node = str(launcher.ROOT / "Node runtime" / "node.exe")
        self.files = {self.python, launcher.HOST, launcher.PAGE}
        self.enterContext(patch.object(sys, "executable", str(self.python.with_name("pythonw.exe"))))
        self.enterContext(patch.object(Path, "is_file", lambda p: p in self.files))
        self.which = self.enterContext(patch.object(launcher.shutil, "which", return_value=self.node))
        self.build = self.enterContext(patch.object(launcher, "_build",
                                                    side_effect=lambda: self.files.add(launcher.PAGE)))
        self.dialog = self.enterContext(patch.object(launcher, "_dialog"))
        self.enterContext(patch.object(launcher.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True))
        self.child = self.enterContext(patch.object(launcher.subprocess, "run",
                                                    return_value=Mock(returncode=0, stdout="checked\n")))
        self.out = self.enterContext(redirect_stdout(StringIO()))
        self.err = self.enterContext(redirect_stderr(StringIO()))

    def test_normal_start_uses_hidden_host_and_console_python(self):
        self.assertEqual(launcher.main([]), 0)
        self.which.assert_called_once_with("node")
        self.build.assert_not_called()
        self.dialog.assert_not_called()
        call = self.child.call_args
        self.assertEqual(call.args[0], [self.node, str(launcher.HOST), str(self.python)])
        self.assertEqual(call.kwargs["cwd"], launcher.ROOT)
        self.assertEqual(call.kwargs["creationflags"], 0x08000000)
        self.assertFalse(call.kwargs.get("shell"))
        self.assertFalse(self.out.getvalue() or self.err.getvalue())

    def test_check_builds_only_when_missing_and_never_opens_a_dialog(self):
        self.files.remove(launcher.PAGE)
        for _ in range(2):
            self.assertEqual(launcher.main(["--check"]), 0)
        self.build.assert_called_once_with()
        self.dialog.assert_not_called()
        self.assertEqual(self.out.getvalue(), "checked\nchecked\n")
        self.assertEqual(self.child.call_args.args[0],
                         [self.node, str(launcher.HOST), str(self.python), "--check"])

    def test_explicit_build_does_not_need_node_or_start_the_host(self):
        self.assertEqual(launcher.main(["--build"]), 0)
        self.build.assert_called_once_with()
        self.which.assert_not_called()
        self.child.assert_not_called()
        self.dialog.assert_not_called()

    def test_bad_flags_and_build_failures_are_headless(self):
        self.build.side_effect = ValueError("Missing terrain")
        for args in (["--check","--build"], ["other.html"], ["--build"]):
            self.assertNotEqual(launcher.main(args), 0)
        self.assertIn("Missing terrain", self.err.getvalue())
        self.child.assert_not_called()
        self.dialog.assert_not_called()

    def test_interactive_failures_report_missing_interpreter_or_node(self):
        self.files.remove(self.python)
        self.assertNotEqual(launcher.main([]), 0)
        self.assertIn("python.exe", self.dialog.call_args.args[0])
        self.files.add(self.python)
        self.which.return_value = None
        self.assertNotEqual(launcher.main([]), 0)
        self.assertIn("Node.js", self.dialog.call_args.args[0])
        self.child.assert_not_called()
        self.assertFalse(self.err.getvalue())

    def test_host_failure_uses_only_a_bounded_diagnostic(self):
        self.child.return_value = Mock(returncode=1, stderr="Missing browser\nprivate trace")
        self.assertNotEqual(launcher.main(["--check"]), 0)
        self.dialog.assert_not_called()
        self.assertIn("Missing browser", self.err.getvalue())
        self.assertNotIn("private", self.err.getvalue())
        self.assertNotEqual(launcher.main([]), 0)
        self.assertIn("Missing browser", self.dialog.call_args.args[0])
