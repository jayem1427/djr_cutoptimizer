// Tests web/ramp.js (helical ramp planning). Run with: node --test tests/web_ramp.test.js
// Numbers come from the R2 Rough - 3D Adaptive #12 case: 9.525 mm 3-flute, 6061,
// ramp 275 mm/min at 16,000 rpm, 1.2°, helicalRampDiameter 9.05 mm, the G-code helix ~6 mm.
const test = require("node:test");
const assert = require("node:assert/strict");
const R = require("../web/ramp.js");
const C = require("../web/optimizer.js");

const near = (got, want, tol, label) =>
  assert.ok(Math.abs(got - want) <= tol, `${label}: got ${got}, want ${want} ± ${tol}`);

// Between two teeth the whole tool moves by the centre feed per tooth, and the ramp cuts full
// width, so the thickest chip is the centre feed per tooth at any helix diameter. This walks the
// real tooth path: tip = centre(t) + R·u(ωt), chip = R − distance from the tool centre to the
// surface the previous tooth left on the same ray.
function simMaxChip(D, Dh, fz, z) {
  const R0 = D / 2, Rh = Dh / 2, w = 2 * Math.PI, om = fz * z / Rh;
  const c = t => [Rh * Math.cos(om * t), Rh * Math.sin(om * t)];
  let best = 0;
  for (let i = 1; i < 360; i++) {
    const t = 5 + i / 360, th = w * t, [cx, cy] = c(t);
    const q = s => { const [px, py] = c(s), a = w * s + 2 * Math.PI / z;
      return [px + R0 * Math.cos(a) - cx, py + R0 * Math.sin(a) - cy]; };
    const f = s => { const [x, y] = q(s); return Math.sin(Math.atan2(y, x) - th); };
    let lo = t - 1 / z - 0.08, hi = t - 1 / z + 0.08;
    if (f(lo) * f(hi) > 0) continue;
    for (let k = 0; k < 60; k++) { const m = (lo + hi) / 2; if (f(lo) * f(m) <= 0) hi = m; else lo = m; }
    const [x, y] = q((lo + hi) / 2);
    best = Math.max(best, R0 - Math.hypot(x, y));
  }
  return best;
}
test("ramp chip is the centre feed per tooth at every helix diameter", () => {
  for (const [D, Dh] of [[6.35, 15], [6.35, 8], [6.35, 6.35], [9.525, 6], [6.35, 3.175]])
    near(simMaxChip(D, Dh, 0.03, 3), 0.03, 3e-4, `D ${D} on a Ø${Dh} helix`);
  near(R.rampFz(2160, 24000, 3), 0.03, 1e-12, "rampFz");
  assert.ok(Number.isNaN(R.rampFz(0, 24000, 3)));
});

test("pitch and descent", () => {
  near(R.pitch(6, 1.5), 0.4935, 1e-3, "pitch");
  near(R.descent(275, 1.5), 7.2, 0.01, "R2 ramp descends ~7 mm/min");
  near(R.descent(900, 3), 47.17, 0.01, "proposed ramp");
  near(R.rampMinutes(19.5, R.descent(275, 1.5)), 2.71, 0.01, "minutes");
  assert.ok(Number.isNaN(R.descent(0, 3)));
});

test("R2's current ramp rubs", () => {
  const fz = R.rampFz(275, 16000, 3);
  near(fz, 0.00573, 2e-5, "feed per tooth");
  // as a full-width slot the average chip is 2/π of fz
  const c = C.describe(C.normTool({ D: 9.525, z: 3, helix: 45, kc1: 295, mc: 0.25, rake: 0, kappa: 90 }),
    16000, 9.525, R.pitch(6, 1.5), fz, 0.1);
  near(c.hm, fz * 2 / Math.PI, 1e-3, "slot average chip");
});

test("diameters: the small helix Fusion may shrink to is checked too", () => {
  assert.deepEqual(R.diameters(9.05, 4.76), [9.05, 4.76]);
  assert.deepEqual(R.diameters(9.05, null), [9.05]);
  assert.deepEqual(R.diameters(9.05, 9.05), [9.05]);
  assert.deepEqual(R.diameters(9.05, 12), [9.05]);
});

test("pitch cap, min ramp chip and evacuation flags", () => {
  near(R.maxPitch(6.35), 3.175, 1e-9, "half the diameter");
  near(R.minRampChip(0.0508), 0.033, 1e-4, "65 % of the max chip");
  assert.equal(R.minRampChip(0.0508, 0.03), 0.03);                    // the user's own value wins
  assert.deepEqual(R.evacuationRisk(9.9, 15, 6.35), ["deep"]);        // the recess ramp that welded
  assert.deepEqual(R.evacuationRisk(5.5, 6, 6.35), ["centre"]);
  assert.equal(R.evacuationRisk(3, 15, 6.35), null);
});

// The 100 W motor mount, OP1-4 Recess rough: 1/4" 3-flute, 6061, Ø15 helix, 24,000 rpm.
// It was programmed at 2° and 1537 mm/min (a 0.021 mm chip) and welded chips on the first ramp.
test("motor mount recess ramp: 1.5 deg at the min ramp chip is a far lighter cut than 5 deg", () => {
  const t = C.normTool({ D: 6.35, z: 3, helix: 45, kc1: 295, mc: 0.25 }), chip = R.minRampChip(0.008 * 6.35);
  assert.ok(R.rampFz(1537, 24000, 3) < chip, "the welded ramp's side chip was under the minimum");
  assert.equal(R.HELIX_ANGLE, 1.5);
  const peak = (a, fz) => C.describe(t, 12231, 6.35, R.pitch(6.03, a), fz, 0.1).peak;
  assert.ok(peak(R.HELIX_ANGLE, chip) < 0.3 * peak(5, 0.0508), "side force");
});

test("feed reached raises the min chip at the programmed feed", () => {
  near(R.minChipAtFullFeed(0.005, 50), 0.01, 1e-12, "50 %");
  assert.equal(R.minChipAtFullFeed(0.005, ""), 0.005);
  assert.equal(R.minChipAtFullFeed(0.005, 100), 0.005);
  assert.equal(R.minChipAtFullFeed(0.005, 150), 0.005);
  assert.equal(R.minChipAtFullFeed(undefined, 50), undefined);
});

test("machineCompliance: N/µm to mm of give per N, blank = rigid", () => {
  // 5 N/µm: 30 N moves the tool 6 µm
  near(30 * R.machineCompliance(5), 0.006, 1e-12, "30 N at 5 N/µm");
  assert.equal(R.machineCompliance(undefined), 0);
  assert.equal(R.machineCompliance(0), 0);
});

test("accelFeedCap: centripetal acceleration v²/(Dh/2) caps the helix feed", () => {
  // 12 mm helix, 300 mm/s²: v = sqrt(300·6) = 42.43 mm/s = 2546 mm/min
  near(R.accelFeedCap(300, 12), 2545.58, 0.01, "cap");
  const v = R.accelFeedCap(300, 12) / 60;
  near(v * v / 6, 300, 1e-9, "acceleration back from the feed");
  near(R.accelFeedCap(300, 8) / R.accelFeedCap(300, 12), Math.sqrt(8 / 12), 1e-12, "smaller helix, lower cap");
  assert.equal(R.accelFeedCap(undefined, 12), Infinity);
  assert.equal(R.accelFeedCap(0, 12), Infinity);
  // 60 mm/s² on that helix: 1138 mm/min, 0.016 mm a tooth at 24,000 rpm with 3 flutes: under a 0.025 mm min ramp chip
  assert.ok(R.rampFz(R.accelFeedCap(60, 12), 24000, 3) < 0.025);
});

// ---- the helix model: what the end teeth cut, and the helix that feeds them

// Height-field check of endShare: a cell first covered by the tool is cut down to the tip by the
// side teeth; any lowering while it stays covered is the end teeth's.
function simEndShare(D, Dh, angle) {
  const Rt = D / 2, Rh = Dh / 2, cell = 0.08, ext = Rh + Rt + 0.4, N = Math.ceil(2 * ext / cell);
  const H = new Float64Array(N * N), was = new Uint8Array(N * N), lap = 500, p = R.pitch(Dh, angle);
  let side = 0, end = 0;
  for (let i = 0; i < 5 * lap; i++) {
    const th = 2 * Math.PI * i / lap, z = -p * i / lap, cx = Rh * Math.cos(th), cy = Rh * Math.sin(th);
    for (let a = 0; a < N; a++) for (let b = 0; b < N; b++) {
      const x = -ext + a * cell, y = -ext + b * cell, k = a * N + b, cov = (x - cx) ** 2 + (y - cy) ** 2 <= Rt * Rt;
      if (cov && H[k] > z) { if (i >= 3 * lap) { if (was[k]) end += H[k] - z; else side += H[k] - z; } H[k] = z; }
      was[k] = cov ? 1 : 0;
    }
  }
  return end / (side + end);
}
test("end teeth cut tool area over swept area of the metal, at any angle", () => {
  near(R.endShare(6.35, 15), 6.35 / 60, 1e-9, "trench round a post: D / (4 Dh)");
  near(R.endShare(6.35, 3.65), 0.403, 1e-3, "no post: (D / hole)^2");
  for (const [D, Dh, a] of [[6.35, 15, 3], [6.35, 6.03, 5], [6.35, 3.65, 3]])
    near(simEndShare(D, Dh, a), R.endShare(D, Dh), 0.02, `sim D ${D} on Ø${Dh}`);
  assert.ok(Number.isNaN(R.endShare(0, 5)));
});

// Logged helixes, 1/4" 3-flute in 6061 at 12,228 rpm, cutting run less the same move in air
// (22 Dec 2026; the third, 28 Dec, less the air part of its own ramp). side and push from the axis torques at
// 7.18 N per %, about 20 N of noise. watts from the spindle amps with a rough motor model: the low
// and high ends of how much of the 1.72 A idle is friction.
const LOGGED = [
  { name: "D10 counterbore", dia: 3.65, pitch: 1.0, vf: 1855, side: [29, 45], push: [50, 55], watts: [370, 443] },
  { name: "recess entry", dia: 6.25, pitch: 1.75, vf: 1855, side: null, push: [38, 45], watts: [559, 600] },
  { name: "gentle entry", dia: 6.25, pitch: 0.528, vf: 1205, side: null, push: [10, 25], watts: [74, 162] },
];
test("end teeth: power and push against the logged helixes, closer than the side teeth alone", () => {
  const D = 6.35, z = 3, n = 12228, kc1 = 480, mc = 0.25;
  for (const c of LOGGED) {
    const angle = Math.atan(c.pitch / (Math.PI * c.dia)) * 180 / Math.PI, fz = R.rampFz(c.vf, n, z);
    const kc = kc1 * Math.pow(fz * 2 / Math.PI, -mc), slot = D * c.pitch * c.vf * kc / 60000;
    const W = slot * R.loadFactor(D, c.dia, angle, mc), mid = (c.watts[0] + c.watts[1]) / 2;
    assert.ok(Math.abs(mid - W) < Math.abs(mid - slot), `${c.name}: ${W} W is nearer ${mid} than ${slot}`);
    assert.ok(mid / W > 0.95 && mid / W < 1.5, `${c.name}: measured ${mid} W, model ${W} W`);
    const push = R.endPush(D, z, R.endChip(fz, angle), kc1, mc);
    assert.ok(push > c.push[0] - 10 && push < c.push[1] + 10, `${c.name}: push ${push} N`);
    // the end teeth's side forces cancel, so the side teeth alone give the mean side force
    if (c.side) { const s = kc * c.pitch * fz * z / 4; assert.ok(s > c.side[0] && s < c.side[1], `${c.name}: side ${s} N`); }
  }
});
test("loadFactor: independent of feed, 1 with no thin-chip cost and a post, NaN when it can't be known", () => {
  near(R.loadFactor(6.35, 6.03, 1.5, 0.25), 1.32, 0.01, "default ramp helix");
  near(R.loadFactor(6.35, 15, 2, 0), 1, 1e-9, "trench: the slot is all the metal");
  assert.ok(R.loadFactor(6.35, 6.03, 1, 0.25) > R.loadFactor(6.35, 6.03, 3, 0.25), "shallower costs more per mm³");
  for (const a of [[0, 6, 2, .25], [6, 0, 2, .25], [6, 6, 0, .25], [6, 6, 2, NaN]]) assert.ok(Number.isNaN(R.loadFactor(...a)));
  assert.ok(Number.isNaN(R.endPush(6, 3, 0, 480, 0.25)));
});

// Both welded ramps on the 100 W motor mount ran a Ø15 helix with a 1/4" 3-flute at 24,000 rpm:
// 2° at 1537 mm/min (17 Dec) and 3° at 2392 mm/min (21 Dec, the tool snapped).
test("end-tooth chip of the two welded ramps and the tool makers' ramps", () => {
  near(R.endChip(R.rampFz(1537, 24000, 3), 2), 0.00075, 3e-5, "17 Dec end chip");
  near(R.endChip(R.rampFz(2392, 24000, 3), 3), 0.00174, 3e-5, "21 Dec end chip");
  // IMCO M233 and RedLine XHP charts, 6061: 3° at 0.0576 and 0.061 mm per tooth
  near(R.endChip(0.0576, 3), 0.0030, 5e-5, "IMCO");
  near(R.endChip(0.061, 3), 0.0032, 5e-5, "RedLine");
  assert.ok(Number.isNaN(R.endChip(0.05, 0)));
});

test("helix to write: just under the tool less its corner radii, no post", () => {
  assert.deepEqual(R.helixFor(6.35, 0), { dia: 6.03, minDia: 3.18 });
  assert.deepEqual(R.helixFor(6.35, 0.5), { dia: 5.08, minDia: 3.18 });   // (6.35 - 1) x 0.95
  assert.deepEqual(R.helixFor(6, 2.9), { dia: 1.5, minDia: 1.5 });        // nearly a ball: a quarter of the tool
  assert.equal(R.helixFor(0), null);
  assert.deepEqual(R.helixSteps(6.35, 0), [6.03, 5.08, 4.13, 3.18]);
  assert.equal(R.holeShape(6.35, 6.03), "open");
  assert.equal(R.holeShape(6.35, 8), "pin");                              // a 1.65 mm pin
  assert.equal(R.holeShape(6.35, 15), "post");                            // the welded ramps: a trench
  near(R.rpmForSpeed(244, 6.35), 12231, 1, "800 SFM on a 1/4 in tool");
  assert.equal(R.rpmForSpeed("", 6.35), Infinity);
});

// Finishing circle inside a hole, against a brute-force walk of the tool's edge.
test("finishChip matches a walk round the tool", () => {
  for (const [D, hole, fin] of [[6.35, 10, 0.2], [6.35, 9.6, 0.6], [6.35, 30, 2.5]]) {
    const r = D / 2, e = hole / 2 - r, N = 100000;
    let max = 0;
    for (let i = 0; i < N; i++) {
      const a = Math.PI * i / N;
      if (Math.hypot(e + r * Math.cos(a), r * Math.sin(a)) > hole / 2 - fin) max = Math.max(max, Math.sin(a));
    }
    near(R.finishChip(D, hole, fin), max, 1e-3, `${hole} less ${fin}`);
  }
  assert.ok(Number.isNaN(R.finishChip(6.35, 6, 0.2)));                 // tool doesn't fit
});
