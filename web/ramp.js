/* djr_cutoptimizer: helical ramp planning and machine-feed helpers for the panel.
 *
 * Owned by djr_cutoptimizer (web/ramp.js); cutcalculator holds a copy (tools/sync_web.py). A classic script like optimizer.js:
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
  /* Share of the force, torque and power limits a helix may use. Power and torque include the end
     teeth (loadFactor); the rest is kept for recut chips: the 22 Dec helixes still measured about
     1.1 to 1.5 times the power modelled here. */
  const LOAD_FRAC = 0.75;
  /* The helix an entry ramp should run on, as shares of the tool diameter: just under the tool
     (less its corner radii) so the hole is as wide as it gets with no post left standing in the
     middle, and no narrower than half the tool where Fusion has to shrink it. */
  const HELIX_D = 0.95, HELIX_MIN_D = 0.5;
  /* Push along the spindle over the end teeth's cutting force. Three logged helixes gave 0.5 to 0.7
     (22 and 28 Dec 2026, 1/4" 3-flute, 6061, about 20 N of noise). */
  const END_PUSH = 0.65;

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

  /* A helix's cutting power over the power of its side teeth's slot (full width, one lap deep).
     The two sets of teeth share the metal by endShare; the end teeth's chip is far thinner, so each
     mm³ costs them (chip ratio)^-mc more. Side chip: the slot's average, 2/π of the feed per tooth. The
     feed cancels out, so this holds for every feed. The end teeth add torque and push, not side force:
     round a full turn their side forces cancel. */
  function loadFactor(D, dia, angle, mc) {
    const s = endShare(D, dia);
    if (!isFinite(s) || !pos(angle) || !(mc >= 0)) return NaN;
    const post = Math.max(0, dia - D), swept = ((D + dia) * (D + dia) - post * post) / (4 * D * dia);
    return swept * (1 - s + s * Math.pow(Math.sin(angle * RAD) * Math.PI / 2, -mc));
  }

  /* Push along the spindle (N) from the end teeth of a z-flute tool, each taking the chip h (mm). */
  function endPush(D, z, h, kc1, mc) {
    return pos(D) && pos(z) && pos(h) && pos(kc1) ? END_PUSH * z * D / 2 * h * kc1 * Math.pow(h, -mc) : NaN;
  }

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

  /* Thickest chip, as a share of the feed per tooth, when a tool of diameter D takes fin (mm) off the
     wall of a hole finished to diameter hole. Inside a hole the tool wraps further round than on a
     straight wall, so the chip is thicker than the stepover suggests. */
  function finishChip(D, hole, fin) {
    const r = D / 2, R = hole / 2, e = R - r;
    if (!pos(D) || !(e > 0) || !pos(fin)) return NaN;
    const c = ((R - fin) * (R - fin) - r * r - e * e) / (2 * r * e);
    return c <= 0 ? 1 : c >= 1 ? 0 : Math.sqrt(1 - c * c);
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

  const f = (v, d) => isFinite(v) ? Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }) : "–";
  const g = (v, s) => !isFinite(v) ? "–" : v === 0 ? "0" : f(v, Math.min(Math.max(0, s - 1 - Math.floor(Math.log10(Math.abs(v)))), 4));
  /* A helix's power and torque with the end teeth's cut added (k = loadFactor). */
  function withEnds(c, k){ if(k > 0){ c.Pc *= k; c.Mc *= k; c.Fc *= k; } return c; }
  /* One helix at one angle, as a full-width slot one lap deep: the lightest cut, i.e. the slowest feed
     that keeps the min ramp chip and the min average chip, checked against every limit. The wider of
     dias cuts the deeper lap, so it wins a tie.
     slowOk: when the acceleration cap would thin the chip under that floor at full rpm, the spindle
     slows to the speed that keeps it. { vf, edge, pitch: lap, dia, slowed (by that cap),
     chipMin } or { skip }. */
  function rampAt(C, t, Lo, dias, angle, slowOk, step){
    let out = null;
    const floor = Math.max(Lo.rampChip0 || 0, (Lo.hmMinBase || 0) / C.hmPerFz(t.D, t.D)) + (Lo.tir || 0);
    for(const dia of dias){
      const lap = pitch(dia, angle);
      if(lap > maxPitch(t.D) + 1e-9) return { skip: `one lap of the helix would cut ${g(lap,2)} mm deep, over half the tool diameter` };
      let r;
      /* The end teeth's share of the power and torque comes off those limits. */
      const k = loadFactor(t.D, dia, angle, t.mc);
      const cap = accelFeedCap(Lo.accelMax, dia), accel = cap < (Lo.vfmax > 0 ? Lo.vfmax : Infinity);
      const La = Object.assign({}, Lo, accel ? { vfmax: cap } : {});
      ["Tmax","Pmax"].forEach(q => { if(La[q] > 0) La[q] /= k > 0 ? k : 1; });
      if(accel && slowOk && floor > 0){
        const nKeep = Math.floor(cap / (t.z * floor * 1.001));
        if(nKeep > 0 && nKeep < (Lo.nmax > 0 ? Lo.nmax : Infinity)) La.nmax = nKeep;
      }
      try{ r = C.optimize(t, La, { aeLock: t.D, apLock: Math.max(lap, 0.01) }); }
      catch(e){ return { skip: "the ramp couldn’t be optimized" }; }
      if(!r.ok) return { skip: accel && r.n > 0 && rampFz(cap, r.n, t.z) < floor
        ? `the max acceleration limit (${g(Lo.accelMax,3)} mm/s²) holds a Ø ${g(dia,3)} mm helix to ${f(cap,0)} mm/min, a ${g(rampFz(cap, r.n, t.z),2)} mm chip, under the min ramp chip` : r.reason };
      /* optimize gives the fastest feed inside the limits; the lightest cut is the one at the floor. */
      const n = r.best.n, vf = floor > 0 ? Math.min(r.best.vf, Math.ceil(floor * n * t.z - 1e-6)) : r.best.vf;
      if(out && vf >= out.vf) continue;
      const edge = withEnds(Object.assign({}, r.best, C.describe(C.normTool(t), n, t.D, Math.max(lap, 0.01), vf / (n * t.z), step || 0.1)), k);
      out = { vf, edge, pitch: lap, dia, slowed: La.nmax !== Lo.nmax && n >= La.nmax - 1, chipMin: floor - (Lo.tir || 0) };
    }
    return out;
  }

  return { HELIX_ANGLE, PITCH_MAX_D, RAMP_CHIP_FRAC, LOAD_FRAC, HELIX_D, HELIX_MIN_D, END_PUSH,
    finishChip, endShare, endChip, loadFactor, endPush, withEnds, rampAt, helixFor, helixSteps, holeShape, rpmForSpeed,
    maxPitch, minRampChip, evacuationRisk, pitch, descent, diameters,
    minChipAtFullFeed, rampFz, accelFeedCap, machineCompliance, rampMinutes };
});
