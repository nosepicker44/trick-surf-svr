"""Tiny generated CS:S BSP geometry and studio asset records, no game required."""
import lzma
import struct
import unittest

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('Install the textured preview runtime to test mesh loading')

from tricksurf import mesh, props


def bsp(sections):
    data = bytearray(1036)
    data[:8] = struct.pack('<4sI', b'VBSP', 20)
    for index, block in sections.items():
        struct.pack_into('<II', data, 8 + 16*index, len(data), len(block))
        data.extend(block)
    return bytes(data)


def square(displaced=False, flags=0):
    # Unit material repeats twice in U and once in V over this 64 x 64 brush.
    face = np.zeros(1, mesh.FACE)
    face['edges'] = 4
    face['size'] = 1, 1
    face['disp'] = 0 if displaced else -1
    sections = {
        0: b'{\n"skyname" "sunrise"\n}',
        1: struct.pack('<4fi', 0, 0, 1, 0, 2),
        2: struct.pack('<3f5i', 1, 1, 1, 0, 32, 64, 32, 64),
        3: struct.pack('<12f', 0, 0, 0, 0, 64, 0, 64, 64, 0, 64, 0, 0),
        6: struct.pack('<16f2i', 1, 0, 0, 0, 0, 1, 0, 0, 1/64, 0, 0, 0, 0, 1/64, 0, 0, flags, 0),
        7: face.tobytes(),
        8: bytes([255, 0, 0, 0, 0, 255, 0, 0, 0, 0, 255, 0, 255, 255, 255, 255]),
        12: struct.pack('<8H', 0, 1, 1, 2, 3, 2, 3, 0),
        13: struct.pack('<4i', 0, 1, -2, 3),
        14: bytes(44) + struct.pack('<I', 1),
        43: b'Course/Ramp\0',
        44: bytes(4),
    }
    if displaced:
        sections[26] = struct.pack('<3f3i152x', 0, 0, 0, 0, 0, 2)
        grid = np.zeros((25, 5), '<f4')
        grid[12] = (0, 0, 1, 20, 255)
        sections[33] = grid.tobytes()
    return sections


class GeometryTests(unittest.TestCase):
    def test_material_projection_and_lightmap_borders(self):
        world = mesh.build(bsp(square()), self.fail, hdr=True)
        self.assertEqual((world.sky, world.stats['hdr']), ('sunrise', 0))
        v = world.batches['course/ramp']
        self.assertEqual((v.dtype, v.shape), ('float32', (6, 14)))
        self.assertTrue(v.flags.c_contiguous)
        np.testing.assert_allclose(v[:, 3:5], v[:, :2] / [32, 64])
        a = world.lightmap
        x, y = (v[:, 5:7] * [a.shape[1], a.shape[0]]).astype(int).T
        np.testing.assert_array_equal(a[y[0], x[0]], [128, 0, 0, 255])
        np.testing.assert_array_equal(a[y[1], x[1]], [0, 0, 128, 255])
        np.testing.assert_array_equal(a[y[2], x[2]], [93, 93, 93, 255])
        np.testing.assert_array_equal(a[y[0]-1, x[0]-1], a[y[0], x[0]])
        np.testing.assert_array_equal(a[y[2]+1, x[2]+1], a[y[2], x[2]])
        np.testing.assert_array_equal(a[0, 0], [128, 128, 128, 255])

    def test_sky_and_hdr_lighting(self):
        blocks = square(flags=4)
        blocks[58] = blocks[7]
        blocks[53] = bytes([0, 255, 0, 0] * 4)
        world = mesh.build(bsp(blocks), self.fail, hdr=True)
        self.assertEqual(world.stats['hdr'], 1)
        self.assertEqual(list(world.batches), ['tools/toolsskybox'])
        np.testing.assert_array_equal(world.lightmap[2, 1], [0, 128, 0, 255])

    def test_displacement_keeps_projected_uv_and_blend(self):
        world = mesh.build(bsp(square(displaced=True)), self.fail)
        self.assertEqual(world.stats['displacements'], 1)
        self.assertEqual(world.stats['triangles'], 32)
        v = world.batches['course/ramp']
        center = v[v[:, 2].argmax()]
        np.testing.assert_allclose(center[:5], [32, 32, 20, 1, .5])
        np.testing.assert_allclose(center[10:], [0, 0, 1, 1])
        self.assertTrue(np.all(v[v[:, 2] == 0, 13] == 0))

    def test_truncated_lightmap_and_invalid_edges(self):
        for index, block in [(8, b'\0'*12), (13, struct.pack('<4i', 0, 1, -4, 3))]:
            with self.subTest(index=index), self.assertRaises(ValueError):
                mesh.build(bsp({**square(), index: block}), self.fail)

    def test_projected_overlay_clips_and_interpolates_lightmap(self):
        blocks = square()
        blocks[44] += struct.pack('<I', len(blocks[43]))
        blocks[43] += b'course/finish\0'
        blocks[2] += struct.pack('<3f5i', 1, 1, 1, 1, 32, 32, 32, 32)
        blocks[6] += bytes(68) + struct.pack('<I', 1)
        blocks[45] = struct.pack('<IHH256x22f', 0, 1, 1, 0, 1, 1, 0,
                                 -8, -8, 1, -8, 8, 0, 8, 8, 0, 8, -8, 0,
                                 32, 32, 0, 0, 0, 1)
        world = mesh.build(bsp(blocks), self.fail)
        self.assertEqual(world.stats['overlays'], 1)
        overlay = world.batches['course/finish']
        np.testing.assert_allclose(overlay[:, :2].min(axis=0), [24, 24])
        np.testing.assert_allclose(overlay[:, :2].max(axis=0), [40, 40])
        np.testing.assert_allclose(overlay[:, 3], (overlay[:, 0] - 24)/16)
        np.testing.assert_allclose(overlay[:, 4], (40 - overlay[:, 1])/16)
        self.assertTrue(np.all(overlay[:, 2] > 0))
        atlas_xy = overlay[:, 5:7] * world.lightmap.shape[1::-1]
        np.testing.assert_allclose(atlas_xy, overlay[:, :2]/64 + [1.5, 2.5])

    def test_infodecal_uses_vtf_dimensions_and_decal_scale(self):
        blocks = square()
        blocks[0] += b'{"origin" "4 32 .1" "texture" "decals/label" "classname" "infodecal"}'
        store = {'materials/paint.vtf': struct.pack('<16xHH', 128, 64)}
        lookup = {'decals/label': {'$basetexture': 'paint', '$decalscale': '.25'}}
        world = mesh.build(bsp(blocks), store.__getitem__, material=lookup.__getitem__)
        self.assertEqual(world.stats['decals'], 1)
        decal = world.batches['decals/label']
        np.testing.assert_allclose(decal[:, :2].min(axis=0), [0, 24])
        np.testing.assert_allclose(decal[:, :2].max(axis=0), [20, 40])
        self.assertAlmostEqual(float(decal[:, 3].min()), .375)


class PropTests(unittest.TestCase):
    def test_v10_uses_exact_compressed_length(self):
        record = struct.pack('<6f3H2xi28xIHH', 1, 2, 3, 0, 90, 0, 0, 0, 1, 2, 320, 32, 32)
        raw = struct.pack('<I128sIHI', 1, b'Models\\Bush.MDL', 1, 8, 1) + record
        lz = lzma.compress(raw, format=lzma.FORMAT_ALONE)
        packed = struct.pack('<4sII', b'LZMA', len(raw), len(lz)-13) + lz[:5] + lz[13:]
        header = struct.pack('<I4sHHII', 1, b'prps', 1, 10, 1036+20, len(raw))
        prop, = props.instances(bsp({35: header + packed}))
        self.assertEqual((prop.model, prop.skin, prop.flags), ('models/bush.mdl', 2, 320))
        self.assertEqual(prop.leaves.tolist(), [8])
        np.testing.assert_allclose([1, 0, 0] @ props._rotation(prop.angles), [0, 1, 0], atol=1e-6)
        with self.assertRaises(ValueError):
            list(props.instances(bsp({35: header + packed[:-1]})))

    def test_dynamic_scenery_ignores_invisible_models(self):
        dynamic = b'{"classname" "prop_dynamic_override" "model" "models/tree.mdl" "modelscale" "2"}'
        hidden = b'{"classname" "prop_dynamic" "model" "models/a.mdl" "StartDisabled" "1"}'
        item, = props.dynamic_instances(bsp({0: dynamic + hidden}))
        self.assertEqual((item.model, item.scale), ('models/tree.mdl', 2))

    def test_vhv_bgra_and_lod_selection(self):
        header = struct.pack('<I4s4I16x', 2, b'abcd', 4, 4, 2, 2)
        lighting = header + struct.pack('<3I16x3I16x', 1, 1, 96, 0, 1, 100) + bytes(4) + bytes([5, 10, 15, 255])
        rgb, = props._lighting({'sp_2.vhv': lighting}.__getitem__, 2, b'abcd', False)
        np.testing.assert_allclose(rgb[0]*127.5, [15, 10, 5])

    def test_model_with_vvd_fixup_and_skin(self):
        # A single, unlit prop with two skins. The VVD fixup reorders the
        # vertices and the VTX group maps them to the final triangle.
        mdl = bytearray(720)
        struct.pack_into('<4sI4s', mdl, 0, b'IDST', 48, b'link')
        struct.pack_into('<9I', mdl, 204, 2, 240, 1, 368, 1, 2, 372, 1, 376)
        struct.pack_into('<I', mdl, 240, 660-240)
        struct.pack_into('<I', mdl, 304, 664-304)
        struct.pack_into('<I2H', mdl, 368, 670, 0, 1)
        struct.pack_into('<4I', mdl, 376, 0, 1, 0, 16)
        struct.pack_into('<3I', mdl, 392+72, 1, 148, 3)
        struct.pack_into('<4I', mdl, 540, 0, 0, 3, 0)
        mdl[660:] = b'red\0green\0models/leaf/\0'
        vvd = bytearray(88)
        struct.pack_into('<4sI4sII', vvd, 0, b'IDSV', 4, b'link', 1, 3)
        struct.pack_into('<3I', vvd, 48, 2, 64, 88)
        struct.pack_into('<6I', vvd, 64, 0, 2, 1, 0, 0, 2)
        for x, y in ((0, 0), (1, 0), (0, 1)):
            vvd.extend(struct.pack('<16x8f', x, y, 0, 0, 0, 1, x, y))
        vtx = bytearray(73)
        struct.pack_into('<I12x4s8x2I', vtx, 0, 7, b'link', 1, 36)
        struct.pack_into('<6I4x2I', vtx, 36, 1, 8, 1, 8, 1, 12, 1, 9)
        vtx.extend(struct.pack('<6Ix', 3, 25, 3, 52, 1, 58))
        for index in (1, 2, 0):
            vtx.extend(struct.pack('<4xH3x', index))
        vtx.extend(struct.pack('<3H2I10xB8x', 0, 2, 1, 3, 0, 1))
        files = {'models/test.mdl': mdl, 'models/test.vvd': vvd, 'models/test.dx90.vtx': vtx,
                 'materials/models/leaf/red.vmt': b'text', 'materials/models/leaf/green.vmt': b'text'}
        blocks = square()
        blocks[0] += b'{"classname" "prop_dynamic" "model" "models/test.mdl" "skin" "1" "origin" "1 2 3"}'
        world = mesh.build(bsp(blocks), files.__getitem__)
        tri = world.batches['models/leaf/green']
        np.testing.assert_allclose(tri[:, :3], [[1, 2, 3], [1, 3, 3], [2, 2, 3]])
        np.testing.assert_allclose(tri[:, 3:5], [[0, 0], [0, 1], [1, 0]])
        vtx[16:20] = b'bad!'
        with self.assertRaisesRegex(ValueError, 'checksum'):
            mesh.build(bsp(blocks), files.__getitem__)

    def test_leaf_cube_uses_normalized_linear_intensity(self):
        data = bsp({10: bytes(32), 52: struct.pack('<HH', 1, 0), 56: bytes([128, 64, 32, 249]*6) + bytes(4)})
        prop = props.Prop('tree.mdl', (0, 0, 0), (0, 0, 0), 0, 0, (0, 0, 0), np.array([0]))
        np.testing.assert_allclose(props._Ambient(data, False).cube(prop)[0], [1, .5, .25])

    def test_world_blocks_direct_sun(self):
        data = bsp({15: struct.pack('<9f3i7f3i', 0, 0, 0, 1, 1, 1, 0, 0, -1, 0, 3, 0, *([0]*10))})
        roof = np.array([[0, 0, 20], [1, 0, 20], [0, 1, 20]], dtype='f4')
        sun = props._Sun(data, False, {'roof': [roof]})
        self.assertFalse(sun.visible((.2, .2, 0)))
        self.assertTrue(sun.visible((.8, .8, 0)))
        self.assertTrue(sun.visible((.2, .2, 24)))
