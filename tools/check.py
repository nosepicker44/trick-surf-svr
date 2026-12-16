"""Run portable C++ and Python tests offline using the existing editor build."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(*command, env=None):
    print("+", *command, flush=True)
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def portable_tests(scratch):
    compiler = os.environ.get("CXX", "g++")
    for name, source, extra in (
        ("replays", "tests/tricksurf_test.cpp", ()),
        ("credits", "tests/tricksurf_credit_test.cpp", ("src/tricksurf/credit.cpp", "deps/json11/json11.cpp")),
    ):
        binary = scratch / (name + ("-test.exe" if os.name == "nt" else "-test"))
        run(compiler, "-std=c++17", source, "src/tricksurf/replay.cpp", *extra, "-lz", "-o", binary)
        run(binary, scratch / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", action="store_true", help="also run the offscreen Qt tests")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="tricksurf-check-") as tmp:
        portable_tests(Path(tmp))

    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    libs = ROOT / "build/editor-linux"
    if sys.platform == "linux" and libs.is_dir():
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(libs), env.get("PYTHONPATH"))))
    python = (sys.executable, "-B")
    run(*python, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "--failfast", env=env)
    if args.editor:
        for script in ("editor_ui.py", "editor_workflows.py", "editor_settings_ui.py", "editor_controllers.py", "editor_offline.py"):
            run(*python, "tests/" + script, env=env)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"Check failed with exit code {error.returncode}.")
    except OSError as error:
        sys.exit(str(error))
