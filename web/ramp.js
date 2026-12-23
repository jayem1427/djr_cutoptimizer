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
  /* Max ramp angle when the limit is blank and the material gives none: tool makers quote 1 to 3
     degrees for ferrous work (3 to 10 for non-ferrous, which the material table carries). */
  const ANGLE_CEIL_DEFAULT = 3;
  /* Steepest angle a blank Max ramp angle may reach when the end teeth need more than the
     material's value (tool makers quote 3 to 10 deg for non-ferrous). */
  const ANGLE_NEED_MAX = 10;
  /* The angle ceiling with Max ramp angle blank: the material's value (base), raised as far as the
     end teeth need to take endMin inside the thickest feed per tooth allowed (fzTop, mm), one
     step spare, never past ANGLE_NEED_MAX. */
  function angleCeilFor(base, endMin, fzTop){
    if(!(endMin > 0) || !(fzTop > 0) || endMin >= fzTop) return base;
    const need = Math.asin(endMin / fzTop) * 180 / Math.PI;
    if(need <= base) return base;
    return Math.max(base, Math.min(ANGLE_NEED_MAX, Math.ceil(need / ANGLE_STEP) * ANGLE_STEP + ANGLE_STEP));
  }
  /* Deepest slot one lap of the helix may cut, as a share of the tool diameter: the chips of a
     full-width slot have to climb out of a closed hole. */
  const PITCH_MAX_D = 0.5;
  /* Thinnest chip a ramp may take, as a share of the material's max chip: thinner,
     the edge rubs, heats the aluminium and welds it to the flutes. */
  const RAMP_CHIP_FRAC = 0.65;
  /* Share of the force, torque and power limits a helix may use. The force model sees the side
     teeth cutting a slot one lap deep; the end teeth's cut and recut chips come on top. */
  const LOAD_FRAC = 0.75;
  /* The helix an entry ramp should run on, as shares of the tool diameter: just under the tool
     (less its corner radii) so the hole is as wide as it gets with no post left standing in the
     middle, and no narrower than half the tool where Fusion has to shrink it. */
  const HELIX_D = 0.95, HELIX_MIN_D = 0.5;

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
  function anglesToTry(current, maxAngle, ceil) {
    if (!pos(current)) return [];
    if (maxAngle === null) return [current];
    const top = Math.min(pos(maxAngle) ? maxAngle : pos(ceil) ? ceil : ANGLE_CEIL_DEFAULT, ANGLE_MAX);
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
  function chooseAngle(current, maxAngle, evalAngle, ceil) {
    let best = null;
    for (const a of anglesToTry(current, maxAngle, ceil)) {
      const r = evalAngle(a);
      if (!r || !pos(r.vf)) continue;
      const d = descent(r.vf, a);
      if (!best || d > best.descent * 1.01) best = { angle: a, vf: r.vf, descent: d, result: r };
    }
    return best;
  }

  /* Share of a helix's metal the end teeth cut (the side teeth cut the rest), for a tool of
     diameter D on a helix of centre diameter dia: tool area over the area the tool sweeps. With no
     post left (dia <= D) that is (D / hole)^2; it does not depend on the angle. */
  function endShare(D, dia) {
    if (!pos(D) || !pos(dia)) return NaN;
    const post = Math.max(0, dia - D);
    return Math.min(1, D * D / ((D + dia) * (D + dia) - post * post));
  }

  /* Chip each end tooth takes (mm): how far the tool goes down between two teeth. Under the edge's
     own sharpness the end face ploughs instead of cutting, and aluminium welds to it. */
  function endChip(fz, angle) { return pos(fz) && pos(angle) ? fz * Math.sin(angle * RAD) : NaN; }

  /* Feed per tooth (mm) that gives the end teeth a chip of endMin at this angle. */
  function fzForEndChip(endMin, angle) { return pos(endMin) && pos(angle) ? endMin / Math.sin(angle * RAD) : 0; }

  /* The helix diameters to write for a tool of diameter D and corner radius r (mm):
     { dia, minDia }, rounded to 0.01 mm. */
  function helixFor(D, r) {
    if (!pos(D)) return null;
    const flat = D - 2 * (pos(r) ? r : 0), r2 = v => Math.round(v * 100) / 100;
    const dia = r2(Math.max(flat * HELIX_D, D * 0.25));
    return { dia, minDia: Math.min(dia, r2(D * HELIX_MIN_D)) };
  }

  /* Narrower helixes to fall back on, widest first, when the load limits can't carry the full one
     at an angle that feeds the end teeth: a narrower helix cuts less deep per lap at the same angle. */
  function helixSteps(D, r) {
    const h = helixFor(D, r);
    if (!h) return [];
    const out = [h.dia];
    for (const k of [0.8, 0.65, HELIX_MIN_D]) {
      const d = Math.round(D * k * 100) / 100;
      if (d < out[out.length - 1] - 1e-9 && d >= h.minDia - 1e-9) out.push(d);
    }
    return out;
  }

  /* What the hole a helix cuts looks like: "open" (no post, the tool sweeps the whole hole),
     "pin" (a post thinner than half the tool is left standing; it can snap off and jam) or
     "post" (a sturdy post, the tool runs in a trench exactly its own width). */
  function holeShape(D, dia) {
    if (!pos(D) || !pos(dia)) return null;
    return dia <= D + 1e-9 ? "open" : dia - D < 0.5 * D ? "pin" : "post";
  }

  /* Highest spindle speed (rpm) that keeps the edge of a tool of diameter D at or under vc m/min.
     vc blank = no cap (Infinity). */
  function rpmForSpeed(vc, D) { return pos(vc) && pos(D) ? vc * 1000 / (Math.PI * D) : Infinity; }

  /* A tool of diameter D on a circle that opens a hole of diameter open to diameter hole. Inside a
     hole it wraps further round than on a straight wall. { ae, max, mean }: the straight-wall
     stepover with the same wrap (mm), and the thickest and average chip as shares of the feed per
     tooth. null when there is nothing to cut, the tool doesn't fit the open hole, or the ring is
     wider than the tool (it would leave a post). */
  function ringCut(D, hole, open) {
    if (!pos(D) || !pos(open) || open < D || !(hole > open + 1e-9)) return null;
    const r = D / 2, R = hole / 2, e = R - r, o = open / 2;
    if (R - D > o + 1e-9) return null;
    const c = Math.max(-1, Math.min(1, (o * o - r * r - e * e) / (2 * r * e)));
    return { ae: r * (1 - c), max: c <= 0 ? 1 : Math.sqrt(1 - c * c), mean: (1 - c) / Math.acos(c) };
  }

  /* An open hole: depth per turn as a share of D, and how many times the min average chip the
     helix takes. The end teeth only touch a thin ring there. */
  const OPEN_PITCH_D = 0.04, OPEN_CHIP_X = 2;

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

  return { ANGLE_STEP, ANGLE_MAX, ANGLE_MIN, ANGLE_CEIL_DEFAULT, ANGLE_NEED_MAX, angleCeilFor, PITCH_MAX_D, RAMP_CHIP_FRAC, LOAD_FRAC, HELIX_D, HELIX_MIN_D,
    ringCut, OPEN_PITCH_D, OPEN_CHIP_X, endShare, endChip, fzForEndChip, helixFor, helixSteps, holeShape, rpmForSpeed,
    maxPitch, minRampChip, evacuationRisk, pitch, descent, diameters, anglesToTry, chooseAngle,
    minChipAtFullFeed, rampFz, capRampFeed, accelFeedCap, machineCompliance, rampMinutes };
});
