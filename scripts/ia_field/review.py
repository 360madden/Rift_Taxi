"""Local evidence for the developer-only IA field check.

Sample obstacle presence on a coarse lattice for context, never embed OBJ
data or player records. publish writes a new named directory under Taxi's
ignored artifacts tree. The HTML has no remote resources or server.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re


def probes(field, course):
    """Sparse stationary rejections only, not a map of all unsafe ground."""
    xs, zs = zip(*course.points)
    result = []
    for x in range(math.floor(min(xs))-6, math.ceil(max(xs))+7):
        for z in range(math.floor(min(zs))-6, math.ceil(max(zs))+7):
            if field.blocked((x, z), (x, z)):
                result.append([x, z])
    return result


def publish(root: Path, tag: str, data: dict) -> Path:
    """Refuse an existing run, redirection, non-finite result or unsafe label."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", tag):
        raise ValueError("use a short new report name with letters, digits, - or _")
    root = root.resolve(strict=True)
    directory = root/"ia-field"/tag
    if not directory.resolve().is_relative_to(root):
        raise ValueError("report outside artifacts")
    raw = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    # Avoid a second copy of all sweep details in the browser. Retain
    # every independent case and its evidence in the companion JSON.
    preview = dict(data)
    for group in ("matrix", "unmappedMatrix", "facingMatrix", "facingUnmappedMatrix"):
        preview[group] = [{k: r[k] for k in ("course", "profile", "passed", "participated") if k in r}
                          for r in data.get(group, [])]
    embedded = json.dumps(preview, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    template = Path(__file__).with_name("review.html").read_text("utf-8")
    page = template.replace("/*FIELD_DATA*/", embedded.replace("<", "\\u003c"))
    directory.mkdir(parents=True, exist_ok=False)
    with (directory/"results.json").open("x", encoding="utf-8") as f:
        f.write(raw+"\n")
    target = directory/"review.html"
    with target.open("x", encoding="utf-8") as f:
        f.write(page)
    return target
