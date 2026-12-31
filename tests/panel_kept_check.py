"""Kept values (and the free comparison), real depth, force calibration and ramp at cutting speed,
in web/panel.html headless against a fake bridge. Run like panel_safety_check.py, whose fixtures it
uses; needs Playwright, so pytest doesn't collect it:

    python tests/panel_kept_check.py
"""
import os
import sys

from panel_safety_check import ERRS, FAILS, P, Panel, RAMP, check, cut, mm, rough, stock, tool, working

LIM = dict(Fmax=100, slopeMax=50)


def adaptive(name='Rough', i=1, ae=0.977, ap=2.67):
    return P('adaptive', rough(ae, ap), name, i)


def freed(pg):
    pg.idle()
    pg.wait_for_function('readable().every(p => results[opKey(p)] && results[opKey(p)].free !== undefined)')


def kept_and_free():
    pg = Panel([adaptive()], working(**LIM))
    pg.check('#keepAe')
    pg.check('#keepAp')
    freed(pg)
    v = pg.inner_text('#verdict')
    check('kept stepover and stepdown: the free cut is shown', 'Kept stepover 0.977 mm, stepdown 2.67 mm:' in v and 'Free: ' in v, v)
    fr = pg.evaluate('results[opKey(ops[0])].free')
    check('... wider, never deeper than the current stepdown', fr['best']['ae'] > 2 and fr['best']['ap'] <= 2.67 + 1e-9, fr['best'])
    check('... and which values were kept', 'Stepover and stepdown kept.' in v, v)
    it = pg.apply()[0]
    check('... kept values are not in the apply payload', 'ae' not in it and 'ap' not in it, it)

    pg.enter('realap', '2')
    freed(pg)
    v = pg.inner_text('#verdict')
    b = pg.best()
    check('real depth is the ap of the maths', b['ap'] == 2 and pg.evaluate('results[opKey(ops[0])].cur.ap') == 2 and pg.input_value('#c_ap') == '2', b)
    check('... only the stepover is freed', 'Kept stepover 0.977 mm:' in v and ' mm deep' not in v, v)
    it = pg.apply()[0]
    check('... and it is never written', 'ae' not in it and 'ap' not in it, it)
    pg.uncheck('#keepAp')
    pg.uncheck('#keepAe')
    freed(pg)
    it = pg.apply()[0]
    check('... even with Keep unticked', pg.best()['ap'] == 2 and 'ae' in it and 'ap' not in it, it)
    pg.click('#savePreset')
    pg.wait_for_timeout(300)
    check('... nor saved in a preset', 'ap' not in pg.calls('savePreset')[-1]['values'], pg.calls('savePreset')[-1])
    pg.enter('realap', '9')
    check('a real depth over the stepdown is refused', pg.input_value('#realap') == '2' and 'Real depth' in pg.inner_text('#msg'), pg.inner_text('#msg'))
    pg.enter('realap', '')
    check('blank is the stepdown again', pg.input_value('#c_ap') == '2.67', pg.input_value('#c_ap'))
    pg.close()

    ops = [adaptive('Small', 1, 1.4), adaptive('Copied', 2)]
    pg = Panel(ops, working(**LIM))
    pg.click('#tabAll')
    freed(pg)
    rows = pg.locator('#btbody tr').all_inner_texts()
    gaps = pg.evaluate('ops.map(p => { const f = results[opKey(p)].free; return f ? f.best.Q / f.kept.Q - 1 : 0; })')
    check('bulk shows the gap, biggest first', gaps[1] > gaps[0] > 0 and 'Copied' in rows[0] and f'+{gaps[1] * 100:,.0f}% if free' in rows[0], (gaps, rows))
    pg.close()


def typed_wider_than_the_tool():
    pg = Panel([adaptive()], working(**LIM))
    pg.check('#keepAe')
    pg.enter('c_ae', '20')
    it = pg.apply()[0]
    check('a stepover typed wider than the tool is written as the tool diameter', abs(it['ae'] - mm_D(pg)) < 1e-9, it)
    pg.close()


def mm_D(pg):
    return pg.evaluate('ops[0].tool.D')


SNAP = """(() => { const p = ops[0], R = results[opKey(p)], c = x => x && [x.n, x.vf, x.ae, x.ap, x.peak, x.Pc, x.defl, x.forces && x.forces[900]];
  return JSON.stringify([c(R.cur), c(R.opt.best), R.ramp && [R.ramp.n, R.ramp.vf, R.ramp.edge.peak]]); })()"""


def calibration():
    ops = [P('adaptive', dict(rough(2, 6), **RAMP), 'Rough', 1)]
    pg = Panel(ops, working(**LIM))
    one = pg.evaluate(SNAP)
    cur, best = pg.evaluate('results[opKey(ops[0])].cur.peak'), pg.best()
    pg.enter('kcal', '1')
    check('kcal 1 gives the same numbers as blank', pg.evaluate(SNAP) == one)
    pg.enter('kcal', '1.5')
    up = pg.evaluate('results[opKey(ops[0])].cur.peak')
    b = pg.best()
    check('kcal 1.5 raises the force of the same cut by 1.5', abs(up / cur - 1.5) < 1e-9, (cur, up))
    check('... and lowers the optimized removal', b['vf'] * b['ae'] * b['ap'] < best['vf'] * best['ae'] * best['ap'] * 0.99, (best, b))
    check('... and says so under Assumed', 'Force ×1.5 (calibration)' in pg.inner_text('#verdict').split('ASSUMED')[-1], pg.inner_text('#verdict'))
    pg.enter('kcal', '9')
    check('kcal out of 0.3 to 5 is refused', pg.input_value('#kcal') == '1.5' and '0.3 to 5' in pg.inner_text('#msg'), pg.inner_text('#msg'))
    check('kcal is stored with the limits', pg.stored()['__working']['limits']['kcal'] == 1.5)
    pg.close()


def assumed_stickout():
    t = tool()
    del t['tool_bodyLength']
    ask = 'Deflection limits this and the stickout is assumed: enter the real stickout'
    pg = Panel([P('adaptive', rough(), 'Rough', 1, t)], working(Fmax=500, slopeMax=50, deflMax=0.005))
    check('deflection binding on an assumed stickout asks for it', ask in pg.inner_text('#verdict').split('ASSUMED')[0], pg.inner_text('#verdict'))
    pg.enter('so', '25')
    check('... and stops once it is typed', ask not in pg.inner_text('#verdict'))
    pg.close()


def ramp_at_cutting_speed():
    bore = cut(auto_holeTopDiameter=('10 mm', 10.0, True), plungeAngle=('2 deg', 2.0, True), useAngle=('true', True, True), **stock(0.0))
    ops = [P('adaptive', dict(rough(2, 6), **RAMP), 'Rough', 1), P('bore', bore, 'Bore', 2)]
    weld = 'Welded ramps happened at 24,000 rpm'
    pg = Panel(ops, working(**LIM))
    n = pg.best()['n']
    off = pg.evaluate('results[opKey(ops[0])].ramp')
    check('ramp switch off: the ramp speed is capped and nothing is said', off['n'] < n and weld not in pg.inner_text('#verdict'), (off['n'], n))
    pg.evaluate("document.getElementById('more').open = true")
    pg.check('#rampAtCut')
    pg.idle()
    on = pg.evaluate('results[opKey(ops[0])].ramp')
    check('ramp switch on: the ramp runs at the cutting speed, same chip', on['n'] == n and abs(on['chip'] - off['chip']) < 1e-4, (on['n'], n, on['chip'], off['chip']))
    check('... with the welded-ramp note', weld in pg.inner_text('#verdict'), pg.inner_text('#verdict'))
    check('... and Apply writes it', pg.apply()[0]['rampN'] == n)
    check('the switch is stored with the limits', pg.stored()['__working']['limits']['rampAtCut'] is True)
    pg.click('#next')
    pg.idle()
    check('a bore runs at the cutting speed too', pg.best()['n'] == 24000 and weld in pg.inner_text('#verdict'), (pg.best(), pg.inner_text('#verdict')))
    pg.uncheck('#rampAtCut')
    pg.idle()
    check('... and at the ramp speed with it off', pg.best()['n'] < 13000 and weld not in pg.inner_text('#verdict'), pg.best())
    pg.close()
    # A max feed the ramp's chip can't be kept under at full speed: today's lower speed, and why.
    pg = Panel(ops[:1], working(vfmax=1500, rampAtCut=True, **LIM))
    r = pg.evaluate('results[opKey(ops[0])].ramp')
    v = pg.inner_text('#verdict')
    check('a rule fails at cutting speed: the lower speed stays, with the reason', r['n'] < 13000 and 'Not at cutting speed: the feed rate limit.' in v and weld not in v, (r.get('n'), r.get('skip'), v))
    pg.close()


def main():
    from playwright.sync_api import sync_playwright
    parts = [kept_and_free, typed_wider_than_the_tool, calibration, assumed_stickout, ramp_at_cutting_speed]
    with sync_playwright() as pw:
        Panel.browser = pw.chromium.launch()
        for part in parts:
            part()
        Panel.browser.close()
    check('no JavaScript errors', not ERRS, ERRS)
    print(f'\n{len(FAILS)} failed' if FAILS else '\nall checks passed')
    return 1 if FAILS else 0


if __name__ == '__main__':
    os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    sys.exit(main())
