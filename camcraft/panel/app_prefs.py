"""The look and units the person chose in CamCraft or SolidCraft, read from the apps' own settings files. Never writes them."""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
THEMES = json.load(open(os.path.join(HERE, 'themes.json'), encoding='utf-8'))['themes']
# a camcraft-theme/1 file's name for each colour of the panel
CAMCRAFT_KEYS = dict(ink='panel', ink_alt='panel_header', well='field', text='text', text_dim='text_dim', border='border', accent='accent',
                     selection_bg='accent_soft', field_bg='control_fill', field_hover='hover', viewport='viewport_top')


def appdata(): return os.environ.get('APPDATA', '')
def camcraft_files(): return [os.path.join(appdata(), 'camcraft', n) for n in ('prefs.json', 'view.json')]
def solidcraft_files(): return [os.path.join(appdata(), 'SolidCraft', 'data', 'app.ron')]


def read_json(path):
    try: return json.load(open(path, encoding='utf-8-sig'))
    except (OSError, ValueError): return None


def theme_file(path):
    """A theme file of either app over its base; None when it can't be read."""
    d = read_json(path)
    if not isinstance(d, dict) or d.get('base') not in ('dark', 'light'): return None
    colors = {k: v for k, v in (d.get('colors') or {}).items() if isinstance(v, str) and re.fullmatch(r'#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?', v)}
    names = CAMCRAFT_KEYS if d.get('format') == 'camcraft-theme/1' else {k: k for k in THEMES['dark']}
    t = dict(THEMES[d['base']]); t.update({names[k]: v for k, v in colors.items() if k in names})
    t['name'] = (d.get('descriptor') or {}).get('name') or d.get('name') or os.path.basename(path)
    return t


def camcraft():
    """CamCraft's theme, text size and colour vision; None when CamCraft has no settings here."""
    prefs, view = (read_json(f) for f in camcraft_files())
    if prefs is None and view is None: return None
    prefs, notes = prefs or {}, []
    t = prefs.get('theme') or {'named': 'dark'}
    if 'file' in t:
        theme = theme_file(t['file'])
        if theme is None: notes.append("CamCraft's theme file could not be read, so the panel uses Dark")
    else:
        theme = THEMES.get(t.get('named'))
        if theme is None: notes.append("The panel does not know CamCraft's theme \"%s\", so it uses Dark" % t.get('named'))
    scale = re.match(r'\s*(\d+)', str(((view or {}).get('view') or {}).get('ui_scale', '100')))
    return dict(app='CamCraft', theme=theme or THEMES['dark'], scale=int(scale.group(1)) / 100 if scale else 1,
                inch=bool(prefs.get('newProjectInch')), vision=prefs.get('colorVision') or 'off', language=prefs.get('language'), notes=notes)


def solidcraft():
    """SolidCraft's, from its app.ron: a JSON text inside a RON string."""
    try: text = open(solidcraft_files()[0], encoding='utf-8').read()
    except OSError: return None
    m = re.search(r'"solidcraft\.prefs":\s*("(?:[^"\\]|\\.)*")', text)
    try: d = json.loads(json.loads(m.group(1)))
    except (AttributeError, ValueError): return None
    p, notes = d.get('preferences') or {}, []
    theme = THEMES.get(p.get('theme'))
    if theme is None:
        theme = THEMES['dark' if d.get('dark') else 'light']; notes.append("The panel does not know SolidCraft's theme \"%s\"" % p.get('theme'))
    return dict(app='SolidCraft', theme=theme, scale=float(p.get('ui_scale') or 1), inch=p.get('default_units') in ('in', 'inch'),
                vision=p.get('color_vision') or 'off', language=p.get('language'), notes=notes)


def look(follow='camcraft'):
    first, second = (solidcraft, camcraft) if follow == 'solidcraft' else (camcraft, solidcraft)
    return first() or second() or dict(app=None, theme=THEMES['dark'], scale=1, inch=False, vision='off', language=None, notes=[])


def stamp():
    """Changes when either app writes its settings."""
    return [os.stat(f).st_mtime_ns if os.path.exists(f) else 0 for f in camcraft_files() + solidcraft_files()]
