"""Provide an invented Watch course for offline CLI and entry tests.

The temporary package exercises the real guide loader and strip checks.
Only its source and model pins are scoped to this fixture. The optional
retained guide is always checked separately with the production pins.
"""
from contextlib import contextmanager
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rift_taxi import watch_guide as watch


WATCH = Path(__file__).resolve().parents[1] / "artifacts/watch-guide-1182-v1.json"


@contextmanager
def synthetic_watch():
    """Yield a disposable guide path and SHA, with a crest on each two-unit leg."""
    # The loader requires a complete ordered set of out-and-back sweeps.
    # Travel along +Z makes station equal to Z, independent of the Y profile.
    stages = []
    for n, stage in enumerate(watch._WALKS):
        z = 2 * n
        a, crest, b = [0, 0, z], [0, .25, z + 1], [0, 0, z + 2]
        model = dict(origin=a, goalXYZ=b, centerlineXYZ=[a, crest, b, crest, a],
                     envelopeXZ=[[-1, z-1], [1, z-1], [-1, z+3], [1, z+3]],
                     lateral=1., radial=.01, yError=.02, marginRequired=.3,
                     minimumObstacleXZ=.5, modeledFloorLowerBound=.04,
                     maxDiskHeightChange=.003, simulationOnly=True, executionEligible=False)
        stages.append(dict(stage=stage, sourceSha256=watch._digest({"terrain": model}), terrain=model))
    raw = watch._encode(dict(watch._HEADER, stages=stages))
    sources = [s["sourceSha256"] for s in stages]
    models = [watch._digest(s["terrain"]).upper() for s in stages]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic.json"
        path.write_bytes(raw)
        with patch.multiple(watch, _SOURCE_ROOT=watch._digest(sources), _MODEL_ROOT=watch._digest(models)):
            yield path, hashlib.sha256(raw).hexdigest()
