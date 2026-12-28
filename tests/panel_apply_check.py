"""Drive web/panel.html headless against a fake Fusion bridge: confirm box, Apply, the
written report, Copy report and Revert. Needs Playwright (pip install playwright;
playwright install chromium), so pytest doesn't collect it. Run it by hand:

    python tests/panel_apply_check.py

It prints what it saw and exits non-zero on a failed check or a JavaScript error. The op
payloads come from cam_mapping.build_payload, so they have the shape the add-in sends. The
bridge is a stub: this checks the panel, not Fusion.
"""
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'commands' / 'optimizer'))
import cam_mapping  # noqa: E402  (pure module: no adsk needed)

TOOL = {'tool_diameter': ('6.35 mm', 0.635, True), 'tool_numberOfFlutes': ('1', 1, True),
        'tool_fluteLength': ('19 mm', 1.9, True), 'tool_bodyLength': ('24 mm', 2.4, True),
        'tool_number': ('3', 3, True), 'tool_description': ("'3 FLUTE 1/4\" FLAT END MILL'", '', True)}
ROUGH = {'tool_spindleSpeed': ('18000 rpm', 18000.0, True), 'tool_feedCutting': ('62.in/min', 1574.8, True),
         'optimalLoad': ('1 mm', 0.1, True), 'maximumStepdown': ('6 mm', 0.6, True),
         'doMultipleDepths': ('true', True, True),
         'tool_feedRamp': ('tool_feedPlunge', 250.0, True), 'tool_rampSpindleSpeed': ('18000 rpm', 18000.0, True),
         'rampAngle': ('2deg', 2.0, True), 'rampType': ("'helix'", 'helix', True),
         'helicalRampDiameter': ('15 mm', 1.5, True), 'minimumRampDiameter': ('12 mm', 1.2, True),
         'useStockToLeave': ('true', True, True), 'stockToLeave': ('0.25 mm', 0.025, True),
         'verticalStockToLeave': ('0 mm', 0.0, True)}
FINISH = {'tool_spindleSpeed': ('18000 rpm', 18000.0, True), 'tool_feedCutting': ('1500 mm/min', 1500.0, True),
          'stepover': ('tool_diameter * 0.5', 0.0, False), 'maximumStepdown': ('6 mm', 0.6, True),
          'useStockToLeave': ('true', True, True), 'stockToLeave': ('-0.02 mm', -0.002, True),
          'verticalStockToLeave': ('0 mm', 0.0, True)}
SINGLE = dict(ROUGH, doMultipleDepths=('false', False, True), maximumStepdown=('6 mm', 0.6, False))


def payload(strategy, rows, name, op_id):
    p = cam_mapping.build_payload(strategy, rows, TOOL, op_name=name, material='Aluminium (wrought)')
    p.update(setup='Setup1', id=op_id, preset=None)
    return p


OPS = [payload('adaptive', ROUGH, 'Rough', 'Setup1␟Rough␟#1'),
       payload('contour2d', FINISH, 'Finish', 'Setup1␟Finish␟#2'),
       payload('contour2d', FINISH, 'Finish', 'Setup1␟Finish␟#3'),
       payload('adaptive2d', SINGLE, 'Pocket one depth', 'Setup1␟Pocket one depth␟#4')]

BORE_TOOL = dict(TOOL, tool_numberOfFlutes=('3', 3, True))
BORE = {'tool_spindleSpeed': ('18000', 18000.0, True), 'tool_feedCutting': ('900mmpm', 900.0, True),
        'tool_feedRamp': ('tool_feedPlunge', 250.0, True), 'auto_holeTopDiameter': ('12.', 12.0, False),
        'useAngle': ('true', True, True), 'plungeAngle': ('2deg', 2.0, True),
        'doFinishingPasses': ('true', True, True), 'finishingStepover': ('0.15mm', 0.015, True),
        'threadPitch': ('1.6', 0.16, False),
        'useStockToLeave': ('false', False, True), 'stockToLeave': ('0.1mm', 0.0, False)}
BORE_OPS = [dict(cam_mapping.build_payload('bore', BORE, BORE_TOOL, op_name='Bore angle', material='Aluminium (wrought)'),
                 setup='Setup1', id='b#1', preset=None),
            dict(cam_mapping.build_payload('bore', dict(BORE, useAngle=('false', False, True)), BORE_TOOL,
                                           op_name='Bore pitch', material='Aluminium (wrought)'), setup='Setup1', id='b#2', preset=None)]

STUB = """
window.__calls = []; window.__clip = null;
window.adsk = { fusionSendData: (action, json) => {
  const OPS = %s, data = json ? JSON.parse(json) : {};
  window.__calls.push([action, data]);
  if (action === 'getLimits') return JSON.stringify(window.__limits || {});
  if (action === 'saveLimits') { window.__limits = data.items; return JSON.stringify({ ok: true }); }
  if (action === 'readOps') return JSON.stringify({ ok: true, ops: OPS });
  if (action === 'apply') return JSON.stringify({ ok: true, applied: data.items.length, failed: 0, generating: true, canRevert: true,
    results: data.items.map(it => ({ id: it.id, ok: true, written: [
      { name: 'tool_spindleSpeed', old: '18000 rpm', new: Math.floor(it.n) + ' rpm', oldValue: 18000, unit: 'rpm' },
      { name: 'tool_feedCutting', old: '62.in/min', new: Math.floor(it.vf) + ' mm/min', oldValue: 1574.8, unit: 'mm/min' }] })) });
  if (action === 'revert') return JSON.stringify({ ok: false, reverted: 1, failed: 1, generating: true, reason: '1 of 2 operations did not go back completely.',
    results: [{ id: 'a', operation: 'Rough', ok: true, problems: [], written: [{ name: 'tool_spindleSpeed', old: '24000 rpm', new: '18000 rpm' }] },
              { id: 'b', operation: 'Finish', ok: false, written: [], problems: ['stockToLeave should be back at "-0.02 mm" but reads "0 mm"'] }] });
  return JSON.stringify({ ok: true });
}};
""" % json.dumps(OPS)

FAILS = []


def check(what, ok, detail=''):
    print(('ok    ' if ok else 'FAIL  ') + what + (f'   [{detail}]' if detail and not ok else ''))
    if not ok:
        FAILS.append(what)


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={'width': 420, 'height': 1500})
        errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        page.on('console', lambda m: m.type == 'error' and errs.append(m.text))
        page.add_init_script(STUB)
        page.goto((ROOT / 'web' / 'panel.html').as_uri())
        page.wait_for_timeout(1500)
        box = lambda: page.inner_text('#applybox') if page.is_visible('#applybox') else ''
        calls = lambda action: [d for a, d in page.evaluate('window.__calls') if a == action]

        # --- tool caps: bending stress (blank = 300 MPa), rough deflection as a share of the stock left,
        #     and 1% of the diameter only when a pass has neither a typed limit nor stock
        check('stress and stock placeholders', page.get_attribute('#stressMax', 'placeholder') == '300'
              and page.get_attribute('#deflStockPct', 'placeholder') == '50' and page.get_attribute('#deflMax', 'placeholder') == 'none',
              [page.get_attribute('#' + i, 'placeholder') for i in ('stressMax', 'deflStockPct', 'deflMax')])
        caps = page.evaluate("""(() => {
          const base = Object.assign(readLimits(), { Fmax: 100000, deflMax: undefined, stressMax: undefined, deflStockPct: undefined });
          const rough = Object.assign({}, ops[0], { operation: 'Rough caps', kind: 'adaptive', id: 'caps-r', stock: { radial: 0.2, axial: 0.2 }, stockOn: true });
          const D = rough.tool.D, so = stickoutFor(rough).so, d = 0.8 * D;
          const run = (p, L) => { const o = effLimits(p, Object.assign({}, base, L)); return { F: o.Fmax, defl: !!o.deflBinds, stress: !!o.stressBinds, src: o.deflSrc || null,
            d: deflection(o.Fmax, D, so), s: 32 * o.Fmax * so / (Math.PI * d * d * d), name: limitName('force', o) }; };
          return { fin: isFinish(rough), D,
            stress: run(rough, { deflStockPct: 0, deflMax: 10 }),
            stress150: run(rough, { deflStockPct: 0, deflMax: 10, stressMax: 150 }),
            stock: run(rough, { stressMax: 0 }),
            stock25: run(rough, { stressMax: 0, deflStockPct: 25 }),
            typed: run(rough, { stressMax: 0, deflMax: 0.03 }),
            noStock: run(Object.assign({}, rough, { stock: { radial: 0, axial: 0 } }), { stressMax: 0 }),
            stockOff: run(Object.assign({}, rough, { stockOn: false }), { stressMax: 0 }),
            lowForce: effLimits(rough, Object.assign({}, base, { Fmax: 1 })) };
        })()""")
        near = lambda x, y: abs(x - y) < 1e-6 * max(1.0, abs(y))
        check('the synthetic op is a roughing pass', caps['fin'] is False, caps['fin'])
        check('blank stress limit is 300 MPa at the holder', caps['stress']['stress'] and not caps['stress']['defl'] and near(caps['stress']['s'], 300)
              and caps['stress']['name'] == 'tool bending stress', caps['stress'])
        check('a typed stress limit is used', near(caps['stress150']['s'], 150) and near(caps['stress150']['F'] * 2, caps['stress']['F']), caps['stress150'])
        check('rough deflection is half the radial stock left', caps['stock']['defl'] and caps['stock']['src'] == 'stock' and near(caps['stock']['d'], 0.1)
              and 'stock' in caps['stock']['name'], caps['stock'])
        check('a typed share of stock is used', near(caps['stock25']['d'], 0.05), caps['stock25'])
        check('a typed deflection under the stock share wins', caps['typed']['src'] == 'max' and near(caps['typed']['d'], 0.03), caps['typed'])
        check('no stock to leave falls back to 1% of D', caps['noStock']['src'] == 'auto' and near(caps['noStock']['d'], 0.01 * caps['D']), caps['noStock'])
        check('stock to leave switched off counts as none', caps['stockOff']['src'] == 'auto', caps['stockOff'])
        check('a lower force limit leaves the caps out of the name', caps['lowForce']['Fmax'] == 1 and not caps['lowForce'].get('deflBinds')
              and not caps['lowForce'].get('stressBinds'), caps['lowForce'])

        # --- machine presets: fill the machine fields only, are saved, and show when edited
        page.evaluate("document.getElementById('more').open = true")
        page.fill('#hexMax', '0.07')
        page.press('#hexMax', 'Tab')
        page.fill('#Fmax', '77')
        page.press('#Fmax', 'Tab')
        page.select_option('#msel', 'PrintNC')
        page.select_option('#msel', '')
        page.wait_for_timeout(400)
        check('Custom puts back the limits from before the machine', page.input_value('#Fmax') == '77' and page.input_value('#stiffness') == '', page.input_value('#Fmax'))
        page.select_option('#msel', 'Milo')
        page.wait_for_timeout(600)
        got = {k: page.input_value('#' + k) for k in ('pmax', 'tmax', 'stiffness', 'tir', 'Fmax', 'hexMax')}
        check('machine preset fills its fields and leaves the chip limit',
              got == {'pmax': '1.5', 'tmax': '0.6', 'stiffness': '2', 'tir': '0.01', 'Fmax': '40', 'hexMax': '0.07'} and page.is_checked('#usePow'), got)
        check('machine choice is saved with the working limits',
              (page.evaluate('window.__limits') or {}).get('__working', {}).get('machine') == 'Milo')
        page.click('#stiffOpen')
        page.fill('#stiffKg', '5')
        page.fill('#stiffMm', '0.02')
        page.click('#stiffUse')
        page.wait_for_timeout(600)
        check('push test fills the stiffness (5 kg over 0.02 mm = 2.45 N/um)', page.input_value('#stiffness') == '2.45', page.input_value('#stiffness'))
        check('an edited machine shows as modified', page.eval_on_selector('#msel', 'e => e.selectedOptions[0].textContent') == 'Milo (modified)')
        tiny = page.evaluate("runoutHint(Object.assign({}, ops[0], { tool: Object.assign({}, ops[0].tool, { D: 2 }) }), Object.assign(readLimits(), { tir: 0.01, hexMax: NaN }))")
        check('runout that crowds a small tool is named, with the preset it came from', 'Milo preset' in tiny and 'Measure it' in tiny, tiny)
        check('... and not for the same runout on this tool', page.evaluate("runoutHint(ops[0], readLimits())") == '')
        page.select_option('#msel', '')
        page.evaluate("writeLimits({}); document.getElementById('more').open = false; saveWorking(); invalidate()")
        page.wait_for_timeout(1500)

        # --- card: flute mismatch chip (library 1, description says 3)
        check('card shows the flute mismatch chip', page.is_visible('#flchip'), page.inner_text('#opmeta'))

        # --- one op, rough: the helix model's verdict, linked ramp feed named, helix box ticked
        page.fill('#Fmax', '100')
        page.press('#Fmax', 'Tab')
        page.wait_for_timeout(1200)
        v = page.inner_text('#verdict')
        print('--- verdict (Rough)\n' + v)
        check('verdict flags the trench round a post', 'trench its own width' in v and '8.65' in v, v)
        check('verdict moves the helix under the tool', 'Ø 15 → Ø 6.03 mm' in v and 'no post' in v, v)
        check('verdict shows the end-tooth chip and the side force', 'End teeth' in v and 'not held to a minimum' in v and 'Side force' in v, v)
        check('verdict slows the ramp spindle to the max ramp speed', 'Ramp spindle' in v and '244 m/min' in v, v)
        rp = page.evaluate('(() => { const r = results[opKey(ops[idx])].ramp; return { n: r.n, vf: r.vf, angle: r.angle, end: r.endChip, chip: r.chip, peak: r.edge.peak, dia: r.dia }; })()')
        check('ramp: 1.5 deg at the min ramp chip, rpm at the 244 m/min cap, load within 75 % of the force limit',
              rp['angle'] == 1.5 and 0.65 * 0.0508 <= rp['chip'] < 0.65 * 0.0508 + 1e-3 and abs(rp['n'] - 12231) <= 1 and rp['peak'] <= 100 * 0.75 + 0.05, rp)
        ac = page.evaluate("""(() => { const p = ops[idx], L = readLimits(), b = results[opKey(p)].opt.best, a = (x, q) => (rampCut(q || p, Object.assign({}, L, x), b) || {}).angle;
            const q = JSON.parse(JSON.stringify(p)); q.rampSrc.angle = null;
            return [a({ rampMax: 1 }), a({ rampMax: 5 }), a({}, q)]; })()""")
        check('ramp angle: a lower Max ramp angle wins, a higher one changes nothing, an angle Fusion holds stays', ac == [1, 1.5, 2], ac)
        hm = page.evaluate("""(() => { const p = ops[idx], L = Object.assign({}, readLimits(), { hmMin: 0.03 }), r = rampCut(p, L, results[opKey(p)].opt.best); return r.skip || r.edge.hm; })()""")
        check('ramp: the average chip clears Min chip thickness', isinstance(hm, float) and hm >= 0.03 * 0.999, hm)
        # an op with no ramp spindle speed to write: the feed must keep the min ramp chip at the cutting rpm
        nr = page.evaluate("""(() => { const p = JSON.parse(JSON.stringify(ops[idx])); p.rampSrc.n = null;
            const L = readLimits(), b = results[opKey(ops[idx])].opt.best, r = rampCut(p, L, b);
            return r.skip ? { skip: r.skip } : { n: r.n, bn: b.n, chip: RampPlan.rampFz(r.vf, b.n, toolOf(p, L).z), noRpm: r.noRpm }; })()""")
        check('no ramp rpm parameter: the ramp is fed for the cutting rpm, or refused', 'skip' in nr or (nr['n'] == nr['bn'] and nr['chip'] >= 0.65 * 0.0508 - 1e-9 and nr['noRpm'] == 244), nr)
        # a refused ramp keeps its chip when the spindle speed changes
        held = page.evaluate("""(() => { const p = ops[idx], b = { n: p.op.n * 1.5 };
            const q = JSON.parse(JSON.stringify(p)); q.rampSrc.n = null;
            return { own: heldRamp(p, b), scaled: heldRamp(q, b), vf: p.ramp.vf, n: p.ramp.n }; })()""")
        check('a ramp left alone holds its rpm, or scales its feed with the new rpm',
              held['own'] == {'rampN': held['n']} and abs(held['scaled'].get('rampVf', 0) - held['vf'] * 1.5) < 1e-6, held)
        # force-bound: the helix stays inside 75 % of the force limit, going narrower if it must
        page.fill('#Fmax', '15')
        page.press('#Fmax', 'Tab')
        page.wait_for_timeout(1200)
        fb = page.evaluate('(() => { const r = results[opKey(ops[idx])].ramp || {}; return { skip: r.skip, peak: r.edge && r.edge.peak, dia: r.dia, narrowed: !!r.narrowed, end: r.endChip }; })()')
        print('--- Fmax 15 ramp', fb)
        check('Fmax 15: a narrower helix carries the ramp inside 75 % of the force limit',
              not fb['skip'] and fb['peak'] <= 11.3 and fb['narrowed'] and fb['dia'] < 6.0, fb)
        page.fill('#Fmax', '100')
        page.press('#Fmax', 'Tab')
        page.wait_for_timeout(1200)
        page.click('#apply')
        t = box()
        print('--- confirm (Rough)\n' + t)
        check('confirm names the linked ramp feed', 'Ramp feed is linked to tool_feedPlunge and will become a fixed number' in t, t)
        check('helix box is offered, ticked', page.is_visible('#helixChk') and page.is_checked('#helixChk'))
        check('confirm names the new diameters', '15 → 6.03' in t and '12 → 3.18' in t, t)
        page.wait_for_timeout(4500)
        check('a confirm with content does not time out', page.inner_text('#apply').startswith('Confirm'))
        page.uncheck('#helixChk')
        t = box()
        print('--- confirm, helix unticked\n' + t)
        check('unticked: the helix stays and says so', 'Ramp helix stays Ø 15 mm' in t, t)
        page.check('#helixChk')
        page.click('#apply')
        page.wait_for_timeout(600)
        item = calls('apply')[-1]['items'][0]
        check('apply item carries the helix diameters, a ramp feed and the ramp rpm',
              item.get('rampDia') == 6.03 and item.get('rampMinDia') == 3.18 and item.get('rampVf', 0) > 0 and abs(item.get('rampN', 0) - 12231) <= 1, item)
        check('apply item id is the unique id', item['id'] == 'Setup1␟Rough␟#1', item['id'])
        t = box()
        print('--- report\n' + t)
        check('report lists parameter, old -> new', 'Spindle speed: 18000 rpm →' in t and 'Cutting feed: 62.in/min (= 1574.8 mm/min) →' in t, t)
        page.evaluate("navigator.clipboard.writeText = t => { window.__clip = t; return Promise.resolve(); }")
        page.click('#applybox [data-act=copy]')
        page.wait_for_timeout(200)
        clip = page.evaluate('window.__clip') or ''
        print('--- copied\n' + clip)
        check('copy report is a table with tool and binding limit',
              'Operation' in clip and 'Limited by' in clip and 'T3 3 FLUTE' in clip and '18000 rpm -> ' in clip, clip)
        page.evaluate("navigator.clipboard.writeText = () => Promise.reject(new Error('denied')); document.execCommand = () => false")
        page.click('#applybox [data-act=copy]')
        page.wait_for_timeout(200)
        check('clipboard refused: the text is shown to copy by hand',
              page.is_visible('#reportText') and 'Operation' in page.input_value('#reportText'))

        # --- revert: per-parameter problems are shown
        page.click('#revert')
        page.wait_for_timeout(600)
        t = box() + ' | ' + page.inner_text('#msg')
        print('--- revert\n' + t)
        check('revert reports the parameter that did not go back', 'stockToLeave should be back at' in t, t)

        # --- bulk: both ops named "Finish" are there; negative stock warned; keep skips it
        page.click('#tabAll')
        page.wait_for_timeout(2500)
        names = page.eval_on_selector_all('#btbody td.name', 'els => els.map(e => e.textContent)')
        check('both same-named operations are listed', names.count('Finish') == 2, names)
        check('bulk rows show the flute chip', page.locator('#btbody td.flchip').count() >= 1)
        page.click('#apply')
        t = box()
        print('--- confirm (bulk)\n' + t)
        check('confirm warns about the negative stock to leave', 'Stock to leave is radial -0.02' in t and 'negative' in t, t)
        keeps = page.locator('#applybox input[data-keep]')
        check('one keep box per finish op', keeps.count() == 2, keeps.count())
        keeps.nth(0).check()
        page.click('#apply')
        page.wait_for_timeout(600)
        items = {i['id']: i for i in calls('apply')[-1]['items']}
        check('keep stock to leave is sent for the ticked op only',
              items.get('Setup1␟Finish␟#2', {}).get('keepStock') is True and 'keepStock' not in items.get('Setup1␟Finish␟#3', {}), items)
        check('finish ops carry no helix diameters', not any('rampDia' in i for k, i in items.items() if 'Finish' in k), items)

        # --- single depth: message, and the typed depth is remembered and never written
        page.click('#tabOne')
        for _ in range(8):
            if page.inner_text('#opname') == 'Pocket one depth':
                break
            page.click('#next')
            page.wait_for_timeout(700)
        t = page.inner_text('#verdict')
        check('single-depth message', t.strip() == 'Single-depth operation: enter the cut depth under Current.', t)
        page.fill('#c_ap', '4')
        page.press('#c_ap', 'Tab')                 # blur fires the change
        page.wait_for_timeout(1500)
        check('a typed depth gives a result', page.inner_text('#o_vf').strip() not in ('', '–'), page.inner_text('#verdict'))
        saved = (page.evaluate('window.__limits') or {}).get('__working', {}).get('helix', {})
        check('the depth is stored in the overrides', saved.get('geom:Setup1␟Pocket one depth␟#4', {}).get('ap') == 4, saved)
        page.click('#apply')
        print('--- confirm (single depth)\n' + box(), '| button:', page.inner_text('#apply'))
        if page.inner_text('#apply').startswith('Confirm'):
            page.click('#apply')
        page.wait_for_timeout(600)
        last = calls('apply')[-1]['items']
        check('the typed depth is not written as a stepdown', len(last) == 1 and last[0]['id'].endswith('#4') and 'ap' not in last[0], last)

        print('ERRORS:', errs)
        check('no JavaScript errors', not errs, errs)
        browser.close()
        bore_checks(pw)
    print(f'\n{len(FAILS)} failed' if FAILS else '\nall checks passed')
    return 1 if FAILS else 0


def bore_checks(pw):
    """Bores: always roughing, the helix angle written only when Use Ramp Angle is on, no geometry written."""
    import math
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={'width': 420, 'height': 1500})
    errs = []
    page.on('pageerror', lambda e: errs.append(str(e)))
    page.on('console', lambda m: m.type == 'error' and errs.append(m.text))
    page.add_init_script(STUB.replace(json.dumps(OPS), json.dumps(BORE_OPS)))
    page.goto((ROOT / 'web' / 'panel.html').as_uri())
    page.wait_for_timeout(1500)
    calls = lambda action: [d for a, d in page.evaluate('window.__calls') if a == action]
    check('bore: no pass picker', not page.is_visible('#passrow'))
    check('bore: keep boxes are off', page.is_disabled('#keepAe') and page.is_disabled('#keepAp'))
    page.evaluate("document.getElementById('more').open = true")
    page.wait_for_timeout(800)
    v = page.inner_text('#verdict')
    check('bore: a gentle bore fits a 30 N force limit', 'Lightest cut' in v and 'No bore feed fits' not in v, v)
    page.fill('#Fmax', '100')
    page.press('#Fmax', 'Tab')
    page.wait_for_timeout(1500)
    v = page.inner_text('#verdict')
    print('--- bore verdict\n' + v)
    check('bore: spindle at the max ramp speed, end-tooth chip shown', '244 m/min' in v and 'End teeth' in v, v)
    check('bore: optimized with a result', page.inner_text('#o_vf').strip() not in ('', '–'), v)
    page.click('#apply')
    if page.inner_text('#apply').startswith('Confirm'):
        page.click('#apply')
    page.wait_for_timeout(600)
    it = calls('apply')[-1]['items'][0]
    angle = it.get('boreAngle', 0)
    real = math.degrees(math.atan(11.7 / (math.pi * 5.35) * math.tan(math.radians(angle))))   # Fusion's angle -> the helix's own
    check('bore: the helix is 1.5 deg, written as Fusion\'s angle', abs(real - 1.5) < 0.01 and f'2.0° → {angle:.1f}°' in v, (angle, real, v))
    check('bore: Apply writes rpm, feed and the angle, no geometry or pass change',
          it['id'] == 'b#1' and it['pass'] == 'rough' and not any(k in it for k in ('ae', 'ap', 'rampVf', 'rampAngle')), it)
    pitch = (12 - 0.3) * math.tan(math.radians(angle))   # measured in Fusion: rough bored dia x tan(angle); 0.15 stays for finishing
    check('bore: the stepdown cell is the helix pitch', abs(float(page.inner_text('#o_ap')) - pitch) < 0.002 * pitch + 1e-3,
          (page.inner_text('#o_ap'), pitch))
    solid = it['vf']
    chip = solid / (it['n'] * 3)
    check('bore: from solid the feed is the slowest that keeps the min ramp chip', 0.65 * 0.0508 <= chip < 0.65 * 0.0508 + 1e-3, chip)
    page.fill('#holein', '14')
    page.press('#holein', 'Tab')
    page.wait_for_timeout(1500)
    v = page.inner_text('#verdict')
    check('bore: a helix wider than the tool is refused for the post it leaves', 'Ø 7.35 mm helix leaves' in v and 'post' in v, v)
    page.click('#next')
    page.wait_for_timeout(1200)
    v = page.inner_text('#verdict')
    check('bore: Use Ramp Angle off runs on the pitch', 'Use Ramp Angle is off' in v and '1.60 mm pitch' in v
          and abs(float(page.inner_text('#o_ap')) - 1.6) < 0.01 and '°' not in v.split('BORE')[1].split('\n')[1], (v, page.inner_text('#o_ap')))
    page.click('#apply')
    if page.inner_text('#apply').startswith('Confirm'):
        page.click('#apply')
    page.wait_for_timeout(600)
    it = calls('apply')[-1]['items'][0]
    check('bore: no angle written when Use Ramp Angle is off', it['id'] == 'b#2' and 'boreAngle' not in it, it)
    page.click('#tabAll')
    page.wait_for_timeout(2000)
    check('bore: bulk rows say Bore, no pass select', page.locator('#btbody select').count() == 0
          and page.eval_on_selector_all('#btbody td', 'els => els.filter(e => e.textContent === "Bore").length') == 2)
    # The geometry Fusion 2707 posted for a 12 mm hole, 4 mm tool, 0.15 finishing: r 3.85, 0.4086 mm/turn at 2 deg, 1.0236 at 5 deg;
    # with 2 passes 1 mm apart the first helix is r 2.85.
    fus = page.evaluate('''(() => { const q = (b) => boreGeom({ tool: { D: 4 }, bore: Object.assign({ hole: 12, finishing: true, finishStepover: 0.15 }, b) });
      const a = q({ angle: 2 }), c = q({ angle: 5 }), m = q({ pitch: 1, multiPass: true, passes: 2, passStepover: 1 });
      return [a.dia, RampPlan.pitch(a.dia, a.angle), RampPlan.pitch(c.dia, c.angle), a.toNominal(a.angle), m.dia, RampPlan.pitch(m.dia, m.angle)]; })()''')
    want = [7.7, 0.4086, 1.0236, 2.0, 5.7, 1.0]
    check('bore: geometry matches what Fusion posted', all(abs(x - y) < 6e-4 for x, y in zip(fus, want)), fus)
    plan = page.evaluate('''(() => { const q = (hole, b) => { const gm = boreGeom({ kind: "bore", tool: { D: 6.35 }, bore: Object.assign({ hole, finishing: false, finishSrc: { flag: "doFinishingPasses", stepover: "finishingStepover" } }, b) }); return [gm.planFin, gm.dia]; };
      return [q(10), q(6.6), q(10, { finishing: true, finishStepover: 0.15 }), q(10, { finishSrc: null })].flat(); })()''')
    want = [0.2, 3.25, 0, 0.25, 0, 3.35, 0, 3.65]   # planned; too tight to leave stock; has its own; can't be written
    check('bore: a finishing pass is planned only where it is off, writable and fits', all(abs(x - y) < 1e-6 for x, y in zip(plan, want)), plan)
    check('bore: no JavaScript errors', not errs, errs)
    browser.close()


if __name__ == '__main__':
    os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    sys.exit(main())
