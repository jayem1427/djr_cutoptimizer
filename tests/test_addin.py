"""
Add-in tests that run without Fusion. Stdlib only:

    python -m pytest            (or: python -m unittest discover -s tests -v)

A small fake of adsk.core / adsk.cam covers the "never crash" paths: no document,
no CAM, nothing selected, unsupported operation.
"""
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                      # the repo is the add-in folder, named djr_cutoptimizer
# Import the add-in as the package `djr_cutoptimizer` from the parent folder. The repo
# root itself must not be on the path, or djr_cutoptimizer.py would shadow the package.
sys.path[:] = [p for p in sys.path if os.path.abspath(p or os.getcwd()) != ROOT]
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, os.path.join(ROOT, 'tools'))


# ----------------------------------------------------------------- fake Fusion
class _State:
    document = None
    selections = []


class _Selections:
    @property
    def count(self):
        return len(_State.selections)

    def item(self, i):
        return types.SimpleNamespace(entity=_State.selections[i])


class _App:
    @staticmethod
    def get():
        return _App()

    @property
    def activeDocument(self):
        return _State.document

    @property
    def userInterface(self):
        return types.SimpleNamespace(activeSelections=_Selections(), messageBox=lambda *a, **k: None)

    def log(self, *a, **k):
        pass


def _install_fake_adsk():
    adsk = types.ModuleType('adsk')
    core = types.ModuleType('adsk.core')
    cam = types.ModuleType('adsk.cam')
    core.Application = _App
    core.LogLevels = types.SimpleNamespace(InfoLogLevel=0, WarningLogLevel=1, ErrorLogLevel=2)
    core.LogTypes = types.SimpleNamespace(FileLogType=0, ConsoleLogType=1)
    core.Event = object
    core.CommandCreatedEventArgs = object
    core.HTMLEventArgs = object
    core.PaletteDockingStates = types.SimpleNamespace(PaletteDockStateRight=1)

    class CAM:
        @staticmethod
        def cast(obj):
            return obj if getattr(obj, 'is_cam', False) else None

    class Operation:
        @staticmethod
        def classType():
            return 'adsk::cam::Operation'

        @staticmethod
        def cast(obj):
            return obj

    class ObjectCollection(list):
        @staticmethod
        def create():
            return ObjectCollection()

        def add(self, x):
            self.append(x)

    core.ObjectCollection = ObjectCollection
    cam.CAM = CAM
    cam.Operation = Operation
    adsk.core, adsk.cam = core, cam
    sys.modules.update({'adsk': adsk, 'adsk.core': core, 'adsk.cam': cam})


_install_fake_adsk()

from djr_cutoptimizer.commands.optimizer import cam_mapping, profiles  # noqa: E402
from djr_cutoptimizer.commands.optimizer.palette_command import OptimizerCommand, _doc_key, palette_url  # noqa: E402
import sync_web  # noqa: E402


class _Param:
    """A CAM parameter. Setting `expression` behaves like Fusion: the value follows, and an
    expression in `refuse` raises (as Fusion does for a bad unit)."""
    refuse = set()

    def __init__(self, name, expression, value, editable=True):
        self.name, self._expr, self.value, self.isEditable = name, expression, types.SimpleNamespace(value=value), editable

    @property
    def expression(self):
        return self._expr

    @expression.setter
    def expression(self, e):
        if e in _Param.refuse:
            raise RuntimeError('bad expression')
        self._expr = e
        num = cam_mapping.parse_quantity(e, 'len')
        if num is not None:
            self.value.value = num / 10.0          # internal cm, like Fusion


class _Params:
    def __init__(self, rows):
        self._rows = [_Param(*r) for r in rows]

    @property
    def count(self):
        return len(self._rows)

    def item(self, i):
        return self._rows[i]

    def itemByName(self, name):
        return next((p for p in self._rows if p.name == name), None)

    def expr(self, name):
        return self.itemByName(name).expression


class _Attrs:
    def __init__(self):
        self.store = {}

    def itemByName(self, group, name):
        v = self.store.get((group, name))
        return types.SimpleNamespace(value=v) if v is not None else None

    def add(self, group, name, value):
        self.store[(group, name)] = value


class _Coll:
    def __init__(self, items):
        self._items = items

    @property
    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i]


def _fake_setup(name='Setup1', ops=()):
    setup = types.SimpleNamespace(objectType='adsk::cam::Setup', name=name, attributes=_Attrs())
    for op in ops:
        op.parentSetup = setup
    setup.allOperations = _Coll(list(ops))
    return setup


def _fake_op(strategy='adaptive2d', tool_rows=None, op_rows=None, name='Adaptive1', setup=None):
    setup = setup or types.SimpleNamespace(name='Setup1', attributes=_Attrs())
    tool = types.SimpleNamespace(parameters=_Params(tool_rows if tool_rows is not None else [
        ('tool_diameter', '6 mm', 0.6), ('tool_numberOfFlutes', '4', 4), ('tool_fluteLength', '18 mm', 1.8),
        ('tool_bodyLength', '20 mm', 2.0), ('tool_number', '12', 12), ('tool_description', "'6mm 4FL flat'", '')]))
    return types.SimpleNamespace(
        objectType='adsk::cam::Operation', name=name, strategy=strategy, tool=tool, parentSetup=setup,
        parameters=_Params(op_rows if op_rows is not None else [
            ('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '6278 mm/min', 627.8),
            ('optimalLoad', '1.67 mm', 0.167), ('maximumStepdown', '15 mm', 1.5)]))


_PRESET_ROWS = [('tool_spindleSpeed', '12500.', 12500.0), ('tool_feedCutting', '62.in/min', 1574.8),
                ('tool_rampSpindleSpeed', '22000.', 22000.0), ('tool_feedRamp', 'tool_feedPlunge', 203.2),
                ('tool_stepover', '0.025in', 0.0635), ('tool_stepdown', '0.03in', 0.0762)]


class _Presets:
    """Tool.presets: add() copies the tool's values into a new preset, like Fusion."""
    def __init__(self):
        self.items = []

    def add(self):
        pr = types.SimpleNamespace(name='', parameters=_Params(list(_PRESET_ROWS)))
        self.items.append(pr)
        return pr

    def itemsByName(self, name):
        return [p for p in self.items if p.name.lower() == name.lower()]


def _cam_doc(name='Doc1'):
    cam = types.SimpleNamespace(is_cam=True, generated=[])
    cam.generateToolpath = lambda coll: cam.generated.extend(coll)
    return types.SimpleNamespace(products=types.SimpleNamespace(itemByProductType=lambda t: cam), cam=cam, name=name)


def _in_library(cam, tool, guid='T-1'):
    """Put the tool in the document tool library, where Fusion keeps what a preset is saved to."""
    tool.toJson = lambda: json.dumps({'guid': guid})
    library = types.SimpleNamespace(count=1, item=lambda i: tool, update=lambda t: True)
    if cam is not None:
        cam.documentToolLibrary = library
    return library


class _StuckParam(_Param):
    """A parameter Fusion accepts a write to without changing it."""
    @property
    def expression(self):
        return self._expr

    @expression.setter
    def expression(self, e):
        pass


# An op with stock-to-leave parameters (names as the mapping expects them).
_FINISH_ROWS = [
    ('tool_spindleSpeed', '18000 rpm', 18000), ('tool_feedCutting', '1500 mm/min', 150.0),
    ('optimalLoad', '0.5 mm', 0.05), ('maximumStepdown', '10 mm', 1.0),
    ('useStockToLeave', 'false', False), ('stockToLeave', '0.3 mm', 0.03), ('verticalStockToLeave', '0.2 mm', 0.02)]


# ----------------------------------------------------------------------- tests
class ParseQuantity(unittest.TestCase):
    def test_units(self):
        P = cam_mapping.parse_quantity
        self.assertAlmostEqual(P('1200 mm/min', 'feed'), 1200)
        self.assertAlmostEqual(P('50 in/min', 'feed'), 1270)
        self.assertAlmostEqual(P('0.25 in', 'len'), 6.35)
        self.assertAlmostEqual(P('6mm', 'len'), 6)
        self.assertAlmostEqual(P('1000 ft/min', 'speed'), 304.8)
        self.assertAlmostEqual(P('24000 rpm', 'rpm'), 24000)
        self.assertAlmostEqual(P('4', 'count'), 4)

    def test_not_literal(self):
        self.assertIsNone(cam_mapping.parse_quantity('tool_feedCutting * 0.5', 'feed'))
        self.assertIsNone(cam_mapping.parse_quantity('12', 'len'))       # length without a unit is ambiguous

    def test_internal_fallback(self):
        # feeds are stored in mm/min, lengths in cm (verified against a Fusion dump)
        params = {'tool_feedPlunge': ('tool_feedCutting * 0.5', 300.0)}
        self.assertAlmostEqual(cam_mapping.read_value(params, ['tool_feedPlunge'], 'feed'), 300.0)
        params = {'helicalRampDiameter': ('Math.max((tool_diameter - 2 * tool_cornerRadius) * 0.95; 1)', 0.904875)}
        self.assertAlmostEqual(cam_mapping.read_value(params, ['helicalRampDiameter'], 'len'), 9.04875)

    def test_fusion_number_formats(self):
        P = cam_mapping.parse_quantity
        self.assertAlmostEqual(P('16000.', 'rpm'), 16000)
        self.assertAlmostEqual(P('900mmpm', 'feed'), 900)
        self.assertAlmostEqual(P('62.in/min', 'feed'), 1574.8)
        self.assertAlmostEqual(P('1.2deg', 'deg'), 1.2)
        self.assertAlmostEqual(P('0.375in', 'len'), 9.525)


class BuildPayload(unittest.TestCase):
    def test_adaptive(self):
        op = _fake_op()
        p = cam_mapping.build_payload('adaptive2d', cam_mapping.params_to_dict(op.parameters),
                                      cam_mapping.params_to_dict(op.tool.parameters), 'Adaptive1')
        self.assertTrue(p['ok'])
        self.assertEqual(p['tool']['z'], 4)
        self.assertAlmostEqual(p['tool']['D'], 6)
        self.assertAlmostEqual(p['op']['ae'], 1.67)
        self.assertAlmostEqual(p['op']['fz'], 6278 / (24000 * 4), places=6)
        self.assertEqual(p['missing'], [])

    def _flutes(self, tool_json=None):
        rows = [('tool_diameter', '9.525 mm', 0.9525), ('tool_numberOfFlutes', '1', 1),
                ('tool_description', "'3 FLUTE 3/8\" FLAT'", '')]
        op = _fake_op(tool_rows=rows)
        return cam_mapping.build_payload('adaptive', cam_mapping.params_to_dict(op.parameters),
                                         cam_mapping.params_to_dict(op.tool.parameters), 'R2', tool_json=tool_json)['tool']['z']

    def test_flutes_trust_library_not_description(self):
        self.assertEqual(self._flutes(), 1)

    def test_flutes_from_tool_json_first(self):
        self.assertEqual(self._flutes('{"geometry": {"NOF": 3}}'), 3)
        self.assertEqual(self._flutes('not json'), 1)

    def test_slot_is_full_width(self):
        op = _fake_op()
        p = cam_mapping.build_payload('slot', cam_mapping.params_to_dict(op.parameters),
                                      cam_mapping.params_to_dict(op.tool.parameters))
        self.assertAlmostEqual(p['op']['ae'], 6)

    def _ae_max(self, dev_row=None, strategy='adaptive'):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '3000 mm/min', 300.0),
                ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5)] + ([dev_row] if dev_row else [])
        op = _fake_op(strategy, op_rows=rows)
        return cam_mapping.build_payload(strategy, cam_mapping.params_to_dict(op.parameters),
                                         cam_mapping.params_to_dict(op.tool.parameters))['op'].get('aeMax')

    def test_optimal_load_cap_fixed_deviation(self):
        self.assertAlmostEqual(self._ae_max(('loadDeviation', '0.6 mm', 0.06)), 5.34)     # 0.99*6 - 0.6

    def test_optimal_load_cap_relative_deviation(self):
        # "optimalLoad * 0.2" reads 0.2 mm at 1 mm load, so load + deviation = 1.2 * load
        self.assertAlmostEqual(self._ae_max(('loadDeviation', 'optimalLoad * 0.2', 0.02)), 4.95)   # 5.94/1.2

    def test_optimal_load_cap_unreadable_deviation(self):
        self.assertAlmostEqual(self._ae_max(), 4.74)                                        # (0.99-0.2)*6

    def test_no_cap_without_optimal_load(self):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '3000 mm/min', 300.0),
                ('stepover', '1 mm', 0.1), ('maximumStepdown', '5 mm', 0.5)]
        op = _fake_op('contour2d', op_rows=rows)
        p = cam_mapping.build_payload('contour2d', cam_mapping.params_to_dict(op.parameters),
                                      cam_mapping.params_to_dict(op.tool.parameters))
        self.assertNotIn('aeMax', p['op'])

    def test_ramp_payload(self):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '6000 mm/min', 600.0),
                ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5),
                ('tool_feedRamp', '300 mm/min', 30.0), ('tool_rampSpindleSpeed', '24000 rpm', 24000),
                ('rampAngle', '2deg', 2.0), ('helicalRampDiameter', '8 mm', 0.8), ('rampType', "'helix'", 'helix')]
        op = _fake_op('adaptive', op_rows=rows)
        p = cam_mapping.build_payload('adaptive', cam_mapping.params_to_dict(op.parameters),
                                      cam_mapping.params_to_dict(op.tool.parameters))
        self.assertEqual(p['rampSrc'], {'vf': 'tool_feedRamp', 'n': 'tool_rampSpindleSpeed', 'angle': 'rampAngle'})
        self.assertIsNone(p['ramp']['minDia'])
        self.assertAlmostEqual(p['ramp']['vf'], 300)
        self.assertAlmostEqual(p['ramp']['angle'], 2)
        self.assertAlmostEqual(p['ramp']['dia'], 8)
        self.assertEqual(p['ramp']['type'], 'helix')
        json.dumps(p)

    def test_refused(self):
        for s in ('drill', 'thread', 'parallel', 'some_new_thing'):
            p = cam_mapping.build_payload(s, {}, {})
            self.assertFalse(p['ok'])
            self.assertTrue(p['reason'])

    def test_bore_angle_not_writable_without_use_ramp_angle(self):
        tool = {'tool_diameter': ('6 mm', 0.6, True), 'tool_numberOfFlutes': ('2', 2, True)}
        base = {'tool_spindleSpeed': ('18000', 18000.0, True), 'tool_feedCutting': ('650mmpm', 650.0, True),
                'auto_holeTopDiameter': ('6.8', 6.8, False), 'plungeAngle': ('2deg', 2.0, True)}
        on = cam_mapping.build_payload('bore', dict(base, useAngle=('true', True, True)), tool)
        self.assertEqual(on['bore']['angleSrc'], 'plungeAngle')
        off = cam_mapping.build_payload('bore', dict(base, useAngle=('false', False, True)), tool)
        self.assertIsNone(off['bore']['angleSrc'])
        self.assertIsNone(off['bore']['angle'])                                # a pitch drives the helix then
        self.assertIsNone(off['bore']['pitch'])                                # ... and this bore has none to read
        pitched = cam_mapping.build_payload('bore', dict(base, useAngle=('false', False, True), threadPitch=('1', 0.1, True)), tool)
        self.assertAlmostEqual(pitched['bore']['pitch'], 1.0)                  # internal cm -> mm
        self.assertIsNone(on['bore']['pitch'])                                 # ignored while the angle drives it
        unknown = cam_mapping.build_payload('bore', base, tool)                # no useAngle parameter at all
        self.assertAlmostEqual(unknown['bore']['angle'], 2.0)
        self.assertIsNone(unknown['bore']['angleSrc'])                         # never write an angle we can't confirm is in use
        self.assertTrue(cam_mapping.build_payload('bore', dict(base, doMultiplePasses=('true', True, True)), tool)['bore']['multiPass'])
        grey = cam_mapping.build_payload('bore', dict(base, useAngle=('true', True, True), plungeAngle=('2deg', 2.0, False)), tool)
        self.assertIsNone(grey['bore']['angleSrc'])
        stock = cam_mapping.build_payload('bore', dict(base, useStockToLeave=('true', True, True), stockToLeave=('0.1mm', 0.01, True)), tool)
        self.assertAlmostEqual(stock['bore']['stock'], 0.1)

    def test_no_diameter(self):
        p = cam_mapping.build_payload('adaptive2d', {}, {})
        self.assertFalse(p['ok'])
        self.assertIn('diameter', p['reason'])


class RealFusionDump(unittest.TestCase):
    """Operations from a real djr_dump_cam_params run (Fusion 2706, the owner's Grid Vacuum
    Plate document), trimmed to the parameters the mapping uses. Guards the verified names."""
    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(__file__), 'fixtures', 'fusion_dump_ops.json')
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        cls.ops = {}
        for o in data['operations']:
            rows = lambda r: {n: (e, v, ed) for n, e, v, ed in r}
            cls.ops[o['name']] = cam_mapping.build_payload(o['strategy'], rows(o['operation']), rows(o['tool']), o['name'])

    def test_3d_adaptive(self):
        p = self.ops['R2 Rough - 3D Adaptive #12']
        self.assertTrue(p['ok'])
        self.assertAlmostEqual(p['tool']['D'], 9.525)
        self.assertEqual(p['tool']['z'], 3)
        self.assertAlmostEqual(p['op']['n'], 24000)
        self.assertAlmostEqual(p['op']['vf'], 7220)
        self.assertAlmostEqual(p['op']['ae'], 1.0)
        self.assertAlmostEqual(p['op']['ap'], 9.9241)
        self.assertAlmostEqual(p['op']['aeMax'], 8.572)                       # 0.99 D / 1.1
        self.assertEqual(p['src'], {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': 'optimalLoad', 'ap': 'maximumStepdown'})
        self.assertEqual(p['ramp']['type'], 'helix')
        self.assertAlmostEqual(p['ramp']['angle'], 1.2)
        self.assertAlmostEqual(p['ramp']['dia'], 9.04875)
        self.assertAlmostEqual(p['ramp']['minDia'], 4.7625)                   # Fusion may shrink the helix to this
        self.assertEqual(p['rampSrc']['angle'], 'rampAngle')
        self.assertAlmostEqual(p['ramp']['vf'], 275, places=3)                # "10.8268in/min"
        self.assertAlmostEqual(p['ramp']['n'], 16000)                         # "16000."
        self.assertEqual(p['stockSrc'], {'radial': 'stockToLeave', 'axial': 'verticalStockToLeave', 'flag': 'useStockToLeave'})
        self.assertAlmostEqual(p['stock']['radial'], 0.25)

    def test_contour_engagement_is_unknown(self):
        # maximumStepover / maximumStepdown are switched off on a single-pass contour
        p = self.ops['2D Contour7']
        self.assertIsNone(p['op']['ae'])
        self.assertIsNone(p['src']['ae'])
        self.assertIsNone(p['op']['ap'])
        self.assertAlmostEqual(p['op']['vf'], 1574.8)                         # "62.in/min"
        self.assertAlmostEqual(p['op']['n'], 12500)                           # "12500."

    def test_pocket_and_face(self):
        p = self.ops['Rough Channels - 2D Pocket #1']
        self.assertAlmostEqual(p['op']['ae'], 1.8)                            # tool_diameter * 0.6
        self.assertAlmostEqual(p['op']['vf'], 1800)
        self.assertEqual(p['ramp']['type'], 'profile')
        f = self.ops['Face Rough - BAP10 #14']
        self.assertAlmostEqual(f['op']['vf'], 1600)                           # "1600mmpm"
        self.assertEqual(f['src']['ae'], 'stepover')

    def test_bore(self):
        p = self.ops['Stud Seats 16H6 - Bore #12']
        self.assertTrue(p['ok'])
        self.assertEqual(p['kind'], 'bore')
        self.assertAlmostEqual(p['bore']['hole'], 12.0)                        # internal value is mm, not cm
        self.assertAlmostEqual(p['bore']['angle'], 3.0)
        self.assertEqual(p['bore']['angleSrc'], 'plungeAngle')
        self.assertTrue(p['bore']['finishing'])
        self.assertIsNone(p['bore']['through'])                                # not in the fixture: unknown, not "blind"
        self.assertAlmostEqual(p['bore']['finishStepover'], 0.15)
        self.assertEqual(p['bore']['stock'], 0.0)                              # Stock to Leave is off
        self.assertEqual(p['src'], {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': None, 'ap': None})
        self.assertEqual(p['missing'], [])
        self.assertIsNone(p['ramp'])                                           # the helix is the cut: no entry ramp
        self.assertEqual(p['rampSrc'], {})


class ReadSelection(unittest.TestCase):
    def setUp(self):
        _State.document, _State.selections = None, []

    def test_no_document(self):
        r = OptimizerCommand.read_selection()
        self.assertFalse(r['ok'])
        self.assertIn('No document', r['reason'])

    def test_not_cam(self):
        _State.document = types.SimpleNamespace(products=types.SimpleNamespace(itemByProductType=lambda t: None))
        self.assertIn('Manufacture', OptimizerCommand.read_selection()['reason'])

    def test_nothing_selected(self):
        _State.document = _cam_doc()
        self.assertIn('Select an operation', OptimizerCommand.read_selection()['reason'])

    def test_non_operation_selected(self):
        _State.document = _cam_doc()
        _State.selections = [types.SimpleNamespace(objectType='adsk::cam::Setup')]
        self.assertFalse(OptimizerCommand.read_selection()['ok'])

    def test_unsupported_operation(self):
        _State.document = _cam_doc()
        _State.selections = [_fake_op('drill')]
        r = OptimizerCommand.read_selection()
        self.assertFalse(r['ok'])
        self.assertIn('Drilling', r['reason'])

    def test_reads_and_stores_material(self):
        _State.document = _cam_doc()
        op = _fake_op()
        _State.selections = [op]
        r = OptimizerCommand.read_selection()
        self.assertTrue(r['ok'], r)
        self.assertIsNone(r['material'])
        self.assertTrue(OptimizerCommand.set_material('Aluminium (wrought)')['ok'])
        self.assertEqual(OptimizerCommand.read_selection()['material'], 'Aluminium (wrought)')
        json.dumps(r)  # the payload must serialize for sendInfoToHTML

    def test_broken_operation_does_not_raise(self):
        _State.document = _cam_doc()
        bad = types.SimpleNamespace(objectType='adsk::cam::Operation', name='Bad', strategy='adaptive2d', tool=None)
        _State.selections = [bad]
        self.assertFalse(OptimizerCommand.read_selection()['ok'])


class PaletteUrl(unittest.TestCase):
    def test_windows_path_has_no_backslashes(self):
        # v0.1.0 bug: Fusion showed ERR_INVALID_URL for file:///C:/%5CUsers%5C...
        p = 'C:\\Users\\me\\AppData\\Roaming\\Autodesk\\Autodesk Fusion 360\\API\\AddIns\\djr_cutoptimizer\\web\\index.html'
        self.assertEqual(palette_url(p),
                         'C:/Users/me/AppData/Roaming/Autodesk/Autodesk Fusion 360/API/AddIns/djr_cutoptimizer/web/index.html')

    def test_posix_path_unchanged(self):
        p = '/Users/me/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/djr_cutoptimizer/web/index.html'
        self.assertEqual(palette_url(p), p)


class ReadOps(unittest.TestCase):
    def setUp(self):
        _State.document, _State.selections = _cam_doc(), []

    def test_card_fields(self):
        _State.selections = [_fake_op()]
        r = OptimizerCommand.read_ops()
        self.assertTrue(r['ok'])
        p = r['ops'][0]
        self.assertEqual(p['toolNumber'], '12')
        self.assertEqual(p['toolDesc'], '6mm 4FL flat')
        self.assertEqual(p['strategyLabel'], '2D Adaptive')
        self.assertEqual(p['setup'], 'Setup1')

    def test_empty_selection_is_flagged(self):
        r = OptimizerCommand.read_ops()
        self.assertFalse(r['ok'])
        self.assertTrue(r['empty'])

    def test_setup_expands_to_its_operations(self):
        a, b, d = _fake_op(name='R1'), _fake_op('contour2d', name='F1'), _fake_op('drill', name='D1')
        setup = _fake_setup('Op1', [a, b, d])
        _State.selections = [setup]
        r = OptimizerCommand.read_ops()
        self.assertEqual([p['operation'] for p in r['ops']], ['R1', 'F1', 'D1'])
        self.assertEqual([p['ok'] for p in r['ops']], [True, True, False])
        self.assertIn('Drilling', r['ops'][2]['reason'])
        json.dumps(r)

    def test_op_and_its_setup_both_selected_is_deduplicated(self):
        a = _fake_op(name='R1')
        setup = _fake_setup('Op1', [a])
        _State.selections = [a, setup]
        self.assertEqual(len(OptimizerCommand.read_ops()['ops']), 1)

    def test_material_saved_on_every_setup(self):
        a, b = _fake_op(name='R1'), _fake_op(name='R2')
        s1, s2 = _fake_setup('S1', [a]), _fake_setup('S2', [b])
        _State.selections = [s1, s2]
        OptimizerCommand.read_ops()
        r = OptimizerCommand.set_material('Aluminium (wrought)', ['S1', 'S2'])
        self.assertTrue(r['ok'])
        self.assertEqual(sorted(r['setups']), ['S1', 'S2'])
        self.assertEqual([p['material'] for p in OptimizerCommand.read_ops()['ops']], ['Aluminium (wrought)'] * 2)


class PlanWrites(unittest.TestCase):
    SRC = {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': 'optimalLoad', 'ap': 'maximumStepdown'}
    STOCK = {'radial': 'stockToLeave', 'axial': 'verticalStockToLeave', 'flag': 'useStockToLeave'}

    def test_rough_writes_rpm_and_feed_only(self):
        w = cam_mapping.plan_writes(self.SRC, {'n': 17999.7, 'vf': 3456.9, 'pass': 'rough'}, 0.05, self.STOCK)
        self.assertEqual([(n, e) for n, e, _, _ in w],
                         [('tool_spindleSpeed', '17999 rpm'), ('tool_feedCutting', '3456 mm/min')])   # rounded down

    def test_rough_with_geometry(self):
        w = cam_mapping.plan_writes(self.SRC, {'n': 18000, 'vf': 3000, 'ae': 0.61234, 'ap': 12}, 0.05)
        self.assertIn(('optimalLoad', '0.6123 mm'), [(n, e) for n, e, _, _ in w])
        self.assertIn(('maximumStepdown', '12 mm'), [(n, e) for n, e, _, _ in w])

    def test_wall_finish_leaves_clearance_on_floor(self):
        w = {n: e for n, e, _, _ in cam_mapping.plan_writes(self.SRC, {'n': 18000, 'vf': 2000, 'pass': 'wall'}, 0.05, self.STOCK)}
        self.assertEqual(w['stockToLeave'], '0 mm')
        self.assertEqual(w['verticalStockToLeave'], '0.05 mm')
        self.assertEqual(w['useStockToLeave'], 'true')
        self.assertNotIn('optimalLoad', w)                  # finish passes never change the engagement

    def test_floor_finish_leaves_clearance_on_wall(self):
        w = {n: e for n, e, _, _ in cam_mapping.plan_writes(self.SRC, {'n': 18000, 'vf': 2000, 'pass': 'floor'}, 0.05, self.STOCK)}
        self.assertEqual(w['stockToLeave'], '0.05 mm')
        self.assertEqual(w['verticalStockToLeave'], '0 mm')

    def test_refuses_rather_than_half_apply(self):
        P = cam_mapping.plan_writes
        with self.assertRaises(ValueError):
            P(self.SRC, {'n': 18000, 'vf': 2000, 'pass': 'wall'}, 0.05, {'radial': None, 'axial': None})
        with self.assertRaises(ValueError):
            P(dict(self.SRC, ae=None), {'n': 18000, 'vf': 2000, 'ae': 1.0}, 0.05)
        with self.assertRaises(ValueError):
            P(self.SRC, {'n': 0, 'vf': 2000}, 0.05)
        with self.assertRaises(ValueError):
            P(self.SRC, {'n': 18000, 'vf': 2000, 'pass': 'chamfer'}, 0.05)
        with self.assertRaises(ValueError):
            P(self.SRC, {'n': 18000, 'vf': 2000, 'pass': 'wall'}, -1, self.STOCK)

    def test_bore_writes_rpm_feed_and_angle_only(self):
        src = {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': None, 'ap': None}
        w = cam_mapping.plan_writes(src, {'n': 18000, 'vf': 1234.5, 'pass': 'rough', 'boreAngle': 1.84567}, 0.05,
                                    {}, bore={'angleSrc': 'plungeAngle'})
        self.assertEqual([(n, e) for n, e, _, _ in w],
                         [('tool_spindleSpeed', '18000 rpm'), ('tool_feedCutting', '1234 mm/min'), ('plungeAngle', '1.846 deg')])
        with self.assertRaises(ValueError):                                    # never drop the angle silently
            cam_mapping.plan_writes(src, {'n': 18000, 'vf': 1000, 'boreAngle': 2}, 0.05, bore={'angleSrc': None})
        with self.assertRaises(ValueError):
            cam_mapping.plan_writes(src, {'n': 18000, 'vf': 1000, 'boreAngle': 40}, 0.05, bore={'angleSrc': 'plungeAngle'})

    def test_bore_finish_ticks_the_pass_before_its_stepover(self):
        src = {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': None, 'ap': None}
        fs = {'flag': 'doFinishingPasses', 'stepover': 'finishingStepover'}
        w = cam_mapping.plan_writes(src, {'n': 12231, 'vf': 1864, 'pass': 'rough', 'boreFinish': 0.2}, 0.05,
                                    {}, tool_d=6.35, bore={'finishing': False, 'finishSrc': fs})
        self.assertEqual([(n, e, k) for n, e, k, _ in w][2:],                  # the stepover is greyed out until the box is ticked
                         [('doFinishingPasses', 'true', 'bool'), ('finishingStepover', '0.2 mm', 'len')])
        with self.assertRaises(ValueError):                                    # never drop the finish pass silently
            cam_mapping.plan_writes(src, {'n': 12231, 'vf': 1864, 'boreFinish': 0.2}, 0.05, tool_d=6.35, bore={'finishing': False, 'finishSrc': None})
        with self.assertRaises(ValueError):                                    # ticked in Fusion since the panel read it: keep the user's stepover
            cam_mapping.plan_writes(src, {'n': 12231, 'vf': 1864, 'boreFinish': 0.2}, 0.05, tool_d=6.35, bore={'finishing': True, 'finishSrc': fs})
        with self.assertRaises(ValueError):                                    # rounds to 0 mm: not a finishing pass
            cam_mapping.plan_writes(src, {'n': 12231, 'vf': 1864, 'boreFinish': 0.00004}, 0.05, tool_d=6.35, bore={'finishing': False, 'finishSrc': fs})
        with self.assertRaises(ValueError):                                    # 2 mm on a 6.35 mm tool is a typo, not a finish
            cam_mapping.plan_writes(src, {'n': 12231, 'vf': 1864, 'boreFinish': 2}, 0.05, tool_d=6.35, bore={'finishing': False, 'finishSrc': fs})

    def test_optimal_load_over_fusion_limit_is_refused(self):
        with self.assertRaises(ValueError) as e:
            cam_mapping.plan_writes(self.SRC, {'n': 18000, 'vf': 3000, 'ae': 5.9}, 0.05, None, ae_max=5.34)
        self.assertIn('5.34 mm', str(e.exception))
        w = cam_mapping.plan_writes(self.SRC, {'n': 18000, 'vf': 3000, 'ae': 5.34}, 0.05, None, ae_max=5.34)
        self.assertIn(('optimalLoad', '5.34 mm'), [(n, x) for n, x, _, _ in w])

    def test_ramp_feed_and_speed(self):
        rs = {'vf': 'tool_feedRamp', 'n': 'tool_rampSpindleSpeed'}
        w = cam_mapping.plan_writes(self.SRC, {'n': 24000, 'vf': 6000, 'rampVf': 2504.9, 'rampN': 24000}, 0.05,
                                    None, None, rs)
        got = [(n, e) for n, e, _, _ in w]
        self.assertIn(('tool_feedRamp', '2504 mm/min'), got)                  # rounded down
        self.assertIn(('tool_rampSpindleSpeed', '24000 rpm'), got)
        # an operation without ramp parameters still gets its cutting feeds
        w = cam_mapping.plan_writes(self.SRC, {'n': 24000, 'vf': 6000, 'rampVf': 2504}, 0.05, None, None, {})
        self.assertEqual(len(w), 2)
        with self.assertRaises(ValueError):
            cam_mapping.plan_writes(self.SRC, {'n': 24000, 'vf': 6000, 'rampVf': 0}, 0.05, None, None, rs)

    def test_ramp_angle(self):
        rs = {'vf': 'tool_feedRamp', 'n': 'tool_rampSpindleSpeed', 'angle': 'rampAngle'}
        w = cam_mapping.plan_writes(self.SRC, {'n': 12000, 'vf': 2600, 'rampVf': 900, 'rampAngle': 3}, 0.05,
                                    None, None, rs)
        self.assertIn(('rampAngle', '3 deg', 'deg', 3), w)
        # no angle parameter (or greyed out): the rest is still written
        w = cam_mapping.plan_writes(self.SRC, {'n': 12000, 'vf': 2600, 'rampAngle': 3}, 0.05, None, None,
                                    {'vf': 'tool_feedRamp'})
        self.assertEqual(len(w), 2)
        for bad in (0, -1, 16, 'x'):
            with self.assertRaises(ValueError):
                cam_mapping.plan_writes(self.SRC, {'n': 12000, 'vf': 2600, 'rampAngle': bad}, 0.05, None, None, rs)
        self.assertTrue(cam_mapping.write_matches('deg', 3, '3 deg', 3.0))
        self.assertFalse(cam_mapping.write_matches('deg', 3, '1.2deg', 1.2))

    def test_ramp_angle_greyed_out(self):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '6000 mm/min', 600.0),
                ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5),
                ('tool_feedRamp', '300 mm/min', 30.0), ('rampAngle', '2deg', 2.0, False)]
        op = _fake_op('adaptive', op_rows=rows)
        p = cam_mapping.build_payload('adaptive', cam_mapping.params_to_dict(op.parameters),
                                      cam_mapping.params_to_dict(op.tool.parameters))
        self.assertIsNone(p['rampSrc']['angle'])
        self.assertAlmostEqual(p['ramp']['angle'], 2)

    def test_write_matches(self):
        M = cam_mapping.write_matches
        self.assertTrue(M('rpm', 18000, '18000 rpm', 18000))
        self.assertTrue(M('feed', 2000, '2000 mm/min', 200))
        self.assertTrue(M('feed', 2540, '100 in/min', None))
        self.assertFalse(M('feed', 2000, '200 mm/min', 20))
        self.assertTrue(M('len', 0.0, '0 mm', 0.0))
        self.assertFalse(M('len', 0.05, '0.5 mm', 0.05))
        self.assertTrue(M('bool', True, 'true', True))
        self.assertFalse(M('bool', True, 'false', False))


class Apply(unittest.TestCase):
    def setUp(self):
        _Param.refuse = set()
        _State.document = _cam_doc()
        OptimizerCommand._last_apply = []

    def _select(self, *ops):
        _State.selections = list(ops)
        r = OptimizerCommand.read_ops()
        self.assertTrue(r['ok'], r)
        return {p['operation']: p for p in r['ops']}

    def test_payload_has_sources_and_stock(self):
        p = self._select(_fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall'))['Wall']
        self.assertEqual(p['src']['ae'], 'optimalLoad')
        self.assertAlmostEqual(p['stock']['radial'], 0.3)
        self.assertEqual(p['stockSrc'], {'radial': 'stockToLeave', 'axial': 'verticalStockToLeave', 'flag': 'useStockToLeave'})
        json.dumps(p)

    def test_apply_wall_finish_and_revert(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._select(op)['Wall']
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400.6, 'pass': 'wall'}], 0.05)
        self.assertTrue(r['ok'], r)
        self.assertEqual(r['applied'], 1)
        self.assertTrue(r['generating'])
        self.assertEqual(_State.document.cam.generated, [op])
        P = op.parameters
        self.assertEqual(P.expr('tool_spindleSpeed'), '20000 rpm')
        self.assertEqual(P.expr('tool_feedCutting'), '2400 mm/min')
        self.assertEqual(P.expr('stockToLeave'), '0 mm')
        self.assertEqual(P.expr('verticalStockToLeave'), '0.05 mm')
        self.assertIs(P.itemByName('useStockToLeave').value.value, True)
        self.assertEqual(P.expr('optimalLoad'), '0.5 mm')        # engagement untouched
        # what it wrote, with the value each parameter held before
        w = {x['name']: x for x in r['results'][0]['written']}
        self.assertEqual((w['tool_spindleSpeed']['old'], w['tool_spindleSpeed']['new']), ('18000 rpm', '20000 rpm'))
        self.assertEqual((w['stockToLeave']['old'], w['stockToLeave']['new']), ('0.3 mm', '0 mm'))
        self.assertEqual((w['useStockToLeave']['old'], w['useStockToLeave']['new']), ('false', 'true'))

        rv = OptimizerCommand.revert()
        self.assertTrue(rv['ok'], rv)
        self.assertEqual(P.expr('tool_spindleSpeed'), '18000 rpm')
        self.assertEqual(P.expr('stockToLeave'), '0.3 mm')
        self.assertIs(P.itemByName('useStockToLeave').value.value, False)
        self.assertFalse(OptimizerCommand.revert()['ok'])        # nothing left to revert

    def test_apply_bore_writes_the_helix_angle(self):
        rows = [('tool_spindleSpeed', '18000', 18000.0), ('tool_feedCutting', '650mmpm', 650.0),
                ('auto_holeTopDiameter', '12.', 12.0), ('useAngle', 'true', True), ('plungeAngle', '2deg', 2.0),
                ('stockToLeave', '0.1mm', 0.01)]
        op = _fake_op('bore', op_rows=rows, name='Bore')
        p = self._select(op)['Bore']
        self.assertEqual(p['kind'], 'bore')
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 24000, 'vf': 3000.9, 'pass': 'rough', 'boreAngle': 2.75}], 0.05)
        self.assertTrue(r['ok'], r)
        P = op.parameters
        self.assertEqual(P.expr('tool_feedCutting'), '3000 mm/min')
        self.assertEqual(P.expr('plungeAngle'), '2.75 deg')
        self.assertEqual(P.expr('stockToLeave'), '0.1mm')                     # a bore's stock is never touched
        self.assertTrue(OptimizerCommand.revert()['ok'])
        self.assertEqual(P.expr('plungeAngle'), '2deg')

    def test_apply_bore_switches_on_the_finishing_pass(self):
        rows = [('tool_spindleSpeed', '12231 rpm', 12231.0), ('tool_feedCutting', '1864 mm/min', 1864.0),
                ('auto_holeTopDiameter', '10.', 10.0), ('useAngle', 'true', True), ('plungeAngle', '5.729 deg', 5.729),
                ('doFinishingPasses', 'false', False), ('finishingStepover', 'tool_diameter * 0.1', 0.0635)]
        op = _fake_op('bore', op_rows=rows, name='Counterbore')
        p = self._select(op)['Counterbore']
        self.assertEqual(p['bore']['finishSrc'], {'flag': 'doFinishingPasses', 'stepover': 'finishingStepover'})
        self.assertIs(p['bore']['finishing'], False)
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 12231, 'vf': 1864, 'pass': 'rough', 'boreFinish': 0.2}], 0.05)
        self.assertTrue(r['ok'], r)
        P = op.parameters
        self.assertIs(P.itemByName('doFinishingPasses').value.value, True)
        self.assertEqual(P.expr('finishingStepover'), '0.2 mm')
        self.assertTrue(OptimizerCommand.revert()['ok'])
        self.assertIs(P.itemByName('doFinishingPasses').value.value, False)
        self.assertEqual(P.expr('finishingStepover'), 'tool_diameter * 0.1')

    def test_apply_refuses_optimal_load_over_99_percent(self):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '3000 mm/min', 300.0),
                ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5), ('loadDeviation', '0.6 mm', 0.06)]
        op = _fake_op('adaptive', op_rows=rows, name='Adaptive')
        p = self._select(op)['Adaptive']
        self.assertAlmostEqual(p['op']['aeMax'], 5.34)
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 24000, 'vf': 3000, 'pass': 'rough', 'ae': 6.0}], 0.05)
        self.assertEqual(r['applied'], 0)
        self.assertIn('99 %', r['results'][0]['reason'])
        self.assertEqual(op.parameters.expr('optimalLoad'), '1 mm')               # nothing written
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '24000 rpm')

    def test_apply_writes_ramp_feed(self):
        rows = [('tool_spindleSpeed', '20000 rpm', 20000), ('tool_feedCutting', '3000 mm/min', 300.0),
                ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5),
                ('tool_feedRamp', '300 mm/min', 30.0), ('tool_rampSpindleSpeed', '18000 rpm', 18000),
                ('rampAngle', '2deg', 2.0)]
        op = _fake_op('adaptive', op_rows=rows, name='Adaptive')
        p = self._select(op)['Adaptive']
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 24000, 'vf': 6000, 'pass': 'rough',
                                     'rampVf': 2500.7, 'rampN': 24000, 'rampAngle': 3}], 0.05)
        self.assertTrue(r['ok'], r)
        self.assertEqual(op.parameters.expr('tool_feedRamp'), '2500 mm/min')
        self.assertEqual(op.parameters.expr('rampAngle'), '3 deg')
        self.assertEqual(op.parameters.expr('tool_rampSpindleSpeed'), '24000 rpm')
        OptimizerCommand.revert()
        self.assertEqual(op.parameters.expr('tool_feedRamp'), '300 mm/min')
        self.assertEqual(op.parameters.expr('rampAngle'), '2deg')

    def _preset_op(self):
        op = _fake_op('adaptive', name='Adaptive')
        op.tool.presets = _Presets()
        op.toolPreset = None
        in_lib = _in_library(None, op.tool)                  # before reading: the guid is part of the fp
        cards = self._select(op)
        _State.document.cam.documentToolLibrary = in_lib
        return op, cards['Adaptive']

    def test_save_preset_and_assign(self):
        op, p = self._preset_op()
        r = OptimizerCommand.save_preset({'id': p['id'], 'name': 'djr 6061 rough', 'assign': True,
                                          'values': {'n': 24000, 'vf': 6213.7, 'rampN': 24000, 'rampVf': 2504.5, 'ae': 0.4827}})
        self.assertTrue(r['ok'], r)
        self.assertTrue(r['created'])
        self.assertTrue(r['assigned'])
        pr = op.tool.presets.items[0]
        self.assertEqual(pr.name, 'djr 6061 rough')
        self.assertEqual(pr.parameters.expr('tool_feedCutting'), '6213 mm/min')
        self.assertEqual(pr.parameters.expr('tool_feedRamp'), '2504 mm/min')
        self.assertEqual(pr.parameters.expr('tool_stepover'), '0.4827 mm')
        self.assertEqual(pr.parameters.expr('tool_stepdown'), '0.03in')            # not given: untouched
        self.assertIs(op.toolPreset, pr)
        # saving again under the same name updates it instead of adding another
        r = OptimizerCommand.save_preset({'id': p['id'], 'name': 'DJR 6061 rough', 'values': {'n': 20000, 'vf': 5000}})
        self.assertTrue(r['ok'], r)
        self.assertEqual(len(op.tool.presets.items), 1)
        self.assertEqual(pr.parameters.expr('tool_spindleSpeed'), '20000 rpm')

    def test_save_preset_refusals(self):
        op, p = self._preset_op()
        self.assertFalse(OptimizerCommand.save_preset({'id': p['id'], 'name': '', 'values': {'n': 1, 'vf': 1}})['ok'])
        self.assertFalse(OptimizerCommand.save_preset({'id': p['id'], 'name': 'x', 'values': {'n': 0, 'vf': 1}})['ok'])
        self.assertFalse(OptimizerCommand.save_preset({'id': 'nope', 'name': 'x', 'values': {'n': 1, 'vf': 1}})['ok'])
        del op.tool.presets
        r = OptimizerCommand.save_preset({'id': p['id'], 'name': 'x', 'values': {'n': 1, 'vf': 1}})
        self.assertIn('presets', r['reason'])

    def test_failed_write_puts_the_op_back(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._select(op)['Wall']
        _Param.refuse = {'0.05 mm'}                                  # Fusion refuses the last write
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400, 'pass': 'wall'}], 0.05)
        self.assertFalse(r['ok'])
        self.assertIn('Fusion refused verticalStockToLeave', r['results'][0]['reason'])
        self.assertIn('Put back', r['results'][0]['reason'])
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '18000 rpm')
        self.assertEqual(op.parameters.expr('stockToLeave'), '0.3 mm')
        self.assertIs(op.parameters.itemByName('useStockToLeave').value.value, False)
        self.assertEqual(_State.document.cam.generated, [])

    def test_locked_parameter_is_reported(self):
        rows = [r for r in _FINISH_ROWS if r[0] != 'tool_feedCutting'] + [('tool_feedCutting', '1500 mm/min', 150.0, False)]
        op = _fake_op('adaptive2d', op_rows=rows, name='R')
        p = self._select(op)['R']
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400}], 0.05)
        self.assertFalse(r['ok'])
        self.assertIn('editable', r['results'][0]['reason'])
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '18000 rpm')

    def test_finish_without_stock_params_is_refused_but_others_apply(self):
        rough = _fake_op('adaptive2d', name='Rough')                 # default rows: no stock params
        wall = _fake_op('contour2d', name='Wall')
        ps = self._select(rough, wall)
        r = OptimizerCommand.apply([{'id': ps['Rough']['id'], 'n': 20000, 'vf': 5000, 'pass': 'rough'},
                                    {'id': ps['Wall']['id'], 'n': 20000, 'vf': 2000, 'pass': 'wall'}], 0.05)
        self.assertEqual(r['applied'], 1)
        self.assertEqual(r['failed'], 1)
        self.assertIn('stock-to-leave', r['results'][1]['reason'])
        self.assertEqual(rough.parameters.expr('tool_spindleSpeed'), '20000 rpm')
        self.assertEqual(wall.parameters.expr('tool_spindleSpeed'), '24000 rpm')

    def test_unknown_op_and_bad_input(self):
        self._select(_fake_op())
        r = OptimizerCommand.apply([{'id': 'nope␟gone', 'n': 1, 'vf': 1}], 0.05)
        self.assertIn('not found', r['results'][0]['reason'])
        self.assertFalse(OptimizerCommand.apply([], 0.05)['ok'])
        self.assertFalse(OptimizerCommand.apply(None, 0.05)['ok'])

    def test_bridge_actions(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._select(op)['Wall']
        args = types.SimpleNamespace(action='apply', returnData='',
                                     data=json.dumps({'items': [{'id': p['id'], 'n': 19000, 'vf': 2000, 'pass': 'floor'}], 'clearance': 0.05}))
        OptimizerCommand.onHTML(args)
        self.assertTrue(json.loads(args.returnData)['ok'])
        self.assertEqual(op.parameters.expr('stockToLeave'), '0.05 mm')
        args = types.SimpleNamespace(action='revert', returnData='', data='')
        OptimizerCommand.onHTML(args)
        self.assertTrue(json.loads(args.returnData)['ok'])
        self.assertEqual(op.parameters.expr('stockToLeave'), '0.3 mm')


_RAMP_ROWS = [('tool_spindleSpeed', '20000 rpm', 20000), ('tool_feedCutting', '62.in/min', 1574.8),
              ('optimalLoad', '1 mm', 0.1), ('maximumStepdown', '15 mm', 1.5),
              ('tool_feedRamp', 'tool_feedPlunge', 250.0), ('tool_rampSpindleSpeed', '18000 rpm', 18000),
              ('rampAngle', '2deg', 2.0), ('rampType', "'helix'", 'helix'),
              ('helicalRampDiameter', 'Math.max(tool_diameter * 0.95, tool_diameter * 0.25)', 0.57),
              ('minimumRampDiameter', '4 mm', 0.4)]


class ApplySafety(unittest.TestCase):
    """What Apply may overwrite, which operation it hits, and whether Revert really went back."""
    def setUp(self):
        _Param.refuse = set()
        _State.document = _cam_doc()
        OptimizerCommand._last_apply, OptimizerCommand._last_apply_doc = [], None

    def _read(self, *sel):
        _State.selections = list(sel)
        r = OptimizerCommand.read_ops()
        self.assertTrue(r['ok'], r)
        return r['ops']

    # ---- item 2: deliberate values
    def test_keep_stock_leaves_a_negative_stock_to_leave_alone(self):
        rows = [r for r in _FINISH_ROWS if r[0] != 'stockToLeave'] + [('stockToLeave', '-0.02 mm', -0.002)]
        op = _fake_op('contour2d', op_rows=rows, name='Wall')
        p = self._read(op)[0]
        self.assertAlmostEqual(p['stock']['radial'], -0.02)          # the panel warns from this
        self.assertIs(p['stockOn'], False)
        r = OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400, 'pass': 'wall', 'keepStock': True}], 0.05)
        self.assertTrue(r['ok'], r)
        self.assertEqual(op.parameters.expr('stockToLeave'), '-0.02 mm')
        self.assertEqual(op.parameters.expr('verticalStockToLeave'), '0.2 mm')
        self.assertIs(op.parameters.itemByName('useStockToLeave').value.value, False)
        self.assertEqual([w['name'] for w in r['results'][0]['written']], ['tool_spindleSpeed', 'tool_feedCutting'])

    def test_linked_parameters_are_flagged_and_plain_numbers_are_not(self):
        p = self._read(_fake_op('adaptive', op_rows=list(_RAMP_ROWS), name='R'))[0]
        # '62.in/min' and '2deg' are numbers; a parameter name or a formula is a link
        self.assertEqual(p['linked'], {'tool_feedRamp': 'tool_feedPlunge',
                                       'helicalRampDiameter': 'Math.max(tool_diameter * 0.95, tool_diameter * 0.25)'})
        for plain in ('16000.', '1.in/min', '0.25mm', '-0.02 mm', '2deg', 'true', '', None):
            self.assertFalse(cam_mapping.is_linked(plain), plain)

    def test_linked_ramp_feed_in_the_real_dump(self):
        path = os.path.join(os.path.dirname(__file__), 'fixtures', 'fusion_dump_ops.json')
        with open(path, encoding='utf-8') as f:
            ops = json.load(f)['operations']
        linked = [cam_mapping.build_payload(o['strategy'], {r[0]: tuple(r[1:]) for r in o['operation']},
                                            {r[0]: tuple(r[1:]) for r in o['tool']}).get('linked', {})
                  for o in ops]
        self.assertIn('tool_feedPlunge', [d.get('tool_feedRamp') for d in linked])
        # a stepover Fusion has switched off is never written, so it is never flagged
        self.assertFalse(any('stepover' in d for d in linked))

    # ---- item 3: two operations with one name
    def _two_finishes(self, with_ids):
        a = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Finish')
        b = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Finish')
        if with_ids:
            a.operationId, b.operationId = 7, 9
        setup = _fake_setup('Op1', [a, b])
        _State.document.cam.allOperations = _Coll([a, b])
        return a, b, setup

    def test_same_named_operations_both_show_and_apply_hits_the_one_asked_for(self):
        for with_ids in (True, False):                       # Fusion's operationId, then the index fallback
            with self.subTest(operationId=with_ids):
                a, b, setup = self._two_finishes(with_ids)
                ps = self._read(setup)
                self.assertEqual([p['operation'] for p in ps], ['Finish', 'Finish'])
                self.assertEqual(len({p['id'] for p in ps}), 2)
                self.assertEqual(len(self._read(a, b, setup)), 2)            # still deduplicated
                OptimizerCommand._ops = {}                   # cache gone: found again by id, not by name
                r = OptimizerCommand.apply([{'id': ps[1]['id'], 'n': 21000, 'vf': 1800, 'pass': 'rough'}], 0.05)
                self.assertTrue(r['ok'], r)
                self.assertEqual(a.parameters.expr('tool_spindleSpeed'), '18000 rpm')
                self.assertEqual(b.parameters.expr('tool_spindleSpeed'), '21000 rpm')

    def test_an_old_setup_and_name_id_finds_nothing_rather_than_a_namesake(self):
        a, b, setup = self._two_finishes(True)
        self._read(setup)
        r = OptimizerCommand.apply([{'id': 'Op1␟Finish', 'n': 21000, 'vf': 1800, 'pass': 'rough'}], 0.05)
        self.assertEqual(r['applied'], 0)
        self.assertIn('not found', r['results'][0]['reason'])

    # ---- item 4: revert is checked
    def test_revert_reports_each_parameter_that_did_not_go_back(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._read(op)[0]
        self.assertTrue(OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400, 'pass': 'wall'}], 0.05)['ok'])
        _Param.refuse = {'0.3 mm'}                                           # Fusion refuses one restore
        stuck = op.parameters.itemByName('tool_feedCutting')                 # and silently ignores another
        stuck.__class__, stuck.value.value = _StuckParam, 2400.0
        r = OptimizerCommand.revert()
        self.assertFalse(r['ok'], r)
        self.assertEqual((r['reverted'], r['failed']), (0, 1))
        problems = ' | '.join(r['results'][0]['problems'])
        self.assertIn('stockToLeave', problems)
        self.assertIn('tool_feedCutting should be back at “1500 mm/min” but reads “2400 mm/min”', problems)
        self.assertNotIn('tool_spindleSpeed', problems)
        back = {w['name']: (w['old'], w['new']) for w in r['results'][0]['written']}
        self.assertEqual(back['tool_spindleSpeed'], ('20000 rpm', '18000 rpm'))
        self.assertEqual(back['useStockToLeave'], ('true', 'false'))
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '18000 rpm')

    def test_revert_is_refused_in_another_document(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._read(op)[0]
        first = _State.document
        self.assertTrue(OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400, 'pass': 'rough'}], 0.05)['ok'])
        _State.document = _cam_doc('Other part')
        r = OptimizerCommand.revert()
        self.assertFalse(r['ok'])
        self.assertTrue(r['wrongDocument'])
        self.assertIn('Doc1', r['reason'])
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '20000 rpm')      # untouched
        self.assertEqual(_State.document.cam.generated, [])
        _State.document = first                                                     # back in the right one
        self.assertTrue(OptimizerCommand.revert()['ok'])
        self.assertEqual(op.parameters.expr('tool_spindleSpeed'), '18000 rpm')

    def test_a_saved_document_is_known_by_its_file_id_not_its_versioned_name(self):
        op = _fake_op('contour2d', op_rows=list(_FINISH_ROWS), name='Wall')
        p = self._read(op)[0]
        _State.document.dataFile = types.SimpleNamespace(id='urn:lineage:1')
        _State.document.name = 'Part v3'
        self.assertTrue(OptimizerCommand.apply([{'id': p['id'], 'n': 20000, 'vf': 2400, 'pass': 'rough'}], 0.05)['ok'])
        _State.document.name = 'Part v4'                                            # saved since
        self.assertTrue(OptimizerCommand.revert()['ok'])

    # ---- item 6: the helix model sets the ramp helix diameters
    def test_helix_diameters_are_written_only_when_sent_and_revert(self):
        op = _fake_op('adaptive', op_rows=list(_RAMP_ROWS), name='R')              # D 6, helix 5.7, minimum 4
        p = self._read(op)[0]
        self.assertEqual(p['rampDiaSrc'], {'dia': 'helicalRampDiameter', 'minDia': 'minimumRampDiameter'})
        item = {'id': p['id'], 'n': 24000, 'vf': 6000, 'pass': 'rough', 'rampVf': 2000}
        r = OptimizerCommand.apply([item], 0.05)                                    # not sent: untouched
        self.assertTrue(r['ok'], r)
        self.assertEqual(op.parameters.expr('minimumRampDiameter'), '4 mm')
        r = OptimizerCommand.apply([dict(item, rampDia=5.7, rampMinDia=3)], 0.05)
        self.assertTrue(r['ok'], r)
        self.assertEqual(op.parameters.expr('helicalRampDiameter'), '5.7 mm')
        self.assertEqual(op.parameters.expr('minimumRampDiameter'), '3 mm')
        w = {x['name']: x for x in r['results'][0]['written']}
        self.assertEqual(w['minimumRampDiameter']['old'], '4 mm')
        self.assertEqual(w['helicalRampDiameter']['old'], 'Math.max(tool_diameter * 0.95, tool_diameter * 0.25)')
        self.assertTrue(OptimizerCommand.revert()['ok'])
        self.assertEqual(op.parameters.expr('helicalRampDiameter'), 'Math.max(tool_diameter * 0.95, tool_diameter * 0.25)')
        self.assertEqual(op.parameters.expr('minimumRampDiameter'), '4 mm')

    def test_helix_diameter_write_order_and_guards(self):
        src = {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting'}
        dia_src = {'dia': 'helicalRampDiameter', 'minDia': 'minimumRampDiameter'}
        item = {'n': 24000, 'vf': 6000, 'pass': 'rough'}
        names = lambda it, **kw: [w[0] for w in cam_mapping.plan_writes(src, dict(item, **it), 0.05, **kw)][2:]
        # the welded ramp: helix 15 (minimum 12) down to 6.03 (minimum 3.18). The minimum goes
        # first, or the helix would for a moment be under its own minimum.
        self.assertEqual(names({'rampDia': 6.03, 'rampMinDia': 3.18}, tool_d=6.35, ramp={'dia': 15, 'minDia': 12},
                               ramp_dia_src=dia_src), ['minimumRampDiameter', 'helicalRampDiameter'])
        # a wider helix goes in before its minimum
        self.assertEqual(names({'rampDia': 12, 'rampMinDia': 7.5}, tool_d=6, ramp={'dia': 5, 'minDia': 3},
                               ramp_dia_src=dia_src), ['helicalRampDiameter', 'minimumRampDiameter'])
        self.assertEqual(names({'rampMinDia': 3}, tool_d=6, ramp={'dia': 5.7, 'minDia': 4}, ramp_dia_src=dia_src),
                         ['minimumRampDiameter'])
        bad = [({'rampDia': 5, 'rampMinDia': 5.5}, dia_src),          # minimum above the helix
               ({'rampMinDia': 6}, dia_src),                          # minimum above the helix Fusion holds
               ({'rampDia': 40}, dia_src),                            # over 4 x D: a typo
               ({'rampDia': 3.18}, dia_src),                          # under the minimum Fusion holds (4)
               ({'rampDia': 0}, dia_src),
               ({'rampDia': 5.7, 'rampMinDia': 3}, {'dia': None, 'minDia': None})]   # Fusion has the fields switched off
        for it, ds in bad:
            with self.assertRaises(ValueError, msg=it):
                cam_mapping.plan_writes(src, dict(item, **it), 0.05, tool_d=6, ramp={'dia': 5.7, 'minDia': 4}, ramp_dia_src=ds)

    # ---- item 7: flute count against the description
    def test_flute_mismatch_is_flagged_but_the_library_count_stays(self):
        rows = [('tool_diameter', '9.525 mm', 0.9525), ('tool_numberOfFlutes', '1', 1),
                ('tool_description', "'3 FLUTE 3/8\" FLAT'", '')]
        p = self._read(_fake_op('adaptive', tool_rows=rows, name='R'))[0]
        self.assertEqual(p['tool']['z'], 1)
        self.assertEqual(p['fluteMismatch'], {'stored': 1, 'described': 3})
        self.assertNotIn('fluteMismatch', self._read(_fake_op(name='R'))[0])        # '6mm 4FL flat', 4 stored

    def test_flutes_in_description(self):
        said = cam_mapping.flutes_in_description
        for text, z in (('3 FLUTE 1/4" FLAT END MILL', 3), ('3-FLUTE', 3), ('6mm 4FL flat', 4), ('2 flutes', 2),
                        ('1/4" FLAT END MILL', None), ('D12 FL20', None), ('3/8 FLAT', None), ('0.5 FL', None),
                        ('2FL or 3FL', None), ('12 FLAT', None), (None, None)):
            self.assertEqual(said(text), z, text)

    # ---- item 5: one depth of cut
    def test_single_depth_is_flagged_and_its_depth_is_never_guessed(self):
        rows = [('tool_spindleSpeed', '24000 rpm', 24000), ('tool_feedCutting', '3000 mm/min', 300.0),
                ('optimalLoad', '1 mm', 0.1), ('doMultipleDepths', 'false', False),
                ('maximumStepdown', '6 mm', 0.6, False), ('topHeight_value', '0 mm', 0.0), ('bottomHeight_value', '-9 mm', -0.9)]
        p = self._read(_fake_op('adaptive2d', op_rows=rows, name='P'))[0]
        self.assertTrue(p['singleDepth'])
        self.assertIsNone(p['op']['ap'])
        self.assertIsNone(p['src']['ap'])
        self.assertFalse(self._read(_fake_op(name='R'))[0]['singleDepth'])


class Profiles(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(profiles.load(d), {})
            items = {'LemonTart 6061': {'limits': {'Fmax': 30, 'slopeMax': 2.5}, 'usePow': True}}
            profiles.save(items, d)
            self.assertEqual(profiles.load(d), items)

    def test_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            with open(profiles.profiles_path(d), 'w') as f:
                f.write('{nope')
            self.assertEqual(profiles.load(d), {})


_SMALL_TOOL = [('tool_diameter', '2 mm', 0.2), ('tool_numberOfFlutes', '2', 2)]


def _doc_with(name, *ops):
    doc = _cam_doc(name)
    _fake_setup('Setup1', ops)
    doc.cam.allOperations = _Coll(list(ops))
    return doc


class _Base(unittest.TestCase):
    def setUp(self):
        _Param.refuse = set()
        _State.document, _State.selections = None, []
        C = OptimizerCommand
        C._ops, C._setups, C._last_apply, C._last_apply_doc = {}, {}, [], None

    def read(self, doc, *ops):
        _State.document, _State.selections = doc, list(ops)
        r = OptimizerCommand.read_ops()
        self.assertTrue(r['ok'], r)
        return r

    @staticmethod
    def item(p, echo=True, **kw):
        d = dict(id=p['id'], n=20000, vf=5000, **kw)
        if echo:
            d.update(doc=p['doc'], fp=p['fp'])
        return d

    @staticmethod
    def speeds(op):
        return (op.parameters.expr('tool_spindleSpeed'), op.parameters.expr('tool_feedCutting'))


ORIGINAL = ('24000 rpm', '6278 mm/min')


class Fingerprint(_Base):
    """Feeds are only written to the document, tool and cut they were computed for."""
    def test_payload_carries_doc_and_fp(self):
        op = _fake_op()
        r = self.read(_doc_with('A', op), op)
        p = r['ops'][0]
        self.assertIsInstance(p['fp'], str)
        self.assertTrue(p['doc'] and p['doc'] == r['doc'])
        op.parameters.itemByName('tool_spindleSpeed').expression = '9000 rpm'
        again = self.read(_State.document, op)['ops'][0]
        self.assertEqual((again['fp'], again['doc']), (p['fp'], p['doc']))     # rpm isn't part of it

    def test_two_untitled_documents_have_different_keys(self):
        a, b = _fake_op(), _fake_op()
        ka = self.read(_doc_with('Untitled', a), a)['doc']
        kb = self.read(_doc_with('Untitled', b), b)['doc']
        self.assertNotEqual(ka, kb)

    def test_a_new_wrapper_of_the_same_document_is_the_same_document(self):
        class Wrapper:
            def __init__(self, d):
                self._d = d

            def __getattr__(self, n):
                return getattr(self._d, n)

            def __eq__(self, other):
                return isinstance(other, Wrapper) and other._d is self._d
        op = _fake_op()
        d = _doc_with('Untitled', op)
        p = self.read(Wrapper(d), op)['ops'][0]
        _State.document = Wrapper(d)
        self.assertEqual(OptimizerCommand.apply([self.item(p)], 0.05)['applied'], 1)

    def test_apply_refused_in_another_document(self):
        for echo in (True, False):
            with self.subTest(echo=echo):
                self.setUp()
                a, b = _fake_op(), _fake_op(tool_rows=_SMALL_TOOL)
                A, B = _doc_with('Untitled', a), _doc_with('Untitled', b)
                p = self.read(A, a)['ops'][0]
                _State.document, _State.selections = B, []
                r = OptimizerCommand.apply([self.item(p, echo)], 0.05)
                self.assertFalse(r['ok'])
                self.assertIn('another document', r['reason'])
                self.assertEqual((self.speeds(a), self.speeds(b)), (ORIGINAL, ORIGINAL))
                a.isValid = False                                             # A closed
                self.assertFalse(OptimizerCommand.apply([self.item(p, echo)], 0.05)['ok'])
                self.assertEqual(self.speeds(b), ORIGINAL)

    def test_cached_operation_of_another_document_is_never_written(self):
        a, b = _fake_op(), _fake_op()
        A, B = _doc_with('A', a), _doc_with('B', b)
        p = self.read(A, a)['ops'][0]
        _State.document = B
        OptimizerCommand.apply([dict(self.item(p), doc=_doc_key(B))], 0.05)
        self.assertEqual(self.speeds(a), ORIGINAL)

    def test_apply_refused_when_the_tool_or_cut_changed(self):
        def swap_tool(op):
            op.tool = types.SimpleNamespace(parameters=_Params(list(_SMALL_TOOL)))

        def deeper(op):
            op.parameters.itemByName('maximumStepdown').expression = '18 mm'
        for change in (swap_tool, deeper):
            for echo in (True, False):
                with self.subTest(change=change.__name__, echo=echo):
                    self.setUp()
                    a, b = _fake_op(name='one'), _fake_op(name='two')
                    A = _doc_with('A', a, b)
                    pa, pb = self.read(A, a, b)['ops']
                    change(a)
                    r = OptimizerCommand.apply([self.item(pa, echo), self.item(pb, echo)], 0.05)
                    self.assertIn('changed in Fusion', r['results'][0]['reason'])
                    self.assertEqual(self.speeds(a), ORIGINAL)
                    self.assertEqual(self.speeds(b), ('20000 rpm', '5000 mm/min'))
                    # still refused on a second try: the refused apply didn't remember the new state
                    self.assertEqual(OptimizerCommand.apply([self.item(pa, echo)], 0.05)['applied'], 0)

    def test_preset_and_material_refused_in_another_document(self):
        a, b = _fake_op(), _fake_op()
        a.tool.presets, b.tool.presets = _Presets(), _Presets()
        A, B = _doc_with('A', a), _doc_with('B', b)
        p = self.read(A, a)['ops'][0]
        _State.document = B
        for extra in ({'doc': p['doc'], 'fp': p['fp']}, {}):
            r = OptimizerCommand.save_preset(dict(extra, id=p['id'], name='x', values={'n': 20000, 'vf': 5000}))
            self.assertFalse(r['ok'])
            self.assertIn('another document', r['reason'])
        args = types.SimpleNamespace(action='setMaterial', returnData='',
                                     data=json.dumps({'material': 'Steel', 'setups': ['Setup1'], 'doc': p['doc']}))
        OptimizerCommand.onHTML(args)
        self.assertIn('another document', json.loads(args.returnData)['reason'])
        self.assertEqual(OptimizerCommand.set_material('Steel', ['Setup1'])['ok'], False)
        self.assertEqual((a.parentSetup.attributes.store, b.parentSetup.attributes.store), ({}, {}))
        self.assertEqual(len(a.tool.presets.items) + len(b.tool.presets.items), 0)

    def test_preset_refused_when_the_tool_changed(self):
        a = _fake_op()
        a.tool.presets = _Presets()
        p = self.read(_doc_with('A', a), a)['ops'][0]
        a.tool = types.SimpleNamespace(parameters=_Params(list(_SMALL_TOOL)), presets=_Presets())
        r = OptimizerCommand.save_preset({'id': p['id'], 'name': 'x', 'doc': p['doc'], 'fp': p['fp'],
                                          'values': {'n': 20000, 'vf': 5000}})
        self.assertIn('changed in Fusion', r['reason'])
        self.assertEqual(a.tool.presets.items, [])

    def test_preset_needs_a_flute_count(self):
        a = _fake_op(tool_rows=[('tool_diameter', '6 mm', 0.6)])
        a.tool.presets = _Presets()
        doc = _doc_with('A', a)
        _in_library(doc.cam, a.tool)
        p = self.read(doc, a)['ops'][0]
        item = {'id': p['id'], 'name': 'x', 'doc': p['doc'], 'fp': p['fp'], 'values': {'n': 20000, 'vf': 5000}}
        for bad in ({}, {'z': 0}, {'z': True}):
            r = OptimizerCommand.save_preset(dict(item, **bad))
            self.assertFalse(r['ok'], bad)
            self.assertIn('flute', r['reason'])
        self.assertTrue(OptimizerCommand.save_preset(dict(item, z=3))['ok'])


class _Boom:
    @property
    def count(self):
        return 1

    def item(self, i):
        raise RuntimeError('InternalValidationError')


class BatchAndRevert(_Base):
    def two(self):
        a, b = _fake_op(name='one'), _fake_op(name='two')
        A = _doc_with('A', a, b)
        ps = self.read(A, a, b)['ops']
        return A, a, b, ps

    def test_an_exception_on_one_op_leaves_the_others_applied_and_revertible(self):
        for bad in (0, 1):
            with self.subTest(bad=bad):
                self.setUp()
                A, a, b, ps = self.two()
                ops = [a, b]
                ops[bad].parameters = _Boom()
                good = ops[1 - bad]
                r = OptimizerCommand.apply([self.item(x) for x in ps], 0.05)
                self.assertTrue(r['ok'], r)
                self.assertEqual((r['applied'], r['failed'], r['canRevert']), (1, 1, True))
                self.assertIn('InternalValidationError', r['results'][bad]['reason'])
                self.assertEqual(A.cam.generated, [good])
                self.assertTrue(OptimizerCommand.revert()['ok'])
                self.assertEqual(self.speeds(good), ORIGINAL)

    def test_an_exception_after_writing_restores_that_op(self):
        A, a, b, ps = self.two()
        real_write = OptimizerCommand._write_one

        def write(op, name, expr, kind, target, snap):
            err = real_write(op, name, expr, kind, target, snap)
            if op is b and name == 'tool_feedCutting':
                raise RuntimeError('late')
            return err
        with mock.patch.object(OptimizerCommand, '_write_one', side_effect=write):
            r = OptimizerCommand.apply([self.item(x) for x in ps], 0.05)
        self.assertEqual((r['applied'], r['failed']), (1, 1))
        self.assertEqual(self.speeds(b), ORIGINAL)
        self.assertEqual(self.speeds(a), ('20000 rpm', '5000 mm/min'))

    def test_an_op_that_cannot_be_put_back_stays_revertible(self):
        a = _fake_op()
        p = self.read(_doc_with('A', a), a)['ops'][0]
        _Param.refuse = {'5000 mm/min', '24000 rpm'}           # the feed is refused, then the rpm restore
        r = OptimizerCommand.apply([self.item(p)], 0.05)
        self.assertEqual((r['applied'], r['canRevert']), (0, True))
        self.assertIn('could NOT', r['results'][0]['reason'])
        _Param.refuse = set()
        self.assertTrue(OptimizerCommand.revert()['ok'])
        self.assertEqual(self.speeds(a), ORIGINAL)

    def test_incomplete_revert_can_be_retried(self):
        A, a, b, ps = self.two()
        OptimizerCommand.apply([self.item(x) for x in ps], 0.05)
        b_boom, b.parameters = b.parameters, _Boom()
        b.parameters.itemByName = mock.Mock(side_effect=RuntimeError('gone'))
        _Param.refuse = {'24000 rpm'}
        r = OptimizerCommand.revert()
        self.assertEqual((r['ok'], r['canRevert']), (False, True), r)
        self.assertEqual(self.speeds(a), ('20000 rpm', '6278 mm/min'))
        b.parameters, _Param.refuse = b_boom, set()
        r = OptimizerCommand.revert()
        self.assertEqual((r['ok'], r['canRevert'], r['reverted']), (True, False, 2), r)
        self.assertEqual([w['name'] for w in r['results'][0]['written']], ['tool_spindleSpeed'])
        self.assertEqual((self.speeds(a), self.speeds(b)), (ORIGINAL, ORIGINAL))

    def test_revert_refused_in_a_same_named_document(self):
        a, b = _fake_op(), _fake_op()
        A, B = _doc_with('Untitled', a), _doc_with('Untitled', b)
        p = self.read(A, a)['ops'][0]
        OptimizerCommand.apply([self.item(p)], 0.05)
        a.isValid = False
        _State.document = B
        r = OptimizerCommand.revert()
        self.assertEqual((r['ok'], r['wrongDocument'], r['canRevert']), (False, True, True))
        self.assertEqual(self.speeds(b), ORIGINAL)

    def test_failed_regeneration_is_said(self):
        a = _fake_op()
        A = _doc_with('A', a)
        p = self.read(A, a)['ops'][0]
        A.cam.generateToolpath = mock.Mock(side_effect=RuntimeError('nope'))
        for r in (OptimizerCommand.apply([self.item(p)], 0.05), OptimizerCommand.revert()):
            self.assertEqual((r['ok'], r['generating']), (True, False))
            self.assertIn('by hand', r['warning'])
            self.assertEqual(r['reason'], r['warning'])

    def test_suppressed_operations_are_written_but_not_generated(self):
        A, a, b, ps = self.two()
        b.isSuppressed = True
        r = OptimizerCommand.apply([self.item(x) for x in ps], 0.05)
        self.assertEqual((r['applied'], r['generating']), (2, True))
        self.assertIn('suppressed', r['warning'].lower())
        self.assertEqual(A.cam.generated, [a])
        a.isSuppressed = True
        r = OptimizerCommand.revert()
        self.assertEqual((r['ok'], r['generating']), (True, False))
        self.assertIn('suppressed', r['reason'].lower())

    def test_unreadable_current_value_is_not_overwritten(self):
        a = _fake_op()
        p = self.read(_doc_with('A', a), a)['ops'][0]
        class Deaf(_Param):
            @property
            def expression(self):
                raise RuntimeError('cannot read')

            @expression.setter
            def expression(self, e):
                self.wrote = e
        q = a.parameters.itemByName('tool_feedCutting')
        q.__class__ = Deaf
        r = OptimizerCommand.apply([self.item(p)], 0.05)
        self.assertEqual(r['applied'], 0)
        self.assertFalse(hasattr(q, 'wrote'))
        self.assertEqual(a.parameters.expr('tool_spindleSpeed'), '24000 rpm')


class OutOfRange(unittest.TestCase):
    SRC = {'n': 'tool_spindleSpeed', 'vf': 'tool_feedCutting', 'ae': 'optimalLoad', 'ap': 'maximumStepdown'}

    def test_plan_writes_refuses(self):
        ok = {'n': 20000, 'vf': 5000}
        ramp = {'n': 'rn', 'vf': 'rv', 'angle': 'ra'}
        for bad in ({'n': 0.9}, {'vf': 0.9}, {'n': True}, {'vf': float('nan')}, {'vf': float('inf')}, {'n': -1},
                    {'n': 200001}, {'vf': 100001}, {'ae': 1e-6}, {'ap': 1e-6}, {'ae': True}, {'rampN': 0.5},
                    {'rampVf': 0.5}, {'rampVf': 100001}, {'rampN': 200001}, {'rampAngle': 1e-5}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cam_mapping.plan_writes(self.SRC, dict(ok, **bad), 0.05, ramp_src=ramp)
        cam_mapping.plan_writes(self.SRC, {'n': 200000, 'vf': 100000}, 0.05)

    def test_preset_writes_refuses(self):
        ok = {'n': 20000, 'vf': 5000}
        for bad in ({'n': 0.9}, {'vf': True}, {'vf': 100001}, {'n': 200001}, {'ae': 1e-6}, {'ap': -1}, {'rampVf': 0.5},
                    {'rampN': float('inf')}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cam_mapping.preset_writes(dict(ok, **bad))
        self.assertEqual(len(cam_mapping.preset_writes(dict(ok, ae=None))), 2)


class ProfileSafety(_Base):
    def put(self, d, text, encoding='utf-8'):
        with open(profiles.profiles_path(d), 'w', encoding=encoding) as f:
            f.write(text)

    def test_byte_order_mark(self):
        with tempfile.TemporaryDirectory() as d:
            self.put(d, '{"version":1,"items":{"m":{"Fmax":40}}}', 'utf-8-sig')
            self.assertEqual(profiles.load(d), {'m': {'Fmax': 40}})

    def test_a_bad_file_is_kept_aside_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            profiles.take_notice()
            for i, text in enumerate(('{nope', '[1]', '{"items": 3}'), 1):
                self.put(d, text)
                self.assertEqual(profiles.load(d), {})
                with open(os.path.join(d, f'limit_profiles.bad-{i}.json')) as f:
                    self.assertEqual(f.read(), text)
                self.assertIn(f'limit_profiles.bad-{i}.json', profiles.take_notice())
            self.put(d, '{broken')
            profiles.save({'a': 1}, d)                                 # found bad at save time too
            with open(os.path.join(d, 'limit_profiles.bad-4.json')) as f:
                self.assertEqual(f.read(), '{broken')

    def test_an_unreadable_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            profiles.save({'keep': {'Fmax': 1}}, d)
            real = open

            def locked(path, *a, **k):
                if str(path).endswith('limit_profiles.json'):
                    raise PermissionError('locked')
                return real(path, *a, **k)
            with mock.patch('builtins.open', side_effect=locked):
                self.assertEqual(profiles.load(d), {})
                with self.assertRaises(OSError):
                    profiles.save({'__working': {}}, d)
            with self.assertRaises(OSError):                           # the panel still holds nothing
                profiles.save({'__working': {}}, d)
            self.assertEqual(profiles.load(d), {'keep': {'Fmax': 1}})
            profiles.save({'__working': {}}, d)

    def test_no_nan_or_infinity(self):
        with tempfile.TemporaryDirectory() as d:
            profiles.save({'m': {'a': float('nan'), 'b': [float('inf'), 1]}}, d)
            with open(profiles.profiles_path(d)) as f:
                text = f.read()
            self.assertNotIn('NaN', text)
            self.assertNotIn('Infinity', text)
            self.put(d, '{"items": {"a": NaN, "b": 1e999}}')
            self.assertEqual(profiles.load(d), {'a': None, 'b': None})

    def test_save_limits_without_items_keeps_the_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(profiles, 'data_dir', return_value=d):
            profiles.save({'keep': 1})
            args = types.SimpleNamespace(action='saveLimits', returnData='', data='{broken')
            OptimizerCommand.onHTML(args)
            self.assertFalse(json.loads(args.returnData)['ok'])
            self.assertEqual(profiles.load(), {'keep': 1})

    def test_the_notice_reaches_the_panel_with_the_selection(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(profiles, 'data_dir', return_value=d):
            profiles.take_notice()
            self.put(d, '{nope')
            get = types.SimpleNamespace(action='getLimits', returnData='', data='')
            OptimizerCommand.onHTML(get)
            self.assertEqual(json.loads(get.returnData), {})
            op = _fake_op()
            _State.document, _State.selections = _doc_with('A', op), [op]
            read = types.SimpleNamespace(action='readOps', returnData='', data='')
            OptimizerCommand.onHTML(read)
            self.assertIn('limit_profiles.bad-1.json', json.loads(read.returnData)['note'])


class DumpScript(_Base):
    def test_same_named_operations_get_their_own_files(self):
        path = os.path.join(ROOT, 'scripts', 'djr_dump_cam_params', 'djr_dump_cam_params.py')
        spec = importlib.util.spec_from_file_location('djr_dump', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        ops = [_fake_op(name='Finish') for _ in range(3)]
        _fake_setup('Op1', ops[:1])
        _fake_setup('op1', ops[1:2])
        _fake_setup('Op2', ops[2:])
        with tempfile.TemporaryDirectory() as out:
            dlg = types.SimpleNamespace(title='', folder=out, showDialog=lambda: 0)
            ui = types.SimpleNamespace(activeSelections=_Selections(), createFolderDialog=lambda: dlg,
                                       messageBox=mock.Mock())
            doc = _doc_with('A')
            doc.cam.allOperations = _Coll(ops)
            app = types.SimpleNamespace(userInterface=ui, activeDocument=doc, version='1')
            core = types.SimpleNamespace(Application=types.SimpleNamespace(get=lambda: app),
                                         DialogResults=types.SimpleNamespace(DialogOK=0))
            mod.adsk = types.SimpleNamespace(core=core, cam=sys.modules['adsk.cam'])
            mod.run(None)
            self.assertEqual(len([f for f in os.listdir(out) if f.endswith('.txt')]), 3, ui.messageBox.call_args)


class WebCopy(unittest.TestCase):
    def test_bundled_page_is_present(self):
        for f in sync_web.FILES + sync_web.OURS:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, 'web', f)), f)

    @unittest.skipUnless(os.path.isdir(sync_web.SOURCE), 'cutcalculator checkout not next to this repo')
    def test_in_sync_with_calculator(self):
        self.assertEqual(sync_web.stale(), [], 'run python tools/sync_web.py')

    def test_panel_is_the_palette_page(self):
        from djr_cutoptimizer.commands.optimizer import palette_command
        self.assertTrue(palette_command._HTML.endswith('panel.html'))
        with open(palette_command._HTML, encoding='utf-8') as f:
            html = f.read()
        for needle in ('selectionChanged', 'readOps', 'src="optimizer.js"', 'fusionJavaScriptHandler'):
            self.assertIn(needle, html)
        self.assertNotIn('index.html', html)       # the full calculator isn't bundled any more

    def test_material_chip_table_is_complete(self):
        import re
        with open(os.path.join(ROOT, 'web', 'panel.html'), encoding='utf-8') as f:
            html = f.read()
        rows = re.findall(r'"([^"]+)":\s*\{ kc1:(\d+),\s*mc:([\d.]+), hexD:([\d.]+),\s*hmMin:([\d.]+)[^}]*\}', html)
        self.assertGreaterEqual(len(rows), 15)
        for name, kc1, mc, hexd, hmmin in rows:
            self.assertTrue(0.001 <= float(hexd) <= 0.02, name)
            self.assertTrue(0.002 <= float(hmmin) <= 0.03, name)
        al = dict((r[0], r) for r in rows)['Aluminium (wrought)']
        self.assertEqual(al[1], '480')
        # 1/4" tool in aluminium: about 0.002" (0.05 mm) per tooth, as in common chip-load charts
        self.assertAlmostEqual(float(al[3]) * 6.35, 0.0508, places=3)
        # the helix speed cap comes from the material table
        self.assertIn('"Aluminium (wrought)":      { kc1:480,  mc:0.25, hexD:0.008,  hmMin:0.005, rampVc:244 }', html)


class SecondReview(_Base):
    def test_non_end_mill_tool_is_refused(self):
        for kind in ('chamfer mill', 'spot drill', 'drill', 'counter sink', 'tap right hand', 'thread mill', 'reamer'):
            rows = [('tool_diameter', '6 mm', 0.6), ('tool_numberOfFlutes', '2', 2), ('tool_type', f"'{kind}'", kind)]
            op = _fake_op('contour2d', tool_rows=rows)
            p = self.read(_doc_with('A', op), op)['ops'][0]
            self.assertFalse(p['ok'], kind)
            self.assertIn(kind, p['reason'])
        for kind in ('flat end mill', 'ball end mill', 'bull nose end mill', 'face mill', 'tapered mill'):
            rows = [('tool_diameter', '6 mm', 0.6), ('tool_numberOfFlutes', '2', 2), ('tool_type', f"'{kind}'", kind)]
            op = _fake_op(tool_rows=rows)
            self.assertTrue(self.read(_doc_with('A', op), op)['ops'][0]['ok'], kind)

    def test_apply_refused_after_the_stickout_changed(self):
        op = _fake_op()
        p = self.read(_doc_with('A', op), op)['ops'][0]
        op.tool.parameters.itemByName('tool_bodyLength').expression = '45 mm'
        r = OptimizerCommand.apply([self.item(p)], 0.05)
        self.assertEqual(r['applied'], 0, r)
        self.assertIn('changed in Fusion', r['results'][0]['reason'])
        self.assertEqual(self.speeds(op), ORIGINAL)

    def test_preset_without_a_library_tool_is_not_reported_saved(self):
        op = _fake_op()
        op.tool.presets = _Presets()
        p = self.read(_doc_with('A', op), op)['ops'][0]
        r = OptimizerCommand.save_preset({'id': p['id'], 'name': 'x', 'values': {'n': 20000, 'vf': 5000}})
        self.assertFalse(r['ok'], r)
        self.assertIn('wasn’t saved', r['reason'])
        self.assertEqual(op.tool.presets.items, [])

    def test_material_reaches_setups_that_share_a_name(self):
        a, b = _fake_op(name='A'), _fake_op(name='B')
        doc = _cam_doc('D')
        sa, sb = _fake_setup('Setup1', [a]), _fake_setup('Setup1', [b])
        doc.cam.allOperations = _Coll([a, b])
        self.read(doc, a, b)
        r = OptimizerCommand.set_material('Plastic', ['Setup1'])
        self.assertTrue(r['ok'], r)
        for s in (sa, sb):
            self.assertEqual(s.attributes.store, {('djr_cutcalc', 'material'): 'Plastic'})


if __name__ == '__main__':
    unittest.main()
