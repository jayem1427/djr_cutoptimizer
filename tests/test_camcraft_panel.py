"""The CamCraft panel without CamCraft: settings reading, where a copy goes, limits, and who may ask the helper."""
import json, os, sys, threading, urllib.error, urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'camcraft'), str(ROOT / 'camcraft' / 'panel')]
import app_prefs, camcraft_feeds, camcraft_panel


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv('APPDATA', str(tmp_path))
    (tmp_path / 'camcraft').mkdir(); (tmp_path / 'SolidCraft' / 'data').mkdir(parents=True)
    return tmp_path


def prefs(data, **k): (data / 'camcraft' / 'prefs.json').write_text(json.dumps(dict(format='camcraft-prefs/1', **k)))


def test_follows_camcraft_theme_and_text_size(data):
    prefs(data, theme={'named': 'solidcraft-95'})
    (data / 'camcraft' / 'view.json').write_text(json.dumps({'view': {'ui_scale': '150 %'}}))
    look = app_prefs.look()
    assert (look['theme']['panel'], look['theme']['app_bar'], look['scale'], look['notes']) == ('#c0c0c0', '#000080', 1.5, [])


def test_no_theme_key_is_dark_and_unknown_theme_says_so(data):
    prefs(data)
    assert app_prefs.look()['theme'] == app_prefs.THEMES['dark'] and not app_prefs.look()['notes']
    prefs(data, theme={'named': 'from-the-future'})
    assert app_prefs.look()['theme'] == app_prefs.THEMES['dark'] and 'from-the-future' in app_prefs.look()['notes'][0]


def test_theme_file_takes_only_colours(data):
    f = data / 'mine.json'
    f.write_text(json.dumps({'format': 'camcraft-theme/1', 'base': 'light', 'descriptor': {'name': 'Mine'}, 'colors': {'ink': '#102030', 'text': 'red;} body{display:none'}}))
    prefs(data, theme={'file': str(f)})
    t = app_prefs.look()['theme']
    assert (t['name'], t['panel'], t['text']) == ('Mine', '#102030', app_prefs.THEMES['light']['text'])


def test_reads_solidcraft(data):
    inner = json.dumps({'dark': True, 'preferences': {'theme': 'nord', 'ui_scale': 1.25, 'default_units': 'in'}})
    (data / 'SolidCraft' / 'data' / 'app.ron').write_text('{\n    "window": "(x:1)",\n    "solidcraft.prefs": %s,\n}' % json.dumps(inner))
    look = app_prefs.look('solidcraft')
    assert (look['app'], look['theme']['name'], look['scale'], look['inch']) == ('SolidCraft', 'Nord', 1.25, True)


def test_a_copy_never_lands_on_a_file(tmp_path):
    job = tmp_path / 'part.v2.cc'; job.write_text('x')
    assert camcraft_panel.free_copy(str(job)) == str(tmp_path / 'part.v2.djr.cc')
    (tmp_path / 'part.v2.djr.cc').write_text('x')
    assert camcraft_panel.free_copy(str(job)) == str(tmp_path / 'part.v2.djr2.cc')
    assert camcraft_panel.free_copy(str(tmp_path / 'part.v2.djr.cc')) == str(tmp_path / 'part.v2.djr2.cc')


def test_limits_without_the_fusion_panel(tmp_path, monkeypatch):
    monkeypatch.setattr(camcraft_feeds, 'LIMITS', str(tmp_path / 'none.json')); monkeypatch.setattr(camcraft_panel, 'OWN_LIMITS', str(tmp_path / 'own.json'))
    limits, source = camcraft_panel.limits_now()
    assert limits['Fmax'] == 30 and limits['rampAtCut'] is False and 'vfmax' not in limits and 'not measured' in source
    camcraft_panel.keep_limits({'Fmax': 55})
    assert camcraft_panel.limits_now()[0] == {'Fmax': 55}


def test_typed_limits_do_not_touch_the_fusion_file(tmp_path, monkeypatch):
    f = tmp_path / 'limit_profiles.json'; f.write_text('{}')
    monkeypatch.setattr(camcraft_feeds, 'LIMITS', str(f)); monkeypatch.setattr(camcraft_panel, 'OWN_LIMITS', str(tmp_path / 'own.json'))
    camcraft_panel.keep_limits({'Fmax': 55})
    assert f.read_text() == '{}' and not (tmp_path / 'own.json').exists()


def test_a_value_camcraft_dropped_is_an_error():
    job = {'operations': [{'name': 'A', 'spindle_rpm': 24000, 'params': {'pocket3d': {'feed': 100.0, 'links': {'approach': {'ramp_feed': 5.0}}}}}]}
    camcraft_panel.check(job, [('A', {'feed': 100.0, 'spindle_rpm': 24000, 'links': {'approach': {'ramp_feed': 5.0}}})])
    with pytest.raises(ValueError): camcraft_panel.check(job, [('A', {'links': {'approach': {'ramp_rpm': 12231.0}}})])


def test_only_this_window_may_ask(data):
    srv = camcraft_panel.Panel(None, 'camcraft'); threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/' % srv.server_port
    def status(url, key=None, host=None, body=None):
        q = urllib.request.Request(url, body, {k: v for k, v in (('X-Key', key), ('Host', host)) if v})
        try: return urllib.request.urlopen(q).status
        except urllib.error.HTTPError as e: return e.code
    assert status(base) == 200 and status(base + 'api/look', srv.key, body=b'{}') == 200
    assert status(base + 'api/look', body=b'{}') == 403 and status(base + 'api/look', 'guess', body=b'{}') == 403
    assert status(base, host='evil.example') == 404 and status(base + '../camcraft_feeds.py') == 404
    srv.shutdown(); srv.server_close()
