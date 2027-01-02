/*
 * terrainReview(points, ground) samples a planned polyline in source XZ.
 * ground(x, z) returns terrain Y or null. Waypoint heights may describe a
 * deck or another floor and never fill in a gap. No browser, game or file
 * access. Results are advisory estimates and cannot establish clearance.
 */
(() => {
  "use strict";

  // Match the offline corridor's rise/run limit. Descents count too.
  const STEEP = 0.5;
  const INTERVAL_BUDGET = 4096;

  globalThis.terrainReview = function terrainReview(points, ground, possibleWater) {
    const legs = [];
    let uphill = 0, downhill = 0, knownXZ = 0, totalXZ = 0, maxGrade = null;

    // Split work fairly across the planner's bounded route. Each selected
    // interval costs at most two ground calls. Even a short leg gets a midpoint.
    const count = Math.min(500, Math.max(0, points.length - 1));
    // Reassign unused intervals from short legs before thinning long ones.
    const requests = Array.from({length:count}, (_,i)=>{
      const a=points[i].xyz, b=points[i+1].xyz;
      return 2*Math.ceil(Math.hypot(b[0]-a[0],b[2]-a[2])) || 0;
    }).sort((a,b)=>a-b);
    let remaining=INTERVAL_BUDGET, limit=remaining;
    for(const [i,needed] of requests.entries()){
      limit=Math.floor(remaining/(count-i));
      if(needed>=limit)break;
      remaining-=needed;
    }
    for (let index = 0; index < count; index++) {
      const a = points[index].xyz, b = points[index + 1].xyz;
      const dx = b[0] - a[0], dz = b[2] - a[2];
      const length = Math.hypot(dx, dz);
      if (!Number.isFinite(length) || length === 0) {
        legs.push({index, kind: "unknown", maxGrade: null});
        continue;
      }
      totalXZ += length;
      const intervals = 2 * Math.ceil(length);
      const selected = Math.min(intervals, limit);
      const sample = j => {
        const x = j === intervals ? b[0] : a[0] + dx * (j / intervals);
        const z = j === intervals ? b[2] : a[2] + dz * (j / intervals);
        return {x, z, y: ground(x, z)};
      };

      let known = 0, any = false, water = false, peak = null, last = -1, previous;
      for (let i = 0; i < selected; i++) {
        // The two-unit Watch grid is sampled at most half a unit apart.
        // On long legs distribute *short intervals* over the entire span.
        // Never subtract elevations across an unsampled or unknown stretch.
        const j = selected === intervals ? i : Math.round(i * (intervals - 1) / (selected - 1));
        const start = j === last ? previous : sample(j);
        const end = sample(j + 1);
        last = j + 1;
        previous = end;
        any ||= Number.isFinite(start.y) || Number.isFinite(end.y);
        if (!Number.isFinite(start.y) || !Number.isFinite(end.y)) {
          if (possibleWater && !water) water =
            (start.y===null && possibleWater(start.x,start.z)) || (end.y===null && possibleWater(end.x,end.z));
          continue;
        }
        // Use the actual XZ samples. Rounding a fractional step at large X
        // can otherwise push an exactly 50% slope above the threshold.
        const rise = end.y - start.y;
        const grade = Math.abs(rise) / Math.hypot(end.x - start.x, end.z - start.z);
        if (!Number.isFinite(grade)) continue;
        peak = Math.max(peak ?? 0, grade);
        uphill += Math.max(0, rise);
        downhill += Math.max(0, -rise);
        known++;
      }

      knownXZ += length * (known / intervals);
      if (peak !== null) maxGrade = Math.max(maxGrade ?? 0, peak);
      // Partial coverage takes precedence. Keep its known peak so a steep
      // section can still be displayed alongside the missing-data warning.
      const kind = !any ? "unknown" : known < intervals ? "partial" : peak > STEEP ? "steep" : null;
      if (kind) legs.push({index, kind, maxGrade: peak,...(water?{water:true}:{})});
    }
    // A route without a single observed interval has no ascent estimate.
    return {legs, uphill: knownXZ ? uphill : null, downhill: knownXZ ? downhill : null,
      knownXZ, totalXZ, maxGrade};
  };
})();
