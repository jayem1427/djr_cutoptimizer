// Runs djr_cutoptimizer's own optimizer.js and ramp.js (read from its folder, never copied) on a list of cuts,
// with the panel's rules for the limits (panel.html: effLimits, rampLimits, rampAt, optimizeBore).
// stdin: { web, limits, cuts: [{ id, mode: "side"|"ramp"|"thread", D, z, helix, fluteLen, mat, ae, ap, dia, angle, finish, stock, kind, nmax }] }
const path = require("path"), fs = require("fs");
const inp = JSON.parse(fs.readFileSync(0, "utf8"));
const C = require(path.join(inp.web, "optimizer.js")), R = require(path.join(inp.web, "ramp.js"));
const W = inp.limits, E_CARBIDE = 600000, STRESS_AUTO = 300, pos = v => typeof v === "number" && isFinite(v) && v > 0;
const defl1 = (D, so) => Math.pow(so, 3) / (3 * E_CARBIDE * Math.PI * Math.pow(0.8 * D, 4) / 64) + R.machineCompliance(W.stiffness);

function limitsFor(c) {
  const L = { nmax: Math.min(W.nmax, pos(c.nmax) ? c.nmax : W.nmax), Fmax: W.Fmax, slopeMax: W.slopeMax, vfmax: W.vfmax,
    hexMax: pos(W.hexMax) ? W.hexMax : c.mat.hexD * c.D, hmMin: pos(W.hmMin) ? W.hmMin : c.mat.hmMin, vcMin: W.vcMin, vcMax: W.vcMax };
  L.hmMinBase = L.hmMin; L.hmMin = R.minChipAtFullFeed(L.hmMin, W.feedReach);
  const eta = W.eta > 0 && W.eta <= 1 ? W.eta : W.eta > 1 && W.eta <= 100 ? W.eta / 100 : 0.8;   // panel.html: etaOf
  if (W.usePow !== false && pos(W.pmax)) { L.Pmax = W.pmax; L.eta = eta; }
  if (pos(W.tmax)) { L.Tmax = W.tmax; L.eta = eta; }
  if (pos(W.tir)) L.tir = W.tir;
  const so = pos(c.fluteLen) ? c.fluteLen * 1.25 : 3 * c.D, d = [];
  if (pos(W.deflMax)) d.push(W.deflMax);
  const caps = inp.experimentalCaps;   // the stock and stress caps of the experimental/stress-and-stock-caps branch
  if (caps && !c.finish && pos(c.stock)) d.push(c.stock * (pos(W.deflStockPct) ? W.deflStockPct : 50) / 100);
  if (c.finish && pos(W.deflFinish)) d.push(W.deflFinish);
  if (!pos(W.deflMax) && !(caps && !c.finish && pos(c.stock))) d.push(0.01 * c.D);
  const Fd = Math.min(...d) / defl1(c.D, so);
  if (!pos(L.Fmax) || Fd < L.Fmax) { L.Fmax = Fd; L.deflBinds = true; }
  const sg = !caps || W.stressMax === 0 ? 0 : pos(W.stressMax) ? W.stressMax : STRESS_AUTO;
  if (sg > 0) { const Fs = sg * Math.PI * Math.pow(0.8 * c.D, 3) / (32 * so); if (Fs < L.Fmax) { L.Fmax = Fs; L.deflBinds = false; L.stressBinds = true; } }
  return L;
}

function ramp(c, t, L) {   // rampLimits + rampAt: a full-width slot one lap deep, at the lightest feed that keeps the min ramp chip
  ["Fmax", "Tmax", "Pmax"].forEach(k => { if (L[k] > 0) L[k] *= R.LOAD_FRAC; });
  const vc = W.rampVc >= 0 && W.rampVc !== "" && W.rampVc != null ? W.rampVc : (c.mat.rampVc || 0);
  const nCap = Math.floor(R.rpmForSpeed(vc, c.D));
  if (c.ownRpm && isFinite(nCap)) L.nmax = Math.min(L.nmax, nCap);
  let chipMin = R.minRampChip(L.hexMax, W.rampChipMin) || 0;
  const tir = L.tir || 0, thin = L.hexMax - 2 * tir;
  if (tir > 0 && thin < chipMin && thin > 0) chipMin = thin;   // runout wider than the chip window: the thin tooth may go under the min ramp chip
  if (tir > 0 && L.hexMax - tir < chipMin + tir) return { ok: false, reason: "with this runout no feed keeps every tooth between the min ramp chip and the max chip" };
  L.hmMin = Math.max(L.hmMinBase || 0, chipMin * C.hmPerFz(c.D, c.D));
  const floor = Math.max(chipMin, (L.hmMinBase || 0) / C.hmPerFz(c.D, c.D)) + (L.tir || 0);
  const angle = Math.min(R.HELIX_ANGLE, pos(W.rampMax) ? W.rampMax : Infinity), pitch = R.pitch(c.dia, angle);
  if (pitch > R.maxPitch(c.D) + 1e-9) return { ok: false, reason: "one lap of the helix would cut over half the tool diameter deep" };
  const cap = R.accelFeedCap(W.accelMax, c.dia), accel = cap < (pos(L.vfmax) ? L.vfmax : Infinity);
  if (accel) {
    L.vfmax = cap;
    const nKeep = Math.floor(cap / (t.z * floor * 1.001));
    if (c.ownRpm && floor > 0 && nKeep > 0 && nKeep < L.nmax) L.nmax = nKeep;
  }
  const o = C.optimize(t, L, { aeLock: c.D, apLock: Math.max(pitch, 0.01) });
  if (!o.ok || !o.best) return { ok: false, reason: o.reason || "no ramp feed fits the limits" };
  const n = o.best.n, vf = floor > 0 ? Math.min(o.best.vf, Math.ceil(floor * n * t.z - 1e-6)) : o.best.vf;
  return { ok: true, n, vf, fz: vf / (n * t.z), pitch, angle, vc, speedCapped: c.ownRpm && isFinite(nCap) && n >= nCap - 1,
    limit: vf < o.best.vf ? "the min ramp chip" : o.best.bindLabel };
}

/* Force over one turn of the tool, every half degree (the Fusion panel's "Force over one revolution"), and its exact peak. */
function turn(c, t, ae, ap, n, vf) {
  if (![ae, ap, n, vf].every(pos)) return null;
  const fz = vf / (n * t.z), kc = C.cutModel(Object.assign({}, t, { ae, ap, fz, n })).kc, F = s => C.forceCurve(c.D, t.z, t.helix, ae, ap, fz, kc, s);
  const peak = C.forceStats(F(0.05), 0.05).peak;
  return isFinite(peak) ? { peak: +peak.toFixed(1), force: F(0.5).map(v => +v.toFixed(1)) } : null;
}
/* Both curves with the force limit that held for this cut: the typed one, or less where the tool would bend too far. */
function graph(c, t, L, ae, ap, n, vf) {
  const w = c.now || {}, apNow = c.mode === "ramp" ? (w.pitch || (pos(w.angle) ? R.pitch(c.dia, w.angle) : 0)) : ap;
  return { now: turn(c, t, ae, apNow, w.n, w.vf), next: turn(c, t, ae, ap, n, vf), max: +L.Fmax.toFixed(1), bends: !!L.deflBinds };
}

const out = inp.cuts.map(c => {
  const t = { D: c.D, z: c.z, helix: c.helix || W.helixDefault || 45, kc1: c.mat.kc1 * (pos(W.kcal) ? W.kcal : 1), mc: c.mat.mc }, L = limitsFor(c);
  if (c.mode === "ramp") {
    const r = ramp(c, t, L);
    return Object.assign({ id: c.id, version: C.VERSION }, r, inp.graph && r.ok ? { graph: graph(c, t, L, c.D, r.pitch, r.n, r.vf) } : {});
  }
  const o = C.optimize(t, L, { aeLock: c.ae, apLock: c.ap, kind: c.kind }), b = o.best;
  if (!o.ok || !b) return { id: c.id, ok: false, reason: o.reason || "no feasible cut inside the limits" };
  let limit = b.bindLabel || b.bind || null;
  if (b.bind === "force" && L.deflBinds) limit = "tool deflection";
  if (b.bind === "force" && L.stressBinds) limit = "tool bending stress";
  return { id: c.id, ok: true, n: b.n, vf: b.vf, fz: b.fz, hex: b.hex, hm: b.hm, F: b.peak, P: b.Pc, limit, version: C.VERSION,
    graph: inp.graph ? graph(c, t, L, c.ae, c.ap, b.n, b.vf) : undefined };
});
process.stdout.write(JSON.stringify(out));
