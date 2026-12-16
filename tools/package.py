"""Package the Windows app, source and optional Linux app into dist/."""
import argparse
import csv
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from tricksurf import assets

ARCHIVE = "SourceDemoRender-TrickSurf-win64.zip"
LINUX_ARCHIVE = "SourceDemoRender-TrickSurf-linux-x64.tar.gz"
SOURCE_ARCHIVE = "SourceDemoRender-TrickSurf-source.zip"
TUTORIAL = "docs/TrickSurf-SVR-Tutorial.mp4"
DEFAULT_TUTORIAL = ROOT / "release-assets" / Path(TUTORIAL).name
# The chapter markers in the guide correspond to this specific cut.
TUTORIAL_SHA256 = "bf06b34c866636e7a49379d64c704181c041e736a57887389007a2d5047fa648"
GUIDE = "START-HERE.html"

# Only catalogued maps, verified scene caches, public source and listed runtime files belong in releases.
RUNTIME_FILES = """
svr_launcher64.exe
svr_shared64.dll
svr_standalone64.dll
svr_game64.dll
svr_encoder.exe
svr_tricksurf_camera64.dll
avcodec-62.dll
avformat-62.dll
avutil-60.dll
swresample-6.dll
data/cfg/svr_movie_start.cfg
data/cfg/svr_movie_end.cfg
data/games/cstrike_steam.ini
data/games/csgo_steam.ini
data/games/tf2_steam.ini
data/input/arrow.png
data/profiles/default.ini
data/profiles/tricksurf.ini
data/shaders/convert_nv12
data/shaders/convert_yuv422
data/shaders/convert_yuv444
data/shaders/downsample
data/shaders/mosample
""".split()

def example_recordings():
    """Allow precisely one replay and its credit file for every bundled map."""
    catalog = json.loads((ROOT / "maps/catalog.json").read_text(encoding="utf-8"))
    for name in catalog:
        if not re.fullmatch(r"tsurf_[a-z0-9_-]+", name):
            raise ValueError(f"Invalid example map name: {name}")
        folder = "examples/replays/" + name.removeprefix("tsurf_")
        yield folder + "/run.replay"
        yield folder + "/record.json"


# Both apps share these sources and assets. Keep this explicit so local files stay local.
APP_FILES = [
    "Install-TrickSurfCamera.ps1", "download_replays.py", "replay_editor.py",
    "tricksurf/assets.py", "tricksurf/decals.py", "tricksurf/mesh.py", "tricksurf/props.py", "tricksurf/surfaces.py",
    "tricksurf/ui/gl_scene.py", "tricksurf/ui/offline.py",
    "tricksurf/__init__.py", "tricksurf/config.py", "tricksurf/core.py", "tricksurf/downloads.py",
    "tricksurf/engine.py", "tricksurf/jobs.py", "tricksurf/maps.py", "tricksurf/project.py",
    "tricksurf/scene.py", "tricksurf/storage.py", "tricksurf/themes.py",
    "tricksurf/ui/__init__.py", "tricksurf/ui/app.py", "tricksurf/ui/config_files.py",
    "tricksurf/ui/creative.py", "tricksurf/ui/library.py", "tricksurf/ui/pages.py",
    "tricksurf/ui/playlist.py", "tricksurf/ui/playlist_view.py", "tricksurf/ui/production.py", "tricksurf/ui/session.py",
    "tricksurf/ui/settings.py", "tricksurf/ui/setup.py", "tricksurf/ui/style.qss",
    "tricksurf/ui/widgets.py", "tricksurf/ui/workspace.py",
    "maps/catalog.json", "docs/MAPS.md",
    "docs/TrickSurf-SVR-Tutorial.en.vtt", "docs/images/tutorial.jpg", "docs/images/trim.png",
    "docs/images/output.png", "docs/images/camera.png", "docs/images/batch.png",
    "docs/images/concrete.png", "docs/images/curves.png", "docs/images/editor.png",
    "docs/images/home.png", "docs/images/hud.png", "docs/images/review.png",
    "docs/images/settings.png", "docs/images/shimmer.jpg", "docs/images/themes.jpg",
    "examples/playlist.txt", "examples/custom.txt", "examples/trick-links.txt",
    "examples/first-edit.svrproject", "examples/double-run.svrproject",
    *example_recordings(),
    "examples/arrows-444.ini", "examples/editing-dnxhr.ini",
    "licenses/SourceUtils.txt", "licenses/srctools.txt",
    "THIRD_PARTY.md", "licenses/editor-zlib.txt", "licenses/LGPL-3.0-only.txt", "licenses/GPL-3.0-only.txt",
    "licenses/FFmpeg-build.txt", "licenses/FFmpeg.txt", "licenses/MinHook.txt",
    "licenses/json11.txt", "licenses/stb.txt", "licenses/zlib.txt",
]
INVENTORY = "SOURCE_FILES.txt"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_input(base, name):
    path = base / name
    if (any(part in ("", ".", "..") for part in name.split("/")) or "\\" in name or ":" in name
            or not path.resolve().is_relative_to(base) or not path.is_file()):
        raise ValueError(f"Invalid or missing release input: {name}")
    return path


def offline_inputs(cache_dir, entry):
    """Allow only a catalogued scene, never the surrounding editor state or tools."""
    stem = entry["bsp"]
    try:
        files = {}
        for filename in (stem + ".bsp", "manifest.json", "content.zip"):
            path = safe_input(cache_dir, f"{stem}/{filename}")
            if path.is_symlink():
                raise ValueError(f"Unexpected link: {path}")
            files[f"editor-data/offline/{stem}/{filename}"] = path

        info = assets.verify(stem, root=cache_dir)
        if info["missing"]:
            raise ValueError(f"{len(info['missing'])} required assets missing")
        # Pin the reviewed manifest as well as its content.zip digest. A locally
        # rebuilt cache may include other game assets or machine-specific data.
        manifest = (cache_dir / stem / "manifest.json").read_text(encoding="utf-8")
        if hashlib.sha256(manifest.encode("utf-8")).hexdigest() != entry.get("offline_manifest_sha256"):
            raise ValueError("manifest differs from the release catalog")
    except (OSError, ValueError, TypeError, zipfile.BadZipFile) as exc:
        raise SystemExit(
            f"Invalid offline cache for {stem}: {exc}. "
            "Run tools/prepare_assets.py verify or supply a matching --cache-dir."
        ) from exc
    return files


def source_names():
    """Read one authoritative inventory, including linked worktrees and unpacked releases."""
    git = ROOT / ".git"
    if git.is_file() or (git / "HEAD").is_file():
        result = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        names = {p.decode("utf-8") for p in result.split(b"\0") if p}
    else:
        names = set((ROOT / INVENTORY).read_text(encoding="utf-8").splitlines())
    # A local script can build successfully even when it is missing from the export.
    required = {
        *APP_FILES, GUIDE, "README.md", "Edit-Replays", "svr.slnx", "release.cmd", "publish.cmd",
        "tools/build_shaders.cmd", "tools/build_editor.py", "tools/build_guide.py",
        "tools/check.py", "tools/package.py", "docs/GUIDE.md", "docs/RENDERING.md", "docs/guide.html.in",
        "src/editor/start.cpp", "src/editor/preview.cpp", "src/editor/scene.cpp",
    }
    missing = required - names
    if missing:
        raise ValueError("Missing from source inventory: " + ", ".join(sorted(missing)))
    return sorted(names)


def private_or_generated(name):
    # Root-only rules preserve the source projects in deps/minhook/build/.
    path = name.casefold()
    return (
        path.startswith((
            ".git/", "build/", "dist/", "editor-data/", "editor-runtime/", "release-assets/",
            "tricksurf-downloads/", "bin/data/movies/", "bin/data/shaders/", "bin/movies/",
        ))
        or any(part in {"__pycache__", ".ruff_cache", ".pytest_cache", ".venv"} for part in path.split("/"))
        or ".so." in path.rsplit("/", 1)[-1]
        or path.endswith((
            ".mp4", ".mov", ".wav", ".bsp", ".bsp.bz2", ".pyc", ".bak", ".dll", ".exe",
            ".pyd", ".so", ".pdb", ".obj", ".log", ".sqlite", ".sqlite3", ".zip", ".tar.gz", ".sha256",
            "/svr_movie_start_user.cfg", "/svr_movie_end_user.cfg",
        ))
        or path in {
            INVENTORY.casefold(), "bin/data/svr_log.txt", "bin/data/encoder_log.txt",
            "bin/data/studio_log.txt", "bin/data/studio_settings.bin", "bin/data/profiles/dev.ini",
            "bin/live_edit.ini",
        }
    )


def source_inputs(staging):
    names = source_names()
    files = {}
    for name in names:
        if private_or_generated(name):
            raise ValueError(f"Unexpected private or generated file in source inventory: {name}")
        files["source/" + name] = safe_input(ROOT, name)
    listed = staging / INVENTORY
    listed.write_bytes(("\n".join(names) + "\n").encode("utf-8"))
    files["source/" + INVENTORY] = listed
    return files


def guide_inputs(staging, tutorial):
    if not tutorial.is_file():
        raise SystemExit(f"Missing tutorial: {tutorial}. Supply the tutorial MP4 with --tutorial.")
    if sha256(tutorial) != TUTORIAL_SHA256:
        raise SystemExit(f"Tutorial checksum mismatch: {tutorial}. Supply the original tutorial with --tutorial.")
    if __package__:
        from .build_guide import build_guide
    else:
        from build_guide import build_guide

    # Compare text so Git's Windows newline conversion does not invalidate a fresh guide.
    guide = staging / GUIDE
    build_guide(guide, include_video=False)
    if guide.read_text(encoding="utf-8") != (ROOT / GUIDE).read_text(encoding="utf-8"):
        raise SystemExit("Source guide is stale. Run python3 tools/build_guide.py before packaging.")
    build_guide(guide, include_video=True)
    # Keep the path advertised by the native launcher's --help.
    pointer = staging / "RENDERING.md"
    pointer.write_text(
        "# Rendering\n\nOpen START-HERE.html in the application folder and select "
        "[Advanced](../START-HERE.html#advanced) for playlists and command-line rendering.\n",
        encoding="utf-8",
    )
    return {GUIDE: guide, TUTORIAL: tutorial, "docs/RENDERING.md": pointer}


def verify_member(name, stream, path):
    # Read every member back. This also checks ZIP CRCs and catches changes during staging.
    with stream:
        expected = TUTORIAL_SHA256 if name == TUTORIAL else sha256(path)
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError(f"Archive integrity check failed for {name}")


def write_archive(archive, inputs):
    with zipfile.ZipFile(archive, "w") as output:
        for name, path in sorted(inputs.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith("/Edit-Replays") else 0o100644) << 16
            info.compress_type = zipfile.ZIP_STORED if name.endswith((".bz2", ".mp4")) else zipfile.ZIP_DEFLATED
            with path.open("rb") as src, output.open(info, "w") as dest:
                shutil.copyfileobj(src, dest, length=1024 * 1024)
    with zipfile.ZipFile(archive) as packaged:
        if packaged.namelist() != sorted(inputs):
            raise ValueError(f"Unexpected ZIP contents: {archive}")
        for name, path in inputs.items():
            verify_member(name, packaged.open(name), path)
    return with_checksum(archive)


def with_checksum(archive):
    checksum = archive.with_name(archive.name + ".sha256")
    checksum.write_bytes(f"{sha256(archive)}  {archive.name}\n".encode("ascii"))
    return archive, checksum


def editor_runtime_file(name):
    """Exclude pip markers, type stubs and NumPy test data from application runtimes."""
    return not (name.endswith((".pyi", ".pyc", "/direct_url.json", "/REQUESTED"))
                or "__pycache__" in name or (name.startswith("numpy/") and "/tests/" in name))


def windows_editor():
    manifest = ROOT / "build/editor-files.txt"
    if not manifest.is_file():
        raise ValueError("Build the editor first with tools/build_editor.py")
    files = {name: ROOT / "bin" / name for name in ("Edit-Replays.exe", "svr_preview64.dll")}
    for name in manifest.read_text(encoding="utf-8").splitlines():
        if editor_runtime_file(name):
            files["editor-runtime/" + name] = safe_input(ROOT / "build/editor", name)
    if "editor-runtime/pythonw.exe" not in files or "editor-runtime/PySide6/QtWidgets.pyd" not in files:
        raise ValueError("Incomplete Windows editor runtime")
    if not any(name.startswith("editor-runtime/av/_core.") for name in files):
        raise ValueError("Missing Windows PyAV decoder")
    return files


def linux_editor():
    # Include only the desktop Qt modules and platform libraries used by the editor.
    files = {"Edit-Replays": ROOT / "Edit-Replays", "build/libsvr_preview.so": ROOT / "build/libsvr_preview.so"}
    libs = ROOT / "build/editor-linux"
    patterns = [
        "shiboken6/*.py", "shiboken6/*.so*", "PySide6/*.py", "PySide6/libpyside6.abi3.so.*",
        "PySide6/Qt/plugins/xcbglintegrations/libqxcb-*-integration.so",
        "PySide6/Qt/plugins/platforms/libqxcb.so", "PySide6/Qt/plugins/platforms/libqoffscreen.so",
        "PySide6/Qt/lib/libicu*.so.*", "PySide6/Qt/lib/libQt6XcbQpa.so.6", "PySide6/Qt/lib/libQt6DBus.so.6",
    ]
    for module in ("Core", "Gui", "Widgets", "OpenGL"):
        patterns.extend((f"PySide6/Qt{module}.abi3.so", f"PySide6/Qt/lib/libQt6{module}.so.6"))
    for pattern in patterns:
        found = sorted(libs.glob(pattern))
        if not found:
            raise ValueError(f"Missing Linux editor input {pattern}")
        for path in found:
            files["build/editor-linux/" + path.relative_to(libs).as_posix()] = path
    # Keep the scene decoder dependencies tied to their installed wheel inventories.
    for wheel, packages in [
        ("numpy-2.5.5", ("numpy/", "numpy.libs/")),
        ("srctools-2.7.0", ("srctools/",)),
        ("attrs-26.1.0", ("attr/", "attrs/")),
        ("typing_extensions-4.16.0", ("typing_extensions.py",)),
        ("useful_types-0.2.1", ("useful_types/",)),
    ]:
        metadata = wheel + ".dist-info/"
        with (libs / metadata / "RECORD").open(encoding="utf-8") as manifest:
            for name, *_ in csv.reader(manifest):
                if name.startswith((*packages, metadata)) and editor_runtime_file(name):
                    files["build/editor-linux/" + name] = safe_input(libs, name)
    # Take PyAV's own wheel inventory, excluding site-local caches and entry scripts.
    with (libs / "av-16.1.0.dist-info/RECORD").open(encoding="utf-8") as manifest:
        for name, *_ in csv.reader(manifest):
            if (name.startswith(("av/", "av.libs/", "av-16.1.0.dist-info/")) and "__pycache__" not in name
                    and not name.endswith((".pyc", "/direct_url.json"))):
                files["build/editor-linux/" + name] = safe_input(libs, name)
    if not any(name.startswith("build/editor-linux/av/_core.") and name.endswith(".so") for name in files):
        raise ValueError("Missing Linux PyAV decoder")
    return files


def write_linux_archive(archive, files):
    with gzip.GzipFile(archive, "wb", compresslevel=1, mtime=0) as gz, tarfile.open(fileobj=gz, mode="w") as tar:
        for name, path in sorted(files.items()):
            info = tarfile.TarInfo("TrickSurf/" + name)
            info.mode = 0o755 if name == "Edit-Replays" else 0o644
            info.size = path.stat().st_size
            with path.open("rb") as f:
                tar.addfile(info, f)
    with gzip.open(archive, "rb") as gz, tarfile.open(fileobj=gz, mode="r|") as tar:
        for member, name in zip(tar, sorted(files), strict=True):
            if not member.isfile() or member.name != "TrickSurf/" + name:
                raise ValueError(f"Unexpected Linux archive member: {member.name}")
            if name == "Edit-Replays" and member.mode != 0o755:
                raise ValueError("Linux launcher is missing its executable bit")
            verify_member(name, tar.extractfile(member), files[name])
        gz.read()  # Verify the gzip end-of-stream CRC after tar's end marker.
    return with_checksum(archive)


def publish(artifacts, dist):
    # Keep older releases recoverable if a later destination is locked or unwritable.
    previous = Path(tempfile.mkdtemp(prefix=".previous-", dir=dist))
    replaced = []
    try:
        for artifact in artifacts:
            target = dist / artifact.name
            backup = previous / artifact.name
            if target.is_file():
                target.replace(backup)
            replaced.append((target, backup, artifact))
            artifact.replace(target)
    except BaseException:
        for target, backup, artifact in reversed(replaced):
            if backup.exists():
                backup.replace(target)
            elif not artifact.exists():
                target.replace(artifact)
        previous.rmdir()
        raise
    shutil.rmtree(previous)
    for artifact in artifacts:
        print(dist / artifact.name)


def package(maps_dir, linux=False, tutorial=DEFAULT_TUTORIAL, cache_dir=None):
    inputs = {name: ROOT / "bin" / name for name in RUNTIME_FILES}
    inputs.update({name: ROOT / name for name in APP_FILES})
    editor = windows_editor()
    native = linux_editor() if linux else {}
    # PyAV ships empty package markers. An empty binary or launcher is a build failure.
    missing = [str(p.relative_to(ROOT)) for p in (inputs | editor | native).values()
               if not p.is_file() or (not p.stat().st_size and p.name not in {"__init__.py", "__init__.pxd", "py.typed"})]
    if missing:
        raise SystemExit("Missing release inputs (build or restore these files first):\n" + "\n".join(missing))
    catalog = json.loads((ROOT / "maps/catalog.json").read_text(encoding="utf-8"))
    cache_dir = (cache_dir or ROOT / "editor-data/offline").resolve()
    for entry in catalog.values():
        name = entry["bsp"] + ".bsp.bz2"
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", entry["bsp"]) or "maps/" + name in inputs:
            raise ValueError(f"Invalid or duplicate catalogued map: {name}")
        path = maps_dir / name
        if not path.is_file():
            raise SystemExit(f"Missing release map: {path}. Supply its directory with --maps-dir.")
        if sha256(path) != entry["bz2_sha256"]:
            raise SystemExit(f"Map checksum mismatch: {path}")
        inputs["maps/" + name] = path
        inputs.update(offline_inputs(cache_dir, entry))

    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as temp:
        staging = Path(temp)
        source = source_inputs(staging)
        inputs.update(guide_inputs(staging, tutorial))
        artifacts = (*write_archive(staging / SOURCE_ARCHIVE, source),
                     *write_archive(staging / ARCHIVE, inputs | editor))
        if linux:
            artifacts += write_linux_archive(staging / LINUX_ARCHIVE, inputs | native)
        publish(artifacts, dist)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps-dir", type=Path, default=ROOT / "maps", help="directory containing the catalogued .bsp.bz2 inputs")
    parser.add_argument("--cache-dir", type=Path, help="verified per-map cache directory (default: editor-data/offline)")
    parser.add_argument("--tutorial", type=Path, default=DEFAULT_TUTORIAL,
                        help="chaptered TrickSurf-SVR-Tutorial.mp4 (defaults to release-assets/)")
    parser.add_argument("--linux", action="store_true", help="also package the Linux viewer and Proton runtime files")
    args = parser.parse_args()
    package(args.maps_dir, args.linux, args.tutorial, args.cache_dir)
