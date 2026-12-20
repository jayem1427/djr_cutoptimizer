/* djr_cutoptimizer: helical ramp planning and machine-feed helpers for the panel.
 *
 * Owned by this repo (not synced from cutcalculator). A classic script like optimizer.js:
 * in the palette it defines window.RampPlan; in Node, require() it.
 *
 * Geometry: the tool centre follows a helix of diameter dia and cuts full width from solid.
 * Between two teeth the whole tool moves by the centre feed per tooth, so that is the thickest
 * chip, whatever the helix diameter. The feed-at-the-wall correction, (dia + D) / dia, converts
 * a feed stated at the contour; it does not change the chip, and isn't used here.
 *
 * Units: mm, mm/min, degrees, rpm.
 */
(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.RampPlan = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const RAD = Math.PI / 180;
  const ANGLE_STEP = 0.25;            // degrees between the ramp angles tried
  const ANGLE_MAX = 15;               // never suggest a steeper helix than this
  const ANGLE_MIN = 0.5;              // never suggest a shallower helix than this
  /* Max ramp angle when the limit is blank: a typical tool-maker figure for an aluminium end mill.
     The end teeth only clear the floor up to their end clearance angle; steeper than that the heel
     of the end face rubs, which no force model sees. */
  const ANGLE_CEIL_DEFAULT = 3;
  /* Deepest slot one lap of the helix may cut, as a share of the tool diameter: the chips of a
     full-width slot have to climb out of a closed hole. */
  const PITCH_MAX_D = 0.5;
  /* Thinnest chip a ramp may take, as a share of the material's max chip: thinner,
     the edge rubs, heats the aluminium and welds it to the flutes. */
  const RAMP_CHIP_FRAC = 0.5;

  const pos = v => typeof v === "number" && isFinite(v) && v > 0;

  /* Depth one turn of the helix descends: the slot the tool cuts on each lap. */
  function pitch(dia, angle) { return Math.PI * dia * Math.tan(angle * RAD); }

  /* How fast the ramp goes down (mm/min) at a centre feed vf and ramp angle. */
  function descent(vf, angle) { return pos(vf) && pos(angle) ? vf * Math.tan(angle * RAD) : NaN; }

  /* The helix diameters to check. Fusion uses helicalRampDiameter when there's room and
     shrinks the helix down to minimumRampDiameter when there isn't, so both are checked and
     the slower answer wins: the wider helix cuts a deeper slot per lap. */
  function diameters(dia, minDia) {
    const out = [];
    if (pos(dia)) out.push(dia);
    if (pos(minDia) && (!out.length || minDia < out[0] - 1e-9)) out.push(minDia);
    return out;
  }

  /* Ramp angles to try: every ANGLE_STEP from ANGLE_MIN up to maxAngle (blank =
     ANGLE_CEIL_DEFAULT), plus the operation's own angle if it is inside that range. A steeper
     angle than maxAngle is never kept: it comes down. maxAngle null = the angle can't be
     changed, so only the current one is tried. */
  function anglesToTry(current, maxAngle) {
    if (!pos(current)) return [];
    if (maxAngle === null) return [current];
    const top = Math.min(pos(maxAngle) ? maxAngle : ANGLE_CEIL_DEFAULT, ANGLE_MAX);
    const out = [];
    for (let a = ANGLE_MIN; a < top - 1e-9; a += ANGLE_STEP) out.push(Math.round(a * 1000) / 1000);
    out.push(Math.round(top * 1000) / 1000);
    if (current < top - 1e-9 && current >= ANGLE_MIN && !out.some(a => Math.abs(a - current) < 1e-9)) out.push(current);
    return out.sort((x, y) => x - y);
  }

  /* Deepest slot one helix lap may cut for a tool of diameter D. */
  function maxPitch(D) { return pos(D) ? PITCH_MAX_D * D : NaN; }

  /* Thinnest chip (hex, mm) the ramp may take: the user's own minimum when set,
     else RAMP_CHIP_FRAC of the max chip. */
  function minRampChip(hexMax, userMin) {
    if (pos(userMin)) return userMin;
    return pos(hexMax) ? RAMP_CHIP_FRAC * hexMax : NaN;
  }

  /* Why a ramp is likely to trap chips, or null. depth = how far one ramp goes down (mm),
     dia = smallest helix centre diameter, D = tool diameter. */
  function evacuationRisk(depth, dia, D) {
    const out = [];
    if (pos(depth) && pos(D) && depth > D + 1e-9) out.push("deep");
    if (pos(dia) && pos(D) && dia < D - 1e-9) out.push("centre");
    return out.length ? out : null;
  }

  /* Pick the ramp angle that descends fastest inside the limits.
     evalAngle(angle) -> { vf } (centre feed, mm/min) or null when that angle isn't feasible.
     Ties within 1 % keep the shallower angle (easier on the tool for the same time).
     Returns { angle, vf, descent, result } or null when no angle works. */
  function chooseAngle(current, maxAngle, evalAngle) {
    let best = null;
    for (const a of anglesToTry(current, maxAngle)) {
      const r = evalAngle(a);
      if (!r || !pos(r.vf)) continue;
      const d = descent(r.vf, a);
      if (!best || d > best.descent * 1.01) best = { angle: a, vf: r.vf, descent: d, result: r };
    }
    return best;
  }

  /* Machines rarely reach the programmed feed on adaptive paths: acceleration and jerk limits
     slow every arc and direction change. If the machine only reaches pct % of the feed, the
     chip there is pct % as thick, so the min chip must hold at that feed. Returns the min chip
     to require at the programmed feed. pct blank, 0 or ≥ 100 means the full feed is reached. */
  function minChipAtFullFeed(hmMin, pct) {
    if (!pos(hmMin)) return hmMin;
    return pos(pct) && pct < 100 ? hmMin * 100 / pct : hmMin;
  }

  /* The ramp's thickest chip: its feed per tooth, from the programmed (centre) feed vf at rpm n, z flutes. */
  function rampFz(vf, n, z) { return pos(vf) && pos(n) && pos(z) ? vf / (n * z) : NaN; }

  /* The ramp feed to write. vf = the fastest feed inside the limits (its chip is already at or above
     chipMin). It is held to the cutting feed, except where that would thin the chip under chipMin:
     then the feed that just makes chipMin is used. */
  function capRampFeed(vf, cutVf, chipMin, n, z) {
    if (!pos(vf)) return NaN;
    if (!pos(cutVf) || vf <= cutVf) return vf;
    const floor = pos(chipMin) && pos(n) && pos(z) ? chipMin * n * z : 0;
    return Math.min(vf, Math.max(cutVf, floor));
  }

  /* Fastest centre feed (mm/min) the machine can hold round a helix of centre diameter dia (mm)
     with accel mm/s² of axis acceleration: a circle at v mm/s needs v² / (dia/2) towards its
     centre. accel blank = no cap (Infinity). */
  function accelFeedCap(accel, dia) {
    return pos(accel) && pos(dia) ? 60 * Math.sqrt(accel * dia / 2) : Infinity;
  }

  /* How far the machine itself gives (mm per N at the tool) for a stiffness in N/µm.
     Blank stiffness = a rigid machine (0), so deflection is the tool's alone. */
  function machineCompliance(stiffness) { return pos(stiffness) ? 1 / (stiffness * 1000) : 0; }

  /* Minutes to ramp down depth mm at a given descent rate. */
  function rampMinutes(depth, descentRate) { return pos(depth) && pos(descentRate) ? depth / descentRate : NaN; }

  return { ANGLE_STEP, ANGLE_MAX, ANGLE_MIN, ANGLE_CEIL_DEFAULT, PITCH_MAX_D, RAMP_CHIP_FRAC,
    maxPitch, minRampChip, evacuationRisk, pitch, descent, diameters, anglesToTry, chooseAngle,
    minChipAtFullFeed, rampFz, capRampFeed, accelFeedCap, machineCompliance, rampMinutes };
});
