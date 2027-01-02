"""Synthetic IA catalog, replay boundary and spatial ranking regressions.

Use throwaway files and the same field/journal mock as the join tests. No
game setup or third-party catalog is required, including on installed CI.
"""
from dataclasses import asdict, replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from rift_taxi.ia.catalog import Catalog, Note, Origin
from rift_taxi.ia.discovery import Stage
from test_ia_variants import RAW, Q, Z, scene
from scripts.ia_field import variants


STAGE = Stage(Z, Q, 3, "Disable devices 0/6", 6)
AREA = (20, 4, 5, 10)
HERE = (1, 2, 3)
SOURCE = Origin("survey", "1185", "a"*64, "local only")


def note(**changes):
    return replace(Note(STAGE, SOURCE, "objective", (22, 4, 3), "Device", area=AREA), **changes)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"study.sqlite"

    def test_history_survives_session_without_transient_identity(self):
        with Catalog(self.path) as db:
            for _ in range(20):
                db.sighting(note())
        with Catalog(self.path) as db:
            self.assertEqual(db.counts(), dict(sighting=1, interaction=0, rejected=0, failure=0))
            hit, = db.rank(STAGE, HERE, build="1185", area=AREA)
            self.assertEqual(hit.note, note())
            self.assertEqual(hit.horizontal, 21)
            self.assertAlmostEqual(hit.spatial, (21**2+2**2)**.5)
            self.assertEqual(hit.limit, "unchecked")
            self.assertIsNone(hit.note.template)
            self.assertFalse(hasattr(hit, "target"))

    def test_no_cross_stage_floor_radius_template_or_build_matches(self):
        with Catalog(self.path) as db:
            db.sighting(note(template="t0000000ABCDEF123", floor="north"))
            def lookup(stage=STAGE, **fields):
                options = dict(area=AREA, floor="north", template="t0000000ABCDEF123", build="1185")
                return db.rank(stage, HERE, **{**options, **fields})
            self.assertEqual(len(lookup(replace(STAGE, label="Disable devices 4/6"))), 1)
            for fields in [dict(zone=Z[:-1]+"4"), dict(quest=Q[:-1]+"3"), dict(slot="3"),
                           dict(slot=1), dict(total=5), dict(label="Disable other #/#")]:
                self.assertEqual(lookup(replace(STAGE, **fields)), [])
            for fields in [dict(area=None), dict(area=(20, 4, 5, 9)), dict(area=(20, None, 5, 10)),
                           dict(floor="south"), dict(build="1182"), dict(template="t0000000ABCDEF122")]:
                self.assertEqual(lookup(**fields), [])
            db.sighting(note())
            self.assertEqual(len(lookup()), 1)  # unknown floor and template cannot fill known ones

    def test_skip_attacker_and_services_and_show_unknown_height(self):
        with Catalog(self.path) as db:
            for role in ("giver", "receiver", "attacker", "assist", "marker"):
                db.sighting(note(role=role, point=HERE))
            for p in [(2, None, 3), (1, 27, 3), (12, 3, 4), (300, 2, 2)]:
                db.sighting(note(point=p))
            self.assertEqual([h.limit for h in db.rank(STAGE, HERE, build="1185", area=AREA)],
                             ["unchecked", "unknown_height", "height", "radius"])
            service, = db.rank(STAGE, HERE, area=AREA, build="1185", role="receiver")
            self.assertEqual(service.note.role, "receiver")
            self.assertIsNone(db.rank(STAGE, HERE, area=AREA, build="1185")[1].spatial)

    def test_quota_is_separate_for_failures_rejections_and_verified_uses(self):
        with Catalog(self.path, per_stage=2, capacity=3) as db:
            db.sighting(note())
            for i in range(6):
                db.reject(note(name=f"O{i}"), "owned")
                db.failure(note(role="marker", point=(i, 1, 2), name=""), "no_match")
            for i in range(4, 9):
                db.reject(note(stage=replace(STAGE, slot=i)), "unproved_prop")
            self.assertEqual(db.counts(), dict(sighting=1, rejected=3, failure=2, interaction=0))
            self.assertEqual(len(db.rank(STAGE, HERE, build="1185", area=AREA)), 1)
            self.assertEqual(db.reasons(), {"no_match": 2, "unproved_prop": 3})
            with self.assertRaises(ValueError):
                db.sighting(note(origin=replace(SOURCE, source="replay")))
            with self.assertRaises(ValueError):
                db.verified(STAGE, AREA, self.path.parent/"missing", "1185")
            self.assertEqual(db.counts()["interaction"], 0)

    def test_never_guess_invalid_coordinates_or_trust_arbitrary_database(self):
        with self.assertRaisesRegex(ValueError, "position"):
            with Catalog(self.path) as db:
                db.sighting(note())
                db.sighting(note(point=(2, False, 3)))
        with Catalog(self.path) as db:
            self.assertEqual(db.counts()["sighting"], 0)
            for row in [dict(point=(1, float("nan"), 2)), dict(template="u0000000000000001"),
                        dict(area=(1, 2, 3, -1)), dict(role="player"), dict(name="x"*300)]:
                with self.assertRaises(ValueError):
                    db.sighting(note(**row))
        other = self.path.with_name("foreign.db")
        con = sqlite3.connect(other)
        con.execute("create table other (sample)")
        con.close()
        before = other.read_bytes()
        with self.assertRaisesRegex(ValueError, "catalog"):
            with Catalog(other):
                self.fail()
        self.assertEqual(other.read_bytes(), before)

    def test_field_coordinates_are_selected_positions_and_never_personal_credit(self):
        selected, marker = scene()
        result, witnesses = variants.join([selected, marker], [RAW, RAW])
        self.assertEqual(result, variants.compare([selected, marker], [RAW]))
        self.assertEqual(witnesses, [("attacker", "Hound", (2, 2, 4))])
        self.assertEqual(variants.join([selected, marker], [RAW.replace(b"Hound", b"Dog"), RAW])[1], [])
        self.assertEqual(variants.join([selected], [RAW])[1], [])

    def test_reviewed_points_only_import_as_private_reference_hints(self):
        from scripts.ia_field.history import load_points
        data = dict(schema="taxi.ia-points/1", terms="own study only", build="1185",
                    rows=[dict(stage=asdict(STAGE), role="objective", point=(21, None, 4),
                               name="Device", area=AREA)])
        with Catalog(self.path) as db:
            load_points(db, json.dumps(data).encode())
            hint, = db.rank(STAGE, HERE, build="1185", area=AREA)
            self.assertEqual(hint.note.origin.confidence, "reference")
            self.assertEqual(hint.note.origin.terms, "own study only")
            self.assertEqual(hint.limit, "unknown_height")
            for change in [dict(schema="other"), dict(terms=""),
                           dict(rows=[dict(data["rows"][0], verified=True)]), dict(rows=[])]:
                with self.assertRaises(ValueError):
                    load_points(db, json.dumps({**data, **change}).encode())

    def test_field_import_omits_ambiguous_rows_and_does_not_rank_the_attacker(self):
        from scripts.ia_field.history import retain
        with Catalog(self.path) as db:
            failed = dict(reason="no usable interaction target for 30 seconds", completed=False)
            self.assertEqual(retain(db, scene(), [RAW], SOURCE.sha256, failed)["selected"], 1)
            self.assertEqual(db.reasons(), {"no_interaction": 1})
            self.assertEqual(db.rank(STAGE, HERE, build="1185", area=AREA), [])
            attacker, = db.rank(STAGE, HERE, build="1185", area=AREA, role="attacker")
            self.assertEqual(attacker.note.point, (2, 2, 4))
            self.assertEqual(db.counts()["sighting"], 2)
            rejected = retain(db, scene(), [RAW.replace(b"id=\"u1\"", b"id=\"u2\"")],
                              SOURCE.sha256, failed)
            self.assertEqual(rejected["status"], "unknown")
            self.assertEqual(db.counts()["sighting"], 2)

    def test_saved_survey_ingests_rejections_without_confusing_spelling_or_map_coverage(self):
        from scripts.ia_field.history import load_survey
        raw = b'''RiftTaxiJournal={version=2, discovery={version=1, last=2,
            counts={distant=1,spelling=1}, stats={errors=0,overflows=0,hidden="private"}, stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Disable devices #/#",
            total=6,rows=8,sweeps=1,candidate=0,distant=0,farXZ=4,namedFarXZ=3,
            distinctFarIDs=2,limitedIDs=false}},rows={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Disable devices #/#",
            total=6,reason="spelling",name="Device",x=1,y=2,z=3,mx=20,my=4,mz=5,radius=10},{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Disable devices #/#",
            total=6,reason="distant",name="Devices",x=145,y=2,z=3,mx=20,my=4,mz=5,radius=10,
            horizontal=144,dy=0,spatial=144,template="t0000000ABCDEF123"}}}}'''
        with Catalog(self.path) as db:
            for _ in range(2):
                report = load_survey(db, raw, "1185")
                self.assertEqual(report["observations"], 2)
                self.assertEqual(report["coverage"][0]["namedFarXZ"], 3)
                self.assertEqual(report["coverage"][0]["distinctFarIDs"], 2)
                self.assertEqual(report["cost"]["overflows"], 0)
                self.assertNotIn("private", str(report))
                self.assertNotIn("Device", str(report))
            self.assertEqual(db.reasons(), {"spelling": 1, "survey_no_candidate": 1})
            hit, = db.rank(STAGE, HERE, area=AREA, build="1185")
            self.assertEqual(hit.spatial, 144)
            self.assertEqual(hit.note.origin.confidence, "observed")
            self.assertEqual(hit.note.template, "t0000000ABCDEF123")
            self.assertEqual(db.counts()["interaction"], 0)
            pair = raw.replace(b"spatial=144", b"spatial=144,paired=true,motion=1,elapsed=0.25")
            self.assertEqual(load_survey(db, pair, "1185")["repeat_sightings"], 1)
            for bad in [raw+b' invoke()', raw.replace(b"spelling", b"verified"),
                        pair.replace(b"elapsed=0.25", b"elapsed=0.35"),
                        raw.replace(b"namedFarXZ=3", b"namedFarXZ=5"),
                        raw.replace(b"x=145", b"x=true"), raw.replace(b"spatial=144", b"spatial=50")]:
                with self.assertRaises(ValueError):
                    load_survey(db, bad, "1185")

    def test_elapsed_window_without_a_subject_is_not_an_empty_search(self):
        from scripts.ia_field.history import load_survey
        # Even working event hooks and 60 elapsed seconds do not mean the
        # observer ever requested a single unit. Keep the marker usable.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,events=true,
            stop="time_limit",stats={elapsed=60,windowSeconds=60,lists=0,rows=0,
            errors=0,overflows=0},rows={},stages={{zone="z0000000800000003",
            quest="qFFFFFFFE00000002",slot=3,label="Go to camp",mode="marker",
            rows=0,sweeps=0,candidate=0,distant=0,marker={
            x=20,y=4,z=5,radius=30,distance=22,elevation=2}}}}}'''
        with Catalog(self.path) as db:
            report = load_survey(db, raw, "1185")
            scene, = report["coverage"]
            self.assertEqual(scene["search"], "no_subject")
            self.assertEqual(scene["indicator"]["horizontal"], 22)
            self.assertIsNone(report["slice_targets"])
            # An unsupported mode is private input. No reason to expose it
            # or guess why it had no samples. Legacy studies can lack mode.
            for new in (b'mode="private",', b'mode="operate",', b''):
                other = load_survey(db, raw.replace(b'mode="marker",', new), "1185")
                self.assertEqual(other["coverage"][0]["search"], "no_rows")
                self.assertNotIn("private", str(other))
            self.assertFalse(any(db.counts().values()))

    def test_unresolved_slice_timing_cannot_pass_the_thresholds(self):
        from scripts.ia_field.history import load_survey
        # The wall clock advances for the minute even when a slice starts
        # and ends on the same tick. Event callbacks use a separate clock
        # sample and cannot supply missing list or batch measurements.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,events=true,
            stop="time_limit",stats={elapsed=60,windowSeconds=60,lists=7,
            timed=7,maxSliceUs=0,maxEventUs=12.5},rows={},stages={}}}'''
        with Catalog(self.path) as db:
            for sample in (raw, raw.replace(b"maxSliceUs=0,", b"")):
                report = load_survey(db, sample, "1185")
                self.assertEqual(report["cost"]["timed"], 7)
                self.assertEqual(report["cost"]["elapsed"], 60)
                self.assertIsNone(report["slice_targets"])
            # The full distribution is not available. Test the observed
            # count thresholds at both boundaries with real nonzero peaks.
            for peak, expected in [(b"250", (True, True)),
                                   (b"500,over250=1", (False, True)),
                                   (b"501,over250=1,over500=1", (False, False))]:
                sample = raw.replace(b"maxSliceUs=0", b"maxSliceUs="+peak)
                self.assertEqual(load_survey(db, sample, "1185")["slice_targets"],
                                 {"p95": expected[0], "p99": expected[1]})
            for bad in (b"0,over250=1", b"251", b"501,over250=1", b"500,over250=1,over500=1"):
                with self.assertRaises(ValueError):
                    load_survey(db, raw.replace(b"maxSliceUs=0", b"maxSliceUs="+bad), "1185")

    def test_completed_list_without_nonplayer_names_does_not_mark_a_failed_site(self):
        from scripts.ia_field.history import load_survey
        # A list can drain entirely while the only detail requests are
        # players. Positions, partial rows and sweeps do not supply a name
        # to compare. Keep the indicator without penalizing that location.
        raw = b'''RiftTaxiJournal={version=2, discovery={version=1,events=true,
            stop="time_limit",stats={elapsed=60,windowSeconds=60,errors=0,overflows=0},
            counts={player=3},rows={},stages={{zone="z0000000800000003",
            quest="qFFFFFFFE00000002",slot=3,label="Kill beetles #/#",mode="hunt",
            total=4,rows=3,sweeps=2,candidate=0,distant=0,named=0,positioned=0,
            marker={x=20,y=4,z=5,radius=10,distance=22,elevation=2}}}}}'''
        with Catalog(self.path) as db:
            partial = raw.replace(b"player=3", b"partial=3").replace(b"named=0", b"named=0,partial=3")
            unnamed = raw.replace(b"player=3", b"unrelated=3").replace(b"positioned=0", b"positioned=3")
            for case, sample in (("player", raw), ("partial", partial), ("unnamed", unnamed)):
                with self.subTest(case=case):
                    scene, = load_survey(db, sample, "1185")["coverage"]
                    self.assertEqual(scene["search"], "no_named_units")
                    self.assertEqual(scene["indicator"]["horizontal"], 22)
                    self.assertEqual(scene["sweeps"], 2)
                    self.assertEqual(scene["rows"], 3)
            # Unknown exposure cannot justify a negative site either.
            legacy = load_survey(db, raw.replace(b"named=0,", b""), "1185")
            self.assertEqual(legacy["coverage"][0]["search"], "inconclusive")
            self.assertFalse(any(db.counts().values()))

    def test_detail_diagnostics_separate_zone_names_from_searchable_exposure(self):
        from scripts.ia_field.history import load_survey
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill beetles",
            rows=19,named=0,partial=0,sweeps=2,candidate=0,distant=0,positioned=0,
            detail={noDetail=5,invalidDetail=1,noID=3,wrongID=2,player=6,
            noZone=1,wrongZone=1,unnamed=0,namedNoZone=1,namedWrongZone=1,unit="private"}}}}}'''
        with Catalog(self.path) as db:
            scene, = load_survey(db, raw, "1185")["coverage"]
            self.assertEqual(scene["search"], "no_named_units")
            self.assertEqual(scene["detail"], dict(noDetail=5, invalidDetail=1, noID=3, wrongID=2,
                             player=6, noZone=1, wrongZone=1, unnamed=0, namedNoZone=1, namedWrongZone=1))
            self.assertNotIn("private", str(scene))
            self.assertFalse(any(db.counts().values()))
            legacy, = load_survey(db, raw.replace(b"detail={", b"other={"), "1185")["coverage"]
            self.assertNotIn("detail", legacy)
            self.assertEqual(legacy["search"], scene["search"])

    def test_missing_zone_evidence_does_not_turn_a_bystander_into_a_failed_site(self):
        from scripts.ia_field.history import load_survey
        # An unrelated same-zone unit used to justify a failed search even
        # when all potential subjects had been dropped at the zone gate.
        # Only counts may leave this local, unverified part of the journal.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill faeries",
            rows=4,named=1,partial=0,sweeps=1,candidate=0,distant=0,positioned=1,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,
            noZone=3,wrongZone=0,unnamed=0,namedNoZone=3,namedWrongZone=0},
            unzoned={distinctIDs=2,limitedIDs=false,xz=3,xyz=2,farXZ=2,far3D=1,inside=2,
              checked=3,hints=2,variants=1,hintXYZ=1,hintInside=2,extra="private",
              examples={{name="Faerie Keeper",reason="name_variant",x=7123,y=50,z=66,
              px=6500,py=48,pz=60,template="t0000000000000004"}}}}}}}'''
        with Catalog(self.path) as db:
            result = load_survey(db, raw, "1185")
            scene, = result["coverage"]
            self.assertEqual(scene["search"], "unverified_zone")
            self.assertEqual(scene["unzoned"], dict(distinctIDs=2, limitedIDs=False, xz=3, xyz=2,
                farXZ=2, far3D=1, inside=2, checked=3, hints=2, variants=1, hintXYZ=1, hintInside=2, examples=1))
            self.assertEqual(result["observations"], 0)
            for value in ("Keeper", "private", "7123", "t0000000000000004"):
                self.assertNotIn(value, str(result))
            # A previous diagnostic export can signal discarded names
            # without supporting any claim about their positions.
            old, = load_survey(db, raw.replace(b"unzoned=", b"unused="), "1185")["coverage"]
            self.assertNotIn("unzoned", old)
            self.assertEqual(old["search"], "unverified_zone")
            # Real same-zone evidence must retain precedence.
            live, = load_survey(db, raw.replace(b"candidate=0", b"candidate=1"), "1185")["coverage"]
            self.assertEqual(live["search"], "observed_match")
            self.assertFalse(any(db.counts().values()))

    def test_unchecked_role_hints_cannot_become_a_negative_site_or_verified_variant(self):
        from scripts.ia_field.history import load_survey
        # A prior stage may have spent the entire reference budget. Keep
        # those rows out of both the checked variant and no-match counts.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=4,label="Kill wasps",
            rows=4,named=3,partial=1,sweeps=1,candidate=0,distant=0,uncheckedVariants=3}}}}'''
        with Catalog(self.path) as db:
            for bad in (b"true", b"3.5", b"4", b"-1", b"3,variants=1", b"3,candidate=1"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    data = raw.replace(b"candidate=0,", b"") if b"candidate" in bad else raw
                    load_survey(db, data.replace(b"uncheckedVariants=3", b"uncheckedVariants="+bad), "1185")
            scene, = load_survey(db, raw, "1185")["coverage"]
            self.assertEqual(scene["search"], "variant_unchecked")
            self.assertEqual(scene["uncheckedVariants"], 3)
            self.assertNotIn("variants", scene)
            self.assertFalse(any(db.counts().values()))

    def test_selected_hint_suppresses_false_site_without_creating_a_sighting(self):
        from scripts.ia_field.history import load_survey
        # The selected hostile appears in neither list. The only requested
        # unit is a bystander. No ID, label or position can enter stdout or
        # the rankable catalog from the independent selected snapshot.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stats={lists=2,batches=1},
          stages={{zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill wolves",
            rows=1,named=1,partial=0,sweeps=1,candidate=0,distant=0,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,
            noZone=0,wrongZone=0,unnamed=0,namedNoZone=0,namedWrongZone=0},
            selection={checks=2,listed=0,hints=2,listedHints=0,requests=0,sameName=0,noZone=0,
            example={name="Private Wolf",reason="subject",listed=false,zoneKnown=true,
            x=7131,y=2,z=5,px=7129,py=3,pz=5}}}}}}'''
        with Catalog(self.path) as db:
            result = load_survey(db, raw, "1185")
            stage, = result["coverage"]
            self.assertEqual(stage["search"], "selection_hint")
            self.assertEqual(stage["selection"], dict(checks=2, listed=0, hints=2, listedHints=0,
                requests=0, sameName=0, noZone=0, positioned=True, zoneKnown=True, exampleListed=False))
            self.assertNotIn("Private", str(result))
            self.assertNotIn("7131", str(result))
            self.assertEqual(result["observations"], 0)
            self.assertFalse(any(db.counts().values()))
            # Keep ordinary same-zone matches and legacy negative reviews.
            seen, = load_survey(db, raw.replace(b"candidate=0", b"candidate=1"), "1185")["coverage"]
            self.assertEqual(seen["search"], "observed_match")
            old, = load_survey(db, raw.replace(b"selection=", b"unknown="), "1185")["coverage"]
            self.assertNotIn("selection", old)
            self.assertEqual(old["search"], "no_candidate")
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})

    def test_bad_selection_counters_and_partial_examples_reject_the_whole_import(self):
        from scripts.ia_field.history import load_survey
        # The second stage accounts for two of three successful lists and
        # one requested ID. List membership and an independent batch may
        # disagree, but each has its own concrete denominator.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stats={lists=3,batches=2},
          stages={{zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=2,label="Kill wasps",
            rows=1,named=1,sweeps=1,candidate=0,distant=0,partial=0,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,
            noZone=0,wrongZone=0,unnamed=0,namedNoZone=0,namedWrongZone=0},
            selection={checks=1,listed=0,hints=0,listedHints=0,requests=1,sameName=0,noZone=0}},
          {zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill wolves",
            rows=1,named=0,partial=0,sweeps=1,candidate=0,distant=0,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,
            noZone=1,wrongZone=0,unnamed=0,namedNoZone=1,namedWrongZone=0},
            selection={checks=2,listed=1,hints=2,listedHints=1,requests=1,sameName=1,noZone=1,
            example={name="Private Wolf",reason="subject",listed=true,zoneKnown=false,
            x=7131,y=2,z=5,px=7129,py=3,pz=5}}}}}}'''
        with Catalog(self.path) as db:
            for old, new in ((b"listedHints=1", b"listedHints=0"), (b"hints=2", b"hints=3"),
                             (b"checks=2", b"checks=true"), (b"listed=1", b"listed=0.5"),
                             (b"checks=2", b"checks=3"), (b"batches=2", b"batches=1"),
                             (b"requests=1", b"requests=2"), (b"sameName=1", b"sameName=0"),
                             (b"noZone=1,", b"noZone=0,"), (b"sameName=1", b"sameName=2"),
                             (b"zoneKnown=false", b"zoneKnown=0"), (b"px=7129,", b""),
                             (b'="subject"', b'="candidate"'), (b"listed=true", b"listed=0"),
                             (b"listed=1,hints=2,listedHints=1", b"listed=0,hints=2,listedHints=0"),
                             (b"name=\"Private Wolf\"", b"name=\"\"")):
                with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                    load_survey(db, raw.replace(old, new), "1185")
            self.assertFalse(any(db.counts().values()))
            stages = load_survey(db, raw, "1185")["coverage"]
            self.assertEqual(stages[1]["selection"]["noZone"], 1)
            self.assertFalse(stages[1]["selection"]["zoneKnown"])
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})

    def test_invalid_missing_zone_evidence_cannot_write_an_earlier_site(self):
        from scripts.ia_field.history import load_survey
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=2,label="Kill wolves",
            rows=1,named=1,sweeps=1,candidate=0,distant=0},{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill faeries",
            rows=2,named=0,partial=0,sweeps=1,candidate=0,distant=0,positioned=0,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=0,
            noZone=2,wrongZone=0,unnamed=0,namedNoZone=2,namedWrongZone=0},
            unzoned={distinctIDs=2,limitedIDs=false,xz=2,xyz=2,farXZ=1,far3D=2,inside=1,
              checked=2,hints=0,variants=0,hintXYZ=0,hintInside=0,examples={}}}}}}'''
        with Catalog(self.path) as db:
            for key, bad in ((b"detail=", b"old="), (b"namedNoZone=2", b"namedNoZone=1"),
                             (b"distinctIDs=2", b"distinctIDs=0"), (b"limitedIDs=false", b"limitedIDs=true"),
                             (b"xz=2", b"xz=3"), (b"xyz=2", b"xyz=1"), (b"xyz=2,", b""),
                             (b"inside=1", b"inside=false"), (b"far3D=2", b"far3D=0"),
                             (b"variants=0", b"variants=1"), (b"hintInside=0", b"hintInside=1"),
                             (b"hintXYZ=0", b"hintXYZ=0.0"), (b"hints=0", b"hints=1"),
                             (b"checked=2", b"checked=3"), (b"examples={}", b"examples={{}}")):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    load_survey(db, raw.replace(key, bad), "1185")
            self.assertFalse(any(db.counts().values()))
            stages = load_survey(db, raw, "1185")["coverage"]
            self.assertEqual([s["search"] for s in stages], ["no_candidate", "unverified_zone"])
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})

    def test_invalid_detail_partition_cannot_write_an_earlier_scene(self):
        from scripts.ia_field.history import load_survey
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Kill beetles",
            rows=1,named=1,sweeps=1,candidate=0,distant=0},{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=4,label="Kill wasps",
            rows=4,named=0,partial=1,sweeps=2,candidate=0,distant=0,positioned=1,
            detail={noDetail=0,invalidDetail=0,noID=0,wrongID=0,player=1,
            noZone=1,wrongZone=0,unnamed=1,namedNoZone=1,namedWrongZone=0}}}}}'''
        with Catalog(self.path) as db:
            for key, bad in ((b"noID=0,", b""), (b"noDetail=0", b"noDetail=false"),
                             (b"wrongID=0", b"wrongID=-1"), (b"player=1", b"player=1.0"),
                             (b"unnamed=1", b"unnamed=0"), (b"partial=1,", b""),
                             (b"named=0,", b""), (b"namedNoZone=1", b"namedNoZone=2"),
                             (b"namedWrongZone=0", b"namedWrongZone=1"),
                             (b"positioned=1", b"positioned=1,unknownHeight=1"),
                             (b"positioned=1", b"positioned=1,variants=1")):
                with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                    load_survey(db, raw.replace(key, bad), "1185")
            self.assertFalse(any(db.counts().values()))
            stages = load_survey(db, raw, "1185")["coverage"]
            self.assertEqual([s["search"] for s in stages], ["no_candidate", "no_named_units"])
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})

    def test_only_the_scene_with_measurable_name_coverage_creates_a_failure(self):
        from scripts.ia_field.history import load_survey
        # One window can cross stages. A name seen in the next stage
        # cannot retroactively supply coverage for a player-only list.
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,rows={},
            counts={player=2,unrelated=1},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=4,
            label="Kill wasps",rows=1,named=1,sweeps=1,candidate=0,distant=0},{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=5,
            label="Kill beetles",rows=2,named=0,sweeps=2,candidate=0,distant=0}}}}'''
        with Catalog(self.path) as db:
            # Do not turn an inconsistent counter into evidence or write
            # the valid scene before validating the rest of the report.
            for invalid in (b"named=0.5", b"named=0,namedFarXZ=1", b"named=1,partial=2"):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    load_survey(db, raw.replace(b"named=0", invalid), "1185")
            self.assertFalse(any(db.counts().values()))
            result = load_survey(db, raw, "1185")
            self.assertEqual([v["search"] for v in result["coverage"]],
                             ["no_candidate", "no_named_units"])
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})

    def test_measured_hp_loss_before_first_sweep_is_not_negative_evidence(self):
        from scripts.ia_field.history import load_survey
        raw = b'''RiftTaxiJournal={version=2,discovery={version=1,events=true,
            stop="health_loss",stats={windowSeconds=60,elapsed=0.25,lists=0,rows=0},
            interruption={zone="z1",previousHealth=88,health=68,healthMax=100},
            rows={},stages={}}}'''
        with Catalog(self.path) as db:
            result = load_survey(db, raw, "1185")
            self.assertEqual(result["stop"], "health_loss")
            self.assertEqual(result["interruption"], dict(positioned=False, previousHealth=88,
                                                          health=68, healthMax=100))
            self.assertEqual(result["coverage"], [])
            for old, bad in ((b"previousHealth=88,", b""), (b"88", b"101"), (b"88", b"true"),
                             (b"68", b"88"), (b"68", b"90"), (b"68", b"0"),
                             (b"healthMax=100", b"healthMax=0"), (b"0.25", b"60"),
                             (b"health_loss", b"combat")):
                with self.subTest(old=old, bad=bad), self.assertRaises(ValueError):
                    load_survey(db, raw.replace(old, bad), "1185")
            self.assertEqual(db.counts()["failure"], 0)

    def test_empty_search_keeps_marker_and_measured_window_but_never_promotes_it(self):
        from scripts.ia_field.history import load_survey
        # Simulate an IA where the subject was never even listed. Preserve
        # evidence about recovery and height separately from the NPC ring.
        raw = b'''RiftTaxiJournal={version=2, discovery={version=1, events=false,
            stop="time_limit", stats={elapsed=60,windowSeconds=60,comparisons=8,diffNew=1,
            errors=0,overflows=0,timed=100,over250=5,over500=1},rows={},stages={{
            zone="z0000000800000003",quest="qFFFFFFFE00000002",slot=3,label="Disable devices #/#",
            total=6,rows=8,named=8,sweeps=1,candidate=0,distant=0,marker={
            x=20,y=4,z=5,radius=10,distance=22,elevation=2}}}}}'''
        with Catalog(self.path) as db:
            report = load_survey(db, raw, "1185")
            self.assertEqual(report["stop"], "time_limit")
            self.assertIs(report["events_supported"], False)
            self.assertEqual(report["cost"]["diffNew"], 1)
            self.assertEqual(report["cost"]["comparisons"], 8)
            self.assertEqual(report["cost"]["elapsed"], 60)
            self.assertEqual(report["slice_targets"], {"p95": True, "p99": True})
            self.assertEqual(report["coverage"][0]["search"], "no_candidate")
            marker = report["coverage"][0]["indicator"]
            self.assertEqual(marker, dict(horizontal=22, dy=2, radius=10, changed=False))
            self.assertEqual(db.reasons(), {"survey_no_candidate": 1})
            self.assertEqual(db.rank(STAGE, HERE, area=AREA, build="1185"), [])
            self.assertEqual(db.counts()["sighting"], 0)
            # The bounded row ring may have wrapped. A remaining stage
            # count still prevents treating plausible names as a blank site.
            variant = raw.replace(b"rows=8", b"rows=8,variants=2")
            scene, = load_survey(db, variant, "1185")["coverage"]
            self.assertEqual(scene["search"], "name_variant")
            for value in (b"9", b"0.5", b"true", b"-1"):
                with self.assertRaises(ValueError):
                    load_survey(db, variant.replace(b"variants=2", b"variants=" + value), "1185")
            for old, new in [(b"elapsed=60", b"elapsed=61"), (b'stop="time_limit"', b'stop="stray"'),
                             (b"over500=1", b"over500=9"), (b"elevation=2", b"elevation=true"),
                             (b"distance=22", b"distance=-1"), (b"events=false", b"events=1")]:
                with self.assertRaises(ValueError):
                    load_survey(db, raw.replace(old, new), "1185")
            partial = raw.replace(b"sweeps=1", b"sweeps=0").replace(b"over250=5", b"over250=6")
            partial = partial.replace(b"y=4,", b"").replace(b",elevation=2", b"")
            result = load_survey(db, partial, "1185")
            self.assertEqual(result["coverage"][0]["search"], "inconclusive")
            self.assertIsNone(result["coverage"][0]["indicator"]["dy"])
            self.assertFalse(result["slice_targets"]["p95"])
            self.assertEqual(db.counts()["failure"], 1)
            changed = raw.replace(b"marker={", b"changedMarker=true,marker={")
            self.assertTrue(load_survey(db, changed, "1185")["coverage"][0]["indicator"]["changed"])
            # A partial window stopped by switching display or identity
            # cannot justify recording a negative location either.
            for reason in (b"off", b"display", b"identity"):
                ended = raw.replace(b"time_limit", reason).replace(b"elapsed=60", b"elapsed=12.5")
                stage, = load_survey(db, ended, "1185")["coverage"]
                self.assertEqual(stage["search"], "inconclusive")
                self.assertEqual(db.counts()["failure"], 1)
            # A patrol can reach a stationary observer before the minute
            # ends. An incomplete search is not a negative training site.
            for reason, hp in ((b"combat", b"90"), (b"player_down", b"0")):
                ended = raw.replace(b"time_limit", reason).replace(b"elapsed=60", b"elapsed=12.5")
                point = (b'interruption={health='+hp+b',healthMax=100,zone="z1",x=12,y=3,z=14},')
                ended = ended.replace(b"stats={", point+b"stats={")
                result = load_survey(db, ended, "1185")
                self.assertEqual(result["stop"], reason.decode())
                self.assertEqual(result["cost"]["elapsed"], 12.5)
                self.assertEqual(result["coverage"][0]["search"], "inconclusive")
                self.assertEqual(result["interruption"], {"positioned": True, "health": int(hp),
                                                         "healthMax": 100})
                self.assertEqual(db.counts()["failure"], 1)
                for invalid in (ended.replace(point, b""), ended.replace(b"y=3,", b""),
                                ended.replace(b"healthMax=100", b"healthMax=0"),
                                ended.replace(b"elapsed=12.5", b"elapsed=60"),
                                ended.replace(reason, b"time_limit").replace(b"elapsed=12.5", b"elapsed=60")):
                    with self.assertRaises(ValueError):
                        load_survey(db, invalid, "1185")
            interrupted = raw.replace(b"errors=0", b"errors=1").replace(b"time_limit", b"error")
            self.assertEqual(load_survey(db, interrupted, "1185")["stop"], "error")
            overflow = raw.replace(b"overflows=0", b"overflows=2")
            self.assertEqual(load_survey(db, overflow, "1185")["cost"]["overflows"], 2)
            # Never attribute a failed search to a moving marker or a
            # failed collection. No extra negative site should be created.
            self.assertEqual(db.counts()["failure"], 1)

    def test_prepared_stage_reuses_only_history_and_recomputes_current_range(self):
        from unittest.mock import patch
        with Catalog(self.path) as db:
            db.sighting(note())
            db.sighting(note(point=(28, 2, 3)))
            def shortlist(here=HERE):
                return db.rank(STAGE, here, build="1185", area=AREA, limit=1)
            first, = shortlist()
            with patch.object(Note, "read", side_effect=AssertionError("reloaded same stage")):
                second, = shortlist((27, 2, 3))
            self.assertNotEqual(first.note.point, second.note.point)
            self.assertEqual(second.spatial, 1)
            db.sighting(note(point=(11, 2, 3)))
            self.assertEqual(shortlist()[0].spatial, 10)
            self.assertEqual(db.rank(STAGE, HERE, area=AREA, build="1183"), [])
            self.assertEqual(shortlist()[0].spatial, 10)
            db.forget_stage()
            with patch.object(Note, "read", wraps=Note.read) as read:
                self.assertEqual(shortlist()[0].spatial, 10)
                self.assertEqual(read.call_count, 3)

    def test_near_but_out_of_area_never_outranks_an_in_circle_site(self):
        with Catalog(self.path) as db:
            db.sighting(note(point=HERE))
            db.sighting(note(point=(30, 2, 5)))  # exactly on the boundary
            first, last = db.rank(STAGE, HERE, build="1185", area=AREA)
            self.assertEqual(first.limit, "unchecked")
            self.assertEqual(last.limit, "outside_indicator")
            self.assertEqual(last.note.point, HERE)
