"""Check the packaged Lua add-on and Python controller as a pair, offline.

Run python -I -B tests/check_live_addon.py LUPA_DIRECTORY [INSTALLED_WHEEL_DIR].
CI uses the current interpreter's site-packages. The optional staging path
serves isolated local wheel installs. The synthetic Lua client, paired
field model and test helpers come from the checkout. No user data,
game UI, native inputs or network calls.
"""
import os
from pathlib import Path
import runpy
import sys
import sysconfig


def check_map(mapping, harness):
    """Read actual compiled data with the installed Lua, without a profile on disk."""
    from rift_taxi.ia.map_profile import compile_profile
    taxi, sample, area = mapping.execute(harness.with_name("live_map.lua").read_text(encoding="utf-8"))
    fixtures = runpy.run_path(str(harness.with_name("test_ia_map_profile.py")))
    doc = fixtures["example"]()
    label = 'Épreuve "}; error("injection") -- 1/5'
    doc["stages"][0]["stage"].update(slot="3", label=label)
    doc["departures"] = [dict(zone=doc["stages"][0]["stage"]["zone"], point=[800, 10, 0])]
    raw = compile_profile(fixtures["encode"](doc))
    mapping.execute(raw, None, taxi)
    mapping.execute("""
        local taxi,sample,area,label=...
        local circles={area(-35,10,54),area(30,10)}
        taxi.invalidate()
        local plain=sample(circles,{text=label,slot=3}).map
        assert(plain.marker.x==30 and plain.cautions==0 and not plain.lead)
        local mapped=sample(circles,{text=label,slot="3"}).map
        assert(mapped.marker.x==-35 and mapped.ground=="band" and mapped.cautions==1)
        assert(mapped.lead.x==-34 and not mapped.lead.y and mapped.lead.source=="map")
        assert(sample(circles,{x=800,text=label,slot="3"}).departure)
        assert(not sample(circles,{x=500,text=label,slot="3"}).departure)
    """, taxi, sample, area, label)


def main() -> None:
    if not __debug__ or not sys.flags.isolated or len(sys.argv) not in (2, 3):
        raise RuntimeError("use -I with assertions enabled, Lupa path and optional staging path")
    installed = Path(sys.argv[2] if len(sys.argv) == 3 else sysconfig.get_path("purelib")).resolve()
    harness = Path(__file__).resolve().with_name("live_addon.lua")
    if installed == harness.parent.parent:
        raise RuntimeError("use an installed wheel, not the checkout")
    # Apply the command-line isolation check and bind Taxi to the
    # installed package before adding any checkout-only test helpers.
    isolate = runpy.run_path(str(harness.with_name("check_local_runtime.py")))
    attempted = isolate["forbid_external_calls"]()
    sys.path[:0] = [str(installed), str(Path(sys.argv[1]).resolve())]
    from lupa.lua51 import LuaRuntime
    import rift_taxi
    from rift_taxi.ia.link import Frame, Kind, LENGTH, Source
    from rift_taxi.ia.navigation import Move
    from rift_taxi.ia.policy import Click, Pilot, permits
    from rift_taxi.ia.screen import Layout

    assert Path(rift_taxi.__file__).resolve().parent.parent == installed
    os.chdir(installed)
    mapping = LuaRuntime(register_eval=False, register_builtins=False)
    check_map(mapping, harness)
    experience = LuaRuntime(register_eval=False, register_builtins=False)
    experience.execute(harness.with_name("live_experience.lua").read_text(encoding="utf-8"))
    # A separate VM keeps synthetic availability events and ID reuse out of
    # the paired controller harness. Both read precisely the installed Lua.
    discovery = LuaRuntime(register_eval=False, register_builtins=False)
    saved_study, rosters, harvest, prop, smash, intrepid_book = discovery.execute(
        harness.with_name("live_discovery.lua").read_text(encoding="utf-8"))
    assert "privateID" not in saved_study
    # Compare API counts and missed-event recovery using the installed
    # add-on. Wall-clock targets are measured separately on a named host.
    study = LuaRuntime(register_eval=False, register_builtins=False)
    workload = harness.parent.parent/"scripts"/"ia_field"/"bench_discovery.lua"
    make_trial = study.execute(workload.read_text(encoding="utf-8"))
    study.execute(harness.with_name("discovery_benchmark.lua").read_text(encoding="utf-8"), make_trial)
    # Execute the same entry points the game loads. Preserve the original
    # packets including header, flags, byte order and checksum.
    scenario = harness.with_name("live_encounter.lua")
    lua = LuaRuntime(register_eval=False, register_builtins=False)
    # The fake clients share the same local public API doubles and real
    # installed add-on. Keep the terrain entry point's three returns intact.
    fixtures = "\n".join(harness.with_name(name).read_text(encoding="utf-8") for name in
                         ("live_addon.lua", "live_rotation.lua", "live_tasks.lua", "live_supplies.lua",
                          "live_fieldwork.lua"))
    archived, supplies, fieldwork, samples, frames, start = lua.execute(
        fixtures + "\nlocal function encounters()\n" + scenario.read_text(encoding="utf-8")
        + "\nend\nreturn historyForPython, beginSupplies, beginFieldwork, encounters()")
    # Exercise both retention limits through the actual packaged model
    # and the inert Python reader. Reloading must retain keys and places.
    from rift_taxi.ia.journal import evidence, literal
    assert archived is not None, "no completion journal from Lua"
    initial, restored = (archived[i].encode("utf-8") for i in (1, 2))
    assert len(literal(initial)["changes"]) == 192
    from rift_taxi.ia import locations
    crowded = literal(archived[3].encode("utf-8"))
    points = list(locations.changes(crowded, "a"*64))
    assert len(points) == 192 and len(crowded["completions"]) == 128
    assert points[0][-1]["map"]["limited"] and len(points[-1][-1]["map"]["areas"]) == 32
    visits, descriptions = evidence(initial)
    assert len(visits) == len(set(v[0] for v in visits)) == 128
    assert len(descriptions) == 192 and evidence(restored)[0] == visits
    for i, visit in enumerate(visits, 4):
        entry = visit[-1]
        assert entry["quest"] == f"q{i:016x}"
        assert entry["firstStage"]["feet"] == [i, 0, 2]
        assert entry["lastStage"]["marker"] == [i+10, None, 6, 2]
        assert entry["finishFeet"] == [i+1, 0, 2]
        assert entry["experience"]["first"]["at"] == i
        assert entry["experience"]["finish"]["accumulated"] == 107
        assert entry["experience"]["follow"]["accumulated"] == 115
    print("Packaged IA journal preserved 128 visits through reload and inert import")
    expected = {"search": 7, "interact": 8, "decorate": 8, "decorateStarted": 8,
                "attack": 1, "defend": 1,
                "recovery": 9, "hurtDefense": 9, "tool": 10, "travel": "W", "escort": "W",
                "interactEdge": "W", "toolEdge": "W", "beyond": "W", "within": None,
                "refused": "W", "complete": None}
    assert set(samples.keys()) == set(expected)
    for name, command in expected.items():
        packet = samples[name]
        assert len(packet) == LENGTH
        frame = Frame.decode(bytes(packet[i] for i in range(1, LENGTH+1)))
        pilot = Pilot()
        action = pilot.choose(frame, 1.)
        if name == "refused":
            # Corroborate on another publication before advancing.
            from dataclasses import replace
            assert action is None and frame.range_refused and not frame.action and not frame.outside_reach
            frame = replace(frame, sequence=frame.sequence+1, clock=frame.clock+10)
            action = pilot.choose(frame, 1.1)
        if name == "within":
            assert action is None and not frame.action and frame.range_edge and not frame.outside_reach
        elif command is None:
            assert action is None and frame.kind == Kind.IDLE and frame.finished and frame.completed
        else:
            assert permits(frame, action), (name, frame, action)
            if isinstance(command, int):
                assert isinstance(action, Click) and action.button == command, (name, frame, action)
            else:
                assert isinstance(action, Move) and action.key == command, (name, frame, action)
        if name == "defend":
            assert frame.source == Source.ATTACKER and frame.combat and frame.secure
        if name in ("decorate", "decorateStarted"):
            assert frame.source == Source.INTERACTION and frame.kind == Kind.OPERATE
            assert (frame.done, frame.total) == (0, 11) and not frame.combat
            assert frame.other_objectives_clear is (name == "decorate")
        if name == "beyond":
            assert frame.range_edge and frame.outside_reach and not frame.action
        if name == "escort":
            assert frame.following and not frame.can_target and frame.kind == Kind.ESCORT
        if name.endswith("Edge"):
            # The exact client distance was legal, but the protocol
            # rounded it outward. Require movement before a close click.
            assert frame.destination and not frame.action

    # Confirm real button geometry on the UIParent, including the two
    # controls below the grid. Python's centers must not land on the link.
    layout = Layout(0, 0, 1920, 1080)
    for number in range(1, 11):
        control = frames[f"RiftTaxiAction{number}"]
        center = layout.control(number)
        assert abs(control.left + control.width/2-center[0]) <= 1
        assert abs(control.top + control.height/2-center[1]) <= 1
        assert not layout.on_link(center)
    toggle, grid = frames.RiftTaxiLink, frames.RiftTaxiGrid
    assert layout.on_link((toggle.left+toggle.width/2, toggle.top+toggle.height/2))
    assert layout.grid == (grid.left, grid.top, grid.width, grid.height)
    print(f"Packaged adventure link passed for {len(expected)} decisions and 10 controls")

    # Reuse test doubles only after importing the installed product.
    # The current working directory contains the package, not the tests.
    sys.path.insert(0, str(harness.parent))
    from paired_adventure import check_encounters, check_fieldwork, check_supplies
    check_encounters(start)
    check_supplies(supplies)
    check_fieldwork(fieldwork)
    # Append developer helpers last. The import of rift_taxi above
    # permanently binds its regular package to the installed wheel.
    sys.path.append(str(harness.parent.parent))
    # Round-trip the actual survey ring through a synthetic saved literal,
    # the bounded data parser and the installed SQLite implementation.
    import tempfile
    from scripts.ia_field.history import load_survey
    from rift_taxi.ia.catalog import Catalog
    with tempfile.TemporaryDirectory() as tmp, Catalog(Path(tmp)/"study.sqlite") as db:
        # Both readings came through the installed save callback. Neither
        # the host's current time nor the file modification time participates.
        from rift_taxi.ia import results
        before, after = Path(tmp)/"before.lua", Path(tmp)/"after.lua"
        before.write_bytes(archived[4].encode("utf-8"))
        after.write_bytes(archived[5].encode("utf-8"))
        saved = results._load(after, before)
        assert not saved["events"]
        assert saved["savedWindow"] == dict(seconds=60, xpGained=24, xpPerMinute=24)
        # A death on the return trip can happen without a quest finish.
        after.write_bytes(archived[6].encode("utf-8"))
        record = results._load(after)
        assert not record["events"] and "credit" not in record
        incident = record["postIADeath"]
        assert incident["afterIA"]["quest"] == "q0000000300000004"
        assert incident["returnedHurt"]["health"] == 87
        assert incident["down"]["feet"] == [75, 0, 2]
        assert incident["alive"]["feet"] == [40, 0, 2]
        assert incident["home"]["feet"] == [88, 0, 2]

        review = load_survey(db, saved_study.encode("utf-8"), "synthetic")
        # Both offline consumers must agree on the same actual Lua book.
        # The command summary is aggregate-only. The private projection
        # retains observed feet even with no active quest at save time.
        from rift_taxi.ia import survey_record
        import hashlib
        # The same ten calls and zero rows once collapsed these five
        # rosters into one outcome. Check the real Lua serialization in
        # both installed consumers, including exact multi-frame sizes.
        for name, shape in (("empty", "empty"), ("player", "player only"),
                            ("one", "1 numeric key"), ("both", "player + 1 numeric key"),
                            ("many", "130 numeric keys")):
            data = rosters[name].encode("utf-8")
            aggregate, = load_survey(db, data, "synthetic")["coverage"]
            _, _, archive = survey_record.extract(literal(data), hashlib.sha256(data).hexdigest())
            stored, = archive["stages"]
            assert aggregate["search"] == stored["search"] == "no_rows"
            assert aggregate.get("roster"), "roster diagnostics lost during import"
            assert aggregate["roster"] == stored["roster"]
            assert [r["shape"] for r in stored["roster"]] == [shape]*10
            assert not stored["rosterLimited"] and not archive["samples"]
        print("Five roster shapes distinguished with unchanged scan budgets")
        # Broad-area, healthless objects remain private leads. A fresh
        # detail can resolve the zone without clearing action safeguards.
        for kind, name, book in (("harvest", "Meadow Iris", harvest), ("prop", "Sealed Keg of Apples", prop),
                                 ("prop", "Enchanted Vessel", smash)):
            raw = book.encode("utf-8")
            public, = load_survey(db, raw, "synthetic")["coverage"]
            _, _, archive = survey_record.extract(literal(raw), hashlib.sha256(raw).hexdigest())
            record, = archive["stages"]
            assert public["search"] == record["search"] == kind + "_hint"
            assert public["zoneRetry"]["confirmed"] == 1 and name not in str(public)
            assert public[kind]["hints"] == 2 and not archive["samples"]
            example, = record[kind]["examples"]
            assert example["name"] == name and example["xyz"] == [175, 10, 0] and example["zoneKnown"]
            assert example["marker"] == [200, 3, 0, 60]
        # Replay the offline field guide against the actual companion. An
        # unlisted prop in the second circle must stay a private clue, even
        # when a later detail fills in the zone.
        from rift_taxi.ia import hammerknell
        titles = {
            "operate": ("A Light to Read By", "Countering the Countermeasures",
                        "Not Entirely Stable", "Restored Glory"),
            "collect": ("Tome Raider", "Lost Treasures of Hammerknell",
                        "They Don't Make Them Like This Anymore!", "Dark Idolatry",
                        "You Don't Want to Know What's in the Box"),
            "destructible": ("An End to the Pain", "Revoking the Abyssal Claim", "Unholy Growths"),
        }
        variants = [(case.title, case.lines[0].instruction, mode, case.lines[0].names[0])
                    for mode, names in titles.items() for case in hammerknell.CASES if case.title in names]
        assert len(variants) == 15
        variants.append(("Seeds of Destruction", "Destroy the Seeds of Destruction in The Heart of Darkness",
                         "destructible", "Seed of Destruction"))
        for title, label, mode, name in variants:
            raw = intrepid_book(title, label, mode, name).encode("utf-8")
            digest = hashlib.sha256(raw).hexdigest()
            _, _, archive = survey_record.extract(literal(raw), digest)
            stage, = archive["stages"]
            example, = stage["prop"]["examples"]
            assert stage["search"] == "prop_hint" and not archive["samples"]
            assert example["name"] == name and example["zoneKnown"] and example["xyz"] == [175, 10, 0]
            assert example["marker"] == [200, 3, 0, 60]
        raw = saved_study.encode("utf-8")
        _, _, private = survey_record.extract(literal(raw), hashlib.sha256(raw).hexdigest())
        assert private["addonVersion"] == review["addonVersion"]
        assert private["stop"] == "off" and private["cost"]["elapsed"] == 12
        assert review["coverage"][0]["observer"] == dict(samples=2, firstMs=0, lastMs=200,
                                                         areas=1, limited=False)
        assert all(s["context"] is None for s in private["stages"])
        assert private["stages"][0]["observer"]["last"]["xyz"] == [0, 10, 0]
        assert private["stages"][0]["entryAreas"] == [[211.81, 115.66, 0, 50]]
        assert private["stages"][2]["observer"]["first"]["elapsedMs"] == 12000
        assert private["stages"][2]["observer"]["last"] is None
        assert "syntheticOwner" not in str(private) and "privateID" not in str(private)
        assert review["repeat_sightings"] == 1 and review["coverage"][0]["namedFar3D"] == 2
        assert review["coverage"][0]["search"] == "observed_match"
        for stage in review["coverage"][:2]:
            assert len(stage["detail"]) == 10 and not any(stage["detail"].values())
        # Keep the zone-less example inside its private source journal.
        # Neither the command result nor the queryable catalog gets a
        # location, name or rejection for this last scene.
        missing = review["coverage"][2]
        assert missing["search"] == "unverified_zone" and missing["named"] == 0
        assert missing["unzoned"] == dict(distinctIDs=1, limitedIDs=False, xz=1, xyz=1, farXZ=1,
                                         far3D=1, inside=1, checked=1, hints=1, variants=1, hintXYZ=1,
                                         hintInside=1, examples=1)
        assert "Faerie Warden" in saved_study and "Faerie Warden" not in str(review)
        assert missing["selection"] == dict(checks=1, listed=1, hints=1, listedHints=1, requests=1,
                                           sameName=1, noZone=1, positioned=True, zoneKnown=False,
                                           exampleListed=True)
        assert "privateID" not in saved_study and "privateID" not in str(review)
        assert review["coverage"][0]["indicator"] == dict(
            horizontal=211.81, dy=105.66, radius=50, changed=False)
        assert db.counts()["sighting"] == 1 and not db.counts()["interaction"]
        assert review["coverage"][1]["search"] == "name_variant"
        assert review["coverage"][1]["variants"] == 1
        assert db.reasons() == {"name_variant": 1} and not db.counts()["failure"]
        print("Bounded survey, API comparisons and inert history import passed")
    from paired_adventure import check_field
    check_field(lua, start)
    assert not attempted, attempted


if __name__ == "__main__":
    main()
