"""Writes camcraft/panel/themes.json: the colours the panel needs from each built-in theme of SolidCraft, which CamCraft also lists.

  python tools/sync_camcraft_themes.py SOLIDCRAFT_CHECKOUT

CamCraft and SolidCraft keep their themes inside the program, so the panel carries its own copy. Run it again when they add one.
"""
import glob, json, os, re, sys

WANT = ('panel panel_header field text text_dim border accent accent_soft on_accent control_fill control_border hover '
        'app_bar app_bar_text error form_success form_error viewport_top').split()


def palettes(src):
    """The dark and light base tables of crates/theme/src/palettes.rs."""
    num = lambda s: '#%02x%02x%02x' % tuple(int(n) for n in re.findall(r'\d+', s.split('rgb', 1)[1])[:3])
    light = {}
    for k in WANT:
        v = re.search(r'^\s+%s: (.+),$' % k, src, re.M).group(1)
        light[k] = '#ffffff' if v.endswith('WHITE') else num(v)
    dark = dict(light)
    for k in WANT:
        m = re.search(r'^\s+t\.%s = (.+);$' % k, src, re.M)
        if m: dark[k] = dark[m.group(1)[2:]] if m.group(1).startswith('t.') else num(m.group(1))
    return light, dark


def main():
    root = sys.argv[1]
    light, dark = palettes(open(os.path.join(root, 'crates/theme/src/palettes.rs'), encoding='utf-8').read())
    light['radius'] = dark['radius'] = 6
    out = {'light': dict(light, name='Light', dark=False), 'dark': dict(dark, name='Dark', dark=True)}
    for f in sorted(glob.glob(os.path.join(root, 'crates/look/themes/*.json'))):
        d = json.load(open(f, encoding='utf-8'))
        t = dict(dark if d['base'] == 'dark' else light)
        t.update({k: v for k, v in d['colors'].items() if k in WANT and isinstance(v, str)})
        t.update(name=d['name'], dark=d['base'] == 'dark', radius=(d.get('radii') or {}).get('control_radius', 6))
        if (d.get('borders') or {}).get('bevel'): t['bevel'] = d['borders']['bevel']
        out[os.path.basename(f)[:-5]] = t
    dst = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'camcraft/panel/themes.json')
    doc = {'from': 'SolidCraft (https://github.com/tangency-labs/solidcraft), MIT OR Apache-2.0', 'themes': out}
    open(dst, 'w', encoding='utf-8', newline='\n').write(json.dumps(doc, indent=1) + '\n')
    print(len(out), 'themes')


if __name__ == '__main__':
    main()
