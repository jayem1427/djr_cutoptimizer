// Tests the bundled copy of the calculator's optimizer. Run with: node --test tests/
// Reference numbers come from HANDOFF §3 (Sandvik CoroPlus check cut and the 3/8" HSM cut).
const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../web/optimizer.js");

const near = (got, want, tol, label) => {
  const err = Math.abs(got - want) / Math.abs(want);
  assert.ok(err <= tol, `${label}: got ${got}, want ${want} (${(err * 100).toFixed(2)}% off, limit ${tol * 100}%)`);
};

const MAT = { kc1: 295, mc: 0.25, rake: 0, kappa: 90 };
const CASES = {
  sandvik: {
    p: { ...MAT, D: 6, z: 4, helix: 35, ae: 1.67, ap: 15, fz: 0.0654, vc: 452.39 },
    want: { n: 24000, vf: 6278, Q: 157.3, hm: 0.0328, hex: 0.0586, kc: 693, Pc: 1.82, peak: 271.9, slope: 3.04, pitch: 6.73 }
  },
  hsm: {
    p: { ...MAT, D: 9.525, z: 3, helix: 45, ae: 0.5, ap: 10, fz: 0.06, vc: 612 },
    want: { n: 20452, vf: 3681, Q: 18.4, hm: 0.0136, hex: 0.0268, kc: 863, Pc: 0.265, peak: 26.5, slope: 1.92, pitch: 9.97 }
  }
};

for (const [name, { p, want }] of Object.entries(CASES)) {
  test(`reference case: ${name}`, () => {
    const m = C.cutModel(p);
    near(m.n, want.n, 0.005, "n");
    near(m.vf, want.vf, 0.005, "vf");
    near(m.Q, want.Q, 0.005, "Q");
    near(m.hm, want.hm, 0.005, "hm");
    near(m.hex, want.hex, 0.005, "hex");
    near(m.kc, want.kc, 0.005, "kc");
    near(m.Pc, want.Pc, 0.005, "Pc");
    near(C.flutePitch(p.D, p.z, p.helix), want.pitch, 0.005, "flute pitch");
    const s = C.forceStats(C.forceCurve(p.D, p.z, p.helix, p.ae, p.ap, p.fz, m.kc, 0.05), 0.05);
    near(s.peak, want.peak, 0.005, "peak force");
    near(s.maxSlope, want.slope, 0.01, "max slope");
    near(C.slopeClosedForm(p.D, p.helix, m.kc, m.hex), want.slope, 0.01, "closed-form slope");
  });
}

test("Sandvik torque matches CoroPlus (0.722 N·m)", () => {
  near(C.cutModel(CASES.sandvik.p).Mc, 0.722, 0.005, "Mc");
});

test("force curve mean equals the model's mean tangential force", () => {
  for (const { p } of Object.values(CASES)) {
    const m = C.cutModel(p);
    const s = C.forceStats(C.forceCurve(p.D, p.z, p.helix, p.ae, p.ap, p.fz, m.kc, 0.1), 0.1);
    near(s.mean, m.Fc, 0.01, "mean force");
  }
});

test("deep cuts (ap·tanβ/R > 2π) still integrate the whole flute", () => {
  const p = CASES.hsm.p, m = C.cutModel(p);
  // 60 mm deep with a 45° helix wraps the flute ~2 turns
  const ap = 60;
  const s = C.forceStats(C.forceCurve(p.D, p.z, p.helix, p.ae, ap, p.fz, m.kc, 0.1), 0.1);
  const mean = C.cutModel({ ...p, ap }).Fc;
  near(s.mean, mean, 0.01, "mean force at 60 mm");
});

test("slope reported in N/ms", () => {
  assert.equal(C.slopePerMs(2, 24000), 2 * 6 * 24000 / 1000);
});

const TOOL38 = { ...MAT, D: 9.525, z: 3, helix: 45, fluteLen: 25.4 };

test("optimizer: Fmax 30 N, slope 2.5 N/° on the 3/8\" tool at 24,000 rpm", () => {
  const L = { nmax: 24000, Fmax: 30, slopeMax: 2.5 };
  const r = C.optimize(TOOL38, L);
  assert.ok(r.ok, r.reason);
  assert.equal(Math.round(r.n), 24000);
  const b = r.best;
  // every limit holds on an independent 0.05° re-check
  const m = C.cutModel({ ...TOOL38, ae: b.ae, ap: b.ap, fz: b.fz, n: r.n });
  const s = C.forceStats(C.forceCurve(TOOL38.D, TOOL38.z, TOOL38.helix, b.ae, b.ap, b.fz, m.kc, 0.05), 0.05);
  assert.ok(s.peak <= 30 * (1 + 1e-6), `peak ${s.peak}`);
  assert.ok(s.maxSlope <= 2.5 * (1 + 1e-6), `slope ${s.maxSlope}`);
  assert.ok(m.hm >= 0.005, `hm ${m.hm}`);
  assert.deepEqual(C.checkLimits({ ...m, peak: s.peak, maxSlope: s.maxSlope }, L, r.n), []);
  // at least as good as the HSM reference cut run at the same rpm
  const ref = C.cutModel({ ...CASES.hsm.p, n: 24000 });
  assert.ok(b.Q >= ref.Q, `optimizer Q ${b.Q} < reference ${ref.Q}`);
});

test("optimizer respects locks and the feed-rate cap", () => {
  const r = C.optimize(TOOL38, { nmax: 24000, Fmax: 30, slopeMax: 2.5, vfmax: 3000 }, { apLock: 12 });
  assert.ok(r.ok, r.reason);
  assert.equal(r.best.ap, 12);
  assert.ok(r.best.vf <= 3000 * (1 + 1e-6), `vf ${r.best.vf}`);
  const r2 = C.optimize(TOOL38, { nmax: 24000, Fmax: 30 }, { aeLock: 1 });
  assert.ok(r2.ok, r2.reason);
  assert.equal(r2.best.ae, 1);
});

test("optimizer respects power and chip limits", () => {
  const L = { nmax: 24000, Pmax: 0.5, eta: 0.85, hexMax: 0.05 };
  const r = C.optimize(TOOL38, L);
  assert.ok(r.ok, r.reason);
  assert.ok(r.best.Pc / 0.85 <= 0.5 * (1 + 1e-6), `power ${r.best.Pc / 0.85}`);
  assert.ok(r.best.hex <= 0.05 * (1 + 1e-6));
});

test("optimizer respects a spindle torque limit (motor torque = Mc / eta)", () => {
  const L = { nmax: 24000, Tmax: 0.3, eta: 0.85, hexMax: 0.08 };
  const r = C.optimize(TOOL38, L);
  assert.ok(r.ok, r.reason);
  assert.ok(r.best.Mc / 0.85 <= 0.3 * (1 + 1e-6), `torque ${r.best.Mc / 0.85}`);
  assert.equal(r.best.bind, "torque");
  assert.equal(C.checkLimits(r.best, L, r.n).length, 0);
  // A torque limit alone is enough to bound the feed.
  assert.ok(C.optimize(TOOL38, { nmax: 24000, Tmax: 0.3 }).ok);
  // checkLimits flags a cut over the torque limit.
  const over = C.checkLimits(r.best, { Tmax: 0.2, eta: 0.85 }, r.n);
  assert.deepEqual(over.map(x => x.limit), ["torque"]);
});

test("an unreachable slope limit gives a clear message, not NaN", () => {
  const r = C.optimize(TOOL38, { nmax: 24000, Fmax: 30, slopeMax: 0.001 });
  assert.equal(r.ok, false);
  assert.match(r.reason, /No feasible cut/);
  assert.match(r.reason, /force slope/);
  assert.doesNotMatch(r.reason, /NaN/);
});

test("straight flute refuses a slope limit", () => {
  const r = C.optimize({ ...TOOL38, helix: 0 }, { nmax: 24000, slopeMax: 2 });
  assert.equal(r.ok, false);
  assert.match(r.reason, /unbounded/);
});

test("no limits at all is refused", () => {
  const r = C.optimize(TOOL38, { nmax: 24000 });
  assert.equal(r.ok, false);
});

test("minimum cutting speed is checked", () => {
  const r = C.optimize(TOOL38, { nmax: 2000, vcMin: 200, Fmax: 30 });
  assert.equal(r.ok, false);
  assert.match(r.reason, /minimum cutting speed/);
});

test("smooth stepdowns are multiples of the flute pitch", () => {
  const r = C.optimize(TOOL38, { nmax: 24000, Fmax: 30, slopeMax: 2.5 });
  assert.ok(r.smoothDepths.length >= 2);
  near(r.smoothDepths[1], 2 * r.pitch, 1e-9, "2× pitch");
});

test("slope limit isn't beaten by sitting exactly on a flute pitch", () => {
  const L = { nmax: 24000, Fmax: 30, slopeMax: 2.5 };
  const r = C.optimize(TOOL38, L);
  assert.ok(r.ok, r.reason);
  const b = r.best;
  // the cut must still hold the slope limit 0.03 mm deeper or shallower
  for (const ap of [b.ap - 0.03, b.ap + 0.03]) {
    const m = C.cutModel({ ...TOOL38, ae: b.ae, ap, fz: b.fz, n: r.n });
    const s = C.forceStats(C.forceCurve(TOOL38.D, TOOL38.z, TOOL38.helix, b.ae, ap, b.fz, m.kc, 0.05), 0.05);
    assert.ok(s.maxSlope <= 2.5 * 1.02, `slope ${s.maxSlope} at ap ${ap}`);
  }
});

/* ---------- guards: rough floors, no thinning credit, runout ---------- */

const L38 = { nmax: 24000, Fmax: 30, slopeMax: 2.5, hexMax: 0.008 * 9.525, hmMin: 0.005 };

test("rough floors: stepover ≥ 5% of D and chip ≥ 40% of max chip; depth gives way, not the chip", () => {
  const opts = { aeMax: 0.4 * TOOL38.D };
  const old = C.optimize(TOOL38, L38, opts);
  assert.ok(old.ok && old.best.ae < 0.03 * TOOL38.D, `without the floors the stepover is ${old.best.ae}`);
  const r = C.optimize(TOOL38, L38, { ...opts, rough: true });
  assert.ok(r.ok, r.reason);
  assert.ok(r.best.ae >= 0.05 * TOOL38.D * (1 - 1e-9), `ae ${r.best.ae}`);
  assert.ok(r.best.hex >= 0.4 * L38.hexMax * (1 - 1e-6), `hex ${r.best.hex}`);
  assert.ok(r.best.peak <= 30 * (1 + 1e-6));
  // full flute depth can't hold both floors inside 30 N: refused, with the depth that works
  const deep = C.optimize(TOOL38, L38, { ...opts, rough: true, apLock: 25.4 });
  assert.equal(deep.ok, false);
  assert.equal(deep.floor, "roughChip");
  assert.match(deep.reason, /^No feasible cut: at a stepdown of 25\.4 mm the cutting force limit/);
  assert.match(deep.reason, /stepdown of \d+\.\d+ mm works/);
  // both floors can be switched off, which gives the old answer back
  const off = C.optimize(TOOL38, L38, { ...opts, rough: true, roughAeFrac: 0, roughHexFrac: 0 });
  near(off.best.Q, old.best.Q, 1e-9, "floors off");
});

test("pocket and contour get no chip-thinning credit; a pocket holds the force limit at full width", () => {
  const lock = { aeLock: 0.5, apLock: 2 }, Lc = { nmax: 24000, hexMax: L38.hexMax };
  const adaptive = C.optimize(TOOL38, Lc, { ...lock, kind: "adaptive" });
  near(adaptive.best.hex, Lc.hexMax, 1e-6, "adaptive chip");
  assert.ok(adaptive.best.fz > 2 * Lc.hexMax, `adaptive fz ${adaptive.best.fz} should be thinned`);
  for (const kind of ["pocket", "contour"]) {
    const r = C.optimize(TOOL38, Lc, { ...lock, kind });
    near(r.best.fz, Lc.hexMax, 1e-6, `${kind} fz`);
  }
  const p = C.optimize(TOOL38, L38, { aeMax: 0.4 * TOOL38.D, kind: "pocket" });
  assert.ok(p.ok, p.reason);
  assert.equal(p.best.bind, "forceFull");
  const full = C.describe(C.normTool(TOOL38), p.n, TOOL38.D, p.best.ap, p.best.fz, 0.05);
  assert.ok(full.peak <= 30 * (1 + 1e-6), `full-width peak ${full.peak}`);
  near(p.best.peakFull, full.peak, 1e-9, "peakFull");
  const c = C.optimize(TOOL38, L38, { aeMax: 0.4 * TOOL38.D, kind: "contour" });
  assert.ok(c.best.ap > 3 * p.best.ap, `a contour isn't held to full width: ap ${c.best.ap} vs ${p.best.ap}`);
});

test("runout: max chip holds at fz + TIR, min chip at fz − TIR", () => {
  const slot = { aeLock: TOOL38.D, apLock: 1 }, Lr = { nmax: 24000, hexMax: 0.0762, hmMin: 0.02 };
  near(C.optimize(TOOL38, Lr, slot).best.fz, 0.0762, 1e-6, "no runout");
  const r = C.optimize(TOOL38, { ...Lr, tir: 0.02 }, slot);
  near(r.best.fz + 0.02, 0.0762, 1e-6, "fz + TIR");
  // hm = fz·2/π in a slot: the thin tooth needs (fz − TIR)·2/π ≥ hmMin, the thick one fz + TIR ≤ hexMax
  const tight = C.optimize(TOOL38, { ...Lr, hmMin: 0.03, tir: 0.02 }, slot);
  assert.equal(tight.ok, false);
  assert.match(tight.reason, /0\.02 mm of runout/);
  assert.ok(C.optimize(TOOL38, { ...Lr, hmMin: 0.03 }, slot).ok, "feasible without runout");
  // checkLimits sees the thick tooth too
  const b = C.optimize(TOOL38, Lr, slot).best;
  assert.deepEqual(C.checkLimits(b, Lr, 24000), []);
  assert.deepEqual(C.checkLimits(b, { ...Lr, tir: 0.01 }, 24000).map(x => x.limit), ["hexMax"]);
});

/* ---------- guards: bad inputs, hints, fine re-check ---------- */

const BASE = { nmax: 24000, Fmax: 30, slopeMax: 2.5, hexMax: 0.05, Pmax: 1.5, Tmax: 0.6, eta: 0.8 };
const refused = (r, re) => {
  assert.equal(r.ok, false, "expected a refusal");
  assert.match(r.reason, re);
};

test("helix outside 0..80 or not finite is refused, not hung or force-free", () => {
  for (const helix of [90, 81, 455, -5, NaN, Infinity, -Infinity, undefined]) {
    refused(C.optimize({ ...TOOL38, helix }, BASE), /[Hh]elix/);
  }
  assert.ok(C.optimize({ ...TOOL38, helix: 80 }, BASE).ok);
});

test("forceCurve reads a helix it can't model as a straight flute (the worst case), never 0 N or a hang", () => {
  const straight = C.forceCurve(6, 3, 0, 1, 10, 0.05, 700, 0.5);
  for (const helix of [90, 95, 455, NaN, Infinity, -30]) {
    assert.deepEqual(C.forceCurve(6, 3, helix, 1, 10, 0.05, 700, 0.5), straight, `helix ${helix}`);
  }
  assert.equal(C.flutePitch(6, 3, 455), Infinity);
  const d = C.describe(C.normTool({ ...TOOL38, helix: 455 }), 24000, 1, 10, 0.05, 0.5);
  assert.ok(d.peak > 0 && d.robustSlope > 0, `peak ${d.peak} slope ${d.robustSlope}`);
});

test("forceCurve and describe throw on impossible geometry, and give NaN (not 0 N) where they can't work a value out", () => {
  const ok = [6, 3, 45, 1, 10, 0.05, 700, 0.5];
  for (const [i, v] of [[0, 0], [0, NaN], [1, 0], [1, 2.5], [1, 1e9], [3, 0], [4, -1], [4, Infinity], [5, NaN], [7, 0]]) {
    const a = ok.slice(); a[i] = v;
    assert.throws(() => C.forceCurve(...a), /forceCurve/, `argument ${i} = ${v}`);
  }
  assert.throws(() => C.describe(C.normTool({ ...TOOL38, D: -1 }), 24000, 1, 10, 0.05, 0.5), /forceCurve/);
  for (const [i, v] of [[6, NaN], [6, 0], [4, 1e9]]) {
    const a = ok.slice(); a[i] = v;
    const s = C.forceStats(C.forceCurve(...a), 0.5);
    for (const k of ["peak", "mean", "maxSlope"]) assert.ok(Number.isNaN(s[k]), `${k} ${s[k]} for argument ${i} = ${v}`);
  }
});

test("nonsensical tool values are refused", () => {
  for (const [key, vals] of Object.entries({
    D: [0, -6, NaN, Infinity], z: [0, -1, 2.5, NaN, undefined, 1e9], kc1: [0, -1, NaN, Infinity],
    mc: [-0.1, 1, 1.5, NaN], rake: [100, NaN, Infinity], kappa: [0, -45, 135, NaN]
  })) {
    for (const v of vals) assert.equal(C.optimize({ ...TOOL38, [key]: v }, BASE).ok, false, `${key} = ${v}`);
  }
});

test("NaN and negative limits are refused; an undefined limit still means none", () => {
  for (const k of ["nmax", "vfmax", "Fmax", "slopeMax", "Pmax", "Tmax", "hexMax", "hmMin", "vcMin", "vcMax", "tir"]) {
    for (const v of [NaN, -1, -Infinity, "30"]) {
      refused(C.optimize(TOOL38, { ...BASE, [k]: v }), new RegExp(`\\b${k}\\b`));
    }
    if (k !== "nmax") assert.ok(C.optimize(TOOL38, { ...BASE, [k]: undefined }).ok, `${k} undefined`);
  }
  for (const eta of [0, -0.5, 1.01, 80, NaN, Infinity]) refused(C.optimize(TOOL38, { ...BASE, eta }), /efficiency/);
  for (const eta of [undefined, 1, 0.5]) assert.ok(C.optimize(TOOL38, { ...BASE, eta }).ok, `eta ${eta}`);
  // checkLimits must not let an impossible efficiency hide the power
  assert.deepEqual(C.checkLimits({ Pc: 2 }, { Pmax: 1, eta: 80 }, 1000).map(x => x.limit), ["power"]);
});

test("nonsensical locks and depths are refused, not silently dropped", () => {
  for (const k of ["aeLock", "apLock", "aeMin", "aeMax", "apMin", "apMax"]) {
    for (const v of [NaN, -1, 0]) refused(C.optimize(TOOL38, BASE, { [k]: v }), new RegExp(`\\b${k}\\b`));
  }
  refused(C.optimize(TOOL38, BASE, { apLock: 1e9 }), /depth/i);
});

test("the stepdown a refusal names really works", () => {
  const cases = [
    [{ D: 8, z: 3, helix: 55, fluteLen: 16.73280865733177 }, 50, 1, 0.064, "contour", 3.2, 9.539448148356493],
    [{ D: 6.35, z: 4, helix: 45, fluteLen: 19.91252916749219 }, 50, 1, 0.0508, "adaptive", 2.54, 10.28301686633286]
  ];
  for (const [t, Fmax, slopeMax, hexMax, kind, aeMax, apLock] of cases) {
    const tool = { ...MAT, ...t };
    const L = { nmax: 24000, Fmax, slopeMax, hexMax, hmMin: 0.005, Tmax: 0.6, eta: 0.8, Pmax: 1.5 };
    const o = { apMax: t.fluteLen, kind, rough: true, aeMax, apLock };
    const r = C.optimize(tool, L, o);
    refused(r, /^No feasible cut/);
    const m = r.reason.match(/A stepdown of ([\d.]+) mm works/);
    assert.ok(m, r.reason);
    assert.ok(+m[1] < apLock);
    const v = C.optimize(tool, L, { ...o, apLock: +m[1] });
    assert.ok(v.ok, `${m[1]} mm: ${v.reason}`);
  }
});

test("a best point that fails the fine re-check falls back to the next one", () => {
  const tool = { ...MAT, D: 8, z: 2, helix: 45, fluteLen: 30.75171951891469 };
  const L = { nmax: 24000, Fmax: 15, slopeMax: 2.5, hexMax: 0.064, hmMin: 0.005, Tmax: 0.6, eta: 0.8, Pmax: 1.5 };
  const r = C.optimize(tool, L, { apMax: tool.fluteLen, kind: "contour", rough: true, aeMax: 3.2 });
  assert.ok(r.ok, r.reason);
  const c = C.describe(C.normTool(tool), r.n, r.best.ae, r.best.ap, r.best.fz, 0.05);
  assert.deepEqual(C.checkLimits(c, L, r.n), []);
  assert.ok(r.best.hex >= 0.4 * L.hexMax * (1 - 1e-6), `hex ${r.best.hex}`);
});
