"""Feeds for a CamCraft job from djr_cutoptimizer.

  python camcraft_feeds.py JOB.cc                    show current and proposed values
  python camcraft_feeds.py JOB.cc --apply            write them to JOB.djr.cc (the job itself is not changed)
  python camcraft_feeds.py JOB.cc --apply --in-place write them to JOB.cc
  --only TEXT      only operations whose name contains TEXT (repeatable)
  --ae "NAME=0.02" radial cut in mm of a contour whose name contains NAME (repeatable); makes it a finish pass
  --ui             talk to the open CamCraft window instead of a file (each write asks for a click there)
  --no-ramp-rpm    work out the ramp at the cutting speed (automatic for a CamCraft without a ramp spindle speed)
  --thread         also write the thread mill values (this tool's own model, not the calculator's)
  --experimental-caps  also apply the tool bending stress cap and the rough deflection cap from the stock to leave

Runs web/optimizer.js and web/ramp.js of the installed djr_cutoptimizer, unchanged, with the limits
saved by its panel. A value it does not cover is kept and marked "NOT from the optimizer".
"""
import argparse, json, math, os, re, shutil, subprocess, sys

HOME = os.path.expanduser('~')
WEB = os.environ.get('DJR_WEB') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
LIMITS = os.path.join(os.environ.get('APPDATA', ''), 'djr_cutoptimizer', 'limit_profiles.json')
CLI_NOTE = os.path.join(os.environ.get('APPDATA', ''), 'djr_cutoptimizer', 'camcraft_cli.txt')   # written by the panel when it asks where CamCraft is


def find_cli():
    """camcraft-cli: CAMCRAFT_CLI, the one the panel was shown, the owner's build, then PATH. None when there is none."""
    noted = open(CLI_NOTE, encoding='utf-8').read().strip() if os.path.isfile(CLI_NOTE) else None
    for c in (os.environ.get('CAMCRAFT_CLI'), noted, os.path.join(HOME, 'Camcraft-bin', 'camcraft-lemontart-next', 'camcraft-cli.exe'), shutil.which('camcraft-cli')):
        if c and os.path.isfile(c): return c


# CamCraft material -> the row of the calculator's material table (panel.html)
MATERIALS = {'aluminium_6061': dict(kc1=480, mc=0.25, hexD=0.008, hmMin=0.005, rampVc=244),
             'aluminium_7075': dict(kc1=480, mc=0.25, hexD=0.008, hmMin=0.005, rampVc=244)}
NOT = 'NOT from the optimizer'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class Cam:
    """One CamCraft session over its MCP stdio server."""
    def __init__(self, ui):
        cli = find_cli()
        if not cli: raise SystemExit('camcraft-cli was not found. It is in the CamCraft folder; set CAMCRAFT_CLI to its path.')
        self.p = subprocess.Popen([cli, '--ui', 'mcp'] if ui else [cli, 'mcp', '--allow-post-save'], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.id = 0
        self.rpc('initialize', {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 'djr_camcraft', 'version': '1'}})
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def send(self, d):
        self.p.stdin.write((json.dumps(d) + '\n').encode()); self.p.stdin.flush()

    def rpc(self, method, params):
        self.id += 1; self.send({'jsonrpc': '2.0', 'id': self.id, 'method': method, 'params': params})
        while True:
            line = self.p.stdout.readline()
            if not line: raise SystemExit('CamCraft closed during ' + method)
            r = json.loads(line)
            if r.get('id') == self.id: return r

    def call(self, tool, args=None):
        r = self.rpc('tools/call', {'name': tool, 'arguments': args or {}})
        if 'error' in r: raise SystemExit('%s: %s' % (tool, json.dumps(r['error'])[:400]))
        text = '\n'.join(c['text'] for c in r['result'].get('content', []) if c.get('type') == 'text')
        if r['result'].get('isError'): raise SystemExit('%s: %s' % (tool, text[:600]))
        return text

    def has_ramp_rpm(self):
        """Whether this CamCraft can store a spindle speed of its own for the ramp (0.34.0 as released can't)."""
        return 'ramp_rpm' in self.call('list_operation_types')

    def close(self):
        try: self.p.stdin.close(); self.p.wait(timeout=10)
        except Exception: self.p.kill()


def flutes(tool):
    """Flute count: the tool's name is the truth; (count, note when the stored field disagrees)."""
    stored = tool['definition'].get('flutes')
    m = re.search(r'(\d+)\s*-?\s*FL(?:UTE)?S?\b', tool['name'], re.I)
    named = int(m.group(1)) if m else None
    if named and stored and named != stored:
        return named, 'name says %d flutes, stored %d' % (named, stored)
    return named or stored, None


def depth(p):
    """Depth of one level in mm: the stepdown, held to the fixed top-to-bottom span where both are fixed."""
    ap = p.get('stepdown')
    top, bot = p.get('top_z') or {}, p.get('bottom_z') or p.get('cut_z') or {}
    if top.get('reference') == 'fixed' and bot.get('reference') == 'fixed':
        span = top['offset'] - bot['offset']
        if span > 0: ap = min(ap, span) if ap else span
    return ap


def thread_cut(op, p, d, base):
    """A thread mill pass as a side cut: the widest radial bite of the passes inside the hole, over half the thread length."""
    P = p.get('pitch') or d.get('pitch'); D = d['diameter']
    drilled = {round(2 * h['radius'], 4) for h in p['holes']}
    if not P or len(drilled) != 1: return None, 'no pitch, or holes of several sizes'
    drilled = drilled.pop()
    m = re.search(r'\bM(\d+(?:\.\d+)?)', op['name'] + ' ' + op.get('tool', ''))
    major = float(m.group(1)) if m else drilled + 2 * 0.6134 * P
    if not (D < drilled < major): return None, 'tool, hole and thread sizes do not fit (%g, %g, %g)' % (D, drilled, major)
    step = p.get('infeed') or (major - drilled) / 2
    ae, dw = 0.0, drilled
    while dw < major - 1e-9:
        dm = min(major, dw + 2 * step); ae = max(ae, (dm * dm - dw * dw) / (4 * (dm - D))); dw = dm
    length = max(h['entry_z'] - h['floor_z'] for h in p['holes'])
    return dict(base, mode='side', ae=min(ae, D), ap=min(length, d.get('flute_len') or length) / 2, finish=True, own=True), None


def plan(op, tool, mat, ae_for, ramp_rpm):
    """The cuts to ask the calculator for and what each answer writes: [(cut, {param path: result key})], or a reason it is kept."""
    key, p = next(iter(op['params'].items()))
    d = tool['definition']; D = d['diameter']; z, _ = flutes(tool)
    if not mat: return None, 'no material row for this setup'
    base = dict(D=D, z=z, mat=mat, fluteLen=d.get('flute_len'))
    if key == 'thread' and d['kind'] == 'thread_mill':
        c, why = thread_cut(op, p, d, base)
        return ([(c, {'feed': 'vf', 'spindle_rpm': 'n'})], None) if c else (None, why)
    if d['kind'] != 'end_mill': return None, 'a %s is not covered' % d['kind'].replace('_', ' ')
    side = {'feed': 'vf', 'spindle_rpm': 'n'}
    fin = bool(re.search(r'finish|\bfin\b', op['name'], re.I))   # the Fusion panel's rule
    cuts = []
    if key == 'face':
        cuts.append((dict(base, mode='side', ae=min(p['stepover'], D), ap=depth(p), kind='face', finish=fin), side))
    elif key in ('adaptive2_d', 'pocket3d', 'pocket') and p.get('optimal_load') and p.get('strategy', 'adaptive') == 'adaptive':
        cuts.append((dict(base, mode='side', ae=p['optimal_load'] * D, ap=depth(p), stock=p.get('stock_to_leave'), kind='adaptive', finish=fin), side))
        ap = (p.get('links') or {}).get('approach') or {}
        if p.get('entry') == 'helix':
            if not ap.get('ramp_feed'): return None, 'its helical ramp has no feed of its own; set one in CamCraft'
            w = {'links.approach.ramp_feed': 'vf'}
            if ramp_rpm: w['links.approach.ramp_rpm'] = 'n'
            if ap.get('helix_pitch'): return None, 'its ramp is set by pitch, not by angle'
            w['links.approach.helix_angle'] = 'angle'   # the ramp feed only holds at this angle
            cuts.append((dict(base, mode='ramp', dia=2 * p['helix_radius'], minDia=2 * (ap.get('helix_min_radius') or 0), ownRpm=ramp_rpm), w))
    elif key == 'contour':
        ae = ae_for(op['name'])
        if ae is None: return None, 'a contour states no radial cut (give --ae "NAME=mm")'
        cuts.append((dict(base, mode='side', ae=ae, ap=depth(p), kind='contour', finish=True), side))
    elif key == 'bore' and p.get('helical'):
        dias = {round(2 * (h['radius'] - (p.get('stock_to_leave') or 0)) - D, 4) for h in p['holes']}
        if len(dias) != 1 or min(dias) <= 0: return None, 'holes of several sizes, or no wider than the tool'
        dia = dias.pop()
        if dia > D + 1e-9: return None, 'the helix is wider than the tool and leaves a post'
        cuts.append((dict(base, mode='ramp', dia=dia, ownRpm=True), {'feed': 'vf', 'stepdown': 'pitch', 'spindle_rpm': 'n'}))
    else:
        return None, '%s is not covered' % op['kind']
    return cuts, None


def get(p, path):
    for k in path.split('.'): p = (p or {}).get(k)
    return p


def nest(path, v):
    for k in reversed(path.split('.')): v = {k: v}
    return v


def merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict): merge(a[k], v)
        else: a[k] = v
    return a


def running(op, tool, p, mode):
    """What a cut runs at now, for the force graph."""
    ap = (p.get('links') or {}).get('approach') or {}
    rpm = op.get('spindle_rpm') or tool['definition'].get('rpm')
    if mode == 'ramp' and 'bore' not in op['params']: return dict(n=ap.get('ramp_rpm') or rpm, vf=ap.get('ramp_feed'), angle=ap.get('helix_angle'))
    return dict(n=rpm, vf=p.get('feed'), pitch=p.get('stepdown') if mode == 'ramp' else None)


def propose(job, limits, ae_for=lambda name: None, only=(), ramp_rpm=True, caps=False, graph=False):
    """Every operation with its current and proposed values. The table, --apply and the panel all read this.

    (version, [{name, setup, tool, kept: reason or None, failed: reason or None, note, values: [{path, now, new, why, own, mode, changed, ...}]}])"""
    tools = {t['name']: t for t in job['tools']}
    mats = {s['name']: MATERIALS.get(s.get('material_in_force')) for s in job['setups']}
    rows, cuts = [], []
    names = [op['name'] for op in job['operations']]
    for op in job['operations']:
        if only and not any(s.lower() in op['name'].lower() for s in only): continue
        tool = tools.get(op.get('tool')) or next((t for t in job['tools'] if t['name'] in op['name'] or op['name'].endswith(t['name'].split()[0])), None)
        if names.count(op['name']) > 1:
            rows.append((op, tool, None, 'two operations have this name')); continue
        if tool is None:
            rows.append((op, None, None, 'tool not found')); continue
        todo, why = plan(op, tool, mats.get(op.get('setup')), ae_for, ramp_rpm)
        rows.append((op, tool, todo, why))
        for i, (c, _) in enumerate(todo or []):
            c['id'] = '%d:%d' % (len(rows) - 1, i); c['now'] = running(op, tool, next(iter(op['params'].values())), c['mode']); cuts.append(c)
    if not shutil.which('node'): raise SystemExit('Node.js was not found. Install it from nodejs.org, then try again.')
    res = json.loads(subprocess.run(['node', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'calc.js')],
                                    input=json.dumps({'web': WEB, 'limits': limits, 'cuts': cuts, 'experimentalCaps': caps, 'graph': graph}).encode(),
                                    stdout=subprocess.PIPE, check=True, creationflags=NO_WINDOW).stdout)
    res = {r['id']: r for r in res}
    out = []
    for ri, (op, tool, todo, why) in enumerate(rows):
        p = next(iter(op['params'].values()))
        note = flutes(tool)[1] if tool else None
        o = dict(name=op['name'], setup=op.get('setup'), tool=tool['name'] if tool else None, kept=None if todo else why,
                 contour=next(iter(op['params'])) == 'contour', feed=p.get('feed', 0), values=[], graphs=[])
        for i, (c, writes) in enumerate(todo or []):
            r = res['%d:%d' % (ri, i)]
            if not r['ok']:
                o['values'].append(dict(path=next(iter(writes)), failed=r['reason'], own=bool(c.get('own')), mode=c['mode'])); continue
            posts = op.get('spindle_rpm') or tool['definition'].get('rpm')
            for path, k in writes.items():
                new = round(r[k], 3 if k in ('pitch', 'angle') else 0)
                now = posts if path == 'spindle_rpm' else get(p, path)
                if k == 'angle' and now is not None and abs(now - new) < 0.005: continue   # already there
                why = r['limit'] or ''
                if path.endswith('rpm'): tag = 'ramp speed cap %g m/min' % r['vc'] if r.get('speedCapped') else ''
                elif k == 'angle': tag = 'the ramp feed needs this angle'
                elif k == 'pitch': tag = '%.1f deg helix' % r['angle']
                elif c['mode'] == 'ramp': tag = why + ', %.1f deg on a %.2f mm helix, chip %.4f' % (r['angle'], r['dia'], r['fz'])
                else: tag = why + ', ae %.2f ap %.2f, chip %.4f, %.0f N' % (c['ae'], c['ap'], r['hex'], r['F'])
                o['values'].append(dict(path=path, now=now, new=new, tag=tag, limit=why, own=bool(c.get('own')), mode=c['mode'],
                                        ae=c.get('ae'), ap=c.get('ap'), dia=r.get('dia'), F=r.get('F'), hex=r.get('hex'), fz=r.get('fz'), angle=r.get('angle'),
                                        changed=now is None or abs(now - new) > 0.01 * max(abs(new), 1e-9)))   # under 1 % is the same value
            if r.get('graph') and not c.get('own'): o['graphs'].append(dict(r['graph'], mode=c['mode']))
        o['failed'] = next((v['failed'] for v in o['values'] if v.get('failed')), None)   # one move without a feed keeps the whole operation
        o['note'] = note; out.append(o)
    return next((r.get('version') for r in res.values() if r.get('version')), '?'), out


def edits(ops, thread=False):
    """[(operation, edit_operation params)] for the proposed values that differ; never part of an operation; the thread mill only when asked."""
    out = []
    for o in ops:
        if o['failed']: continue
        change = {}
        for v in o['values']:
            if v['changed'] and (thread or not v['own']): merge(change, nest(v['path'], v['new']))
        if change: out.append((o['name'], change))
    return out


def saved_limits():
    return json.load(open(LIMITS, encoding='utf-8'))['items']['__working']['limits']


def copy_path(job): return re.sub(r'(\.\w+)$', r'.djr\1', job)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job', nargs='?'); ap.add_argument('--apply', action='store_true'); ap.add_argument('--in-place', action='store_true')
    ap.add_argument('--only', action='append', default=[]); ap.add_argument('--ae', action='append', default=[]); ap.add_argument('--ui', action='store_true')
    ap.add_argument('--no-ramp-rpm', action='store_true'); ap.add_argument('--thread', action='store_true'); ap.add_argument('--experimental-caps', action='store_true')
    a = ap.parse_args()
    if not a.ui and not a.job: ap.error('give a job file, or --ui')
    aes = [(s.rsplit('=', 1)[0].lower(), float(s.rsplit('=', 1)[1])) for s in a.ae]
    ae_for = lambda name: next((v for k, v in aes if k in name.lower()), None)
    limits = saved_limits()

    cam = Cam(a.ui)
    if a.job: cam.call('open_project', {'path': os.path.abspath(a.job).replace('\\', '/')})
    version, ops = propose(json.loads(cam.call('get_job')), limits, ae_for, a.only, not a.no_ramp_rpm and cam.has_ramp_rpm(), a.experimental_caps)

    print('djr_cutoptimizer %s, limits: %g N, %g rpm, %g mm/min, %g kW' % (version, limits['Fmax'], limits['nmax'], limits['vfmax'], limits['pmax']))
    print('%-40s %-26s %9s %9s  %s' % ('operation', 'value', 'now', 'proposed', 'governed by'))
    for o in ops:
        if o['kept']: print('%-40s %-26s %9s %9s  %s' % (o['name'][:40], 'feed', '%g' % o['feed'], 'kept', '%s: %s' % (NOT, o['kept'])))
        for v in o['values']:
            if v.get('failed'):
                print('%-40s %-26s %9s %9s  %s' % (o['name'][:40], v['path'], '', 'kept', '%s: %s' % (NOT, v['failed']))); continue
            tag = v['tag']
            if v['own']: tag = '%s (thread model of this tool)%s: %s' % (NOT, '' if a.thread else ', shown only (--thread writes it)', tag)
            print('%-40s %-26s %9s %9s  %s' % (o['name'][:40], v['path'], '%g' % v['now'] if v['now'] is not None else '-', '%g' % v['new'], tag))
        if o['failed'] and len(o['values']) > 1: print('%-40s   ! nothing of this operation is written: one of its moves has no feed inside your limits' % '')
        if o['note']: print('%-40s   ! %s' % ('', o['note']))
    todo = edits(ops, a.thread)

    if not a.apply:
        print('\n%d operations would change. Nothing written (add --apply).' % len(todo))
    else:
        for name, change in todo: cam.call('edit_operation', {'name': name, 'params': change})
        if a.job:
            out = a.job if a.in_place else copy_path(a.job)
            cam.call('save_project', {'path': os.path.abspath(out).replace('\\', '/'), 'overwrite': True})
            print('\n%d operations changed, saved to %s. Regenerate before posting.' % (len(todo), out))
        else:
            print('\n%d operations changed in the open window.' % len(todo))
    cam.close()


if __name__ == '__main__':
    main()
