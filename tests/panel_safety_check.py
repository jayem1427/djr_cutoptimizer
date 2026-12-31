"""Safety checks of web/panel.html headless against a fake Fusion bridge: stale results, what an
Apply carries, stored overrides, typed values, number entry and the guards on the confirm.
Same style as panel_apply_check.py; needs Playwright, so pytest doesn't collect it:

    python tests/panel_safety_check.py

It exits non-zero on a failed check or a JavaScript error. The bridge is a stub: this checks the
panel, not Fusion.
"""
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'commands' / 'optimizer'))
import cam_mapping  # noqa: E402  (pure module: no adsk needed)


def tool(z='3', D=6.35, desc="'FLAT END MILL'", num=3, flute=19):
    t = {'tool_diameter': (f'{D} mm', D / 10, True), 'tool_fluteLength': (f'{flute} mm', flute / 10, True),
         'tool_bodyLength': ('24 mm', 2.4, True), 'tool_number': (str(num), num, True),
         'tool_description': (desc, '', True)}
    if z:
        t['tool_numberOfFlutes'] = (z, int(z), True)
    return t


def mm(v):
    return (f'{v} mm', v / 10, True)


def stock(radial=0.25, axial=0.0, on=True):
    return {'useStockToLeave': ('true' if on else 'false', on, True), 'stockToLeave': mm(radial),
            'verticalStockToLeave': mm(axial)}


def cut(n=18000, vf=1500, **kw):
    return dict({'tool_spindleSpeed': (f'{n} rpm', float(n), True),
                 'tool_feedCutting': (f'{vf} mm/min', float(vf), True)}, **kw)


def rough(ae=1, ap=6, **kw):
    return cut(optimalLoad=mm(ae), maximumStepdown=mm(ap), doMultipleDepths=('true', True, True), **dict(stock(), **kw))


def contour(ae=1, ap=3, radial=0.0, **kw):
    return cut(maximumStepover=mm(ae), maximumStepdown=mm(ap), doMultipleDepths=('true', True, True),
               **dict(stock(radial), **kw))


RAMP = {'rampType': ("'helix'", 'helix', True), 'tool_feedRamp': ('400 mm/min', 400.0, True),
        'tool_rampSpindleSpeed': ('10000 rpm', 10000.0, True), 'rampAngle': ('2deg', 2.0, True)}


def P(strategy, rows, name, i, t=None, doc='docA', fp=None, material='Aluminium (wrought)'):
    p = cam_mapping.build_payload(strategy, rows, t or tool(), op_name=name, material=material)
    p.update(setup='Setup1', id=f'Setup1␟{name}␟#{i}', preset=None)
    if doc is not None:
        p.update(doc=doc, fp=fp or f'fp{i}')
    return p


STUB = """
window.__calls = []; window.__ops = %s; window.__limits = %s; window.__warn = ''; window.__holdMaterial = false;
window.adsk = { fusionSendData: (action, json) => {
  const d = JSON.parse(json || '{}'); window.__calls.push([action, d]);
  if (action === 'getLimits') return JSON.stringify(window.__limits);
  if (action === 'saveLimits') { window.__limits = d.items; return '{"ok":true}'; }
  if (action === 'readOps') return JSON.stringify({ ok: true, ops: window.__ops });
  const w = window.__warn ? { warning: window.__warn } : {};
  if (action === 'apply') return JSON.stringify(Object.assign({ ok: true, applied: d.items.length, generating: true, canRevert: true,
    results: d.items.map(i => ({ id: i.id, ok: true, written: [] })) }, w));
  if (action === 'revert') return JSON.stringify(Object.assign({ ok: true, reverted: 1, generating: true, results: [] }, w));
  if (action === 'setMaterial') { const a = JSON.stringify({ ok: true, setups: d.setups });
    return window.__holdMaterial ? new Promise(r => window.__material = () => r(a)) : a; }
  return JSON.stringify({ ok: true, name: d.name, created: true });
}};
"""

FAILS, ERRS = [], []


def check(what, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + what + (f'   [{detail}]' if detail != '' and not ok else ''))
    if not ok:
        FAILS.append(what)


class Panel:
    browser = None

    def __init__(self, ops, limits=None, locale='en-US'):
        self.page = pg = self.browser.new_page(viewport={'width': 420, 'height': 1500}, locale=locale)
        pg.on('pageerror', lambda e: ERRS.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and ERRS.append(m.text))
        pg.add_init_script(STUB % (json.dumps(ops), json.dumps(limits or {})))
        pg.goto((ROOT / 'web' / 'panel.html').as_uri())
        self.idle()

    def __getattr__(self, name):
        return getattr(self.page, name)

    def idle(self):
        """Wait until every op shown has a result."""
        self.page.wait_for_timeout(200)
        self.page.wait_for_function("(mode === 'one' ? ops.slice(idx, idx + 1) : ops).every(p => !p.ok || results[opKey(p)])")

    def push(self, ops):
        self.page.evaluate("o => { window.__ops = o; fusionJavaScriptHandler.handle('selectionChanged', JSON.stringify({ ok: true, ops: o })) }", ops)

    def enter(self, fid, text):
        self.page.evaluate("document.getElementById('more').open = true")
        self.page.fill('#' + fid, text)
        self.page.press('#' + fid, 'Tab')
        self.idle()

    def calls(self, action):
        return [d for a, d in self.page.evaluate('window.__calls') if a == action]

    def apply(self):
        self.page.click('#apply')
        if self.page.inner_text('#apply').startswith('Confirm'):
            self.page.wait_for_timeout(550)
            self.page.click('#apply')
        self.page.wait_for_timeout(300)
        return self.calls('apply')[-1]['items']

    def best(self):
        return self.page.evaluate('(() => { const r = results[opKey(ops[idx])].opt; return r.ok ? { n: r.best.n, vf: r.best.vf, fz: r.best.fz, ae: r.best.ae, ap: r.best.ap, F: r.best.peak, defl: r.best.defl, kW: r.best.Pc, Mc: r.best.Mc } : { reason: r.reason }; })()')

    def stored(self):
        self.page.wait_for_timeout(400)
        return self.page.evaluate('window.__limits')


def working(helix=None, **limits):
    return {'__working': {'limits': dict({'Fmax': 30, 'slopeMax': 2.5, 'nmax': 24000}, **limits), 'helix': helix or {}}}


def stale():
    ops = [P('adaptive', rough(), f'R{i}', i) for i in range(1, 9)]
    pg = Panel(ops)
    pg.click('#tabAll')
    pg.idle()
    rows = "ops.map(p => { const r = results[opKey(p)].opt; return r.ok ? [Math.floor(r.best.vf), +r.best.ap.toFixed(2)] : r.reason; })"
    fresh = "ops.map(p => { const r = optimizeOp(p, readLimits(), true); return r.ok ? [Math.floor(r.best.vf), +r.best.ap.toFixed(2)] : r.reason; })"
    for what, change in (('a limit changes', "(() => { const e = $('Fmax'); e.value = '12'; e.dispatchEvent(new Event('change')); })()"),
                         ('the selection changes', None)):
        pg.evaluate('invalidate()')
        pg.wait_for_timeout(150)                         # the step chain is running
        if change:
            pg.evaluate(change)
        else:
            pg.push([P('adaptive', rough(), f'R{i}', i, tool(D=3.175)) for i in range(1, 9)])
        n = pg.evaluate("new Promise(r => setTimeout(() => r(Object.keys(results).length), 40))")
        check(f'1 the running chain stops at once when {what}', n == 0, n)
        pg.idle()
        check(f'1 ... and every row is from the new state when {what}', pg.evaluate(rows) == pg.evaluate(fresh), (pg.evaluate(rows), pg.evaluate(fresh)))
    pg.close()


def contract():
    pg = Panel([P('adaptive', rough(), 'Rough', 1, material=None)])
    pg.evaluate('window.__holdMaterial = false')
    pg.click('#matok')
    d = pg.calls('setMaterial')[-1]
    check('2 setMaterial sends doc', d.get('doc') == 'docA', d)
    pg.idle()
    pg.click('#savePreset')
    pg.wait_for_timeout(300)
    d = pg.calls('savePreset')[-1]
    check('2 savePreset sends doc, fp and z', (d.get('doc'), d.get('fp'), d.get('z')) == ('docA', 'fp1', 3), d)
    pg.idle()
    pg.evaluate("window.__warn = 'Toolpaths were NOT regenerated.'")
    it = pg.apply()[0]
    check('2 apply items echo doc and fp', (it.get('doc'), it.get('fp')) == ('docA', 'fp1'), it)
    check('2 apply warning shown, no "regenerating"', 'NOT regenerated' in pg.inner_text('#msg') and 'regenerating' not in pg.inner_text('#ver'),
          (pg.inner_text('#msg'), pg.inner_text('#ver')))
    pg.click('#revert')
    pg.wait_for_timeout(400)
    check('2 revert warning shown, no "regenerating"', 'NOT regenerated' in pg.inner_text('#msg') and 'regenerating' not in pg.inner_text('#ver'),
          (pg.inner_text('#msg'), pg.inner_text('#ver')))
    pg.close()
    pg = Panel([P('adaptive', rough(), 'Rough', 1, doc=None)])
    it = pg.apply()[0]
    check('2 old Python: no doc or fp in the item', 'doc' not in it and 'fp' not in it, it)
    pg.close()


def overrides_per_document():
    a = [P('contour2d', contour(ae=2, ap=6), '2D Contour1', 1)]
    pg = Panel(a)
    pg.enter('c_ap', '8')
    pg.click('#passrow [data-pass=rough]')
    pg.idle()
    saved = pg.stored()
    keys = [k for k in saved['__working']['helix'] if k.startswith(('geom:', 'pass:'))]
    geo = saved['__working']['helix'].get('geom:docA␞Setup1␟2D Contour1␟#1', {})
    check('3 keys carry the document, geom keeps the value it replaced',
          keys and all(k.split(':', 1)[1].startswith('docA␞') for k in keys) and geo == {'ap': 8, 'was': {'ap': 6}}, saved['__working']['helix'])
    pg.close()
    pg = Panel(a, saved)
    check('3 same document, same Fusion value: the typed stepdown is kept', pg.input_value('#c_ap') == '8')
    pg.push([P('contour2d', contour(ae=2, ap=4), '2D Contour1', 1)])
    pg.idle()
    check('3 Fusion holds another value: the typed one is dropped', pg.input_value('#c_ap') == '4', pg.input_value('#c_ap'))
    pg.push(a)
    pg.idle()
    check('3 ... for good', pg.input_value('#c_ap') == '6', pg.input_value('#c_ap'))
    pg.close()
    saved['__working']['helix']['pass:docA␞Setup1␟2D Contour1␟#1'] = 'floor'
    pg = Panel([P('contour2d', contour(ae=0.5, ap=1.5), '2D Contour1', 1, doc='docB')], saved)
    check('3 another document gets neither geometry nor pass', pg.input_value('#c_ap') == '1.5' and pg.evaluate('passFor(ops[0])') == 'wall',
          (pg.input_value('#c_ap'), pg.evaluate('passFor(ops[0])')))
    pg.close()
    old = {'geom:Setup1␟2D Contour1␟#1': {'ae': 9}, 'pass:Setup1␟2D Contour1␟#1': 'floor', 'so:T3·6.350': 20}
    old.update({f'pass:d␞op{i}': 'wall' for i in range(260)})
    pg = Panel(a, working(old))
    pg.click('#passrow [data-pass=floor]')
    store = pg.stored()['__working']['helix']
    own = [k for k in store if k.startswith(('geom:', 'pass:'))]
    check('3 keys without a document are ignored and pruned', 'geom:Setup1␟2D Contour1␟#1' not in store and 'pass:Setup1␟2D Contour1␟#1' not in store
          and pg.input_value('#c_ae') == '2' and store.get('so:T3·6.350') == 20, list(store)[:5])
    check('3 at most 200 kept, oldest dropped', len(own) == 200 and 'pass:d␞op0' not in own and 'pass:d␞op259' in own
          and own[-1] == 'pass:docA␞Setup1␟2D Contour1␟#1', (len(own), own[:2], own[-2:]))
    pg.close()


def flutes():
    lib1 = [P('adaptive', rough(), 'A', 1, tool('1'))]
    pg = Panel(lib1)
    honest = pg.best()['vf']
    pg.enter('zin', '3')
    saved = pg.stored()
    card, verdict = pg.inner_text('#opmeta'), pg.inner_text('#verdict')
    check('4 stored with the library count', saved['__working']['helix'].get('z:T3·6.350') == {'z': 3, 'lib': 1}, saved['__working']['helix'])
    check('4 typed count shown on the card and under Assumed', 'typed, library says 1' in card and 'Flutes: 3 typed, library says 1' in verdict.split('ASSUMED')[-1], (card, verdict))
    cur = pg.evaluate('results[opKey(ops[0])].cur.fz')
    check('13 current chip uses the typed flute count', abs(cur - 1500 / (18000 * 3)) < 1e-9, cur)
    pg.close()
    pg = Panel([P('adaptive', rough(), 'B', 5, tool('2'))], saved)
    check('4 another library count: the typed one does not apply', pg.input_value('#zin') == '2', pg.input_value('#zin'))
    pg.close()
    for what, t, want in (('library has another count', tool('1'), '1'), ('description states it', tool('1', desc="'3 FLUTE EM'"), '3'),
                          ('library has no count', tool(None), '3')):
        pg = Panel([P('adaptive', rough(), 'B', 5, t)], working({'z:T3·6.350': 3}))
        check(f'4 legacy plain number, {what}', pg.input_value('#zin') == want, pg.input_value('#zin'))
        pg.close()
    pg = Panel([P('adaptive', rough(), 'N', 1, tool(None))])
    check('15 Save preset is off without a flute count', pg.is_disabled('#savePreset'))
    pg.evaluate('onSavePreset()')
    check('15 ... and onSavePreset sends nothing', not pg.calls('savePreset'))
    pg.close()


def typed_values():
    A = [P('contour2d', contour(ae=2), 'Contour A', 1)]
    B = [P('contour2d', contour(ae=0.3), 'Contour B', 2, tool(num=7, D=3.175))]
    for fid, text, shows in (('c_ae', '1.8', '0.3'), ('so', '33', None), ('helix', '30', '45'), ('zin', '5', '3')):
        pg = Panel(A)
        pg.press('#' + fid, 'Control+a')
        pg.type('#' + fid, text)
        pg.push(B)
        pg.idle()
        pg.click('#opname')
        store = pg.stored().get('__working', {}).get('helix', {})
        value = pg.input_value('#' + fid)
        check(f'5 {fid} half typed when the selection changes is discarded', not store and value != text and (shows is None or value == shows), (store, value))
        check(f'5 {fid}: the field is left and it says so', pg.evaluate('document.activeElement.id') != fid and 'discarded' in pg.inner_text('#msg'), pg.inner_text('#msg'))
        pg.close()
    pg = Panel(A)
    pg.press('#so', 'Control+a')
    pg.type('#so', '33')
    pg.push(A)                                           # the same operation again
    pg.idle()
    pg.press('#so', 'Tab')
    pg.idle()
    check('5 a reread of the same operation keeps what is being typed', pg.stored()['__working']['helix'].get('so:T3·6.350') == 33)
    pg.close()


def keep_boxes():
    A = [P('adaptive', rough(), 'A', 1)]
    pg = Panel(A)
    pg.check('#keepAe')
    pg.uncheck('#keepAp')
    pg.push(A)
    pg.idle()
    check('6 a reselect keeps the Keep boxes', pg.is_checked('#keepAe') and not pg.is_checked('#keepAp'))
    pg.push([P('adaptive', rough(), 'B', 2)])
    pg.idle()
    check('6 another operation gets the defaults', not pg.is_checked('#keepAe') and pg.is_checked('#keepAp'))
    pg.close()


def confirm_guards():
    ops = [P('contour2d', contour(radial=-0.02), 'Finish', 1)]
    pg = Panel(ops)
    pg.dblclick('#apply')
    pg.wait_for_timeout(300)
    check('7 a double click does not run through the confirm', not pg.calls('apply') and pg.inner_text('#apply').startswith('Confirm'))
    pg.close()
    pg = Panel(ops)
    pg.focus('#apply')
    for _ in range(2):
        pg.keyboard.down('Enter')
    pg.wait_for_timeout(600)
    pg.keyboard.down('Enter')
    pg.keyboard.up('Enter')
    pg.wait_for_timeout(200)
    check('7 a held Enter does not confirm, even after 500 ms', not pg.calls('apply'))
    pg.press('#apply', 'Enter')
    pg.wait_for_timeout(300)
    check('7 a second press does', len(pg.calls('apply')) == 1)
    pg.close()


def numbers():
    pg = Panel([P('adaptive', rough(), 'A', 1)])
    cases = [('1234.5', 1234.5), ('24,000', 24000), ('1,234.5', 1234.5), ('.5', 0.5), ('0,05', 0.05), ('1,5', 1.5), ('12,75', 12.75),
             ('0,050', 0.05), ('6 mm', 6), ('2,500 mm/min', 2500), ('1500mm/s²', 1500), (' ', None),
             ('abc', 'NaN'), ('1.234,5', 'NaN'), ('1,23,4', 'NaN'), ('1e3', 'NaN'), ('-5', 'NaN'), ('5 6', 'NaN'), ('1.2.3', 'NaN')]
    got = pg.evaluate("c => c.map(x => { const v = parseNum(x); return v === undefined ? null : isFinite(v) ? v : 'NaN'; })", [c[0] for c in cases])
    bad = [(c[0], g) for c, g in zip(cases, got) if c[1] != g]
    check('8 the number parser', not bad, bad)
    pg.enter('nmax', '24,000')
    check('8 "24,000" is 24000, shown plain', pg.input_value('#nmax') == '24000' and pg.evaluate('readLimits().nmax') == 24000, pg.input_value('#nmax'))
    pg.enter('vfmax', '2500')
    pg.enter('vfmax', 'fast')
    check('8 an invalid limit goes back, with a message', pg.input_value('#vfmax') == '2500' and pg.evaluate('readLimits().vfmax') == 2500
          and 'Max feed' in pg.inner_text('#msg'), (pg.input_value('#vfmax'), pg.inner_text('#msg')))
    pg.enter('Fmax', '-3')
    check('8 a negative limit is not "no limit"', pg.input_value('#Fmax') == '30', pg.input_value('#Fmax'))
    pg.enter('c_ap', '0,5')
    check('8 card: "0,5" is 0.5', pg.input_value('#c_ap') == '0.5', pg.input_value('#c_ap'))
    pg.enter('c_ap', 'x')
    check('8 card: invalid goes back', pg.input_value('#c_ap') == '0.5' and 'Stepdown' in pg.inner_text('#msg'), pg.input_value('#c_ap'))
    for v in ('90', '455'):
        pg.enter('helix', v)
        check(f'9 helix {v} is refused', pg.input_value('#helix') == '45' and '0 to 75' in pg.inner_text('#msg')
              and pg.evaluate('toolOf(ops[0], readLimits()).helix') == 45, pg.input_value('#helix'))
    pg.enter('helixDefault', '90')
    check('9 ... in "Helix angle if unknown" too', pg.input_value('#helixDefault') == '45', pg.input_value('#helixDefault'))
    pg.close()
    pg = Panel([P('adaptive', rough(1.5, 6.5), 'A', 1)], locale='de-DE')
    shown = {f: pg.input_value('#' + f) for f in ('c_ae', 'c_ap', 'so')}
    ph = [pg.get_attribute('#' + f, 'placeholder') for f in ('deflMax', 'hmMin', 'hexMax')]
    check('8 de-DE: boxes hold plain numbers with a dot', shown == {'c_ae': '1.5', 'c_ap': '6.5', 'so': '24'} and not any(',' in x for x in ph), (shown, ph))
    pg.close()
    pg = Panel([P('adaptive', rough(), 'A', 1)], working({'T3·6.350': 455}))
    check('9 a stored helix out of range is ignored, with a note', pg.input_value('#helix') == '45' and 'out of range' in pg.inner_text('#verdict'), pg.inner_text('#verdict'))
    pg.close()
    t = tool()
    t['tool_helixAngle'] = ('90 deg', 90.0, True)
    p = P('adaptive', rough(), 'A', 1, t)
    p['tool']['helix'] = 90
    pg = Panel([p])
    check('9 a library helix out of range is ignored, with a note', pg.input_value('#helix') == '45' and 'library’s 90°' in pg.inner_text('#verdict'), pg.inner_text('#verdict'))
    pg.close()


def efficiency():
    pg = Panel([P('adaptive', rough(ap=12), 'A', 1)], working(Fmax=None, slopeMax=None, pmax=0.5, tmax=0.2, hexMax=0.2))
    want = pg.best()
    shown = (pg.inner_text('#o_p'), pg.inner_text('#o_t'))
    for v, box in (('80', '0.8'), ('', ''), ('0', '0'), ('500', '0')):
        pg.enter('eta', v)
        check(f'10 efficiency "{v}" works like 0.8, shown kW and N·m included', pg.input_value('#eta') == box and pg.best() == want
              and (pg.inner_text('#o_p'), pg.inner_text('#o_t')) == shown, (pg.input_value('#eta'), pg.best(), want))
    pg.close()


def slot_and_stock():
    r = P('adaptive', rough(), 'Rough', 1)
    s = P('slot', cut(maximumStepdown=mm(6), **stock(0.0)), 'Slot', 2)
    pg = Panel([r, s])
    pg.click('#next')
    pg.idle()
    for ps in ('rough', 'wall', 'floor'):
        pg.click(f'#passrow [data-pass={ps}]')
        pg.idle()
        g = pg.evaluate('(() => { const p = ops[idx], L = readLimits(), R = results[opKey(p)]; return { ae: currentGeom(p).ae, cur: R.cur && R.cur.peak,'
                        ' ok: R.opt.ok, b: R.opt.ok && R.opt.best.ae, F: R.opt.ok && R.opt.best.peak, cap: effLimits(p, L).Fmax, d: R.opt.ok && R.opt.best.defl, dl: deflLimit(p, L) }; })()')
        check(f'11 slot, {ps} pass: engagement is the diameter and the limits hold at it', g['ae'] == 6.35 and (not g['ok'] or
              (g['b'] == 6.35 and g['F'] <= g['cap'] * 1.001 and g['d'] <= g['dl'] * 1.001)), g)
    check('11 the slot stepover box is read only', not pg.is_editable('#c_ae') and pg.input_value('#c_ae') == '6.35')
    pg.close()
    off = P('adaptive', rough(**stock(0.5, 0.3, on=False)), 'Rough', 1)
    w = P('contour2d', contour(ae=1), 'Wall finish', 2)
    pg = Panel([off, w])
    pg.click('#next')
    pg.idle()
    check('12 stock switched off on the roughing is not used', pg.input_value('#c_ae') == '1', pg.input_value('#c_ae'))
    pg.close()


def finish_ramp():
    for has_n in (True, False):
        rows = dict(contour(ae=0.3, ap=2), **RAMP)
        if not has_n:
            del rows['tool_rampSpindleSpeed']
        rows.update(cut(n=10000, vf=600))
        p = P('pocket2d', rows, 'Floor finish', 1)
        pg = Panel([p], working(Fmax=500, slopeMax=50, deflMax=1, deflFinish=1))
        n = pg.best()['n']
        pg.click('#apply')
        box = pg.inner_text('#applybox')
        writes = pg.evaluate('itemWrites(ops[0], applyItem(ops[0])).map(x => x[1])')
        pg.wait_for_timeout(550)
        pg.click('#apply')
        pg.wait_for_timeout(300)
        it = pg.calls('apply')[-1]['items'][0]
        if has_n:
            check('14 finish: ramp spindle speed held', it['pass'] == 'floor' and it.get('rampN') == 10000 and 'tool_rampSpindleSpeed' in writes
                  and 'Ramp spindle speed held at 10,000 rpm' in box, (it, writes, box))
        else:
            want = 400 * n / 10000
            check('14 finish: ramp feed scaled with the spindle speed', abs(it.get('rampVf', 0) - want) < 1e-6 and 'tool_feedRamp' in writes
                  and 'keeps its chip' in box, (it, writes, box))
        plan = [w[0] for w in cam_mapping.plan_writes(p['src'], it, 0.05, p['stockSrc'], None, p['rampSrc'])]
        check('14 Python writes it on a finish pass', ('tool_rampSpindleSpeed' if has_n else 'tool_feedRamp') in plan, plan)
        pg.close()


def warnings():
    A = [P('adaptive', rough(), 'A', 1)]
    for f in ('0', ''):
        pg = Panel(A)
        pg.enter('Fmax', f)
        check(f'16 Max force "{f}" is said under Assumed', 'No force limit set' in pg.inner_text('#verdict').split('ASSUMED')[-1], pg.inner_text('#verdict'))
        pg.close()
    pg = Panel(A)
    pg.enter('c_ap', '25')
    v = pg.inner_text('#verdict')
    check('17 a kept stepdown past the flutes warns', 'Stepdown 25.0 mm is deeper than the 19.0 mm flutes: the shank will rub.' in v and 'ACT ON THIS' in v.upper(), v)
    pg.enter('c_ap', '19.3')
    check('17 within 2 % it does not', 'shank will rub' not in pg.inner_text('#verdict'))
    check('20 both wordings of the works depth are read', pg.evaluate("['A stepdown of 9.92 mm or less works.', 'A stepdown of 9.92 mm works.'].map(worksDepth)") == ['9.92', '9.92'])
    pg.close()


def late_material_and_profiles():
    pg = Panel([P('adaptive', rough(), 'A', 1, material=None)])
    pg.evaluate('window.__holdMaterial = true')
    pg.select_option('#mat', 'Brass / bronze')
    pg.push([P('adaptive', rough(), 'B', 2, doc='docB', material=None)])
    pg.idle()
    pg.evaluate('window.__material()')
    pg.wait_for_timeout(300)
    check('18 a late material answer leaves another selection alone', pg.evaluate('ops[0].material') is None, pg.evaluate('ops[0].material'))
    pg.close()
    pg = Panel([P('adaptive', rough(), 'A', 1)])
    pg.enter('Fmax', '')
    pg.enter('eta', '')
    pg.once('dialog', lambda d: d.accept('No limit'))
    pg.click('#lsave')
    saved = pg.stored()
    pg.enter('Fmax', '55')
    pg.select_option('#lsel', 'No limit')
    pg.idle()
    check('19 a blank limit is stored as null and loads blank', saved['No limit']['limits'].get('Fmax', 'missing') is None and pg.input_value('#Fmax') == ''
          and pg.input_value('#eta') == '', (saved['No limit']['limits'], pg.input_value('#Fmax')))
    pg.close()


def buttons_after_nothing():
    """Found by the fuzz: buttons left stale when a reread brings nothing, or while results arrive."""
    pg = Panel([P('adaptive', rough(), 'A', 1), P('adaptive', rough(), 'B', 2)], working(Fmax=100, slopeMax=50))
    pg.click('#tabAll')
    pg.idle()
    off = pg.evaluate("(() => { const k = opKey(ops[1]), R = results[k]; delete results[k]; renderApply();"
                      " const o = [$('apply').disabled, $('apply').title]; results[k] = R; renderApply(); return o.concat($('apply').disabled); })()")
    check('21 Apply waits until every row has a result', off == [True, 'Optimizing…', False], off)
    pg.click('#tabOne')
    pg.idle()
    pg.evaluate("""(() => { const send = window.adsk.fusionSendData;
        window.adsk.fusionSendData = (a, j) => a === 'readOps' ? JSON.stringify({ ok: false, empty: true, reason: 'Select an operation.', ops: [] }) : send(a, j); })()""")
    pg.click('#savePreset')
    pg.wait_for_timeout(300)
    check('21 Save preset comes back when the reread finds nothing selected', not pg.is_disabled('#savePreset'))
    pg.close()
    pg = Panel([])
    pg.wait_for_timeout(300)
    pg.evaluate("$('apply').title = ''; loadOps({ ok: false, empty: true, reason: 'Select an operation.' })")   # as the first read finds it
    check('21 a grey Apply says why with nothing selected', 'select an operation' in (pg.get_attribute('#apply', 'title') or ''), pg.get_attribute('#apply', 'title'))
    pg.close()
    pg = Panel([{'ok': False, 'operation': 'Drill', 'setup': 'Setup1', 'strategy': 'drill', 'id': 'd', 'reason': 'Not covered.'}])
    check('21 the stepover and stepdown boxes are read only on an operation the model refuses',
          not pg.is_editable('#c_ae') and not pg.is_editable('#c_ap'))
    pg.close()


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        Panel.browser = pw.chromium.launch()
        for part in (stale, contract, overrides_per_document, flutes, typed_values, keep_boxes, confirm_guards, numbers,
                     efficiency, slot_and_stock, finish_ramp, warnings, late_material_and_profiles,
                     buttons_after_nothing):
            part()
        Panel.browser.close()
    check('no JavaScript errors', not ERRS, ERRS)
    print(f'\n{len(FAILS)} failed' if FAILS else '\nall checks passed')
    return 1 if FAILS else 0


if __name__ == '__main__':
    os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    sys.exit(main())
