"""Run the checkout CLI from any working directory with python PATH/to/taxi.py.

Python adds the script's own directory to its import path. Keep the user's
current directory for relative input/output paths. Importing this module or
a spawned child must never run a command twice.
"""
from rift_taxi.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
