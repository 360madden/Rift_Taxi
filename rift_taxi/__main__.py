"""Run the RIFT Taxi command-line interface. No arguments prints help."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
