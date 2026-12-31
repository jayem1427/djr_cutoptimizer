"""
"Optimize feeds & speeds": a Manufacture toolbar button that opens the compact
optimizer panel (web/panel.html) and keeps it in step with the CAM selection.

Bridge:
  JS -> Python: adsk.fusionSendData(action, json)  -> incomingFromHTML (returnData answers)
  Python -> JS: palette.sendInfoToHTML(action, json) -> window.fusionJavaScriptHandler.handle
Actions from the page: ready, readOps, getLimits, saveLimits, setMaterial, apply, revert, savePreset.
Actions to the page:   selectionChanged (same shape as readOps), fusionStatus.
"""
from __future__ import annotations

import itertools
import json
import os

import adsk.core
import adsk.cam

from . import cam_mapping, config, profiles
from ...lib.fusionAddInUtils.general_utils import Utils
from ...lib.fusionAddInUtils.event_utils import Events

_HERE = os.path.dirname(os.path.abspath(__file__))
_ICON_FOLDER = os.path.join(_HERE, 'resources', '')
_WEB = os.path.join(os.path.dirname(os.path.dirname(_HERE)), 'web')
_HTML = os.path.join(_WEB, 'panel.html')

_OPERATION = 'adsk::cam::Operation'
_SETUP = 'adsk::cam::Setup'
_FOLDER = 'adsk::cam::CAMFolder'
_PATTERN = 'adsk::cam::CAMPattern'
MAX_OPS = 60

OTHER_DOCUMENT = 'These results were computed in another document. Select the operation again.'
CHANGED = 'The tool or the cut changed in Fusion since these feeds were computed. Select the operation again.'
NOT_REGENERATED = 'The values were written, but the toolpaths couldn’t be regenerated: generate them by hand.'
SUPPRESSED = ('The values were written, but suppressed operations aren’t regenerated: unsuppress them and '
              'generate their toolpaths by hand.')

_unsaved: list = []                      # [(document, number)] of never-saved documents seen
_unsaved_number = itertools.count(1)


def palette_url(path: str) -> str:
    """The page path as Fusion's palette wants it. Fusion turns a Windows path with
    backslashes into the invalid URL file:///C:/%5CUsers%5C..., so use forward slashes."""
    return path.replace('\\', '/')


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def _op_uid(op) -> str:
    """What tells this operation from another of the same name in its setup: Fusion's own
    operationId ('#12'), else its place among the same-named operations of the setup ('@1')."""
    oid = _safe(lambda: op.operationId)
    if isinstance(oid, int) and not isinstance(oid, bool):
        return f'#{oid}'
    name = _safe(lambda: op.name, '')
    same = [o for o in _children_ops(_safe(lambda: op.parentSetup)) if _safe(lambda: o.name, '') == name]
    for i, o in enumerate(same):
        if o is op:
            return f'@{i}'
    for i, o in enumerate(same):
        if _safe(lambda: o == op, False):
            return f'@{i}'
    return '@0' if len(same) <= 1 else '@?'


def _op_id(op) -> str:
    """The operation's id on the bridge: setup, name and _op_uid. Two operations called
    "Finish" in one setup get different ids."""
    return '␟'.join((_safe(lambda: op.parentSetup.name, '') or '', _safe(lambda: op.name, '') or '', _op_uid(op)))


def _same_object(a, b) -> bool:
    """Whether two API wrappers are the same live object. A closed one matches nothing."""
    if a is None or b is None or _safe(lambda: a.isValid, True) is False:
        return False
    return a is b or _safe(lambda: bool(a == b), False)


def _doc_key(doc) -> str:
    """Identifies a document: its cloud file id (the same across saved versions), or while it
    has never been saved its name and a number of its own ("Untitled" isn't unique)."""
    fid = _safe(lambda: doc.dataFile.id)
    if isinstance(fid, str) and fid:
        return 'file:' + fid
    number = next((n for d, n in _unsaved if _same_object(d, doc)), None)
    if number is None:
        number = next(_unsaved_number)
        _unsaved.append((doc, number))
    return f'name:{_safe(lambda: doc.name, "") or ""}#{number}'


def _same_doc(key, doc) -> bool:
    """Whether `doc` is the document `key` was made for. An unsaved document's key is matched by
    the object itself, so it still counts after being renamed or saved."""
    if doc is None or not isinstance(key, str) or not key:
        return False
    if key.startswith('name:'):
        number = key.rsplit('#', 1)[-1]
        return any(str(n) == number and _same_object(d, doc) for d, n in _unsaved)
    return _doc_key(doc) == key


def _active_document():
    return _safe(lambda: adsk.core.Application.get().activeDocument)


def _json(obj) -> str:
    """JSON for the page, which can't parse NaN or Infinity."""
    try:
        return json.dumps(obj, allow_nan=False)
    except ValueError:
        return json.dumps(profiles.finite(obj), allow_nan=False)


def _bool_text(v) -> str:
    return 'true' if v else 'false'


def _children_ops(container):
    """All operations under a setup, folder or pattern."""
    ops = _safe(lambda: container.allOperations)
    if ops is None:
        return []
    return [ops.item(i) for i in range(_safe(lambda: ops.count, 0) or 0)]


class OptimizerCommand:

    _local_handlers = []
    _palette_handlers = []
    _selection_handler = None
    _setups: dict = {}            # setup name -> setups of that name in the last read (for setMaterial)
    _ops: dict = {}               # op id -> (operation, document key), for apply
    _fps: dict = {}               # op id -> fingerprint, from the last read
    _read_doc = None              # document key of the last read
    _last_apply: list = []        # [{id, name, op, snap}]: what Revert still has to put back
    _last_apply_doc = None        # (_doc_key, document name) the last apply was made in

    # ------------------------------------------------------------------ setup
    @classmethod
    def start(cls):
        ui = adsk.core.Application.get().userInterface
        old = ui.commandDefinitions.itemById(config.CMD_ID)
        if old:
            _safe(old.deleteMe)
        cmd_def = ui.commandDefinitions.addButtonDefinition(config.CMD_ID, config.CMD_NAME, config.CMD_DESCRIPTION, _ICON_FOLDER)
        Events.add(cmd_def.commandCreated, cls.commandCreated)

        panel = cls._panel(ui)
        if panel is None:
            Utils.log('djr_cutoptimizer: Manufacture actions panel not found.', adsk.core.LogLevels.WarningLogLevel)
            return
        old_control = panel.controls.itemById(config.CMD_ID)
        if old_control:
            _safe(old_control.deleteMe)
        control = panel.controls.addCommand(cmd_def)
        control.isPromoted = True

    @classmethod
    def stop(cls):
        ui = adsk.core.Application.get().userInterface
        if cls._selection_handler is not None:
            _safe(lambda: ui.activeSelectionChanged.remove(cls._selection_handler))
            cls._selection_handler = None
        panel = cls._panel(ui)
        if panel is not None:
            control = panel.controls.itemById(config.CMD_ID)
            if control:
                control.deleteMe()
        definition = ui.commandDefinitions.itemById(config.CMD_ID)
        if definition:
            definition.deleteMe()
        palette = ui.palettes.itemById(config.PALETTE_ID)
        if palette:
            palette.deleteMe()
        cls._palette_handlers = []
        cls._setups, cls._ops, cls._last_apply, cls._last_apply_doc = {}, {}, [], None
        cls._fps, cls._read_doc = {}, None
        _unsaved.clear()

    @staticmethod
    def _panel(ui):
        ws = ui.workspaces.itemById(config.CAM_WORKSPACE_ID)
        return ws.toolbarPanels.itemById(config.CAM_ACTIONS_PANEL_ID) if ws else None

    # ---------------------------------------------------------------- command
    @classmethod
    def commandCreated(cls, args: adsk.core.CommandCreatedEventArgs):
        # No inputs: execute fires immediately, with no dialog.
        Events.add(args.command.execute, cls.commandExecute, local_handlers=cls._local_handlers)
        Events.add(args.command.destroy, lambda a: cls._local_handlers.clear(), local_handlers=cls._local_handlers)

    @classmethod
    def commandExecute(cls, args):
        palette = cls._palette()
        palette.isVisible = True
        # The page asks for the selection on "ready"; if it's already open, push it now.
        cls._push_selection(palette)

    @classmethod
    def _palette(cls):
        ui = adsk.core.Application.get().userInterface
        palette = ui.palettes.itemById(config.PALETTE_ID)
        if palette is None:
            palette = ui.palettes.add(config.PALETTE_ID, config.PALETTE_NAME, palette_url(_HTML), True, True, True,
                                      config.PALETTE_WIDTH, config.PALETTE_HEIGHT)
            _safe(lambda: setattr(palette, 'dockingState', adsk.core.PaletteDockingStates.PaletteDockStateRight))
            cls._palette_handlers = []
            Events.add(palette.incomingFromHTML, cls.onHTML, local_handlers=cls._palette_handlers)
        if cls._selection_handler is None:
            # Follow the CAM browser selection while the panel is open.
            cls._selection_handler = _safe(lambda: Events.add(ui.activeSelectionChanged, cls.onSelectionChanged,
                                                              local_handlers=cls._palette_handlers))
        return palette

    @classmethod
    def onSelectionChanged(cls, args):
        ui = adsk.core.Application.get().userInterface
        palette = ui.palettes.itemById(config.PALETTE_ID)
        if palette is None or not palette.isVisible:
            return
        result = cls.read_ops()
        # An empty selection (e.g. clicking into the panel) keeps what's shown.
        if not result.get('ok') and result.get('empty'):
            return
        cls._send(palette, 'selectionChanged', cls._with_notice(result))

    @staticmethod
    def _send(palette, action, data):
        _safe(lambda: palette.sendInfoToHTML(action, _json(data)))

    @staticmethod
    def _with_notice(result):
        """Add anything to be said about the limits file to a read result the panel will show."""
        notice = profiles.take_notice()
        if notice:
            key = 'note' if result.get('ok') else 'reason'
            result[key] = ' '.join(t for t in (notice, result.get(key)) if t)
        return result

    # ------------------------------------------------------------------ bridge
    @classmethod
    def onHTML(cls, args: adsk.core.HTMLEventArgs):
        action = args.action
        try:
            data = json.loads(args.data) if args.data else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if action in ('ready', 'readOps'):
            out = cls._with_notice(cls.read_ops())
        elif action == 'getLimits':
            out = profiles.load()
        elif action == 'saveLimits':
            out = cls.save_limits(data.get('items'))
        elif action == 'setMaterial':
            out = cls.set_material(data.get('material'), data.get('setups'), data.get('doc'))
        elif action == 'apply':
            out = cls.apply(data.get('items'), data.get('clearance'))
        elif action == 'revert':
            out = cls.revert()
        elif action == 'savePreset':
            out = cls.save_preset(data)
        else:
            out = {'ok': False, 'reason': f'unknown action {action}'}
        args.returnData = _json(out)

    @classmethod
    def save_limits(cls, items) -> dict:
        try:
            profiles.save(items)
            return {'ok': True}
        except Exception as e:
            Utils.handleError('saveLimits')
            # Pushed as well: the page doesn't look at this answer.
            palette = _safe(lambda: adsk.core.Application.get().userInterface.palettes.itemById(config.PALETTE_ID))
            if palette is not None:
                cls._send(palette, 'fusionStatus', {'message': f'Couldn’t save limits: {e}'})
            return {'ok': False, 'reason': f'Couldn’t save limits: {e}'}

    @classmethod
    def _push_selection(cls, palette):
        cls._send(palette, 'selectionChanged', cls._with_notice(cls.read_ops()))

    # ---------------------------------------------------------------- reading
    @classmethod
    def _cam(cls):
        app = adsk.core.Application.get()
        doc = app.activeDocument
        if doc is None:
            return None, 'No document is open.'
        product = _safe(lambda: doc.products.itemByProductType(config.CAM_PRODUCT_ID))
        cam = adsk.cam.CAM.cast(product) if product else None
        if cam is None:
            return None, 'This document has no Manufacture (CAM) data.'
        return cam, None

    @classmethod
    def _selected_operations(cls):
        """Selected operations, expanding selected setups, folders and patterns. Deduplicated, in order."""
        sel = adsk.core.Application.get().userInterface.activeSelections
        ops, seen = [], set()
        for i in range(sel.count):
            ent = sel.item(i).entity
            kind = getattr(ent, 'objectType', '')
            if kind == _OPERATION:
                found = [adsk.cam.Operation.cast(ent)]
            elif kind in (_SETUP, _FOLDER, _PATTERN):
                found = _children_ops(ent)
            else:
                continue
            for op in found:
                key = _op_id(op)
                if key.endswith('@?'):
                    # No way to tell it from its namesakes: show it (maybe twice), never drop it.
                    key = f'{key}{len(ops)}'
                if key not in seen:
                    seen.add(key)
                    ops.append(op)
        return ops

    @classmethod
    def _read_op(cls, op) -> dict:
        name = _safe(lambda: op.name, '?') or '?'
        strategy = _safe(lambda: op.strategy, '') or ''
        setup = _safe(lambda: op.parentSetup)
        setup_name = _safe(lambda: setup.name, '') or ''
        if setup is not None:
            # Names needn't be unique: keep every setup that was read under this one.
            same = cls._setups.setdefault(setup_name, [])
            if not any(_same_object(s, setup) for s in same):
                same.append(setup)
        op_id = _op_id(op)
        tool = _safe(lambda: op.tool)
        doc = _doc_key(_active_document())
        if tool is None:
            return {'ok': False, 'operation': name, 'setup': setup_name, 'strategy': strategy, 'id': op_id,
                    'strategyLabel': cam_mapping.strategy_label(strategy), 'reason': 'No tool.',
                    'doc': doc, 'fp': ''}
        material = None
        if setup is not None:
            attr = _safe(lambda: setup.attributes.itemByName(config.ATTR_GROUP, config.ATTR_MATERIAL))
            material = _safe(lambda: attr.value) if attr else None
        tool_json = _safe(lambda: tool.toJson())
        payload = cam_mapping.build_payload(
            strategy,
            cam_mapping.params_to_dict(op.parameters),
            cam_mapping.params_to_dict(tool.parameters),
            op_name=name, material=material,
            tool_json=tool_json)
        payload['doc'] = doc
        payload['fp'] = cam_mapping.fingerprint(payload, cam_mapping.tool_guid(tool_json))
        payload['setup'] = setup_name
        payload['preset'] = _safe(lambda: op.toolPreset.name) or None
        payload['id'] = op_id
        if not op_id.endswith('@?'):
            cls._ops[op_id] = (op, doc)
        return payload

    @classmethod
    def _read_listed(cls, op) -> dict:
        """_read_op for the list: one unreadable operation doesn't lose the others."""
        try:
            return cls._read_op(op)
        except Exception as e:
            Utils.handleError('read_op')
            return {'ok': False, 'operation': _safe(lambda: op.name, '?'), 'id': _op_id(op),
                    'setup': _safe(lambda: op.parentSetup.name, '') or '', 'doc': cls._read_doc, 'fp': '',
                    'reason': f'Couldn’t read this operation ({e}).'}

    @classmethod
    def read_ops(cls) -> dict:
        """Every selected operation (setups expand to their operations). Never raises."""
        try:
            cam, reason = cls._cam()
            if cam is None:
                return {'ok': False, 'reason': reason, 'ops': []}
            ops = cls._selected_operations()
            if not ops:
                return {'ok': False, 'empty': True, 'ops': [],
                        'reason': 'Select an operation in the CAM browser. Select several, or a whole setup, to optimize them together.'}
            cls._setups, cls._ops, cls._fps = {}, {}, {}
            cls._read_doc = _doc_key(_active_document())
            out = [cls._read_listed(op) for op in ops[:MAX_OPS]]
            cls._fps = {p['id']: p['fp'] for p in out if p.get('fp') and not p['id'].endswith('@?')}
            result = {'ok': True, 'ops': out, 'doc': cls._read_doc}
            if len(ops) > MAX_OPS:
                result['note'] = f'Showing the first {MAX_OPS} of {len(ops)} operations.'
            return result
        except Exception:
            Utils.handleError('read_ops')
            return {'ok': False, 'reason': 'Couldn’t read the selection. See the Text Command window for details.', 'ops': []}

    @classmethod
    def read_selection(cls) -> dict:
        """The first readable selected operation (single-op shape)."""
        result = cls.read_ops()
        if not result.get('ok'):
            return {'ok': False, 'reason': result.get('reason', '')}
        for p in result['ops']:
            if p.get('ok'):
                return p
        first = result['ops'][0]
        return {'ok': False, 'reason': f'“{first.get("operation")}”: {first.get("reason")}'}

    @classmethod
    def set_material(cls, material, setups=None, doc=None) -> dict:
        names = setups if isinstance(setups, list) and setups else list(cls._setups)
        if not names or not isinstance(material, str) or not material:
            return {'ok': False, 'reason': 'No setup to store the material on. Select an operation first.'}
        # The remembered setups must be those of the open document, as must the panel's.
        active = _active_document()
        if not _same_doc(cls._read_doc, active) or (doc and not _same_doc(doc, active)):
            return {'ok': False, 'reason': OTHER_DOCUMENT}
        if any(n not in cls._setups for n in names):
            return {'ok': False, 'reason': 'No setup to store the material on. Select the operations again.'}
        targets = [s for n in dict.fromkeys(names) for s in cls._setups[n]]
        try:
            for s in targets:
                s.attributes.add(config.ATTR_GROUP, config.ATTR_MATERIAL, material)
            return {'ok': True, 'setups': [_safe(lambda: s.name, '') for s in targets],
                    'setup': _safe(lambda: targets[0].name, '')}
        except Exception:
            Utils.handleError('set_material')
            return {'ok': False, 'reason': 'Couldn’t save the material on the setup.'}

    # ---------------------------------------------------------------- writing
    @classmethod
    def _find_op(cls, cam, op_id):
        """The operation with this bridge id, or None. Never a namesake: an id that two
        operations answer to (or that can't tell them apart) finds nothing."""
        if not op_id or op_id.endswith('@?'):
            return None
        op, doc = cls._ops.get(op_id, (None, None))
        # Only in the document it was read from: never write to one in the background.
        if op is not None and _same_doc(doc, _active_document()) and _safe(lambda: op.isValid, True):
            return op
        all_ops = _safe(lambda: cam.allOperations)
        hits = []
        for i in range(_safe(lambda: all_ops.count, 0) or 0):
            o = all_ops.item(i)
            if _op_id(o) == op_id:
                hits.append(o)
        return hits[0] if len(hits) == 1 else None

    @staticmethod
    def _restore(op, snap) -> tuple:
        """Put parameters back as they were, newest write first, and read each one back.

        Returns (rows, problems): rows are {name, old, new} (what it held, what it holds now)
        for the parameters that are back; problems are sentences for the ones that aren't."""
        rows, problems = [], []
        for name, kind, old_expr, old_value in reversed(snap):
            p = _safe(lambda: op.parameters.itemByName(name))
            if p is None:
                problems.append(f'{name} is gone, so it wasn’t put back')
                continue
            was = _bool_text(_safe(lambda: p.value.value)) if kind == 'bool' else _safe(lambda: p.expression, '')
            want = _bool_text(old_value) if kind == 'bool' else old_expr
            try:
                if kind == 'bool':
                    p.value.value = bool(old_value)
                else:
                    p.expression = old_expr
            except Exception as e:
                problems.append(f'Fusion refused to put {name} back to “{want}” ({e}); it holds “{was}”')
                continue
            now_expr, now_value = _safe(lambda: p.expression, ''), _safe(lambda: p.value.value)
            if kind == 'bool':
                back, now = now_value is bool(old_value), _bool_text(now_value)
            else:
                # The same text, or (when Fusion rewrites the text) the same value.
                same_text = str(now_expr).strip() == str(old_expr).strip()
                same_value = (isinstance(old_value, (int, float)) and isinstance(now_value, (int, float))
                              and abs(now_value - old_value) <= max(1e-9, 1e-6 * abs(old_value)))
                back, now = same_text or same_value, now_expr
            if back:
                rows.append({'name': name, 'old': was, 'new': now})
            else:
                problems.append(f'{name} should be back at “{want}” but reads “{now}”')
        return rows, problems

    @staticmethod
    def _write_one(op, name, expr, kind, target, snap):
        """Write one parameter and read it back. Returns an error message, or None."""
        p = _safe(lambda: op.parameters.itemByName(name))
        if p is None:
            return f'parameter {name} not found'
        if _safe(lambda: p.isEditable, True) is False:
            return f'{name} isn’t editable (is it locked or driven by another setting?)'
        old_expr, old_value = _safe(lambda: p.expression), _safe(lambda: p.value.value)
        if old_expr is None or (kind == 'bool' and old_value is None):
            return f'couldn’t read what {name} holds now, so it wasn’t written'
        snap.append((name, kind, old_expr, old_value))
        try:
            if kind == 'bool':
                p.value.value = bool(target)
            else:
                p.expression = expr
        except Exception as e:
            return f'Fusion refused {name} = {expr} ({e})'
        new_expr, new_value = _safe(lambda: p.expression, ''), _safe(lambda: p.value.value)
        if not cam_mapping.write_matches(kind, target, new_expr, new_value):
            return f'{name} reads back as “{new_expr}” instead of {expr}'
        return None

    @classmethod
    def _generate(cls, cam, op_list) -> tuple:
        """Regenerate the changed operations. Returns (generating, warning)."""
        live = [op for op in op_list if _safe(lambda: op.isSuppressed, False) is not True]
        skipped = len(live) < len(op_list)
        if not live:
            return False, SUPPRESSED if skipped else ''
        try:
            coll = adsk.core.ObjectCollection.create()
            for op in live:
                coll.add(op)
            cam.generateToolpath(coll)
        except Exception:
            Utils.handleError('generateToolpath')
            return False, NOT_REGENERATED
        return True, SUPPRESSED if skipped else ''

    @classmethod
    def _apply_one(cls, cam, it, clearance, res, snap) -> tuple:
        """One operation of an apply. Fills `res`, and `snap` as it writes. Returns
        (operation, name, changed): changed is False when nothing was written or all was put back."""
        op_id = res['id']
        op = cls._find_op(cam, op_id)
        if op is None:
            res['reason'] = 'Operation not found. Was it renamed or deleted? Reselect it.'
            return None, '', False
        expected = it.get('fp') or cls._fps.get(op_id)
        payload = cls._read_op(op)              # fresh read: where each value lives now
        name = payload.get('operation', '')
        if not payload.get('ok'):
            res['reason'] = payload.get('reason', 'Couldn’t read the operation.')
            return op, name, False
        if payload['fp'] != expected:
            res['reason'] = CHANGED
            return op, name, False
        try:
            plan = cam_mapping.plan_writes(payload['src'], it, clearance, payload.get('stockSrc'),
                                           payload['op'].get('aeMax'), payload.get('rampSrc'),
                                           tool_d=payload['tool'].get('D'), ramp=payload.get('ramp'),
                                           ramp_dia_src=payload.get('rampDiaSrc'),
                                           bore=payload.get('bore'))
        except ValueError as e:
            res['reason'] = str(e)
            return op, name, False
        err = None
        for p_name, expr, kind, target in plan:
            err = cls._write_one(op, p_name, expr, kind, target, snap)
            if err:
                break
        if err:
            return op, name, cls._put_back(op, snap, res, err[:1].upper() + err[1:])
        written = []
        for (p_name, expr, kind, _), (_, _, old_expr, old_value) in zip(plan, snap):
            p = _safe(lambda: op.parameters.itemByName(p_name))
            if kind == 'bool':
                old, new = _bool_text(old_value), _bool_text(_safe(lambda: p.value.value))
            else:
                old, new = old_expr, _safe(lambda: p.expression, expr)
            row = {'name': p_name, 'old': old, 'new': new}
            if kind != 'bool':
                # The old value in the panel's units, for an old expression in other units.
                row['oldValue'] = cam_mapping.read_value({'x': (old_expr, old_value)}, ['x'], kind)
                row['unit'] = cam_mapping.DISPLAY_UNIT.get(kind, '')
            written.append(row)
        res.update(ok=True, written=written)
        return op, name, True

    @classmethod
    def _put_back(cls, op, snap, res, why) -> bool:
        """Restore a failed operation and say what happened. Returns True when it is still
        changed; `snap` then holds only what is left to restore."""
        if not snap:
            res['reason'] = why + '. Nothing was written.'
            return False
        try:
            rows, stuck = cls._restore(op, snap)
        except Exception as e:
            rows, stuck = [], [f'restoring it failed ({e})']
        back = {r['name'] for r in rows}
        snap[:] = [s for s in snap if s[0] not in back] if stuck else []
        res['reason'] = why + ('. Put back as it was.' if not stuck else
                               '. It could NOT all be put back: ' + '; '.join(stuck) + '. Check this operation in Fusion.')
        return bool(stuck)

    @classmethod
    def apply(cls, items, clearance) -> dict:
        """Write the panel's feeds and speeds (and finishing stock) to operations, then
        regenerate them. Each op is all-or-nothing: on any failure it is put back, and the
        others carry on. Nothing is written unless the panel's results belong to the open
        document, and an op only when its tool and cut are still what they were computed for.

        Each result carries `written`: [{name, old, new}], the expression each parameter held
        before the write and the one it holds now."""
        results, changed, undo = [], [], []

        def refuse(reason, **extra):
            return dict(ok=False, reason=reason, results=results, applied=0, failed=0, generating=False,
                        canRevert=bool(cls._last_apply), **extra)
        try:
            cam, reason = cls._cam()
            if cam is None:
                return refuse(reason)
            items = [it for it in items if isinstance(it, dict)] if isinstance(items, list) else []
            if not items:
                return refuse('Nothing to apply.')
            doc = _active_document()
            if not all(_same_doc(it.get('doc') or cls._read_doc, doc) for it in items):
                return refuse(OTHER_DOCUMENT, wrongDocument=True)
            key, doc_name = _doc_key(doc), _safe(lambda: doc.name, '') or ''
            for it in items:
                op_id = str(it.get('id', ''))
                res = {'id': op_id, 'ok': False}
                results.append(res)
                op, name, snap, left = None, '', [], False
                try:
                    op, name, left = cls._apply_one(cam, it, clearance, res, snap)
                except Exception as e:
                    Utils.handleError('apply')
                    res['ok'] = False
                    res.pop('written', None)
                    op = op or _safe(lambda: cls._find_op(cam, op_id))
                    name = _safe(lambda: op.name, '')
                    left = cls._put_back(op, snap, res, f'Apply failed on this operation ({e})')
                if left:
                    # Recorded at once, so whatever happens next it can still be reverted.
                    undo.append({'id': op_id, 'name': name, 'op': op, 'snap': snap})
                    cls._last_apply, cls._last_apply_doc = undo, (key, doc_name)
                    if res['ok']:
                        changed.append(op)
            generating, warning = cls._generate(cam, changed) if changed else (False, '')
            n_ok = len(changed)
            out = {'ok': n_ok > 0, 'results': results, 'applied': n_ok, 'failed': len(results) - n_ok,
                   'generating': generating, 'canRevert': bool(cls._last_apply),
                   'reason': '' if n_ok else 'No operation was changed.'}
            if warning:
                out['warning'] = warning
                if not generating:
                    out['reason'] = warning
            return out
        except Exception:
            Utils.handleError('apply')
            return refuse('Apply failed. See the Text Command window for details, and check the operations in Fusion.')

    # ---------------------------------------------------------------- presets
    @staticmethod
    def _set_preset_values(preset, writes) -> list:
        """Write the values into a preset. Returns a list of problems (empty when all went in)."""
        problems = []
        for name, expr, kind, target in writes:
            p = _safe(lambda: preset.parameters.itemByName(name))
            if p is None:
                problems.append(f'{name} isn’t a preset parameter')
                continue
            try:
                p.expression = expr
            except Exception as e:
                problems.append(f'Fusion refused {name} = {expr} ({e})')
                continue
            if not cam_mapping.write_matches(kind, target, _safe(lambda: p.expression, ''), _safe(lambda: p.value.value)):
                problems.append(f'{name} reads back as “{_safe(lambda: p.expression, "")}”')
        return problems

    @staticmethod
    def _preset_on(tool, name):
        """The preset called `name` on this tool, created if it doesn't exist yet."""
        presets = tool.presets
        found = _safe(lambda: presets.itemsByName(name))
        if found:
            for i in range(len(found)):
                if (_safe(lambda: found[i].name) or '').lower() == name.lower():   # Fusion matches names case-insensitively
                    found[i].name = name
                    return found[i], False
        preset = presets.add()
        preset.name = name
        return preset, True

    @staticmethod
    def _library_tool(lib, guid):
        """The tool with this guid in a tool library (or document tool library), else None."""
        for i in range(_safe(lambda: lib.count, 0) or 0):
            t = _safe(lambda: lib.item(i))
            if t is not None and cam_mapping.tool_guid(_safe(lambda: t.toJson())) == guid:
                return t
        return None

    @classmethod
    def _save_to_libraries(cls, guid, name, writes) -> str:
        """Add the preset to the same tool in the user's local and cloud tool libraries."""
        try:
            libs = adsk.cam.CAMManager.get().libraryManager.toolLibraries
        except Exception as e:
            return f'tool libraries aren’t reachable from the API ({e})'
        urls, stack = [], []
        for loc in ('LocalLibraryLocation', 'CloudLibraryLocation'):
            where = getattr(adsk.cam.LibraryLocations, loc, None)
            root = _safe(lambda: libs.urlByLocation(where)) if where is not None else None
            if root is not None:
                stack.append(root)
        while stack:
            url = stack.pop()
            for i in range(_safe(lambda: len(libs.childAssetURLs(url)), 0) or 0):
                urls.append(libs.childAssetURLs(url)[i])
            for i in range(_safe(lambda: len(libs.childFolderURLs(url)), 0) or 0):
                stack.append(libs.childFolderURLs(url)[i])
        saved, unread = [], 0
        for url in urls:
            lib = _safe(lambda: libs.toolLibraryAtURL(url))
            if lib is None:
                unread += 1
            tool = cls._library_tool(lib, guid) if lib is not None else None
            if tool is None:
                continue
            try:
                preset, _ = cls._preset_on(tool, name)
                problems = cls._set_preset_values(preset, writes)
                if problems:
                    return f'{_safe(lambda: url.leafName, "library")}: ' + '; '.join(problems)
                if not libs.updateToolLibrary(url, lib):
                    return f'Fusion didn’t save {_safe(lambda: url.leafName, "the library")}'
                saved.append(_safe(lambda: url.leafName, 'library') or 'library')
            except Exception as e:
                return f'couldn’t write to {_safe(lambda: url.leafName, "the library")} ({e})'
        missed = f' ({unread} tool libraries couldn’t be opened)' if unread else ''
        if not saved:
            return 'this tool isn’t in any of your local or cloud tool libraries' + missed
        return 'saved to ' + ', '.join(saved) + missed

    @classmethod
    def save_preset(cls, item) -> dict:
        """Save an optimized cut as a preset on the operation's tool.

        item: {id, name, values: {n, vf, rampN?, rampVf?, ae?, ap?}, assign?, library?}.
        The preset is added to (or updates) the tool in this document; `assign` makes the
        operation use it; `library` also adds it to the same tool in the user's tool libraries.
        """
        try:
            cam, reason = cls._cam()
            if cam is None:
                return {'ok': False, 'reason': reason}
            item = item if isinstance(item, dict) else {}
            name = str(item.get('name') or '').strip()[:80]
            if not name:
                return {'ok': False, 'reason': 'Give the preset a name.'}
            try:
                writes = cam_mapping.preset_writes(item.get('values') or {})
            except ValueError as e:
                return {'ok': False, 'reason': str(e)}
            op_id = str(item.get('id', ''))
            if not _same_doc(item.get('doc') or cls._read_doc, _active_document()):
                return {'ok': False, 'reason': OTHER_DOCUMENT, 'wrongDocument': True}
            op = cls._find_op(cam, op_id)
            if op is None:
                return {'ok': False, 'reason': 'Operation not found. Reselect it.'}
            op_tool = _safe(lambda: op.tool)
            if op_tool is None or _safe(lambda: op_tool.presets) is None:
                return {'ok': False, 'reason': 'This Fusion version can’t add tool presets from an add-in.'}
            expected = item.get('fp') or cls._fps.get(op_id)
            payload = cls._read_op(op)
            if not payload.get('ok'):
                return {'ok': False, 'reason': payload.get('reason', 'Couldn’t read the operation.')}
            if payload['fp'] != expected:
                return {'ok': False, 'reason': CHANGED}
            z = cam_mapping._num(item.get('z'))
            if payload['tool'].get('z') is None and not (z and z >= 1):
                return {'ok': False, 'reason': 'This tool has no flute count. Enter it on the card, then save again.'}
            guid = cam_mapping.tool_guid(_safe(lambda: op_tool.toJson()))
            doc_lib = _safe(lambda: cam.documentToolLibrary)
            tool = cls._library_tool(doc_lib, guid) if doc_lib is not None and guid else None
            if tool is None:
                # op.tool is a copy: a preset added to it is never stored in the document.
                return {'ok': False, 'reason': 'The preset wasn’t saved: this tool wasn’t found in the document’s '
                                               'tool library, so there is nowhere to keep it.'}
            preset, created = cls._preset_on(tool, name)
            problems = cls._set_preset_values(preset, writes)
            if problems:
                return {'ok': False, 'reason': 'The preset wasn’t saved: ' + '; '.join(problems)}
            try:
                updated = doc_lib.update(tool)
            except TypeError:
                updated = doc_lib.update(tool, False)
            if updated is False:
                return {'ok': False, 'reason': 'The preset wasn’t saved: Fusion didn’t update the document’s tool library.'}
            out = {'ok': True, 'name': name, 'created': created, 'saved': [f'{k} = {e}' for k, e, _, _ in writes]}
            if item.get('assign'):
                fresh = _safe(lambda: op.tool)
                found = _safe(lambda: fresh.presets.itemsByName(name))
                target = found[0] if found else None
                ok = False
                if target is not None:
                    try:
                        op.toolPreset = target
                        ok = _safe(lambda: op.toolPreset.name) == name
                    except Exception:
                        ok = False
                out['assigned'] = ok
            if item.get('library'):
                out['library'] = cls._save_to_libraries(guid, name, writes) if guid else 'the tool has no id to match in a library'
            return out
        except Exception as e:
            return {'ok': False, 'reason': f'Saving the preset failed ({e})'}

    @classmethod
    def revert(cls) -> dict:
        """Undo the last apply: every parameter it wrote goes back to its old expression, and
        is read back. Refused in any document but the one the apply was made in. What didn't go
        back is kept, so Revert can be tried again.

        Returns {ok, reverted, failed, results: [{id, operation, ok, written, problems}], reason,
        canRevert}; ok only when every parameter of every operation reads back as it was."""
        try:
            if not cls._last_apply:
                return {'ok': False, 'reason': 'Nothing to revert.', 'results': [], 'canRevert': False}
            key, doc_name = cls._last_apply_doc or (None, '')
            if not _same_doc(key, _active_document()):
                return {'ok': False, 'results': [], 'wrongDocument': True, 'canRevert': True,
                        'reason': f'The last Apply was made in “{doc_name or "another document"}”, not in the document '
                                  'that is open now, so nothing was reverted. Switch back to that document and click Revert.'}
            cam, reason = cls._cam()
            if cam is None:
                return {'ok': False, 'reason': reason, 'results': [], 'canRevert': True}
            results, done, keep = [], [], []
            for entry in cls._last_apply:
                res = {'id': entry['id'], 'operation': entry.get('name', ''), 'ok': False, 'written': [], 'problems': []}
                results.append(res)
                try:
                    op = entry['op'] if _safe(lambda: entry['op'].isValid, True) else cls._find_op(cam, entry['id'])
                    if op is None:
                        res['problems'].append('the operation is gone (deleted or renamed), so nothing was put back')
                    else:
                        res['written'], res['problems'] = cls._restore(op, entry['snap'])
                        if res['written']:
                            done.append(op)
                except Exception as e:
                    Utils.handleError('revert')
                    op = entry['op']
                    res['problems'].append(f'putting it back failed ({e})')
                res['ok'] = not res['problems']
                if not res['ok']:
                    back = {w['name'] for w in res['written']}
                    keep.append(dict(entry, snap=[s for s in entry['snap'] if s[0] not in back]))
            cls._last_apply = keep
            if not keep:
                cls._last_apply_doc = None
            generating, warning = cls._generate(cam, done) if done else (False, '')
            clean = sum(1 for r in results if r['ok'])
            failed = len(results) - clean
            reason = '' if failed == 0 else \
                f'{failed} of {len(results)} operations did not go back completely. Check them in Fusion.'
            out = {'ok': failed == 0, 'reverted': clean, 'failed': failed, 'results': results,
                   'generating': generating, 'canRevert': bool(keep)}
            if warning:
                out['warning'] = warning
                if not generating:
                    reason = ' '.join(t for t in (reason, warning) if t)
            out['reason'] = reason
            return out
        except Exception:
            Utils.handleError('revert')
            return {'ok': False, 'results': [], 'canRevert': bool(cls._last_apply),
                    'reason': 'Revert failed part-way. See the Text Command window, and check the operations in Fusion.'}
