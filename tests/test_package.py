"""Exercise all three release formats using tiny, offline build fixtures."""
import hashlib
import json
from pathlib import Path
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from tools import package
from tricksurf import assets


def write(path, data=b"fixture"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def guide(path, include_video):
    write(path, package.TUTORIAL.encode() if include_video else b"text-only")


class PackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "SVR test – Zoë"
        self.dist = self.root / "dist"
        self.build_inputs = [
            "svr.slnx", "release.cmd", "publish.cmd", "tools/build_shaders.cmd",
            "tools/build_editor.py", "tools/build_guide.py", "tools/check.py", "tools/package.py",
            "docs/GUIDE.md", "docs/RENDERING.md", "docs/guide.html.in",
            "src/editor/start.cpp", "src/editor/preview.cpp", "src/editor/scene.cpp",
        ]
        self.source = package.APP_FILES + self.build_inputs + [
            "README.md", "Edit-Replays", package.GUIDE, "src/example.cpp",
        ]
        for name in self.source:
            write(self.root / name)
        for name in package.RUNTIME_FILES:
            write(self.root / "bin" / name)
        write(self.root / "SOURCE_FILES.txt", "\n".join(self.source).encode())
        write(self.root / "editor-data/preferences.json")
        write(self.root / "tricksurf-downloads/personal.replay")
        write(self.root / "private.mp4")
        guide(self.root / package.GUIDE, False)
        self.movie = write(self.root / "tutorial.mp4", b"original tutorial")
        self.maps = self.root / "maps"
        self.bsp = write(self.maps / "test.bsp.bz2")
        self.cache = self.root / "editor-data/offline"
        folder = self.cache / "test"
        self.cached_bsp = write(folder / "test.bsp", b"map data")
        self.content = folder / "content.zip"
        with zipfile.ZipFile(self.content, "w") as z:
            z.writestr("materials/example.vmt", b"LightmappedGeneric {}")
        self.info = dict(stem="test", version=assets.VERSION, sha256=package.sha256(self.cached_bsp),
                         asset_id=package.sha256(self.content), files=1, external=0, missing=[],
                         optional_missing=["materials/optional.vtf"], extractor="BSPSource 1.4.8",
                         bytes=self.cached_bsp.stat().st_size + self.content.stat().st_size)
        self.manifest = write(folder / "manifest.json", json.dumps(self.info).encode())
        entry = dict(bsp="test", bz2_sha256=package.sha256(self.bsp), sha256=self.info["sha256"],
                     size=self.cached_bsp.stat().st_size, offline_manifest_sha256=package.sha256(self.manifest))
        write(self.maps / "catalog.json", json.dumps({"test": entry}).encode())
        self.enterContext(patch.dict(assets.STEMS, {"test": entry}, clear=True))
        write(folder / "unrelated.txt")
        write(self.cache / "other-map/content.zip")
        write(self.cache / "bspsrc-1.4.8-linux/bin/java")
        self.enterContext(patch.object(package, "ROOT", self.root))
        self.enterContext(patch.object(package, "TUTORIAL_SHA256", package.sha256(self.movie)))
        self.enterContext(patch.dict(sys.modules, {"tools.build_guide": SimpleNamespace(build_guide=guide)}))
        self.enterContext(patch.object(package, "windows_editor", return_value={
            "Edit-Replays.exe": write(self.root / "bin/Edit-Replays.exe"),
        }))
        self.enterContext(patch.object(package, "linux_editor", return_value={
            "Edit-Replays": self.root / "Edit-Replays",
        }))

    def build(self):
        with patch("builtins.print"):
            package.package(self.maps, linux=True, tutorial=self.movie)

    def test_empty_type_stubs_and_installation_markers_are_not_release_inputs(self):
        for name in ("numpy/core/_dtype.pyi", "numpy-2.5.5.dist-info/REQUESTED", "numpy/tests/test_scripts.py"):
            self.assertFalse(package.editor_runtime_file(name))
        for name in ("numpy/_core/__init__.py", "numpy/testing/__init__.py", "numpy.libs/external.dll"):
            self.assertTrue(package.editor_runtime_file(name))

    def test_apps_and_source_are_separate_and_repackable(self):
        self.build()
        with zipfile.ZipFile(self.dist / package.ARCHIVE) as win, tarfile.open(self.dist / package.LINUX_ARCHIVE) as linux:
            shared = set(package.RUNTIME_FILES + package.APP_FILES)
            shared.update([package.GUIDE, package.TUTORIAL, "docs/RENDERING.md", "maps/test.bsp.bz2"])
            shared.update("editor-data/offline/test/" + filename
                          for filename in ("test.bsp", "manifest.json", "content.zip"))
            self.assertEqual(sorted(win.namelist()), sorted(shared | {"Edit-Replays.exe"}))
            self.assertEqual(sorted(linux.getnames()), sorted("TrickSurf/" + s for s in shared | {"Edit-Replays"}))
            self.assertEqual(linux.getmember("TrickSurf/Edit-Replays").mode, 0o755)
            self.assertEqual(win.read(package.GUIDE), package.TUTORIAL.encode())
            self.assertIn(b"../START-HERE.html#advanced", win.read("docs/RENDERING.md"))
            for name in shared:
                self.assertEqual(linux.extractfile("TrickSurf/" + name).read(), win.read(name))
            self.assertEqual(win.read(package.TUTORIAL), self.movie.read_bytes())
            for path in (self.cached_bsp, self.manifest, self.content):
                self.assertEqual(win.read(path.relative_to(self.root).as_posix()), path.read_bytes())

        with zipfile.ZipFile(self.dist / package.SOURCE_ARCHIVE) as source:
            names = set(self.source) | {"SOURCE_FILES.txt"}
            self.assertEqual(sorted(source.namelist()), sorted("source/" + s for s in names))
            self.assertEqual(source.read("source/" + package.GUIDE), b"text-only")
            source.extractall(self.root / "export")
            with patch.object(package, "ROOT", self.root / "export/source"):
                repack = package.source_inputs(self.root / "export")
                self.assertEqual(sorted(source.namelist()), sorted(repack))
                for name, path in repack.items():
                    self.assertEqual(source.read(name), path.read_bytes())
        for name in (package.SOURCE_ARCHIVE, package.ARCHIVE, package.LINUX_ARCHIVE):
            digest = hashlib.sha256((self.dist / name).read_bytes()).hexdigest()
            self.assertEqual((self.dist / (name + ".sha256")).read_text(), f"{digest}  {name}\n")

    def test_bad_inputs_leave_previous_release_intact(self):
        old = write(self.dist / package.ARCHIVE, b"previous release")
        self.movie.unlink()
        with self.assertRaisesRegex(SystemExit, "Missing tutorial"):
            self.build()
        write(self.movie, b"other cut")
        with self.assertRaisesRegex(SystemExit, "Tutorial checksum"):
            self.build()
        write(self.movie, b"original tutorial")
        write(self.root / package.GUIDE, b"outdated")
        with self.assertRaisesRegex(SystemExit, "guide is stale"):
            self.build()
        write(self.bsp, b"corrupt map")
        with self.assertRaisesRegex(SystemExit, "Map checksum"):
            self.build()
        self.assertEqual(list(self.dist.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b"previous release")

    def test_cache_validation_preserves_previous_release(self):
        old = write(self.dist / package.ARCHIVE, b"previous release")
        for path in (self.cached_bsp, self.content, self.manifest):
            original = path.read_bytes()
            with self.subTest(name=path.name):
                path.unlink()
                with self.assertRaisesRegex(SystemExit, "offline cache.*test"):
                    self.build()
                path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                with self.assertRaisesRegex(SystemExit, "offline cache.*test"):
                    self.build()
                path.write_bytes(original)
        for change in ({"missing": ["missing.vmt"]}, {"local_path": "/home/private"}):
            self.manifest.write_text(json.dumps(self.info | change), encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "offline cache.*test"):
                self.build()
        self.assertEqual(old.read_bytes(), b"previous release")
        self.assertEqual(list(self.dist.iterdir()), [old])

    def test_alternate_cache_root_has_the_same_portable_paths(self):
        alternate = self.root / "other app" / "editor-data" / "offline"
        alternate.parent.mkdir(parents=True)
        self.cache.rename(alternate)
        with patch("builtins.print"):
            package.package(self.maps, tutorial=self.movie, cache_dir=alternate)
        with zipfile.ZipFile(self.dist / package.ARCHIVE) as win:
            self.assertEqual(win.read("editor-data/offline/test/test.bsp"), b"map data")
            self.assertNotIn("editor-data/preferences.json", win.namelist())

    def test_publish_failure_restores_old_archive_and_checksum(self):
        archive = write(self.dist / "release.zip", b"old")
        checksum = write(self.dist / "release.zip.sha256", b"old checksum")
        staged = write(self.root / "new" / archive.name, b"new")
        with self.assertRaises(FileNotFoundError):
            package.publish([staged, staged.with_name(checksum.name)], self.dist)
        self.assertEqual(archive.read_bytes(), b"old")
        self.assertEqual(checksum.read_bytes(), b"old checksum")

    def test_exported_tree_can_have_an_empty_git_directory(self):
        (self.root / ".git").mkdir()
        with patch.object(package.subprocess, "check_output") as git:
            self.build()
            git.assert_not_called()

    def test_git_inventory_wins_over_stale_export_in_a_checkout_or_worktree(self):
        write(self.root / "SOURCE_FILES.txt", b"deleted-file.txt")
        paths = b"\0".join(name.encode() for name in self.source) + b"\0"
        for marker in (".git", ".git/HEAD"):
            with self.subTest(marker=marker):
                entry = write(self.root / marker)
                with patch.object(package.subprocess, "check_output", return_value=paths) as git:
                    self.build()
                    git.assert_called_once_with(["git", "ls-files", "-z"], cwd=self.root)
                entry.unlink()

    def test_incomplete_inventory_cannot_silently_ship_an_incomplete_source_tree(self):
        for missing in self.build_inputs:
            with self.subTest(missing=missing):
                names = [name for name in self.source if name != missing]
                write(self.root / "SOURCE_FILES.txt", "\n".join(names).encode())
                with self.assertRaisesRegex(ValueError, missing):
                    self.build()

    def test_exported_inventory_rejects_private_or_escaping_paths(self):
        self.dist.mkdir()
        for name in (
            "../outside", "docs/../README.md", "private.mp4", "editor-data/preferences.json",
            "TrickSurf-downloads/local.replay", "editor-runtime/python314.zip", "bin/svr_preview64.dll",
            "release-assets/old.zip", "bin/data/shaders/downsample", "bin/data/svr_log.txt",
            "maps/test.bsp.bz2", "build/bench.py", ".ruff_cache/data", "tricksurf/__pycache__/test.pyc",
            "editor-data/projects.sqlite", "api.sqlite3", "libQt6Core.so.6",
        ):
            with self.subTest(name=name):
                if ".." not in name:
                    write(self.root / name)
                write(self.root / "SOURCE_FILES.txt", "\n".join([*self.source, name]).encode())
                with self.assertRaises(ValueError):
                    package.source_inputs(self.dist)
