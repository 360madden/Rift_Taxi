"""Exercise the installed IA controller under 720 deterministic conditions.

Run python -I -S -B tests/check_ia_variations.py [WHEEL_INSTALL_DIRECTORY].
Only the game and OS are simulated. The same installed Driver, Guard, Pilot
and Navigator must act against changing frames and release all test inputs.
The clock is synthetic. No game, network, screenshots or real devices.
"""
from __future__ import annotations

from collections import Counter
from itertools import product
from pathlib import Path
import runpy
import sys
import sysconfig


def cases():
    """Vary motion, observation cadence, initial phase and target feedback."""
    from test_ia_dune import Dune
    from test_ia_escort import Escort
    from test_ia_recovery import Mission

    # Units/s, seconds, radians. The independent environments publish
    # every 100 ms regardless of when Python polls or a held move ends.
    speeds = 5.8, 6.4, 7.3
    intervals = .015, .023, .035
    latencies = .2, .42, .56, .70, .80
    headings = -2.9, -1.4, -.57, 0., .75, 2.4
    for speed, lag, heading, dt, phase in product(speeds, latencies, headings, intervals, (0., .031)):
        game = Dune(speed, lag)
        game.heading = heading
        yield "fight", game, dt, phase, (speed, lag, heading)
    for speed, dt, index in product((5., 6.4, 7.3), intervals, range(12)):
        yield "escort", Escort(speed), dt, index/120, (speed,)
    for speed, credit, dt, index in product(speeds, (True, False), intervals, range(4)):
        yield "mission" if credit else "withheld", Mission(credit, speed), dt, index/40, (speed,)


def check(kind, game, dt, phase):
    """Require evidence from the test environment, not just driver counters."""
    from rift_taxi.ia.guard import Stop
    game.elapse(phase)
    try:
        # Longer than the largest deadline at the smallest poll period.
        for _ in range(15000):
            game.driver.tick()
            game.elapse(dt)
        raise AssertionError("controller never stopped")
    except Stop as end:
        assert end.completed == (kind != "withheld"), str(end)
        if kind == "withheld":
            assert "no journal progress" in str(end), str(end)

    # Both the fake hardware and release ledger must be clear. The game
    # must also have received a corresponding UP for each DOWN in order.
    assert not game.held and not game.ledger
    assert [k for e, k in game.events if e == "down"] == [k for e, k in game.events if e == "up"]
    pilot = game.driver.pilot
    if kind == "fight":
        assert (game.kills, game.hits, game.reentries, pilot.selections) == (3, 18, 2, 3)
        # The final three hits can occur in the completion frame. The
        # summary excludes that frame as it may already be a new quest.
        assert 15 <= game.driver.observations.summary()["objectiveHits"] <= 18
    elif kind == "escort":
        assert (pilot.selections, pilot.casts) == (1, 1)
        assert game.defended and game.x >= 51.
    else:
        credited = kind == "mission"
        assert (pilot.heals, pilot.casts, pilot.placements) == (1, 1, 2 if credited else 1)
        assert game.clicks == ([9, 1, 10, 10] if credited else [9, 1, 10])


def main():
    """Use the installed app and isolated local fixtures, never the checkout app."""
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("use python -I -S -B with assertions enabled")
    if len(sys.argv) > 2:
        raise RuntimeError("pass at most one installed wheel directory")
    tests = Path(__file__).resolve().parent
    package = Path(sys.argv[1] if len(sys.argv) == 2 else sysconfig.get_path("purelib")).resolve()
    if package == tests.parent or not list(package.glob("rift_taxi-*.dist-info")):
        raise RuntimeError("install the wheel to a separate folder")
    audit = runpy.run_path(str(tests/"check_local_runtime.py"))["forbid_external_calls"]()
    sys.path.insert(0, str(package))
    from rift_taxi.ia import driver
    assert Path(driver.__file__).resolve().is_relative_to(package)
    sys.path.insert(0, str(tests))

    passed = Counter()
    for kind, game, dt, phase, config in cases():
        try:
            check(kind, game, dt, phase)
        except Exception as exc:
            raise AssertionError(f"{kind} {config}, dt={dt}, phase={phase}") from exc
        passed[kind] += 1
    assert not audit
    assert passed == {"fight": 540, "escort": 108, "mission": 36, "withheld": 36}
    print("Installed IA controller simulations passed", passed.total(), dict(passed))


if __name__ == "__main__":
    main()
