"""Verify foreground ownership and manual IA activation without using Windows.

The fake screen has a separate pointer and input state. Successful gesture
recognition grants no click, and receipt admission is tested independently
in test_ia_trial. The foreground probe tests run its actual race checks.
"""
from argparse import Namespace
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from rift_taxi.ia import trial
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import InvalidFrame
from rift_taxi.ia.screen import Layout
from rift_taxi.win32_identity import IdentityUnavailable, ProcessInfo, Win32DesktopProbe


class StartTests(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.state = Mock()
        self.state.stopping.return_value = False
        self.screen.over_link.return_value = True
        self.screen.read.side_effect = InvalidFrame("off")
        self.time = 0.
        self.active = set()

    def elapse(self, delta):
        self.time += delta

    def launch(self, *states):
        """Simulate physical sampled states, retaining the last state."""
        keys = iter(states)
        def pressed():
            self.active = next(keys, self.active)
            return self.active

        self.state.pressed.side_effect = pressed
        with patch.object(trial, "InputState", return_value=self.state), \
                patch.object(trial.time, "monotonic", side_effect=lambda: self.time), \
                patch.object(trial.time, "sleep", side_effect=self.elapse), \
                patch.object(trial, "WindowsControls", side_effect=AssertionError("tried to arm")):
            trial._await_link(self.screen, Path("unused"))

    def test_manual_entry_and_release_check_the_real_location(self):
        self.launch(set(), set(), {"MOUSE_LEFT"}, {"MOUSE_LEFT"}, set())
        self.assertGreaterEqual(self.screen.over_link.call_count, 3)
        self.state.send.assert_not_called()

    def test_pressed_before_first_link_check_never_arms(self):
        # An existing link or a down edge racing the initial sample
        # cannot substitute for seeing an off grid first.
        self.screen.read.side_effect = None
        with self.assertRaisesRegex(Stop, "existing|before"):
            self.launch(set(), {"MOUSE_LEFT"}, set())

    def test_link_requires_a_fresh_click(self):
        self.screen.read.side_effect = None
        with self.assertRaisesRegex(Stop, "existing"):
            self.launch(set(), set(), {"MOUSE_LEFT"}, set())

    def test_focus_loss_and_user_stop_disarm(self):
        self.screen.verify.side_effect = IdentityUnavailable("focus")
        with self.assertRaises(IdentityUnavailable):
            self.launch(set(), set())
        self.screen.verify.side_effect = None
        self.state.stopping.return_value = True
        with self.assertRaisesRegex(Stop, "cancelled"):
            self.launch(set(), set())

    def test_drag_off_or_hold_cannot_confirm(self):
        self.screen.over_link.side_effect = [True, False]
        with self.assertRaisesRegex(Stop, "click"):
            self.launch(set(), set(), {"MOUSE_LEFT"}, set())
        self.screen.over_link.side_effect = None
        with self.assertRaisesRegex(Stop, "click"):
            self.launch(set(), set(), {"MOUSE_LEFT"})
        with self.assertRaisesRegex(Stop, "release"):
            self.launch({"MOUSE_LEFT"}, set())
        with self.assertRaisesRegex(Stop, "click"):
            self.launch(set(), {"W"})

    def test_no_wait_for_later_logins(self):
        with self.assertRaisesRegex(Stop, "launch window"):
            self.launch(set())
        self.assertAlmostEqual(self.time, 25., delta=.05)

    def test_activation_region_excludes_every_actuator(self):
        for scale in (.5, .8, 1., 1.25, 2.):
            layout = Layout(-2200, 12, 2100, 1090, scale)
            self.assertTrue(layout.on_link((-2200+round(857*scale), 12+round(365*scale))))
            self.assertFalse(any(layout.on_link(layout.control(i)) for i in range(1, 11)))

    def test_selection_pins_both_active_window_and_process(self):
        with patch.object(trial, "Win32DesktopProbe") as probe, \
                patch.object(trial, "sha256_file", return_value="1"*64) as hash_file, \
                patch.object(trial, "inspect_desktop") as inspect:
            api = probe.return_value
            api.foreground_owner.return_value = 31, 987
            args = Namespace(pin=None, pid=None)
            api.process.return_value = ProcessInfo(31, 789, r"C:\Other\something.exe")
            with self.assertRaisesRegex(ValueError, "RIFT"):
                trial._select_desktop(args)
            hash_file.assert_not_called()
            api.process.return_value = ProcessInfo(31, 789, r"C:\Games\RIFT_x64.exe")
            trial._select_desktop(args)
            self.assertEqual(inspect.call_args.args, (31,))
            self.assertEqual(inspect.call_args.kwargs["expected_window_handle"], 987)
            self.assertEqual(inspect.call_args.kwargs["expected_start_utc_ticks"], 789)

    def test_foreground_discovery_does_not_switch_to_replacement_process(self):
        probe = Mock()
        probe.foreground_root.side_effect = (400, 400, 400, 401, 0)
        probe._window_pid.return_value = 5
        self.assertEqual(Win32DesktopProbe.foreground_owner(probe), (5, 400))
        for _ in range(2):
            with self.assertRaises(IdentityUnavailable):
                Win32DesktopProbe.foreground_owner(probe)
