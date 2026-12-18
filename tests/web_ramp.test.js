// Tests web/ramp.js (helical ramp planning). Run with: node --test tests/web_ramp.test.js
// Numbers come from the R2 Rough - 3D Adaptive #12 case: 9.525 mm 3-flute, 6061,
// ramp 275 mm/min at 16,000 rpm, 1.2°, helicalRampDiameter 9.05 mm, the G-code helix ~6 mm.
const test = require("node:test");
const assert = require("node:assert/strict");
const R = require("../web/ramp.js");
const C = require("../web/optimizer.js");

const near = (got, want, tol, label) =>
  assert.ok(Math.abs(got - want) <= tol, `${label}: got ${got}, want ${want} ± ${tol}`);

test("helix wall multiplier", () => {
  near(1 / R.helixK(6, 9.525), 2.5875, 1e-3, "6 mm helix");
  near(1 / R.helixK(9.525, 9.525), 2, 1e-9, "helix as wide as the tool");
  assert.ok(Number.isNaN(R.helixK(0, 9.525)));
});

test("pitch and descent", () => {
  near(R.pitch(6, 1.5), 0.4935, 1e-3, "pitch");
  near(R.descent(275, 1.5), 7.2, 0.01, "R2 ramp descends ~7 mm/min");
  near(R.descent(900, 3), 47.17, 0.01, "proposed ramp");
  near(R.rampMinutes(19.5, R.descent(275, 1.5)), 2.71, 0.01, "minutes");
  assert.ok(Number.isNaN(R.descent(0, 3)));
});

test("R2's current ramp rubs at the wall", () => {
  const k = R.helixK(6, 9.525), fz = R.edgeFz(275, 16000, 3, k);
  near(fz, 0.0148, 2e-4, "edge feed per tooth");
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

test("angles to try: 0.5° up to the max, steeper ramps come down", () => {
  assert.deepEqual(R.anglesToTry(1.2, null), [1.2]);                 // angle can't be changed
  assert.deepEqual(R.anglesToTry(1.2, 1.5), [0.5, 0.75, 1, 1.2, 1.25, 1.5]);
  assert.equal(R.anglesToTry(2, "").at(-1), R.ANGLE_CEIL_DEFAULT);    // blank max = 3°
  assert.equal(R.anglesToTry(5, "").at(-1), 3);                       // a 5° ramp comes down
  assert.ok(!R.anglesToTry(5, "").includes(5));
  assert.equal(R.anglesToTry(2, 90).at(-1), R.ANGLE_MAX);
  assert.equal(R.anglesToTry(2, 3)[0], R.ANGLE_MIN);
  assert.deepEqual(R.anglesToTry(0, 3), []);
});

test("chooseAngle picks the fastest descent, keeps the shallower on a tie", () => {
  // feed falls slower than tan rises: steepest wins
  let best = R.chooseAngle(1.2, 3, a => ({ vf: 900 / Math.sqrt(a) }));
  assert.equal(best.angle, 3);
  // feed falls exactly as tan rises: descent flat, so the shallowest stays
  best = R.chooseAngle(2, 3, a => ({ vf: 1000 / Math.tan(a * Math.PI / 180) }));
  assert.equal(best.angle, R.ANGLE_MIN);
  // infeasible above 2.5°
  best = R.chooseAngle(2, 3, a => a > 2.5 ? null : { vf: 900 });
  assert.equal(best.angle, 2.5);
  assert.equal(R.chooseAngle(2, 3, () => null), null);
});

test("pitch cap, min ramp chip and evacuation flags", () => {
  near(R.maxPitch(6.35), 3.175, 1e-9, "half the diameter");
  near(R.minRampChip(0.0508), 0.0406, 1e-4, "80 % of the max chip");
  assert.equal(R.minRampChip(0.0508, 0.03), 0.03);                    // the user's own value wins
  assert.deepEqual(R.evacuationRisk(9.9, 15, 6.35), ["deep"]);        // the recess ramp that welded
  assert.deepEqual(R.evacuationRisk(5.5, 6, 6.35), ["centre"]);
  assert.equal(R.evacuationRisk(3, 15, 6.35), null);
});

// The 100 W motor mount, OP1-4 Recess rough: 1/4" 3-flute, 6061, Ø15 helix, 24,000 rpm.
// It was programmed at 2° and 1537 mm/min (0.030 mm at the wall) and welded chips on the first ramp.
test("motor mount recess ramp: chip at the wall stays above the minimum, angle comes from the limits", () => {
  const t = { D: 6.35, z: 3, helix: 45, kc1: 295, mc: 0.25 };
  const hexMax = 0.008 * 6.35, chipMin = R.minRampChip(hexMax);
  const L = { Fmax: 100, slopeMax: 2.5, nmax: 24000, Pmax: 1.5, eta: 0.6, Tmax: 0.5, hexMax,
    hmMin: chipMin * C.hmPerFz(6.35, 6.35) };
  const k = R.helixK(15, 6.35);
  near(R.edgeFz(1537, 24000, 3, k), 0.0304, 2e-4, "the welded ramp's chip");
  assert.ok(R.edgeFz(1537, 24000, 3, k) < chipMin, "the old ramp is under the min ramp chip");
  const evalAt = a => {
    const ap = R.pitch(15, a);
    if (ap > R.maxPitch(6.35)) return null;
    const r = C.optimize(t, L, { aeLock: 6.35, apLock: ap });
    return r.ok ? { vf: Math.min(r.best.vf * k, 5053), fz: r.best.fz } : null;
  };
  const best = R.chooseAngle(2, "", evalAt);                           // blank max: up to 3°
  assert.equal(best.angle, 3);
  assert.ok(best.result.fz >= chipMin - 1e-9, `chip ${best.result.fz}`);
  const free = R.chooseAngle(2, 8, evalAt);                            // allow up to 8°: torque sets it
  assert.ok(free.angle > 3 && free.angle < 5, `angle ${free.angle}`);
  assert.ok(free.result.fz >= chipMin - 1e-9);
});

test("feed reached raises the min chip at the programmed feed", () => {
  near(R.minChipAtFullFeed(0.005, 50), 0.01, 1e-12, "50 %");
  assert.equal(R.minChipAtFullFeed(0.005, ""), 0.005);
  assert.equal(R.minChipAtFullFeed(0.005, 100), 0.005);
  assert.equal(R.minChipAtFullFeed(0.005, 150), 0.005);
  assert.equal(R.minChipAtFullFeed(undefined, 50), undefined);
});
