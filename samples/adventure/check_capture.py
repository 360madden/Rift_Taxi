"""Check the offline capture sample with an existing Lua 5.1 Lupa and Node.

Run python -I -B samples/adventure/check_capture.py from the Taxi root.
The synthetic Inspect readers live only in this isolated Lua runtime.
Pass the resulting JSON to Taxi's real replay over stdin, without files,
client access, addon installation, events, commands or external services.
"""
import json
from pathlib import Path
import subprocess

from lupa.lua51 import LuaRuntime, lua_type


HERE = Path(__file__).resolve().parent


def plain(value, field):
    """Convert Lua lists using schema fields so empty arrays stay arrays."""
    if lua_type(value) != "table":
        return value
    if field in {"frames", "xyz", "objectives", "markers"}:
        assert set(value) == set(range(1, len(value) + 1))
        return [plain(value[i], None) for i in range(1, len(value) + 1)]
    return {k: plain(v, k) for k, v in value.items()}


CHECK = r"""
const assert = require("node:assert/strict");
require("./rift_taxi/planner/adventure.js");
const doc = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const rows = TaxiAdventure.replay(doc, [{zoneId:"west",zone:"West"},{zoneId:"east",zone:"East"}]);
assert.deepEqual(rows.map(r=>r.state), ["target","target","combat","target","waiting",
  "waiting","dead","transition","target","instance","transition","complete","waiting"]);
assert.deepEqual(rows.filter(r=>r.target).map(r=>r.target.id), ["near","near","far","far"]);
assert.deepEqual(rows[1].target.xyz, [10,null,1]);
assert.equal(rows[1].objective.done, 1);
for (const r of rows) if (r.state !== "target") assert.equal(r.target, null);
console.log("Lua 5.1 capture and Taxi replay passed on "+rows.length+" synthetic frames.");
"""


if __name__ == "__main__":
    lua = LuaRuntime()
    capture = lua.execute((HERE / "capture.lua").read_text(encoding="utf-8"))
    frames = lua.execute((HERE / "test_capture.lua").read_text(encoding="utf-8"), capture)
    doc = dict(schema="taxi.adventure/1", name="Offline trial", mapId="telara-world",
               frames=plain(frames, "frames"))
    subprocess.run(["node", "-e", CHECK], cwd=HERE.parents[1], check=True,
                   input=json.dumps(doc, allow_nan=False).encode())
