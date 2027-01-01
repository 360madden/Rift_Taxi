"""Quest events, individual XP and a chain end need independent evidence."""
from dataclasses import replace
from unittest import TestCase

from rift_taxi.ia.credit import Adventure, Binding, XP, gain


class ExperienceTests(TestCase):
    def test_character_level_excludes_mentoring_and_tracks_one_rollover(self):
        start = XP(36, 90, 100)
        self.assertEqual(gain(start, XP(36, 98, 100)), 8)
        self.assertEqual(gain(start, XP(37, 12, 120)), 22)
        for end in (None, XP(36, 12, 100), XP(36, 94, 103), XP(38, 12, 145), XP(65, 95, 100)):
            self.assertIsNone(gain(start, end))
        for args in ((True, 3, 100), (2, -1, 10), (1, 5, 0), (65, 11, 10)):
            with self.assertRaises(ValueError):
                XP(*args)


class CreditTests(TestCase):
    def setUp(self):
        self.start = Binding("player", "session", "run", 1, "town", "q0000000000000001")
        self.boss = replace(self.start, occurrence=2, zone="fortress", quest="q0000000000000002")
        self.history = Adventure(self.start, XP(4, 50, 100))

    def test_passive_quest_with_credit_counts_without_a_hit(self):
        book = self.history
        self.assertTrue(book.confirm(self.start))
        book.award(self.start, 40)
        self.assertFalse(book.confirm(self.start))
        result = book.summary(XP(4, 90, 100))
        self.assertEqual((result["questsCompleted"], result["questsCredited"], result["personalActions"]),
                         (1, 1, 0))
        self.assertEqual((result["xpGained"], result["xpAttributed"]), (40, 40))
        self.assertFalse(result["chainCompleted"])
        self.assertFalse(result["chainCredited"])

    def test_group_credit_can_preempt_an_action_and_late_reward_keeps_its_binding(self):
        book = self.history
        book.confirm(self.start)
        book.advance(self.boss)
        book.award(self.start, 10)
        self.assertFalse(book.confirm(self.start))
        book.confirm(self.boss, personal_actions=3)
        self.assertFalse(book.finish(self.start))
        self.assertTrue(book.finish(self.boss))
        partial = book.summary(XP(5, 30, 125))
        self.assertTrue(partial["chainCompleted"])
        self.assertFalse(partial["chainCredited"])
        book.award(self.boss, 60)
        paid = book.summary(XP(5, 30, 125))
        self.assertFalse(paid["chainCredited"])
        self.assertEqual((paid["questsCredited"], paid["xpGained"], paid["xpAttributed"],
                          paid["xpUnassigned"], paid["personalActions"]), (2, 80, 70, 10, 3))
        self.assertEqual(paid["terminalQuestXP"], 60)
        self.assertEqual(paid["events"][0]["zone"], "town")
        self.assertEqual(paid["events"][1]["occurrence"], 2)
        self.assertEqual(paid["events"][1]["quest"], self.boss.quest)

    def test_group_only_final_and_extra_xp_do_not_prove_a_personal_payout(self):
        book = self.history
        book.confirm(self.start)
        book.finish(self.start)
        data = book.summary(XP(4, 95, 100))
        self.assertEqual((data["questsCompleted"], data["questsCredited"], data["xpUnassigned"]), (1, 0, 45))
        self.assertTrue(data["chainCompleted"])
        self.assertFalse(data["chainCredited"])
        self.assertIsNone(data["terminalQuestXP"])
        with self.assertRaises(ValueError):
            book.advance(self.boss)

    def test_explicit_denial_is_preserved_through_group_completion_and_next_quest(self):
        book = self.history
        book.deny(self.start)
        book.confirm(self.start)
        book.advance(self.boss)
        book.confirm(self.boss)
        book.award(self.boss, None)  # cache, exact XP portion unknown
        book.finish(self.boss)
        with self.assertRaises(ValueError):
            book.award(self.start, 35)
        with self.assertRaises(ValueError):
            book.deny(self.boss)
        data = book.summary(XP(4, 85, 100))
        self.assertEqual([e["credit"] for e in data["events"]], ["denied", "confirmed"])
        self.assertEqual((data["questsDenied"], data["questsCredited"], data["xpUnassigned"]), (1, 1, 35))
        self.assertFalse(data["chainCredited"])
        self.assertIsNone(data["terminalQuestXP"])
        book.award(self.boss, 32)
        self.assertEqual(book.summary(None)["terminalQuestXP"], 32)

    def test_unknown_is_distinct_from_an_explicit_denial(self):
        book = self.history
        book.confirm(self.start)
        self.assertEqual(book.summary(None)["events"][0]["credit"], "unknown")
        with self.assertRaises(ValueError):
            book.deny(self.boss)

    def test_join_notice_does_not_prevent_loss_of_credit_and_expires_on_advance(self):
        book = self.history
        book.participating(self.start)
        self.assertEqual(book.summary(None)["questsCredited"], 0)
        self.assertFalse(book.summary(None)["chainCredited"])
        book.deny(self.start)
        book.confirm(self.start)
        book.advance(self.boss)
        with self.assertRaises(ValueError):
            book.participating(self.start)
        book.confirm(self.boss)
        report = book.summary(None)
        self.assertEqual([row["participationNotice"] for row in report["events"]], [True, False])
        self.assertEqual([row["credit"] for row in report["events"]], ["denied", "unknown"])

    def test_fully_paid_quests_and_boss_still_need_individual_chain_receipt(self):
        book = self.history
        book.confirm(self.start)
        book.award(self.start, 12)
        book.advance(self.boss)
        book.confirm(self.boss)
        book.award(self.boss, 10)
        with self.assertRaises(ValueError):
            book.award_chain(self.boss, 40)
        book.finish(self.boss)
        after = XP(5, 16, 120)
        pending = book.summary(after)
        self.assertFalse(pending["chainCredited"])
        self.assertEqual((pending["terminalQuestXP"], pending["xpUnassigned"]), (10, 44))
        with self.assertRaises(ValueError):
            book.award_chain(self.start, 40)
        book.award_chain(self.boss, None)
        self.assertTrue(book.summary(after)["chainCredited"])
        self.assertIsNone(book.summary(after)["chainXP"])
        for bad in (True, -1, 1.5):
            with self.assertRaises(ValueError):
                book.award_chain(self.boss, bad)
        book.award_chain(self.boss, 40)
        book.award_chain(self.boss, 40)
        with self.assertRaises(ValueError):
            book.award_chain(self.boss, 41)
        final = book.summary(after)
        self.assertEqual((final["chainXP"], final["terminalQuestXP"], final["questXPAttributed"],
                          final["xpAttributed"], final["xpGained"], final["xpUnassigned"]),
                         (40, 10, 22, 62, 66, 4))

    def test_zero_extra_xp_can_be_valid_full_credit_and_denial_is_independent(self):
        book = self.history
        book.confirm(self.start)
        book.finish(self.start)
        book.award_chain(self.start, 0)
        self.assertTrue(book.summary(None)["chainCredited"])
        self.assertEqual(book.summary(None)["questsCredited"], 0)
        self.assertEqual(book.summary(None)["chainXP"], 0)
        with self.assertRaises(ValueError):
            book.deny_chain(self.start)
        other = Adventure(self.start)
        other.confirm(self.start)
        other.award(self.start, 10)
        other.finish(self.start)
        other.deny_chain(self.start)
        self.assertEqual(other.summary(None)["chainCredit"], "denied")
        self.assertFalse(other.summary(None)["chainCredited"])
        with self.assertRaises(ValueError):
            other.award_chain(self.start, 0)

    def test_unknown_character_event_or_partial_key_cannot_finish_current_quest(self):
        book = self.history
        for other in (dict(session="new"), dict(character="other"), dict(zone="fortress"),
                      dict(run="prior"), dict(occurrence=2), dict(quest="q0000000000000011")):
            foreign = replace(self.start, **other)
            self.assertFalse(book.confirm(foreign))
            self.assertFalse(book.finish(foreign))
            with self.assertRaises(ValueError):
                book.award(foreign, 1)
        self.assertFalse(book.finish(self.start))
        with self.assertRaises(ValueError):
            book.advance(self.boss)
        self.assertEqual(book.summary(XP(4, 52, 100))["questsCompleted"], 0)

    def test_late_duplicate_and_contradictory_receipts(self):
        book = self.history
        book.confirm(self.start)
        book.award(self.start, 10)
        book.award(self.start, 10)
        self.assertEqual(book.summary(None)["xpAttributed"], 10)
        self.assertIsNone(book.summary(None)["xpGained"])
        for value in (-1, True, 11):
            with self.assertRaises(ValueError):
                book.award(self.start, value)
        bad = book.summary(XP(4, 55, 100))
        self.assertFalse(bad["xpReconciled"])
        self.assertIsNone(bad["xpUnassigned"])

    def test_repeated_id_requires_fresh_occurrence_and_preserves_prior_credit(self):
        book = self.history
        book.confirm(self.start)
        for other in (self.start, replace(self.boss, occurrence=3), replace(self.boss, run="new")):
            with self.assertRaises(ValueError):
                book.advance(other)
        next_key = replace(self.start, occurrence=2)
        book.advance(next_key)
        self.assertFalse(book.confirm(self.start))
        self.assertTrue(book.confirm(next_key))
        self.assertEqual(book.summary(None)["questsCompleted"], 2)

    def test_withdrawal_or_inactivity_cannot_manufacture_a_chain_end(self):
        for reason in ("warning", "removed", "death", "lost group", "disconnect", "quest replaced"):
            book = Adventure(self.start)
            book.confirm(self.start)
            book.advance(self.boss)
            book.stop(reason)
            self.assertFalse(book.confirm(self.boss))
            self.assertFalse(book.finish(self.boss))
            result = book.summary(None)
            self.assertEqual(result["stopped"], reason)
            self.assertEqual(result["questsCompleted"], 1)
            self.assertFalse(result["chainCompleted"])
