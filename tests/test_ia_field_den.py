"""The recorded IA model uses observations, never the old control sequence.

Run with unittest discover from the Taxi root. All positions, marker IDs
and confirmations below are invented. The optional private attempt and
the earlier atlas are verified separately by check_ia_field.py.
"""
import unittest

from rift_taxi.ia.link import Source
from scripts.ia_field.den import layout, survey_field
from scripts.ia_field.scenarios import Case, PROFILES, participated


def observations():
    # One stale area reading remains while the second target is cleared.
    # Choose each stage's last marker before locking on. An intervening
    # attacker always belongs to a separate, non-credit position.
    def row(step, source, x):
        return dict(position=(0., 8., 0.), destination=(x, 8., 2.), source=source,
                    radius=15, done=step, total=3, target=x if source != Source.MARKER else 0)
    return [row(0, Source.MARKER, 54), row(0, Source.OBJECTIVE, 55),
            row(1, Source.MARKER, 54), row(1, Source.ATTACKER, 28),
            row(1, Source.MARKER, 33), row(1, Source.OBJECTIVE, 35),
            row(2, Source.MARKER, 43), row(2, Source.ATTACKER, 57),
            row(2, Source.OBJECTIVE, 45)]


class DenTests(unittest.TestCase):
    def test_layout_keeps_defense_distinct_from_progress(self):
        course = layout(observations())
        self.assertEqual(course.steps, 3)
        roles = dict(zip(course.roles, course.points))
        self.assertEqual(roles["den1"], (35., 2.))
        self.assertEqual(roles["alpha1"], (28., 2.))
        self.assertEqual(course.markers[1], (33., 8., 2., 15))
        for index in (1, 3, 7, 8):
            rows = observations()
            del rows[index]
            with self.assertRaises(ValueError):
                layout(rows)
        with self.assertRaises(ValueError):
            layout(observations()+[dict(observations()[-1], target=9999)])

    def test_cannot_spend_four_defensive_hits_on_the_three_quest_steps(self):
        case = Case(layout(observations()), PROFILES[2])
        r = dict(released=True, gameInputSent=False, modelCompleted=True,
                 matchingModelEvent=True, observedSteps=3, casts=10, rejectedEffects=0,
                 modelJournalHits=10, defenses=2, placements=0, heals=5,
                 selections=4, interactions=0,
                 observations=dict(firstDone=0, firstTotal=3, distinctObjectiveTargets=3,
                                   objectiveHits=6, playerHits=10, killStepsWithHits=3))
        self.assertTrue(participated(case, r))
        for key, value in (("defenses", 1), ("observedSteps", 5), ("modelJournalHits", 6)):
            self.assertFalse(participated(case, dict(r, **{key: value})))
        for key, value in (("objectiveHits", 10), ("playerHits", 6), ("killStepsWithHits", 2)):
            self.assertFalse(participated(case, dict(r, observations=dict(r["observations"], **{key: value}))))

    def test_uses_actual_tree_faces_and_conservative_other_outlines(self):
        grid = dict(xMin=-4, zMin=-4, cols=5, rows=5, step=2, heights=[8.]*25, invalidCells=[15])
        tree = dict(id="stem", vertices=[(-1, 8, -1), (-1, 11, 0), (-1, 8, 1)], faces=[[0, 1, 2]])
        feature = dict(id="stone", kind="rock", polygon=[(0., 0.), (2., 0.), (0., 2.)],
                       ymin=7., ymax=10.)
        f = survey_field(grid, dict(bodies=[tree], features=[feature, dict(feature, id="stem", kind="tree")]))
        self.assertEqual(f.blocked((-2., 0.), (-.5, 0.)), "stem")
        self.assertEqual(f.sight((.5, -.5), (.5, 1.)), "stone")
        self.assertIsNone(f.blocked((1.5, 1.5), (1.6, 1.5)))
        self.assertEqual(f.blocked((3., 3.), (3., 3.)), "unknown ground")
