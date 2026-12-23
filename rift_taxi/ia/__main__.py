"""Explicit IA command entry point. Spawned release workers must not run it."""

from .trial import main

if __name__ == "__main__":
    raise SystemExit(main())
