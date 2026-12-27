"""Create a self-contained private IA review from an already bounded page.

write() embeds inert JSON and the packaged viewer in one new HTML file.
No browser launch, external library, file discovery or network is needed.
Data remains sensitive even without player identities. Never use an
export as a navigation plan or as proof of a physical live session.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

from . import runs


def write(path: Path, data: dict) -> int:
    """Create exclusively, escape the JSON script boundary, return byte count.

    Approve just the packaged script by content hash. Treat even imported
    objective labels and ability names as untrusted text in the browser.
    Insert the data last so placeholder-like strings in names are inert.
    """
    if (path.suffix.lower() != ".html" or ":" in path.name or not runs._plain(path.parent, folder=True)):
        raise ValueError("Choose a new .html file in an existing private directory.")
    template, css, script = (Path(__file__).with_name("report."+kind).read_text(encoding="utf-8")
                             for kind in ("html", "css", "js"))
    signature = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    page = template.replace("@@HASH@@", signature).replace("@@STYLE@@", css).replace("@@CODE@@", script)
    payload = json.dumps(data, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    escaped = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    content = page.replace("@@DATA@@", escaped).encode("utf-8")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError as exc:
        raise ValueError("Report already exists. Choose a new private .html file.") from exc
    with os.fdopen(fd, "wb") as stream:
        return stream.write(content)
