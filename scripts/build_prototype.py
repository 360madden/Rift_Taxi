"""Build LEGION's private, self-contained planner window and editable examples.

Run python -B -m scripts.build_prototype from the Taxi root after changing
planner assets. Only the generated RiftTaxiPrototype.html is replaced.
Opening it as a normal local file keeps the standard static editor. The
desktop launcher supplies the separate, offline Python rehearsal binding.
"""
import json
import os
from pathlib import Path
import tempfile

from rift_taxi import blocked_trial, route_editor, route_plan
from rift_taxi.route_surface import RouteSurface
from scripts import check_chain_patrol as chain
from scripts import adventure_hubs, adventure_landmarks, adventure_links, adventure_trails
from scripts import obsidian_trail, tree_examples, zone_crossing, zone_trails
from scripts.check_switchback_patrol import plan as short_patrol


FOLDER = Path(__file__).resolve().parents[1] / "artifacts" / "route-planner"


def examples(data, surface):
    """Make sample routes from mapped heights, independent of user files."""
    starter = short_patrol(data, surface)
    starter["name"] = "Silverwood patrol"
    coords = ((7151, 3056), (7163, 3045), (7170, 3041), (7184, 3048),
              (7197, 3051), (7204, 3049), (7216, 3038))
    names = ("West trail", "Approach", "North bend", "Guard post",
             "Low road", "East bend", "Lookout")
    for point, (x, z), name in zip(starter["points"], coords, names, strict=True):
        point.update(name=name, xyz=[x, surface.height_at(x, z), z])

    full = chain.plan(data, surface)
    split = chain.rounded(full, surface)
    split["name"] = "Two mountain posts"
    split["points"].insert(17, dict(name="Halfway post", xyz=[7167, surface.height_at(7167, 3045), 3045],
                                    kind="hard_stop", action="fight", radius=4))
    single = dict(schema=blocked_trial.SCHEMA, plan=full, firstGuide=2, lastGuide=17, mode="four")
    double = dict(schema=blocked_trial.SCHEMA, plan=split, firstGuide=2, lastGuide=17, mode="three",
                  extraDamage=True, additionalSections=[dict(firstGuide=19, lastGuide=34)])
    for doc in (single, double):
        blocked_trial.loads_trial(json.dumps(doc).encode())
    return route_plan.validate_plan(starter), [single, double]


def build():
    data = route_editor._map(FOLDER)
    if not data["alternatingTriangles"]:
        raise ValueError("Install the verified private planner terrain first.")
    surface = RouteSurface(data)
    starter, trials = examples(data, surface)
    journey = zone_crossing.plan(data, surface)
    trails = zone_trails.plans(data, surface, journey, starter=starter)
    # Check the entire ground footprint on these trials. The original
    # Guardian deck routes above deliberately use the bridge surface.
    regional = adventure_trails.plans(data, surface, footprints=True)
    regional.extend(adventure_trails.connections(data, surface, footprints=True))
    # Newly joined passages can share a real endpoint with an earlier
    # trail. Let the link verifier see the full validated ground network.
    regional.extend(adventure_hubs.plans(data, surface, footprints=True))
    regional.extend(adventure_hubs.passages(data, surface, footprints=True))
    links = adventure_links.links(data, surface, regional, footprints=True)
    trails.extend(regional)
    # Exterior points never become intervention targets or implicit
    # instance entrances. They have their own checked travel pairs.
    trails.extend(adventure_landmarks.plans(data, surface, footprints=True))
    trails.extend(obsidian_trail.plans(data, surface))
    if data.get("approachSha256"):
        from scripts import obsidian_approach

        crossing = obsidian_approach.plans(data, surface)
        links.extend(adventure_links.bridge_links(data, surface, regional, crossing))
        trails.extend(crossing)
    trees = tree_examples.examples(data, surface)
    guide = FOLDER.parent / "watch-guide-1182-v1.json"
    page = route_editor.build(layers=FOLDER, guide=guide if guide.exists() else None,
                              plan=route_plan.dumps_plan(starter).encode(), scenario="recovered",
                              examples=trials, journey=journey, trails=trails, links=links,
                              tree_trails=trees,
                              _snapshot=(data,surface))
    # The browser host accepts one fixed page. Commit it atomically so an
    # interrupted rebuild leaves the last working private copy usable.
    target = FOLDER / "RiftTaxiPrototype.html"
    with tempfile.NamedTemporaryFile(dir=FOLDER, suffix=".tmp", delete=False) as temp:
        path = Path(temp.name)
    try:
        path.write_text(page, encoding="utf-8")
        os.replace(path, target)
    finally:
        path.unlink(missing_ok=True)
    return target


if __name__ == "__main__":
    print(build())
