"""Losing a local UI or terminal must not leave an unattended IA controller.

Only anonymous pipes, a fake controller and a separate guarded interpreter
are used. No game lookup, screen read, real release service or native sender.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from rift_taxi.ia import trial
from rift_taxi.ia.guard import Stop
from test_ia_driver import Plant


class ParentTests(unittest.TestCase):
    def test_only_a_pipe_is_accepted_and_losing_the_writer_latches_stop(self):
        with tempfile.TemporaryFile() as wrong:
            with self.assertRaises(ValueError):
                trial._watch_launcher(wrong.fileno())
        # EOF models a crashed parent. Any accidental data on this
        # otherwise unused channel must also disarm, never issue a command.
        for data in (b"", b"1"):
            reader, writer = os.pipe()
            try:
                with os.fdopen(writer, "wb") as channel:
                    lost = trial._watch_launcher(reader)
                    self.assertFalse(lost.is_set())
                    if data:
                        channel.write(data)
                        channel.flush()
                        self.assertTrue(lost.wait(3))
                self.assertTrue(lost.wait(3))
            finally:
                os.close(reader)

    def test_owner_loss_during_a_press_releases_the_input_and_latches_stop(self):
        plant = Plant()
        state = trial.InputState.__new__(trial.InputState)
        state.launcher_lost = threading.Event()
        state._read = lambda _: 0
        state._stopped = False
        state.stop_file = Path("unused-test-marker")
        plant.stopping = state.stopping
        plant.hover()
        plant.hook = lambda: state.launcher_lost.set() if plant.held else None
        with self.assertRaisesRegex(Stop, "stop signal"):
            plant.tick(hover=2)
        self.assertFalse(plant.ledger or plant.held)
        self.assertEqual([op for op, key in plant.events if op in ("down", "up")], ["down", "up"])
        state.launcher_lost.clear()
        self.assertTrue(plant.stopping())

    def test_real_pipe_eof_prevents_even_the_first_foreground_lookup(self):
        # Belt and braces. This isolated process MUST raise before any
        # desktop touch even if the disconnect detector regresses.
        script = """
from rift_taxi.ia import trial
def refuse(*args, **kwargs):
    raise AssertionError("desktop access forbidden")
trial._select_desktop = trial.execute = refuse
raise SystemExit(trial.main())
"""
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory)/"single"
            child = subprocess.run([sys.executable, "-E", "-s", "-B", "-c", script,
                                    "--start-current", str(receipt), "--watch-launcher"],
                                   cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                   input=b"", timeout=30, check=False)
            self.assertEqual(child.returncode, 2, child.stderr)
            self.assertIn(b"cancelled before foreground check", child.stderr)
            self.assertEqual({p.name for p in receipt.iterdir()}, {"launch.json"})

    def test_normal_shutdown_does_not_wait_for_the_parent_to_exit(self):
        # A watcher waiting on Python's buffered stdio locks can hang
        # interpreter finalization while a healthy launcher waits for exit.
        script = """
from rift_taxi.ia.trial import _watch_launcher
lost = _watch_launcher(0)
raise SystemExit(1 if lost.wait(.05) else 0)
"""
        with subprocess.Popen([sys.executable, "-E", "-s", "-B", "-c", script],
                              cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as child:
            try:
                code = child.wait(timeout=25)
                self.assertFalse(child.stdin.closed)
                self.assertEqual(code, 0, child.stderr.read(500))
            finally:
                # Only this test's isolated pipe reader can be cleaned up.
                if child.poll() is None:
                    child.kill()
