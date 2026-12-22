"""Offline Watch motion, key transport and timestamped sensor transport.

All clocks are integer multiples of the legacy 20 ms Watch tick. No OS
keyboard, game, sibling, network or physical clock is consulted. The
plant owns *actual* responses. The driver never receives these queues,
future samples, velocity, acceleration, or the random seed.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import heapq
import math
import random

from .watch_sim import DT, IDLE

MS = round(1000 * DT)
KEYS = (IDLE, "W", "A", "D", "WA", "WD")
MAX_AGE = 15           # A delayed reading cannot refresh its own capture tick.
QUIET_TICKS = 15       # 300 ms of steady evidence, separate from queue drain.
MAX_TICKS = 4500       # 90 s, including bounded waits and recovery attempts.


def bounded(value, name, low, high, *, integer=False):
    """Reject NaN, booleans and nonsensical ranges before any simulation."""
    valid = type(value) is int if integer else type(value) in (float, int)
    if not valid or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")


@dataclass(frozen=True, slots=True)
class Response:
    """Maximum speed (source units/s) and yaw rate (degrees/s).

    Ramp times are milliseconds from rest to maximum, or maximum to rest.
    Empirical speed/turn anchors do not identify these time constants.
    """
    speed: float = 6.1
    turn: float = 180.
    accel_ms: int = 60
    brake_ms: int = 60
    spin_ms: int = 40

    def __post_init__(self):
        bounded(self.speed, "speed", 3, 9)
        bounded(self.turn, "turn", 90, 240)
        for key in ("accel_ms", "brake_ms", "spin_ms"):
            bounded(getattr(self, key), key, 10, 400, integer=True)


@dataclass(frozen=True, slots=True)
class Timing:
    """Open-loop environment settings, unknown to the steering policy.

    Delays represent local key acceptance and observation delivery, not
    server ping. Capture interval and delays are independent controls.
    """
    key_ms: int = 40
    key_jitter_ms: int = 20
    read_ms: int = 60
    read_jitter_ms: int = 40
    sample_ms: int = 60
    loss_pct: int = 0
    spike_pct: int = 0
    noise: float = .003
    sample_jitter_ms: int = 0

    def __post_init__(self):
        for key in ("key_ms", "key_jitter_ms", "read_ms", "read_jitter_ms",
                    "sample_ms", "sample_jitter_ms"):
            value = getattr(self, key)
            bounded(value, key, MS if key == "sample_ms" else 0, 600, integer=True)
            if value % MS:
                raise ValueError(f"{key} must be a multiple of {MS} ms")
        if self.sample_jitter_ms >= self.sample_ms:
            raise ValueError("sample jitter must be smaller than the sample interval")
        bounded(self.loss_pct, "loss_pct", 0, 100, integer=True)
        bounded(self.spike_pct, "spike_pct", 0, 100, integer=True)
        bounded(self.noise, "noise", 0., .10)


@dataclass(frozen=True, slots=True)
class TraceTiming(Timing):
    """An ordered capture clock replaces just sample_ms and sample_jitter_ms.

    Keep the original random timing schema byte-stable for archived runs.
    Input, delivery, noise and loss still have their normal semantics.
    """
    gaps_us: tuple[int, ...] = ()

    def __post_init__(self):
        Timing.__post_init__(self)
        if type(self.gaps_us) is not tuple or not 1 <= len(self.gaps_us) <= 1024:
            raise ValueError("expected 1–1024 capture gaps")
        for gap in self.gaps_us:
            bounded(gap, "capture gap in microseconds", MS*1000, 600000, integer=True)


@dataclass(frozen=True, slots=True)
class Motion:
    """World velocity and yaw rate retain momentum independently of held keys."""
    xyz: tuple
    yaw: float
    vx: float = 0.
    vz: float = 0.
    omega: float = 0.

    @property
    def speed(self):
        return math.hypot(self.vx, self.vz)

    @property
    def still(self):
        return self.vx == self.vz == self.omega == 0.


def integrate(state, keys, model, dt=DT):
    """One acceleration-limited world-space step in the X/Z plane.

    Angular speed approaches its target under a bounded torque. The gait
    approaches a *vector* target, so heading changes can leave sideways
    velocity and W-up coasts in the last travel direction. For a saturated
    ramp integrate exactly to the target then cruise for the remainder.
    Static floor projection and moving-object checks belong to the caller.
    """
    if keys not in KEYS:
        raise ValueError("invalid simulated keys")
    target = model.turn * (("D" in keys) - ("A" in keys))
    delta = target - state.omega
    angular_time = abs(delta) * model.spin_ms / (model.turn * 1000)
    omega = target if angular_time <= dt else state.omega + delta * dt/angular_time
    rotation = omega*dt + (state.omega-omega)*min(dt, angular_time)*.5
    angle = math.radians(state.yaw + rotation*.5)
    if "W" in keys:
        tx, tz = model.speed*math.cos(angle), model.speed*math.sin(angle)
        ramp = model.accel_ms
    else:
        tx, tz = 0., 0.
        ramp = model.brake_ms
    dx, dz = tx-state.vx, tz-state.vz
    duration = math.hypot(dx, dz)*ramp/(1000*model.speed)
    if duration <= dt:
        vx, vz = tx, tz
    else:
        vx, vz = state.vx + dx*dt/duration, state.vz + dz*dt/duration
    half = min(duration, dt)*.5
    x, y, z = state.xyz
    end = (x+vx*dt+(state.vx-vx)*half, y, z+vz*dt+(state.vz-vz)*half)
    return Motion(end, (state.yaw+rotation) % 360., vx, vz, omega)


@dataclass(frozen=True, slots=True)
class Observation:
    """The entire measured world available to a controller at delivery.

    A capture contains a pose and a finite-range snapshot of current boxes.
    No scheduled expiry, obstacle trajectory, applied keys or future truth.
    """
    tick: int
    xyz: tuple
    yaw: float
    seen: tuple = ()


class KeyChannel:
    """Ordered key transitions under a time-varying delay.

    An unchanged command generates no new edge. Two edges may not overtake
    or collapse onto the same tick. Queueing therefore matters even when
    jitter would deliver UP first. Emergency release latches immediately,
    cancels pending transitions and leaves residual velocity to the plant.
    """
    def __init__(self):
        self.queue = deque()
        self.request = self.applied = IDLE
        self.latched = False
        self.edges = []
        self.cancelled = 0

    def step(self, tick, request, delay):
        if request not in KEYS or delay < 0:
            raise ValueError("invalid key request or delay")
        if self.latched:
            return IDLE
        if request != self.request:
            due = max(tick+delay, self.queue[-1][0]+1 if self.queue else tick)
            self.queue.append((due, request))
            self.edges.append(dict(requested=tick, due=due, keys=request))
            self.request = request
        if self.queue and self.queue[0][0] <= tick:
            _, self.applied = self.queue.popleft()
        return self.applied

    def stop(self):
        self.latched = True
        self.cancelled += len(self.queue)
        self.queue.clear()
        self.request = self.applied = IDLE


class Link:
    """Independent seeded channels with a clock independent of controller choices.

    The key process has short correlated runs of high or low latency. Read
    jitter is sampled independently per capture, permitting late/out-of-order
    packets. Every tick advances the key stream even with no new edge. Each
    capture consumes identical random draws even during forced blackouts.
    Thus paired controllers on the same seed face the same timing field.
    """
    def __init__(self, timing, seed):
        bounded(seed, "seed", 0, 2**32-1, integer=True)
        self.settings = timing
        self.key_rng = random.Random(seed ^ 0xA795F)
        self.read_rng = random.Random(seed ^ 0x673C1)
        self.sample_rng = random.Random(seed ^ 0x523B1)
        self.next_capture = 0
        if isinstance(timing, TraceTiming):
            self.phase = self.sample_rng.randrange(len(timing.gaps_us))
            self.due_us = 0
        self.key_delay = timing.key_ms // MS
        self.pending = []
        self.newest = None
        self.delivered = self.discarded = self.dropped = self.captured = 0
        self.packets = []

    def delay(self):
        cfg = self.settings
        # Refresh the latent latency on ~1 in 4 ticks. Occasional bursts
        # model temporary scheduler contention, not measured server behavior.
        if self.key_rng.random() < .25:
            j = cfg.key_jitter_ms // MS
            lag = cfg.key_ms // MS + self.key_rng.randint(-j, j)
            if self.key_rng.random()*100 < cfg.spike_pct:
                lag += 3
            self.key_delay = max(0, lag)
        return self.key_delay

    def capture(self, tick, state, seen=(), blackout=False):
        """Capture clock is authoritative, irrespective of delivery time."""
        cfg = self.settings
        if tick < self.next_capture:
            return
        # A fluctuating reader cadence and a delayed delivery are distinct
        # effects. Advance the sampling clock even if this packet is lost.
        if isinstance(cfg, TraceTiming):
            # Advance the original clock even for a lost observation.
            # Delay to the next 20 ms frame. Rounding every individual
            # interval would drift and erase the short bursts of reads.
            self.due_us += cfg.gaps_us[(self.phase+self.captured) % len(cfg.gaps_us)]
            step = MS*1000
            self.next_capture = (self.due_us+step-1)//step
        else:
            jitter = cfg.sample_jitter_ms // MS
            self.next_capture = tick + cfg.sample_ms//MS + self.sample_rng.randint(-jitter, jitter)
        self.captured += 1
        rng = self.read_rng
        lost = rng.random()*100 < cfg.loss_pct
        j = cfg.read_jitter_ms // MS
        lag = max(0, cfg.read_ms // MS + rng.randint(-j, j))
        if rng.random()*100 < cfg.spike_pct:
            lag += 6
        # Separate capture noise from command jitter. Quantization approximates
        # source coordinate precision, not the error of an actual live reader.
        x, y, z = state.xyz
        n = cfg.noise
        xyz = (round(x+rng.uniform(-n, n), 4), round(y, 4), round(z+rng.uniform(-n, n), 4))
        yaw = (state.yaw + rng.uniform(-n, n)*30) % 360.
        if blackout or lost:
            self.dropped += 1
            self.packets.append((tick, None))
            return
        obs = Observation(tick, xyz, yaw, tuple(seen))
        self.packets.append((tick, tick+lag))
        heapq.heappush(self.pending, (tick+lag, tick, obs))

    def receive(self, tick):
        """Consume eligible packets without allowing a late pose to rewind time."""
        fresh = None
        while self.pending and self.pending[0][0] <= tick:
            _, _, obs = heapq.heappop(self.pending)
            if self.newest is not None and obs.tick <= self.newest.tick:
                self.discarded += 1
                continue
            self.newest = fresh = obs
            self.delivered += 1
        return fresh
