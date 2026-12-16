"""SVR desktop editor model. Paths, credits, sampling, API and render handoff."""
from collections import Counter
import ctypes as C
from dataclasses import dataclass, field
from functools import cache
import json
import os
import http.client
from pathlib import Path
import re
from urllib.parse import quote

from tricksurf import ROOT, config, downloads, maps, runtime_dir
from tricksurf.storage import file_stamp, save_bytes, save_json

RUNTIME = runtime_dir(ROOT)
DOWNLOADS = ROOT / 'tricksurf-downloads'
STEAM = Path.home() / '.local/share/Steam'
CATALOG = maps.read_catalog()


def check_map(stem):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,127}', stem):
        raise ValueError('Enter the map filename without .bsp using letters, numbers, - or _.')
    return stem


def parse_options(parts):
    options = {}
    for pair in parts:
        key, sep, value = pair.partition('=')
        key, value = key.strip(), value.strip()
        if not sep or not key or not value or key in options or '|' in pair:
            raise ValueError(f'Invalid or duplicate option {pair!r}')
        options[key] = value
    return options


@dataclass
class Clip:
    map: str
    file: Path
    options: dict = field(default_factory=dict)
    comments: list = field(default_factory=list)
    enabled: bool = True
    markers: dict = field(default_factory=dict)

    def pairs(self):
        if any(
            not re.fullmatch('[a-z0-9_]+', key) or not value.strip() for key, value in self.options.items()
        ):
            raise ValueError('Invalid or empty clip option.')
        pairs = [f'{key}={value}' for key, value in self.options.items()]
        if any(re.search(r'[|\r\n\0]', pair) for pair in pairs):
            raise ValueError('Remove pipes or newlines from clip settings.')
        return pairs

    def line(self, folder=None, proton=False):
        path = str(self.file.resolve())
        if folder:
            try:
                path = os.path.relpath(path, folder)
            except ValueError:  # Different Windows drives.
                pass
        if proton:
            path = 'Z:' + path
        if re.search(r'[|\r\n\0]', path):
            raise ValueError('Unsupported replay path')
        return '|'.join([check_map(self.map), path, *self.pairs()])


def read_playlist(path):
    clips, comments = [], []
    for n, row in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not row.strip() or row.lstrip().startswith('#'):
            comments.append(row)
            continue
        try:
            stem, name, *pairs = [s.strip() for s in row.split('|')]
            if not name:
                raise ValueError('Missing replay path')
            if os.name != 'nt':
                name = name.replace('\\', '/')
                if name[:3].lower() == 'z:/':
                    name = name[2:]
            clips.append(Clip(check_map(stem), (path.parent / name).resolve(), parse_options(pairs), comments))
            comments = []
        except ValueError as error:
            raise ValueError(f'Line {n} — {error}') from error
    if not clips:
        raise ValueError('The playlist has no clips.')
    return clips, comments


def write_playlist(path, clips, tail=()):
    rows = []
    for clip in clips:
        rows.extend(clip.comments)
        rows.append(clip.line(path.parent))
    save_bytes(path, ('\n'.join([*rows, *tail]) + '\n').encode('utf-8'))


def match_recordings(folder, files):
    """Match moved recordings without conflating same-named files from different maps."""
    paths = list(dict.fromkeys(files))
    names = Counter(p.name.casefold() for p in paths)
    pairs = Counter((p.parent.name.casefold(), p.name.casefold()) for p in paths)
    matches = {}
    for path in paths:
        parent, name = path.parent.name.casefold(), path.name.casefold()
        candidate = folder / path.name
        if names[name] > 1:
            if not parent or pairs[parent, name] > 1:
                continue
            if folder.name.casefold() != parent:
                candidate = folder / path.parent.name / path.name
        if candidate.is_file():
            matches[path] = candidate
    return matches


def record_metadata(file):
    try:
        sidecar = file.with_name('record.json')
        if sidecar.stat().st_size > 65536:
            return {}
        record = json.loads(sidecar.read_text(encoding='utf-8-sig'))
        if Path(record['replay_path'].replace('\\', '/')).name == file.name:
            return record
    except (KeyError, OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


def suggested_map(file):
    record = record_metadata(file)
    name = record.get('map', '')
    if not isinstance(name, str):
        return ''
    stem = record.get('bsp') or CATALOG.get(name, {}).get('bsp', name)
    return stem if isinstance(stem, str) and re.fullmatch('[a-zA-Z0-9_-]{1,127}', stem) else ''


class Pose(C.Structure):
    _fields_ = [('eye', C.c_float * 3), ('velocity', C.c_float * 3),
                ('pitch', C.c_float), ('yaw', C.c_float), ('buttons', C.c_uint32)]


@cache
def native():
    path = RUNTIME / 'svr_preview64.dll' if os.name == 'nt' else ROOT / 'build/libsvr_preview.so'
    dll = C.CDLL(str(path))
    ptr, string, scalar, size = C.c_void_p, C.c_char_p, C.c_float, C.c_uint
    real, integer = C.c_double, C.c_int
    for name, result, args in [
        ('preview_open', ptr, [string, string]),
        ('preview_close', None, [ptr]),
        ('preview_info', string, [ptr]),
        ('preview_error', string, []),
        ('preview_sample', None, [ptr, C.c_double, C.c_bool, C.POINTER(Pose)]),
        ('preview_graph', None, [ptr, ptr]),
        ('preview_tracks', None, [ptr, ptr, ptr]),
        ('preview_schedule', None, [ptr, integer, integer, ptr]),
        ('preview_tick', real, [ptr, real]),
        ('preview_time', real, [ptr, real]),
        ('preview_fov', integer, [ptr, real]),
        ('preview_freezes', size, [ptr, C.c_int64, integer, integer, C.c_bool]),
        ('preview_exposure', real, [ptr, C.c_int64, integer, C.c_bool, ptr]),
        ('preview_draw', C.c_int, [ptr, size, size, ptr, size, ptr, size, ptr, scalar, scalar, scalar]),
    ]:
        function = getattr(dll, name)
        function.restype, function.argtypes = result, args
    return dll


class Recording:
    handle = None

    def __init__(self, clip):
        self.dll = native()
        options = ''.join('|' + pair for pair in clip.pairs())
        self.handle = self.dll.preview_open(str(clip.file).encode(), options.encode())
        if not self.handle:
            raise ValueError(f"{clip.file.name} — {self.dll.preview_error().decode('utf-8', 'replace')}")
        self.info = json.loads(self.dll.preview_info(self.handle))
        self.count = self.info['count']
        self.start, self.end = self.info['start'], self.info['end']
        self.valid = 0 <= self.start <= self.end < self.count
        self.motion_ms = self.info['variable_ms'] or (self.end - self.start + 1) * 10 / self.info['speed']
        self.duration_ms = self.motion_ms + self.info['hold_in_ms'] + self.info['hold_out_ms']

    def __del__(self):
        if self.handle:
            self.dll.preview_close(self.handle)

    def graph(self):
        data = ((C.c_float * 4) * self.count)()
        self.dll.preview_graph(self.handle, data)
        return data

    def sample(self, tick, cut=False):
        out = Pose()
        self.dll.preview_sample(self.handle, tick, cut, C.byref(out))
        return out

    def at_ms(self, ms):
        tick = self.dll.preview_tick(self.handle, ms)
        return min(self.end, max(self.start, tick))

    def time_at(self, tick):
        return self.dll.preview_time(self.handle, tick)

    def fov_at(self, tick):
        return self.dll.preview_fov(self.handle, tick)

    def frozen_samples(self, frame, fps, count, last):
        return self.dll.preview_freezes(self.handle, frame * count, fps * count, count, last)

    def exposure(self, index, rate, last=False):
        pose = Pose()
        tick = self.dll.preview_exposure(self.handle, index, rate, last, C.byref(pose))
        return tick, pose

    def tracks(self):
        keys, hull = (C.c_uint32 * self.count)(), (C.c_uint8 * self.count)()
        self.dll.preview_tracks(self.handle, keys, hull)
        return keys, hull

    def timing(self):
        return (
            self.end - self.start + 1,
            round(self.info['speed'] * 1000),
            self.info['hold_in_ms'] + self.info['hold_out_ms'],
            self.info['variable_ms'],
        )


def boundaries(timings, fps):
    n = len(timings)
    rows = (C.c_double * (4 * n))(*(v for timing in timings for v in timing))
    ends = (C.c_int64 * n)()
    native().preview_schedule(rows, n, fps, ends)
    return list(ends)


def validate(clips):
    for n, clip in enumerate(clips, 1):
        try:
            clip.line()
            if not Recording(clip).valid:
                raise ValueError('Check the first and last ticks.')
        except (OSError, ValueError) as exc:
            raise ValueError(f'Clip {n} — {exc}') from exc


def find_game():
    # Locate maps, the camera and CS:S using the same target as the launcher.
    path = RUNTIME / 'data' / config.GAME_FILE
    if path.is_file():
        text = path.read_text(encoding='utf-8-sig')
        config.validate_file(config.GAME_FILE, text)
        info = config.parse_ini(text)
        executable = config.game_executable(info)
    else:
        executable = Path('common/Counter-Strike Source/cstrike_win64.exe')
    if executable.is_absolute():
        if executable.is_file() and (executable.parent / 'cstrike').is_dir():
            return executable.parent.resolve()
        raise ValueError(f'Check other_path in {path.name}. Could not find CS:S at {executable}.')
    if os.name == 'nt':
        return maps.find_game(executable)
    vdf = STEAM / 'steamapps/libraryfolders.vdf'
    libraries = [STEAM]
    if vdf.is_file():
        libraries.extend(Path(p) for p in re.findall(r'"path"\s*"([^"]+)"', vdf.read_text(), re.I))
    for root in libraries:
        target = root / 'steamapps' / executable
        if target.is_file() and (target.parent / 'cstrike').is_dir():
            return target.parent.resolve()
    raise ValueError('Could not find the Windows x64 version of CS:S. Launch Steam App 240 once.')


def render(clips, movie, progress):
    from tricksurf.engine import DEFAULTS, Engine
    return Engine(clips, DEFAULTS, movie).run(progress)


def run_details(meta):
    """Keep time and speed values aligned, even if one result is incomplete."""
    kinds = meta.get('kinds')
    kinds = [k for k in ('time', 'speed') if isinstance(kinds, list) and k in kinds]
    results = meta.get('results')

    def metric(key):
        values = []
        for kind in kinds:
            row = results.get(kind) if isinstance(results, dict) else None
            value = row.get(key) if isinstance(row, dict) else None
            if type(value) in (float, int) and key != 'rank':
                value = f'{value:.3f}' if key == 'duration' else f'{value:.1f}'
            values.append(str(value) if value is not None else '—')
        return ' / '.join(dict.fromkeys(values)) or '—'

    return [
        ' / '.join(k.title() for k in kinds),
        metric('rank'),
        metric('duration'),
        metric('speed'),
        str(meta['style']) if meta.get('style') is not None else '—',
        str(meta['repetition']) if meta.get('repetition') is not None else '—',
    ]


class Library:
    """One rate-limited API client, shared by map browsing, pasted links and downloads."""
    def __init__(self, api=None):
        self.api = api or downloads.Api()
        self.maps = {}
        self.catalog_tricks = {}

    def fetch_maps(self):
        self.maps = {m['name']: int(m['id']) for m in self.api.json('/maps')
                     if re.fullmatch('[a-zA-Z0-9_-]{1,127}', m['name'])}
        return sorted(self.maps)

    def tricks(self, name):
        rows = self.api.json(f'/games/1/maps/{self.maps[name]}/tricks')
        self.catalog_tricks[name] = {int(t['id']): t for t in rows}
        return sorted(((t['name'], int(t['id']), t.get('tier')) for t in rows), key=lambda t: t[0].casefold())

    def resolve(self, link):
        name, slug = downloads.link_segments(link)
        if not self.maps:
            self.fetch_maps()
        ref = next((i for m, i in self.maps.items() if name in (m.lower(), str(i))), None)
        if ref is None:
            raise ValueError('Unknown TrickSurf map.')
        result = self.api.json(f'/resolve/maps/{ref}/tricks/{quote(slug, safe="")}')
        name = next(m for m, i in self.maps.items() if i == int(result['map_id']))
        return self.records(name, int(result['id']))

    def records(self, name, trick_id, refresh=False):
        base = f'/games/1/maps/{self.maps[name]}/tricks/{trick_id}'
        trick = self.catalog_tricks.get(name, {}).get(trick_id) or self.api.json(base)
        if int(trick['id']) != trick_id or not trick['name']:
            raise ValueError('Missing trick metadata')
        seen, items = set(), []
        for row in self.api.json(base + '/records', **({'refresh': True} if refresh else {})):
            for kind in ('time', 'speed'):
                token = row.get(kind + '_replay')
                if token and token not in seen:
                    seen.add(token)
                    items.append((row, kind, token))
        return name, trick, items

    def refresh_saved(self, paths, progress, cancelled=lambda: False):
        """Refresh only selected metadata, once per leaderboard. Never replace a recording."""
        from datetime import datetime, timezone

        groups = {}
        for path in paths:
            record = record_metadata(path)
            if not record:
                continue
            key = (record.get('map'), record.get('trick_id'))
            if isinstance(key[0], str) and type(key[1]) is int:
                groups.setdefault(key, []).append(path)
        if groups and not self.maps:
            self.fetch_maps()
        count = 0
        for n, ((name, trick_id), files) in enumerate(groups.items(), 1):
            if cancelled():
                break
            if name not in self.maps:
                continue
            progress(f'Refreshing leaderboard {n} of {len(groups)}…')
            _, _, items = self.records(name, trick_id, refresh=True)
            by_url = {
                downloads.API + '/replays/' + quote(token, safe=''): (row, token) for row, _, token in items
            }
            for path in files:
                if cancelled():
                    break
                sidecar = path.with_name('record.json')
                before = file_stamp(sidecar)
                meta = record_metadata(path)
                match = by_url.get(meta.get('replay_url'))
                if not match or meta.get('map') != name or meta.get('trick_id') != trick_id:
                    continue
                row, token = match
                if int(row['player_id']) != meta.get('player_id') or not path.is_file():
                    continue
                updated = meta | downloads.leaderboard_fields(row, token)
                updated.setdefault(
                    'downloaded',
                    datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec='seconds'),
                )
                if updated != meta and before == file_stamp(sidecar):
                    save_json(sidecar, updated)
                    count += 1
        return count

    def download(self, name, trick, items, progress, output=DOWNLOADS, cancelled=lambda: False):
        bsp = check_map(CATALOG.get(name, {}).get('bsp', name))
        clips, errors = [], []
        for n, (row, kind, token) in enumerate(items, 1):
            if cancelled():
                errors.append('Download stopped. Completed recordings were kept.')
                break
            progress(f'Downloading {n} / {len(items)}   ·   {trick["name"]}')
            try:
                path, _ = downloads.download_record(self.api, output, check_map(name), bsp, trick, row, token)
                clip = Clip(bsp, (output / path).resolve())
                if not Recording(clip).valid:
                    raise ValueError('The timed range is outside the recording.')
                clips.append(clip)
            except (OSError, KeyError, ValueError, http.client.HTTPException) as error:
                errors.append(f'{token} — {error}')
                if downloads.terminal_http_error(error):
                    break
        if clips:
            write_playlist(output / ('editor.partial.txt' if errors else 'editor.txt'), clips)
        return clips, errors
