# Offline route planner

Open `artifacts/route-planner/RiftTaxi.html` on LEGION in a current desktop browser. The generated page contains the map and tools. It needs no server, account or game session. Keep that page and the map layers private. A route JSON contains only your plan and the map reference.

## Draw a route

1. Use **Find** to search for a place or enter X and Z separated by a comma. **Layers** offers the whole map, contours and the reference path where available. Scroll to zoom around the pointer. Drag empty space to pan.
2. Choose **New**, name the route and set the area and travel intent. Use **Draw** to place points or **Trace** to drag along a road freehand. Each stroke creates travel guides and takes one Undo to remove. Zoom in for finer bends. Use **+** beside Waypoints for exact coordinates.
3. Click a line to insert a waypoint. Drag a marker to move it. Select its row to edit name, action or XYZ. Double-click the row to zoom in. Reorder with the arrows or by dragging rows. **Undo** restores the last edit.
4. Use **Stop** for a required halt or **Fight** for a planned encounter. Select the marker to set its radius in source units. Defensive travel intent and deliberate fight stops are independent.
5. **Preview** moves a marker at an assumed six horizontal units per second. Choose **Continue** after each planned stop. Drag the timeline to inspect a particular stretch. The displayed travel time excludes waiting and combat.
6. **Save route** requests a JSON download. **Open** reads a saved file. Its destination remains a required stop if you extend it. Change that stop to Travel if it should become a pass-through guide. Recent routes holds up to twelve drafts in this browser when storage is available. Keep files for permanent use.

Use V for Edit, D for Draw, T for Trace, F for Fight, S for Stop, H or held Space for Pan, 0 for Fit, Escape to finish drawing, Ctrl+F to find, Ctrl+Z to undo and Ctrl+S to save. You can also drop one saved route onto the editor to open it.

The plus beside a search result appends the place with the current drawing action. Zone centers only move the view. **Route tools** beside the route title can reverse the route, close a loop with a direct leg, or retrace a path using new travel guides. Retracing preserves existing encounters once.

### Review a difficult leg

Select a warning in **Route notes** to zoom to it. **Find detour** on the arrival point tries nearby guide points for a 1–64 unit leg. A blue line previews the suggestion. Choose **Use detour** to insert those points, or cancel to leave the plan unchanged. Only known terrain with nearby sampled grades at or below 50% is considered. The search avoids selected projected bodies. This is a local planning aid with incomplete obstacle coverage.

### Rehearse with Taxi

On LEGION the **Rehearse a route** shortcut lives next to the planner HTML. Use it to pick a saved route without opening a terminal.

On LEGION, open `WatchPatrol.html` in the same folder to see two example fight areas and a simulated recovery. For your own plan, double-click `scripts/rehearse_editor_route.pyw` with a Windows Python installation including Tk, then choose a saved JSON file. The default pauses at the first planned fight. Choosing recovery tests the controller against synthetic combat and health events. No ability is cast. Each run opens a separate, private HTML page under `artifacts/route-planner/replays`.

**Taxi model** toggles between the simple preview and the prerecorded controller path. **Play trace** follows the amber line. Red intervals show simulated holds. Select **View events** to jump to a turn, stop or recovery. Model time includes those holds. Changing the route hides the old trace. Save and rehearse again to update it.

The offline follower steers through guides and settles at required stops, carrying its ending pose forward. It interpolates heights between authored points. It can block on missing heights and does not test world collision. A simulated arrival or combat recovery is not evidence of an in-game result.

## Understand the map

The main-world map uses source X to the right, Z down and Y for height. Other worlds may reuse XZ. Place names are search aids. Approximate zone centers do not define boundaries. Local terrain and source body outlines cover only part of this world. The profile samples the terrain beneath the line and leaves gaps over unknown surfaces. Entering a height fixes Y while moving the point. Check **Update Y from terrain** to estimate it again. Saved numeric heights reopen fixed.

Amber dashes identify steep terrain or possible crossings of selected projected bodies. An outline can cover open space, multiple floors or an arch. A clear line on this overlay cannot establish walkability. The Watch example ends before the bridge. The terrain below the deck cannot supply deck height.

The two verified geometry exports retain the source mesh's alternating diagonals. These use triangle heights and contours. Other grids use bilinear estimates. Incomplete cells remain unknown. Run the geometry packer with `--verify-diagonals` and optionally `--extended` to repeat the check on retained inputs.

**Layers → Inspect bridge deck** centers the map on the Guardian Bridge. The optional pinned `deck.json` contains 76 source triangles and 19 centerline vertices. Move the pointer over the deck to compare the raw mesh elevation with the terrain beneath it. Neither value establishes where an actor will stand. The view leaves automatic waypoint height unknown over bridge outlines. The route never inherits the overlay.

The saved `taxi.route-plan/1` schema carries a route name, zone, map ID and hash, travel intent and two to 500 XYZ points. Height may be null. A fight has a 1–50 unit radius at a stop or destination. Taxi refuses unknown commands and documents claiming permission to execute. Fresh qualification of position, map, motion, survival and route clearance is required before online use.

## Build and inspect

Run from the Taxi root. Omit both optional inputs to create a coordinate grid without private data.

```powershell
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --guide artifacts/watch-guide-1182-v1.json --out artifacts/route-planner/RiftTaxi.html --replace
python -B -m rift_taxi.plan_itinerary "path/to/my.route.json"
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --plan "path/to/my.route.json" --scenario recovered --out artifacts/route-planner/Replay.html
python -B -m rift_taxi.plan_rehearsal "path/to/my.route.json" --scenario persistent --out artifacts/route-planner/trace.json
```

The builder selects one of `tiles-world.json`, `tiles-silverwood.json` and `tiles.json`, in that order. Optional `geometry-extended.json` or `geometry.json` supplies the terrain and outlines. `places.json` adds the search index. The local packing scripts under `scripts/pack_planner_*.py` document their static inputs. Game assets stay outside Git.

Run the Python regression suite and the JavaScript checks with Node. The optional browser check needs an existing local playwright-core module and a Chromium executable. It runs headless in a temporary profile.

```powershell
python -B -m unittest discover -s tests -v
node --test tests/test_route_plan.js tests/test_route_review.js tests/test_planner_atlas.js tests/test_planner_terrain.js tests/test_planner_detour.js tests/test_planner_trace.js
node scripts/check_route_editor.cjs artifacts/route-planner/RiftTaxi.html "C:/Program Files/Google/Chrome/Application/chrome.exe"
```
