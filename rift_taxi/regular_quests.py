"""Synthetic regular quest journal for the shared offline pursuit worker.

mission() decodes a local practice choice. Journal.frame() reports only
unlocked objectives and their observed counts. The combat controller has
no access to the simulated patrol schedule or future journal updates.
No game, file or network access. IDs are fixtures, not live quest IDs.
"""
from dataclasses import dataclass

from .contracts import TraceError


@dataclass(frozen=True)
class Mission:
    """Two consecutive kill objectives, with the leader unlocked last."""
    id: str
    name: str
    pack: str
    species: str
    label: str
    total: int
    leader: str

    @property
    def tokens(self):
        # Two different wolves share a search area. Accept either first
        # and let fresh observations decide which one to chase next.
        return ("first","extra","second","boss") if self.total == 3 else ("first","second","boss")

    @property
    def rules(self):
        return {(self.id,self.pack):(self.species,), (self.id,self.leader):(self.leader,)}

    def describe(self):
        return dict(id=self.id,name=self.name,objectives=[
            dict(id=self.pack,label=self.label,name="Defeat "+self.label.lower(),total=self.total),
            dict(id=self.leader,label=self.leader.title(),name="Defeat the "+self.leader,total=1)])


_CATALOG = (Mission("wolves","Thin the pack","pack","wolf","Wolves",3,"alpha"),
            Mission("raiders","Road raiders","band","raider","Raiders",2,"chief"))


def mission(mode, credited):
    """Only a valid initial count is selectable. Later updates belong to the world."""
    selected = next((q for q in _CATALOG if q.id == mode),None)
    if selected is None or type(credited) is not int or not 0 <= credited <= selected.total+1:
        raise TraceError("invalid regular quest or starting progress")
    return selected


class Journal:
    """Store observed credit separately from mob health and route progress."""

    def __init__(self, quest, credited):
        self.quest = quest
        self.counts = [min(credited,quest.total),int(credited > quest.total)]
        self.info = quest.describe()

    @property
    def site(self):
        # First cluster, second cluster, leader, then no remaining hunt.
        if self.counts[1]:
            return None
        return max(0,2+self.counts[0]-self.quest.total)

    def frame(self, zone, pos, tick, areas, combat):
        """Translate counters into an observation with no future objectives."""
        objectives = []
        for task,done in zip(self.info["objectives"],self.counts,strict=True):
            complete = done == task["total"]
            markers = [] if complete else [dict(id=task["id"],zoneId=zone,xyz=areas[self.site].marker)]
            objectives.append(dict(id=task["id"],name=task["name"],done=done,total=task["total"],
                                   complete=complete,markers=markers))
            if not complete:
                break
        quest = dict(id=self.quest.id,name=self.quest.name,domain="regular",failed=False,
                     complete=self.site is None,objectives=objectives)
        return dict(time=tick*.5,zoneId=zone,xyz=pos,alive=True,combat=combat,instance=False,quest=quest)
