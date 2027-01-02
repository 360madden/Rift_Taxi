/*
 * Offline editor counterpart of route_plan.py. The classic script exposes
 * TaxiPlan.parse, validate and stringify. All three use detached JSON data.
 * No DOM, storage, network or game access. Saving intent grants no authority.
 */
(() => {
  "use strict";

  const SCHEMA = "taxi.route-plan/1";
  const MAX_BYTES = 1024 * 1024;
  const PLAN_KEYS = ["schema", "name", "zone", "mapId", "mapSha256", "intent",
    "axisOrder", "upAxis", "points", "requiresFreshQualification", "executionEligible"];
  const POINT_KEYS = ["name", "kind", "xyz", "action", "radius"];

  function check(ok, message) {
    if (!ok) throw new Error(message);
  }

  // Validate the editor's in-memory data as strictly as imported files.
  // Accessors, inherited fields and holes cannot stand in for JSON values.
  function dataField(object, key) {
    const field = Object.getOwnPropertyDescriptor(object, key);
    return field && field.enumerable && Object.hasOwn(field, "value");
  }

  function record(value, keys, label) {
    check(value && typeof value === "object" && !Array.isArray(value) &&
      Reflect.ownKeys(value).length === keys.length && keys.every(key => dataField(value, key)),
      label + " has missing or unexpected fields.");
  }

  function array(value, min, max, message) {
    check(Array.isArray(value) && value.length >= min && value.length <= max &&
      Reflect.ownKeys(value).length === value.length + 1, message);
    for (let i = 0; i < value.length; i++) check(dataField(value, i), message);
  }

  function label(value, field) {
    // Python isprintable permits ASCII spaces but excludes other separators
    // and Unicode category C. Count code points, including astral characters.
    check(typeof value === "string" && value.length > 0 && value.length <= 200 &&
      [...value].length <= 100 && value.trim() === value &&
      !/[\p{C}\p{Z}]/u.test(value.replace(/ /g, "")),
      field + " needs 1–100 printable characters without outer spaces.");
    return value;
  }

  function measure(value, field, min = -1000000, max = 1000000) {
    check(Number.isFinite(value) && value >= min && value <= max,
      field + " must be a number from " + min + " to " + max + ".");
    return value === 0 ? 0 : value;
  }

  function point(row, index, last) {
    const field = "Point " + (index + 1);
    record(row, POINT_KEYS, field);
    const {kind, action, xyz} = row;
    check(index !== 0 || kind === "guide", "Start the route with a guide.");
    check(last ? kind === "destination" : kind === "guide" || kind === "hard_stop",
      field + (last ? " must be the destination." : " must be a guide or hard stop."));
    let radius = null;
    if (action === "fight" && kind !== "guide") {
      radius = measure(row.radius, field + " fight radius", 1, 50);
    } else {
      check(action === "travel" && row.radius === null,
        field + " requires travel without a radius or a fight at a stop.");
    }
    array(xyz, 3, 3, field + " needs X, Y and Z.");
    const coordinates = [measure(xyz[0], field + " X"),
      xyz[1] === null ? null : measure(xyz[1], field + " Y"), measure(xyz[2], field + " Z")];
    return {name: label(row.name, field + " name"), kind, xyz: coordinates, action, radius};
  }

  function validate(plan) {
    record(plan, PLAN_KEYS, "Plan");
    check(plan.schema === SCHEMA, "Unsupported route plan version.");
    check(plan.requiresFreshQualification === true && plan.executionEligible === false,
      "Only offline plans requiring fresh qualification are supported.");
    const axes = plan.axisOrder;
    array(axes, 3, 3, "Use X, Y, Z coordinates.");
    check(axes[0] === "x" && axes[1] === "y" && axes[2] === "z" && plan.upAxis === "y",
      "Use X, Y, Z coordinates with Y up.");
    const {intent, mapId, mapSha256} = plan;
    check(intent === "travel" || intent === "travel_and_defend", "Unknown travel intent.");
    check(typeof mapId === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(mapId),
      "Invalid map ID.");
    check(mapSha256 === null || (typeof mapSha256 === "string" && /^[0-9a-f]{64}$/.test(mapSha256)),
      "Use a lowercase SHA-256 map hash or null.");
    array(plan.points, 2, 500, "A route needs 2–500 points.");
    const points = [];
    for (let i = 0; i < plan.points.length; i++) {
      const next = point(plan.points[i], i, i === plan.points.length - 1);
      if (i > 0) {
        const prior = points[i - 1].xyz;
        check(Math.hypot(next.xyz[0] - prior[0], next.xyz[2] - prior[2]) >= 1e-5,
          "Points " + i + " and " + (i + 1) + " need distinct horizontal positions.");
      }
      points.push(next);
    }
    return {schema: SCHEMA, name: label(plan.name, "Route name"), zone: label(plan.zone, "Zone"),
      mapId, mapSha256, intent, axisOrder: ["x", "y", "z"], upAxis: "y", points,
      requiresFreshQualification: true, executionEligible: false};
  }

  // Native JSON parsing discards earlier duplicate keys. Scan the structure
  // first, comparing decoded names even when one spelling uses Unicode escapes.
  // JSON.parse remains responsible for grammar and number conversion.
  function uniqueKeys(text, depth=4) {
    const stack = [];
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (ch === "{" || ch === "[") {
        check(stack.length < depth, "Unexpected nesting in route plan.");
        stack.push(ch === "{" ? new Set() : null);
      } else if (ch === "}" || ch === "]") {
        stack.pop();
      } else if (ch === '"') {
        const start = i;
        while (++i < text.length && text[i] !== '"') {
          if (text[i] === "\\") i++;
        }
        let next = i + 1;
        while (next < text.length && /\s/.test(text[next])) next++;
        const keys = stack[stack.length - 1];
        if (keys && text[next] === ":") {
          const key = JSON.parse(text.slice(start, i + 1));
          check(!keys.has(key), "The plan contains a duplicate JSON field.");
          keys.add(key);
        }
      }
    }
  }

  function parse(text) {
    check(typeof text === "string", "Choose a JSON route plan.");
    // Count UTF-8 bytes without relying on browser or Node globals.
    let bytes = 0;
    check(text.length <= MAX_BYTES, "Route plan exceeds 1 MiB.");
    for (const ch of text) {
      const code = ch.codePointAt(0);
      bytes += code < 128 ? 1 : code < 2048 ? 2 : code < 65536 ? 3 : 4;
    }
    check(bytes <= MAX_BYTES, "Route plan exceeds 1 MiB.");
    try {
      uniqueKeys(text);
      return validate(JSON.parse(text));
    } catch (error) {
      if (error instanceof SyntaxError) throw new Error("Invalid route plan JSON.");
      throw error;
    }
  }

  function stringify(plan) {
    return JSON.stringify(validate(plan), null, 2).replace(/</g, "\\u003c") + "\n";
  }

  globalThis.TaxiPlan = Object.freeze({parse, validate, stringify, uniqueKeys});
})();
