"""One guarded outbound IA teleport, outside the movement driver.

The caller pins the foreground desktop, opt-in link, quest and wall limit.
Before travel, require continuing zero credit, no movement, no combat and a
recognized question. Only the independently covered Teleport click is
permitted. Input remains off during loading. Arrival never extends this
authority to movement, which needs a separate destination admission.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor

from ..release_supervisor import ExternalReleaseSupervisor, active_release_reservation
from .driver import Controls, release_control
from .guard import Guard, Scope, Stop, require_zero
from .link import Frame, InvalidFrame
from .prompt import Offer, read_words, recognize
from .screen import GridReader


def relocated(origin: Frame, frame: Frame) -> bool:
    """Distinguish a transfer from a repaint or an ordinary position wobble."""
    distance = math.dist(frame.position, origin.position)
    return distance >= 25 or (frame.zone != origin.zone and distance >= 5)


def stable_pair(previous: Frame, frame: Frame) -> bool:
    """Two consecutive observations of the same destination, also used in review."""
    return (Scope.from_frame(previous) == Scope.from_frame(frame)
            and (frame.sequence-previous.sequence) % 65536 == 1
            and 0 < (frame.clock-previous.clock) % 2**24 <= 25
            and math.dist(frame.position, previous.position) <= Guard.max_idle_displacement)


class Crossing:
    """Check actual screen ownership and game samples through one transfer."""

    def __init__(self, screen: GridReader, controls: Controls, origin: Frame,
                 pointer: tuple[int, int], deadline: float, *, clock=time.monotonic,
                 sleep=time.sleep):
        require_zero(origin, origin)
        self.screen, self.controls, self.origin = screen, controls, origin
        self.pointer, self.deadline = pointer, deadline
        self.clock, self.sleep = clock, sleep
        self.used = self.attempted = self.clicked = False
        self.prior: Frame | None = None
        now = clock()
        if deadline-now < 1:
            raise Stop("no time left for IA travel")
        self.guard = Guard(Scope.from_frame(origin), origin, start=now,
                           seconds=deadline-now, fresh=origin)
        self.guard.accept(origin, now)

    def _check(self, held: bool = False) -> None:
        """Common ownership check, including while the game strip is loading."""
        if (self.clock() >= self.deadline or self.controls.stopping()
                or self.controls.pressed() != ({"MOUSE_LEFT"} if held else set())
                or self.screen.cursor() != self.pointer):
            raise Stop("IA travel stopped, operator input or deadline")
        self.screen.verify()

    def check_origin(self) -> None:
        """Keep sampling during text recognition and release-worker startup."""
        self._check()
        frame = self.screen.read()
        if frame.combat or frame.casting or frame.secure:
            raise Stop("cannot teleport while busy or in combat")
        self.guard.accept(frame, self.clock())

    def identify(self) -> tuple[Offer, bytes]:
        """Use a worker thread for text only. The desktop stays on its owner thread."""
        self.check_origin()
        picture = self.screen.question()
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(read_words, self.screen.layout, picture)
            while not job.done():
                self.sleep(.02)
                self.check_origin()
            offer = recognize(self.screen.layout, job.result())
        if not offer:
            raise Stop("no recognized IA travel question, check the RIFT prompt now")
        return offer, picture

    def press(self, worker: ExternalReleaseSupervisor, offer: Offer, picture: bytes) -> None:
        """One positive button click, with no retry on ambiguous consumption."""
        if self.used or offer.layout != self.screen.layout:
            raise Stop("invalid or consumed IA offer")
        self.used = True

        def confirm():
            self.check_origin()
            current = self.screen.question(offer.point)
            if not offer.still_visible(picture, current):
                raise Stop("IA question changed or closed")
            self._check()
            if worker.dry_run is not False or not worker.alive:
                raise Stop("IA travel release worker unavailable")
            self.guard.check(self.clock())

        confirm()
        if self.pointer != offer.point:
            if not self.controls.position(*offer.point):
                raise Stop("cannot point to IA travel")
            self.pointer = offer.point
        # Require a new add-on sample after the pointer moved. Re-read the
        # hovered dialog itself too, before and after the child acknowledges.
        at = self.clock()
        while self.guard.last_change <= at or self.clock()-at < .055:
            self.sleep(.015)
            self.check_origin()
        confirm()
        key = "MOUSE_LEFT"
        ack = worker.reserve(key)
        try:
            confirm()
            now = self.clock()
            if (not active_release_reservation(ack, key, now)
                    or ack["possibleHeld"] != [key]
                    or min(self.deadline, ack["deadlineMonotonicSeconds"])-now < .20
                    or now-self.guard.last_change > .15):
                raise Stop("insufficient coverage for IA travel")
            self.attempted = True
            if self.controls.send(key, True) is not True:
                raise Stop("OS refused IA travel click")
            while self.clock()-now < .045:
                self.sleep(.009)
                self._check(held=True)
                if not worker.alive:
                    raise Stop("IA travel worker exited during press")
        finally:
            # Do not clear a lease on an uncertain release, even after STOP.
            if self.attempted:
                release_control(self.controls, key, self.clock, self.sleep)
            status = worker.clear(key)
            if status.get("possibleHeld") != [] or status.get("stopped") is not False:
                raise Stop("IA travel release ledger did not clear")
        self.clicked = True

    def arrive(self) -> Frame:
        """Read only. Loading gaps are allowed here and nowhere during motion.

        A vanished popup alone proves nothing. Require a large relocation or
        changed zone and a stable, advancing pair under the same link. Never
        follow another actor, replacement IA, reload or changed counter.
        """
        if not self.clicked:
            raise Stop("no released travel click")
        origin = self.origin
        end = min(self.deadline, self.clock()+30.)
        previous = None
        while self.clock() < end:
            self._check()
            try:
                frame = self.screen.read()
            except InvalidFrame:
                previous = None
            else:
                if (frame.character, frame.actor, frame.epoch, frame.finished) != (
                        origin.character, origin.actor, origin.epoch, origin.finished):
                    raise Stop("identity or adventure changed during IA travel")
                require_zero(frame, origin)
                if frame.blocked or not frame.health:
                    raise Stop("player unavailable during IA travel")
                if relocated(origin, frame):
                    if previous and stable_pair(previous, frame):
                        self._check()
                        self.prior = previous
                        return frame
                    previous = frame
                else:
                    previous = None
            self.sleep(.025)
        raise Stop("IA arrival unconfirmed, check the RIFT travel prompt now")
