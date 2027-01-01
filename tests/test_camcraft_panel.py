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


LIMITS = dict(Fmax=100, slopeMax=2.5, nmax=24000, vfmax=12000, deflMax=0.03, pmax=1.5, tmax=0.5, eta=0.6, usePow=True, accelMax=1471)


def job(load=0.2, **approach):
    return {'units': 'mm', 'setups': [{'name': 'S', 'material_in_force': 'aluminium_6061'}],
            'tools': [{'name': 'T3 3FL', 'definition': {'kind': 'end_mill', 'diameter': 6.35, 'flutes': 3, 'flute_len': 20, 'rpm': 24000}}],
            'operations': [{'name': 'Rough', 'kind': 'adaptive', 'setup': 'S', 'tool': 'T3 3FL', 'spindle_rpm': 24000, 'params': {'adaptive2_d': {
                'feed': 4572.0, 'optimal_load': load, 'stepdown': 5.0, 'entry': 'helix', 'helix_radius': 3.015,
                'links': {'approach': dict(ramp_feed=2378.0, helix_angle=1.5, **approach)}}}}]}


def values(limits, j=None, **k):
    op = camcraft_feeds.propose(j or job(), dict(LIMITS, **limits), graph=True, **k)[1][0]
    return op, {v['path']: v.get('new') for v in op['values']}


@pytest.mark.parametrize('limits, load, mode', [({'vfmax': 1100, 'roughChipMin': 0}, 0.2, 'ramp'), ({'Fmax': 40}, 0.5, 'side')])
def test_one_move_without_a_feed_keeps_the_whole_operation(limits, load, mode):
    op, _ = values(limits, job(load))
    assert [v['mode'] for v in op['values'] if v.get('failed')] == [mode] and op['failed'] and camcraft_feeds.edits([op]) == []


def test_force_calibration_efficiency_and_runout_follow_the_fusion_panel():
    assert values({'kcal': 2})[1]['feed'] < values({})[1]['feed']
    tight = {'pmax': 0.3, 'roughChipMin': 0}
    assert values(dict(tight, eta=None))[1]['feed'] == values(dict(tight, eta=80))[1]['feed'] == values(dict(tight, eta=0.8))[1]['feed'] < values(dict(tight, eta=1))[1]['feed']
    assert not values({'tir': 0.01})[0]['failed']


def contour(ae):
    j = job(); j['operations'][0].update(name='Wall finish', params={'contour': {'feed': 3657.0, 'stepdown': 5.5}})
    return values({}, j, ae_for=lambda name: ae)


def test_a_contour_gets_no_credit_for_chip_thinning():
    assert contour(0.1)[1]['feed'] == contour(0.3)[1]['feed'] == 3658   # 0.0508 mm a tooth, whatever it takes off the wall
    assert contour(0.02)[0]['failed']


def test_a_rough_chip_too_thin_to_cut_is_refused():
    j = job(0.1); j['operations'][0]['params']['adaptive2_d']['stepdown'] = 10.4; j['tools'][0]['definition']['flute_len'] = 25.4
    assert 'rough chip' in values({}, j)[0]['failed']


def test_a_helical_ramp_without_a_feed_keeps_the_operation():
    j = job(); del j['operations'][0]['params']['adaptive2_d']['links']['approach']['ramp_feed']
    assert 'no feed of its own' in values({}, j)[0]['kept']


def test_a_ramp_counts_the_end_teeth():
    j = job(); j['tools'][0]['definition']['diameter'] = 9.525; j['operations'][0]['params']['adaptive2_d']['helix_radius'] = 4.525
    assert [v['mode'] for v in values({}, j)[0]['values'] if v.get('failed')][-1] == 'ramp'   # 0.42 Nm with them, 0.375 allowed


def test_a_ramp_at_another_angle_gets_the_angle_its_feed_is_for():
    j = job(); j['operations'][0]['params']['adaptive2_d']['links']['approach']['helix_angle'] = 3.0
    assert values({}, j)[1]['links.approach.helix_angle'] == 1.5 and 'links.approach.helix_angle' not in values({})[1]


def test_the_graph_peaks_where_the_numbers_say():
    op, _ = values({})
    side, ramp = op['graphs']
    assert side['next']['peak'] == pytest.approx(op['values'][0]['F'], rel=0.002) and max(side['next']['force']) <= side['max'] == 100
    assert len(side['now']['force']) == 720 and ramp['max'] == 75


def test_only_the_numbers_on_screen_are_saved(tmp_path, monkeypatch):
    f = tmp_path / 'part.cc'; f.write_text('x'); calls = []
    class Cam:
        load = 0.2
        def __init__(self, ui): pass
        def has_ramp_rpm(self): return True
        def close(self): pass
        def call(self, tool, args=None):
            calls.append(tool); return json.dumps(job(Cam.load))
    monkeypatch.setattr(camcraft_feeds, 'Cam', Cam); monkeypatch.setattr(camcraft_feeds, 'LIMITS', str(tmp_path / 'none')); monkeypatch.setattr(camcraft_panel, 'OWN_LIMITS', str(tmp_path / 'own.json'))
    shown = camcraft_panel.read({'path': str(f), 'limits': LIMITS})
    q = {'path': str(f), 'limits': LIMITS, 'seal': shown['seal'], 'names': ['Rough']}
    Cam.load = 0.1
    with pytest.raises(ValueError, match='changed after'): camcraft_panel.save(dict(q))
    Cam.load = 0.2
    with pytest.raises(ValueError, match='changed after'): camcraft_panel.save(dict(q, limits=dict(LIMITS, Fmax=60)))
    assert 'save_project' not in calls
