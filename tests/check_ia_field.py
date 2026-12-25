"""Pair the local IA controller and add-on on the retained Watch field.

From Taxi with a trusted Lupa 2.9 test installation, run
python -I -B tests/check_ia_field.py --lupa LIB --watch ARTIFACTS --report run1
Add --installed WHEEL_ROOT to check a staged package, --journal SAVED_COPY
for a literal ability book, --den-run RECORDING for the private three-den
survey, and --matrix for all heading, speed, reach and turn variations.
--compare-matrix also repeats each case without supplying a map to Taxi.
--compare-facing repeats combat courses with a client-side direction test.
--stationary-facing runs that comparison with the simulated self-only reader.
--sight uses the installed visibility layer in place of the field planner.
The simulated client still builds its own collider from the source data.
Only a new report under Taxi's ignored artifacts/ia-field is written.
The game, native devices, network and sibling code are never opened.
"""
from __future__ import annotations

import argparse
from contextlib import chdir
import hashlib
from pathlib import Path
import runpy
import sys

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent


def _digest(runtime):
    """Fingerprint the actual policy, add-on and test code, not private paths."""
    sha = hashlib.sha256()
    sources = ((runtime/"rift_taxi/ia", "*.py"), (runtime/"rift_taxi/addon/RiftTaxi", "*.*"),
               (runtime/"rift_taxi", "release_supervisor.py"), (runtime/"rift_taxi", "ability_facing.py"),
               (TESTS, "live_*.lua"),
               (TESTS, "check_ia_field.py"), (ROOT/"scripts", "pack_planner_geometry.py"),
               (ROOT/"scripts", "pack_adventure_objects.py"),
               (ROOT/"scripts/ia_field", "*.py"), (ROOT/"scripts/ia_field", "review.html"),
               (runtime/"rift_taxi", "adventure_layers.py"), (runtime/"rift_taxi", "contracts.py"))
    for folder, pattern in sources:
        for file in sorted(folder.glob(pattern)):
            sha.update(file.name.encode()+b"\x00"+hashlib.sha256(file.read_bytes()).digest())
    return sha.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Check Instant Adventures offline on the Watch field.")
    parser.add_argument("--watch", type=Path, required=True, help="retained RiftWorld artifacts root")
    parser.add_argument("--lupa", type=Path, required=True, help="trusted Python path containing Lupa 2.9")
    parser.add_argument("--installed", type=Path, default=ROOT, help="optional installed wheel root")
    parser.add_argument("--journal", type=Path, help="optional local RiftTaxiJournal copy, parsed as data only")
    parser.add_argument("--report", help="new directory name inside artifacts/ia-field")
    parser.add_argument("--den-run", type=Path, help="optional verified three-den attempt directory")
    parser.add_argument("--matrix", action="store_true", help="also vary heading, reach, speed and turn convention")
    parser.add_argument("--compare-matrix", action="store_true",
                        help="run the matrix both with and without terrain guidance")
    parser.add_argument("--compare-facing", action="store_true",
                        help="also reject attacks outside a simulated 120-degree forward cone")
    parser.add_argument("--stationary-facing", action="store_true",
                        help="also run the cone test with simulated stationary readings and require correct aim")
    parser.add_argument("--sight", action="store_true",
                        help="test Taxi's installed private sight layer against original posed obstacles")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("run with python -I -B and assertions enabled")

    # Perform the same local-only check as the installed add-on tests.
    # Bind Taxi to exactly the specified package before adding helpers.
    attempted = runpy.run_path(str(TESTS/"check_local_runtime.py"))["forbid_external_calls"]()
    runtime = args.installed.resolve(strict=True)
    sys.path[:0] = [str(runtime), str(args.lupa.resolve(strict=True))]
    from lupa.lua51 import LuaRuntime
    import rift_taxi
    from rift_taxi.ia.installation import version
    if Path(rift_taxi.__file__).resolve().parent.parent != runtime:
        parser.error("wrong Taxi package loaded")
    sys.path.append(str(ROOT))
    from scripts.ia_field.book import MAX_BYTES, read_book
    from scripts.ia_field.den import load_den, posed_field
    from scripts.ia_field.review import probes, publish
    from scripts.ia_field.scenarios import (CAMP, DOUSE, HUNT, SUPPLIES, PROFILES, Case, Profile,
                                            exercise, facing_passed, matrix)
    from scripts.ia_field.watch import load_watch

    book = None
    if args.journal:
        with args.journal.open("rb") as stream:
            book = read_book(stream.read(MAX_BYTES+1))
    print("RIFT Taxi / IA field check / offline only", flush=True)
    field, source = load_watch(args.watch)
    print(f"Watch  {source['terrainFaces']:,} ground faces   {source['obstacleFaces']:,} obstacle faces")
    fields = {CAMP: field, HUNT: field, DOUSE: field, SUPPLIES: field}
    scenes = {}
    outline_client = None
    den_source = None
    if args.den_run:
        links = ROOT/"artifacts/route-planner/links"
        den_field, den_course, den_source = load_den(args.den_run, links)
        if args.sight:
            outline_client = den_field
            den_field, den_source["posedIndexSha256"] = posed_field(outline_client, links)
        fields[den_course] = den_field
        print(f"Dens   {den_source['sampleCount']:,} earlier position checks   "
              f"{den_source['rejectedReadyLines']}/{den_source['firstReadyLines']} "
              "earlier ready sight lines blocked in outline model")
    if args.sight:
        from rift_taxi.ia import sight_map
        from rift_taxi.ia.link import fingerprint
        from rift_taxi.ia.sight import Scene

        # The fixtures use a fictional zone identifier in Lua. Admit
        # the two real source neighborhoods here. Give the driver only
        # their numerical data and the synthetic client's own zone.
        for course, surface in fields.items():
            if surface in scenes:
                continue
            zone = "z00000013CAF21BE3" if course.mode == "den" else "z487C9102D2EA79BE"
            x, z = course.points[0]
            layer = sight_map.load(fingerprint(zone), (x, surface.terrain.height((x, z)), z))
            scenes[surface] = Scene(layer.cell, layer.faces)
        print("Local sight", sight_map.PIN, flush=True)
    if book:
        print(f"Retained {book.calling}  {len(book.abilities)} unambiguous abilities")
    # Only execute the trusted test harness and the bundled Lua files.
    # Never concatenate a local journal, player string or map payload.
    lua = LuaRuntime(register_eval=False, register_builtins=False)
    lua.globals().print = lambda *args: None
    with chdir(runtime):
        _, _, begin = lua.execute("\n".join((TESTS/file).read_text("utf-8")
                                         for file in ("live_addon.lua", "live_supplies.lua", "live_encounter.lua")))
    data = dict(schema="taxi.ia-field/1", source=source, denSource=den_source, gameInputSent=False,
                classification="OFFLINE_IA_MODEL_ONLY", addon=version(), stationaryFacing=args.stationary_facing,
                codeSha256=_digest(runtime), bookSha256=book.sha256 if book else None,
                runs=[], matrix=[], checks=[], comparisons=[], unmappedMatrix=[], probes={},
                facingRuns=[], facingMatrix=[], facingComparisons=[], facingUnmappedMatrix=[])
    if args.sight:
        data.update(sightPin=sight_map.PIN, outlineComparisons=[])

    def check(case, group, *, mapped=True, facing=False):
        """Keep failures visible. No favorable selection from the matrix."""
        detail = not group.lower().endswith("matrix")
        surface = fields[case.course]
        result = exercise(lua, begin, surface, case, book=book, mapped=mapped,
                          sight=scenes.get(surface) if mapped else None,
                          details=detail, require_facing=facing, stationary=facing and args.stationary_facing)
        data[group].append(result)
        qualified = facing_passed(result) if facing and mapped else result["passed"]
        if detail or (mapped and not qualified):
            status = "pass" if result["passed"] else "recovered" if result["participated"] else "stop"
            tag = case.control or case.profile.label
            label = ("sight" if args.sight else "map") if mapped else "no map"
            if facing:
                label += " + facing"
            reason = "" if result["passed"] else "   "+result["reason"]
            print(f"{case.course.name:5} {tag:9} {label:6} {status:9}  {result['seconds']:7.2f}s  "
                  f"{result['observedSteps']}/{case.course.steps} steps  {result['forwardPresses']:2} W presses"
                  f"  {result['runningTurns']:2} running turns{reason}", flush=True)
        # Only attacks have a directional challenge. Recreate the
        # client, controller and release ledger from scratch each time.
        if ((args.compare_facing or args.stationary_facing) and not facing
                and not case.control and case.course.mode != "douse"):
            check(case, "facing"+group[0].upper()+group[1:], mapped=mapped, facing=True)

    profiles = ((Profile.retained(book),)+PROFILES) if book else PROFILES
    if outline_client:
        # Change the client, not the controller. A filled convex outline
        # can block a line through a real gap. Require participation and
        # release even when the models disagree. Report all rejections.
        for profile in profiles:
            result = exercise(lua, begin, outline_client, Case(den_course, profile),
                              book=book, sight=scenes[den_field], stationary=args.stationary_facing,
                              require_facing=args.stationary_facing or args.compare_facing)
            data["outlineComparisons"].append(result)
    for course, surface in fields.items():
        data["probes"][course.name] = probes(surface, course)
        for profile in profiles:
            check(Case(course, profile), "runs")
            if profile.spell is None or (profile == PROFILES[4] and course.mode == "den"):
                check(Case(course, profile, rate=-2.4), "runs")
            if profile.spell is None or profile in (PROFILES[0], PROFILES[2]):
                check(Case(course, profile), "comparisons", mapped=False)
    for mode in ("switch", "withhold"):
        check(Case(CAMP, PROFILES[0], control=mode), "checks")
    check(Case(DOUSE, PROFILES[0], control="missing"), "checks")
    if args.matrix or args.compare_matrix:
        for course in fields:
            cases = list(matrix(course, book))
            for i, case in enumerate(cases, 1):
                check(case, "matrix")
                if args.compare_matrix:
                    check(case, "unmappedMatrix", mapped=False)
                if i % 24 == 0:
                    print(f"{course.name}  {i}/{len(cases)} variations checked", flush=True)

    assert not attempted, attempted
    for group in ("runs", "matrix", "checks", "comparisons", "unmappedMatrix",
                  "facingRuns", "facingMatrix", "facingComparisons", "facingUnmappedMatrix"):
        rows = data[group]
        if rows:
            clean = sum(r["passed"] for r in rows)
            if group == "checks":
                print(f"checks         {clean}/{len(rows)} stopped as expected")
            else:
                print(f"{group:14} {sum(r['participated'] for r in rows)}/{len(rows)} "
                      f"completed, {clean} clean")
    # Unmapped trials are a comparison, not a requirement to collide.
    # Failure to release in ANY trial, including comparisons, is fatal.
    # Preserve the clean reference checks. Additional directional
    # comparisons must recover every rejected turn with personal effects
    # and no terrain contacts when supplied a terrain guide.
    data["verified"] = (all(r["passed"] for key in ("runs", "matrix", "checks") for r in data[key])
                        and all(facing_passed(r) for group in ("facingRuns", "facingMatrix")
                                for r in data[group])
                        and all(r["released"] and not r["gameInputSent"] and r["plans"] == 0
                                for group in ("comparisons", "unmappedMatrix", "facingComparisons",
                                              "facingUnmappedMatrix") for r in data[group]))
    if args.sight:
        extra = data["outlineComparisons"]
        data["verified"] &= all(r["participated"] and r["released"] and not r["gameInputSent"]
                                and (not args.stationary_facing or not r["directionRejections"])
                                for r in extra)
        if extra:
            print("Dens outline comparison", sum(r["participated"] for r in extra), "of", len(extra),
                  "completed,", sum(r["rejectedEffects"] for r in extra), "rejected effects")
    if args.stationary_facing:
        # Unmapped runs can still hit real geometry. Require personal
        # participation through completion and zero directional refusals.
        comparisons = data["facingComparisons"]+data["facingUnmappedMatrix"]
        data["verified"] &= all(r["participated"] and not r["directionRejections"] for r in comparisons)
        cases = data["facingRuns"]+data["facingMatrix"]+comparisons
        print("Stationary reader", len(cases), "cases,",
              sum(r["directionRejections"] for r in cases), "directional refusals,",
              sum(r["forwardPresses"] for r in cases), "forward presses")
    if args.report:
        root = ROOT/"artifacts"
        if root.resolve() != root:
            raise ValueError("redirected artifacts directory")
        root.mkdir(exist_ok=True)
        print(publish(root, args.report, data))
    print("Only modeled outcomes. No live collision, safety or game credit verified.")
    return 0 if data["verified"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, ImportError) as exc:
        raise SystemExit(f"IA field check stopped. {exc}") from exc
