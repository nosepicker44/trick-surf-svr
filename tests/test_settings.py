"""Regression coverage for SVR profile layers, trusted local files and movie formats."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from stock_fixtures import write_stock_fixtures
from tricksurf import config, core, engine, jobs, project


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / 'runtime/data'
        for name in ('profiles', 'cfg', 'games', 'input', 'shaders'):
            (self.data / name).mkdir(parents=True)
        for name in (*config.PROFILE_FILES, config.GAME_FILE, config.START, config.END):
            shutil.copyfile(core.RUNTIME / 'data' / name, self.data / name)
        self.base, self.profile = [self.data / name for name in config.PROFILE_FILES]
        self.game = self.data / config.GAME_FILE
        self.runtime = self.data.parent
        self.options = engine.DEFAULTS | dict(
            size='720p',
            fps=75,
            samples=3,
            video_encoder='dnxhr',
            video_dnxhr_profile='sq',
            audio_enabled=True,
            input_style='arrows',
            velo_fps=15,
            hdr_percent=55,
            velo_font='Test Family',
            velo_color='5 128 80 244',
            velo_font_size=41,
            velo_font_weight='light',
            velo_align='63 -40',
            velo_anchor='left',
            input_active_color='1 2 3 4',
            velo_border_size=3,
            video_x264_intra=True,
            theme='mono',
        )

    def test_every_shipped_profile_key_has_a_binding(self):
        names = set()
        for file in (self.base, self.profile):
            names.update(config.parse_ini(file.read_text(encoding='utf-8-sig')))
            config.validate_file('profiles/' + file.name, file.read_text(encoding='utf-8-sig'))
        self.assertEqual(names, config.CONTROLLED)
        opts, warnings = config.installed_options(self.runtime)
        self.assertFalse(warnings)
        self.assertEqual(opts, config.RENDER_DEFAULTS)
        self.assertEqual(set(config.profile(self.options)), names)
        self.assertNotIn('input_active_color', config.profile(opts))
        self.assertEqual(config.profile(opts)['velo_fps'], 120)
        self.assertEqual(set(project.PROJECT_KEYS), set(opts))

    def test_ini_precedence_and_launch_dimensions(self):
        self.base.write_text('video_fps=90\naudio_enabled=1\ninput_active_color=20 30 40 255\nvelo_fps=45\n')
        self.profile.write_text('video_fps=100\nvideo_encoder=libx264_444\nhud_theme=ember\n')
        self.game.write_text(self.game.read_text().rstrip() + ' -width "1280" -h 720\n')
        opts, warnings = config.installed_options(self.runtime)
        self.assertFalse(warnings)
        self.assertEqual((opts['size'], opts['fps'], opts['velo_fps']), ('720p', 100, 45))
        self.assertEqual((opts['audio_enabled'], opts['video_encoder']), (True, 'libx264_444'))
        self.assertEqual(opts['input_active_color'], 'auto')
        self.profile.write_text('hud_theme=mono\ninput_active_color=0 1 002 255\n')
        self.assertEqual(config.installed_options(self.runtime)[0]['input_active_color'], '0 1 2 255')

    def test_missing_or_unusable_tricksurf_profile_keeps_editor_defaults(self):
        for content in (None, b'\xff', b'# no overrides\n', b'bad line\n'):
            with self.subTest(content=content):
                if content is None:
                    self.profile.unlink()
                else:
                    self.profile.write_bytes(content)
                opts, warnings = config.installed_options(self.runtime)
                self.assertTrue(any('tricksurf.ini' in warning for warning in warnings))
                self.assertEqual(opts, config.RENDER_DEFAULTS)
                self.assertEqual(opts['theme'], 'glacier')
                self.assertEqual(opts['input_active_color'], 'auto')
                self.assertEqual(config.suffix(opts), '.mp4')

    def test_tricksurf_palette_and_profile_themes(self):
        from tricksurf.themes import THEMES, NATIVE_THEME_IDS, accent_color

        expected = {
            'glacier': (1, '#91e4ff'), 'mono': (2, '#ffffff'),
            'ember': (3, '#ffc078'), 'classic': (0, '#d6f5e8'),
        }
        self.assertEqual(tuple(THEMES), tuple(expected))
        self.assertEqual(tuple(config.CHOICES['theme']), tuple(expected))
        self.assertEqual(NATIVE_THEME_IDS.keys(), expected.keys())
        for theme, (wire, color) in expected.items():
            with self.subTest(theme=theme):
                self.assertEqual(NATIVE_THEME_IDS[theme], wire)
                self.assertEqual(accent_color(theme), color)
                self.assertEqual(accent_color(theme, 0x00AC10).lower(), '#00ac10')
                current = config.import_profile('hud_theme=' + theme, self.options)
                self.assertEqual(current['input_active_color'], 'auto')
                self.assertEqual(config.profile(current)['hud_theme'], theme)
        with self.assertRaises(ValueError):
            config.validate_settings({'theme': 'unknown'})

    def test_review_signature_ignores_inactive_encoding_options(self):
        def signature(**changes):
            return config.movie_settings(self.options | changes)

        self.assertEqual(signature(crf=14, preset='slow'), signature())
        self.assertNotEqual(signature(video_dnxhr_profile='hq'), signature())
        self.assertNotEqual(signature(audio_enabled=False), signature())
        self.assertEqual(signature(samples=1), signature(samples=1, exposure=0.1))
        self.assertEqual(signature(velo_fps=0), signature(velo_fps=85))
        self.assertEqual(
            signature(video_encoder='libx264'), signature(video_encoder='libx264', video_dnxhr_profile='lb')
        )

    def test_sample_profiles_are_complete_and_portable(self):
        for name, codec in (('arrows-444', 'libx264_444'), ('editing-dnxhr', 'dnxhr')):
            text = (core.ROOT / 'examples' / (name + '.ini')).read_text(encoding='utf-8')
            opts = config.import_profile(text, engine.DEFAULTS)
            self.assertEqual((opts['size'], opts['fps'], opts['video_encoder']), ('720p', 60, codec))
            self.assertTrue(opts['audio_enabled'])
            self.assertEqual(config.profile_text(opts), text)

    def test_invalid_ini_does_not_prevent_offline_startup(self):
        self.profile.write_text('bad line\nvideo_fps=29\nvideo_fps=2\nvelo_font_size=0\ninput_align=0 200\n')
        self.game.write_bytes(b'\x80')
        opts, warnings = config.installed_options(self.runtime)
        self.assertEqual(opts['fps'], 29)
        self.assertEqual(opts['velo_font_size'], 48)
        self.assertEqual(opts['input_align'], '0 50')
        self.assertGreaterEqual(len(warnings), 4)
        config.validate_settings(opts)
        config.check_combination(opts)

    def test_studio_ini_round_trip_and_partial_import(self):
        for size in config.MODES:
            opts = dict(self.options, size=size)
            exported = config.profile_text(opts)
            restored = config.import_profile(exported, engine.DEFAULTS)
            self.assertEqual(restored, opts)
            self.assertNotIn('folder=', exported)
            self.assertNotIn('headless=', exported)
            self.assertEqual(config.profile(restored)['lagcomp_override'], 0)
        opts = config.import_profile('\ufeffVIDEO_FPS=80\r\nvideo_x264_preset=slow\r\n', self.options)
        self.assertEqual(opts, dict(self.options, fps=80, preset='slow'))
        self.assertEqual(config.import_profile('motion_blur_enabled=0\n', self.options)['samples'], 1)
        for invalid in (
            'speed=1.2\n',
            'video_fps=0\n',
            'audio_enabled=true\n',
            'audio_encoder=mp3\n',
            'video_fps=60\nexec=run\n',
            'video_fps=60\nVIDEO_FPS=25\n',
            'hud_theme =ember\n',
            'velo_font=Arial\nother_path=foo.exe',
            'motion_blur_fps_mult=33',
            'velo_color=0 0 1 256',
            'input_align=0 -101',
            'video_fps=60\n# studio_hdr_percent=310\n',
            'lagcomp_override=nan',
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                config.import_profile(invalid, engine.DEFAULTS)

    def test_file_merge_preserves_comments_and_demo_options(self):
        text = (
            '# Intro\nunknown_option=keep\nlagcomp_override=0.1\nVIDEO_FPS=30\ninput_active_color=1 1 1 1\n'
        )
        opts = dict(self.options, input_active_color='auto')
        saved = config.render_profile(text, opts, local=True)
        self.assertIn('# Intro\nunknown_option=keep\nlagcomp_override=0.1\nvideo_fps=75\n', saved)
        self.assertNotIn('input_active_color=', saved)
        self.assertEqual(config.render_profile(saved, opts, local=True), saved)
        self.profile.write_text(saved, encoding='utf-8')
        loaded, warnings = config.installed_options(self.runtime)
        self.assertFalse(warnings)
        self.assertEqual(loaded, {k: opts[k] for k in project.PROJECT_KEYS})
        self.assertIn('lagcomp_override=0\n', config.render_profile(saved, opts))

    def test_invalid_project_values_and_unsafe_text(self):
        for key, value in (
            ('audio_enabled', 1),
            ('video_encoder', 'bad'),
            ('video_dnxhr_profile', 's'),
            ('velo_font', 'Arial\nvideo_fps=2'),
            ('velo_font', 'x' * 128),
            ('velo_align', '9 3 4'),
            ('velo_color', '-1 10 0 100'),
            ('input_inactive_color', 'auto'),
            ('velo_fps', -1),
            ('velo_border_color', '1 2 3'),
            ('exposure', float('nan')),
            ('args', '-game cstrike'),
            ('other_path', 'C:\\test.exe'),
            ('svr_movie_start_user', 'echo untrusted'),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                config.validate_settings({key: value})
        with self.assertRaises(ValueError):
            config.check_combination(self.options | dict(velo_shadow_offset=2))
        with self.assertRaises(ValueError):
            config.check_combination(engine.DEFAULTS | dict(samples=1))
        with self.assertRaises(ValueError):
            config.validate_file(config.START, 'fps_max 1')
        with self.assertRaises(ValueError):
            config.validate_file(config.START_USER, 'hello\0there')
        with self.assertRaises(ValueError):
            config.validate_file(
                config.GAME_FILE, self.game.read_text().replace('-game cstrike', '-game foo')
            )
        with self.assertRaises(ValueError):
            config.validate_file(
                config.GAME_FILE, self.game.read_text().replace('cstrike_win64.exe', 'other.exe')
            )
        with self.assertRaises(ValueError):
            config.validate_file(config.GAME_FILE, self.game.read_text().replace('common', '..'))

    def test_atomic_save_conflict_detection_and_backup(self):
        original = b'\xef\xbb\xbf# Notes\r\nvideo_fps=120\r\n'
        self.profile.write_bytes(original)
        new = config.edit_bytes('# Notes\nvideo_fps=60\n', original)
        self.assertEqual(new, original.replace(b'120', b'60'))
        backup = config.save_file(self.profile, new, original)
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(self.profile.read_bytes(), new)
        self.assertIsNone(config.save_file(self.profile, new, new))
        with self.assertRaisesRegex(ValueError, 'changed'):
            config.save_file(self.profile, b'new', original)
        self.assertEqual(self.profile.read_bytes(), new)
        with patch.object(config.os, 'replace', side_effect=OSError('disk full')), self.assertRaises(OSError):
            config.save_file(self.profile, original, new)
        self.assertEqual(self.profile.read_bytes(), new)
        self.assertFalse(list(self.profile.parent.glob('.svr-*.tmp')))
        user = self.data / config.START_USER
        self.assertIsNone(config.save_file(user, b'echo test\n', None))
        with self.assertRaisesRegex(ValueError, 'changed'):
            config.save_file(user, b'another file', None)
        self.assertEqual(user.read_bytes(), b'echo test\n')

    def test_private_stage_keeps_local_files_and_overrides_only_managed_args(self):
        args = '-game cstrike -width 100 -h 256 -fullscreen -nosound +mp_autokick 0'
        self.game.write_text(self.game.read_text().split('args=')[0] + 'args=' + args + '\n')
        for name in (config.START_USER, config.END_USER):
            (self.data / name).write_text('echo check\n')
        before = {p: p.read_bytes() for p in self.data.rglob('*') if p.is_file()}
        with patch.object(core, 'RUNTIME', self.runtime), patch.object(engine, 'BINARIES', ()):
            for audio in (True, False):
                opts = dict(self.options, audio_enabled=audio)
                dest = self.root / str(audio)
                engine.stage(dest, opts)
                args = config.parse_ini((dest / 'data' / config.GAME_FILE).read_text())['args']
                self.assertIn('-game cstrike', args)
                self.assertIn('+mp_autokick 0', args)
                self.assertIn('-windowed -noborder -w 1280 -h 720', args)
                self.assertNotIn('-fullscreen', args)
                self.assertNotIn('-width', args)
                self.assertEqual(args.count('-nosound'), int(not audio))
                staged = config.parse_ini(
                    (dest / 'data' / config.PROFILE_FILES[1]).read_text(encoding='utf-8')
                )
                self.assertEqual(staged, {k: str(v) for k, v in config.profile(opts).items()})
                self.assertEqual(
                    (dest / 'data' / config.START_USER).read_text(),
                    'echo check\n\nmat_force_tonemap_scale 0.55\n',
                )
                self.assertEqual((dest / 'data' / config.END_USER).read_text(), 'echo check\n')
        for p, old in before.items():
            self.assertEqual(p.read_bytes(), old)
        with self.assertRaises(ValueError):
            config.game_args('-game cstrike ' + 'x' * 800, 1920, 1080, True)

    @unittest.skipIf(os.name == 'nt', 'Proton layout')
    def test_game_path_is_shared_by_map_and_launch_discovery(self):
        steam = self.root / 'Steam'
        game = steam / 'steamapps/common/Custom CSS'
        (game / 'cstrike').mkdir(parents=True)
        (game / 'cstrike_win64.exe').touch()
        with patch.object(core, 'RUNTIME', self.runtime), patch.object(core, 'STEAM', steam):
            self.game.write_text(self.game.read_text().replace('Counter-Strike Source', 'Custom CSS'))
            self.assertEqual(core.find_game(), game)
            absolute = ('Z:' + str(game / 'cstrike_win64.exe')).replace('/', '\\')
            self.game.write_text(f'name=CSS\nother_path={absolute}\nargs=-game cstrike\n')
            self.assertEqual(core.find_game(), game)
            self.game.write_text(
                'name=CSS\nother_path=Z:\\missing\\game\\cstrike_win64.exe\nargs=-game cstrike\n'
            )
            with self.assertRaises(ValueError):
                core.find_game()

    def test_review_and_persistent_queue_follow_encoder_and_local_commands(self):
        clips = core.read_playlist(write_stock_fixtures(self.root) / 'playlist.txt')[0]
        with patch.object(core, 'RUNTIME', self.runtime):
            output, errors = jobs.plan(
                clips,
                self.options,
                jobs.SEPARATE,
                self.root,
                '{index:03d}',
                jobs.Inspector(),
                game_checks=False,
            )
            self.assertEqual(errors, [])
            self.assertEqual([job.movie.name for job in output], ['001.mov', '002.mov', '003.mov'])
            _, errors = jobs.plan(
                clips, self.options, jobs.JOINED, self.root, 'bad.mp4', jobs.Inspector(), game_checks=False
            )
            self.assertTrue(any('.mov' in msg for msg in errors))
            queue = jobs.Journal(self.root / 'jobs.json')
            row = queue.append(output)[0]
            job = queue.job(row)
            self.assertEqual(job.settings['video_encoder'], 'dnxhr')
            guard = engine.Engine(job.clips, job.settings, job.movie)
            guard.expected_config = row['config_hash']
            guard.check_inputs()
            first = project.review_inputs(clips[0].file)
            (self.data / config.END_USER).write_text('echo example\n')
            self.assertNotEqual(first, project.review_inputs(clips[0].file))
            with self.assertRaisesRegex(ValueError, 'commands changed'):
                guard.check_inputs()
            self.assertNotIn('echo example', queue.path.read_text())
            proof = self.root / 'review.mov'
            proof.write_bytes(b'movie payload')
            project.publish_copy(proof, job.movie, Event())
            self.assertEqual(job.movie.read_bytes(), proof.read_bytes())
            with self.assertRaises(FileExistsError):
                project.publish_copy(proof, job.movie, Event())

    def test_speed_refresh_does_not_move_camera_or_buttons(self):
        recording = core.Recording(
            core.Clip('de_dust2', write_stock_fixtures(self.root) / 'dust compressed.replay', {'range': 'full'})
        )
        options = self.options | dict(fps=60, samples=3, velo_fps=17)

        def pose(t, inspect=False):
            data = engine.live_request(recording, 27, options, None if inspect else t * 1000 / options['fps'])
            return core.Pose.from_buffer_copy(data[-engine.POSE_BYTES :])

        for frame in [11, 4, 12, 7, 0, 23, 59]:
            sample = pose(frame)
            hold = ((frame * 17 // 60) * 60 + 16) // 17
            expected = recording.exposure(frame * 3 + 2, 180, frame == 59)[1]
            held = recording.exposure(hold * 3 + 2, 180, hold == 59)[1]
            self.assertEqual(list(sample.velocity), list(held.velocity))
            self.assertEqual((sample.buttons, list(sample.eye)), (expected.buttons, list(expected.eye)))
        self.assertEqual(bytes(pose(0, True)), bytes(recording.sample(27, True)))


if __name__ == '__main__':
    unittest.main()
