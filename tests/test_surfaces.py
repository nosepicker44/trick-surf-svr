"""Material, offline isolation, GPU projection and fallback contracts."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from math import radians, tan
from pathlib import Path
from tempfile import TemporaryDirectory

from tricksurf import assets, scene, surfaces


class SurfaceTests(TestCase):
    def test_uv_transform(self):
        self.assertEqual(surfaces.uv_transform(''), ((1, 0, 0), (0, 1, 0)))
        u, v = surfaces.uv_transform('center 0.5 0.5 scale 2 1 rotate 90 translate 1 0')
        self.assertAlmostEqual(sum(a*b for a,b in zip(u, (1, 0, 1))), 2.)
        self.assertAlmostEqual(sum(a*b for a,b in zip(v, (1, 0, 1))), 1.5)
        self.assertEqual(surfaces.uv_transform('rotate inf'), surfaces.uv_transform(''))

    def test_material_modes(self):
        def decode(name):
            self.assertNotEqual(name, 'absent')
            return name
        self.assertIsNone(surfaces.surface({'%compilenodraw':'1', '$basetexture':'absent'}, decode))
        mat = surfaces.surface({'$color':'[.25 .25 .25]', '$alphatest':'1', '$detail':'grain',
                                '$detailblendfactor':'1.55', '$basetexture2':'grass'}, decode)
        self.assertAlmostEqual(mat.tint[0], .25 ** (1/2.2))
        self.assertEqual(mat.second, 'grass')
        self.assertEqual(mat.effects[0], .5)
        self.assertEqual(mat.detail_params, (4., 1.55))
        self.assertFalse(mat.transparent)
        water = surfaces.surface({'shader':'water', '$fogcolor':'{51 204 255}'}, decode)
        self.assertEqual(water.tint[:3], (.2, .8, 1.))
        self.assertTrue(water.transparent)
        self.assertEqual(water.effects[3], 1.)

    def test_unknown_map_stays_in_sketch(self):
        with self.assertRaisesRegex(ValueError, 'catalogued'):
            surfaces.load_world('custom_bsp')

    def test_prepared_sketch_precedes_steam(self):
        stem = next(iter(assets.STEMS))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / (stem + '.bsp')
            path.write_bytes(b'cached')
            with (patch.object(assets, 'cached_bsp', return_value=path),
                  patch.object(scene.maps, 'file_matches', return_value=True),
                  patch.object(scene, 'find_game', side_effect=AssertionError('Steam access'))):
                self.assertEqual(scene.map_data(stem), b'cached')

    def test_exclusive_cache_mode(self):
        with (patch.object(assets, 'cached_bsp', return_value=None),
              patch.object(scene, 'find_game', side_effect=AssertionError('Steam access'))):
            with self.assertRaises(FileNotFoundError):
                surfaces.load_world(next(iter(assets.STEMS)), cached_only=True)

    def test_source_projection(self):
        from tricksurf.ui.gl_scene import camera
        pose = SimpleNamespace(pitch=0, yaw=0)
        forward, right, up, focal = camera(pose, 0, 1280, 720)
        self.assertEqual((forward, right, up), ((1,0,0), (0,-1,0), (0,0,1)))
        self.assertAlmostEqual(focal[0]*640, 480)
        self.assertAlmostEqual(focal[1]*360, 480)
        self.assertAlmostEqual(camera(pose, 65, 1920, 1080)[3][1]*540, 720 / tan(radians(65/2)))
