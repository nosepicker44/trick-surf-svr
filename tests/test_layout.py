"""Check the real Python app manifest without a game, Qt or a built release."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from tools import package


class LayoutTests(unittest.TestCase):
    def test_manifest_covers_the_editor_package(self):
        modules = {
            path.relative_to(package.ROOT).as_posix()
            for path in (package.ROOT / "tricksurf").rglob("*.py")
        }
        self.assertIn("tricksurf/__init__.py", modules)
        self.assertIn("tricksurf/ui/__init__.py", modules)
        expected = modules | {"replay_editor.py", "download_replays.py"}
        self.assertEqual(expected, {name for name in package.APP_FILES if name.endswith(".py")})
        self.assertIn("tricksurf/ui/style.qss", package.APP_FILES)
        self.assertTrue((package.ROOT / "tricksurf/ui/style.qss").is_file())

    def test_headless_app_from_an_unrelated_directory(self):
        with tempfile.TemporaryDirectory() as work:
            app = Path(work).resolve() / "TrickSurf – Zoë"
            for name in package.APP_FILES:
                if name.endswith(".py") or name == "maps/catalog.json":
                    target = app / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(package.ROOT / name, target)
            (app / "svr_launcher64.exe").touch()  # Select the portable runtime layout.

            def isolated(code):
                # -I removes the script directory. Add the app as the embedded runtime does.
                bootstrap = textwrap.dedent("""
                    import sys
                    from pathlib import Path
                    app = Path(sys.argv[1])
                    sys.path.insert(0, str(app))
                """)
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-c", bootstrap + textwrap.dedent(code), app],
                    cwd=work, capture_output=True, timeout=20,
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
                return result.stdout

            isolated("""
                from tricksurf import core, engine, jobs, scene, project, config, downloads, maps
                assert core.ROOT == app, core.ROOT
                assert core.RUNTIME == app, core.RUNTIME
                assert core.CATALOG and core.CATALOG == maps.read_catalog()
                assert "PySide6" not in sys.modules
            """)
            help_text = isolated("""
                import runpy
                sys.argv = [str(app / "download_replays.py"), "--help"]
                runpy.run_path(sys.argv[0], run_name="__main__")
            """)
            self.assertIn(b"--render", help_text)
