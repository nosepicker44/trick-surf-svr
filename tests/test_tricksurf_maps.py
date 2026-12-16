import bz2
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import tricksurf_maps as maps


class MapPackTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / "Steam Library/steamapps/common/Counter-Strike Source"
        (self.game / "cstrike").mkdir(parents=True)
        (self.game / "cstrike_win64.exe").touch()
        self.archives = self.root / "maps"
        self.archives.mkdir()
        self.data = b"VBSP" + bytes(range(256))
        self.stem = "tsurf_test_b07"
        self.archive = self.archives / (self.stem + ".bsp.bz2")
        self.archive.write_bytes(bz2.compress(self.data))
        self.install_path = self.game / "cstrike/custom/svr_tricksurf/maps" / (self.stem + ".bsp")
        self.catalog = {"tsurf_test": {"bsp": self.stem, "sha256": hashlib.sha256(self.data).hexdigest(),
                                       "size": len(self.data)}}

    def install(self):
        maps.install_maps(self.game, [self.stem, self.stem], self.catalog, self.archives)

    def test_install_and_reuse_verified_bsp(self):
        self.install()
        self.assertEqual(self.install_path.read_bytes(), self.data)
        self.archive.unlink()
        self.install()

    def test_reuse_existing_custom_copy_and_report_conflicts(self):
        other = self.game / "cstrike/custom/other/maps" / self.install_path.name
        other.parent.mkdir(parents=True)
        other.write_bytes(self.data)
        self.install()
        self.assertFalse(self.install_path.exists())
        other.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "different build"):
            self.install()
        self.assertEqual(other.read_bytes(), b"wrong")

    def test_corrupt_bundle_preserves_existing_file(self):
        self.install_path.parent.mkdir(parents=True)
        self.install_path.write_bytes(b"old")
        self.archive.write_bytes(bz2.compress(b"unexpected contents"))
        with self.assertRaisesRegex(ValueError, "verification failed"):
            self.install()
        self.assertEqual(self.install_path.read_bytes(), b"old")
        self.assertEqual(list(self.install_path.parent.glob("*.partial")), [])

    def test_discover_alternate_steam_library(self):
        steamapps = self.root / "steamapps"
        steamapps.mkdir()
        library = self.game.parents[2]
        escaped = str(library).replace("\\", "\\\\")
        (steamapps / "libraryfolders.vdf").write_text(f'"libraryfolders" {{ "0" {{ "path" "{escaped}" }} }}')
        registry = MagicMock()
        registry.QueryValueEx.return_value = (str(self.root), 1)
        with patch.dict(sys.modules, winreg=registry):
            self.assertEqual(maps.find_game(), self.game.resolve())
            (self.game / "cstrike_win64.exe").unlink()
            with self.assertRaisesRegex(ValueError, "Steam libraries"):
                maps.find_game()

    def test_camera_preserves_manifest_and_backs_it_up_only_once(self):
        camera = "svr_tricksurf_camera64.dll"
        (self.root / camera).write_bytes(b"test DLL")
        engine = self.game / "bin/x64"
        engine.mkdir(parents=True)
        manifest = engine / "sdkenginetools.txt"
        original = b'"enginetools"\r\n{\r\n    "library" "other.dll" // keep }\r\n}\r\n// }\r\n'
        manifest.write_bytes(original)
        maps.install_camera(self.game, self.root)
        maps.install_camera(self.game, self.root)
        self.assertEqual((engine / camera).read_bytes(), b"test DLL")
        self.assertEqual(manifest.read_bytes(), original.replace(b'\r\n}', b'\r\n    "library" "' + camera.encode() + b'"\r\n}'))
        self.assertEqual([p.read_bytes() for p in engine.glob("*.bak")], [original])

    def test_camera_check_and_removal_ignore_commented_entries(self):
        engine = self.game / "bin/x64"
        engine.mkdir(parents=True)
        manifest = engine / "sdkenginetools.txt"
        (self.root / maps.CAMERA).write_bytes(b"our DLL")
        camera = engine / maps.CAMERA
        camera.write_bytes(b"our DLL")
        content = (
            b'\xef\xbb\xbf"enginetools" {\n'
            b' // library svr_tricksurf_camera64.dll\n'
            b' "library" "other.dll"  // keep }\n'
            b'}\n'
        )
        manifest.write_bytes(content)
        self.assertFalse(maps.camera_status(self.game, self.root))
        entries = (
            b' Library SVR_TRICKSURF_CAMERA64.dll // keep this note\n'
            b' "library" // attached note\n "svr_tricksurf_camera64.dll"\n'
            b' library "svr_tricksurf_camera64.dll"\n'
        )
        registered = content[:-2] + entries + content[-2:]
        manifest.write_bytes(registered)
        self.assertTrue(maps.camera_status(self.game, self.root))
        maps.install_camera(self.game, self.root)
        self.assertEqual(manifest.read_bytes(), registered)
        maps.remove_camera(self.game, self.root)
        self.assertFalse(camera.exists())
        self.assertEqual(
            manifest.read_bytes(), content[:-2] + b'  // keep this note\n  // attached note\n \n}\n'
        )
        self.assertFalse(maps.camera_status(self.game, self.root))
        self.assertEqual(next(engine.glob("*.bak")).read_bytes(), registered)

    def test_cancel_remove_and_restore_camera(self):
        camera = "svr_tricksurf_camera64.dll"
        (self.root / camera).write_bytes(b"our DLL")
        engine = self.game / "bin/x64"
        engine.mkdir(parents=True)
        manifest = engine / "sdkenginetools.txt"
        original = b'"enginetools"\r\n{\r\n    "library" "other.dll"\r\n}\r\n'
        manifest.write_bytes(original)
        maps.install_camera(self.game, self.root, cancelled=lambda: True)
        self.assertEqual(list(engine.iterdir()), [manifest])
        maps.install_camera(self.game, self.root)
        registered = manifest.read_bytes()
        backup = next(engine.glob("*.bak"))
        self.assertNotEqual(registered, original)
        (engine / camera).write_bytes(b"another build")
        with self.assertRaisesRegex(ValueError, "differs"):
            maps.remove_camera(self.game, self.root)
        self.assertEqual(registered, manifest.read_bytes())
        self.assertEqual((engine / camera).read_bytes(), b"another build")
        (engine / camera).write_bytes(b"our DLL")
        maps.remove_camera(self.game, self.root)
        self.assertFalse((engine / camera).exists())
        self.assertEqual(manifest.read_bytes(), original)
        manifest.write_bytes(b"bad changes")
        maps.remove_camera(self.game, self.root, backup)
        self.assertEqual(manifest.read_bytes(), original)
        self.assertTrue(any(p.read_bytes() == b"bad changes" for p in engine.glob("*.bak")))
        with self.assertRaises(ValueError):
            maps.remove_camera(self.game, self.root, manifest)

    def test_preflight_and_stop_during_map_install(self):
        entry = next(iter(self.catalog.values()))
        entry["bz2_sha256"] = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        maps.check_install(self.game, self.stem, self.catalog, self.archives)
        checks = iter([False, True])
        maps.install_maps(self.game, [self.stem], self.catalog, self.archives, cancelled=lambda: next(checks))
        self.assertFalse(self.install_path.exists())
        self.assertEqual(list(self.install_path.parent.glob("*.partial")), [])
        self.archive.write_bytes(b"broken")
        with self.assertRaisesRegex(ValueError, "verification failed"):
            maps.check_install(self.game, self.stem, self.catalog, self.archives)

    def test_camera_leaves_unrecognized_manifest_intact(self):
        (self.root / "svr_tricksurf_camera64.dll").write_bytes(b"test DLL")
        engine = self.game / "bin/x64"
        engine.mkdir(parents=True)
        manifest = engine / "sdkenginetools.txt"
        manifest.write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            maps.install_camera(self.game, self.root)
        self.assertEqual(list(engine.iterdir()), [manifest])
        self.assertEqual(manifest.read_bytes(), b"unexpected")

    def test_renderer_receives_a_complete_playlist_after_installation(self):
        (self.root / "svr_launcher64.exe").touch()
        camera = "svr_tricksurf_camera64.dll"
        (self.root / camera).write_bytes(b"test DLL")
        engine = self.game / "bin/x64"
        engine.mkdir(parents=True)
        playlist = self.root / "list.txt"
        playlist.write_text(self.stem + "|one.replay\n" + self.stem + "|two.replay\n")
        movie = self.root / "finished.mp4"
        def launch(command, **options):
            self.assertTrue(options["check"])
            self.assertEqual((engine / camera).read_bytes(), b"test DLL")
            self.assertIn(camera.encode(), (engine / "sdkenginetools.txt").read_bytes())
            self.assertEqual(Path(command[0]).name, "svr_launcher64.exe")
            self.assertEqual(command[1:], ["cstrike_steam.ini", "--playlist", str(playlist), "--output", str(movie)])
            self.assertEqual(options["cwd"], self.root)
            movie.write_bytes(b"test output")
        with patch.object(maps, "ROOT", self.root), patch.object(maps, "install_maps") as install, \
                patch.object(maps.subprocess, "run", side_effect=launch) as commands:
            maps.render_job(self.game, movie, playlist, self.catalog)
        install.assert_called_once()
        self.assertEqual(commands.call_count, 1)
