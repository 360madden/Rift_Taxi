"""Local-only evidence for Watch dynamics. No web server, game or network.

Generate a self-contained replay and side-by-side traffic control, or a
static scorecard and small, reproducible case files. Only new output paths
are used. Geometry and all resulting files belong in private storage.
"""
from __future__ import annotations

import csv
from html import escape
from pathlib import Path

from .watch_cases import passed
from .watch_drive import Scenario, run
from .watch_verify import canonical, check, identifier


def write_json(path, value):
    """Exclusive canonical UTF-8 output, identical across worker counts."""
    with path.open("xb") as stream:
        stream.write(canonical(value))


def replay(course, case, policy, output):
    """Run both arms against the identical calendar, then audit and save.

    The control has identical steering, emergency stop and collision. It
    ignores delivered objects, making the value of active recovery visible.
    Neither receives advance information from the other.
    """
    if output.exists():
        raise FileExistsError(f"Choose a new output folder. {output} already exists")
    reports = [run(course, case, policy, recovery=b) for b in (True, False)]
    audits = [check(course, report) for report in reports]
    data = dict(meshes=course.data["meshes"], boxes=course.data["boxes"], runs=reports)
    template = Path(__file__).with_name("watch_dynamics.html").read_text(encoding="utf-8")
    raw = canonical(data).decode().replace("<", "\\u003c")
    output.mkdir(parents=True)
    for name, report in zip(("journey", "control"), reports):
        write_json(output / (name+".json"), report)
    write_json(output / "audit.json", audits)
    with (output / "replay.html").open("x", encoding="utf-8") as stream:
        stream.write(template.replace("__DYNAMICS_DATA__", raw))
    return reports


def record_batch(output, split, policies, batches):
    """Preserve the input and outcome of every seed, including all misses."""
    write_json(output / (split+".json"), [
        dict(policy=p.parameters(), runs=rows) for p, rows in zip(policies, batches)
    ])
    with (output / (split+".csv")).open("x", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        columns = ("seed", "scene", "offset", "speed", "turn", "accel_ms", "brake_ms", "spin_ms",
                   "key_ms", "key_jitter_ms", "read_ms", "read_jitter_ms", "sample_ms",
                   "sample_jitter_ms", "noise", "spike_pct", "loss_pct")
        out.writerow(("policyId", *columns, "passed", "status", "reason", "contacts",
                      "seconds", "turns", "reversals", "corrections", "finalXZ", "finalY",
                      "ageP95Ms", "keyP95Ms", "minTrafficClearance", "quietSeconds"))
        for policy, rows in zip(policies, batches):
            fingerprint = identifier(policy.parameters())
            for r in rows:
                m = r["metrics"]
                scene = r["scenario"]
                inputs = {**scene, **scene["response"], **scene["timing"]}
                out.writerow((fingerprint, *(inputs[k] for k in columns),
                              passed(r), r["status"], r["reason"], len(r["contacts"]),
                              m["seconds"], m["turnPresses"], m["reversals"], m["corrections"],
                              m["finalXZ"], m["finalY"], m["ageP95Ms"], m["keyP95Ms"],
                              m["minTrafficClearance"], m["quietSeconds"]))


def record_traffic(output, active, controls):
    """Keep the matched control data and a compact side-by-side ledger."""
    write_json(output/"without-recovery.json", controls)
    with (output/"traffic.csv").open("x", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(("seed", "scene", "outcomeWith", "outcomeWithout",
                      "contactEpisodesWith", "contactEpisodesWithout", "passedWith"))
        for on, off in zip(active, controls, strict=True):
            out.writerow((on["scenario"]["seed"], on["scenario"]["scene"],
                          on["reason"] or on["status"], off["reason"] or off["status"],
                          len(on["contacts"]), len(off["contacts"]), passed(on)))


def highlight(course, output, policy, report, name):
    """Replay a saved outcome. Never substitute a more flattering attempt."""
    episode = Scenario.from_dict(report["scenario"])
    detailed, _ = replay(course, episode, policy, output/name)
    if canonical({k: detailed[k] for k in report}) != canonical(report):
        raise ValueError("detailed replay differs from batch")
    return dict(path=name+"/replay.html", scene=episode.scene, seed=episode.seed,
                status=report["reason"] or report["status"])


def _number(value, digits=2):
    return "—" if value is None else f"{value:.{digits}f}"


def _scene_table(summary):
    """Local replay links make each scenario inspectable without a shell."""
    titles = {
        "combined": "Cargo and crossing", "clear": "Clear road", "cargo": "Single detour",
        "crossing": "Moving cart", "double": "Two detours", "shift": "Plan invalidated",
        "temporary": "Temporary closure", "surprise": "Late reveal",
        "sealed": "Sealed passage", "blackout": "Lost telemetry", "blind": "Unseen wall",
    }
    rows = []
    traffic = summary["traffic"]
    for scene, title in titles.items():
        if scene not in summary["replays"]:
            continue
        example = summary["replays"][scene]
        fault = scene in summary["scenes"]["faults"]
        normal = summary["scenes"]["faults" if fault else "holdout"][scene]
        stress = summary["scenes"]["stress"].get(scene)
        pressure = f'{stress["passed"]} / {stress["count"]}' if stress else "—"
        pair = traffic["scenes"].get(scene)
        hits = f'{pair["contactsWithout"]} → {pair["contactsWith"]}' if pair else "—"
        rows.append(f'<tr><th><a href="{escape(example["path"])}">{title}</a></th>'
                    f'<td>{example["seed"]}</td><td>{normal["passed"]} / {normal["count"]}</td>'
                    f'<td>{pressure}</td><td>{hits}</td><td>{_number(normal["meanSeconds"])}</td>'
                    f'<td>{escape(example["status"])}</td></tr>')
    return ('<section><h2>Scenario replays</h2><p>Open the first seed of each scenario. '
            'The last three rows test a required stop. Time is the mean for clean holdout arrivals.</p>'
            '<div><table><thead><tr><th>Selected policy</th><th>Seed</th><th>Checks</th>'
            '<th>Stress</th><th>Trips with contact<br>Off → On</th>'
            '<th>Time (s)</th><th>Replay outcome</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>'
            f'<h2>What did recovery change?</h2><p>We repeated {traffic["count"]:,} held-out trips '
            'with the same steering policy, obstacles and delays. With traffic response enabled, '
            f'trips with contact went from {traffic["contactsWithout"]:,} to {traffic["contactsWith"]:,}. '
            f'Confirmed arrivals went from {traffic["arrivedWithout"]:,} to {traffic["arrivedWith"]:,}. '
            'The control can arrive without performing a requested maneuver.</p>'
            f'<p>Recovery prevented contact on {len(traffic["avoidedContactSeeds"]):,} trips '
            f'and introduced contact on {len(traffic["introducedContactSeeds"]):,} trips.</p>'
            '<a href="traffic.csv">Paired outcomes · CSV</a> &nbsp; '
            '<a href="without-recovery.json">Response off · JSON</a></section>')


def scorecard(output, summary):
    """Render the same policy comparisons as the machine-readable reports.

    Show matched arrivals for efficiency metrics so failures never make a
    controller seem faster. Fault contacts include the deliberately blind wall.
    Stress and long-coast diagnostics never participate in policy selection.
    """
    result = "Trip and fault checks passed" if summary["passed"] else "Review failed checks"
    sections = []
    for split, title in (("holdout", "Held-out trips"), ("faults", "Expected stops"),
                         ("stress", "Extra delay, loss and jitter"),
                         ("coast", "Fast start and long coast")):
        if split not in summary["comparisons"]:
            continue
        comparison = summary["comparisons"][split]
        rows = []
        for role, key in (("Fixed predictor", "reference"), ("Incumbent", "base"),
                          ("Selected", "selected")):
            # Avoid printing the same policy twice except for the selected
            # label, which identifies exactly what was scored.
            if key != "selected" and summary[key] == summary["selected"]:
                continue
            if key == "base" and summary[key] == summary["reference"]:
                continue
            s = comparison[key]
            reasons = ", ".join(f"{count} {reason}" for reason, count in s["failures"].items())
            rows.append(f'<tr><th>{role}</th><td>{s["passed"]} / {s["count"]}</td>'
                        f'<td>{s["contacts"]}</td><td>{_number(s["p95FinalXZ"], 3)}</td>'
                        f'<td>{escape(reasons) or "—"}</td></tr>')
        delta = comparison["vsReference"]
        before, after = delta["commonBefore"], delta["commonAfter"]
        note = (f'Against the fixed predictor, {len(delta["gainedSeeds"])} gained and '
                f'{len(delta["lostSeeds"])} lost on identical settings.')
        if before:
            note += (f' Across {delta["matchedArrivals"]} shared arrivals, average trip time '
                     f'{_number(before["meanSeconds"])} → {_number(after["meanSeconds"])} s, '
                     f'turn presses {_number(before["meanTurns"], 1)} → '
                     f'{_number(after["meanTurns"], 1)}, corrections '
                     f'{_number(before["meanCorrections"])} → {_number(after["meanCorrections"])}.')
        if summary["base"] not in (summary["selected"], summary["reference"]):
            vs_base = comparison["vsBase"]
            note += (f' Against the incumbent, {len(vs_base["gainedSeeds"])} gained and '
                     f'{len(vs_base["lostSeeds"])} lost.')
        if split == "faults":
            note += " The unseen wall intentionally produces contact before a no-progress stop."
        if split in ("stress", "coast"):
            note += " This diagnostic split is outside the trip and fault checks."
        sections.append(f'<section><h2>{title}</h2><div><table><thead><tr><th>Controller</th>'
                        '<th>Passed</th><th>With contact</th><th>95th percentile XZ</th>'
                        '<th>Failed checks</th></tr></thead><tbody>'+''.join(rows)+
                        f'</tbody></table></div><p>{note}</p><a href="{split}.csv">All seeds · CSV</a>'
                        f' &nbsp; <a href="{split}.json">Full results · JSON</a></section>')
    links = []
    for key, row in summary["replays"].items():
        if key in ("combined", "shift"):
            title = "Cargo and crossing" if key == "combined" else "Plan invalidated"
        elif key == row["scene"]:
            continue  # The scenario table below includes every scene.
        else:
            title = key.capitalize()
        links.append(f'<a class="trip" href="{escape(row["path"])}">{escape(title)}<span>'
                     f'{escape(row["scene"])} · {row["seed"]} · {escape(row["status"])}</span></a>')
    search = summary["trainingRuns"]
    note = (f'{search:,} training trips over {summary["policyCount"]} policies and '
            f'{summary["developmentRuns"]:,} development checks. '
            '<a href="selection.json">Search stages</a> · <a href="train.csv">Training</a>'
            ' · <a href="development.csv">Validation</a>'
            if search else 'Fixed policy comparison. No search was run.')
    doc = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Watch · Offline test results</title>
<style>
*{{box-sizing:border-box}}body{{font:15px/1.5 'Segoe UI',sans-serif;margin:0;background:#0b151e;
color:#e4eef4;font-variant-numeric:tabular-nums}}main{{max-width:1040px;margin:auto;padding:4vw 18px}}
small,a{{color:#74edc9}}small{{letter-spacing:2px}}p,span{{color:#b6cbd9}}
section,.trip{{background:#122431;border:1px solid #294151;border-radius:12px;padding:18px;margin:14px 0}}
h1,h2{{font-weight:600;letter-spacing:-.5px;margin:6px 0}}h2{{font-size:20px}}div{{overflow:auto}}
table{{width:100%;font-size:14px;border-collapse:collapse;text-align:left}}td,th{{padding:8px;border-bottom:1px solid #304855}}
td:last-child{{min-width:165px}}nav{{display:grid;grid-template-columns:repeat(auto-fit,minmax(218px,1fr));gap:10px}}
.trip{{margin:0;text-decoration:none;font-weight:600}}a:hover{{color:white}}span{{display:block;font-size:13px;font-weight:400}}
</style><main><small>RIFT TAXI &nbsp; / &nbsp; OFFLINE EXPERIMENT</small>
<h1>{result}</h1><p>Sanctum Watch → Tavril Plaza · Build {summary['sourceBuild']} · Synthetic timing and traffic</p>
<nav>{''.join(links)}</nav>{''.join(sections)}{_scene_table(summary)}<p>{note}</p>
<p>Series {summary["settings"]["series"]} · <a href="policy.json">Selected policy</a> ·
<a href="incumbent.json">Incumbent</a> · <a href="reference.json">Reference</a> ·
<a href="summary.json">Paired comparisons and failure seeds</a></p>
<p>XZ is final horizontal error among clean arrivals in source units. These are repeated tests
of one local course. No game input, live clearance or automatic deployment.</p></main></html>"""
    with (output/"index.html").open("x", encoding="utf-8") as f:
        f.write(doc)
