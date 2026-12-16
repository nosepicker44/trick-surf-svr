import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tricksurf import core as editor
from tricksurf.scene import Scene, lump
from stock_fixtures import write_stock_fixtures
from test_download_replays import SampleApi


class PlaylistTests(unittest.TestCase):
    def test_relative_paths_order_repeats_and_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            clips, tail = editor.read_playlist(write_stock_fixtures(Path(tmp)) / 'custom.txt')
            out = Path(tmp) / '新.txt'
            editor.write_playlist(out, clips, tail)
            self.assertEqual((clips, tail), editor.read_playlist(out))
        self.assertEqual(clips[0].file, clips[1].file)
        self.assertEqual('Zoë', clips[1].options['player'])

    def test_no_line_injection_or_ambiguous_keys(self):
        for opts in (['speed=1', 'speed=2'], ['x'], ['title=|start=2']):
            with self.assertRaises(ValueError):
                editor.parse_options(opts)
        for key, bad in [('title','x|start=2'), ('player','a\nb')]:
            with self.assertRaises(ValueError):
                editor.Clip('de_train', Path('train.replay'), {key:bad}).line()

    def test_shared_time_and_speed_replay_has_both_ranks(self):
        record = dict(time_replay='a', speed_replay='a', time_rank=15, speed_rank=4,
                      time_duration=9.776, speed_duration=9.776, speed_enter_velocity=511.3,
                      style_id=1, repetition=2)
        result = editor.run_details(editor.downloads.leaderboard_fields(record, 'a'))
        self.assertEqual(result, ['Time / Speed', '15 / 4', '9.776', '— / 511.3', '1', '2'])

    def test_bad_bsp(self):
        with self.assertRaises(ValueError):
            Scene(b'not a bsp')
        with self.assertRaises(ValueError):
            lump(b'VBSP' + b'\xff'*1032, 3, 12)


@unittest.skipUnless((editor.RUNTIME/'svr_preview64.dll' if os.name == 'nt'
                      else editor.ROOT/'build/libsvr_preview.so').is_file(), 'build the preview library first')
class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.api = SampleApi()
        self.library = editor.Library(self.api)
        self.batch = self.library.resolve('https://trick.surf/maps/tsurf_concretejungle/tricks/fish')

    def test_clock_and_sample(self):
        clips, _ = editor.read_playlist(write_stock_fixtures(self.root) / 'custom.txt')
        r = editor.Recording(clips[1])
        self.assertEqual((100, 30, 69), (r.count, r.start, r.end))
        self.assertEqual(1000, r.duration_ms)
        self.assertEqual([30, 30, 31, 69, 69], [r.at_ms(t) for t in (0,100,120,900,999)])
        self.assertEqual(520, r.sample(0).buttons)
        self.assertEqual(list(r.sample(30).eye), list(r.sample(0, True).eye))
        self.assertNotEqual(list(r.sample(0).eye), list(r.sample(30).eye))
        self.assertEqual(100, len(r.graph()))

    def test_api_selection_resume_and_metadata(self):
        name, trick, records = self.batch
        self.assertEqual(['time', 'speed'], [item[1] for item in records])
        for _ in range(2):
            clips, errors = self.library.download(name, trick, records[1:], lambda _: None, self.root)
            self.assertFalse(errors)
            self.assertEqual(editor.read_playlist(self.root/'editor.txt')[0], clips)
            self.assertEqual('tsurf_concretejungle_b16', editor.suggested_map(clips[0].file))
            self.assertEqual('M/雪', editor.Recording(clips[0]).info['player'])
        self.assertEqual(['b.replay'], self.api.files)

    def test_refresh_saved_metadata_uses_one_leaderboard_and_preserves_file(self):
        clips, errors = self.library.download(*self.batch, lambda _: None, self.root)
        self.assertFalse(errors)
        before = [editor.record_metadata(c.file) for c in clips]
        data = [c.file.read_bytes() for c in clips]
        lookups = []
        original = self.api.json

        def refresh(path, refresh=False):
            rows = original(path)
            if refresh:
                lookups.append(path)
                rows[0].update(time_rank=4, speed_rank=22, time_duration=2.325, speed_enter_velocity=500.7)
            return rows

        self.api.json = refresh
        count = self.library.refresh_saved([c.file for c in clips], lambda _: None)
        self.assertEqual((count, lookups), (1, ['/games/1/maps/9/tricks/17/records']))
        meta = editor.record_metadata(clips[0].file)
        self.assertEqual(meta['downloaded'], before[0]['downloaded'])
        self.assertEqual(meta['results']['time']['rank'], 4)
        self.assertEqual(meta['results']['speed']['speed'], 500.7)
        self.assertEqual(data, [c.file.read_bytes() for c in clips])
        self.assertEqual(self.api.files, ['a.replay', 'b.replay'])

    def test_partial_download_and_stopped_batch(self):
        self.api.data['b.replay'] += b'\ninvalid row'
        clips, errors = self.library.download(*self.batch, lambda _: None, self.root)
        self.assertEqual((1,1), (len(clips),len(errors)))
        self.assertTrue((self.root/'editor.partial.txt').exists())
        self.assertFalse((self.root/'editor.txt').exists())
        clips, errors = self.library.download(*self.batch, lambda _: None, self.root, cancelled=lambda:True)
        self.assertFalse(clips)
        self.assertTrue(errors)

    def test_sidecar_inheritance_and_failed_preflight(self):
        path = write_stock_fixtures(self.root) / 'train.replay'
        path.with_name('train.replay.ini').write_text('speed=0.25\nfov=60\nstart=15\n')
        clip = editor.Clip('de_train', path, {'speed':'auto','end':'15'})
        r = editor.Recording(clip)
        self.assertEqual((1,60,15,10), (r.info['speed'],r.info['fov'],r.start,r.duration_ms))
        clip.options['end'] = '99999'
        self.assertFalse(editor.Recording(clip).valid)
        with (
            patch('tricksurf.engine.DIAGNOSTICS', self.root / 'logs'),
            patch.object(editor.maps, 'render_job') as job,
        ):
            with self.assertRaises(ValueError):
                editor.render([clip], self.root/'x.mp4', lambda _: None)
            job.assert_not_called()
