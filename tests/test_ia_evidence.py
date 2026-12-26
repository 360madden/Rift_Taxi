"""Counter correlations never certify personal credit or a solo run."""
import unittest
from dataclasses import replace

from test_ia_guard import sample
from test_ia_policy import combat
from rift_taxi.ia.evidence import InteractionSteps, Observations
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.runs import outcome


def opponent(**kwargs):
    return replace(combat(done=0, total=2, hover=2, hits=0, named_hits=0), **kwargs)


def cleared(f, **kwargs):
    return sample(f, source=Source.MARKER, action=0, target=0, target_health=0, **kwargs)


class InteractionStepTests(unittest.TestCase):
    def use(self, **fields):
        return replace(opponent(kind=Kind.USE, flags=0, controls=129, reach=3,
                                source=Source.INTERACTION, destination=(18., -9., 3.),
                                action=10, hover=10), **fields)

    def test_every_step_needs_a_separate_released_action_then_a_clear(self):
        for case in ("valid", "reused", "late", "retained", "other", "no release", "during",
                     "no hover", "no ready", "new adventure", "no event", "wrap"):
            with self.subTest(case=case):
                first = self.use(clock=2**24-25 if case == "wrap" else 200)
                seen = InteractionSteps(first)
                seen.released(first)
                second = cleared(first, done=1)
                seen.record(second)
                use = self.use(done=1, target=first.target if case == "reused" else 345,
                               clock=(second.clock+10) % 2**24, sequence=second.sequence+1,
                               hover=0 if case == "no hover" else 10,
                               action=0 if case == "no ready" else 10)
                seen.record(use)
                if case == "during":
                    seen.record(cleared(use, done=2))
                if case != "no release":
                    seen.released(use)
                event = sample(use, 41 if case == "late" else 2, quest=123 if case == "new adventure" else 0,
                               objective=0, kind=Kind.IDLE, action=0, controls=0, target_health=0,
                               target=use.target if case == "retained" else 22 if case == "other" else 0,
                               source=Source.NONE, destination=None, done=None, total=None)
                if case != "no event":
                    seen.confirm(event)
                self.assertEqual(seen.matched, 2 if case in ("valid", "wrap") else 1)

    def test_gaps_cannot_be_filled_by_the_group_or_a_repaint(self):
        for change in (dict(done=2), dict(done=None), dict(total=3), dict(objective=33),
                       dict(kind=Kind.KILL), dict(target=27), dict(target=444),
                       dict(objective=0, kind=Kind.CONFIRM), dict(other_objectives_clear=False)):
            with self.subTest(change=change):
                use = self.use()
                seen = InteractionSteps(use)
                seen.released(use)
                seen.record(replace(cleared(use, done=1), **change))
                seen.record(cleared(use, done=1))
                self.assertEqual(seen.matched, 0)
        # No click for the second step. The terminal update cannot
        # supply both a missing count and a missing recipient.
        seen = InteractionSteps(use)
        seen.released(use)
        seen.confirm(cleared(use, quest=0, objective=0, kind=Kind.IDLE))
        self.assertEqual(seen.matched, 0)

    def test_two_targets_before_one_increment_are_ambiguous(self):
        first = self.use()
        seen = InteractionSteps(first)
        seen.released(first)
        second = sample(first, target=567)
        seen.record(second)
        seen.released(second)
        seen.record(cleared(second, done=1))
        self.assertEqual(seen.matched, 0)


class KillStepTests(unittest.TestCase):
    def test_new_counter_cannot_hide_a_missed_or_repeated_recipient(self):
        # Every line must have its own zero, direct hits, distinct
        # targets and a clear. A single event can finish only the last.
        for case in ("valid", "partial", "missing cast", "wrong target", "repeated", "no boss hit",
                     "reset", "skipped", "mixed", "admission", "no event", "changed back"):
            with self.subTest(case=case):
                o = Observations()
                a = opponent(total=2 if case in ("admission", "skipped") else 1,
                             done=int(case == "admission"))
                o.record(a)
                if case != "missing cast":
                    o.released_cast(a)
                b = cleared(a, objective=555, total=2 if case == "partial" else 1,
                            done=int(case == "partial"), hits=1, named_hits=1,
                            kind=Kind.USE if case == "mixed" else Kind.KILL)
                if case == "wrong target":
                    b = replace(b, target=992, target_health=60)
                o.record(b)
                c = sample(b, source=Source.OBJECTIVE, target=a.target if case == "repeated" else 997,
                           action=2, hover=2, target_health=100,
                           objective=a.objective if case == "changed back" else b.objective)
                o.record(c)
                o.released_cast(c)
                count = 0 if case == "reset" else 1 if case == "no boss hit" else 2
                d = cleared(c, hits=count, named_hits=count)
                o.record(d)
                if case != "no event":
                    o.confirm(sample(d, quest=0, objective=0, kind=Kind.IDLE))
                self.assertEqual(o.kill_stages(), (1, 1) if case == "valid" else ())
                self.assertNotIn("killStepsWithHits", o.summary(completed=True))

    def test_matching_event_may_supply_only_the_last_pending_step(self):
        obs = Observations()
        a = opponent(clock=2**24-5)
        obs.record(a)
        obs.released_cast(a)
        b = sample(a, hits=1, named_hits=1)
        obs.record(b)
        c = cleared(b, done=1)
        obs.record(c)
        d = sample(c, source=Source.OBJECTIVE, target=555, target_health=100, action=2)
        obs.record(d)
        obs.released_cast(d)
        e = cleared(d, hits=3, named_hits=3, objective=0, kind=Kind.CONFIRM,
                    done=None, total=None)
        obs.record(e)
        self.assertEqual(obs.summary()["killStepsWithHits"], 1)
        self.assertEqual(obs.summary(completed=True)["killStepsWithHits"], 2)
        self.assertEqual(obs.summary()["killStepsWithHits"], 1)
        self.assertEqual(obs.summary(completed=True)["lastDone"], 1)

    def test_unrelated_hit_unreleased_cast_counter_jump_and_stale_target_are_insufficient(self):
        for case in ("defense", "no cast", "wrong", "stale", "jump", "no hit", "still alive"):
            with self.subTest(case=case):
                obs = Observations()
                a = opponent(source=Source.ATTACKER if case == "defense" else Source.OBJECTIVE)
                obs.record(a)
                if case != "no cast":
                    obs.released_cast(a)
                if case == "wrong":
                    a = sample(a, target=987)
                    obs.record(a)
                if case == "stale":
                    a = sample(a, tick=100)
                    obs.record(a)
                hit = 0 if case == "no hit" else 1
                stage = sample if case == "still alive" else cleared
                obs.record(stage(a, hits=hit, named_hits=hit, done=2 if case == "jump" else 1))
                self.assertEqual(obs.summary(completed=True)["killStepsWithHits"], 0)

    def test_one_recipient_does_not_cover_two_increments(self):
        obs = Observations()
        a = opponent()
        obs.record(a)
        for i in range(1, 3):
            obs.released_cast(a)
            b = cleared(a, done=i, hits=i, named_hits=i)
            obs.record(b)
            if i == 1:
                a = sample(b, target=a.target, target_health=100, source=Source.OBJECTIVE, action=2)
                obs.record(a)
        self.assertEqual(obs.summary(completed=True)["killStepsWithHits"], 1)

    def test_unknown_counters_changed_stages_and_damage_resets_have_no_comparison(self):
        for fields in (dict(kind=Kind.INTERACT), dict(total=None), dict(done=None),
                       dict(objective=987), dict(total=4), dict(done=0), dict(hits=0)):
            with self.subTest(fields=fields):
                obs = Observations()
                a = opponent(done=1, hits=1, named_hits=1)
                obs.record(a)
                obs.released_cast(a)
                obs.record(sample(a, **fields))
                self.assertIsNone(obs.summary(completed=True).get("killStepsWithHits"))

    def test_group_credit_and_coverage_have_different_labels(self):
        stats = dict(firstDone=0, firstTotal=2, lastDone=1, lastTotal=2,
                     playerHits=6, objectiveHits=4, distinctObjectiveTargets=2,
                     killStepsWithHits=2)
        data = dict(completed=True, released=True, foreground=True, admitted=True,
                    actions=8, casts=4, observations=stats)
        report = outcome(data, 0)
        self.assertTrue(report.success)
        self.assertIn("2/2", report.detail)
        self.assertIn("group", report.title.lower())
        self.assertNotIn("solo", report.title.lower())
        stats.update(killStepsWithHits=1, firstDone=1)
        self.assertIn("1/2", outcome(data, 0).detail)
        stats.update(killStepsWithHits=0, playerHits=0, objectiveHits=0)
        for code in (0, 1):
            self.assertFalse(outcome(data, code).success)
            self.assertIn("group", outcome(data, code).title.lower())
        stats.update(killStepsWithHits=2)
        self.assertFalse(outcome(data, 0).success, "impossible progress evidence")

    def test_lost_counter_or_reset_cannot_fall_back_to_a_legacy_success(self):
        for change in (dict(done=0), dict(total=None), dict(hits=0, named_hits=0),
                       dict(hits=65535, named_hits=65535)):
            o = Observations()
            a = opponent(done=1, hits=4, named_hits=4)
            o.record(a)
            o.released_cast(a)
            o.record(sample(a, **change))
            stats = o.summary(completed=True)
            self.assertIn("killStepsWithHits", stats)
            self.assertIsNone(stats["killStepsWithHits"])
            data = dict(completed=True, released=True, foreground=True, actions=1, casts=1, observations=stats)
            self.assertFalse(outcome(data, 0).success)

    def test_combat_on_the_last_tick_warns_without_requesting_more_actions(self):
        data = dict(completed=True, released=True, foreground=True, actions=5, combatAtCompletion=True)
        result = outcome(data, 0)
        self.assertTrue(result.success)
        self.assertIn("combat", result.detail.lower())
        self.assertIn("teleport", result.detail.lower())
        self.assertFalse(outcome(dict(data, combatAtCompletion=1), 0).success)

    def test_only_a_single_remaining_count_can_be_closed_by_the_event(self):
        data = dict(completed=True, released=True, foreground=True, actions=3, casts=2,
                    observations=dict(firstDone=0, firstTotal=4, lastDone=1, lastTotal=4,
                                      playerHits=4, objectiveHits=3, distinctObjectiveTargets=2,
                                      killStepsWithHits=2))
        self.assertFalse(outcome(data, 0).success)
        data["observations"].update(lastDone=2)
        self.assertTrue(outcome(data, 0).success)

    def test_mixed_goals_do_not_extrapolate_a_kill_count_to_the_whole_encounter(self):
        o = Observations()
        a = opponent()
        o.record(a)
        o.record(sample(a, kind=Kind.INTERACT, objective=999))
        self.assertNotIn("killStepsWithHits", o.summary(completed=True))
