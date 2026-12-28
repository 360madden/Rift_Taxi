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
from .guard import Guard, Scope, Stop, health_stop, require_zero
from .link import Frame, InvalidFrame
from .prompt import Offer, Word, read_words, recognize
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
        self.hover_verified = False
        self.prior: Frame | None = None
        # A successful transfer and an eligible fresh start can diverge.
        # These observations are for the private receipt only. The caller
        # may create an admission only from a normal return of arrive().
        self.landing: Frame | None = None
        self.lost_zero: Frame | None = None
        self._arrival_started = False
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

    def _read_offer(self, picture: bytes, *, hover: Word | None = None) -> Offer | None:
        """Keep checking the zero, cursor and deadline through either OCR pass."""
        with ThreadPoolExecutor(max_workers=1) as pool:
            job = pool.submit(read_words, self.screen.layout, picture, hover=hover)
            while not job.done():
                self.sleep(.02)
                self.check_origin()
            self.check_origin()
            return recognize(self.screen.layout, job.result())

    def identify(self) -> tuple[Offer, bytes]:
        """Use a worker thread for text only. The desktop stays on its owner thread."""
        self.check_origin()
        picture = self.screen.question()
        offer = self._read_offer(picture)
        if not offer:
            raise Stop("no recognized IA travel question, check the RIFT prompt now")
        return offer, picture

    def press(self, worker: ExternalReleaseSupervisor, offer: Offer, picture: bytes) -> None:
        """One positive button click, with no retry on ambiguous consumption."""
        if self.used or offer.layout != self.screen.layout:
            raise Stop("invalid or consumed IA offer")
        self.used = True

        def read_panel() -> bytes:
            """Sample on the desktop thread with the release worker alive."""
            self.check_origin()
            if worker.dry_run is not False or not worker.alive:
                raise Stop("IA travel release worker unavailable")
            current = self.screen.question(offer.point)
            self._check()
            self.guard.check(self.clock())
            return current

        if not offer.still_visible(picture, read_panel()):
            raise Stop("IA question changed before pointing")
        moved = self.pointer != offer.point
        if moved:
            if not self.controls.position(*offer.point):
                raise Stop("cannot point to IA travel")
            self.pointer = offer.point
        # A publication immediately after moving the pointer can show
        # a blend of two fonts. Wait for two distinct updates on a move,
        # checking ownership and zero throughout. Neither a repeated
        # sample nor a slow OCR call substitutes for a new publication.
        for _ in range(2 if moved else 1):
            at = self.clock()
            while self.guard.last_change <= at or self.clock()-at < .055:
                self.sleep(.015)
                self.check_origin()
        current = read_panel()
        if not offer.still_visible(picture, current):
            # Read the enlarged white label once, with no button held
            # or reserved. The second reading cannot redirect the click.
            if not moved or not offer.can_read_hover(picture, current):
                raise Stop("IA question changed or closed on hover")
            candidate = self._read_offer(current, hover=offer.words[-2])
            if candidate is None:
                raise Stop("unrecognized IA question or button text on hover")
            highlighted = offer.confirm_hover(candidate)
            if highlighted is None:
                raise Stop("IA question, button size or position changed on hover")
            offer, picture = highlighted, current
            if not offer.still_visible(picture, read_panel()):
                raise Stop("IA question changed during hover verification")
            self.hover_verified = True
        key = "MOUSE_LEFT"
        ack = worker.reserve(key)
        try:
            if not offer.still_visible(picture, read_panel()):
                raise Stop("IA question changed before the teleport click")
            self._check()
            now = self.clock()
            self.guard.check(now)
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
        follow another actor, replacement IA or reload. Shared progress
        after release permanently rules out movement, even if a later
        frame repaints the old zero. Keep observing only to distinguish a
        real landing from an unanswered offer within the original limit.
        """
        if not self.clicked or self._arrival_started:
            raise Stop("no unused released travel click")
        self._arrival_started = True  # even a failed observation spends the window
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
                if reason := health_stop(frame):
                    raise Stop(reason)
                if frame.blocked:
                    raise Stop("player unavailable during IA travel")
                # Only a known count for this exact row can lose freshness
                # without ending observation immediately. In particular, a
                # replacement row at 0 or an older grid is not a landing.
                if ((frame.quest, frame.objective, frame.total) !=
                        (origin.quest, origin.objective, origin.total)
                        or type(frame.done) is not int or not 0 <= frame.done <= origin.total
                        or type(frame.other_objectives_clear) is not bool):
                    raise Stop("cannot confirm the same counted IA objective during travel")
                if self.lost_zero is None and (frame.done or not frame.other_objectives_clear):
                    self.lost_zero = frame
                if relocated(origin, frame):
                    if previous and stable_pair(previous, frame):
                        self._check()
                        if self.clock() >= end:
                            break
                        self.prior, self.landing = previous, frame
                        if self.lost_zero is not None:
                            changed = self.lost_zero
                            detail = (f"The counter advanced to {changed.done}/{changed.total}"
                                      if changed.done else "Another objective was no longer clear")
                            raise Stop(f"Cannot start fresh. {detail} during travel.")
                        require_zero(previous, origin)
                        require_zero(frame, origin)
                        return frame
                    previous = frame
                else:
                    previous = None
            self.sleep(.025)
        raise Stop("IA arrival unconfirmed, check the RIFT travel prompt now")
