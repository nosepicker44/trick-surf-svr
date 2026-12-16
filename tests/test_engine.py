"""Desktop engine protocol and per-session settings tests. No game needed."""
from pathlib import Path
import os
import shutil
import struct
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from stock_fixtures import write_stock_fixtures
from tricksurf import config, core, engine


# Values from HudTheme in src/tricksurf/clip.h, independent of UI ordering.
HUD_IDS = {'classic': 0, 'glacier': 1, 'mono': 2, 'ember': 3}


class FakeProcess:
    def __init__(self, data, sequence):
        self.data = data
        self.sequence = iter(sequence)
        self.finished = False

    def poll(self):
        try:
            state, frame = next(self.sequence)
        except StopIteration:
            self.finished = True
            return 0
        struct.pack_into('<5I', self.data, 64, state, frame, 100, 1, 1)
        return None


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.clip = engine.core.Clip('de_dust2', self.folder/'run.replay')

    def test_capture_diagnostic_retains_native_error_and_location(self):
        lines = [
            'TrickSurf: loading line 1, map de_train',
            'ERROR: Unexpected D3D9 surface 480 x 270',
            'TrickSurf: playlist line 1 (train.replay)',
            'TrickSurf: capture failed at frame 0, sample 1',
            'Ending movie after 0.00 seconds',
        ]
        self.assertEqual(engine.failure_details(lines), lines[1] + '. ' + lines[3])
        self.assertEqual(engine.failure_details([]), '')

    @unittest.skipIf(os.name == 'nt', 'Proton launch options are Linux only')
    def test_device_override_only_applies_to_headless_proton_jobs(self):
        apps = self.folder / 'steamapps'
        game = apps / 'common/Counter-Strike Source'
        proton = apps / 'common/Proton - Experimental/proton'
        proton.parent.mkdir(parents=True)
        proton.touch()
        (apps / 'compatdata/240/pfx').mkdir(parents=True)
        with (
            patch.object(engine.core, 'STEAM', self.folder),
            patch.object(engine.shutil, 'which', return_value='gamescope'),
        ):
            for headless in (True, False):
                args, env = engine.command(
                    self.folder, game, self.folder / 'job.mp4', self.folder / 'control',
                    dict(engine.DEFAULTS, headless=headless),
                )
                self.assertEqual(args[0], 'gamescope' if headless else str(proton))
                self.assertIn('dxgi,d3d11,d3d9=n,b', env['WINEDLLOVERRIDES'])
                self.assertEqual('winebus.sys=' in env['WINEDLLOVERRIDES'].split(';'), headless)

    def test_frame_status(self):
        job = engine.Engine([self.clip],engine.DEFAULTS,self.folder/'new.mp4')
        data = bytearray(engine.CONTROL)
        process = FakeProcess(data, [(1,0),(3,0),(3,25),(3,100),(4,100),(5,100)])
        events = []
        with patch.object(engine.time, 'sleep'):
            self.assertEqual(5,job.monitor(process,data,events.append))
        self.assertEqual((100,100), (job.frame,job.total))
        self.assertIn('Rendering clip 1 of 1',events)
        self.assertIn('Finalizing MP4…',events)

    def test_shared_frame_and_camera(self):
        job = engine.Engine([self.clip],engine.DEFAULTS)
        pose = engine.core.Pose()
        pose.eye[2] = 64
        pose.yaw = 179
        rec = SimpleNamespace(info=dict(fov=90, speed=1, title='雪', player='Zoë', hud_theme='ember',
                                        accent=0xff0077, hold_in_ms=0, title_enabled=1, input_enabled=0,
                                        velo_enabled=-1, fade_in_ms=30, fade_out_ms=-1),
                              valid=True,start=0,end=99,duration_ms=1000,sample=lambda *_:pose)
        job.seek(rec,11,engine.DEFAULTS)
        self.assertEqual(engine.PIXELS, 192+3296)
        data = bytearray(engine.PIXELS + 4)
        process = FakeProcess(data,[(2,0)])
        struct.pack_into('<4I',data,84,2,job.seq,1,1)
        data[engine.PIXELS:]=bytes([1,2,3,4])
        with patch.object(engine.time, 'sleep'):
            self.assertEqual(2,job.monitor(process,data,lambda _:None))
        self.assertEqual(struct.unpack_from('<Ii',data,16),(2,90))
        style = engine.HUD.unpack_from(data,engine.CONTROL)
        self.assertEqual(style[:11],(3,0xff0077,1,1,0,30,240,13,120,120,8))
        self.assertEqual(style[14],1)
        credit = engine.CONTROL+engine.HUD.size
        self.assertEqual(data[credit:credit+16].decode('utf-16-le'),'雪\nby Zoë')
        self.assertEqual(struct.unpack_from('<8fI',data,credit+2048),(0,0,64,0,0,0,0,179,0))
        self.assertEqual(job.image,(2,2,1,1,bytes([1,2,3,4]),11))
        data[84] = 3  # odd image sequence is still being copied
        job.image = None
        with patch.object(engine.time, 'sleep'):
            job.monitor(FakeProcess(data,[(2,0)]),data,lambda _:None)
        self.assertIsNone(job.image)

    @unittest.skipUnless(
        (core.RUNTIME / 'svr_preview64.dll' if os.name == 'nt' else core.ROOT / 'build/libsvr_preview.so').is_file(),
        'build the preview library first',
    )
    def test_live_theme_and_accent_precedence_on_repeated_clips(self):
        replay = write_stock_fixtures(self.folder) / 'train.replay'
        replay.with_suffix('.replay.ini').write_text('hud_theme=ember\naccent=#0aBcDe\n')

        def live_style(options, **overrides):
            rec = core.Recording(core.Clip('de_train', replay, overrides))
            payload = engine.live_request(rec, rec.start, options)
            return engine.HUD.unpack_from(payload)[:2]

        self.assertEqual(live_style(engine.DEFAULTS), (3, 0x0ABCDE))
        self.assertEqual(live_style(engine.DEFAULTS, hud_theme='auto', accent='auto'), (1, -1))
        for theme, wire_id in HUD_IDS.items():
            with self.subTest(theme=theme):
                options = dict(engine.DEFAULTS, theme=theme)
                self.assertEqual(live_style(options, hud_theme='auto', accent='auto'), (wire_id, -1))
                self.assertEqual(live_style(engine.DEFAULTS, hud_theme=theme, accent='#000000'), (wire_id, 0))
                self.assertEqual(live_style(options), (3, 0x0ABCDE))

    def test_stage_isolated_profile(self):
        runtime = self.folder / 'runtime'
        for d in ('cfg', 'profiles', 'shaders', 'input', 'games'):
            (runtime / 'data' / d).mkdir(parents=True)
        profile = Path('data/profiles/tricksurf.ini')
        base = Path('data/profiles/default.ini')
        original = 'video_fps=120\nvelo_font=Arial\nhud_theme=classic\ninput_active_color=1 2 3 255\n'
        (runtime / profile).write_text(original)
        (runtime / base).write_text('video_fps=30\n')
        game = Path('data/games/cstrike_steam.ini')
        (runtime / game).write_text('args=-game cstrike -fullscreen -w 1920 -h 1080\n')
        with patch.object(core, 'RUNTIME', runtime), patch.object(engine, 'BINARIES', ()):
            for theme in HUD_IDS:
                with self.subTest(theme=theme):
                    session = self.folder / theme
                    session.mkdir()
                    options = dict(engine.DEFAULTS, fps=60, samples=1, size='720p', theme=theme)
                    engine.stage(session, options)
                    staged = config.parse_ini((session / profile).read_text(encoding='utf-8'))
                    self.assertEqual(staged['hud_theme'], theme)
                    self.assertNotIn('input_active_color', staged)
                    self.assertEqual(staged['video_fps'], '60')
                    self.assertEqual(staged['motion_blur_enabled'], '0')
                    self.assertEqual(staged['velo_font'], 'Arial')
                    self.assertEqual((session / base).read_text(), 'video_fps=30\n')
                    self.assertIn('-w 1280 -h 720', (session / game).read_text())
                    self.assertFalse((session / 'data/cfg/svr_movie_start_user.cfg').exists())
        self.assertEqual((runtime / profile).read_text(), original)

    def test_fixed_hdr_is_isolated_and_preserves_local_commands(self):
        runtime = self.folder / 'runtime'
        for name in ['cfg', 'profiles', 'shaders', 'input', 'games']:
            (runtime / 'data' / name).mkdir(parents=True)
        startup = Path('data/cfg/svr_movie_start_user.cfg')
        original = b'// local settings\r\nfps_max 0'
        (runtime / startup).write_bytes(original)
        (runtime / 'data/games/cstrike_steam.ini').write_text('args=-game cstrike\n')
        (runtime / 'data/profiles/tricksurf.ini').touch()
        with patch.object(engine.core, 'RUNTIME', runtime), patch.object(engine, 'BINARIES', ()):
            for pct in (0, 50, 125, 300):
                session = self.folder / str(pct)
                engine.stage(session, dict(engine.DEFAULTS, hdr_percent=pct))
                extra = f'\nmat_force_tonemap_scale {pct / 100:.2f}\n'.encode() if pct else b''
                self.assertEqual((session / startup).read_bytes(), original + extra)
                self.assertEqual((runtime / startup).read_bytes(), original)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg CLI needed to generate a movie')
    def test_encoded_seek(self):
        try:
            import av
        except ImportError:
            self.skipTest('PyAV unavailable')
        path = self.folder/'clip.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=96x54:rate=60:duration=1',
                        '-c:v','libx264',str(path)],check=True)
        review = engine.MovieFrames(path)
        self.addCleanup(review.close)
        previous = {}
        for target in (42,11,12,59,0,42):
            review.seek(target)
            limit = time.monotonic()+5
            while (not review.image or review.image[0]!=target) and not review.error and time.monotonic()<limit:
                time.sleep(.005)
            self.assertIsNone(review.error)
            self.assertEqual(review.image[:3],(target,96,54))
            self.assertEqual(previous.setdefault(target,review.image[-1]),review.image[-1])
        self.assertNotEqual(previous[42],previous[0])
        with av.open(path) as container:
            expected = [bytes(f.reformat(format='bgra').planes[0]) for f in container.decode(video=0)]
        for i in range(200):
            review.seek((17 * i) % 60, bool(i % 3))
        review.seek(21)
        limit = time.monotonic() + 5
        while review.image[0] != 21 and not review.error and time.monotonic() < limit:
            time.sleep(0.005)
        self.assertIsNone(review.error)
        self.assertEqual(review.image[0], 21)
        self.assertEqual(review.image[-1], expected[21])
        review.close()
        review.join(2)
        self.assertFalse(review.is_alive())
