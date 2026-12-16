"""Bundled examples must work offline in source and portable app layouts."""

import hashlib
import re
import shutil
from pathlib import Path
import tempfile
import unittest

from tools import package
from tricksurf import core, downloads, engine, jobs, project


class ExampleTests(unittest.TestCase):
    def setUp(self):
        # Test only release inputs. A user's own playlists and sidecars may live alongside them.
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / 'Tour – 雪'
        self.examples = root / 'examples'
        for name in package.APP_FILES:
            if name.startswith('examples/'):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(core.ROOT / name, target)

    def test_matching_a_moved_tour_keeps_same_named_recordings_separate(self):
        moved = self.examples / 'replays'
        files = [Path('original') / map_name / 'run.replay' for map_name in ('compact', 'grid')]
        self.assertEqual(core.match_recordings(moved / 'grid', files), {files[1]: moved / 'grid/run.replay'})
        self.assertEqual(core.match_recordings(moved, files), {f: moved / f.parent.name / f.name for f in files})

    def test_map_tour_has_one_verified_recording_per_catalog_entry(self):
        clips, _ = core.read_playlist(self.examples / 'playlist.txt')
        self.assertEqual([c.map for c in clips], [m['bsp'] for m in core.CATALOG.values()])
        seen = set()
        for (name, entry), clip in zip(core.CATALOG.items(), clips, strict=True):
            with self.subTest(map=name):
                self.assertTrue(clip.file.is_relative_to(self.examples / 'replays'))
                data = clip.file.read_bytes()
                self.assertTrue(downloads.valid_replay(data))
                digest = hashlib.sha256(data).hexdigest()
                self.assertNotIn(digest, seen)
                seen.add(digest)
                record = core.record_metadata(clip.file)
                self.assertEqual(record['map'], name)
                self.assertEqual(record['sha256'], digest)
                self.assertEqual(self.examples / record['replay_path'], clip.file)
                self.assertEqual(core.suggested_map(clip.file), entry['bsp'])
                if record['source'] == 'trick.surf':
                    self.assertTrue(record['replay_url'].startswith(downloads.API + '/replays/'))
                    self.assertTrue(record['trick_url'].startswith(f'https://trick.surf/maps/{name}/tricks/'))
                else:
                    self.assertEqual((name, record['source']), ('tsurf_grid', 'offline'))
                rec = core.Recording(clip)
                self.assertTrue(rec.valid)
                self.assertEqual((rec.info['title'], rec.info['player']), (record['trick'], record['player']))
                self.assertEqual((rec.start, rec.end), (rec.info['timed_start'], rec.info['timed_end']))
        with tempfile.TemporaryDirectory() as tmp:
            outputs, errors = jobs.plan(clips, engine.DEFAULTS, jobs.JOINED, Path(tmp), 'tour.mp4',
                                        jobs.Inspector(), game_checks=False)
        self.assertFalse(errors)
        self.assertEqual(outputs[0].indices, list(range(1, len(clips) + 1)))
        self.assertEqual(outputs[0].frames, 18239)
        rec = core.Recording(clips[0])
        self.assertEqual((rec.info['title'], rec.info['player']), ('Pink Ambulance', 'prog'))
        self.assertTrue(rec.start <= 300 < 339 <= rec.end)
        fish = next(c for c in clips if c.map == core.CATALOG['tsurf_concretejungle']['bsp'])
        rec = core.Recording(fish)
        self.assertEqual((rec.info['title'], rec.info['player']), ('!fish', 'pls'))
        self.assertTrue(rec.start <= 970 < 1061 <= rec.end)

    def test_video_project_reproduces_the_joined_movie(self):
        clips, _, settings, _, _ = project.load_project(self.examples / 'double-run.svrproject')
        runs = [core.Recording(clip) for clip in clips if clip.enabled]
        self.assertEqual(
            [(rec.info['title'], rec.info['player'], rec.info['hud_theme'] or settings['theme']) for rec in runs],
            [('Bingo', 'c', 'ember'), ('Pink Ambulance', 'prog', 'glacier')],
        )
        self.assertEqual(settings['fps'], 120)
        self.assertEqual(core.boundaries([rec.timing() for rec in runs], settings['fps']), [664, 1401])

    def test_readme_playlist_reproduces_the_one_second_cut(self):
        readme = (package.ROOT / 'README.md').read_text(encoding='utf-8')
        sample, = re.findall(r'```text\n(tsurf_.*?)```', readme, re.S)
        path = self.examples / 'my-cuts.txt'
        path.write_text(sample, encoding='utf-8')
        clips, _ = core.read_playlist(path)
        custom, _ = core.read_playlist(self.examples / 'custom.txt')
        self.assertEqual([clip.line() for clip in clips], [clip.line() for clip in custom[:3]])
        cut = core.Recording(clips[1])
        self.assertEqual((cut.start, cut.end, cut.duration_ms), (300, 339, 1000))
        self.assertEqual(cut.info['hud_theme'], 'ember')
        self.assertEqual(core.boundaries([cut.timing()], 120), [120])

    def test_examples_are_self_contained_and_shipped(self):
        self.assertEqual(len(list(self.examples.rglob('*.replay'))), len(core.CATALOG))
        clips, _ = core.read_playlist(self.examples / 'playlist.txt')
        runs = {(c.map, c.file) for c in clips}
        custom, _ = core.read_playlist(self.examples / 'custom.txt')
        cuts, _, settings, _, tick = project.load_project(self.examples / 'first-edit.svrproject')
        for c in custom + cuts:
            self.assertIn((c.map, c.file), runs)
            self.assertTrue(core.Recording(c).valid)
        self.assertEqual(len(custom), 5)
        self.assertEqual(core.Recording(custom[1]).duration_ms, 1000)
        self.assertIn(tick, cuts[0].markers)
        timings = [core.Recording(c).timing() for c in cuts if c.enabled]
        self.assertEqual(core.boundaries(timings, settings['fps'])[-1], 323)
