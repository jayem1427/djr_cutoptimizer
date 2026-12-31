"""
Limit profiles as a JSON file in the user's app-data folder. The palette's localStorage
may not persist in Fusion, so the page reads and writes these through Python.
Pure Python, no adsk import.

A file that isn't valid is renamed to limit_profiles.bad-<n>.json, never overwritten or
deleted. A file that can't be read at all is left alone, and save() refuses until a load
succeeds: the panel is holding none of it.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

_unread: set = set()          # paths whose last load() couldn't read an existing file
_notices: list = []           # sentences for the panel about files that were set aside


def data_dir() -> str:
    if sys.platform == 'darwin':
        base = os.path.expanduser('~/Library/Application Support')
    else:
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'djr_cutoptimizer')


def profiles_path(folder: str | None = None) -> str:
    return os.path.join(folder or data_dir(), 'limit_profiles.json')


def finite(obj):
    """obj with every NaN and infinity replaced by None: JSON has neither."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [finite(v) for v in obj]
    return obj


def take_notice() -> str:
    """What the user should be told about their profiles file, once."""
    text = ' '.join(_notices)
    _notices.clear()
    return text


def _set_aside(path: str) -> str:
    """Rename a bad file to the first free limit_profiles.bad-<n>.json; returns that name."""
    stem = path[:-len('.json')]
    n = 1
    while os.path.exists(f'{stem}.bad-{n}.json'):
        n += 1
    target = f'{stem}.bad-{n}.json'
    os.rename(path, target)
    return os.path.basename(target)


def _read(path: str) -> dict:
    """The stored items. {} when there is no file, or it was bad and has been set aside.
    Raises OSError when the file is there but can't be read or set aside."""
    try:
        with open(path, encoding='utf-8-sig') as f:
            data = json.load(f)
        items = data.get('items') if isinstance(data, dict) else None
        if not isinstance(items, dict):
            raise ValueError('not a profiles file')
        return finite(items)
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        name = _set_aside(path)
        _notices.append(f'The saved limits file was damaged, so it was kept as {name} and the limits start '
                        'from the defaults.')
        print(_notices[-1])
        return {}


def load(folder: str | None = None) -> dict:
    path = profiles_path(folder)
    try:
        items = _read(path)
    except OSError as e:
        _unread.add(path)
        _notices.append(f'The saved limits file couldn’t be read ({e}). Limits won’t be saved until the add-in '
                        'is stopped and run again.')
        print(_notices[-1])
        return {}
    _unread.discard(path)
    return items


def save(items: dict, folder: str | None = None) -> None:
    if not isinstance(items, dict):
        raise ValueError('items must be an object')
    path = profiles_path(folder)
    if path in _unread:
        raise OSError('the saved limits file couldn’t be read earlier, so it isn’t being overwritten')
    _read(path)                      # raises if it can't be read now; sets a damaged file aside
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps({'version': 1, 'items': finite(items)}, indent=1, ensure_ascii=False, allow_nan=False)
    # write-then-rename so a crash never leaves a half-written file
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
