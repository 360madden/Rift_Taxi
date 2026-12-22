/*
 * Offline XZ review for a plotted list of route points and planner features.
 * routeReview reports at most one footprint per leg. These outlines may span
 * open air or the wrong floor. Neither a crossing nor an empty list decides
 * collision, clearance or movement. No DOM, file or runtime dependencies.
 */
(() => {
  "use strict";

  function outlines(features) {
    const bridges = [], structures = [];
    // Bound drag-time work even for a pathological layer. The original
    // Watch layer contains 1,123 features and 4,528 relevant vertices.
    for (let i = 0; i < Math.min(features.length, 4096); i++) {
      const feature = features[i];
      if (!feature || typeof feature.name !== "string" || typeof feature.id !== "string") continue;
      // Some Silverwood fences are tagged "other" alongside decorative
      // plants, props and effects. Only the separate walk-height tree parts
      // are blockers. The full-height envelope may include a broad canopy.
      const {kind, name} = feature;
      if (kind === "bridge") bridges.push(feature);
      else if (kind === "building" || kind === "rock" || kind === "trunk" || kind === "bound" ||
               (kind === "other" && /^fence\b/i.test(name))) structures.push(feature);
    }
    // Separate budgets prevent structures earlier in the layer from
    // consuming the bridge review budget.
    return [bounded(bridges), bounded(structures)];
  }

  function bounded(group) {
    let remaining = 12000;
    const shapes = [];
    for (const {polygon, name, id} of group) {
      if (!Array.isArray(polygon) || polygon.length < 3 || polygon.length > remaining) continue;
      remaining -= polygon.length;
      let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
      for (const p of polygon) {
        if (!Array.isArray(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1])) {
          left = NaN;
          break;
        }
        left = Math.min(left, p[0]);
        right = Math.max(right, p[0]);
        top = Math.min(top, p[1]);
        bottom = Math.max(bottom, p[1]);
      }
      if (Number.isFinite(left)) shapes.push({polygon, left, right, top, bottom, name, id});
    }
    return shapes;
  }

  function entry(a, b, polygon) {
    // Fraction along the closed leg to its first boundary contact. A leg
    // ending inside must cross an edge unless it also starts inside.
    const x = a[0], z = a[2], dx = b[0] - x, dz = b[2] - z;
    const square = dx * dx + dz * dz;
    let inside = false, first = Infinity;
    let p = polygon[polygon.length - 1];
    for (const q of polygon) {
      const u = p[0] - x, v = p[1] - z;
      const ex = q[0] - p[0], ez = q[1] - p[1];
      if ((p[1] > z) !== (q[1] > z) && u - v * ex / ez > 0) inside = !inside;
      const det = dx * ez - dz * ex;
      const side = u * dz - v * dx;
      if (det !== 0) {
        const t = (u * ez - v * ex) / det;
        const edge = side / det;
        if (t >= 0 && t <= 1 && edge >= 0 && edge <= 1) first = Math.min(first, t);
      } else if (side === 0 && square > 0) {
        // Collinear overlap, including a corner or a reversed boundary.
        const t = (u * dx + v * dz) / square;
        const end = t + (ex * dx + ez * dz) / square;
        if (Math.max(t, end) >= 0 && Math.min(t, end) <= 1) {
          first = Math.min(first, Math.max(0, Math.min(t, end)));
        }
      }
      p = q;
    }
    return inside ? 0 : first;
  }

  function earliest(a, b, shapes) {
    const left = Math.min(a[0], b[0]), right = Math.max(a[0], b[0]);
    const top = Math.min(a[2], b[2]), bottom = Math.max(a[2], b[2]);
    let match = null, best = Infinity;
    for (const shape of shapes) {
      if (shape.left > right || shape.right < left || shape.top > bottom || shape.bottom < top) continue;
      const t = entry(a, b, shape.polygon);
      if (t < best) {
        match = shape;
        best = t;
        if (best === 0) break;
      }
    }
    return match;
  }

  globalThis.routeReview = function routeReview(points, features) {
    const [bridges, structures] = outlines(Array.isArray(features) ? features : []);
    const legs = [];
    let missingHeight = 0;
    for (let i = 0; i < Math.min(points.length, 500); i++) {
      const b = points[i].xyz;
      if (!Number.isFinite(b[1])) missingHeight++;
      if (!i) continue;
      const a = points[i - 1].xyz;
      const bridge = earliest(a, b, bridges);
      const match = bridge || earliest(a, b, structures);
      if (match) legs.push({index: i - 1, kind: bridge ? "bridge" : "footprint",
        name: match.name, id: match.id});
    }
    return {legs, missingHeight};
  };
})();
