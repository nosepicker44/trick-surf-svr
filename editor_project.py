"""Portable project state, safe sidecar updates and no-clobber movie publication."""

import errno
import hashlib
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

import editor_core as core
from editor_core import Clip, downloads, parse_options

from editor_config import COMMAND_FILES, RENDER_DEFAULTS, validate_settings

PROJECT_KEYS = tuple(RENDER_DEFAULTS)
VERSION = 1


def relative(file, parent):
    try:
        return Path(os.path.relpath(file, parent)).as_posix()
    except ValueError:
        return str(file)


def encode_clip(clip, parent):
    return dict(
        file=relative(clip.file, parent),
        map=clip.map,
        options=clip.options.copy(),
        comments=clip.comments.copy(),
        enabled=clip.enabled,
        markers={str(k): v for k, v in clip.markers.items()},
    )


def decode_clip(row, parent):
    if not isinstance(row, dict) or not isinstance(row.get('file'), str) or not row['file']:
        raise ValueError('Expected a recording path')
    options = row.get('options', {})
    markers = row.get('markers', {})
    comments = row.get('comments', [])
    if (
        not isinstance(row.get('map', ''), str)
        or type(row.get('enabled', True)) is not bool
        or not isinstance(options, dict)
        or not isinstance(markers, dict)
        or not all(isinstance(v, str) for v in (*options.values(), *markers.values()))
        or not valid_comments(comments)
    ):
        raise ValueError('Invalid project clip')
    if any(not k.isascii() or not k.isdecimal() or len(k) > 10 or int(k) > 2147483647 for k in markers):
        raise ValueError('Invalid marker position')
    if '\0' in row['file'] or not Path(row['file']).name:
        raise ValueError('Invalid recording path')
    return Clip(
        row.get('map', ''),
        (parent / row['file']).resolve(),
        options,
        comments,
        row.get('enabled', True),
        {int(k): v for k, v in markers.items()},
    )


def valid_comments(rows):
    return isinstance(rows, list) and all(
        isinstance(v, str)
        and not any(c in v for c in '\r\n\0')
        and (not v.strip() or v.lstrip().startswith('#'))
        for v in rows
    )


def save_json(path, obj):
    downloads.save(path, (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode())


def save_project(path, clips, tail, options, selected, tick, original=None):
    save_json(
        path,
        dict(
            version=VERSION,
            clips=[encode_clip(c, path.parent) for c in clips],
            tail=tail,
            settings={k: options[k] for k in PROJECT_KEYS},
            selected=selected,
            tick=int(tick),
            original=str(original) if original else None,
        ),
    )


def load_project(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != VERSION:
        raise ValueError('Unsupported project version. Open it with a compatible TrickSurf Studio.')
    try:
        clips = [decode_clip(c, path.parent) for c in data['clips']]
        settings = data.get('settings', {})
        tail = data.get('tail', [])
        if not clips or not valid_comments(tail) or not isinstance(settings, dict):
            raise ValueError('Invalid project contents')
        validate_settings(settings)
        index = max(0, min(int(data.get('selected', 0)), len(clips) - 1))
        return clips, tail, settings, index, max(0, int(data.get('tick', 0)))
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError('Invalid project contents') from exc


def merge_defaults(path, clip):
    """Change only explicit keys. Keep comments, unedited rows, BOM and line endings."""
    original = path.read_bytes() if path.exists() else None
    content = original or b''
    text = content.decode('utf-8-sig')
    lines = text.splitlines(keepends=True)
    newline = '\r\n' if '\r\n' in text else '\n'
    pending = dict(zip(clip.options, clip.pairs()))
    parse_options(s for s in lines if s.strip() and not s.lstrip().startswith('#'))
    for i, line in enumerate(lines):
        key = line.partition('=')[0].strip()
        if key in pending:
            lines[i] = pending.pop(key) + (line[len(line.rstrip('\r\n')) :] or newline)
    if lines and pending and not lines[-1].endswith(('\n', '\r')):
        lines[-1] += newline
    result = (''.join(lines) + ''.join(v + newline for v in pending.values())).encode()
    if content.startswith(b'\xef\xbb\xbf'):
        result = b'\xef\xbb\xbf' + result
    backup = None
    if original is not None:
        backup = path.with_name(path.name + '.' + uuid.uuid4().hex[:10] + '.bak')
        with backup.open('xb') as out:
            out.write(original)
    downloads.save(path, result)
    return backup


def file_stamp(file):
    try:
        s = file.stat()
        return s.st_size, s.st_mtime_ns
    except OSError:
        return None


def input_stamps(file):
    return (file_stamp(file), file_stamp(Path(str(file) + '.ini')), file_stamp(file.with_name('record.json')))


def review_inputs(file):
    """A leaderboard refresh may change rank or date without changing any pixels."""
    replay, sidecar, metadata = input_stamps(file)
    record = core.record_metadata(file) if metadata else {}
    credit = (record.get('trick'), record.get('player')) if metadata else None
    profiles = core.RUNTIME / 'data/profiles'
    return (
        replay,
        sidecar,
        credit,
        file_stamp(profiles / 'default.ini'),
        file_stamp(profiles / 'tricksurf.ini'),
        *(file_stamp(core.RUNTIME / 'data' / name) for name in COMMAND_FILES),
    )


def publish_new(staging, destination):
    """Publish only if the destination is still free at the instant of publication."""
    if os.name == 'nt':
        staging.rename(destination)  # Windows rename fails on an existing target.
        return
    try:
        os.link(staging, destination)
    except OSError as exc:
        # Removable drives can support atomic rename without hard links.
        if sys.platform != 'linux' or exc.errno not in (errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS):
            raise
        import ctypes

        rename = getattr(ctypes.CDLL(None, use_errno=True), 'renameat2', None)
        if rename is None:
            raise
        at_fdcwd, no_replace = -100, 1
        if rename(at_fdcwd, os.fsencode(staging), at_fdcwd, os.fsencode(destination), no_replace):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), destination)


def publish_copy(source, destination, cancelled, expected=None, progress=lambda text: None):
    """All bytes must reach a sibling file before the final name can appear."""
    stamp = expected or file_stamp(source)
    if not stamp or not stamp[0] or file_stamp(source) != stamp:
        raise ValueError('The reviewed file has changed. Render a new preview.')
    tmp = tempfile.NamedTemporaryFile(
        prefix='.svr-', suffix='.partial' + destination.suffix, dir=destination.parent, delete=False
    )
    staging = Path(tmp.name)
    try:
        with tmp, source.open('rb') as src:
            digest = hashlib.sha256()
            while chunk := src.read(1024 * 1024):
                if cancelled.is_set():
                    return False
                tmp.write(chunk)
                digest.update(chunk)
            tmp.flush()
            os.fsync(tmp.fileno())
        progress('Verifying the reviewed movie…')
        with staging.open('rb') as saved:
            verifier = hashlib.sha256()
            while chunk := saved.read(1024 * 1024):
                if cancelled.is_set():
                    return False
                verifier.update(chunk)
            verified = verifier.digest()
        if staging.stat().st_size != stamp[0] or file_stamp(source) != stamp or verified != digest.digest():
            raise ValueError('The reviewed movie changed during the copy.')
        if cancelled.is_set():
            return False
        publish_new(staging, destination)
        return True
    finally:
        staging.unlink(missing_ok=True)
