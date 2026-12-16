"""Small synthetic BSPs keep asset tests independent of Steam and network access."""
import bz2
import hashlib
from importlib.util import find_spec
import io
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tricksurf import assets


def bsp_with_pak(files):
    archive = io.BytesIO()
    with ZipFile(archive, 'w') as pak:
        for name, value in files.items():
            pak.writestr(name, value)
    data = bytearray(1036)
    data[:8] = b'VBSP\x14\0\0\0'
    for index, blob in ((43, b'custom/glow\x00'), (40, archive.getvalue())):
        struct.pack_into('<II', data, 8 + index * 16, len(data), len(blob))
        data.extend(blob)
    return bytes(data)


class InputChecks(unittest.TestCase):
    def test_reject_unsafe_members_and_zip_limits(self):
        for name in ('/absolute', 'x/../escape', 'C:\\drive', 'x\\..\\file', 'x/.. /file'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                assets._pak(bsp_with_pak({name: b'v'}))
        with patch.object(assets, 'MAX_ARCHIVE', 4), self.assertRaises(ValueError):
            assets._pak(bsp_with_pak({'x': b'hello'}))
        with patch.object(assets, 'MAX_ASSET', 4), self.assertRaises(ValueError):
            assets._pak(bsp_with_pak({'x': b'hello'}))

    def test_extract_only_after_pinned_download(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(assets, 'urlopen') as request:
            root = Path(tmp)
            with self.assertRaisesRegex(assets.BSPSourceError, 'one-time download'):
                assets._extractor(root, False, lambda: False)
            request.assert_not_called()
            request.return_value = io.BytesIO(b'not the pinned archive')
            with self.assertRaisesRegex(assets.BSPSourceError, 'checksum'):
                assets._extractor(root, True, lambda: False)
            self.assertEqual(list(root.iterdir()), [])

    def test_installer_failure_stops_batch_but_does_not_mask_cancellation(self):
        from tools import prepare_assets
        with tempfile.TemporaryDirectory() as tmp, patch.object(assets, 'urlopen') as request:
            request.return_value = io.BytesIO(b'partial')
            with self.assertRaises(InterruptedError):
                assets._extractor(Path(tmp), True, lambda: True)
            request.side_effect = TimeoutError('download timed out')
            with self.assertRaisesRegex(assets.BSPSourceError, 'timed out') as error:
                assets._extractor(Path(tmp), True, lambda: False)
        with (patch.object(assets, 'prepare', side_effect=error.exception) as prepare,
              patch('sys.argv', ['prepare_assets.py', 'prepare']),
              patch('sys.stderr', new_callable=io.StringIO) as log):
            self.assertEqual(prepare_assets.main(), 1)
            prepare.assert_called_once()
            self.assertIn('timed out', log.getvalue())

    def test_clear_rejects_non_catalog_path(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            assets.clear('../elsewhere', root=tmp)


@unittest.skipUnless(find_spec('srctools') and find_spec('numpy'), 'requires the editor asset packages')
class OfflineMaps(unittest.TestCase):
    stem = 'tsurf_sample'

    def setUp(self):
        from srctools.filesys import VirtualFileSystem
        from srctools.vtf import VTF

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.root = self.folder / 'asset cache'
        self.data = bsp_with_pak({
            'materials/Custom/Glow.vmt': b'Patch { include "materials/parent.vmt" insert { "$selfillum" 1 } }',
            'materials/space .vmt': b'UnlitGeneric { "$basetexture" "texture" }',
            'sp_0.vhv': b'lighting',
        })
        self.archive = self.folder / (self.stem + '.bsp.bz2')
        packed = bz2.compress(self.data)
        self.archive.write_bytes(packed)
        item = dict(bsp=self.stem, size=len(self.data), sha256=hashlib.sha256(self.data).hexdigest(),
                    bz2_sha256=hashlib.sha256(packed).hexdigest())
        self.enterContext(patch.dict(assets.STEMS, {self.stem: item}))
        texture = VTF(64, 64)
        texture.get().fill(10, 20, 30, 40)
        texture.get(mipmap=1).fill(1, 2, 3, 4)
        stream = io.BytesIO()
        texture.save(stream)
        self.game = VirtualFileSystem({
            'materials/parent.vmt': b'LightmappedGeneric { "$basetexture" "texture" }',
            'materials/texture.vtf': stream.getvalue(),
            'materials/custom/glow.vmt': b'UnlitGeneric { "$basetexture" "wrong" }',
            'materials/unreferenced.vmt': b'UnlitGeneric {}',
        })
        self.packages = self.enterContext(patch.object(assets, '_packages', return_value=[self.game]))
        self.enterContext(patch.object(assets, '_extractor', return_value=Path('private-java')))
        self.extract = self.enterContext(patch.object(assets, '_unpack', side_effect=self.unpack))

    @staticmethod
    def unpack(java, bsp, cancelled):
        folder = bsp.parent / 'test-assets'
        with assets._pak(bsp.read_bytes()) as z:
            z.extractall(folder)
        return folder

    def prepare(self, **kw):
        return assets.prepare(self.stem, root=self.root, game=self.folder, maps_dir=self.folder, **kw)

    def test_uncached_preview_does_not_install_or_write(self):
        with assets.AssetStore(self.stem, data=self.data, game=self.folder, root=self.root) as store:
            self.assertEqual(store.material('custom/glow')['$selfillum'], '1')
            self.assertEqual(store.material('space ')['shader'], 'unlitgeneric')
            self.assertEqual(store.texture('texture')[2][:4], bytes((10, 20, 30, 40)))
            self.assertIsNone(store.texture('absent'))
        self.assertFalse(self.root.exists())
        self.extract.assert_not_called()

    def test_offline_read_resolves_patches_and_exact_mip(self):
        result = self.prepare()
        self.assertEqual((result['missing'], result['external']), ([], 2))
        with ZipFile(self.root / self.stem / 'content.zip') as archive:
            self.assertTrue(all(member.create_system == 3 for member in archive.infolist()))
        self.assertNotIn(b'\r', (self.root / self.stem / 'manifest.json').read_bytes())
        self.assertEqual(assets.verify(self.stem, root=self.root), result)
        self.packages.side_effect = AssertionError('offline access reached game archives')
        self.archive.unlink()
        with patch.object(assets.core, 'find_game', side_effect=AssertionError('tried to locate Steam')):
            self.assertEqual(self.prepare(), result)
            self.extract.assert_called_once()
            with assets.AssetStore(self.stem, root=self.root) as store:
                self.assertEqual(store.data, self.data)
                self.assertEqual(store.read('sp_0.vhv'), b'lighting')
                self.assertEqual(store.material('custom/glow')['shader'], 'lightmappedgeneric')
                self.assertEqual(store.material('custom/glow')['$selfillum'], '1')
                self.assertEqual(store.texture('texture', 32), (32, 32, b'\x01\x02\x03\x04' * 1024))
                with self.assertRaises(FileNotFoundError):
                    store.read('materials/unreferenced.vmt')

    def test_cancel_rebuild_and_content_loss_keep_last_good_copy(self):
        result = self.prepare()
        with self.assertRaises(InterruptedError):
            self.prepare(rebuild=True, cancelled=lambda: True)
        self.packages.return_value = []
        with self.assertRaisesRegex(ValueError, 'Previous cache retained'):
            self.prepare(rebuild=True)
        self.extract.side_effect = OSError('extractor failed')
        with self.assertRaises(OSError):
            self.prepare(rebuild=True)
        self.assertEqual(assets.verify(self.stem, root=self.root), result)
        self.assertEqual(list(self.root.iterdir()), [self.root / self.stem])

    def test_missing_patch_parent_marks_partial_and_next_prepare_recovers(self):
        original = self.packages.return_value
        self.packages.return_value = []
        partial = self.prepare()
        self.assertEqual(partial['missing'], ['materials/custom/glow.vmt'])
        self.packages.return_value = original
        complete = self.prepare()
        self.assertFalse(complete['missing'])
        self.assertNotEqual(partial['asset_id'], complete['asset_id'])

    def test_dynamic_scenery_sidecars_skin_and_envmap_are_cached(self):
        from srctools.filesys import VirtualFileSystem
        model = 'models/tree'
        self.packages.return_value.append(VirtualFileSystem({
            model + '.mdl': b'header', model + '.vvd': b'vertices', model + '.dx90.vtx': b'indices',
            'materials/tree.vmt': b'VertexLitGeneric { "$basetexture" "texture" "$envmap" "studio" }',
            'materials/studio.vtf': b'environment',
        }))
        scenery = [SimpleNamespace(model=model + '.mdl'), SimpleNamespace(model='models/missing.mdl')]
        with patch('tricksurf.props.dynamic_instances', return_value=scenery), patch('srctools.mdl.Model') as mdl:
            mdl.return_value.iter_textures.return_value = ['materials/tree.vmt']
            info = self.prepare()
        self.assertEqual(info['missing'], [])
        self.assertIn('models/missing.mdl', info['optional_missing'])
        with assets.AssetStore(self.stem, root=self.root) as store:
            self.assertEqual(store.read('models/tree.vvd'), b'vertices')
            self.assertEqual(store.material('tree')['$envmap'], 'studio')
            self.assertEqual(store.read('materials/studio.vtf'), b'environment')

    def test_verify_catches_same_size_corruption_clear_preserves_unrelated_files(self):
        self.prepare()
        folder = self.root / self.stem
        other = folder / 'leave-me.txt'
        other.write_text('user file')
        content = folder / 'content.zip'
        with content.open('r+b') as stream:
            stream.write(b'BAD')
        with self.assertRaisesRegex(ValueError, 'damaged.*Rebuild'):
            assets.verify(self.stem, root=self.root)
        assets.clear(self.stem, root=self.root)
        self.assertEqual(list(folder.iterdir()), [other])
        with self.assertRaises(FileNotFoundError):
            assets.AssetStore(self.stem, root=self.root)

    def test_reject_unverified_archive_before_unpacking(self):
        self.archive.write_bytes(b'wrong build')
        with self.assertRaisesRegex(ValueError, 'Invalid map archive'):
            self.prepare()
        self.extract.assert_not_called()

    def test_bad_extract_does_not_replace_previous_cache(self):
        before = self.prepare()

        def corrupt(java, bsp, cancelled):
            folder = self.unpack(java, bsp, cancelled)
            (folder / 'sp_0.vhv').write_bytes(b'junkdata')
            return folder

        self.extract.side_effect = corrupt
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            self.prepare(rebuild=True)
        self.assertEqual(assets.verify(self.stem, root=self.root), before)
