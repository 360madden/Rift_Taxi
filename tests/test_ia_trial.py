"""Exercise actual CLI admission, capture and trial with controlled desktop facts.

Guard all dangerous side effects behind explicit fakes. Never creates a
native sender, moves a real cursor, starts a live worker or opens a game.
"""
import io
import json
import struct
import tempfile
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr, ExitStack, nullcontext
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from test_ia_driver import Plant
from test_ia_guard import sample
from rift_taxi.ia import trial
from rift_taxi.ia.link import Kind, Source
from rift_taxi.ia.guard import Stop
from rift_taxi.win32_identity import DesktopCandidate


class TrialTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pin = DesktopCandidate("test", 851, 12345, r"C:\RIFT\rift_x64.exe", "a"*64, 900, True, 1.)
        self.path = self.root/"observe"
        self.anchor = self.root/"desktop.json"
        self.anchor.write_text(json.dumps(asdict(self.pin)))
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.client = Plant()
        self.inspect = stack.enter_context(patch.object(trial, "inspect_desktop", return_value=self.pin))
        stack.enter_context(patch.object(trial, "GridReader", return_value=nullcontext(self.client)))
        self.sender = stack.enter_context(patch.object(trial, "WindowsControls", return_value=self.client))
        self.worker = stack.enter_context(patch.object(trial.ExternalReleaseSupervisor, "start_ia_trial",
                                                      return_value=nullcontext(self.client)))
        self.client.stop = lambda: {"stopped": True, "possibleHeld": list(self.client.ledger)}
        # The CLI uses the process monotonic epoch. The plant's unit
        # tests normally use a synthetic clock starting at one second.
        reserve = self.client.reserve
        def real_time_reserve(key):
            self.client.t = time.monotonic()
            return reserve(key)
        self.client.reserve = real_time_reserve
        self.client.frame = replace(self.client.frame, flags=0, hover=2)
        self.started = time.monotonic()
        self.initial = self.client.frame
        self.hit_after_cast = False
        self.confirm_at = None
        def read():
            n = int((time.monotonic()-self.started)*10)
            if any(e[0]=="up" for e in self.client.events):
                if self.hit_after_cast:
                    if self.confirm_at is None:
                        self.confirm_at = n+1
                    if n < self.confirm_at:
                        return sample(self.initial, n+1, done=self.initial.done+1, named_hits=18, hits=23,
                                      target=0, target_health=0, source=Source.MARKER, action=0)
                return sample(self.initial, n+1, completed=222, finished=1, quest=999)
            return sample(self.initial, n)
        self.client.read = read

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return trial.main(list(map(str, args)))

    def observe(self):
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()
        self.assertFalse(self.client.events)

    def test_spawn_reopens_scripts_but_uses_qualified_module_names_directly(self):
        main = trial.sys.modules["__main__"]
        file = self.root/"temporary.py"
        file.write_text("pass")
        with (patch.object(main, "__file__", str(file), create=True),
              patch.object(main, "__spec__", None)):
            trial._check_release_entrypoint()
            file.unlink()
            with self.assertRaisesRegex(Stop, "release worker"):
                trial._check_release_entrypoint()
            with patch.object(main, "__spec__", trial.__spec__):
                trial._check_release_entrypoint()

    def test_stdin_driver_can_observe_but_cannot_consume_an_offer(self):
        # A piped Python program observes the grid correctly, but the
        # child would try to load "<stdin>" as a file on Windows.
        self.initial = replace(self.initial, done=0)
        main = trial.sys.modules["__main__"]
        with (patch.object(main, "__spec__", None),
              patch.object(main, "__file__", "<stdin>", create=True)):
            self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport"), 0)
            ticket = self.path/"departure.json"
            before = ticket.read_bytes()
            self.inspect.reset_mock()
            with patch.object(trial, "observe") as observe:
                for mode in ("--trial", "--start-current"):
                    with self.subTest(mode=mode), redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(trial.main([mode, str(self.path), "--teleport", "--fresh",
                                                     "--character", "Demo@World"]), 2)
                        self.assertIn("python -m rift_taxi.ia", err.getvalue())
                observe.assert_not_called()
            self.inspect.assert_not_called()
            self.sender.assert_not_called()
            self.worker.assert_not_called()
            self.assertEqual(ticket.read_bytes(), before)
            self.assertEqual(list(self.path.iterdir()), [ticket])

    def test_fresh_exact_character_quest_and_single_use(self):
        self.observe()
        code = self.invoke("--trial", self.path, "--character", "Demo@World", "--seconds", 4)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertEqual(code, 1, result)  # shared event without a direct hit
        self.assertTrue(result["admitted"])
        self.assertTrue(result["completed"] and result["released"])
        self.assertEqual(result["actions"], 1)
        # The quest event follows this click, but the game never
        # attributed another hit. The earlier 22 hits predate the run.
        evidence = result["observations"]
        self.assertEqual((evidence["playerHits"], evidence["objectiveHits"]), (0, 0))
        self.assertEqual(evidence["killStepsWithHits"], 0)
        self.assertEqual(evidence["lastDone"], 1)
        self.assertEqual(evidence["lastTotal"], 6)
        self.assertEqual(self.client.held, set())
        self.assertFalse(self.worker.call_args.kwargs["dry_run"])
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Demo@World"), 0)
        self.assertEqual(self.worker.call_count, 1)

    def test_default_observation_never_arms_or_reuses_a_receipt(self):
        self.observe()
        self.assertNotEqual(self.invoke("--pin", self.anchor, "--observe", self.path), 0)
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Other@World"), 0)
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Demo@World",
                                        "--seconds", 700), 0)
        self.worker.assert_not_called()

    def test_fresh_mode_requires_a_real_zero_even_if_the_live_counter_resets(self):
        self.observe()  # The preview was already at one of six.
        self.initial = replace(self.initial, done=0)
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character", "--fresh"), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_fresh_mode_cannot_discard_an_earlier_nonzero_sibling_in_preview(self):
        # The selected line remains at zero. The first active preview
        # frame contradicts a fresh start and must not be discarded just
        # because the next frame would clear the obstruction.
        self.initial = replace(self.initial, done=0)
        self.observe()
        previous = self.client.read
        def mixed():
            self.client.read = previous
            return replace(previous(), other_objectives_clear=False)
        self.client.read = mixed
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character", "--fresh"), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_managed_teleport_marks_intent_before_refusing_a_partial_adventure(self):
        # The first half of the pair already has credit. A stopped
        # preview can still leave an unanswered question in the game.
        with (patch.object(trial, "_switch_delay"), patch.object(trial, "_await_link"),
              patch.object(trial, "_select_desktop", return_value=self.pin)):
            self.assertEqual(self.invoke("--start-current", self.path, "--teleport"), 2)
        launch = json.loads((self.path/"launch.json").read_text())
        self.assertIs(launch.get("teleport"), True)
        self.assertFalse((self.path/"travel").exists())
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_departure_never_discards_initial_shared_progress(self):
        # A --teleport preview can only be used with a fresh launch.
        # A later repaint at 0/6 must not replace either type of progress.
        zero = replace(self.initial, done=0)
        for first in (self.initial, replace(zero, other_objectives_clear=False)):
            with self.subTest(first=first.done):
                stream = iter((first, sample(zero, 1), sample(zero, 2)))
                self.client.read = lambda: next(stream)
                directory = self.root/f"transfer-{first.done}"
                self.assertEqual(self.invoke("--pin", self.anchor, "--observe", directory, "--teleport"), 2)
                self.assertFalse(directory.exists())
                self.sender.assert_not_called()
                self.worker.assert_not_called()

    def test_fresh_preview_pins_first_zero_to_the_same_player_and_adventure(self):
        # A pair on the new actor could otherwise look like a stable
        # start of the same quest after an intervening owner change.
        opening = replace(self.initial, done=0)
        for field in ("character", "epoch", "actor", "zone", "finished"):
            with self.subTest(field=field):
                changed = replace(opening, **{field: getattr(opening, field)+1})
                stream = iter((opening, sample(changed, 1), sample(changed, 2)))
                self.client.read = lambda: next(stream)
                with self.assertRaises(Stop):
                    trial._preview(self.client, fresh=True)
                self.sender.assert_not_called()
                self.worker.assert_not_called()

    def test_start_cannot_recover_over_a_zero_hp_opening(self):
        # A stable healthy pair after death can be inspected. It must not
        # convert a launch that began on a corpse into permission to act.
        for flag, message in ((0, "Graveyard"), (64, "health unavailable")):
            first = replace(self.initial, health=0, flags=flag)
            stream = iter((first, sample(self.initial), sample(self.initial, 2)))
            self.client.read = lambda: next(stream)
            with self.assertRaisesRegex(Stop, message):
                trial._preview(self.client, self.client.cursor())
            self.sender.assert_not_called()
            self.worker.assert_not_called()
            stream = iter((first, sample(first)))
            self.assertEqual(trial._preview(self.client).health, 0)

    def test_fresh_mode_rechecks_group_progress_before_reserving_input(self):
        self.initial = replace(self.initial, done=0)
        self.observe()
        # Another party member gets credit while the release worker starts.
        def advance(*args, **kwargs):
            self.initial = replace(self.initial, done=1)
            kwargs["check_startup"]()
            return nullcontext(self.client)
        self.worker.side_effect = advance
        self.assertEqual(self.invoke("--trial", self.path, "--current-character", "--fresh"), 1)
        self.worker.assert_called_once()
        self.assertFalse(self.client.events)

    def test_fresh_mode_still_allows_progress_after_the_first_action(self):
        self.initial = replace(self.initial, done=0)
        self.hit_after_cast = True
        self.observe()
        self.assertEqual(self.invoke("--trial", self.path, "--current-character", "--fresh"), 0)
        self.assertFalse(self.client.held or self.client.ledger)

    def test_teleport_needs_both_opt_ins_and_a_recognized_offer(self):
        self.initial = replace(self.initial, done=0)
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport"), 0)
        self.assertFalse((self.path/"admission.json").exists())
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character"), 0)
        self.sender.assert_not_called()
        self.client.question = lambda point=None: bytes(520*240)
        with patch("rift_taxi.ia.teleport.read_words", return_value=[]):
            self.assertNotEqual(self.invoke("--trial", self.path, "--current-character", "--teleport"), 0)
        self.worker.assert_not_called()
        self.assertFalse(self.client.events)
        self.assertFalse((self.path/"admission.json").exists())

    def test_no_rearming_an_arrival_after_an_interrupted_travel_handover(self):
        self.observe()
        (self.path/"travel").mkdir()
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character"), 0)
        self.assertFalse((self.path/"trial").exists())
        self.worker.assert_not_called()

    def test_unsupported_facing_build_stops_before_teleport_or_movement(self):
        self.initial = replace(self.initial, done=0)
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport"), 0)
        with patch("rift_taxi.native_memory.ReadOnlyNativeSession.open") as op:
            self.assertNotEqual(self.invoke("--trial", self.path, "--current-character",
                                            "--teleport", "--facing"), 0)
            op.assert_not_called()
        self.assertFalse(self.client.events)
        self.worker.assert_not_called()

    def test_travel_and_fight_share_one_deadline_but_use_separate_workers(self):
        self._travel_and_fight(highlighted=True)

    def test_load_sight_against_arrival_only_and_keep_missing_coverage_unknown(self):
        from rift_taxi.ia import sight_map
        from rift_taxi.ability_facing import IA_FACING_BUILD
        self.pin = replace(self.pin, executable_sha256=IA_FACING_BUILD)
        self.inspect.return_value = self.pin
        self.anchor.write_text(json.dumps(asdict(self.pin)))
        with patch.object(sight_map, "check_installation") as checked, patch.object(
                sight_map, "load", side_effect=lambda zone, p: sight_map.SightMap(zone, {})) as read:
            self._travel_and_fight("--sight")
        checked.assert_called_once_with()
        read.assert_called_once()
        self.assertEqual(tuple(read.call_args.args[1]), (20., 0., 51.))
        result = json.loads((self.path/"trial/result.json").read_text())
        self.assertGreater(result["sight"]["unknown"], 0)

    def test_bad_sight_data_stops_before_departure(self):
        self.pin = replace(self.pin, executable_sha256=trial.IA_FACING_BUILD)
        self.inspect.return_value = self.pin
        self.anchor.write_text(json.dumps(asdict(self.pin)))
        self.initial = replace(self.initial, done=0)
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport"), 0)
        with patch("rift_taxi.ia.sight_map.catalog", side_effect=ValueError("invalid sight data")) as check:
            self.assertNotEqual(self.invoke("--trial", self.path, "--current-character",
                                            "--teleport", "--sight"), 0)
        check.assert_called_once()
        self.assertFalse(self.client.events)
        self.worker.assert_not_called()

    def test_stationary_heading_is_reopened_and_measured_again_after_travel(self):
        from test_native_candidate import MemoryFixture, WINTER
        from rift_taxi.ia.link import fingerprint

        self.pin = replace(self.pin, executable_sha256=WINTER)
        self.inspect.return_value = self.pin
        self.anchor.write_text(json.dumps(asdict(self.pin)))
        preview, departure, field = [MemoryFixture(WINTER) for _ in range(3)]
        self.initial = replace(self.initial, actor=fingerprint(f"u{field.key:016X}"))
        for memory, position in ((preview, self.initial.position), (departure, self.initial.position),
                                 (field, (20., 0., 51.))):
            memory.overwrite(memory.component+0x48, struct.pack("<fff", *position))
            memory.overwrite(memory.component+0x60, memory.matrix)
        # Only the new field sample points directly at the objective (+Z).
        for offset in (0x60, 0x94):
            field.overwrite(field.component+offset, struct.pack("<9f", 1., 0., 0., 0., 1., 0., 0., 0., 1.))
        with patch.object(trial.ReadOnlyNativeSession, "open",
                          side_effect=[nullcontext(m) for m in (preview, departure, field)]) as op:
            self._travel_and_fight("--facing")
        self.assertEqual(op.call_count, 3)
        self.assertGreater(field.calls, departure.calls)
        self.assertGreater(departure.calls, 0)
        self.assertGreater(preview.calls, 0)
        events = [json.loads(line) for line in (self.path/"trial"/"events.jsonl").read_text().splitlines()]
        fixes = [e["sample"]["position"] for e in events if e["event"] == "facing"]
        self.assertTrue(fixes)
        self.assertTrue(all(pos == [20., 0., 51.] for pos in fixes))
        self.assertFalse(any(e[0] == "down" and e[1] != "MOUSE_LEFT" for e in self.client.events))

    def test_group_credit_during_loading_reports_arrival_without_admitting_motion(self):
        """The real trip reached a new zone after 0/8. Simulate 1/8 on landing.

        No field lease, reusable admission, second click, positive completion
        or clock restart may follow that observation.
        """
        from rift_taxi.ia import runs
        from test_ia_prompt import words
        origin = replace(self.initial, done=0, total=8, kind=Kind.NEED_ITEMS,
                         source=Source.NONE, action=0, target=0, flags=0, destination=None)
        arrival = replace(origin, done=1, position=(20., 0., 51.), zone=356)
        self.client.point = (10, 10)
        self.client.question = lambda point=None: bytes([15, 235])*(520*120)
        def read():
            current = arrival if ("up", "MOUSE_LEFT") in self.client.events else origin
            return sample(current, int((time.monotonic()-self.started)*10))
        self.client.read = read
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport"), 0)
        args = ("--trial", self.path, "--current-character", "--seconds", 8, "--teleport", "--fresh")
        with patch("rift_taxi.ia.teleport.read_words", return_value=words()):
            self.assertNotEqual(self.invoke(*args), 0)
        result = json.loads((self.path/"travel"/"result.json").read_text())
        self.assertTrue(all(result[key] for key in ("released", "arrived", "clicked")))
        self.assertEqual(result["origin"]["done"], 0)
        self.assertEqual(result["lostZero"]["done"], 1)
        self.assertEqual(result["landing"]["zone"], 356)
        self.assertLess(result["clickedAt"], result["arrivedAt"])
        self.assertLess(result["arrivedAt"], result["deadline"])
        review = runs.read_run(self.path)
        self.assertIn("Arrived", review.title)
        self.assertIn("1/8", review.detail)
        self.assertFalse(review.success)
        self.assertFalse((self.path/"trial").exists() or (self.path/"admission.json").exists())
        self.assertNotEqual(self.invoke(*args), 0)
        self.assertEqual(self.worker.call_count, 1)
        self.assertEqual(self.client.events.count(("up", "MOUSE_LEFT")), 1)
        self.assertFalse(self.client.held or self.client.ledger)

    def _travel_and_fight(self, *options, highlighted=False):
        from test_ia_prompt import words, highlight
        self.initial = replace(self.initial, done=0)
        original, lit, active = highlight()
        def question(point=None):
            return lit if highlighted and self.client.events else original
        self.client.question = question
        # First UP travels. Only the second UP can produce a hit and credit.
        self.client.point = (10, 10)
        def read():
            n = int((time.monotonic()-self.started)*10)
            count = self.client.events.count(("up", "MOUSE_LEFT"))
            if count == 0:
                return sample(self.initial, n)
            if count > 1 and self.confirm_at is None:
                self.confirm_at = n+2
            arrived = replace(self.initial, zone=356, position=(20., 0., 51.), destination=(20., 0., 71.))
            if count == 1:
                return sample(arrived, n)
            if n < self.confirm_at:
                return sample(arrived, n+1, done=1, named_hits=18, hits=23,
                              target=0, target_health=0, source=Source.MARKER, action=0)
            return sample(arrived, n+1, done=1, completed=222, finished=1, quest=999)
        self.client.read = read
        self.assertEqual(self.invoke("--pin", self.anchor, "--observe", self.path, "--teleport", *options), 0)
        with patch("rift_taxi.ia.teleport.read_words", side_effect=[words(), active]) as ocr:
            code = self.invoke("--trial", self.path, "--current-character", "--seconds", 8, "--teleport", *options)
        self.assertEqual(code, 0)
        self.assertEqual(ocr.call_count, 2 if highlighted else 1)
        self.assertEqual(self.worker.call_count, 2)
        self.assertFalse(self.client.held or self.client.ledger)
        meta = json.loads((self.path/"travel"/"result.json").read_text())
        self.assertTrue(meta["arrived"] and meta["clicked"] and meta["released"])
        self.assertIs(meta["hoverVerified"], highlighted)
        start = json.loads((self.path/"trial"/"events.jsonl").read_text().splitlines()[0])
        self.assertEqual(start["scope"]["zone"], 356)
        self.assertEqual(start["startup"]["frame"]["zone"], 356)
        self.assertLessEqual(meta["arrivedAt"], start["startup"]["observed"])
        self.assertLessEqual(start["startup"]["observed"], start["at"])
        self.assertLessEqual(start["deadline"], meta["started"]+8)
        self.assertEqual(self.client.events.count(("up", "MOUSE_LEFT")), 2)
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character", "--teleport"), 0)
        self.assertEqual(self.worker.call_count, 2)

    def test_unrecognized_objective_does_not_arm_for_group_credit(self):
        self.initial = replace(self.initial, kind=Kind.UNKNOWN, source=Source.MARKER,
                               action=0, target=0, controls=5, radius=200, done=0, total=10)
        self.observe()
        self.assertEqual(self.invoke("--trial", self.path, "--current-character", "--seconds", 1), 1)
        data = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertIn("unrecognized objective", data["reason"].lower())
        self.assertFalse(data["admitted"])
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_console_preview_requires_live_frames_without_creating_a_reusable_receipt(self):
        with patch.object(trial, "_select_desktop", return_value=self.pin):
            current = trial.read_current(.8)
            self.assertEqual(current.character, self.initial.character)
            self.client.refused = True
            with self.assertRaises(Stop):
                trial.read_current(.8)
        self.assertFalse(self.path.exists() or self.client.events)
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_completion_just_after_movement_stop_is_separate_and_read_only(self):
        from rift_taxi.ia.navigation import ApproachStop
        from rift_taxi.ia.policy import Pilot

        self.observe()
        def stopped():
            self.client.alive = False
            return {"stopped": True, "possibleHeld": list(self.client.ledger)}
        self.client.stop = stopped
        # Inject a terrain stop after the first released control. As on
        # the live dune, the matching group event arrives one tick later.
        with patch.object(Pilot, "sent", side_effect=ApproachStop("unsafe grade or fall")):
            code = self.invoke("--trial", self.path, "--current-character", "--seconds", 4)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        events = [json.loads(line) for line in (self.path/"trial"/"events.jsonl").read_text().splitlines()]
        self.assertEqual(code, 1)
        self.assertFalse(result["completed"])
        self.assertTrue(result["released"] and result["lateQuestEvent"])
        self.assertEqual(result["reason"], "unsafe grade or fall")
        self.assertEqual([event["event"] for event in events[-2:]], ["stop", "lateQuestEvent"])
        self.assertEqual(result["actions"], 1)
        self.assertEqual(self.worker.call_count, 1)
        self.assertFalse(self.client.held or self.client.ledger)

    def test_explicit_current_character_binds_the_previewed_actor(self):
        # Neither a fixed character name nor an idle/old preview may
        # follow a changed login from observation to the first action.
        self.hit_after_cast = True
        self.observe()
        self.assertNotEqual(self.invoke("--trial", self.path), 0)
        self.worker.assert_not_called()
        self.assertEqual(self.invoke("--trial", self.path, "--current-character"), 0)
        data = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertEqual(data["observations"]["killStepsWithHits"], 1)
        self.assertIs(data["combatAtCompletion"], False)
        self.assertEqual(self.worker.call_count, 1)

    def test_user_activity_during_release_worker_startup_cancels_all_input(self):
        self.observe()
        def wait(*args, **options):
            self.client.point = (901, 601)
            if options.get("check_startup"):
                options["check_startup"]()
            return nullcontext(self.client)
        self.worker.side_effect = wait
        self.assertEqual(self.invoke("--trial", self.path, "--current-character"), 1)
        self.assertFalse(self.client.events)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertIn("startup", result["reason"])
        self.assertFalse(result["completed"])
        self.assertFalse(result["admitted"])

    def test_ongoing_movement_during_startup_cannot_admit_a_stationary_run(self):
        self.observe()
        x, y, z = self.initial.position

        def wait(*args, **options):
            frame = self.client.read()
            self.client.read = lambda: sample(frame, position=(x+.7, y, z))
            options["check_startup"]()
            return nullcontext(self.client)

        self.worker.side_effect = wait
        self.assertEqual(self.invoke("--trial", self.path, "--current-character", "--seconds", 1), 1)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertIn("uncommanded movement", result["reason"])
        self.assertFalse(result["admitted"] or result["actions"] or self.client.events)

    def test_driver_construction_does_not_rebase_the_operator_pointer(self):
        self.observe()
        driver = trial.Driver

        def moved(*args, **kwargs):
            self.client.point = (901, 601)
            return driver(*args, **kwargs)

        with patch.object(trial, "Driver", side_effect=moved):
            code = self.invoke("--trial", self.path, "--current-character")
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertEqual(code, 1)
        self.assertFalse(result["admitted"] or result["actions"] or self.client.events)
        self.assertTrue(result["released"])

    def test_quest_finished_while_worker_was_starting_does_not_count_as_a_run(self):
        self.observe()
        def wait(*args, **options):
            self.initial = replace(self.initial, quest=999, finished=1, completed=222)
            options["check_startup"]()
            return nullcontext(self.client)
        self.worker.side_effect = wait
        self.assertEqual(self.invoke("--trial", self.path, "--current-character"), 1)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertIn("adventure", result["reason"])
        self.assertFalse(result["completed"] or result["actions"] or self.client.events)

    def test_unconfirmed_release_never_enters_the_late_event_observer(self):
        from rift_taxi.ia.navigation import ApproachStop
        self.observe()
        self.client.stop = lambda: {"stopped": True, "possibleHeld": ["W"]}
        with patch.object(trial.Driver, "tick", side_effect=ApproachStop("approach obstructed")), \
                patch.object(trial.Driver, "observe_settlement") as observer:
            code = self.invoke("--trial", self.path, "--current-character")
        observer.assert_not_called()
        self.assertEqual(code, 1)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertFalse(result["released"] or result["completed"] or result["lateQuestEvent"])

    def test_operator_stop_never_observes_further_frames(self):
        self.observe()
        with patch.object(trial.Driver, "tick", side_effect=Stop("stop signal or manual input")), \
                patch.object(trial.Driver, "observe_settlement") as observer:
            code = self.invoke("--trial", self.path, "--current-character")
        observer.assert_not_called()
        self.assertEqual(code, 1)
        result = json.loads((self.path/"trial"/"result.json").read_text())
        self.assertTrue(result["released"])
        self.assertFalse(result["lateQuestEvent"] or result["completed"])

    def test_current_character_rejects_an_actor_change_even_with_same_name(self):
        self.observe()
        self.initial = replace(self.initial, actor=self.initial.actor+1)
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character"), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()

    def test_automatic_admission_checks_original_preview_fields(self):
        self.observe()
        ticket = self.path/"admission.json"
        data = json.loads(ticket.read_text())
        data["frame"]["actor"] += 1
        ticket.write_text(json.dumps(data))
        self.assertNotEqual(self.invoke("--trial", self.path, "--current-character"), 0)
        self.worker.assert_not_called()

    def test_single_command_uses_only_the_operator_selected_foreground(self):
        # The read-only stage must verify a new link gesture on the same
        # client. The action stage still refreshes the preview and owner.
        self.hit_after_cast = True
        with patch.object(trial, "_select_desktop", return_value=self.pin) as select, \
                patch.object(trial, "_await_link") as activate, \
                patch.object(trial, "_switch_delay"):
            self.assertEqual(self.invoke("--start-current", self.path, "--seconds", 5), 0)
        select.assert_called_once()
        activate.assert_called_once()
        self.assertEqual(self.worker.call_count, 1)
        self.assertTrue((self.path/"admission.json").is_file())
        self.assertTrue((self.path/"trial"/"result.json").is_file())

    def test_moving_the_mouse_between_the_ia_link_click_and_admission_cancels(self):
        with patch.object(trial, "_select_desktop", return_value=self.pin), \
                patch.object(trial, "_await_link"), patch.object(trial, "_switch_delay"):
            def during_recheck(*args, **kwargs):
                self.client.point = (901, 601)
                return self.pin

            self.inspect.side_effect = during_recheck
            self.assertNotEqual(self.invoke("--start-current", self.path), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()
        self.assertFalse(self.client.events)

    def test_moving_the_player_during_the_same_launch_cancels_before_sender_creation(self):
        x, y, z = self.initial.position
        with patch.object(trial, "_select_desktop", return_value=self.pin), \
                patch.object(trial, "_await_link"), patch.object(trial, "_switch_delay"):
            def during_recheck(*args, **kwargs):
                self.initial = replace(self.initial, position=(x, y, z-.65))
                return self.pin

            self.inspect.side_effect = during_recheck
            self.assertNotEqual(self.invoke("--start-current", self.path), 0)
        self.sender.assert_not_called()
        self.worker.assert_not_called()
        self.assertFalse(self.client.events)

    def test_cancelled_launch_never_falls_through_to_trial(self):
        with patch.object(trial, "_select_desktop", return_value=self.pin), \
                patch.object(trial, "_await_link", side_effect=Stop("cancelled")), \
                patch.object(trial, "_switch_delay"):
            self.assertNotEqual(self.invoke("--start-current", self.path), 0)
        self.worker.assert_not_called()
        self.assertFalse(self.client.events)
        self.assertFalse((self.path/"admission.json").exists())

    def test_no_admission_for_personal_or_idle_state(self):
        self.initial = replace(self.initial, quest=0, objective=0, kind=Kind.IDLE,
                               source=Source.NONE, action=0, controls=0)
        self.observe()
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Demo@World"), 0)
        self.worker.assert_not_called()

    def test_expired_admission_cannot_arm(self):
        self.observe()
        ticket = self.path/"admission.json"
        d = json.loads(ticket.read_text())
        d["observed"] -= 120
        ticket.write_text(json.dumps(d))
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Demo@World"), 0)
        self.worker.assert_not_called()

    def test_stop_file_prevents_any_input(self):
        self.observe()
        (self.path/"STOP").touch()
        self.assertNotEqual(self.invoke("--trial", self.path, "--character", "Demo@World"), 0)
        self.assertFalse(self.client.events)
        self.worker.assert_not_called()
