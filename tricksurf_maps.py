"""Resolve and install the CS:S map builds used by the TrickSurf release."""
import bz2
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAPS = ROOT / "maps"
CAMERA = "svr_tricksurf_camera64.dll"


def read_catalog():
    return json.loads((MAPS / "catalog.json").read_text(encoding="utf-8"))


def steam_root():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        return Path(winreg.QueryValueEx(key, "SteamPath")[0])


def find_game(executable='common/Counter-Strike Source/cstrike_win64.exe'):
    steam = steam_root()
    vdf = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
    # Match the launcher's search order, including libraries on other drives.
    for library in re.findall(r'"path"\s*"([^"]+)"', vdf, re.I):
        path = Path(library.replace("\\\\", "\\")) / "steamapps" / executable
        if path.is_file() and (path.parent / "cstrike").is_dir():
            return path.parent.resolve()
    raise ValueError("Could not find 64-bit CS:S in your Steam libraries. Install and launch App 240 once.")


def file_matches(path, entry):
    if not path.is_file() or path.stat().st_size != entry["size"]:
        return False
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == entry["sha256"]


def check_install(game, stem, catalog, archives=MAPS):
    """Read-only map check shared by planning and installation."""
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,127}", stem):
        raise ValueError(f"Invalid BSP name in playlist: {stem!r}")
    name = stem + '.bsp'
    root = game / 'cstrike'
    paths = [root / 'maps' / name, *(root / 'custom').glob('*/maps/' + name)]
    found = [p for p in paths if p.is_file()]
    entry = next((e for e in catalog.values() if e['bsp'] == stem), None)
    if entry is None:
        if not found:
            raise ValueError(f'Missing map {name}. Install it under cstrike/maps or custom.')
        return
    target = root / 'custom/svr_tricksurf/maps' / name
    for path in found:
        if path != target and not file_matches(path, entry):
            raise ValueError(f'{path} contains a different build of {name}.')
    if found and (not target.exists() or file_matches(target, entry)):
        return
    archive = archives / (name + '.bz2')
    if not archive.is_file():
        raise ValueError(f'Missing map archive for {name}.')
    if entry.get('bz2_sha256'):
        with archive.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != entry['bz2_sha256']:
                raise ValueError(f'Map verification failed for {archive.name}.')


def install_maps(game, stems, catalog, archives=MAPS, cancelled=lambda: False):
    by_bsp = {entry["bsp"]: entry for entry in catalog.values()}
    cstrike = game / "cstrike"
    managed = cstrike / "custom/svr_tricksurf/maps"
    for stem in dict.fromkeys(stems):
        if cancelled():
            return
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,127}", stem):
            raise ValueError(f"Invalid BSP name in playlist: {stem!r}")
        name = stem + ".bsp"
        existing = [cstrike / "maps" / name, *(cstrike / "custom").glob("*/maps/" + name)]
        entry = by_bsp.get(stem)
        if entry is None:
            if not any(path.is_file() for path in existing):
                raise ValueError(f"{name} is outside the map pack. Install it in cstrike/maps or a custom maps folder.")
            continue
        target = managed / name
        foreign = [path for path in existing if path != target and path.is_file()]
        for path in foreign:
            if not file_matches(path, entry):
                raise ValueError(f"{path} contains a different build of {name}. Resolve the duplicate before rendering.")
        if file_matches(target, entry) or (foreign and not target.exists()):
            print(f"Using installed {name}.", flush=True)
            continue
        archive = archives / (name + ".bz2")
        if not archive.is_file():
            raise ValueError(f"Missing {archive}. Extract the complete TrickSurf app release, including the maps folder.")
        managed.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(dir=managed, prefix=".svr-", suffix=".partial", delete=False)
        staging = Path(tmp.name)
        try:
            with tmp, bz2.open(archive, "rb") as src:
                while chunk := src.read(1024 * 1024):
                    if cancelled():
                        return
                    tmp.write(chunk)
            if not file_matches(staging, entry):
                raise ValueError(f"Map verification failed for {archive.name}.")
            if cancelled():
                return
            staging.replace(target)
        finally:
            staging.unlink(missing_ok=True)
        print(f"Installed {name}.", flush=True)


def replace_bytes(target, content):
    tmp = tempfile.NamedTemporaryFile(dir=target.parent, suffix=".partial", delete=False)
    staging = Path(tmp.name)
    try:
        with tmp:
            tmp.write(content)
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)


def camera_registration(text):
    """Return the insertion point and removable spans in the EngineTools section.

    Keep unrelated libraries, including comments containing a DLL name or
    braces, byte-for-byte. Recognize the same entries on check, install and
    removal, including inline and unquoted forms accepted by the SDK.
    """
    section = re.search(
        rb'(?im)^(?:\xef\xbb\xbf)?[ \t]*"?enginetools"?\s*\{'
        rb'(?P<body>(?:"(?:\\.|[^"\\])*"|//[^\r\n]*|[^"/{}]|/(?!/))*)\}',
        text,
    )
    if not section:
        raise ValueError("Unrecognized camera manifest. Check bin/x64/sdkenginetools.txt.")
    tokens = [
        m
        for m in re.finditer(rb'//[^\r\n]*|"(?:\\.|[^"\\])*"|(?:[^\s"/]|/(?!/))+', section["body"])
        if not m[0].startswith(b"//")
    ]
    if len(tokens) % 2:
        raise ValueError("Incomplete EngineTools entry in sdkenginetools.txt.")
    base = section.start("body")
    spans = []
    for key, value in zip(tokens[::2], tokens[1::2]):
        if key[0].strip(b'"').lower() != b'library' or value[0].strip(b'"').lower() != CAMERA.encode():
            continue
        left, right = base + key.start(), base + value.end()
        if text[base + key.end() : base + value.start()].strip():
            # Preserve comments between the two tokens.
            spans.extend([(left, base + key.end()), (base + value.start(), right)])
            continue
        start = text.rfind(b'\n', 0, left) + 1
        end = text.find(b'\n', right)
        end = len(text) if end < 0 else end + 1
        if not text[start:left].strip() and not text[right:end].strip():
            left, right = start, end
        spans.append((left, right))
    return section.end("body"), spans


def camera_status(game, runtime):
    """Inspect the manifest before any map installation or camera writes."""
    target = game / "bin/x64" / CAMERA
    manifest = target.with_name("sdkenginetools.txt")
    if not target.parent.is_dir():
        raise ValueError("Missing CS:S bin/x64 directory.")
    entries = camera_registration(manifest.read_bytes())[1] if manifest.exists() else []
    if entries and target.exists() and target.read_bytes() == (runtime / CAMERA).read_bytes():
        return True
    if not os.access(target.parent, os.W_OK):
        raise ValueError(f"Cannot install the replay camera in {target.parent}.")
    return False


def install_camera(game, runtime, cancelled=lambda: False):
    library = (runtime / CAMERA).read_bytes()
    target = game / "bin/x64" / CAMERA
    manifest = target.with_name("sdkenginetools.txt")
    existing = manifest.read_bytes() if manifest.exists() else None
    original = existing if existing is not None else b'"enginetools"\r\n{\r\n}\r\n'
    end, registered = camera_registration(original)
    if not registered:
        newline = b"\r\n" if b"\r\n" in original else b"\n"
        prefix = original[:end]
        if not prefix.endswith((b"\n", b"\r")):
            prefix += newline
        updated = prefix + b'    "library" "' + CAMERA.encode("ascii") + b'"' + newline + original[end:]
    if cancelled():
        return
    if target.is_file() and target.read_bytes() != library:
        with tempfile.NamedTemporaryFile(
            dir=target.parent, prefix=CAMERA + '.svr-', suffix='.bak', delete=False
        ) as backup:
            backup.write(target.read_bytes())
    if not target.is_file() or target.read_bytes() != library:
        if cancelled():
            return
        replace_bytes(target, library)
    if not registered:
        if existing is not None:
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=manifest.name + ".svr-", suffix=".bak", delete=False) as backup:
                backup.write(existing)
        if cancelled():
            return
        replace_bytes(manifest, updated)
    print(f"Camera ready in {target.parent}.", flush=True)


def remove_camera(game, runtime, restore=None):
    """Remove only the registered SVR tool. Explicit restore retains a fresh backup."""
    target = game / "bin/x64" / CAMERA
    manifest = target.with_name("sdkenginetools.txt")
    existing = manifest.read_bytes() if manifest.exists() else b""
    if restore:
        if restore.is_symlink() or restore not in manifest.parent.glob(manifest.name + ".svr-*.bak"):
            raise ValueError("Select an SVR manifest backup in the game directory.")
        changed = restore.read_bytes()
        camera_registration(changed)
    else:
        if target.exists() and target.read_bytes() != (runtime / CAMERA).read_bytes():
            raise ValueError("Installed DLL differs from this release. It was left intact.")
        changed = existing
        if existing:
            for start, end in reversed(camera_registration(existing)[1]):
                changed = changed[:start] + changed[end:]
    if existing != changed:
        if existing:
            with tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=manifest.name + '.svr-', suffix='.bak', delete=False
            ) as backup:
                backup.write(existing)
        replace_bytes(manifest, changed)
    if not restore:
        target.unlink(missing_ok=True)


def render_job(game, movie, playlist, catalog, *, launch=None, progress=None):
    stems = [line.partition("|")[0] for line in playlist.read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    if not stems:
        raise ValueError("The selected links have no replays to render.")
    runtime = ROOT if (ROOT / "svr_launcher64.exe").is_file() else ROOT / "bin"
    launcher = runtime / "svr_launcher64.exe"
    if not launcher.is_file():
        raise ValueError("Extract the Windows release or build the x64 launcher first.")
    install_maps(game, stems, catalog)
    install_camera(game, runtime)
    if progress:
        progress(f"Rendering {len(stems)} clip(s) in CS:S — {movie.name}")
    args = [str(launcher), "cstrike_steam.ini", "--playlist", str(playlist.resolve()), "--output", str(movie)]
    if launch:
        launch(args, runtime)
    else:
        subprocess.run(args, cwd=runtime, check=True)
    if not movie.is_file() or not movie.stat().st_size:
        raise ValueError(f"SVR exited without publishing {movie}. Check {runtime / 'data/svr_log.txt'}.")
    print(f"Movie: {movie}")


def movie_destination(path):
    if os.name != "nt":
        raise ValueError("--render launches Windows x64 CS:S. Download-only mode also runs on Linux and macOS.")
    path = path.resolve()
    if path.suffix.lower() not in (".mp4", ".mov") or path.exists() or not path.parent.is_dir():
        raise ValueError("--render requires a new .mp4 or .mov filename in an existing directory.")
    from editor_config import installed_options, suffix
    runtime = ROOT if (ROOT / "svr_launcher64.exe").is_file() else ROOT / "bin"
    expected = suffix(installed_options(runtime)[0])
    if path.suffix.lower() != expected:
        raise ValueError(f"Use {expected} with the encoder selected in the installed movie profile.")
    return path
