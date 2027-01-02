"""Read-only event and XP review for either type of Instant Adventure.

A cumulative journal may span many groups, reloads and play sessions. Its
optional XP samples can overlap. Treat a selected window as an observer's
claim, bind it to one immutable snapshot, and preserve each server event
by its 1-based position. Never import the notes into the source database.
"""
from __future__ import annotations

import hashlib
from bisect import bisect_left
from pathlib import Path

from . import journal, runs
from .credit import Adventure, Binding, XP, gain, unfinished


def _require(ok, text="Check the fields and values in the private IA notes."):
    if not ok:
        raise ValueError(text)


def _changes(measures):
    """Report adjacent bar differences without inferring who earned a quest.

    The player's displayed level may be a mentor level. A changed threshold,
    intervening reset or missing endpoint cannot be bridged by guessing.
    A follow-up can overlap another quest. Never total these intervals.
    """
    def delta(left, right):
        if left and right and left["needed"] == right["needed"]:
            amount = right["accumulated"]-left["accumulated"]
            if amount >= 0:
                return amount
        return None

    first, prior, finish, follow = (measures.get(k) for k in ("first", "prior", "finish", "follow"))
    latest = observed = later = None
    if not measures.get("reset"):
        latest = delta(prior or first, finish)
        if not prior or delta(first, prior) is not None:
            if latest is not None:
                observed = delta(first, finish)
    if not measures.get("lateReset"):
        later = delta(finish, follow)
    return dict(measures, observedXP=observed, latestXP=latest, laterXP=later)


def _read(file: Path):
    _require(runs._plain(file), "Choose a regular copy of one character journal.")
    with file.open("rb") as stream:
        raw = stream.read(journal.MAX_BYTES+1)
    doc = journal.literal(raw)
    rows, _ = journal.evidence_from_document(doc)
    _require(len(set(row[0] for row in rows)) == len(rows), "Duplicate IA completion in the saved journal.")
    owner = tuple(doc["player"][key] for key in ("id", "name", "shard"))
    bar = journal.saved_bar(doc)
    if bar:
        _require(all(row[-1]["serverTime"] is None or row[-1]["serverTime"] < bar["serverTime"]+1
                     for row in rows), "A quest event is later than the saved bar.")
    return hashlib.sha256(raw).hexdigest(), owner, rows, bar, journal.post_ia_death(doc)


def _overlap(before, after) -> int:
    """Find the exact retained tail of the earlier 128-event ring.

    A repeated name, quest key or server second cannot anchor the window.
    Use the same immutable event identities as the archive. A restored
    record may carry fewer fields. Never infer an event across a gap.
    """
    old = [row[0] for row in before]
    new = [row[0] for row in after]
    for rows in (before, after):
        stamps = [row[-1]["serverTime"] for row in rows if row[-1]["serverTime"] is not None]
        _require(stamps == sorted(stamps), "The journal events are out of order.")
    if not old:
        _require(len(new) < 128, "The later ring is full and the earlier journal has no anchor.")
        return 0
    _require(new and new[0] in old, "The saved journals have no shared event boundary.")
    offset = old.index(new[0])
    retained = len(old)-offset
    _require((not offset or len(new) == 128) and new[:retained] == old[offset:]
             and set(old).isdisjoint(new[retained:]),
             "The later journal does not continue the earlier completion history.")
    return retained


def _endpoints(data):
    return [XP(p["level"], p["accumulated"], p["needed"]) for p in (data["baselineBar"], data["savedBar"])]


def _load(file: Path, before: Path | None = None) -> dict:
    digest, owner, rows, bar, death = _read(file)
    events = [dict(event=i, quest=e["quest"], zone=e["zone"], name=e["name"], feet=e["finishFeet"],
                   serverTime=e["serverTime"], objectiveHits=e["objectiveHits"], hits=e["hits"])
              for i, (*_, e) in enumerate(rows, 1)]
    for event, (*_, record) in zip(events, rows):
        if "experience" in record:
            event["experience"] = _changes(record["experience"])
    data = dict(snapshot=digest, gameInputSent=False, scope="journal", events=events)
    if death:
        data["postIADeath"] = death
    if bar:
        data["savedBar"] = bar
    if before is not None:
        baseline, prior_owner, prior, start, _ = _read(before)
        _require(owner == prior_owner and digest != baseline,
                 "Use two distinct journal snapshots from the same character and shard.")
        data.update(baseline=baseline, retained=_overlap(prior, rows), scope="journal difference")
        if start:
            data["baselineBar"] = start
            _require(all(e["serverTime"] is None or e["serverTime"] >= start["serverTime"]
                         for e in events[data["retained"]:]), "A new event predates the earlier save.")
            if bar:
                seconds = bar["serverTime"]-start["serverTime"]
                _require(seconds > 0, "The save times must be distinct and in increasing order.")
                amount = gain(*_endpoints(data))
                data["savedWindow"] = dict(seconds=seconds, xpGained=amount,
                                           xpPerMinute=None if amount is None else round(amount*60/seconds, 2))
    return data


def _receipt(row, first, last, *, finale=False):
    """The evidence kind determines what a numeric amount can mean.

    A participation notice is inherently provisional. A cache can confirm a
    reward but has no numeric XP content. Require separately itemized XP.
    """
    allowed = {"event", "evidence", "xp"} if finale else {"event", "evidence", "xp", "notice"}
    _require(type(row) is dict and row.keys() <= allowed)
    n, state, amount = row.get("event"), row.get("evidence"), row.get("xp")
    _require(type(n) is int and first <= n <= last and type(row.get("notice", False)) is bool)
    _require(state in ("unknown", "reward", "denied", "cache"))
    _require(amount is None or (state == "reward" and type(amount) is int and amount >= 0))
    return n


def _sensitivity(times, windows, net, events):
    """Shift all known server times together to expose clock boundaries.

    A one-second change can move the same finish to a different bar.
    Include unselected neighbors when checking the edges. Suppress any
    alternative sum that would silently change the set of completions.
    """
    affected = set()

    def shifted(offset):
        indices, covered = set(), True
        for event in events:
            t = event["serverTime"]
            if t is None:
                continue
            original, moved = bisect_left(times, t), bisect_left(times, t+offset)
            before, after = 0 < original < len(times), 0 < moved < len(times)
            if original != moved and (before or after):
                affected.add(event["event"])
            if before != after:
                covered = False
            if after:
                indices.add(moved-1)
        amount = sum(windows[i]["gain"] for i in indices) if covered and net is not None else None
        return amount, covered

    earlier, left = shifted(-1)
    later, right = shifted(1)
    if affected:
        return dict(events=sorted(affected), earlierXP=earlier, laterXP=later,
                    earlierCoverage=left, laterCoverage=right)


def _timing(times, bars, net, events, first, last):
    """Partition a measured XP window by the observer's own timestamps.

    Each bar follows the events at its timestamp, so (left, right] has a
    single owner even across simultaneous finishes. Only raw server times
    can place an event. The add-on frame clock restarts on client changes.
    Never use these brackets as receipts or exclude travel from the rate.
    """
    _require(type(times) is list and len(times) == len(bars) >= 2
             and all(type(t) is int and 0 < t < 253402300800 for t in times)
             and all(a < b for a, b in zip(times, times[1:])),
             "Provide one increasing Unix time in seconds for each XP bar.")
    windows = [dict(start=lo, end=hi, gain=gain(a, b), events=[])
               for lo, hi, a, b in zip(times, times[1:], bars, bars[1:])]
    missing = []
    for event in events:
        n, stamp = event["event"], event["serverTime"]
        chosen = first <= n <= last
        if stamp is None:
            if chosen:
                missing.append(n)
            continue
        _require(chosen == (times[0] < stamp <= times[-1]),
                 "The XP times and selected quest events cover different windows.")
        if chosen:
            windows[bisect_left(times, stamp)-1]["events"].append(n)
    seconds = times[-1]-times[0]
    result = dict(seconds=seconds, xpPerMinute=None if net is None else round(net*60/seconds, 2),
                  eventsWithoutTime=missing, intervals=windows, finishIntervals=None,
                  finishSeconds=None, xpInFinishIntervals=None, xpOutsideFinishIntervals=None)
    if not missing:
        matched = [w for w in windows if w["events"]]
        result.update(finishIntervals=len(matched), finishSeconds=sum(w["end"]-w["start"] for w in matched))
        if net is not None:
            amount = sum(w["gain"] for w in matched)
            result.update(xpInFinishIntervals=amount, xpOutsideFinishIntervals=net-amount)
        if offsets := _sensitivity(times, windows, net, events):
            result["clockSensitivity"] = offsets
    return result


def _apply(data: dict, notes: dict):
    _require(notes.get("snapshot") == data["snapshot"], "The notes do not match this journal snapshot.")
    shared = {"snapshot", "bars", "barTimes", "receipts", "finale"}
    if "baseline" in data:
        _require(notes.keys() <= shared | {"baseline"} and notes.get("baseline") == data["baseline"],
                 "Use the matching baseline hash instead of first and last for a journal pair.")
        first, last = data["retained"]+1, len(data["events"])
    else:
        _require(notes.keys() <= shared | {"first", "last"})
        first, last = notes.get("first"), notes.get("last")
        _require(type(first) is int and type(last) is int and 1 <= first <= last <= len(data["events"]),
                 "Choose a contiguous interval of displayed event numbers.")
    events = data["events"][first-1:last]
    stamps = [e["serverTime"] for e in events if e["serverTime"] is not None]
    _require(stamps == sorted(stamps), "The event interval is out of order.")
    rows, receipts = notes.get("receipts", []), {}
    _require(type(rows) is list and len(rows) <= len(events))
    for row in rows:
        event = _receipt(row, first, last)
        _require(event not in receipts, "Use one combined personal receipt per quest.")
        receipts[event] = row
    bars = notes.get("bars", [])
    _require(type(bars) is list and len(bars) <= 256
             and all(type(p) is list and len(p) == 3 for p in bars))
    readings = [XP(*bar) for bar in bars]
    if "savedWindow" in data:
        if "bars" in notes:
            data["xpSource"] = "notes"
        else:
            _require("barTimes" not in notes, "Provide observed bars with their own timestamps.")
            readings = _endpoints(data)
            data["xpSource"] = "saves"

    # Never derive an action count from hits or treat one server quest
    # event as another player's participation. A repeating quest ID gets
    # a new occurrence even in the same zone.
    for index, event in enumerate(events, 1):
        key = Binding("journal owner", data["snapshot"], f"{first}-{last}", index, event["zone"],
                      "q"+event["quest"][1:].upper())
        if index == 1:
            book = Adventure(key, readings[0] if readings else None)
        else:
            book.advance(key)
        note = receipts.get(event["event"], {})
        state = note.get("evidence", "unknown")
        if note.get("notice"):
            book.participating(key)
        _require(book.confirm(key, personal_actions=None))
        if state == "denied":
            book.deny(key)
        if state in ("cache", "reward"):
            book.award(key, note.get("xp"))
    # Only an explicit observed end of this sequence qualifies. The
    # last event in a file by itself has no terminal meaning.
    if "finale" in notes:
        _require(events, "A finale requires a new shared completion.")
        end = notes["finale"]
        _receipt(end, last, last, finale=True)
        _require(book.finish(key))
        if end["evidence"] == "denied":
            book.deny_chain(key)
        if end["evidence"] in ("cache", "reward"):
            book.award_chain(key, end.get("xp"))
    if events:
        credit = book.summary(readings[-1] if len(readings) >= 2 else None, intermediate=tuple(readings[1:-1]))
    else:
        credit = unfinished(readings)
    for event, settled in zip(events, credit["events"]):
        settled["event"] = event["event"]
    if "barTimes" in notes:
        data["timing"] = _timing(notes["barTimes"], readings, credit["xpGained"], data["events"], first, last)
    data.update(scope="observed window", events=events, credit=credit,
                source="Journal events with observer-supplied personal evidence and XP")
    if data.get("xpSource") == "saves":
        data["source"] = "Journal events and save boundaries with any separately supplied personal receipts"


def _show(data, term):
    term.line("IA outcomes   /   Private, read only")
    term.line("Snapshot "+data["snapshot"])
    if death := data.get("postIADeath"):
        down, prior = death["down"], death["afterIA"]
        place = down.get("location", down["zone"])
        term.line(f"Latest saved incident   Death in {place} {down['at']-prior['at']:.1f} s after the last IA reading.")
        term.line("This snapshot alone cannot place the incident in a selected XP window or identify its cause.")
        if hurt := death.get("returnedHurt"):
            term.line(f"After transfer   {hurt['health']} / {hurt['healthMax']} HP")
    if "baseline" in data:
        term.line("Baseline "+data["baseline"])
        term.line(f"Retained earlier events   {data['retained']}")
        if not data["events"]:
            term.line("No new shared completion was recorded between saves.")
    if window := data.get("savedWindow"):
        amount, rate = window["xpGained"], window["xpPerMinute"]
        term.rows({"XP between saves": str(amount) if amount is not None else "unknown",
                   "Elapsed seconds": str(window["seconds"]),
                   "XP per minute": f"{rate:.2f}" if rate is not None else "unknown"})
        term.line("Includes waits and all other gains between saves.")
        if amount is None:
            term.line("Check for a level gap, reset or changed XP cap.")
    elif bar := data.get("savedBar"):
        term.line(f"Saved level {bar['level']}   XP {bar['accumulated']} / {bar['needed']}")
    if "credit" in data:
        book = data["credit"]
        if data.get("xpSource") == "saves":
            term.line("Personal credit needs separate evidence.")
        elif window:
            term.line("Review uses the supplied bars. Do not add these totals.")
        else:
            term.line("Personal receipts and XP are from observer notes.")
        term.rows({"Shared completions": str(book["questsCompleted"]),
                   "Personal credit": str(book["questsCredited"]),
                   "Denied": str(book["questsDenied"]),
                   "Unconfirmed": str(book["questsCompleted"]-book["questsCredited"]-book["questsDenied"]),
                   "Chain end": "observed" if book["chainCompleted"] else "unknown",
                   "Chain credit": book["chainCredit"],
                   "Net XP": str(book["xpGained"]) if book["xpGained"] is not None else "unknown",
                   "Itemized XP": str(book["xpAttributed"]),
                   "Other XP": str(book["xpUnassigned"]) if book["xpUnassigned"] is not None else "unknown"})
        if book["xpReconciled"] is False:
            term.line("Check receipts. Itemized XP exceeds the bar change.")
        if timing := data.get("timing"):
            rate = timing["xpPerMinute"]
            term.rows({"Measured seconds": str(timing["seconds"]),
                       "Net XP per minute": "unknown" if rate is None else f"{rate:.2f}"})
            if timing["eventsWithoutTime"]:
                term.line("Some finishes have no server time. Interval totals unavailable.")
            elif rate is not None:
                term.rows({"Finish intervals": str(timing["finishIntervals"]),
                           "Seconds covered": str(timing["finishSeconds"]),
                           "XP in those intervals": str(timing["xpInFinishIntervals"]),
                           "XP outside them": str(timing["xpOutsideFinishIntervals"])})
                term.line("Intervals with a finish can include other XP.")
            if check := timing.get("clockSensitivity"):
                term.line("Moving server events by one second changes which intervals contain a finish.")
                for side in ("earlier", "later"):
                    total = check[side+"XP"]
                    value = f"{total} XP" if total is not None else "unknown"
                    if not check[side+"Coverage"]:
                        value = "different set of events"
                    term.line(f"One second {side}   {value}")
    else:
        term.line("Shared events only. Personal rewards and XP need separate evidence.")
    if any("experience" in e for e in data["events"]):
        term.line("Bar changes include nearby activity. Listed XP is an estimate. Neither confirms credit.")
    for i, event in enumerate(data["events"]):
        state = data["credit"]["events"][i]["credit"] if "credit" in data else "unknown"
        term.line(f"#{event['event']}   {event['name']}   {state}")
        if event["feet"]:
            term.line(f"Observer XYZ   {event['feet']}")
        if m := event.get("experience"):
            def show(key):
                return str(m[key])+" XP" if m.get(key) is not None else "unknown"
            extra = " (overlaps another IA)" if m.get("overlap") else ""
            term.line("Observed to completion   "+show("observedXP")+"   /   Listed   "+show("listed"))
            term.line("Last interval   "+show("latestXP")+"   /   Later   "+show("laterXP")+extra)


def review(args, term):
    """Divert before opening any archive. No default path, database or client."""
    _require(args.outcome is not None and len(args.journal) == 1 and args.limit == 20
             and not (args.folder or args.sync or args.check or args.report or args.before_point or args.offset),
             "Use --outcome with one --journal and no index, export or paging options.")
    try:
        data = _load(args.journal[0], args.since_journal)
        if args.outcome is not True:
            _apply(data, runs.record(args.outcome))
        elif "savedWindow" in data:
            _apply(data, dict(baseline=data["baseline"], snapshot=data["snapshot"]))
        elif "retained" in data:
            data["events"] = data["events"][data["retained"]:]
    except (OSError, UnicodeError, RecursionError, KeyError, TypeError, IndexError, ArithmeticError) as exc:
        raise ValueError("Could not read the private journal or notes.") from exc
    if not args.json:
        _show(data, term)
    return data
