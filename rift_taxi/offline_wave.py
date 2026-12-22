"""Synthetic group fights for saved plan rehearsals only.

This private model has no device interface. Each wave spawns a fixed group
near the encounter origin. Only a confirmed simulated hit removes members.
The ordinary SavedRoute policy and its single-action limit stay independent.
"""
import math

from .offline_group import Attacker, GroupFrame, OfflineGroup
from .saved_route import SavedRoute


class WaveRoute(SavedRoute):
    """Use a separate group policy inside the existing released hold."""

    def observe_wave(self, token, xyz, count, recovered):
        """Provide the current actor pose without moving the original targets."""
        self.actor = xyz
        if token == getattr(self, "wave_id", None):
            return
        self.wave_id = token
        self.group = OfflineGroup(self.identity, token)
        self.recovered = recovered
        self.last_cast = None
        self.members = {}
        for n in range(count):
            angle = 2*math.pi*n/count
            self.members[f"{token}-{n}"] = (xyz[0]+.45*math.cos(angle), xyz[1],
                                             xyz[2]+.45*math.sin(angle))

    def _strike(self, sample, combat, planned):
        """Model cooldown, release and hit confirmation on subsequent frames."""
        if (self.was_moving or not sample.released or not sample.combat
                or not self.members or not (planned or self.defend)):
            return None
        targets = tuple(Attacker(key, pos, math.dist(self.actor,pos) <= 4, True)
                        for key,pos in self.members.items())
        ready = self.last_cast is None or sample.tick >= self.last_cast+1.
        ordinal = self.group.strikes
        frame = GroupFrame(sample.tick, self.wave_id, targets, ready,
                           ordinal if self.recovered else 0, ordinal)
        stop = self.points[self.target] if planned else None
        selected = self.group.update(sample, frame, origin=self.actor,
                                     center=stop["xyz"] if stop else None,
                                     radius=stop["radius"] if stop else None)
        if not selected:
            return None
        self.last_cast = sample.tick
        before = len(self.members)
        if self.recovered:
            for key in selected:
                del self.members[key]
        self.hit = dict(attackers=before, remaining=len(self.members),
                        targets=list(selected), encounter=self.wave_id)
        return "sweeping-strike"
