# Offline exclusion recovery review

This CLI and desktop product feature complements `detours`. Detours test adding an
exclusion on a working route; exclusion review tests removing exactly one
existing exclusion when a route is unavailable. It never changes the graph,
saved selection, or exclusions and never authorizes game input.

Example (substitute a local pinned catalog and actual route/edge aliases):

```sh
python -B -m rift_taxi.world_route_graph catalog.json --catalog-sha256 SHA256 --anchor-route first review-exclusions --start first:0 --destination direct --blocked-edge direct:edge:0 --blocked-edge side:edge:0 --out exclusions.json
```

The report records the current plan, whether the graph is disconnected even
without exclusions, each checked removal and outcome, coverage and ranked
restoring candidates with full existing planner provenance. Default checks
32; maximum 64. Default returned candidates 5; maximum 10. The sorted
prefix is deterministic. A negative result never rules out multiple removals
or unchecked exclusions. The caller must explicitly review and choose any
new exclusion configuration. Exit 0 means an existing route or a restoring
candidate, 1 means no restoration identified, and 2 means refused input or
output. Existing exclusive output semantics apply.

Four fictional pinned-package tests cover topology, ranking, retention of
other restrictions, partial coverage, multiple-removal requirements,
invalid input and exclusive CLI output. Hosted exact-head CI is required;
no physical qualification or live test is claimed.

## Desktop review

With a destination selected, choose **Review exclusions**. The same dialog
used for detours displays the reason for no route and the bounded removal
candidates. It makes no changes on open. Select a row and choose **Remove
selected exclusion** to remove exactly that one review restriction. The
viewer refuses stale selections and recomputes the full candidate before
changing a widget; remaining restrictions are preserved. If the reachable-
only filter has hidden the failed destination, turn that filter off and
explicitly select the destination again. No physical obstruction is cleared.

Two headless tests plus the installed Windows widget smoke cover these
boundaries. The prior CLI checkpoint `f9fed7b` passed all four hosted jobs
(run 48876751732). New desktop checkpoint validation remains pending.
