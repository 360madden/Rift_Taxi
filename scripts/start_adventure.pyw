"""Compatibility entry point for the Windows shortcut in a source checkout.

Delegate all settings, rendering and execution to the packaged CLI window.
Opening the window is inert. --check runs its hidden installation check.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rift_taxi.ia.window import Window
from rift_taxi.ia.commands import run


if __name__ == "__main__":
    raise SystemExit(run(["ui", *sys.argv[1:]]))
