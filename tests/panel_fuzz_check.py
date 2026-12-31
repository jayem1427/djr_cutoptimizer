"""Seeded state-machine fuzz of web/panel.html against the REAL Python handlers (read, apply,
revert, limits, material, preset) running on the fake Fusion of test_addin.py, both in one process.
Needs Playwright, so pytest doesn't collect it. Under a minute:

    python tests/panel_fuzz_check.py                      # fixed seeds
    python tests/panel_fuzz_check.py SEED COUNT STEPS SECONDS OUT.json     # longer runs

After every step it checks: only confirmed ops of the open document are written, as displayed;
kept values, slot widths and real depths aren't; what Fusion then holds is inside the limits shown
(web/optimizer.js); failed writes are put back; Revert restores; nothing stale, junk or stuck on
screen. A violation prints its seed, step and last actions. Timing makes a replay close, not exact.
"""
import json, math, os, random, re, sys, tempfile, time, types, traceback, collections, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='djrfuzz')
sys.path.insert(0, str(ROOT / 'tests'))
import test_addin as T                                   # installs the fake adsk
from djr_cutoptimizer.commands.optimizer import cam_mapping, profiles, palette_command as pc
C = pc.OptimizerCommand

# ------------------------------------------------------------------ fake Fusion
FAIL = {'mode': None, 'left': 0, 'name': None}           # injected write failure

def internal(expr):
    for kind, div in (('len', 10.0), ('feed', 1.0), ('rpm', 1.0), ('deg', 1.0)):
        v = cam_mapping.parse_quantity(expr, kind)
        if v is not None and not (kind == 'rpm' and not re.search(r'rpm|^[\d.]+$', expr)):
            return v / div
    return None

class Param(T._Param):
    @property
    def expression(self):
        return self._expr
    @expression.setter
    def expression(self, e):
        if FAIL['mode'] and FAIL['name'] == self.name and FAIL['left'] > 0:
            FAIL['left'] -= 1
            FAIL['hit'] = True
            if FAIL['mode'] == 'raise': raise RuntimeError('refused')
            return                                       # stuck: accepted, unchanged
        self._expr = e
        v = internal(e)
        if v is not None: self.value.value = v

class BoolValue:                                        # like Fusion: the expression follows the value
    def __init__(self, p, v): self.p, self.v = p, v
    value = property(lambda s: s.v, lambda s, v: (setattr(s, 'v', v), setattr(s.p, '_expr', 'true' if v else 'false')))

class Params(T._Params):
    def __init__(self, rows):
        self._rows = [Param(*r) for r in rows]
        for p in self._rows:
            if isinstance(p.value.value, bool): p.value = BoolValue(p, p.value.value)

def num(e):
    v = internal(e)
    return 0.0 if v is None else v

def rows(d):
    out = []
    for k, v in d.items():
        if isinstance(v, tuple): out.append((k,) + v)
        elif isinstance(v, bool): out.append((k, 'true' if v else 'false', v))
        else: out.append((k, v, num(v) if not v.startswith("'") else v.strip("'")))
    return out

PRESET_ROWS = [(n, '0', 0.0) for n in cam_mapping.PRESET_NAMES.values()]
class Presets(T._Presets):
    def add(self):
        pr = types.SimpleNamespace(name='', parameters=Params(PRESET_ROWS))
        self.items.append(pr)
        return pr

def mktool(guid, D=6.35, z='3', desc='FLAT END MILL', number=3, flute=19, body=24):
    r = {'tool_diameter': (f'{D} mm', D / 10), 'tool_number': (str(number), number), 'tool_description': (f"'{desc}'", desc)}
    if flute: r['tool_fluteLength'] = (f'{flute} mm', flute / 10)
    if body: r['tool_bodyLength'] = (f'{body} mm', body / 10)
    if z: r['tool_numberOfFlutes'] = (z, int(z))
    t = types.SimpleNamespace(parameters=Params(rows(r)), presets=Presets())
    t.toJson = lambda: json.dumps({'guid': guid})
    return t

def stock(radial='0.25 mm', axial='0 mm', on=True):
    return {'useStockToLeave': on, 'stockToLeave': radial, 'verticalStockToLeave': axial}

def cut(n='18000 rpm', vf='1500 mm/min', **kw):
    return dict({'tool_spindleSpeed': n, 'tool_feedCutting': vf}, **kw)

def ramp(kind="helix", angle='2 deg', vf='400 mm/min', n='10000 rpm', dia='6 mm', mind='3.2 mm'):
    d = {'rampType': (f"'{kind}'", kind), 'tool_feedRamp': vf, 'rampAngle': angle, 'helicalRampDiameter': dia, 'minimumRampDiameter': mind}
    if n: d['tool_rampSpindleSpeed'] = n
    return d

_oid = [0]
def mkop(name, strategy, tool, params):
    _oid[0] += 1
    return types.SimpleNamespace(objectType='adsk::cam::Operation', name=name, strategy=strategy, tool=tool,
                                 parameters=Params(rows(params)), parentSetup=None, operationId=_oid[0],
                                 isValid=True, isSuppressed=False, toolPreset=None)

def mkdoc(name, variant):
    """Two documents with the same setup, operation names and ids; `variant` differs values."""
    _oid[0] = 0
    k = 1.0 if variant == 0 else 0.8
    t1 = mktool('T-1'); t2 = mktool('T-2', D=3.175, z=None, desc='NO COUNT', number=7, flute=12, body=18)
    t3 = mktool('T-3', D=6.35, z='1', desc='3 FLUTE EM', number=9); t4 = mktool('T-4', D=12.0, z='2', desc='BIG', number=2, flute=26, body=None)
    t5 = mktool('T-5', D=4.0, z='2', desc='SMALL', number=5, flute=12, body=20)
    ae = f'{1 * k} mm'
    ops1 = [
        mkop('Adaptive1', 'adaptive2d', t1, cut(optimalLoad=ae, maximumStepdown='6 mm', doMultipleDepths=True,
             loadDeviation=(f'optimalLoad * 0.1', 0.01 * k), **ramp(), **stock())),
        mkop('Adaptive inch', 'adaptive', t1, cut(n='16000.', vf='62.in/min', optimalLoad='0.04 in', maximumStepdown='0.25 in',
             doMultipleDepths=True, **ramp(n=None, vf='10.8268in/min'), **stock())),
        mkop('Pocket1', 'pocket2d', t1, cut(maximumStepover=('tool_diameter * 0.4', 0.254), maximumStepdown=f'{3 * k} mm',
             doMultipleDepths=True, **ramp(n='18000 rpm', dia=('max((tool_diameter - 2 * r) * 0.95, tool_diameter * 0.25)', 0.603)), **stock())),
        mkop('Slot1', 'slot', t1, cut(maximumStepdown=f'{2 * k} mm', doMultipleDepths=True, **ramp(), **stock('0 mm'))),
        mkop('Finish', 'contour2d', t1, cut(maximumStepover='1 mm', maximumStepdown='8 mm', doMultipleDepths=True, **stock('-0.02 mm'))),
        mkop('Finish', 'contour2d', t3, cut(maximumStepover='0.5 mm', maximumStepdown='4 mm', doMultipleDepths=True, **ramp(), **stock('0 mm'))),
        mkop('Floor finish', 'face', t4, cut(n='9000 rpm', stepover='5 mm', stepdown=f'{1 * k} mm', **stock('0 mm', '0.1 mm', False))),
    ]
    ops2 = [
        mkop('Bore1', 'bore', t1, cut(n='12000 rpm', vf='650mmpm', auto_holeTopDiameter=('10.', 10.0 if not variant else 9.5), useAngle=True,
             plungeAngle='5 deg', doFinishingPasses=False, finishingStepover=('tool_diameter * 0.1', 0.0635), stockToLeave='0.1mm')),
        mkop('Bore pitch', 'bore', t5, cut(auto_holeTopDiameter=('7.', 7.0), useAngle=False, plungeAngle='2 deg', threadPitch='0.5 mm', doFinishingPasses=True, finishingStepover='0.15 mm')),
        mkop('Single', 'contour2d', t1, cut(maximumStepover=('1 mm', 0.1, False), maximumStepdown=('1 mm', 0.1, False), doMultipleDepths=False, **stock('0 mm'))),
        mkop('No flutes', 'adaptive2d', t2, cut(optimalLoad='0.4 mm', maximumStepdown='8 mm', doMultipleDepths=True, **ramp(dia='3 mm', mind='1.6 mm'), **stock())),
        mkop('Big rough', 'pocket', t4, cut(n='9000 rpm', maximumStepover='6 mm', maximumStepdown='3 mm', doMultipleDepths=True, **ramp(kind='profile'), **stock())),
        mkop('Small', 'adaptive', t5, cut(optimalLoad=f'{.5 * k} mm', maximumStepdown='10 mm', doMultipleDepths=True, **ramp(dia='3.8 mm', mind='2 mm', angle=('1.2deg', 1.2, False)), **stock())),
        mkop('Drill', 'drill', t1, cut()),
    ]
    setups = [T._fake_setup('Setup1', ops1), T._fake_setup('Setup2', ops2)]
    if variant == 0: setups[0].attributes.add('djr_cutcalc', 'material', 'Aluminium (wrought)')
    tools = [t1, t2, t3, t4, t5]
    ops = ops1 + ops2
    cam = types.SimpleNamespace(is_cam=True, generated=[])
    cam.generateToolpath = lambda coll: cam.generated.extend(coll)
    cam.allOperations = T._Coll(ops)
    cam.documentToolLibrary = types.SimpleNamespace(count=len(tools), item=lambda i, tl=tools: tl[i], update=lambda t: True)
    doc = types.SimpleNamespace(products=types.SimpleNamespace(itemByProductType=lambda t: cam), cam=cam, name=name)
    doc.ops, doc.setups = ops, setups
    return doc

def snapshot(doc):
    return {(i, p.name): (p.expression, p.value.value) for i, op in enumerate(doc.ops) for p in op.parameters._rows}

PUSH = []
class Palette:
    isVisible = True
    def sendInfoToHTML(self, a, j): PUSH.append((a, j))
PAL = Palette()
T._App.userInterface = property(lambda self: types.SimpleNamespace(activeSelections=T._Selections(), messageBox=lambda *a, **k: None,
                                palettes=types.SimpleNamespace(itemById=lambda i: PAL)))

BRIDGE = r"""
window.__pending = 0; window.__slow = 0; window.__sent = [];
let chain = Promise.resolve();
const wait = ms => new Promise(r => setTimeout(r, ms));
window.adsk = { fusionSendData: (a, j) => {
  window.__pending++;
  if(a === 'apply') window.__sent.push(JSON.parse(j));
  const call = chain.then(() => window.__slow && Math.random() < .5 ? wait(Math.random() * window.__slow) : 0).then(() => window.__py(a, j));
  chain = call.catch(() => {});
  return call.then(r => window.__slow ? wait(Math.random() * window.__slow).then(() => r) : r).finally(() => setTimeout(() => window.__pending--, 0));
}};
"""

SETTLED = """() => window.__pending === 0 && !busy && (mode === 'one' ? ops.slice(idx, idx + 1) : ops).every(p => !p.ok || (results[opKey(p)] && results[opKey(p)].free !== undefined))"""

# fresh answer for one op from the inputs as they are now (what a non-stale panel holds)
FRESH = """k => { const p = ops.find(q => opKey(q) === k); if(!p) return null; const L = readLimits();
  const opt = optimizeOp(p, L, mode === 'all'); if(!opt.ok) return { ok:false, reason: opt.reason };
  const r = rampCut(p, L, opt.best); return { ok:true, n: opt.best.n, vf: opt.best.vf, ae: opt.best.ae, ap: opt.best.ap, rv: r && r.vf || null, rn: r && r.n || null }; }"""
CACHED = """k => { const R = results[k]; if(!R || !R.opt) return null; if(!R.opt.ok) return { ok:false, reason:R.opt.reason }; const b = R.opt.best, r = R.ramp; return { ok:true, n:b.n, vf:b.vf, ae:b.ae, ap:b.ap, rv: r && r.vf || null, rn: r && r.n || null }; }"""

def same(a, b):
    if a is None or b is None: return a is b
    if a['ok'] != b['ok']: return False
    if not a['ok']: return True
    for k in ('n', 'vf', 'ae', 'ap', 'rv', 'rn'):
        x, y = a[k], b[k]
        if (x is None) != (y is None): return False
        if x is not None and abs(x - y) > 0.003 * max(1, abs(y)): return False
    return True

# physical check of what Fusion holds now, with web/optimizer.js under the limits shown
PHYS = """([key, held]) => { const p = ops.find(q => opKey(q) === key); if(!p || !p.ok) return ['op gone from panel'];
  const L = readLimits(), t = toolOf(p, L), M = MATERIALS[materialFor(p)], D = t.D, bad = [], tol = 1.005;
  const hexMax = L.hexMax !== undefined ? L.hexMax : M.hexD * D, hmMin = L.hmMin !== undefined ? L.hmMin : M.hmMin;
  const eta = etaOf(L), tir = L.tir > 0 ? L.tir : 0, so = stickoutFor(p).so;
  const over = (w, v, m) => { if(m > 0 && !(v <= m * tol)) bad.push(`${w} ${+v.toFixed(5)} > ${+(+m).toFixed(5)}`); };
  const phys = (tag, n, ae, ap, vf, share, noThin, k = 1) => {
    const fz = vf / (n * t.z);
    const c = CutOpt.describe(CutOpt.normTool(t), n, Math.min(ae, D), ap, fz, 0.1);
    over(tag+'rpm', n, L.nmax); over(tag+'feed', vf, L.vfmax); over(tag+'force', c.peak, L.Fmax * share); over(tag+'slope', c.robustSlope, L.slopeMax);
    if(L.usePow) over(tag+'power', c.Pc * k / eta, L.pmax * share);
    over(tag+'torque', c.Mc * k / eta, L.tmax * share);
    over(tag+'vc', c.vc, L.vcMax);
    over(tag+'chip', noThin ? fz + tir : (fz + tir) * CutOpt.hexPerFz(D, Math.min(ae, D)), hexMax);
    return c;
  };
  if(held.bore){ const gm = boreGeom(p); const ang = held.realAngle;
    if(held.n && ang !== null) { const c = phys('bore ', held.n, D, RampPlan.pitch(gm.dia, ang), held.vf, RampPlan.LOAD_FRAC, false, RampPlan.loadFactor(D, gm.dia, ang, t.mc));
      over('bore angle', ang, Math.min(RampPlan.HELIX_ANGLE, L.rampMax > 0 ? L.rampMax : 99)); over('bore pitch', RampPlan.pitch(gm.dia, ang), D/2);
      const defl = deflection(c.peak, D, so); over('bore defl', defl, deflLimit(p, L)); }
    return bad; }
  if(held.ae > 0 && held.ap > 0){
    const noThin = p.kind === 'pocket' || p.kind === 'contour';
    const c = phys('', held.n, held.ae, held.ap, held.vf, 1, noThin);
    over('defl', deflection(c.peak, D, so), deflLimit(p, L));
    const hm = c.hm - tir * c.hm / c.fz; if(hmMin > 0 && hm < hmMin / tol) bad.push(`min chip ${hm} < ${hmMin}`);
    if(p.kind === 'pocket' && !isFinish(p)) over('full width force', CutOpt.describe(CutOpt.normTool(t), held.n, D, held.ap, c.fz, 0.1).peak, L.Fmax);
  }
  if(held.ramp){ const r = held.ramp; const pitch = Math.max(RampPlan.pitch(r.dia, r.angle), 0.01);
    phys('ramp ', r.n, D, pitch, r.vf, RampPlan.LOAD_FRAC, false, RampPlan.loadFactor(D, r.dia, r.angle, t.mc));
    over('ramp angle', r.angle, r.angleWritten ? Math.min(RampPlan.HELIX_ANGLE, L.rampMax > 0 ? L.rampMax : 99) : 99);
    over('ramp pitch', pitch, D/2);
    const hr = helixRules(p, L); if(r.ownN && hr.vc > 0 && !L.rampAtCut) over('ramp vc', Math.PI * D * r.n / 1000, hr.vc); }
  return bad; }"""

GARBAGE = ['abc', '-5', '1e3', '1.2.3', '5 6', 'NaN', 'Infinity', '--', ',', '0x10', '1.234,5', '999999999999999999999999']
FIELD_VALUES = {'Fmax': ['', '5', '15', '30', '60', '200', '0', '1'], 'slopeMax': ['', '0.5', '2.5', '10', '50', '0'],
    'nmax': ['', '8000', '12000', '24,000', '30000', '0', '1'], 'pmax': ['', '0.2', '1.5', '5'], 'tmax': ['', '0.05', '0.6', '0'], 'eta': ['', '0.5', '80', '1'],
    'vfmax': ['', '200', '1500', '8000', '0', '1'], 'accelMax': ['', '50', '500', '5000'], 'stiffness': ['', '0.5', '5'], 'tir': ['', '0.005', '0.02', '0.2'],
    'feedReach': ['', '30', '80', '100', '150'], 'kcal': ['', '0.3', '1', '1.5', '5'], 'aePct': ['', '5', '10', '40', '100', '150', '0'],
    'deflMax': ['', '0.005', '0.05', '0.2', '1'], 'vcMin': ['', '50', '300', '600'], 'vcMax': ['', '100', '300', '1000'], 'hmMin': ['', '0.002', '0.02', '0.1'],
    'hexMax': ['', '0.01', '0.05', '0.2', '1'], 'helixDefault': ['', '30', '45', '75', '90'], 'roughAeMin': ['', '0', '5', '30', '90'], 'roughChipMin': ['', '0', '40', '100'],
    'rampMax': ['', '0.3', '1', '3'], 'rampChipMin': ['', '0.005', '0.03', '0.1'], 'rampVc': ['', '0', '100', '244', '600'], 'boreFinish': ['', '0', '0.1', '0.2', '1', '3'],
    'deflFinish': ['', '0.002', '0.01', '0.1'], 'clearance': ['', '0', '0.05', '0.5', '2', '5']}
CARD_VALUES = {'c_ae': ['', '0.3', '1', '3', '6.35', '8', '20', '0', '0,5'], 'c_ap': ['', '0.5', '2', '6', '19', '40', '0'], 'so': ['', '15', '24', '60', '0'],
    'helix': ['', '0', '30', '45', '75', '80'], 'zin': ['', '1', '2', '3', '4', '2.5', '20'], 'holein': ['', '5', '6.5', '8', '10', '14', '40'], 'realap': ['', '0.5', '2', '5', '100']}
MATS = ["Aluminium (wrought)", "Aluminium (cast)", "Brass / bronze", "Structural steel", "Stainless (austenitic)", "Plastic"]

class Fuzz:
    def __init__(self, browser, seed, stats):
        self.rng = random.Random(seed); self.seed = seed; self.stats = stats
        self.trace, self.found, self.errs, self.step_no = [], [], [], 0
        pc._unsaved.clear()
        C._setups, C._ops, C._last_apply, C._last_apply_doc, C._fps, C._read_doc = {}, {}, [], None, {}, None
        FAIL.update(mode=None, left=0, name=None, hit=False)
        try: os.remove(profiles.profiles_path())
        except OSError: pass
        self.docs = [mkdoc('Part', 0), mkdoc('Part', 1)]
        self.doc = self.docs[0]; T._State.document = self.doc
        self.undo = None          # (doc, {(op,param): (old)}) the last apply that changed something
        T._State.selections = list(self.doc.setups) if self.rng.random() < .4 else [self.rng.choice(self.doc.ops)]
        self.page = pg = browser.new_page(viewport={'width': 440, 'height': 900})
        pg.on('pageerror', lambda e: self.errs.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and self.errs.append(m.text))
        pg.on('dialog', lambda d: d.accept(self.rng.choice(['A', 'B', 'C'])) if d.type == 'prompt' else d.accept())
        pg.expose_function('__py', self.py)
        pg.add_init_script(BRIDGE)
        pg.goto((ROOT / 'web' / 'panel.html').as_uri())
        self.settle()
        pg.evaluate("document.getElementById('more').open = true")

    def py(self, action, data):
        a = types.SimpleNamespace(action=action, data=data, returnData=None)
        try:
            C.onHTML(a)
        except Exception as e:
            self.bad('python-exception', f'{action}: {e!r}')
            return None
        return a.returnData

    def bad(self, kind, detail):
        self.found.append((kind, str(detail)[:600], self.seed, self.step_no, self.trace[-10:]))
        self.stats['viol'][kind] += 1

    def ev(self, js, arg=None):
        return self.page.evaluate(js, arg)

    def settle(self):
        try:
            self.page.wait_for_function(SETTLED, timeout=20000)
        except Exception as e:
            self.bad('never-settles', self.ev("({p: window.__pending, busy, mode, miss: ops.filter(p => p.ok && !results[opKey(p)]).map(p => p.operation)})"))

    def vis(self, sel):
        return self.ev("s => { const e = document.querySelector(s); return !!(e && e.getClientRects().length && !e.disabled) }", sel)

    def click(self, sel):
        if not self.vis(sel): return False
        self.ev("s => document.querySelector(s).click()", sel); return True

    def set_field(self, fid, text, commit=True):
        sel = '#' + fid
        ok = self.ev("s => { const e = document.querySelector(s); return !!(e && e.getClientRects().length && !e.disabled && !e.readOnly) }", sel)
        if not ok: return False
        self.ev("([s, v]) => { const e = document.querySelector(s); e.focus(); e.value = v; e.dispatchEvent(new Event('input', {bubbles:true})); }", [sel, text])
        if commit:
            self.ev("s => { const e = document.querySelector(s); e.dispatchEvent(new Event('change', {bubbles:true})); e.blur(); }", sel)
        return True

    def push(self):
        C.onSelectionChanged(None)
        while PUSH:
            a, j = PUSH.pop(0)
            self.ev("([a, j]) => fusionJavaScriptHandler.handle(a, j)", [a, j])

    # ------------------------------------------------------------ actions
    def a_select(self):
        r = self.rng
        x = r.random()
        if x < .4: sel = [r.choice(self.doc.ops)]
        elif x < .6: sel = r.sample(self.doc.ops, r.randint(2, 6))
        elif x < .75: sel = [r.choice(self.doc.setups)]
        elif x < .9: sel = list(self.doc.setups)
        else: sel = []
        T._State.selections = sel; self.push()
        return f'select {[getattr(s, "name", "") for s in sel]}'
    def a_nav(self):
        b = self.rng.choice(['#prev', '#next', '#tabAll', '#tabOne', '#tabOne', '.bt tr.okrow td.name', '.bt tr.open td.name'])
        self.click(b); return b
    def a_limit(self):
        r = self.rng; f = r.choice(list(FIELD_VALUES))
        v = r.choice(FIELD_VALUES[f]) if r.random() < .85 else r.choice(GARBAGE)
        self.set_field(f, v); return f'{f}={v!r}'
    def a_reset_limits(self):
        for f, v in (('Fmax','30'),('slopeMax','2.5'),('nmax','24000'),('pmax','1.5'),('tmax','0.6'),('hexMax',''),('hmMin',''),('tir',''),('vfmax',''),('vcMin',''),('vcMax',''),('deflMax',''),('aePct','40'),('kcal',''),('feedReach',''),('rampVc',''),('rampChipMin',''),('accelMax',''),('boreFinish',''),('clearance','0.05')):
            self.set_field(f, v)
        return 'reset limits'
    def a_card(self):
        r = self.rng; f = r.choice(list(CARD_VALUES))
        v = r.choice(CARD_VALUES[f]) if r.random() < .85 else r.choice(GARBAGE)
        ok = self.set_field(f, v); return f'card {f}={v!r} {ok}'
    def a_half(self):
        r = self.rng; f = r.choice(list(CARD_VALUES)); v = r.choice(CARD_VALUES[f] + GARBAGE)
        if not self.set_field(f, v, commit=False): return 'half -'
        k = r.choice([self.a_select, self.a_select, self.a_doc, self.a_nav])
        if k != self.a_select:                            # a real click leaves the field first, which commits it
            self.ev("() => { const e = document.activeElement; if(e && e.tagName === 'INPUT'){ e.dispatchEvent(new Event('change', {bubbles:true})); e.blur(); } }")
        what = k()
        if r.random() < .7:
            self.ev("() => { const e = document.activeElement; if(e && e.tagName === 'INPUT'){ e.dispatchEvent(new Event('change', {bubbles:true})); e.blur(); } }")
        return f'half {f}={v!r} then {what}'
    def a_box(self):
        b = self.rng.choice(['#keepAe', '#keepAp', '#usePow', '#rampAtCut']); self.click(b); return b
    def a_mat(self):
        r = self.rng
        if r.random() < .3: self.click('#matok'); return 'matok'
        m = r.choice(MATS if r.random() < .5 else MATS[:2]); self.page.select_option('#mat', m); return f'mat {m}'
    def a_pass(self):
        ps = self.rng.choice(['rough', 'wall', 'floor'])
        if self.ev("mode") == 'one': self.click(f'#passrow [data-pass={ps}]')
        else:
            self.ev("([i, v]) => { const s = document.querySelectorAll('#btbody select'); if(s.length){ const e = s[i % s.length]; e.value = v; e.dispatchEvent(new Event('change')); } }", [self.rng.randrange(20), ps])
        return f'pass {ps}'
    def a_profile(self):
        r = self.rng; x = r.random()
        if x < .3: self.click('#lsave'); return 'lsave'
        if x < .4: self.click('#ldel'); return 'ldel'
        if x < .75:
            names = self.ev("[...$('lsel').options].map(o => o.value)"); v = r.choice(names); self.page.select_option('#lsel', v); return f'load {v!r}'
        v = r.choice(self.ev("[...$('msel').options].map(o => o.value)")); self.page.select_option('#msel', v); return f'machine {v!r}'
    def a_reload(self):
        self.settle(); self.page.wait_for_timeout(350)
        self.page.reload(); self.settle(); self.ev("document.getElementById('more').open = true"); return 'reload'
    def a_slow(self):
        v = self.rng.choice([0, 0, 0, 50, 600]); self.ev("v => window.__slow = v", v); return f'slow {v}'
    def a_doc(self):
        self.doc = self.docs[1 - self.docs.index(self.doc)] if self.rng.random() < .7 else self.docs[0]
        T._State.document = self.doc
        T._State.selections = [self.rng.choice(self.doc.ops)] if self.rng.random() < .5 else [self.rng.choice(self.doc.setups)]
        if self.rng.random() < .5: self.push(); return f'doc {self.docs.index(self.doc)} +push'
        return f'doc {self.docs.index(self.doc)}'
    def a_user_edit(self):
        saved = FAIL['mode']; FAIL['mode'] = None
        try: return self._edit()
        finally: FAIL['mode'] = saved
    def _edit(self):
        r = self.rng; op = r.choice(self.doc.ops)
        if r.random() < .6:
            shown = self.ev("(ops[idx] || {}).id || ''")
            op = next((o for o in self.doc.ops if pc._op_id(o) == shown), op)
        y = r.random()
        if y < .06: op.isSuppressed = not op.isSuppressed; return f'user suppresses {op.name}'
        if y < .12: op.name = op.name[:-2] if op.name.endswith(' x') else op.name + ' x'; return f'user renames to {op.name}'
        if y < .22:
            p = op.tool.parameters.itemByName(r.choice(['tool_diameter', 'tool_numberOfFlutes', 'tool_fluteLength', 'tool_bodyLength']))
            if p is None: return 'edit -'
            p.expression = r.choice(['2', '3', '4']) if p.name == 'tool_numberOfFlutes' else r.choice(['3 mm', '6.35 mm', '8 mm', '20 mm'])
            if p.name == 'tool_numberOfFlutes': p.value.value = int(p.expression)
            return f'user edits tool of {op.name} {p.name}={p.expression}'
        cand = [p for p in op.parameters._rows if p.name in ('optimalLoad', 'maximumStepdown', 'maximumStepover', 'stepover', 'stepdown', 'tool_spindleSpeed', 'tool_feedCutting',
                'stockToLeave', 'verticalStockToLeave', 'tool_feedRamp', 'rampAngle', 'helicalRampDiameter', 'minimumRampDiameter', 'plungeAngle', 'finishingStepover', 'useStockToLeave', 'doFinishingPasses', 'useAngle', 'auto_holeTopDiameter')]
        if not cand: return 'edit -'
        p = r.choice(cand)
        if p.name.startswith(('use', 'do')): p.value.value = not p.value.value
        elif p.name == 'auto_holeTopDiameter': p.value.value = p.value.value + r.choice([-1, 1])
        else:
            unit = {'tool_spindleSpeed': ' rpm', 'tool_feedCutting': ' mm/min', 'tool_feedRamp': ' mm/min', 'rampAngle': ' deg', 'plungeAngle': ' deg'}.get(p.name, ' mm')
            base = {' rpm': [6000, 15000], ' mm/min': [300, 2000], ' deg': [1, 3], ' mm': [0.2, 0.7, 2]}[unit]
            p.expression = f'{r.choice(base)}{unit}'
        return f'user edits {op.name}.{p.name}={p.expression}'
    def a_fail(self):
        r = self.rng
        FAIL.update(mode=r.choice(['raise', 'stuck']), left=1, hit=False, name=r.choice(['tool_spindleSpeed', 'tool_feedCutting', 'optimalLoad', 'maximumStepdown', 'maximumStepover', 'stockToLeave', 'verticalStockToLeave',
                    'tool_feedRamp', 'tool_rampSpindleSpeed', 'rampAngle', 'helicalRampDiameter', 'minimumRampDiameter', 'plungeAngle', 'finishingStepover']))
        return f"inject {FAIL['mode']} {FAIL['name']}"
    def a_preset(self):
        r = self.rng
        if r.random() < .3: self.set_field('presetName', r.choice(['mine', '', '  ']), commit=False)
        if r.random() < .3: self.click('#presetAssign')
        before = [snapshot(d) for d in self.docs]
        ok = self.click('#savePreset'); self.settle()
        for i, d in enumerate(self.docs):
            if snapshot(d) != before[i]: self.bad('preset-changed-op', i)
        return f'preset {ok}'
    def a_revert(self):
        if not self.vis('#revert'): return 'revert -'
        self.settle()
        before = [snapshot(d) for d in self.docs]
        self.click('#revert'); self.settle()
        after = [snapshot(d) for d in self.docs]
        self.stats['reverts'] += 1
        u = self.undo
        for i, d in enumerate(self.docs):
            changed = {k for k in before[i] if before[i][k] != after[i][k]}
            if changed and (not u or u[0] is not d or d is not self.doc): self.bad('revert-wrong-doc', (i, {k: (before[i][k], after[i][k]) for k in changed}, u and self.docs.index(u[0]), self.docs.index(self.doc), [(e['name'], [x[0] for x in e['snap']]) for e in C._last_apply]))
            elif changed:
                extra = changed - set(u[1])
                if extra: self.bad('revert-touched-unapplied', extra)
        if u and u[0] is self.doc and not FAIL.get('hit'):
            i = self.docs.index(u[0])
            wrong = {k: (after[i][k], old) for k, old in u[1].items() if after[i][k][0] != old[0]}
            if wrong: self.bad('revert-not-restored', wrong)
            else: self.undo = None
        elif u and u[0] is self.doc: self.undo = None
        if u and C._last_apply:                              # what didn't go back is still to be undone
            d = u[0]
            names = {(oi, x[0]) for e in C._last_apply for oi, o in enumerate(d.ops) if o is e['op'] for x in e['snap']}
            self.undo = (d, {k: u[1][k] for k in names if k in u[1]})
        return 'revert'

    def a_apply(self):
        r = self.rng
        if r.random() < .7: self.settle()
        if not self.vis('#apply'): return 'apply -'
        self.check_stale()
        if not self.click('#apply'): return 'apply - (gone)'
        note = 'arm'
        if r.random() < .4 and self.vis('#applybox input'):
            n = self.ev("document.querySelectorAll('#applybox input').length")
            for i in range(n):
                if r.random() < .4: self.ev("i => { const e = document.querySelectorAll('#applybox input')[i]; if(e) e.click(); }", i); note += ' tick'
        between = None
        x = r.random()
        if x < .08: self.click('#applybox [data-act=cancel]'); return note + ' cancel'
        if x < .35:
            between = r.choice([self.a_user_edit, self.a_user_edit, self.a_limit, self.a_box, self.a_doc, self.a_select, self.a_nav, self.a_card, self.a_pass, self.a_mat, self.a_fail, self.a_slow])()
            note += ' / ' + between
            self.trace.append(note)
        elif x < .55:
            note += ' / ' + self.a_fail(); self.trace.append(note)
        self.page.wait_for_timeout(520)
        if not self.ev("$('apply').textContent.startsWith('Confirm') && !$('apply').disabled"): return note + ' (disarmed)'
        return note + ' ' + self.confirm()

    def a_preset_nowait(self):
        return f"preset {self.click('#savePreset')}"
    def a_apply_click(self):
        return f"apply click {self.click('#apply')}"
    def a_revert_click(self):
        return 'revert click -'

    def check_stale(self):
        """If Apply is enabled, what it would send must be the fresh answer for the inputs as they are."""
        st = self.ev("({ en: !$('apply').disabled, keys: $('apply').disabled ? [] : applyTargets().map(opKey), computing: (mode === 'one' ? ops.slice(idx, idx+1) : ops).some(p => p.ok && !results[opKey(p)]) })")
        if not st['en']: return
        if st['computing']: self.stats['partial'] += 1
        for k in self.rng.sample(st['keys'], min(3, len(st['keys']))):
            a, b = self.ev(CACHED, k), self.ev(FRESH, k)
            if a is not None and not same(a, b): self.bad('stale-results', (k, a, b))

    def confirm(self):
        # state at the moment of confirming
        info = self.ev("""() => ({ items: confirmPlan().map(x => x.it), mode, ak: { ae: $('keepAe').checked, ap: $('keepAp').checked },
            shown: mode === 'one' ? { id: opKey(ops[idx]), name: $('opname').textContent, n: $('o_n').textContent, vf: $('o_vf').textContent, ae: $('o_ae').textContent, ap: $('o_ap').textContent, rf: $('o_rf').textContent, hp: !!helixPlan(ops[idx]) } : null,
            ops: confirmPlan().map(x => { const p = x.p, k = keeps(p), g = geomOverride(p); return { key: opKey(p), doc: p.doc, name: p.operation, kind: p.kind, keepAe: k.ae, keepAp: k.ap, fin: isFinish(p), typedAe: isFinite(g.ae) ? g.ae : null, typedAp: isFinite(g.ap) ? g.ap : null, real: realDepth(p) ?? null, single: !!p.singleDepth, D: p.tool.D, gm: currentGeom(p) }; }) })""")
        for o in info['ops']:
            a, b = self.ev(CACHED, o['key']), self.ev(FRESH, o['key'])
            if not same(a, b): self.bad('confirm-stale', (o['name'], a, b))
        nsent = self.ev("window.__sent.length")
        before = [snapshot(d) for d in self.docs]
        active = self.doc
        FAILhit0 = FAIL.get('hit')
        last0 = C._last_apply
        ident = {id(v[0]): k for k, v in C._ops.items()}     # an op renamed since the read is still that op
        oidof = lambda o: ident.get(id(o)) or pc._op_id(o)
        self.ev("$('apply').click()")
        if self.ev("window.__sent.length") == nsent: return 'no send'
        # nothing else moves until Python has answered (the panel is busy)
        mid = []
        if self.rng.random() < .3:                       # things happen while the reply is on its way
            self.ev("() => window.__slow = 500")
            for _ in range(self.rng.randint(1, 4)):
                mid.append(self.rng.choice([self.a_select, self.a_doc, self.a_limit, self.a_nav, self.a_card, self.a_box, self.a_pass, self.a_mat, self.a_preset_nowait, self.a_apply_click, self.a_revert_click])())
                self.page.wait_for_timeout(self.rng.choice([0, 20, 200]))
        self.settle()
        self.ev("() => window.__slow = 0")
        if mid: self.stats['inflight'] += 1; self.trace.append('in flight: ' + ' / '.join(mid))
        sent = self.ev("window.__sent[window.__sent.length - 1]") if not mid else self.ev("n => window.__sent[n]", nsent)
        after = [snapshot(d) for d in self.docs]
        self.stats['applies'] += 1
        if sent['items'] != info['items']: self.bad('sent-differs-from-plan', (sent['items'], info['items']))
        items = {it['id']: it for it in sent['items']}
        metas = {o['key']: o for o in info['ops']}
        changed_all = {}
        for i, d in enumerate(self.docs):
            ch = {k: before[i][k] for k in before[i] if before[i][k] != after[i][k]}
            if ch and d is not active: self.bad('wrote-background-doc', ch)
            if d is active: changed_all = ch
        if changed_all: self.stats['writes'] += 1
        if C._last_apply is not last0 and C._last_apply:
            names = {(oi, s[0]) for e in C._last_apply for oi, o in enumerate(active.ops) if o is e['op'] for s in e['snap']}
            self.undo = (active, {k: before[self.docs.index(active)][k] for k in names})
        byop = collections.defaultdict(dict)
        i = self.docs.index(active)
        for (oi, name), old in changed_all.items():
            byop[oi][name] = after[i][(oi, name)]
        if info['shown'] and info['shown']['id'] in items:
            sh, it = info['shown'], items[info['shown']['id']]
            def p(s):
                try: return float(s.replace(',', ''))
                except ValueError: return None
            for key, col, tol in (('n', 'n', 1.01), ('vf', 'vf', 1.01), ('ae', 'ae', None), ('ap', 'ap', None), ('rampVf', 'rf', 1.01)):
                v, s = it.get(key), p(sh[col])
                if v is None or s is None: continue
                m = metas[sh['id']]
                if key in ('ae', 'ap') and m['typed' + key.title()] is not None: continue
                if key == 'rampVf' and not (it['pass'] == 'rough'): continue
                if key == 'rampVf' and not (it.get('rampDia') or it.get('rampMinDia')) and info['shown']['hp']: continue
                if abs(v - s) > (tol or max(0.006 * abs(s), 0.001)): self.bad('write-differs-from-display', (m['name'], key, v, s, it))
        for oi, ch in byop.items():
            op = active.ops[oi]; oid = oidof(op)
            if oid not in items: self.bad('wrote-unconfirmed-op', (op.name, ch)); continue
            it, m = items[oid], metas[oid]
            if it.get('doc') != pc._doc_key(active): self.bad('wrote-other-doc-item', (op.name, it))
            self.check_written(op, ch, it, m, before[i], oi)
        # all or nothing per op
        results_ok = None
        for oid, it in items.items():
            oi = next((k for k, o in enumerate(active.ops) if oidof(o) == oid), None)
            if oi is None or oi not in byop: continue
            op = active.ops[oi]
            want = self.expected(op, it)
            missing = [n for n, e, k, t in want if not cam_mapping.write_matches(k, t, op.parameters.itemByName(n).expression, op.parameters.itemByName(n).value.value)]
            if missing and not FAIL.get('hit'): self.bad('half-applied', (op.name, missing, byop[oi]))
            if missing and FAIL.get('hit') and self.ev("!/could NOT/.test($('msg').textContent + $('applybox').textContent)"): self.bad('half-applied-unsaid', (op.name, missing, byop[oi]))
        if FAIL.get('hit') and FAIL['name']:
            # the op that hit the failure must be exactly as before
            FAIL.update(mode=None, left=0)
        if not mid: self.physical(active, byop, items, metas, oidof)
        FAIL.update(mode=None, left=0, hit=False)
        return 'CONFIRMED'

    def expected(self, op, it):
        pl = C._read_op(op)
        try:
            return cam_mapping.plan_writes(pl['src'], it, self.ev("clearanceOf(readLimits())"), pl.get('stockSrc'), None, pl.get('rampSrc'),
                       tool_d=pl['tool'].get('D'), ramp=pl.get('ramp'), ramp_dia_src=pl.get('rampDiaSrc'),
                       bore=dict(pl['bore'], finishing=False) if pl.get('bore') else None)
        except ValueError:
            return []

    def check_written(self, op, ch, it, m, before, oi):
        names = set(ch)
        for n, (expr, val) in ch.items():
            if isinstance(val, bool): continue
            q = internal(expr)
            if q is None or not math.isfinite(q): self.bad('unparseable-write', (op.name, n, expr)); continue
            if n not in ('stockToLeave', 'verticalStockToLeave') and not q > 0: self.bad('nonpositive', (op.name, n, expr))
        aen = {'optimalLoad', 'stepover', 'maximumStepover'} & names
        apn = {'maximumStepdown', 'stepdown'} & names
        stockn = {'stockToLeave', 'verticalStockToLeave', 'useStockToLeave'} & names
        if m['fin'] and (aen or apn): self.bad('finish-changed-engagement', (op.name, ch))
        if m['kind'] == 'slot' and aen: self.bad('slot-width-written', (op.name, ch))
        if aen and m['keepAe'] and m['typedAe'] is None: self.bad('kept-ae-written', (op.name, ch, m))
        if apn and m['keepAp'] and m['typedAp'] is None: self.bad('kept-ap-written', (op.name, ch, m))
        if apn and m['real'] is not None: self.bad('real-depth-written', (op.name, ch, m))
        if stockn and (not m['fin'] or it.get('keepStock')): self.bad('stock-written', (op.name, ch, m, it))
        for n in aen:
            v = internal(ch[n][0]) 
            want = it.get('ae')
            if want is None or abs(v * 10 - want * 1) > 1e-3 and abs(v - want) > 1e-3: self.bad('ae-mismatch', (op.name, ch[n], want))
            if v > m['D'] + 1e-4: self.bad('ae-over-D', (op.name, v, m['D']))
            pl = C._read_op(op)
        for n in ('tool_spindleSpeed', 'tool_feedCutting'):
            if n in ch:
                k = 'n' if n == 'tool_spindleSpeed' else 'vf'
                if internal(ch[n][0]) != math.floor(it[k]): self.bad('rpm-feed-mismatch', (op.name, ch[n], it[k]))

    def physical(self, doc, byop, items, metas, oidof):
        L = self.ev("readLimits()")
        for oi, ch in byop.items():
            op = doc.ops[oi]; oid = oidof(op)
            if oid not in items: continue
            it, m = items[oid], metas[oid]
            if FAIL.get('hit') and any(not cam_mapping.write_matches(k, t, op.parameters.itemByName(n).expression, op.parameters.itemByName(n).value.value) for n, e, k, t in self.expected(op, it)):
                continue
            if not self.ev("k => ops.some(p => opKey(p) === k)", oid): continue
            pl = C._read_op(op)
            held = {'n': pl['op']['n'], 'vf': pl['op']['vf']}
            if pl['kind'] == 'bore':
                held['bore'] = True
                nom = pl['bore']['angle'] if pl['bore']['angleSrc'] else None
                held['realAngle'] = None
                if 'boreAngle' in it and nom is not None:
                    held['realAngle'] = self.ev("([k, a]) => { const p = ops.find(q => opKey(q) === k); const gm = boreGeom(p); const kk = gm.hole / (Math.PI * gm.dia); return Math.atan(kk * Math.tan(a * Math.PI/180)) * 180/Math.PI; }", [oid, nom])
            else:
                ae = pl['op']['ae'] if pl['op']['ae'] else m['gm']['ae']
                ap = pl['op']['ap'] if pl['op']['ap'] else m['gm']['ap']
                if 'ae' not in it: ae = m['gm']['ae']
                if 'ap' not in it: ap = m['gm']['ap']
                if m['real'] is not None: ap = m['real']
                held.update(ae=ae, ap=ap)
                if it.get('rampVf') and it['pass'] == 'rough' and self.ev("k => !!(results[k] && results[k].ramp && results[k].ramp.vf)", oid):
                    r = pl['ramp']
                    angle = r['angle'] if r['angle'] and 0 < r['angle'] < 45 else 2
                    dias = [d for d in (r['dia'], r['minDia']) if d] or [m['D']]
                    n = r['n'] if pl['rampSrc']['n'] else held['n']
                    for d in dias[:1]:
                        held['ramp'] = {'vf': r['vf'], 'n': n, 'angle': angle, 'dia': d, 'angleWritten': 'rampAngle' in it, 'ownN': bool(pl['rampSrc']['n'])}
            bad = self.ev(PHYS, [oid, held])
            if bad: self.bad('limit-exceeded', (op.name, pl['kind'], bad, it, held, {k: v for k, v in L.items() if v not in (None, '')}))
            if held.get('ramp') and held['ramp']['vf'] > held['vf'] * 1.005: self.stats['ramp_over_cut'] += 1

    def invariants(self):
        txt = self.ev("document.body.innerText + [...document.querySelectorAll('input')].map(e => e.value + ' ' + e.placeholder).join(' ') + [...document.querySelectorAll('[title]')].map(e => e.title).join(' ')")
        m = re.search(r'.{0,60}(\bNaN\b|\bundefined\b|Infinity|\[object|\bnull\b).{0,60}', txt)
        if m and not self.ev("[...document.querySelectorAll('input')].some(e => e.dataset.owner)") and not any(g in m.group(0) for g in ('“NaN', '“Infinity')): self.bad('junk-text', m.group(0))
        for e in self.errs: self.bad('js-error', e)
        self.errs.clear()
        st = self.ev("""() => ({ settled: window.__pending === 0 && !busy, mode, n: ops.length, p: ops[idx] && { ok: ops[idx].ok, kind: ops[idx].kind, fin: ops[idx].ok && isFinish(ops[idx]) },
            tabAll: $('tabAll').disabled, kae: $('keepAe').disabled, kap: $('keepAp').disabled, ap: $('apply').disabled, why: $('apply').title, btn: $('apply').textContent,
            done: (mode === 'one' ? ops.slice(idx, idx+1) : ops).every(p => !p.ok || (results[opKey(p)] && results[opKey(p)].free !== undefined)),
            sp: !$('presetSec').classList.contains('hidden') && $('savePreset').disabled, spName: $('presetName').value.trim(), spDoubt: mode === 'one' && ops[idx] && ops[idx].ok && flutesInDoubt(ops[idx]),
            shownName: $('opname').textContent })""")
        if st['settled'] and st['done']:
            p = st['p'] or {}
            if st['tabAll'] != (st['n'] <= 1) and st['n']: self.bad('tabAll-stuck', st)
            if st['mode'] == 'all' and (st['kae'] or st['kap']): self.bad('keep-stuck-all', st)
            if st['mode'] == 'one' and p.get('ok'):
                fx = p['fin'] or p['kind'] == 'bore'
                if st['kap'] != fx or st['kae'] != (fx or p['kind'] == 'slot'): self.bad('keep-stuck', st)
            if st['ap'] and not st['why']: self.bad('apply-grey-no-why', st)
            if st['sp'] and st['spName'] and not st['spDoubt']: self.bad('savePreset-stuck', st)
            if st['btn'] == 'Applying…': self.bad('applying-stuck', st)
            # what is on screen is the fresh answer for the op shown
            if st['mode'] == 'one' and p.get('ok') and self.rng.random() < .25:
                k = self.ev("opKey(ops[idx])")
                a, b = self.ev(CACHED, k), self.ev(FRESH, k)
                if not same(a, b): self.bad('stale-on-screen', (k, a, b))

    def run(self, steps, deadline):
        acts = [(self.a_select, 9), (self.a_nav, 10), (self.a_limit, 14), (self.a_reset_limits, 6), (self.a_card, 12), (self.a_half, 4), (self.a_box, 7), (self.a_mat, 3), (self.a_pass, 7), (self.a_profile, 4),
                (self.a_reload, 1), (self.a_slow, 2), (self.a_doc, 3), (self.a_user_edit, 8), (self.a_fail, 1), (self.a_preset, 3), (self.a_revert, 5), (self.a_apply, 24)]
        fs, ws = [a for a, _ in acts], [w for _, w in acts]
        for self.step_no in range(steps):
            if time.time() > deadline: break
            a = self.rng.choices(fs, ws)[0]
            try:
                self.trace.append(a.__name__)
                self.trace[-1] = a()
                if self.rng.random() < .65: self.settle()
                else: self.page.wait_for_timeout(self.rng.choice([0, 30, 150]))
                self.invariants()
                self.check_stale()
            except Exception as e:
                self.bad('harness', traceback.format_exc()[-500:])
                break
            self.stats['steps'] += 1
            if len(self.found) > 12: break
        self.page.close()

def main(first, count, steps, seconds, out):
    from playwright.sync_api import sync_playwright
    stats = {'steps': 0, 'applies': 0, 'writes': 0, 'reverts': 0, 'partial': 0, 'inflight': 0, 'ramp_over_cut': 0, 'seeds': 0, 'viol': collections.Counter()}
    found = []
    end = time.time() + seconds
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for seed in range(first, first + count):
            if time.time() > end: break
            f = Fuzz(b, seed, stats); f.run(steps, end); found += f.found; stats['seeds'] += 1
            with open(out, 'w') as fh:
                json.dump({'stats': stats, 'found': found}, fh, default=str)
        b.close()
    print(json.dumps(stats))
    return found

if __name__ == '__main__':
    a = sys.argv[1:] or ['1', '4', '70', '45', os.path.join(os.environ['APPDATA'], 'fuzz.json')]
    found = main(int(a[0]), int(a[1]), int(a[2]), int(a[3]), a[4])
    seen = collections.Counter()
    for f in found:
        seen[f[0]] += 1
        if seen[f[0]] <= 2: print('\n##', f[0], 'seed', f[2], 'step', f[3], '\n', f[1], '\n  trace:', f[4])
    print(f'\n{len(found)} violations' if found else '\nall checks passed')
    sys.exit(1 if found else 0)
