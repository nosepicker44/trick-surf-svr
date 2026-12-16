"""Replay trial contract tests. No Blender, game, display or network required."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from tools import blender_trial as trial
from tools.blender_worker import camera_parameters, camera_shift
from tricksurf import core, jobs, project


class BlenderTrialTests(unittest.TestCase):
    def test_source_lens_and_camera_axes(self):
        xyz, rotation, lens = camera_parameters([100, -200, 300], 0, 0, 0, .01905)
        right, up, back = zip(*rotation)
        self.assertEqual(right, (0., -1., 0.))
        self.assertEqual(up, (0., 0., 1.))
        self.assertEqual(back, (-1., 0., 0.))
        self.assertAlmostEqual(lens * 720 / 24, 480)
        for got, expected in zip(xyz, (1.905, -3.81, 5.715)):
            self.assertAlmostEqual(got, expected)
        _, matrix, narrow = camera_parameters([0] * 3, 30, 90, 65, 1.)
        self.assertGreater(narrow, lens)
        self.assertAlmostEqual(matrix[2][2], .5)
        self.assertAlmostEqual(matrix[0][0], 1.)

    def test_d3d9_pixel_centres_follow_vertical_sensor_fit(self):
        for width, height in ((1280, 720), (1920, 1080), (640, 480)):
            sx, sy = camera_shift(height)
            self.assertAlmostEqual(width / 2 - sx * height, width / 2 + .5)
            self.assertAlmostEqual(height / 2 + sy * height, height / 2 + .5)

    def test_joined_tour_uses_final_shutter_sample(self):
        clips = core.read_playlist(trial.ROOT / 'examples/playlist.txt')[0]
        _, counts = jobs.scan(clips, 60, jobs.Inspector())
        offset = 0
        for clip, count in zip(clips, counts):
            positions = trial.sample_frames(clip, offset, count, 60, 21, 2)
            rec = core.Recording(clip)
            self.assertEqual(len(positions), 21)
            self.assertEqual(positions[0]['frame'], offset)
            self.assertEqual(positions[-1]['tick'], rec.end)
            self.assertEqual(positions[-1]['frame'], offset + count - 1)
            for p in positions:
                n = p['local']
                tick, pose = rec.exposure(2*n + 1, 120, n + 1 == count)
                self.assertEqual((p['tick'], p['eye']), (tick, list(pose.eye)))
            offset += count
        self.assertEqual(offset, 9120)

    def test_freeze_keyed_fov_and_disabled_repeat(self):
        clips = project.load_project(trial.ROOT / 'examples/first-edit.svrproject')[0]
        _, counts = jobs.scan(clips, 120, jobs.Inspector())
        self.assertEqual(counts, [119, 84, 120, 0])
        frames = trial.sample_frames(clips[0], 0, counts[0], 120, counts[0], 4)
        for p in frames[60:95]:
            self.assertEqual((p['tick'], p['fov']), (339, 65))
            self.assertEqual(p['eye'], frames[60]['eye'])
        self.assertEqual(frames[-1]['tick'], 369)

    def test_reject_unverified_addon_before_unpacking(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'SourceIO.zip'
            archive.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'SourceIO'):
                trial.private_env(root, archive)
            self.assertEqual(list(root.iterdir()), [archive])

    @unittest.skipUnless(find_spec('numpy'), 'requires the editor array package')
    def test_sky_faces_are_oriented_for_blender(self):
        keys = ['rt', 'lf', 'bk', 'ft', 'up', 'dn']
        images = {name: (1, 1, bytes([i, 0, 0, 255])) for i, name in enumerate(keys)}
        pixels = trial.panorama(SimpleNamespace(sky=keys, images=images), width=32)
        self.assertEqual(list(pixels[8, [16, 0, 8, 24], 0]), [0, 1, 2, 3])
        self.assertEqual(list(pixels[[15, 0], 16, 0]), [4, 5])


@unittest.skipUnless(find_spec('av') and find_spec('numpy'), 'requires the editor media packages')
class BlenderTrialOutputTests(unittest.TestCase):
    def test_landmark_displacement_and_flat_surfaces(self):
        import numpy as np
        from tools import compare_landmarks

        source = np.zeros((720, 1280), dtype=np.float32)
        self.assertFalse(list(compare_landmarks.landmarks(compare_landmarks.gradients(source))))
        source[170:360, 205:410] = 220
        test = np.roll(source, (-3, 4), axis=(0, 1))
        gradients = compare_landmarks.gradients(source)
        matches = compare_landmarks.measure(gradients, test, compare_landmarks.landmarks(gradients))
        self.assertGreaterEqual(len(matches), 3)
        self.assertTrue(all((item['dx'], item['dy']) == (4, -3) for item in matches))

    def test_no_clobber_and_no_partial_movie(self):
        import av
        import numpy as np

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'demo.mp4'
            image = root / 'frame.png'
            frame = av.VideoFrame.from_ndarray(np.zeros((720, 1280, 3), dtype='u1'), format='rgb24')
            with av.open(str(image), mode='w', format='image2') as output:
                stream = output.add_stream('png')
                stream.width, stream.height, stream.pix_fmt = 1280, 720, 'rgb24'
                output.mux(stream.encode(frame))
                output.mux(stream.encode())
            with self.assertRaisesRegex(ValueError, 'out of order'):
                with trial.publish_movie(path, 60, 2) as movie:
                    movie.add(image, 1)
            self.assertFalse(path.exists())
            with trial.publish_movie(path, 60, 2) as movie:
                movie.add(image, 0)
                movie.add(image, 1)
            with av.open(str(path)) as result:
                self.assertEqual(result.streams.video[0].average_rate, 60)
                self.assertEqual(len(list(result.decode(video=0))), 2)
            original = path.read_bytes()
            with self.assertRaisesRegex(ValueError, 'unused'):
                with trial.publish_movie(path, 60, 2):
                    self.fail('Should have raised before opening the movie.')
            self.assertEqual(path.read_bytes(), original)
