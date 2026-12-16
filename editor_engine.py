"""CS:S session, live backbuffer transport and per-job SVR profiles."""
import math
from datetime import datetime, timezone
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import threading
import time

import editor_core as core
from editor_project import save_json, file_stamp, input_stamps
import editor_config as config
from editor_config import MODES, PRESETS as PRESETS, profile

CONTROL = 192
MAGIC = 0x32525653
VERSION = 'TrickSurf Studio 49 preview · SVR 48 · project format 1'
FPS = (24, 25, 30, 50, 60, 90, 100, 120, 144, 240)
SAMPLES = (1, 2, 4, 8, 12, 16, 24, 32)
DIAGNOSTICS = core.ROOT / 'editor-data/diagnostics'
BINARIES = (
    'svr_launcher64.exe',
    'svr_game64.dll',
    'svr_standalone64.dll',
    'svr_shared64.dll',
    'svr_encoder.exe',
    'avcodec-62.dll',
    'avformat-62.dll',
    'avutil-60.dll',
    'swresample-6.dll',
)
DEFAULTS = dict(
    config.RENDER_DEFAULTS,
    setup_done=False,
    auto_live=True,
    headless=True,
    loop=True,
    speed=1.0,
    smooth=100,
    fov=0,
    full=False,
    folder='',
    auto_review=True,
)


# Matches EditorRequest in game_editor.h and SvrPreviewStyle in svr_playlist_capture.h.
HUD = struct.Struct('<7i2I2if2iI9f')
LAYOUT = struct.Struct('<6h3i6hI')
BASE_LAYOUT = [-101] * 6 + [-1] * 3 + [100] * 5 + [0]
CREDIT_BYTES = 2048
POSE_BYTES = 36
PIXELS = CONTROL + HUD.size + CREDIT_BYTES + 32 * POSE_BYTES
WIDTH, HEIGHT = 2560, 1440
KEY_BITS = (128, 8, 256, 512, 16, 1024, 1 << 18, 4, 2)


def runtime_missing():
    required = (
        *BINARIES,
        'svr_tricksurf_camera64.dll',
        'data/games/cstrike_steam.ini',
        'data/profiles/tricksurf.ini',
        'data/profiles/default.ini',
        'data/cfg/svr_movie_start.cfg',
        'data/cfg/svr_movie_end.cfg',
        'data/input/arrow.png',
        *(
            'data/shaders/' + name
            for name in ('convert_nv12', 'convert_yuv422', 'convert_yuv444', 'mosample', 'downsample')
        ),
    )
    return [name for name in required if not (core.RUNTIME / name).exists()]


def failure_details(lines):
    error = next((line for line in reversed(lines) if 'ERROR:' in line), '')
    event = next((line for line in reversed(lines) if line.startswith('TrickSurf:')), '')
    return '. '.join(dict.fromkeys(line.rstrip('. ') for line in (error, event) if line))


def frame_count(rec, fps):
    if hasattr(rec, 'timing'):
        return max(1, core.boundaries([rec.timing()], fps)[0])
    return max(1, math.ceil(rec.duration_ms * fps / 1000 - 1e-8))


def frame_tick(rec, frame, options):
    """HUD, input buttons and camera FOV are evaluated at the last shutter sample."""
    fps, count = options['fps'], options['samples']
    frames = frame_count(rec, fps)
    frame = min(frames - 1, max(0, frame))
    return rec.exposure((frame + 1) * count - 1, fps * count, frame + 1 == frames)[0]


def live_request(rec, tick, options, milliseconds=None, fades=True):
    """Scrub a source tick exactly. Timed playback uses the native shutter clock."""
    info = rec.info
    fps, count = options['fps'], options['samples']
    inside = rec.valid and rec.start <= tick <= rec.end
    frames = frame_count(rec, fps) if inside else 1
    inspect = milliseconds is None
    if inspect:
        milliseconds = (
            rec.time_at(tick)
            if inside and hasattr(rec, 'time_at')
            else info['hold_in_ms'] + (tick - rec.start) * 10 / info['speed']
        )
    frame = min(frames-1, max(0, math.floor(milliseconds*fps/1000 + 1e-8)))

    def sample(i):
        if not inside:
            return rec.sample(tick)
        if inspect and i >= frame * count:
            return rec.sample(tick, True)
        rate = fps * count
        if hasattr(rec, 'exposure'):
            return rec.exposure(i, rate, i + 1 == frames * count)[1]
        elapsed = i*1000 - info['hold_in_ms']*rate
        t = rec.start + elapsed*round(info['speed']*1000)/(10000*rate)
        if i and i+1 == frames*count:
            t = rec.end
        return rec.sample(min(rec.end,max(rec.start,t)),True)

    history = [0.0]*9
    for age in range(1, min(frame, math.ceil(.09*fps))+1):
        bits = sample((frame-age+1)*count-1).buttons
        for k, bit in enumerate(KEY_BITS):
            if not history[k] and bits & bit:
                history[k] = 1 - (age-1)/(.09*fps)

    def resolve(key, default):
        return info[key] if info[key] >= 0 else int(options[default])

    theme = ('classic','glacier','mono','ember').index(info['hud_theme'] or options['theme'])
    title = info['title']
    credit = title + ('\nby '+info['player'] if info['player'] else '')
    raw = credit.encode('utf-16-le')[:CREDIT_BYTES-2]
    if raw and 0xd8 <= raw[-1] <= 0xdb:  # omit a split high surrogate
        raw = raw[:-2]
    header = HUD.pack(theme,info['accent'],resolve('title_enabled','show_credit'),
                      resolve('velo_enabled','show_speed'),resolve('input_enabled','show_keys'),
                      resolve('fade_in_ms','fade') if inside and fades else 0,
                      resolve('fade_out_ms','fade') if inside and fades else 0,
                      frame,frames,fps,count,options['exposure'],('xy','xyz','z').index(options['velocity']),
                      options['key_scale'],min(len(raw),len(title.encode('utf-16-le')))//2,*history)
    # Hold only the speed display between refreshes. The camera, buttons
    # and source-tick inspection always use their original samples.
    refresh = options.get('velo_fps') or fps
    held = None
    if not inspect and inside and refresh < fps:
        first = ((frame * refresh // fps) * fps + refresh - 1) // refresh
        if first != frame:
            held = tuple(sample((first + 1) * count - 1).velocity)
    poses = bytearray()
    for i in range(count):
        pose = sample(frame * count + i)
        if held is not None:
            pose.velocity[:] = held
        poses.extend(bytes(pose))
    return header + raw.ljust(CREDIT_BYTES,b'\0') + poses


def stage(folder, options):
    """Never edit the installed game profile or launcher config in place."""
    for name in BINARIES:
        source = core.RUNTIME / name
        try:
            os.link(source, folder / name)
        except OSError:
            shutil.copy2(source, folder / name)
    for name in ('cfg', 'profiles', 'shaders', 'input'):
        shutil.copytree(core.RUNTIME / 'data' / name, folder / 'data' / name)
    # HDR eye adaptation depends on the number of frames seen. Live scrubs
    # skip intervening views. Apply an optional fixed scale to both paths in
    # the session copy only, after any local user commands have run.
    percent = options.get('hdr_percent', 0)
    if type(percent) is not int or not 0 <= percent <= 300:
        raise ValueError('Use Auto or an HDR scale from 1% to 300%.')
    if percent:
        with (folder / 'data/cfg/svr_movie_start_user.cfg').open('ab') as cfg:
            cfg.write(f'\nmat_force_tonemap_scale {percent / 100:.2f}\n'.encode('ascii'))
    games = folder / 'data/games'
    games.mkdir()
    game_file = core.RUNTIME / 'data' / config.GAME_FILE
    lines = game_file.read_text(encoding='utf-8-sig').splitlines()
    args = config.parse_ini('\n'.join(lines), strict=False).get('args', '-game cstrike')
    w, h, _ = MODES[options['size']]
    args = config.game_args(args, w, h, options.get('audio_enabled', False))
    lines = [line for line in lines if line.partition('=')[0].strip().lower() != 'args']
    (games / game_file.name).write_text('\n'.join([*lines, 'args=' + args]) + '\n', encoding='utf-8')
    path = folder / 'data/profiles/tricksurf.ini'
    text = path.read_text(encoding='utf-8-sig')
    path.write_text(config.render_profile(text, options), encoding='utf-8')


def command(folder, game, movie, control, settings):
    def path(p):
        return str(p) if os.name == 'nt' else 'Z:'+str(p)
    args = [path(folder/'svr_launcher64.exe'), 'cstrike_steam.ini', '--playlist', path(folder/'job.txt'),
            '--output', path(movie)]
    env = dict(os.environ, SVR_EDITOR_CONTROL=path(control), SVR_TRICKSURF_SMOOTH_LOOK='1',
               SVR_TRICKSURF_TIMED_ONLY='1')
    env.pop('SVR_EDITOR_DESKTOP', None)
    if os.name == 'nt':
        if settings['headless']:
            env['SVR_EDITOR_DESKTOP'] = '1'
        return args, env
    tool = core.STEAM / 'steamapps/common/Proton - Experimental/proton'
    compat = game.parents[1] / 'compatdata/240'
    if not tool.is_file() or not (compat / 'pfx').is_dir():
        raise ValueError('Launch Windows CS:S through Proton Experimental once before starting a session.')
    env.update(STEAM_COMPAT_DATA_PATH=str(compat), STEAM_COMPAT_CLIENT_INSTALL_PATH=str(core.STEAM),
               STEAM_COMPAT_INSTALL_PATH=str(game), SteamAppId='240', SteamGameId='240',
               WINEDLLOVERRIDES='dxgi,d3d11,d3d9=n,b', WINEDEBUG='-all', DXVK_LOG_LEVEL='warn',
               DXVK_FRAME_RATE='0', __GL_SYNC_TO_VBLANK='0', vblank_mode='0')
    args = [str(tool), 'runinprefix', *args]
    if settings['headless']:
        if not shutil.which('gamescope'):
            raise ValueError('Install Gamescope for headless capture or select Windowed in SVR settings.')
        # Replays supply the inputs. Polling controllers in headless Gamescope can
        # leave a winedevice process behind after every independent queue job.
        env['WINEDLLOVERRIDES'] += ';winebus.sys='
        w, h, _ = MODES[settings['size']]
        args = ['gamescope', '--backend', 'headless', '-W', str(w), '-H', str(h), '-w', str(w), '-h', str(h), '--', *args]
    return args, env


class StopSignal(threading.Event):
    """Mirror Stop into the shared header immediately, including during finalization."""

    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()
        self.mapping = None

    def bind(self, data):
        with self.lock:
            self.mapping = data
            if data is not None and self.is_set():
                struct.pack_into('<I', data, 8, 1)

    def set(self):
        with self.lock:
            super().set()
            if self.mapping is not None:
                struct.pack_into('<I', self.mapping, 8, 1)


class Engine:
    """Only the worker owns the mapping and child process. Qt exchanges immutable snapshots."""
    def __init__(self, clips, settings, movie=None):
        self.clips = clips
        self.settings = settings.copy()
        self.movie = movie
        self.live = movie is None
        self.cancel = StopSignal()
        self.request = self.image = None
        self.frame = self.total = 0
        self.rate = 0
        self.seq = 0
        self.diagnostics = None
        self.job_id = ''
        self.expected_inputs = None
        self.expected_config = None

    def seek(self, recording, tick, options, milliseconds=None, fades=True):
        payload = live_request(recording, tick, options, milliseconds, fades)
        self.seq = (self.seq + 2) & 0x7ffffffe or 2
        frozen = 0
        if milliseconds is not None and recording.valid and recording.start <= tick <= recording.end:
            fps = options['fps']
            frames = frame_count(recording, fps)
            frame = max(0, min(frames - 1, math.floor(milliseconds * fps / 1000 + 1e-8)))
            tick = frame_tick(recording, frame, options)
            if recording.info.get('freeze'):
                frozen = recording.frozen_samples(frame, fps, options['samples'], frame + 1 == frames)
        fov = recording.fov_at(tick) if hasattr(recording, 'fov_at') else recording.info['fov']
        layout = LAYOUT.pack(*recording.info.get('layout', BASE_LAYOUT), frozen)
        self.request = (self.seq, fov, tick, payload, layout)

    def run(self, report):
        if self.cancel.is_set():
            return
        stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
        self.diagnostics = DIAGNOSTICS / (stamp + ('-' + self.job_id if self.job_id else ''))
        result, reason = None, ''
        with tempfile.TemporaryDirectory(prefix='svr-', ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp).resolve()
            meta = dict(
                version=VERSION,
                utc=stamp,
                output=str(self.movie or 'Live preview'),
                job_id=self.job_id,
                profile=profile(self.settings),
                resolution=self.settings['size'],
                hdr_percent=self.settings.get('hdr_percent', 0),
            )
            self.process_log = folder / 'process.log'
            try:
                self.diagnostics.mkdir(parents=True, exist_ok=True)
                save_json(
                    self.diagnostics / 'session.json',
                    meta
                    | dict(
                        status='Started',
                        frames=0,
                        reason='No final status yet. Check for an active or interrupted session.',
                    ),
                )
                self.process_log = self.diagnostics / 'process.log'
            except OSError:
                report('Could not create the diagnostics folder.')
            try:
                result = self.capture(folder, report)
                return result
            except Exception as exc:
                reason = str(exc)
                raise
            finally:
                try:
                    self.diagnostics.mkdir(parents=True, exist_ok=True)
                    meta.update(
                        output_stamp=file_stamp(result) if result else None,
                        status='Complete' if result else 'Failed' if reason else 'Stopped',
                        reason=reason,
                        frames=self.frame,
                    )
                    save_json(self.diagnostics / 'session.json', meta)
                    for name in (
                        'process.log',
                        'data/svr_log.txt',
                        'data/encoder_log.txt',
                        'data/profiles/tricksurf.ini',
                    ):
                        path = folder / name
                        if path.is_file():
                            shutil.copyfile(path, self.diagnostics / path.name)
                except OSError:
                    report('Could not save the session logs.')

    def check_inputs(self):
        if self.expected_config and config.command_digest(core.RUNTIME) != self.expected_config:
            raise ValueError('CS:S launch or movie commands changed. Check the settings and queue this output again.')
        if self.expected_inputs and self.expected_inputs != [input_stamps(c.file) for c in self.clips]:
            raise ValueError('Queued files changed. Review the cuts and queue this output again.')

    def capture(self, folder, report):
        report('Checking recordings and CS:S…')
        from editor_jobs import Inspector, scan

        inspected = scan(self.clips, self.settings['fps'], Inspector(), self.cancel)
        if not inspected or self.cancel.is_set():
            return
        problems = [f'Clip {i} — {r.problem}' for i, r in enumerate(inspected[0], 1) if r.problem]
        if problems or not self.clips:
            raise ValueError('\n'.join(problems) or 'Choose at least one recording.')
        self.check_inputs()
        game = core.find_game()
        config.check_combination(self.settings)
        extension = config.suffix(self.settings)
        if not self.live:
            if self.movie.is_symlink():
                raise ValueError('Choose a new movie filename.')
            self.movie = self.movie.resolve()
            if self.movie.suffix.lower() != extension or self.movie.exists() or not self.movie.parent.is_dir():
                raise ValueError(f'Choose a new {extension} filename in an existing folder.')
        control = folder / 'control.bin'
        args, env = command(folder, game, self.movie or folder / ('live' + extension), control, self.settings)
        stage(folder, dict(self.settings, audio_enabled=False) if self.live else self.settings)
        (folder / 'job.txt').write_text(
            ''.join(c.line(proton=os.name != 'nt') + '\n' for c in self.clips), encoding='utf-8'
        )
        report('Verifying maps and replay camera…')
        if self.cancel.is_set():
            return
        core.maps.install_maps(
            game, [clip.map for clip in self.clips], core.CATALOG, cancelled=self.cancel.is_set
        )
        if self.cancel.is_set():
            return
        core.maps.install_camera(game, core.RUNTIME, cancelled=self.cancel.is_set)
        self.check_inputs()
        if self.cancel.is_set():
            return
        report('Starting CS:S…')
        with control.open('w+b') as handle, self.process_log.open('wb') as log:
            handle.truncate(PIXELS + WIDTH * HEIGHT * 4 if self.live else CONTROL)
            with mmap.mmap(handle.fileno(), 0) as data:
                if self.cancel.is_set():
                    return
                struct.pack_into('<II', data, 0, MAGIC, int(self.live))
                # A private Gamescope/Proton session must not signal the editor's process group.
                process = subprocess.Popen(
                    args,
                    cwd=folder,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    start_new_session=os.name != 'nt' and self.settings['headless'],
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
                )
                try:
                    state = self.monitor(process, data, report)
                finally:
                    for name in ('svr_log.txt', 'encoder_log.txt'):
                        path = folder / 'data' / name
                        if path.exists():
                            try:
                                shutil.copyfile(path, core.RUNTIME / 'data' / name)
                            except OSError:
                                pass
        if self.cancel.is_set() and state != 5:
            return
        if self.live or state != 5 or not self.movie.is_file() or not self.movie.stat().st_size:
            details = ''
            if (folder / 'data/svr_log.txt').is_file():
                lines = (folder / 'data/svr_log.txt').read_text(errors='replace').splitlines()
                details = failure_details(lines)
            reason = f' {details}.' if details else ''
            raise ValueError(f'CS:S stopped.{reason} Check Setup & logs.')
        return self.movie

    def monitor(self, process, data, report):
        # Header fields and sequence numbers must match game_editor.h.
        pulse = sent = seen = previous = 0
        last, state = None, 0
        started = changed = time.monotonic()
        finishing = stopping = None
        pending = {}
        awaiting = None
        self.cancel.bind(data)
        try:
            while True:
                now = time.monotonic()
                pulse += 1
                struct.pack_into('<I', data, 12, pulse)
                if self.cancel.is_set() and stopping is None:
                    stopping = now
                    report('Closing CS:S…')
                state, frame, total, entry, entries, image, shown, w, h = struct.unpack_from('<9I', data, 64)
                if (state, entry) != last:
                    last = state, entry
                    changed = now
                    if state == 1:
                        report(f'Loading {self.clips[entry-1].map}  ·  {entry} / {entries}')
                    elif state == 2:
                        report('Live CS:S')
                    elif state == 3:
                        report(f'Rendering clip {entry} of {entries}')
                    elif state == 4:
                        report(f'Finalizing {config.suffix(self.settings)[1:].upper()}…')
                    elif state == 5:
                        report('Movie saved  ·  Closing CS:S…')
                if frame != previous:
                    changed = now
                    previous = frame
                    self.frame, self.total = frame, total
                if state == 3 and self.rate == 0:
                    started = now
                    self.rate = -1
                if frame and now-started > .4:
                    self.rate = frame/(now-started)
                req = self.request
                if self.live and req and req[0] != sent:
                    sent, fov, tick, payload, layout = req
                    struct.pack_into('<I', data, 16, sent - 1)
                    struct.pack_into('<i', data, 20, fov)
                    data[24:64] = layout
                    data[CONTROL : CONTROL + len(payload)] = payload
                    struct.pack_into('<I', data, 16, sent)
                    awaiting = awaiting or now
                    pending[sent] = tick
                    if len(pending) > 256:
                        pending.pop(next(iter(pending)))
                if (self.live and image and image != seen and not image & 1 and
                        0 < w <= WIDTH and 0 < h <= HEIGHT and shown in pending):
                    pixels = data[PIXELS:PIXELS+w*h*4]
                    if image == struct.unpack_from('<I', data, 84)[0]:
                        self.image = (image, shown, w, h, pixels, pending[shown])
                        seen = image
                        awaiting = None if sent == shown else now
                if process.poll() is not None:
                    # The engine may finish and exit between two polls. Persist
                    # the terminal frame count for interrupted-job recovery.
                    state, self.frame, self.total = struct.unpack_from('<3I', data, 64)
                    return state
                if state in (5, 6, 7):
                    finishing = finishing or now
                    if now-finishing > 4 and os.name != 'nt' and self.settings['headless']:
                        # Gamescope can outlive the engine when the Steam client holds a display.
                        return state
                if stopping and now-stopping > 20:
                    return state
                if (state != 2 and now - changed > 180) or (state == 2 and awaiting and now - awaiting > 180):
                    raise TimeoutError(
                        'CS:S stopped responding. Check the renderer logs and Steam installation.'
                    )
                time.sleep(0.008 if self.live or state == 4 else 0.05)
        finally:
            self.cancel.bind(None)
            if process.poll() is None:
                struct.pack_into('<I', data, 8, 1)
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)


class MovieFrames(threading.Thread):
    """One decoder and one pending seek. Never block the UI on H.264 keyframe seeks."""
    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.target = 0
        self.playing = False
        self.ready = threading.Event()
        self.closed = False
        self.image = None
        self.error = None
        self.start()

    def seek(self, frame, playing=False):
        self.playing = playing
        self.target = frame
        self.ready.set()

    def close(self):
        self.closed = True
        self.ready.set()

    def run(self):
        try:
            import av
            with av.open(str(self.path)) as container:
                stream = container.streams.video[0]
                # Random access has to decode forward from the nearest keyframe.
                # Enable frame as well as slice threading, with a bounded pool.
                stream.thread_type = 'AUTO'
                stream.thread_count = min(8, os.cpu_count() or 2)
                step = 1/(stream.average_rate * stream.time_base)
                previous = -1
                decoder = None
                while not self.closed:
                    self.ready.wait()
                    self.ready.clear()
                    if self.closed:
                        return
                    wanted = max(0, self.target)
                    if stream.frames:
                        wanted = min(wanted, stream.frames - 1)
                    if self.image and self.image[0] == wanted:
                        continue
                    if decoder is None or wanted <= previous or (not self.playing and wanted - previous > 24):
                        container.seek(int(wanted*step),stream=stream,backward=True)
                        decoder = container.decode(stream)
                    for frame in decoder:
                        previous = round(frame.pts/step)
                        if self.closed:
                            return
                        # During continuous playback keep decoding forward. A scrub
                        # supersedes in-flight work as soon as the next frame arrives.
                        if (
                            self.target != wanted
                            and self.ready.is_set()
                            and (not self.playing or self.target < wanted)
                        ):
                            break
                        if previous >= wanted:
                            converted = frame.reformat(format='bgra')
                            plane = converted.planes[0]
                            if self.target == wanted or (self.playing and self.target >= wanted):
                                self.image = (
                                    previous,
                                    converted.width,
                                    converted.height,
                                    plane.line_size,
                                    bytes(plane),
                                )
                            break
        except Exception as error:
            self.error = f'Could not review the encoded movie — {error}'
