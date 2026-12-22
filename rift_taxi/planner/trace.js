/*
 * Simplify one offline freehand stroke in source XZ units. No height,
 * snapping, input or map access. The editor owns the route point budget.
 */
(() => {
  "use strict";

  globalThis.simplifyStroke = function simplifyStroke(pointsXZ, tolerance) {
    if (!Array.isArray(pointsXZ) || pointsXZ.length > 4096) {
      throw new Error("A stroke can contain at most 4,096 samples.");
    }
    if (!Number.isFinite(tolerance) || tolerance < 0) {
      throw new Error("Use a finite, nonnegative stroke tolerance.");
    }
    const points = [];
    for (const pair of pointsXZ) {
      if (!Array.isArray(pair) || pair.length !== 2 ||
          !Number.isFinite(pair[0]) || !Number.isFinite(pair[1]) ||
          Math.abs(pair[0]) > 1000000 || Math.abs(pair[1]) > 1000000) {
        throw new Error("Stroke samples must be valid map X, Z pairs.");
      }
      // Drop motionless samples only. Revisiting a location can close a loop.
      const last = points[points.length - 1];
      if (!last || pair[0] !== last[0] || pair[1] !== last[1]) points.push([pair[0], pair[1]]);
    }
    if (points.length <= 2) return points;

    // Iterative Ramer–Douglas–Peucker. Each split retains a new interior
    // point, so even a worst-case sawtooth takes fewer than 8.4M checks.
    const end = points.length - 1;
    const keep = new Uint8Array(points.length);
    keep[0] = keep[end] = 1;
    const stack = [0, end];
    while (stack.length) {
      const hi = stack.pop(), lo = stack.pop();
      const [x, z] = points[lo], [u, v] = points[hi];
      const dx = u - x, dz = v - z, span = dx * dx + dz * dz;
      // A closed stroke needs a second anchor, even at a coarse tolerance.
      let split = -1, worst = span ? tolerance * tolerance : -1;
      let peak = 0, peakAt = lo;
      for (let i = lo + 1; i < hi; i++) {
        const px = points[i][0] - x, pz = points[i][1] - z;
        const along = px * dx + pz * dz;
        // Distance to the finite segment preserves overshoots at either end.
        let error;
        if (along <= 0) error = px * px + pz * pz;
        else if (along >= span) error = (px - dx) ** 2 + (pz - dz) ** 2;
        else error = (px * dz - pz * dx) ** 2 / span;
        if (error > worst) {
          worst = error;
          split = i;
        }
        // A retrace inside a straight segment can have zero lateral error.
        // Split at its turning point to keep a significant change of direction.
        if (along > peak) {
          peak = along;
          peakAt = i;
        } else if (peakAt > lo && (peak - along) ** 2 > worst * span) {
          worst = (peak - along) ** 2 / span;
          split = peakAt;
        }
      }
      if (split < 0) continue;
      keep[split] = 1;
      if (split > lo + 1) stack.push(lo, split);
      if (hi > split + 1) stack.push(split, hi);
    }
    return points.filter((_, i) => keep[i]);
  };
})();
