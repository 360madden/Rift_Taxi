"""Offline sanity checks for the IA encounter plant, without Lua or RIFT.

The real paired test supplies the shipped Lua grid. Here a deliberately
tiny double publishes one travel frame at a time so the physical model
and driver can be checked using only Python's standard library.
"""
import math
import unittest
from dataclasses import replace

from rift_taxi.ability_facing import IA_FACING_BUILD
from rift_taxi.ia.guard import Stop
from rift_taxi.ia.link import Frame, Kind, Source
from scripts.ia_field.encounter import Encounter
from scripts.ia_field.geometry import Field
from test_ia_field import floor, wall
from test_ia_link import example


class Travel(Encounter):
    """Withhold quest credit even after arriving. Do not grant the stop a pass."""

    def _render(self, tick):
        self.frame = replace(Frame.decode(example()), sequence=tick, clock=tick*11, kind=Kind.TRAVEL,
                             source=Source.MARKER, position=self.coordinates(),
                             destination=(16., 8., 0.), action=0, flags=0, target=0,
                             target_health=0, hover=0, done=0, total=1)


class EncounterTests(unittest.TestCase):
    def test_optional_sensor_checks_model_position_and_never_samples_a_hold(self):
        plant = Travel(Field(floor(), wall(6., -2., 2.)), None, (0., 0.), heading=-1.5)
        self.assertIsNone(plant.driver.facing)
        sample = plant.stationary_facing()
        self.assertAlmostEqual(sample.course(plant.frame, IA_FACING_BUILD, plant.time), -1.5)
        plant.held.add("W")
        with self.assertRaises(Stop):
            plant.stationary_facing()
        plant.held.clear()
        plant.x += 1.
        with self.assertRaises(ValueError):
            plant.stationary_facing().course(plant.frame, IA_FACING_BUILD, plant.time)

    def test_only_the_simulated_client_can_reject_a_cast_for_facing(self):
        # The horizontal cone is a stress condition, independent of a
        # wall and independent of what the controller thinks it faces.
        field = Field(floor(), wall(6., -2., 2.))
        plant = Travel(field, None, (0., 0.), heading=2*math.pi)
        self.assertIsNone(plant.line(0., 0., -4., 0., attack=True))
        plant.require_facing = True
        self.assertEqual(plant.line(0., 0., -4., 0., attack=True), "facing")
        self.assertEqual(plant.line(0., 0., 10., 0., attack=True), "wall")
        for sign in (1, -1):
            self.assertIsNone(plant.line(0., 0., 1., sign*math.sqrt(3), attack=True))
            self.assertEqual(plant.line(0., 0., 1., sign*1.74, attack=True), "facing")
        # Facing a barrel is never part of this cast-only experiment.
        self.assertIsNone(plant.line(0., 0., -4., 0.))

    def test_an_open_walk_does_not_count_as_completion(self):
        plant = Travel(Field(floor(), []), None, (0., 0.), heading=0., seconds=7)
        report = plant.run()
        self.assertFalse(report["modelCompleted"])
        self.assertTrue(report["released"])
        self.assertFalse(report["gameInputSent"])
        self.assertGreater(plant.x, 13.)
        self.assertEqual(report["forwardPresses"], 1)
        self.assertFalse(report["contacts"])

    def test_the_plant_stalls_without_crossing_the_surface(self):
        plant = Travel(Field(floor(), wall(6., -20., 20.)), None, (0., 0.),
                       heading=0., seconds=7)
        report = plant.run()
        self.assertTrue(report["released"])
        self.assertFalse(report["modelCompleted"])
        self.assertGreater(report["contacts"]["wall"], 0)
        self.assertLess(plant.x, 5.751)
        with self.assertRaises(ValueError):
            Travel(plant.field, None, (6., 0.), heading=0.)
