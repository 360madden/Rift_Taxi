"""Decode the client ability-facing direction on two verified builds.

Input is nine little-endian float32 bit patterns from an already owner-checked
position component. Output is JSON-safe research metadata. These pure functions
do not access the client, invoke an ability, qualify body yaw or send input.
See docs/LIVE_ADVENTURES.md for the build 1185 compatibility check. Keep
the 1179 evidence digest intact for exact replay of older receipts.
"""
from __future__ import annotations

import json
import math
import struct

ABILITY_FACING_BUILD = "df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01"
_EVIDENCE_SHA = "2b7dec3ac48da3bfb4e064527284e0371136bffb4fc615160b7955c545c87ae8"
IA_FACING_BUILD = "7f9d9708048799b4ece3b1eb8ac0cd2f8542b68df53ac1c1c2371b513e833b01"
_EVIDENCE = {
    ABILITY_FACING_BUILD: _EVIDENCE_SHA,
    IA_FACING_BUILD: "33e8649ed9b61ad3e07d8231f8ae6088cb23bbf381f8cf42229ce37de114f7f5",
}


def describe_ability_facing(build: str, words: tuple[int, ...] | list[int]) -> dict:
    """Interpret the primary third column and project a usable direction onto XZ.

    The ability validator's positive dot selects the forward half-space. Taxi's
    bearing convention is degrees from +Z toward -X, including for tilted axes.
    The proper-rotation check uses the 0.01 tolerance of the historical matrix
    diagnostics for row dot products and determinant, without demanding a level
    Y-axis. Near a vertical
    axis a horizontal length <= 1e-4 makes planar bearing too sensitive to
    small changes. These are diagnostic display limits, not game thresholds.
    """
    if build.lower() not in _EVIDENCE:
        raise ValueError("ability-facing semantics unavailable for this executable")
    if (not isinstance(words, (tuple, list)) or len(words) != 9
            or any(type(word) is not int or not 0 <= word <= 0xffffffff for word in words)):
        raise ValueError("ability-facing matrix requires nine uint32 words")
    matrix = struct.unpack("<9f", struct.pack("<9I", *words))
    xyz = matrix[2::3]
    finite = all(map(math.isfinite, xyz))
    bearing = None
    if not finite:
        status = "nonfinite-forward-vector"
    elif abs(math.hypot(*xyz) - 1.) > 0.01:
        status = "nonunit-forward-vector"
    elif not all(map(math.isfinite, matrix)) or not is_proper_rotation(matrix):
        status = "invalid-primary-matrix"
    elif math.hypot(xyz[0], xyz[2]) <= 1e-4:
        status = "near-vertical-forward-vector"
    else:
        status = "ability-facing-direction-candidate"
        bearing = math.degrees(math.atan2(-xyz[0], xyz[2]))
    return {
        "status": status, "source": "position-primary-matrix-third-column",
        "staticEvidenceSha256": _EVIDENCE[build.lower()],
        "positionPrimaryRawBits": list(words), "forwardXYZCandidate": list(xyz) if finite else None,
        "planarBearingDegreesCandidate": bearing,
        "bodyHeadingVerified": False, "navigationAuthorized": False,
    }


def is_proper_rotation(matrix: tuple[float, ...]) -> bool:
    """Accept a finite near-orthonormal basis of positive handedness, including tilt."""
    a, b, c, d, e, f, g, h, i = matrix
    determinant = a * (e*i - f*h) - b * (d*i - f*g) + c * (d*h - e*g)
    rows = (matrix[:3], matrix[3:6], matrix[6:9])
    return abs(determinant - 1) < 0.01 and all(
        abs(sum(x*y for x, y in zip(row, other)) - (index == other_index)) < 0.01
        for index, row in enumerate(rows) for other_index, other in enumerate(rows))


def verify_ability_facing(build: str, report: dict) -> dict:
    """Recompute derived fields from original words, preserving strict JSON types.

    The angular comparison allows sub-nanodegree variation across math libraries
    when replaying an archived receipt. All other fields are deterministic.
    """
    if not isinstance(report, dict):
        raise ValueError("ability-facing report must be an object")
    expected = describe_ability_facing(build, report.get("positionPrimaryRawBits"))
    actual = dict(report)
    if expected["planarBearingDegreesCandidate"] is not None:
        angle = actual.get("planarBearingDegreesCandidate")
        if (type(angle) not in (int, float) or not -180 <= angle <= 180 or
                not math.isclose(angle, expected["planarBearingDegreesCandidate"], rel_tol=0, abs_tol=1e-9)):
            raise ValueError("ability-facing bearing contradicts source words")
        actual["planarBearingDegreesCandidate"] = expected["planarBearingDegreesCandidate"]
    if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
        raise ValueError("ability-facing report contradicts source words or qualification")
    return expected
