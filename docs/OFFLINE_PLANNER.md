# Offline route planner

Open `artifacts/route-planner/RiftTaxi.html` on LEGION in a current desktop browser. The generated page contains the map and tools. It needs no server, account or game session. Keep that page and the map layers private. A route JSON contains only your plan and the map reference.

## Draw a route

1. Use **Find** to search for a place or enter X and Z separated by a comma. **Layers** offers the whole map, contours and the reference path where available. Scroll to zoom around the pointer. Drag empty space to pan.
2. Choose **New**, name the route and set the area and travel intent. Click **Draw** and place your start, bends and destination. Use **+** beside Waypoints for exact coordinates.
3. Click a line to insert a waypoint. Drag a marker to move it. Select its row to edit name, action or XYZ. Double-click the row to zoom in. Reorder with the arrows or by dragging rows. **Undo** restores the last edit.
4. Use **Stop** for a required halt or **Fight** for a planned encounter. Select the marker to set its radius in source units. Defensive travel intent and deliberate fight stops are independent.
5. **Preview** moves a marker at an assumed six horizontal units per second. Choose **Continue** after each planned stop. Drag the timeline to inspect a particular stretch. The displayed travel time excludes waiting and combat.
6. **Save route** requests a JSON download. **Open** reads a saved file. Its destination remains a required stop if you extend it. Change that stop to Travel if it should become a pass-through guide. Recent routes holds up to twelve drafts in this browser when storage is available. Keep files for permanent use.

Use V for Edit, D for Draw, F for Fight, S for Stop, H or held Space for Pan, 0 for Fit, Escape to finish drawing, Ctrl+F to find, Ctrl+Z to undo and Ctrl+S to save.

## Understand the map

The main-world map uses source X to the right, Z down and Y for height. Other worlds may reuse XZ. Place names are search aids. Approximate zone centers do not define boundaries. Local terrain and source body outlines cover only part of this world. The profile samples the terrain beneath the line and leaves gaps over unknown surfaces. Entering a height fixes Y while moving the point. Check **Update Y from terrain** to estimate it again. Saved numeric heights reopen fixed.

Amber dashes identify possible crossings of selected projected bodies. An outline can cover open space, multiple floors or an arch. A clear line on this overlay cannot establish walkability. The Watch example ends before the bridge. The terrain below the deck cannot supply deck height.

The saved `taxi.route-plan/1` schema carries a route name, zone, map ID and hash, travel intent and two to 500 XYZ points. Height may be null. A fight has a 1–50 unit radius at a stop or destination. Taxi refuses unknown commands and documents claiming permission to execute. Fresh qualification of position, map, motion, survival and route clearance is required before online use.

## Build and inspect

Run from the Taxi root. Omit both optional inputs to create a coordinate grid without private data.

```powershell
python -B -m rift_taxi.route_editor --layers artifacts/route-planner --guide artifacts/watch-guide-1182-v1.json --out artifacts/route-planner/RiftTaxi.html --replace
python -B -m rift_taxi.plan_itinerary "path/to/my.route.json"
```

The builder selects one of `tiles-world.json`, `tiles-silverwood.json` and `tiles.json`, in that order. Optional `geometry-extended.json` or `geometry.json` supplies the terrain and outlines. `places.json` adds the search index. The local packing scripts under `scripts/pack_planner_*.py` document their static inputs. Game assets stay outside Git.

Run the Python regression suite and the JavaScript checks with Node. The optional browser check needs an existing local playwright-core module and a Chromium executable. It runs headless in a temporary profile.

```powershell
python -B -m unittest discover -s tests -v
node --test tests/test_route_plan.js tests/test_route_review.js
node scripts/check_route_editor.cjs artifacts/route-planner/RiftTaxi.html "C:/Program Files/Google/Chrome/Application/chrome.exe"
```
