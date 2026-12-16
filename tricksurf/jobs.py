"""Render planning and a restartable journal. No game or Qt needed."""

import json
import math
import os
import re
import string
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from tricksurf import config, core
from tricksurf.project import PROJECT_KEYS, decode_clip, encode_clip
from tricksurf.storage import file_stamp, input_stamps, save_json

JOINED, SEPARATE, GROUPED = 'Joined playlist', 'Separate clips', 'Group by map'


@dataclass
class Inspection:
    info: dict
    timing: tuple
    duration: float
    thumbnail: tuple
    problem: str = ''
    camera: tuple = ()
    inputs: tuple = ()


class Inspector:
    """Cache compact readouts, never whole recordings. Safe to share between scans."""

    def __init__(self):
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def inspect(self, c):
        key = (c.file, tuple(c.options.items()), *input_stamps(c.file))
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        try:
            if not key[2]:
                raise ValueError('Missing replay')
            r = core.Recording(c)
            if not r.valid:
                raise ValueError('Invalid cut')
            # A miniature of the actual cut's route, independent of map availability.
            ticks = sorted(set(round(r.start + (r.end - r.start) * i / 23) for i in range(24)))
            thumb = tuple(tuple(r.sample(t).eye[:2]) for t in ticks)
            middle = (r.start + r.end) / 2
            result = Inspection(
                r.info,
                r.timing(),
                r.duration_ms,
                thumb,
                camera=(bytes(r.sample(middle, True)), r.fov_at(middle)),
            )
        except (ValueError, OSError, OverflowError) as exc:
            result = Inspection({}, (), 0, (), str(exc))
        result.inputs = key[2:]
        with self.lock:
            self.cache[key] = result
            if len(self.cache) > 5000:
                self.cache.popitem(last=False)
        return result


def scan(clips, fps, inspector, cancel=None):
    records = []
    for c in clips:
        if cancel and cancel.is_set():
            return None
        result = inspector.inspect(c)
        try:
            core.check_map(c.map)
            c.line()
        except ValueError as exc:
            issue = 'Choose BSP' if not c.map else str(exc)
            result = replace(result, problem=' · '.join(filter(None, (result.problem, issue))))
        records.append(result)
    active = [i for i, (c, r) in enumerate(zip(clips, records)) if c.enabled and r.timing]
    ends = core.boundaries([records[i].timing for i in active], fps) if active else []
    frames = [0] * len(clips)
    for i, start, end in zip(active, [0] + ends, ends):
        frames[i] = end - start
        if start == end:
            r = records[i]
            records[i] = replace(r, problem=' · '.join(filter(None, (r.problem, 'Zero output frames'))))
    return records, frames


def groups(clips, mode, indices=None):
    """Retain original playlist positions for a single cut or a queued subset."""
    grouped = OrderedDict()
    rows = enumerate(clips, 1) if indices is None else zip(indices, clips, strict=True)
    for i, c in rows:
        if not c.enabled:
            continue
        key = 0 if mode == JOINED else i if mode == SEPARATE else c.map.casefold()
        grouped.setdefault(key, []).append((i, c))
    return list(grouped.values())


def output_name(template, index, c, info, extension='.mp4'):
    values = dict(
        index=index,
        map=c.map,
        trick=info.get('title') or c.file.stem,
        player=info.get('player') or 'unknown',
        file=c.file.stem,
    )
    for _, key, spec, conversion in string.Formatter().parse(template):
        if key is None:
            continue
        if (
            key not in values
            or conversion
            or (spec and not (key == 'index' and re.fullmatch('0?[1-9]d', spec)))
        ):
            raise ValueError('Use {index:03d}, {map}, {trick}, {player} or {file} in the filename.')
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', template.format(**values)).strip(' .')
    if name.lower().endswith(('.mp4', '.mov')):
        if not name.lower().endswith(extension):
            raise ValueError(f'Use {extension} for the chosen video encoder.')
        name = name[:-4]
    if (
        not name
        or len(name) > 180
        or re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', name.split('.')[0], re.I)
    ):
        raise ValueError('Choose a shorter, valid movie filename.')
    return name + extension


@dataclass
class Job:
    clips: list
    movie: Path
    settings: dict
    frames: int
    indices: list
    inputs: list


def plan(clips, settings, mode, folder, template, inspector, cancel=None, game_checks=True, *, indices=None):
    """Each independent output resets the cumulative scheduler."""
    problems, outputs = [], []
    extension = config.suffix(settings)
    container = extension[1:].upper()
    maps = set()
    names = set()
    if mode not in (JOINED, SEPARATE, GROUPED):
        return [], ['Select an output mode.']
    if mode == JOINED and (
        not template
        or re.search(r'[<>:"/\\|?*\x00-\x1f]', template)
        or template != Path(template).name
        or re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', template.split('.')[0], re.I)
    ):
        problems.append(f'Use a valid {container} filename without a folder or reserved characters.')
    if not folder.is_dir() or not os.access(folder, os.W_OK):
        problems.append(f'Choose a writable output folder — {folder}')
    try:
        config.validate_settings({k: settings[k] for k in PROJECT_KEYS if k in settings})
        config.check_combination(config.RENDER_DEFAULTS | settings)
    except ValueError as exc:
        problems.append(str(exc))
    if not any(c.enabled for c in clips):
        problems.append('Enable at least one clip.')
    # Reserve space for the longest native staging filename in either container.
    prefix = '' if os.name == 'nt' else 'Z:'
    staging = prefix + str(folder.absolute() / ('.svr-4294967295-18446744073709551615.partial' + extension))
    if len(staging.encode()) >= 256:
        problems.append('Choose a shorter output folder for encoder staging.')
    for n, g in enumerate(groups(clips, mode, indices), 1):
        if cancel and cancel.is_set():
            return [], ['Cancelled']
        ids, parts = map(list, zip(*g))
        result = scan(parts, settings['fps'], inspector, cancel)
        if not result:
            return [], ['Cancelled']
        records, frames = result
        for i, c, r in zip(ids, parts, records):
            if r.problem:
                problem = r.problem.removeprefix(f'{c.file.name} — ')
                problems.append(f'Clip {i} · {c.map or "No map"} · {c.file.name} — {problem}')
            if c.map:
                maps.add(c.map)
        try:
            movie = folder / (
                output_name(template, n, parts[0], records[0].info, extension) if mode != JOINED else template
            )
        except ValueError as exc:
            if str(exc) not in problems:
                problems.append(str(exc))
            continue
        key = str(movie.absolute()).casefold()
        if key in names:
            problems.append(f'Duplicate output — {movie.name}. Include {{index}}.')
        if movie.suffix.lower() != extension:
            problems.append(f'Use {extension} for the selected encoder — {movie.name}')
        elif movie.exists() or movie.is_symlink():
            problems.append(f'Choose a new {container} — {movie.name}')
        if len((prefix + str(movie.absolute())).encode('utf-16-le')) // 2 >= 260:
            problems.append(f'Output path too long — {movie.name}')
        names.add(key)
        outputs.append(Job(parts, movie, settings.copy(), sum(frames), ids, [r.inputs for r in records]))
    if game_checks:
        from tricksurf import engine as eng

        for path in eng.runtime_missing():
            problems.append(f'Missing renderer file — {path}')
        try:
            game = core.find_game()
            try:
                core.maps.camera_status(game, core.RUNTIME)
            except (ValueError, OSError) as exc:
                problems.append(str(exc))
            for name in sorted(maps):
                if cancel and cancel.is_set():
                    return [], ['Cancelled']
                try:
                    core.maps.check_install(game, core.check_map(name), core.CATALOG)
                except (ValueError, OSError) as exc:
                    problems.append(str(exc))
            eng.command(folder, game, folder / ('test' + extension), folder / 'control', settings)
        except (ValueError, OSError) as exc:
            problems.append(str(exc))
    return outputs, problems


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def validate_row(row):
    required = {'id', 'state', 'movie', 'clips', 'settings', 'frames', 'indices', 'inputs', 'created'}
    if not isinstance(row, dict) or not required <= row.keys():
        raise ValueError('Incomplete job in render history')
    if (
        any(not isinstance(row.get(k, ''), str) for k in ('id', 'movie', 'created', 'reason', 'logs'))
        or not re.fullmatch('[0-9a-f]{32}', row['id'])
        or row['state']
        not in ('Queued', 'Running', 'Checking', 'Failed', 'Complete', 'Cancelled', 'Interrupted')
        or '\0' in row['movie']
        or not Path(row['movie']).is_absolute()
        or Path(row['movie']).suffix.lower() not in ('.mp4', '.mov')
        or not isinstance(row['clips'], list)
        or not row['clips']
        or not isinstance(row['indices'], list)
        or not isinstance(row['inputs'], list)
        or len(row['clips']) != len(row['indices'])
        or len(row['inputs']) != len(row['clips'])
        or type(row['frames']) is not int
        or row['frames'] < 1
        or any(type(i) is not int or i < 1 for i in row['indices'])
        or not isinstance(row['settings'], dict)
        or type(row['settings'].get('headless')) is not bool
    ):
        raise ValueError('Invalid job in render history')
    for clip, stamps in zip(row['clips'], row['inputs']):
        if (
            not isinstance(clip, dict)
            or not isinstance(clip.get('file'), str)
            or not clip['file']
            or '\0' in clip['file']
            or clip.get('enabled', True) is not True
            or not isinstance(stamps, (tuple, list))
            or len(stamps) != 3
            or any(
                value is not None
                and (
                    not isinstance(value, (list, tuple))
                    or len(value) != 2
                    or any(type(n) is not int for n in value)
                )
                for value in stamps
            )
        ):
            raise ValueError('Invalid recording in render history')
    if 'elapsed' in row and (
        type(row['elapsed']) not in (int, float) or not math.isfinite(row['elapsed']) or row['elapsed'] <= 0
    ):
        raise ValueError('Invalid elapsed time in render history')
    row['settings'].setdefault('hdr_percent', 0)  # Older jobs used engine-controlled brightness.
    for k, value in config.ADVANCED.items():
        row['settings'].setdefault(k, value)
    config.validate_settings({k: row['settings'][k] for k in PROJECT_KEYS})
    if Path(row['movie']).suffix.lower() != config.suffix(row['settings']):
        raise ValueError('Render history contains a mismatched output format')
    if 'config_hash' in row and (not isinstance(row['config_hash'], str) or not re.fullmatch('[0-9a-f]{64}', row['config_hash'])):
        raise ValueError('Invalid configuration fingerprint in render history')


def recover_output(row, diagnostics):
    """A final name alone cannot establish ownership after a crash."""
    movie = Path(row['movie'])
    stamp = file_stamp(movie)
    if not stamp or not stamp[0] or movie.is_symlink():
        return None
    for receipt in diagnostics.glob('*-' + row['id'] + '/session.json'):
        try:
            meta = json.loads(receipt.read_bytes())
            if (
                meta['job_id'] == row['id']
                and meta['status'] == 'Complete'
                and Path(meta['output']) == movie.resolve()
                and meta['output_stamp'] == list(stamp)
                and meta['frames'] == row['frames']
            ):
                return receipt.parent
        except (ValueError, TypeError, OSError, KeyError):
            continue
    return None


class Journal:
    """Immutable render inputs. A crash never silently re-runs a job."""

    def __init__(self, path):
        self.path = path
        self.rows = []
        self.error = ''
        self.stamp = file_stamp(path)
        if path.exists():
            try:
                rows = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(rows, list):
                    raise ValueError('Invalid render history')
                seen = set()
                for row in rows:
                    validate_row(row)
                    if row['id'] in seen:
                        raise ValueError('Duplicate job in render history')
                    seen.add(row['id'])
                    if row['state'] in ('Running', 'Checking'):
                        row['state'] = 'Interrupted'
                self.rows = rows
            except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
                self.error = 'Preserved unreadable render history — ' + str(exc)

    def save(self):
        if self.error:
            raise ValueError('Cannot overwrite unreadable render history — ' + self.error)
        if self.stamp != file_stamp(self.path):
            raise ValueError(
                'Render history changed in another window. Reopen Studio to load the latest queue.'
            )
        save_json(self.path, self.rows)
        self.stamp = file_stamp(self.path)

    def append(self, jobs):
        config_hash = config.command_digest(core.RUNTIME)
        rows = [
            dict(
                id=uuid.uuid4().hex,
                created=now(),
                state='Queued',
                movie=str(j.movie.absolute()),
                clips=[encode_clip(c, self.path.parent) for c in j.clips],
                settings=j.settings.copy(),
                config_hash=config_hash,
                indices=j.indices,
                frames=j.frames,
                inputs=j.inputs,
            )
            for j in jobs
        ]
        for row in rows:
            validate_row(row)
        self.rows += rows
        try:
            self.save()
        except Exception:
            if rows:
                del self.rows[-len(rows) :]
            raise
        return rows

    def job(self, row):
        return Job(
            [decode_clip(c, self.path.parent) for c in row['clips']],
            Path(row['movie']),
            row['settings'].copy(),
            row['frames'],
            row['indices'],
            [tuple(tuple(s) if s else None for s in stamps) for stamps in row['inputs']],
        )

    def rate(self, opts):
        keys = ('size', 'fps', 'samples', 'video_encoder', 'video_dnxhr_profile', 'video_x264_intra', 'preset', 'crf', 'audio_enabled')
        matches = [
            row
            for row in self.rows
            if row.get('elapsed')
            and row['state'] == 'Complete'
            and all(row['settings'].get(k) == opts[k] for k in keys)
        ][-8:]
        if matches:
            return sum(row['frames'] for row in matches) / sum(row['elapsed'] for row in matches)
