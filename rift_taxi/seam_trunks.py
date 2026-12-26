"""Extra low-tree outlines on terrain surveyed after the owning mesh.

The full body already participates in XYZ sweeps wherever it reaches.
Only browser review and proposed detours need these extra projections.
"""
from .contracts import TraceError


FILENAME = "seam-trunks.json"
SCHEMA = "taxi.seam-trunks/1"
SHA256 = "16f96e9cc215a5056c82487d2b93398a89160fc583e17496b5f1697eef589629"
LIMIT = 256 << 10
LANDMARK_SHA256 = "8a3bf9a44407f685ad525bf522d39d2be02208691a9b4ec3b42da04e9246b93f"
ISLAND_SHA256 = "f40deaccb8978ef47445a50fcdcb56f7cff1a60f51b249e036de2ef5b64f5070"


def layers():
    """Each optional projection binds the first N installed surveys."""
    return ((FILENAME, SHA256, "seamTrunksSha256", 5),
            ("landmark-seam-trunks.json", LANDMARK_SHA256, "landmarkSeamTrunksSha256", 6),
            ("island-seam-trunks.json", ISLAND_SHA256, "islandSeamTrunksSha256", 7))


def attach(data, layer, required, *, regional, digest=SHA256, key="seamTrunksSha256"):
    """Bind each polygon to a loaded support grid and a verified tree body.

    A regional rehearsal can omit distant support. A missing source body
    on retained support is always an error, even across a tile boundary.
    """
    p = layer["provenance"]
    features, records = layer["features"], p["records"]
    if (p.get("coverage") != "partial" or p.get("source") != "RiftWorld"
            or any(v is None or p.get(k) != v for k, v in required.items())
            or not 0 < len(features) == len(records) <= 512):
        raise TraceError("seam trunks do not match the installed surveys")
    grids = {(g["xMin"], g["zMin"]) for g in data["terrain"]}
    meshes = {b["id"]: b for b in data["treeMesh"]["bodies"]}
    ids = {f["id"] for f in data["features"]}
    extra = []
    for f, record in zip(features, records, strict=True):
        if (f["kind"] != "trunk" or f["id"] != record["id"] or f["id"] in ids
                or not f["id"].startswith(f["bodyId"] + "#trunk-seam-")):
            raise TraceError("invalid seam trunk identity")
        ids.add(f["id"])
        if tuple(record["gridXZ"]) not in grids:
            if regional:
                continue
            raise TraceError("missing seam trunk terrain")
        body = meshes.get(f["bodyId"])
        if (not body or body["sha256"] != record["bodySha256"] or body["name"] != f["name"]):
            raise TraceError("missing or changed seam tree body")
        extra.append(f)
    data["features"].extend(extra)
    data[key] = digest
