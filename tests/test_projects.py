"""Project, publication, scheduling, batch, cancellation and timing regressions."""

import errno
import json
import math
import random
import sys
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from stock_fixtures import write_stock_fixtures
from tricksurf import config, core, engine, jobs, project, storage


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.stock = write_stock_fixtures(self.folder)
        self.clips, self.tail = core.read_playlist(self.stock / 'custom.txt')
        self.opts = engine.DEFAULTS.copy()

    def test_repeated_drafts_are_portable_and_independent(self):
        for clip in self.clips[:2]:
            clip.file = self.folder / 'files' / '雪.replay'
        self.clips[0].options['end'] = 'invalid'
        self.clips[0].markers[44] = '左 turn'
        self.clips[0].map = ''
        self.clips[1].enabled = False
        self.clips[1].markers[45] = 'Ramp'
        self.opts.update(fps=144, folder='private', loop=False, crf=7)
        path = self.folder / 'session' / 'draft.svrproject'
        project.save_project(path, self.clips, self.tail, self.opts, 1, 46)
        data = json.loads(path.read_bytes())
        self.assertEqual(data['clips'][0]['file'], '../files/雪.replay')
        self.assertNotIn('folder', data['settings'])
        self.assertNotIn('loop', data['settings'])
        clips, tail, opts, i, t = project.load_project(path)
        self.assertEqual((clips, tail, i, t), (self.clips, self.tail, 1, 46))
        self.assertEqual((opts['fps'], opts['crf']), (144, 7))
        clips[0].markers[45] = 'other'
        self.assertEqual(clips[1].markers, {45: 'Ramp'})
        for update in [
            dict(version=999),
            dict(settings={'fps': 0}),
            dict(settings={'show_credit': 2}),
            dict(tail=['map|not-a-comment.replay']),
            dict(clips=[]),
        ]:
            path.write_text(json.dumps(data | update))
            with self.assertRaises(ValueError):
                project.load_project(path)

    def test_preserve_file_defaults_and_backup(self):
        source = self.folder / 'run.replay'
        source.write_bytes(self.clips[0].file.read_bytes())
        ini = Path(str(source) + '.ini')
        original = b'\xef\xbb\xbf# Keep me\r\nspeed=0.5\r\nfov=75\r\nstart=11\r\nend=80\r\nhud_theme=mono'
        ini.write_bytes(original)
        backup = project.merge_defaults(ini, core.Clip('de_dust2', source, {'hud_theme': 'ember'}))
        self.assertEqual(original, backup.read_bytes())
        self.assertTrue(ini.read_bytes().startswith(original[: original.index(b'hud_theme=')]))
        for c in [core.Clip('de_dust2', source), core.Clip('de_dust2', source, {'title': 'Second'})]:
            r = core.Recording(c)
            self.assertEqual(
                (r.start, r.end, r.info['speed'], r.info['fov'], r.info['hud_theme']),
                (11, 80, 0.5, 75, 'ember'),
            )
        ini.write_text('speed=1\nspeed=2')
        with self.assertRaises(ValueError):
            project.merge_defaults(ini, c)
        self.assertEqual(ini.read_text(), 'speed=1\nspeed=2')

    def test_copy_no_partial_on_cancel_race_or_changed_source(self):
        src, dst = self.folder / 'proof.mp4', self.folder / 'destination.mp4'
        src.write_bytes(b'1234' * 578000)
        expected = storage.file_stamp(src)
        stop = Event()

        def interrupt(_):
            self.assertFalse(dst.exists())
            stop.set()

        self.assertFalse(project.publish_copy(src, dst, stop, expected, interrupt))
        self.assertFalse(dst.exists())
        stop.clear()
        with self.assertRaises(FileExistsError):
            project.publish_copy(src, dst, stop, expected, lambda _: dst.write_bytes(b'another movie'))
        self.assertEqual(dst.read_bytes(), b'another movie')
        dst.unlink()
        with self.assertRaises(ValueError):
            project.publish_copy(src, dst, stop, expected, lambda _: src.write_bytes(b'changed'))
        self.assertFalse(dst.exists())
        self.assertEqual(list(self.folder.glob('*.partial.mp4')), [])
        self.assertTrue(project.publish_copy(src, dst, stop))
        self.assertEqual(src.read_bytes(), dst.read_bytes())

    @unittest.skipUnless(sys.platform == 'linux', 'Linux removable-drive publication')
    def test_publication_without_hard_links_preserves_concurrent_movie(self):
        source, target = self.folder / 'review.mp4', self.folder / '雪.mp4'
        source.write_bytes(b'finished')
        with patch.object(storage.os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'unsupported')):
            self.assertTrue(project.publish_copy(source, target, Event()))
            self.assertEqual(target.read_bytes(), b'finished')
            source.write_bytes(b'another movie')
            with self.assertRaises(FileExistsError):
                project.publish_copy(source, target, Event())
            self.assertEqual(target.read_bytes(), b'finished')
            self.assertFalse(list(self.folder.glob('*.partial.mp4')))

    def plan(self, clips, mode=jobs.JOINED, name='movie.mp4'):
        return jobs.plan(clips, self.opts, mode, self.folder, name, jobs.Inspector(), game_checks=False)

    def test_joined_separate_and_explicit_map_grouping(self):
        output, errors = self.plan(self.clips)
        self.assertEqual(errors, [])
        self.assertEqual((output[0].frames, output[0].indices), (542, [1, 2, 3, 4, 5]))
        self.clips[1].enabled = False
        grouped, errors = self.plan(self.clips, jobs.GROUPED, '{index:02d}-{map}')
        self.assertFalse(errors)
        self.assertEqual([j.indices for j in grouped], [[1, 4, 5], [3]])
        self.assertEqual(grouped[0].movie.name, '01-de_dust2.mp4')
        separate, errors = self.plan(self.clips, jobs.SEPARATE, '{index:03d}-{player}-{trick}')
        self.assertFalse(errors)
        self.assertEqual([j.indices for j in separate], [[1], [3], [4], [5]])
        _, errors = self.plan(self.clips, jobs.SEPARATE, '{map}')
        self.assertTrue(any('Duplicate output' in e for e in errors))
        self.assertTrue(self.plan(self.clips, jobs.SEPARATE, '{file.stem}')[1])
        self.assertTrue(self.plan(self.clips, name='../escape.mp4')[1])
        self.assertTrue(self.plan(self.clips, name='CON.mp4')[1])
        self.assertEqual([c.map for c in self.clips], ['de_dust2'] * 2 + ['de_train'] + ['de_dust2'] * 2)

    def test_all_errors_and_zero_frames_before_install(self):
        short = core.Clip('de_dust2', self.clips[0].file, dict(start='0', end='0', speed='4'))
        broken = core.Clip('', self.folder / 'missing.replay')
        invalid = core.Clip('de_train', self.clips[2].file, {'start': '10', 'end': '3'})
        (self.folder / 'movie.mp4').write_bytes(b'old')
        outputs, errors = self.plan([short, short, broken, invalid])
        for term in (
            'Zero output frames',
            'Clip 2',
            'Missing replay',
            'Choose BSP',
            'Invalid cut',
            'Choose a new MP4',
        ):
            self.assertIn(term, ' '.join(errors))
        separate, errors = self.plan([short, short], jobs.SEPARATE, '{index}')
        self.assertEqual([j.frames for j in separate], [1, 1])
        self.assertFalse(errors)
        engine_job = engine.Engine([short, short], self.opts, self.folder / 'new.mp4')
        with (
            patch.object(engine, 'DIAGNOSTICS', self.folder / 'logs'),
            patch.object(core, 'find_game') as game,
        ):
            with self.assertRaisesRegex(ValueError, 'Zero output frames'):
                engine_job.run(lambda _: None)
            game.assert_not_called()
            self.assertIn('Zero output frames', (engine_job.diagnostics / 'session.json').read_text())

    def test_journal_resume_and_estimate(self):
        planned, errors = self.plan(self.clips, jobs.SEPARATE, '{index}')
        self.assertFalse(errors)
        path = self.folder / 'journal.json'
        q = jobs.Journal(path)
        rows = q.append(planned)
        rows[0].update(state='Complete', elapsed=10)
        rows[1]['state'] = 'Running'
        rows[2]['state'] = 'Failed'
        q.save()
        restored = jobs.Journal(path)
        self.assertEqual(
            [r['state'] for r in restored.rows], ['Complete', 'Interrupted', 'Failed', 'Queued', 'Queued']
        )
        self.assertEqual(restored.job(restored.rows[3]), planned[3])
        self.assertEqual(restored.rate(self.opts), planned[0].frames / 10)
        self.assertIsNone(restored.rate(dict(self.opts, fps=60)))
        path.write_text('unreadable history')
        with self.assertRaises(ValueError):
            jobs.Journal(path).append(planned)
        self.assertEqual(path.read_text(), 'unreadable history')

    def test_stock_boundaries_and_long_playlist(self):
        stock, _ = core.read_playlist(self.stock / 'playlist.txt')
        inspector = jobs.Inspector()
        result, frames = jobs.scan(stock, 120, inspector)
        self.assertEqual(frames, [86, 85, 85])
        result, frames = jobs.scan([stock[0]] * 1200, 120, inspector)
        self.assertEqual((len(result), sum(frames)), (1200, 102240))
        self.assertEqual(len(inspector.cache), 2)

    def test_cumulative_rounding_with_mixed_speeds_matches_exact_totals(self):
        rng = random.Random(5346973)
        speeds = (100, 333, 500, 750, 900, 1000, 1150, 1250, 1400, 1592, 2000, 2250, 3900, 4000)
        for fps in engine.FPS:
            rows = [(rng.randint(1, 1000), rng.choice(speeds), rng.randint(0, 1000), 0) for _ in range(1000)]
            cumulative = Fraction()
            for (count, speed, hold, _), boundary in zip(rows, core.boundaries(rows, fps), strict=True):
                cumulative += Fraction(count * 10 * fps, speed) + Fraction(hold * fps, 1000)
                self.assertEqual(boundary, math.ceil(cumulative))

    def test_ramp_round_trips_with_clipped_keys_and_freezes(self):
        rng = random.Random(104919)
        for _ in range(100):
            start, end = sorted(rng.sample(range(100), 2))
            speeds = sorted(rng.sample(range(100), rng.randint(1, 8)))
            freezes = sorted(rng.sample(range(100), rng.randint(1, 4)))
            options = dict(
                start=str(start),
                end=str(end),
                hold_in_ms=str(rng.randint(0, 60000)),
                speed_keys=','.join(f'{t}:{rng.randint(100, 4000) / 1000:.3f}' for t in speeds),
                freeze=','.join(f'{t}:{rng.randint(1, 60000)}' for t in freezes),
            )
            rec = core.Recording(core.Clip('de_dust2', self.clips[0].file, options))
            self.assertTrue(rec.valid)
            previous = -1
            for tick in range(start, end + 1):
                ms = rec.time_at(tick)
                self.assertLess(previous, ms)
                self.assertLess(ms, rec.duration_ms)
                self.assertEqual(rec.at_ms(ms), tick)
                previous = ms

    def test_refresh_only_invalidates_a_review_if_credits_change(self):
        file = self.folder / 'new.replay'
        file.write_bytes(self.clips[0].file.read_bytes())
        sidecar = file.with_name('record.json')
        meta = dict(trick='Turn', player='Zoë', replay_path=file.name)
        storage.save_json(sidecar, meta)
        key = project.review_inputs(file)
        storage.save_json(sidecar, meta | dict(rank=2, results={'time': {'rank': 2}}))
        self.assertEqual(key, project.review_inputs(file))
        storage.save_json(sidecar, meta | dict(player='Another'))
        self.assertNotEqual(key, project.review_inputs(file))

    def test_stale_window_cannot_replace_another_queue(self):
        path = self.folder / 'journal.json'
        first = jobs.Journal(path)
        second = jobs.Journal(path)
        planned, errors = self.plan(self.clips)
        self.assertFalse(errors)
        row = first.append(planned)[0]
        with self.assertRaisesRegex(ValueError, 'another window'):
            second.append(planned)
        self.assertEqual(second.rows, [])
        self.assertEqual(jobs.Journal(path).rows[0]['id'], row['id'])

    def test_exact_tick_is_distinct_from_exposure(self):
        c = core.Clip('de_dust2', self.clips[0].file, {'start': '11', 'end': '80'})
        r = core.Recording(c)
        opts = dict(self.opts, size='720p', samples=1)
        pose = lambda data: core.Pose.from_buffer_copy(data[-engine.POSE_BYTES :])
        exact = pose(engine.live_request(r, 50, opts))
        timed = pose(engine.live_request(r, 50, opts, r.time_at(50)))
        self.assertEqual(exact.buttons, r.sample(50).buttons)
        self.assertEqual(timed.buttons, r.sample(49).buttons)
        self.assertNotEqual(exact.buttons, timed.buttons)
        self.assertEqual(engine.frame_tick(r, engine.frame_count(r, 120) - 1, opts), 80)
        self.assertLess(engine.frame_tick(r, 46, opts), 50)
        self.assertEqual(
            (engine.CONTROL, engine.PIXELS - engine.CONTROL, engine.LAYOUT.size), (192, 3296, 40)
        )

    def test_hold_at_input_change_round_trips_without_borrowing_buttons(self):
        for speed in (dict(speed='3.456'), dict(speed_keys='0:3.456'), dict(speed_keys='0:4,90:0.1')):
            for delay in (200, 909, 60000):
                clip = core.Clip(
                    'de_dust2', self.clips[0].file, dict(start='49', end='80', hold_in_ms=str(delay), **speed)
                )
                rec = core.Recording(clip)
                boundary = rec.time_at(50)
                self.assertEqual(rec.at_ms(boundary), 50)
                for offset, tick in [(-0.00001, 49), (0, 50), (0.00001, 50)]:
                    pose = rec.sample(rec.at_ms(boundary + offset), True)
                    self.assertEqual(pose.buttons, rec.sample(tick, True).buttons)

    def test_curves_freeze_and_layout(self):
        opts = dict(
            start='11',
            end='80',
            hold_in_ms='20',
            hold_out_ms='100',
            speed_keys='11:0.5,41:1,80:2',
            fov_keys='11:60,41:90,80:80',
            freeze='50:300',
            hud_layout='-30,-70,-70,30,60,48,16764020,1516984,16721445,155,125,135,78,145,1',
        )
        c = core.Clip('de_dust2', self.clips[0].file, opts)
        rec = core.Recording(c)
        self.assertEqual(rec.info['layout'], list(map(int, opts['hud_layout'].split(','))))
        self.assertEqual(rec.fov_at(26), 75)
        for t in range(11, 81):
            self.assertAlmostEqual(rec.at_ms(rec.time_at(t)), t, places=8)
        start = rec.time_at(50)
        self.assertEqual(rec.at_ms(start + 299), 50)
        self.assertGreater(rec.at_ms(start + 301), 50)
        self.assertAlmostEqual(rec.duration_ms, 1111.2157087543458)
        for key, value in [
            ('speed_keys', '11:0'),
            ('speed_keys', '41:1,11:2'),
            ('fov_keys', '100:30'),
            ('hud_layout', '1,2,3'),
            ('freeze', '10:0'),
        ]:
            with self.assertRaises(ValueError):
                core.Recording(core.Clip(c.map, c.file, {key: value}))

    def test_stop_before_maps_and_before_camera(self):
        for cancel_at in ('stage', 'maps'):
            job = engine.Engine([self.clips[0]], self.opts, self.folder / 'out.mp4')

            def stage(*_):
                if cancel_at == 'stage':
                    job.cancel.set()

            with (
                patch.object(engine, 'DIAGNOSTICS', self.folder / 'logs'),
                patch.object(engine, 'stage', stage),
                patch.object(core, 'find_game', return_value=self.folder),
                patch.object(engine, 'command', return_value=([], {})),
                patch.object(
                    core.maps, 'install_maps', side_effect=lambda *a, **kw: job.cancel.set()
                ) as maps,
                patch.object(core.maps, 'install_camera') as camera,
                patch.object(engine.subprocess, 'Popen') as run,
            ):
                self.assertIsNone(job.run(lambda _: None))
                self.assertEqual(maps.called, cancel_at == 'maps')
                camera.assert_not_called()
                run.assert_not_called()

    def test_process_log_survives_early_failure(self):
        job = engine.Engine([self.clips[0]], self.opts, self.folder / 'out.mp4')

        def early(*args, **kw):
            kw['stdout'].write(b'launcher-only failure')
            raise OSError('never reached game')

        with (
            patch.object(engine, 'DIAGNOSTICS', self.folder / 'logs'),
            patch.object(engine, 'stage'),
            patch.object(core, 'find_game', return_value=self.folder),
            patch.object(engine, 'command', return_value=([], {})),
            patch.object(core.maps, 'install_maps'),
            patch.object(core.maps, 'install_camera'),
            patch.object(engine.subprocess, 'Popen', early),
        ):
            with self.assertRaises(OSError):
                job.run(lambda _: None)
        self.assertIn('never reached game', (job.diagnostics / 'session.json').read_text())
        self.assertEqual((job.diagnostics / 'process.log').read_bytes(), b'launcher-only failure')

    def test_recover_only_outputs_for_this_job(self):
        outputs, errors = self.plan(self.clips)
        self.assertFalse(errors)
        queue = jobs.Journal(self.folder / 'render.json')
        row = queue.append(outputs)[0]
        job = queue.job(row)
        job.movie.write_bytes(b'unrelated movie')
        logs = self.folder / 'logs'
        receipt = logs / ('abc-' + row['id'])
        data = dict(
            job_id=row['id'],
            status='Complete',
            output=str(job.movie),
            frames=job.frames,
            output_stamp=storage.file_stamp(job.movie),
        )
        self.assertIsNone(jobs.recover_output(row, logs))
        for change in [
            dict(job_id='other'),
            dict(status='Failed'),
            dict(frames=77),
            dict(output='other.mp4'),
        ]:
            storage.save_json(receipt / 'session.json', data | change)
            self.assertIsNone(jobs.recover_output(row, logs))
        storage.save_json(receipt / 'session.json', data)
        self.assertEqual(receipt, jobs.recover_output(row, logs))
        job.movie.write_bytes(b'replaced')
        self.assertIsNone(jobs.recover_output(row, logs))

    def test_queue_rejects_changed_sidecars_and_invalid_history(self):
        f = self.folder / 'run.replay'
        f.write_bytes(self.clips[0].file.read_bytes())
        clips = [core.Clip('de_dust2', f)]
        output, errors = self.plan(clips)
        self.assertFalse(errors)
        queue = jobs.Journal(self.folder / 'render.json')
        row = queue.append(output)[0]
        job = engine.Engine(clips, self.opts, output[0].movie)
        job.expected_inputs = queue.job(row).inputs
        job.check_inputs()
        (self.folder / 'run.replay.ini').write_text('hud_theme=mono')
        with self.assertRaisesRegex(ValueError, 'files changed'):
            job.check_inputs()
        for change in [
            dict(settings=dict(self.opts, fps=0)),
            dict(frames=None),
            dict(created=42),
            dict(elapsed='fast'),
            dict(clips=[{}]),
            dict(inputs=[None]),
            dict(indices='1'),
        ]:
            storage.save_json(queue.path, [row | change])
            restored = jobs.Journal(queue.path)
            self.assertTrue(restored.error)
            self.assertFalse(restored.rows)
            with self.assertRaises(ValueError):
                restored.save()

    def test_preflight_checks_every_prerequisite(self):
        path = self.folder / ('雪' * 85)
        path.mkdir()
        with (
            patch.object(core, 'find_game', side_effect=ValueError('Steam not installed')),
            patch.object(engine, 'runtime_missing', return_value=['missing.dll']),
        ):
            _, errors = jobs.plan(self.clips, self.opts, jobs.JOINED, path, 'test.mp4', jobs.Inspector())
        for error in ['Steam not installed', 'missing.dll', 'encoder staging']:
            self.assertIn(error, ' '.join(errors))

    def test_immediate_stop_during_finalization(self):
        control = bytearray(engine.CONTROL)
        cancel = engine.StopSignal()
        cancel.bind(control)
        cancel.set()
        self.assertEqual(control[8:12], b'\1\0\0\0')
        cancel.bind(None)
        control.clear()
        cancel.set()
        other = bytearray(engine.CONTROL)
        cancel.bind(other)
        self.assertEqual(other[8], 1)

    def test_cinematic_preview_and_shutter_freeze(self):
        clip = core.Clip(
            'de_train',
            self.clips[2].file,
            dict(
                start='10',
                end='80',
                freeze='50:250',
                camera='cinematic',
                camera_z='10:0,60:30',
                camera_yaw='0:0,50:20',
            ),
        )
        rec = core.Recording(clip)
        raw = core.Recording(core.Clip('de_train', clip.file, clip.options | dict(camera='recorded')))
        self.assertEqual(rec.sample(50).eye[2], raw.sample(50).eye[2] + 24)
        self.assertEqual(rec.sample(50).buttons, raw.sample(50).buttons)
        self.assertEqual(rec.info['camera'], 'cinematic')
        self.assertEqual(rec.frozen_samples(48, 120, 32, False), 0xFFFFFFFF)
        self.assertEqual(rec.frozen_samples(78, 120, 32, False), 0)
        job = engine.Engine([clip], self.opts)
        job.seek(rec, 50, self.opts, 450)
        self.assertEqual(engine.LAYOUT.unpack(job.request[-1])[-1], 255)
        self.assertEqual(job.request[-2][-36:], bytes(rec.sample(50, True)))
        job.seek(rec, 50, self.opts)
        self.assertEqual(engine.LAYOUT.unpack(job.request[-1])[-1], 0)

    def test_timing_project(self):
        clips, _, settings, i, tick = project.load_project(self.stock / 'timing.svrproject')
        self.assertEqual(settings['hdr_percent'], 50)
        self.assertEqual(clips[i].markers[tick], 'Freeze')
        self.assertFalse(clips[-1].enabled)
        self.assertEqual(core.Recording(clips[1]).info['camera'], 'cinematic')
        output, errors = jobs.plan(
            clips,
            self.opts | settings,
            jobs.JOINED,
            self.folder,
            'movie.mp4',
            jobs.Inspector(),
            game_checks=False,
        )
        self.assertFalse(errors)
        self.assertEqual(output[0].indices, [1, 2, 3])
        self.assertEqual(output[0].frames, 323)
        queue = jobs.Journal(self.folder / 'jobs.json')
        row = queue.append(output)[0]
        self.assertEqual(queue.job(row), output[0])
        self.assertEqual(jobs.Journal(queue.path).job(row), output[0])
        clips[0].markers[50] = 'Edited after enqueue'
        self.assertEqual(queue.job(row).clips[0].markers[50], 'Freeze')

    def test_old_queue_and_invalid_hdr_scales(self):
        for value in (-1, 301, 5.0, '50', True):
            with self.assertRaises(ValueError):
                config.validate_settings({'hdr_percent': value})
        jobs_to_save, errors = self.plan([core.Clip('de_train', self.stock / 'train.replay')])
        self.assertFalse(errors)
        queue = jobs.Journal(self.folder / 'old.json')
        row = queue.append(jobs_to_save)[0]
        del row['settings']['hdr_percent']
        queue.save()
        restored = jobs.Journal(queue.path)
        self.assertFalse(restored.error)
        self.assertEqual(restored.job(restored.rows[0]).settings['hdr_percent'], 0)
