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
  /* The angle every helix gets, entry ramps and bores alike: the top of the 1 to 1.5 deg a machinist
     gives for ramps. A shop rule, not a model result. */
  const HELIX_ANGLE = 1.5;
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

  /* Share of a helix's metal the end teeth cut (the side teeth cut the rest), for a tool of
     diameter D on a helix of centre diameter dia: tool area over the area the tool sweeps. With no
     post left (dia <= D) that is (D / hole)^2; it does not depend on the angle. */
  function endShare(D, dia) {
    if (!pos(D) || !pos(dia)) return NaN;
    const post = Math.max(0, dia - D);
    return Math.min(1, D * D / ((D + dia) * (D + dia) - post * post));
  }

  /* Chip each end tooth takes (mm): how far the tool goes down between two teeth. Shown, not
     limited: under the edge's own sharpness the end face rubs, so air or coolant has to reach it. */
  function endChip(fz, angle) { return pos(fz) && pos(angle) ? fz * Math.sin(angle * RAD) : NaN; }

  /* The helix diameters to write for a tool of diameter D and corner radius r (mm):
     { dia, minDia }, rounded to 0.01 mm. */
  function helixFor(D, r) {
    if (!pos(D)) return null;
    const flat = D - 2 * (pos(r) ? r : 0), r2 = v => Math.round(v * 100) / 100;
    const dia = r2(Math.max(flat * HELIX_D, D * 0.25));
    return { dia, minDia: Math.min(dia, r2(D * HELIX_MIN_D)) };
  }

  /* Narrower helixes to fall back on, widest first, when the load limits can't carry the full
     one: a narrower helix cuts less deep per lap at the same angle. */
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

  return { HELIX_ANGLE, PITCH_MAX_D, RAMP_CHIP_FRAC, LOAD_FRAC, HELIX_D, HELIX_MIN_D,
    ringCut, OPEN_PITCH_D, OPEN_CHIP_X, endShare, endChip, helixFor, helixSteps, holeShape, rpmForSpeed,
    maxPitch, minRampChip, evacuationRisk, pitch, descent, diameters,
    minChipAtFullFeed, rampFz, accelFeedCap, machineCompliance, rampMinutes };
});
