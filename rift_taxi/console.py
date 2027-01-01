"""Small, dependency-free terminal front end for rift-taxi.

A bare command prints a guide and exits. No prompt, desktop inspection,
file creation or game action occurs there. The index wraps to the terminal
and stays plain when piped. Diagnostic subcommands keep the existing parser
and machine output. Only exact command names can invoke an operation.
"""
from __future__ import annotations

import argparse
from difflib import get_close_matches
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import textwrap

from . import __version__


# Use copyable, literal subcommands in both the brief and expanded guides.
# Group by user intent first. Never put physical probes in an offline list.
START = {
    "status": "Check the add-on and latest run without opening RIFT.",
    "install-addon": "Install the bundled add-on from local files.",
    "ia practice": "Simulate movement and combat locally. No game needed.",
    "ia preview": "Read the character and objective. No game input.",
    "ia start": "Play one adventure with real input on Windows.",
    "ia stop": "Request a stop for an unfinished run.",
    "ia last": "Review a run. Use --verify to check its logs offline.",
    "ia history": "List recent runs and their IDs.",
    "ia research": "Review saved IA evidence and locations offline.",
    "ia objects": "Find mapped objects near IA positions offline.",
    "ui": "Open the optional Windows launcher.",
}
OFFLINE = {
    "local": "List destinations or rehearse a route on a demo map.",
    "planner": "Build an offline route editor in one HTML file.",
    "world": "Plan using a local map catalog.",
}
LOOKUP = {"commands": "Find commands by name or description."}


def powershell_arg(value: str) -> str:
    """Quote an argument literally for Copy. Never evaluate a generated string.

    PowerShell treats typographic quotes as syntax. Reject them and control
    characters so the command cannot silently change the argument.
    """
    if not value.isprintable() or any(c in value for c in "‘’‚‛“”„‟"):
        raise ValueError("Use plain quotes and one line for the command.")
    if re.fullmatch(r"[A-Za-z0-9_./:\\-]+", value):
        return value
    return "'"+value.replace("'", "''")+"'"


def program() -> str:
    """Offer a working example when invoked directly from a source tree."""
    script = Path(sys.argv[0])
    name = script.name
    if name.lower() == "taxi.py":
        if script.absolute().parent == Path.cwd():
            return "python taxi.py"
        quote = powershell_arg if os.name == "nt" else shlex.quote
        try:
            return "python "+quote(str(script))
        except ValueError:
            # A directory with typographic quotes is not safe to paste as
            # PowerShell code. Keep the in-folder example available.
            return "python taxi.py"
    return "python -m rift_taxi" if name == "__main__.py" else "rift-taxi"


class Terminal:
    """Width-aware help and status. Meaning must survive monochrome output."""

    def __init__(self, stream=None):
        self.stream = stream if stream is not None else sys.stdout
        # Windows shortcuts use pythonw and may lack both console streams.
        # Keep the GUI entry point and its error path usable in that case.
        if self.stream is None:
            self.stream = io.StringIO()
        self.width = min(100, max(36, shutil.get_terminal_size((80, 24)).columns))
        self.color = (self.stream.isatty() and "NO_COLOR" not in os.environ
                      and os.environ.get("TERM") != "dumb"
                      and (os.name != "nt" or "WT_SESSION" in os.environ
                           or os.environ.get("TERM", "").startswith("xterm")))

    def paint(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def line(self, text="", *, indent=0, code=""):
        # Clean control characters from external text before sending it to
        # a terminal. Only paint() can introduce terminal escape sequences.
        plain = "".join(ch if ch.isprintable() else " " for ch in str(text))
        for part in textwrap.wrap(plain, self.width-indent, break_on_hyphens=False) or [""]:
            print(" "*indent + (self.paint(part, code) if code else part), file=self.stream)

    def heading(self, text: str):
        self.line()
        self.line(text.upper(), code="1;33")

    def rows(self, items: dict[str, str]):
        if not items:
            return
        size = max(map(len, items))
        for name, description in items.items():
            description = "".join(c if c.isprintable() else " " for c in description)
            if self.width - size < 32:
                self.line(name, indent=2, code="1;36")
                self.line(description, indent=4)
                continue
            indent = size+5
            parts = textwrap.wrap(description, self.width-indent, break_on_hyphens=False) or [""]
            print("  " + self.paint(name.ljust(size), "1;36") + "   " + parts[0], file=self.stream)
            for extra in parts[1:]:
                print(" "*indent + extra, file=self.stream)


def guide(term: Terminal, *, adventures=False):
    """One page for everyday use. Examples are always inert."""
    cmd = program()
    term.line("RIFT TAXI    /    " + ("Instant Adventures" if adventures else "Command line"),
              code="1;33")
    term.line(f"Usage   {cmd} " + ("ia " if adventures else "") + "COMMAND [options]")
    term.heading("Instant Adventures")
    term.rows({key: value for key, value in START.items() if not adventures or key.startswith("ia ")})
    if adventures:
        term.heading("One adventure")
        term.line("Join in RIFT, accept travel and stand still. Close chat and dialogs.", indent=2)
        term.line("Preview with IA link on. Start with it off. Switch back within 5 seconds.", indent=2)
        term.line(f"{cmd} ia start --minutes 5 --scale 100", indent=2, code="1;36")
        term.line("Click IA link once when ready. Game automation risks account penalties.", indent=2)
    else:
        term.heading("Offline tools")
        term.rows({**OFFLINE, **LOOKUP})
        term.line()
        term.line(f"Try   {cmd} ia practice   or   {cmd} ia --help", indent=2)
    term.line("Hold F12 in RIFT to stop. Use --help after any command.", indent=2, code="1;33")


def unknown(name: str, choices, *, prefix="", machine=False) -> int:
    """Suggest only. Even an obvious spelling correction never executes."""
    matches = get_close_matches(name, choices, n=1, cutoff=.6)
    suggestion = f"{prefix}{matches[0]} --help" if matches else f"{prefix}--help"
    message = f"Unknown command '{name[:70]}'. Try {program()} {suggestion}."
    if machine:
        print(json.dumps({"schema": "taxi.error/1", "error": message}))
    else:
        Terminal(sys.stderr).line(message, code="1;31")
    return 2


def command_list(argv, catalog):
    parser = argparse.ArgumentParser(prog=program()+" commands", allow_abbrev=False,
                                     description="List commands. Filter with a word such as route.")
    parser.add_argument("filter", nargs="?", default="", help="match a name or description")
    query = parser.parse_args(argv).filter.casefold()
    groups = {"Instant Adventures and setup": START.copy(), "Offline tools": {**OFFLINE, **LOOKUP},
              "Offline analysis": {}, "Read-only game observations": {}, "Real input probes": {}}
    for name, description in catalog.items():
        if name.startswith("probe-"):
            section = "Real input probes"
        elif name.startswith(("inspect-native-", "observe-native-")):
            section = "Read-only game observations"
        else:
            section = "Offline analysis"
        groups[section][name] = description
    term = Terminal()
    found = False
    for heading, commands in groups.items():
        matches = {key: value for key, value in commands.items()
                   if query in f"{key} {value}".casefold()}
        if matches:
            found = True
            term.heading(heading)
            term.rows(matches)
    if not found:
        Terminal(sys.stderr).line(f"No matching commands. Try {program()} commands.")
        return 2
    term.line()
    term.line(f"Add --help to see options. Example   {program()} replay --help")
    return 0


def dispatch(argv: list[str], catalog: dict[str, str]) -> int | None:
    """Return None only to delegate a registered legacy command to cli.main."""
    if not argv or argv in (["--help"], ["-h"]):
        guide(Terminal())
        return 0
    name, rest = argv[0], argv[1:]
    if name in catalog:
        return None
    if name == "commands":
        return command_list(rest, catalog)
    if argv == ["--version"]:
        from .ia.installation import version
        print(f"RIFT Taxi {__version__}  /  RIFT add-on {version()}")
        return 0
    if name in OFFLINE:
        from importlib import import_module
        module = {"local": "local_taxi", "planner": "route_editor", "world": "world_route_graph"}[name]
        return import_module("."+module, __package__).main(rest or ["--help"], prog=program()+" "+name)
    if name == "ia":
        if not rest or rest in (["-h"], ["--help"]):
            guide(Terminal(), adventures=True)
            return 0
        verbs = [key.split()[1] for key in START if key.startswith("ia ")]
        if rest[0] not in verbs:
            return unknown(rest[0], verbs, prefix="ia ", machine="--json" in rest)
    if name in ("ia", "ui", "status", "install-addon"):
        from .ia.commands import run
        return run(argv)
    return unknown(name, [*catalog, *OFFLINE, "commands", "ui", "ia", "status", "install-addon"],
                   machine="--json" in rest)
