"""The panel for a CamCraft job: a small window with the feeds of camcraft_feeds.py, in the look chosen in CamCraft.

  python camcraft_panel.py [JOB.cc]     open the panel (without a job it offers CamCraft's recent ones)
  --follow solidcraft                   take the theme and text size from SolidCraft instead
  --no-window                           print the address and open nothing

It serves one page to this computer only and stops a little after the window closes.
"""
import argparse, hashlib, http.server, json, os, re, secrets, subprocess, sys, threading, time, webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, 'panel')]
import app_prefs, camcraft_feeds as feeds

FILES = {'index.html': 'text/html; charset=utf-8', 'panel.js': 'text/javascript; charset=utf-8', 'IBMPlexSans-Variable.ttf': 'font/ttf'}
JOBS = ('.cc', '.camproj')
OWN_LIMITS = os.path.join(app_prefs.appdata(), 'djr_cutoptimizer', 'camcraft_limits.json')
IDLE = 600   # seconds without a question from the window before the helper stops; a hidden window asks about once a minute
CLOSED = 5   # the same, once the window says it closed (a reload asks again at once)


def recent():
    d = app_prefs.read_json(os.path.join(app_prefs.appdata(), 'camcraft', 'recent.json')) or {}
    jobs = [re.sub(r'^\\\\\?\\', '', p) for p in d.get('projects', [])]
    return [p for p in jobs if p.lower().endswith(JOBS) and os.path.isfile(p)]


def limits_now():
    """(limits, where they come from): the Fusion panel's, else this panel's own file, else the Fusion panel's starting values."""
    try: return feeds.saved_limits(), 'From the limits saved by the Fusion panel. A change here lasts until you close this window.'
    except (OSError, KeyError, ValueError): pass
    own = app_prefs.read_json(OWN_LIMITS)
    if own: return own, 'Your limits, saved by this panel.'
    html = open(os.path.join(feeds.WEB, 'panel.html'), encoding='utf-8').read()
    body = re.search(r'const DEFAULT_LIMITS = (\{.*?\});', html, re.S).group(1)
    d = json.loads(re.sub(r'(\w+):', r'"\1":', body))
    return {k: v for k, v in d.items() if v != ''}, 'Starting values, not measured on your machine. Set your own before you use the feeds; they are saved.'


def keep_limits(limits):
    """Saves limits typed here, only where the Fusion panel has none. Returns where they now come from."""
    if os.path.isfile(feeds.LIMITS): return 'Typed here, for this window only. Close it to go back to the limits saved by the Fusion panel.'
    os.makedirs(os.path.dirname(OWN_LIMITS), exist_ok=True)
    with open(OWN_LIMITS, 'w', encoding='utf-8') as f: json.dump(limits, f, indent=1)
    return 'Your limits, saved by this panel.'


def free_copy(path):
    """JOB.djr.cc next to the job, or JOB.djr2.cc and so on: a copy never replaces a file."""
    base, ext = os.path.splitext(path)
    base = re.sub(r'\.djr\d*$', '', base)
    for n in range(1, 1000):
        p = '%s.djr%s%s' % (base, n if n > 1 else '', ext)
        if not os.path.exists(p): return p


def with_job(path, do):
    """Runs do(cam) on a CamCraft of its own that has the job open."""
    if not (isinstance(path, str) and path.lower().endswith(JOBS) and os.path.isfile(path)): raise ValueError('That job file is not there: %s' % path)
    cam = feeds.Cam(False)
    try:
        cam.call('open_project', {'path': os.path.abspath(path).replace('\\', '/')})
        return do(cam)
    finally: cam.close()


def propose(cam, q):
    ae = {k: v for k, v in (q.get('ae') or {}).items() if v}
    job = json.loads(cam.call('get_job'))
    limits = {k: v for k, v in q['limits'].items() if v is not None}
    own = cam.has_ramp_rpm()
    return job, feeds.propose(job, limits, ae.get, ramp_rpm=own, graph=True)[1], ae, own


def stamp(path): return str(os.stat(path).st_mtime_ns) if path and os.path.isfile(path) else None


def seal(when, ops): return hashlib.sha256(json.dumps([when, ops], sort_keys=True).encode()).hexdigest()


def unused(limits):
    """Settings of the Fusion panel that change its numbers and that this tool does not have."""
    return 'Ramp at cutting speed is on in the Fusion panel. This panel does not have it: ramps keep the slower ramp speed.' if limits.get('rampAtCut') else ''


def read(q):
    if q.get('limits'): source = keep_limits(q['limits'])
    else: q['limits'], source = limits_now()
    when = stamp(q.get('path'))
    job, ops, ae, own = with_job(q.get('path'), lambda cam: propose(cam, q))
    out = dict(path=q['path'], file=os.path.basename(q['path']), copy=os.path.basename(free_copy(q['path'])), stamp=when, seal=seal(when, ops),
               units=job.get('units', 'mm'), ops=ops, ae=ae, limits=q['limits'], rampRpm=own, limitsFrom=source, unused=unused(q['limits']))
    return out


def check(job, todo):
    """Reads every written value back from the saved copy."""
    ops = {o['name']: o for o in job['operations']}
    def walk(want, got, at):
        for k, v in want.items():
            if isinstance(v, dict): walk(v, (got or {}).get(k), at)
            else:
                have = ops[at].get(k) if k == 'spindle_rpm' else (got or {}).get(k)
                if have is None or abs(have - v) > 1e-6 * max(1, abs(v)): raise ValueError('CamCraft did not keep %s of %s (%s, not %s). Do not use the copy.' % (k, at, have, v))
    for name, change in todo: walk(change, next(iter(ops[name]['params'].values())), name)


def save(q):
    """Writes the chosen operations to a copy. The job itself is never the target, and only the numbers that were on screen are written."""
    target, when = free_copy(os.path.abspath(q['path'])), stamp(q['path'])
    def do(cam):
        ops = propose(cam, q)[1]
        if seal(when, ops) != q.get('seal'): raise ValueError('The job changed after these numbers were shown. Nothing was saved. Press Read again.')
        todo = [(n, c) for n, c in feeds.edits(ops) if n in q['names']]
        for name, change in todo: cam.call('edit_operation', {'name': name, 'params': change})
        cam.call('save_project', {'path': target.replace('\\', '/'), 'overwrite': False})
        cam.call('open_project', {'path': target.replace('\\', '/')})
        try: check(json.loads(cam.call('get_job')), todo)
        except ValueError as e: raise ValueError('%s The copy is %s.' % (e, os.path.basename(target)))
        return dict(saved=os.path.basename(target), count=len(todo))
    return with_job(q['path'], do)


def pick(title, kinds):
    code = ('import tkinter as t, tkinter.filedialog as f; r=t.Tk(); r.withdraw(); r.attributes("-topmost",1); '
            'print(f.askopenfilename(title=%r, filetypes=%r))' % (title, kinds))
    r = subprocess.run([sys.executable.replace('pythonw', 'python'), '-X', 'utf8', '-c', code], stdout=subprocess.PIPE, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return r.stdout.decode('utf-8').strip()


def browse(_): return dict(path=pick('Choose a CamCraft job', [('CamCraft jobs', '*.cc *.camproj')]))


def locate(_):
    """Asks where CamCraft is and remembers it."""
    p = pick('Choose camcraft-cli.exe in the CamCraft folder', [('camcraft-cli', 'camcraft-cli.exe')])
    if p:
        os.makedirs(os.path.dirname(feeds.CLI_NOTE), exist_ok=True)
        with open(feeds.CLI_NOTE, 'w', encoding='utf-8') as f: f.write(p)
    return dict(found=bool(feeds.find_cli()))


class Panel(http.server.ThreadingHTTPServer):
    def __init__(self, job, follow):
        super().__init__(('127.0.0.1', 0), Handler)
        self.key, self.job, self.follow, self.left, self.busy = secrets.token_urlsafe(24), job, follow, 120, threading.Lock()
        self.url = 'http://127.0.0.1:%d/?key=%s' % (self.server_port, self.key)

    def look(self, q):
        p = q.get('path')
        return dict(look=app_prefs.look(self.follow), recent=recent(), path=self.job, camcraft=bool(feeds.find_cli()), stamp=stamp(p),
                    copy=os.path.basename(free_copy(p)) if p else None)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def answer(self, code, kind, body):
        self.send_response(code)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                     ('Referrer-Policy', 'no-referrer')): self.send_header(k, v)
        self.end_headers()
        try: self.wfile.write(body)
        except ConnectionError: pass   # the window closed meanwhile

    def local(self): return self.headers.get('Host') == '127.0.0.1:%d' % self.server.server_port

    def do_GET(self):
        name = self.path.split('?')[0].lstrip('/') or 'index.html'
        if not self.local() or name not in FILES: return self.answer(404, 'text/plain', b'not here')
        self.answer(200, FILES[name], open(os.path.join(HERE, 'panel', name), 'rb').read())

    def do_POST(self):
        if not self.local() or not secrets.compare_digest(self.headers.get('X-Key') or '', self.server.key): return self.answer(403, 'text/plain', b'no')
        try:
            q = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            what = self.path.split('/')[-1]
            self.server.left = CLOSED if what == 'bye' else IDLE
            if what == 'bye': out = {}
            elif what == 'look': out = self.server.look(q)
            else:
                with self.server.busy: out = {'read': read, 'save': save, 'browse': browse, 'locate': locate}[what](q)
        except (Exception, SystemExit) as e: out = dict(error=str(e) or type(e).__name__)
        self.answer(200, 'application/json', json.dumps(out).encode())


def open_window(url):
    """A plain window in Edge or Chrome, or a tab of the default browser. Its own profile keeps extensions (Dark Reader) off CamCraft's colours."""
    profile = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'djr_cutoptimizer', 'window')
    for base in filter(None, map(os.environ.get, ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'))):
        for exe in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
            if os.path.isfile(os.path.join(base, exe)):
                return subprocess.Popen([os.path.join(base, exe), '--app=' + url, '--window-size=480,900', '--user-data-dir=' + profile,
                                         '--no-first-run', '--no-default-browser-check', '--disable-sync'])
    webbrowser.open(url)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('job', nargs='?'); ap.add_argument('--follow', choices=('camcraft', 'solidcraft'), default='camcraft'); ap.add_argument('--no-window', action='store_true')
    a = ap.parse_args()
    srv = Panel(os.path.abspath(a.job) if a.job else None, a.follow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if a.no_window: print(srv.url, flush=True)
    else: open_window(srv.url)
    while srv.left > 0 or srv.busy.locked():   # counted in steps, so a computer that slept does not end it
        time.sleep(1); srv.left -= 1


if __name__ == '__main__':
    main()
