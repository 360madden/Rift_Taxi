"""Recheck a frozen Watch search on fresh, matched capture schedules offline.

From a source checkout, run
    python -B -m scripts.watch_confirmation COURSE SEARCH --cadence CLOCK --series N --out NEW
With an installed wheel, pass this file directly to its Python interpreter.
Only the course, prior settings, two policies and clock are inputs. Rebuild
the cases from scratch. No prior outcomes influence the test. Output is a
new private directory with two normal lab benchmarks and a comparison.
No network, game, automatic selection or change to installed steering.
"""
import argparse
import json
from pathlib import Path
import sys

from rift_taxi import watch_lab as lab
from rift_taxi.watch_cases import MAX_SERIES, passed
from rift_taxi.watch_dynamics import bounded
from rift_taxi.watch_observations import read_cadence
from rift_taxi.watch_reports import write_json
from rift_taxi.watch_verify import identifier


def clock_effect(random, recorded, gaps):
    """Locate gains and losses with exactly one exogenous change.

    Compare actual rows by seed, including traffic timing and initial pose.
    A different schedule can change the number and timing of packets. The
    seeds and channel settings must still agree. Never treat the two runs
    of the same scenario as independent draws.
    """
    if not random or len(random) != len(recorded):
        raise ValueError("different clock batch sizes")
    gained, lost, contacts = [], [], []
    for a, b in zip(random, recorded):
        s = a["scenario"]
        expected = dict(s, timing=dict(s["timing"], gaps_us=list(gaps)))
        if ("gaps_us" in s["timing"] or b["scenario"] != expected
                or any(a[k] != b[k] for k in ("policy", "courseSHA256", "recovery"))):
            raise ValueError("only the capture schedule may change")
        if passed(a) != passed(b):
            (lost if passed(a) else gained).append(s["seed"])
        if b["contacts"] and not a["contacts"]:
            contacts.append(s["seed"])
    return dict(count=len(random), gainedSeeds=gained, lostSeeds=lost,
                introducedContactSeeds=contacts)


def _arms(path):
    """Index just one newly generated split. No archived batch rows are read."""
    data = json.loads(path.read_bytes())
    return {identifier(arm["policy"]): arm["runs"] for arm in data}


def confirm(course, search, cadence, output, *, series, workers=4, verify=False, progress=None):
    """Freeze a saved winner and its incumbent. Never refit on the new rows.

    The original search is an input, not a claim of authenticity. Verify it
    separately with verify-batch. A failed gate in the first arm must not
    suppress the second trial or either requested audit.
    """
    prior = lab._batch_summary(lab.Course.open(course), search)
    settings = prior["settings"]
    bounded(series, "series", 0, MAX_SERIES, integer=True)
    bounded(settings["series"], "search series", 0, MAX_SERIES, integer=True)
    bounded(settings["candidates"], "search candidates", 4, 96, integer=True)
    if series == settings["series"]:
        raise ValueError("reserve a different series for confirmation")
    selected = lab.read_policy(search/"policy.json")
    base = lab.read_policy(search/"incumbent.json")
    policies = dict(base=base.parameters(), selected=selected.parameters())
    ids = {role: identifier(values) for role, values in policies.items()}
    if (prior.get("policyId") != ids["selected"]
            or any(prior.get(k) != v for k, v in policies.items())):
        raise ValueError("saved policies do not match the search")
    gaps = read_cadence(cadence)
    sizes = {k: settings.get(k, 0) for k in ("repeats", "faults", "stress", "convoy", "coast")}
    output.mkdir(parents=True)
    trials, checks = {}, {}
    for name, clock in (("random", None), ("recorded", gaps)):
        if progress:
            progress(f"Running {name} capture intervals on series {series}")
        trials[name] = lab.experiment(course, output/name, series=series, base=selected,
                                      against=base, cadence=clock, workers=workers,
                                      progress=progress, **sizes)
    # Each pair holds steering fixed. The usual within-clock comparison
    # against the incumbent remains available on each full scorecard.
    effects = {}
    for split in trials["random"]["comparisons"]:
        a, b = (_arms(output/name/(split+".json")) for name in trials)
        effects[split] = {role: clock_effect(a[key], b[key], gaps) for role, key in ids.items()}
        del a, b
    if verify:
        for name in trials:
            if progress:
                progress(f"Verifying {name} results")
            checks[name] = lab.reproduce(course, output/name, workers=workers, progress=progress)
    result = dict(schema="taxi.watch-confirmation/1", classification="OFFLINE_SIMULATION_ONLY",
                  series=series, searchSeries=settings["series"], courseSHA256=prior["courseSHA256"],
                  policyIds=ids, cadence=trials["recorded"]["cadence"], clockEffect=effects,
                  passed=all(t["passed"] for t in trials.values()), checks=checks,
                  gameInputSent=False, physicalQualification=False, automaticDeployment=False)
    write_json(output/"confirmation.json", result)
    _page(output, trials, result)
    return result


def _page(output, trials, result):
    """Show both directions of change. Link to seeds instead of hiding losses."""
    labels = {"holdout": "Ordinary trips", "convoy": "Two carts", "faults": "Required stops",
              "stress": "Severe delays", "coast": "Long coast"}
    rows = []
    for split, label in labels.items():
        if split not in result["clockEffect"]:
            continue
        for role, title in (("base", "Incumbent"), ("selected", "Selected")):
            pair = result["clockEffect"][split][role]
            left, right = (trials[k]["comparisons"][split][role] for k in ("random", "recorded"))
            rows.append(f'<tr><th>{label}</th><td>{title}</td><td>{left["passed"]:,} / {pair["count"]:,}</td>'
                        f'<td>{right["passed"]:,} / {pair["count"]:,}</td>'
                        f'<td>+{len(pair["gainedSeeds"])} / −{len(pair["lostSeeds"])}</td>'
                        f'<td>{left["contacts"]} → {right["contacts"]}</td></tr>')
    status = "Both schedules passed" if result["passed"] else "Review failed checks"
    audit = "Both batches reproduced." if result["checks"] else "Batch verification was not requested."
    doc = f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Watch timing comparison · Series {result["series"]}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;background:#08151c;color:#eaf5fa;margin:5vh auto;max-width:940px;padding:0 18px}}
small,a{{color:#7ef2c7}}p{{color:#bdcedb;max-width:75ch}}a{{text-underline-offset:4px}}h1{{line-height:1.15}}
div{{overflow:auto;border:1px solid #2b4350;border-radius:12px;background:#10232d}}
table{{border-collapse:collapse;width:100%;white-space:nowrap;text-align:right;font-variant-numeric:tabular-nums}}
th,td{{padding:10px 12px}}th,td:first-of-type{{text-align:left}}thead,tbody tr:nth-child(even){{border-bottom:1px solid #345363}}
tbody tr:nth-child(even) td{{color:#7ef2c7}}
</style><main><small>RIFT TAXI &nbsp; / &nbsp; OFFLINE COMPARISON</small>
<h1>{status}</h1>
<p>Search series {result["searchSeries"]} supplied the settings. Series {result["series"]} tests the
same cases twice, changing only the capture schedule. Gains and losses count individual cases
that changed outcome when switching from random to recorded gaps.</p>
<p><a href="random/index.html">Random intervals</a> &nbsp; · &nbsp;
<a href="recorded/index.html">Recorded intervals</a> &nbsp; · &nbsp;
<a href="confirmation.json">Changed seeds</a></p>
<div><table><thead><tr><th>Checks passed</th><th>Steering</th><th>Random</th><th>Recorded</th>
<th>Gains / losses</th><th>Contacts</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<p>Severe delays and long coasts are diagnostics. Required stops include deliberate contacts
with an unseen wall. Open each schedule for the full policy comparison, control runs and replays.</p>
<p>{audit} No game input or automatic deployment.</p></main></html>"""
    with (output/"index.html").open("x", encoding="utf-8") as f:
        f.write(doc)


def main(argv=None):
    """Use the lab exit convention even when a failed outcome reproduces."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("course", type=Path)
    p.add_argument("search", type=Path, help="saved optimize folder")
    p.add_argument("--series", required=True, type=int, help="unused seed block, 0–4000")
    p.add_argument("--cadence", required=True, type=Path, help="local ordered gap file")
    p.add_argument("--out", required=True, type=Path, help="new private folder")
    p.add_argument("--workers", type=int, default=4, help="1–8 local workers")
    p.add_argument("--verify", action="store_true", help="repeat and compare both new batches")
    args = p.parse_args(argv)
    try:
        result = confirm(args.course, args.search, args.cadence, args.out, series=args.series,
                         workers=args.workers, verify=args.verify,
                         progress=lambda msg: print(msg, file=sys.stderr, flush=True))
    except (ValueError, OSError, lab.Blocked, RuntimeError) as exc:
        p.error(str(exc))
    print(json.dumps(dict(passed=result["passed"], report=str(args.out/"index.html"),
                          checks=result["checks"], automaticDeployment=False)))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
