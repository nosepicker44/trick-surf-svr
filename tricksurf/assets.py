"""Read-only map resources and explicitly prepared offline content for TrickSurf Studio."""
import bz2
import hashlib
from http.client import HTTPException
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from threading import Lock
from time import monotonic
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile, ZipInfo

from tricksurf import ROOT, core, maps
from tricksurf.scene import lump

CACHE = ROOT / 'editor-data' / 'offline'
VERSION = 1
MAX_ASSET = 64 << 20
MAX_ARCHIVE = 768 << 20
MAX_FILES = 20000
STEMS = {entry['bsp']: entry for entry in core.CATALOG.values()}
VPKEYS = ('cstrike/cstrike_pak_dir.vpk', 'hl2/hl2_misc_dir.vpk', 'hl2/hl2_textures_dir.vpk')
WRITER = Lock()


class BSPSourceError(OSError):
    """The shared BSPSource setup failed. Stop before trying another map."""


def _sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _directory(stem, root):
    if stem not in STEMS:
        raise ValueError(f'Offline preparation requires a map from the catalog. Unknown map {stem!r}.')
    folder = Path(root) / stem
    if folder.is_symlink():
        raise ValueError(f'Unexpected link in asset cache: {folder}')
    return folder


def _asset_name(name):
    name = name.replace('\\', '/').casefold()
    if (not name or ':' in name or '\x00' in name or len(name) > 1024
            or any(p in ('', '.', '..') or p.endswith((' ', '.')) for p in name.split('/'))):
        raise ValueError(f'Invalid map asset name {name!r}.')
    return name


def _material_path(name, suffix):
    # Ski 2 includes a literal space before the .vmt extension.
    name = name.replace('\\', '/').casefold().strip('/')
    name = '/'.join(filter(None, name.split('/'))).removeprefix('materials/').removesuffix(suffix)
    return _asset_name(f'materials/{name}{suffix}')


def _checked_zip(source):
    """Bound *before* any member is extracted, including the larger Ski 2 pakfile."""
    z = ZipFile(source)
    try:
        infos = z.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_ARCHIVE:
            raise ValueError('Map asset archive exceeds cache limits.')
        for i in infos:
            _asset_name(i.filename.rstrip('/'))
            if i.file_size > MAX_ASSET or (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f'Invalid or oversized asset {i.filename!r}.')
        return z
    except Exception:
        z.close()
        raise


def _pak(data):
    if len(data) < 1036 or data[:4] != b'VBSP':
        raise ValueError('Invalid BSP header.')
    start, size, _, unpacked = struct.unpack_from('<4I', data, 8 + 40 * 16)
    if start + size > len(data) or size > MAX_ARCHIVE or unpacked:
        raise ValueError('Invalid BSP pakfile.')
    return _checked_zip(io.BytesIO(data[start:start + size]))


def _game(game):
    if game is not None:
        return Path(game)
    try:
        return core.find_game()
    except (ValueError, OSError):
        return None


def _packages(game):
    from srctools.filesys import VPKFileSystem
    if game is None:
        return []
    return [VPKFileSystem(game / name) for name in VPKEYS if (game / name).is_file()]


def status(stem, *, root=CACHE):
    """Cheap cache discovery for the UI. verify() reads all the bytes."""
    if stem not in STEMS:
        return None
    directory = _directory(stem, root)
    try:
        path = directory / 'manifest.json'
        if path.stat().st_size > 2 << 20:
            return None
        info = json.loads(path.read_text(encoding='utf-8'))
        if (info['version'] == VERSION and info['stem'] == stem and info['sha256'] == STEMS[stem]['sha256']
                and isinstance(info['missing'], list) and all(isinstance(p, str) for p in info['missing'])
                and isinstance(info['optional_missing'], list)
                and isinstance(info['files'], int) and isinstance(info['external'], int)
                and isinstance(info['extractor'], str) and re.fullmatch('[0-9a-f]{64}', info['asset_id'])
                and (directory / (stem + '.bsp')).stat().st_size == STEMS[stem]['size']
                and (directory / 'content.zip').stat().st_size == info['bytes'] - STEMS[stem]['size']):
            return info
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def cached_bsp(stem, *, root=CACHE):
    return _directory(stem, root) / (stem + '.bsp') if status(stem, root=root) else None


def verify(stem, *, root=CACHE):
    folder = _directory(stem, root)
    info = status(stem, root=root)
    if (not info or not maps.file_matches(folder / (stem + '.bsp'), STEMS[stem])
            or _sha256(folder / 'content.zip') != info['asset_id']):
        raise ValueError(f'Offline cache missing or damaged for {stem}. Choose Rebuild to restore it.')
    return info


def clear(stem, *, root=CACHE):
    """Only remove files owned by this cache. Other user data stays in place."""
    with WRITER:
        directory = _directory(stem, root)
        if directory.is_dir():
            for name in ('manifest.json', 'content.zip', stem + '.bsp'):
                (directory / name).unlink(missing_ok=True)
            if not any(directory.iterdir()):
                directory.rmdir()


def _parse_material(fs, path, parent_func=None):
    from srctools.vmt import Material
    with fs.open_str(path, encoding='cp1252') as stream:
        material = Material.parse(stream, path).apply_patches(fs, limit=32, parent_func=parent_func)
    return {**{k.casefold(): v for k, v in material.items()}, 'shader': material.shader.casefold()}


class AssetStore:
    """A single scene's indexed content. Opening it never writes files or downloads assets."""

    def __init__(self, stem, *, data=None, root=CACHE, game=None):
        from srctools.filesys import FileSystemChain, ZipFileSystem
        self.stem = stem
        self.bsp = cached_bsp(stem, root=root)
        self.materials = {}
        self.missing = set()
        if self.bsp:
            self.data = self.bsp.read_bytes()
            self.archive = _checked_zip(self.bsp.parent / 'content.zip')
            packages = []
        else:
            if data is None:
                raise FileNotFoundError(f'No prepared offline content for {stem}.')
            self.data = data
            packages = _packages(_game(game))
            self.archive = _pak(data)
        self.fs = FileSystemChain(ZipFileSystem(stem, self.archive), *packages)

    def close(self):
        self.archive.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def read(self, path):
        with self.fs.open_bin(_asset_name(path)) as stream:
            data = stream.read(MAX_ASSET + 1)
        if len(data) > MAX_ASSET:
            raise ValueError(f'Oversized asset {path!r}.')
        return data

    def material(self, name):
        from srctools.tokenizer import TokenSyntaxError
        path = _material_path(name, '.vmt')
        if path not in self.materials:
            try:
                self.materials[path] = _parse_material(self.fs, path)
            except (OSError, ValueError, RecursionError, KeyError, TokenSyntaxError, BadZipFile):
                self.materials[path] = {}
                self.missing.add(path)
        return self.materials[path]

    def texture(self, name, max_size=512):
        """Decode just the first suitable mip level and expose row-major RGBA8."""
        from srctools.vtf import VTF
        path = _material_path(name.strip(), '.vtf')
        try:
            raw = self.read(path)
            width, height, _, frames = struct.unpack_from('<HHIH', raw, 16)
            depth = struct.unpack_from('<H', raw, 63)[0] if raw[8] >= 2 else 1
            if (not 0 < width <= 8192 or not 0 < height <= 8192 or raw[56] > 16
                    or frames * max(1, depth) > 2048):
                raise ValueError('Invalid VTF dimensions.')
            vtf = VTF.read(io.BytesIO(raw))
            mip = 0
            while mip + 1 < vtf.mipmap_count and max(width, height) >> mip > max_size:
                mip += 1
            frame = vtf.get(mipmap=mip)
            if frame.width * frame.height > MAX_ASSET // 4:
                raise ValueError('Oversized VTF frame.')
            return frame.width, frame.height, bytes(memoryview(frame))
        except (OSError, ValueError, LookupError, NotImplementedError, struct.error, BadZipFile):
            self.missing.add(path)
            return None


# The official platform builds include a matching private Java runtime.
BSP_VERSION = '1.4.8'
BSP_HASHES = {
    'windows': '6297f7fa567adbaf72738b0a707ff45916edc920c66543098408e4b9d41ec4a9',
    'linux': '646c3dcc7cdc58650a96ad985a0e093bf3ef1e53b43e01aae01168910d14a32d',
}


def _check_cancel(cancelled):
    if cancelled():
        raise InterruptedError('Asset preparation cancelled.')


def _extractor(root, download, cancelled):
    try:
        return _install_extractor(root, download, cancelled)
    except InterruptedError:
        raise
    except (OSError, HTTPException, ValueError, BadZipFile) as exc:
        raise BSPSourceError(f'Could not set up BSPSource. {exc}') from exc


def _install_extractor(root, download, cancelled):
    platform = 'windows' if os.name == 'nt' else 'linux'
    folder = root / ('bspsrc-' + BSP_VERSION + '-' + platform)
    java = Path('bin') / ('java.exe' if os.name == 'nt' else 'java')
    if (folder / java).is_file():
        return folder / java
    if not download:
        raise FileNotFoundError(f'BSPSource {BSP_VERSION} has not been installed. Allow the one-time download.')
    url = f'https://github.com/ata4/bspsrc/releases/download/v{BSP_VERSION}/bspsrc-{platform}.zip'
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        file = Path(tmp) / 'bspsrc.zip'
        with urlopen(url, timeout=30) as response, file.open('wb') as out:
            while chunk := response.read(1024 * 1024):
                _check_cancel(cancelled)
                if out.tell() + len(chunk) > 96 << 20:
                    raise ValueError('Unexpected BSPSource download size.')
                out.write(chunk)
        if _sha256(file) != BSP_HASHES[platform]:
            raise ValueError('BSPSource download checksum mismatch.')
        stage = Path(tmp) / 'runtime'
        with ZipFile(file) as z:
            z.extractall(stage)
        (stage / java).chmod(0o755)
        stage.rename(folder)
    return folder / java


def _unpack(java, bsp, cancelled):
    # Invoke the pinned launcher directly. Its shell script expands paths with spaces.
    command = [str(java.resolve()), '-Xmx768m', '-m',
               'info.ata4.bspsrc.app/info.ata4.bspsrc.app.src.BspSourceLauncher',
               '--no_vmf', '--unpack_embedded', '--no_smart_unpack', bsp.name]
    with subprocess.Popen(command, cwd=bsp.parent, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as process:
        deadline = monotonic() + 180
        try:
            while process.poll() is None:
                _check_cancel(cancelled)
                if monotonic() > deadline:
                    raise TimeoutError(f'BSPSource timed out on {bsp.name}.')
                try:
                    process.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
    folder = bsp.with_name(bsp.stem + '_d')
    if process.returncode or not folder.is_dir():
        raise ValueError(f'BSPSource failed to extract {bsp.name}.')
    return folder


def _load_map(stem, game, maps_dir, cached):
    entry = STEMS[stem]
    name = stem + '.bsp'
    if game:
        cstrike = game / 'cstrike'
        for path in [cstrike / 'maps' / name, *(cstrike / 'custom').glob('*/maps/' + name)]:
            if maps.file_matches(path, entry):
                return path.read_bytes()
    archive = Path(maps_dir) / (name + '.bz2')
    if archive.is_file():
        if _sha256(archive) != entry['bz2_sha256']:
            raise ValueError(f'Invalid map archive for {stem}.')
        with bz2.open(archive) as stream:
            return stream.read(entry['size'] + 1)
    if cached:
        return cached.read_bytes()
    raise FileNotFoundError(f'Missing {name}. Install the map or supply the original app archive.')


def _dependencies(data, fs, cancelled):
    """Resolve the visible scene and its model skins using the map's own search order."""
    from srctools.mdl import Model
    from srctools.vmt import VarType
    from tricksurf.props import dynamic_instances, instances

    files, missing, optional = set(), set(), set()
    materials = {_material_path(raw.decode('cp1252'), '.vmt')
                 for raw in lump(data, 43, 1).split(b'\0') if raw}
    entities = lump(data, 0, 1)
    sky = re.search(rb'"skyname"\s+"([^"]+)"', entities, re.I)
    if sky:
        sky = sky[1].decode('cp1252')
        materials.update(_material_path('skybox/' + sky + face, '.vmt')
                         for face in ('ft', 'bk', 'lf', 'rt', 'up', 'dn'))
    static = {_asset_name(p.model) for p in instances(data)}
    dynamic = {_asset_name(p.model) for p in dynamic_instances(data)} - static
    scenery = set()
    for entity in entities.split(b'}'):
        if b'infodecal' in entity:
            fields = dict(re.findall(br'"([^"]+)"\s*"([^"]*)"', entity))
            if fields.get(b'classname') == b'infodecal' and fields.get(b'texture'):
                scenery.add(_material_path(fields[b'texture'].decode('cp1252'), '.vmt'))
    for model in sorted(static | dynamic):
        _check_cancel(cancelled)
        unresolved = optional if model in dynamic else missing
        for suffix in ('.mdl', '.vvd', '.dx90.vtx'):
            path = model.removesuffix('.mdl') + suffix
            (files if path in fs else unresolved).add(path)
        if model in fs:
            targets = scenery if model in dynamic else materials
            try:
                targets.update(_asset_name(path) for path in Model(fs, fs[model]).iter_textures())
            except (ValueError, IndexError, struct.error, NotImplementedError):
                if model in static:
                    raise
                optional.add(model)

    visited = set()
    # Resolve required materials first. Shared textures retain their stricter classification.
    while materials or scenery:
        _check_cancel(cancelled)
        targets, unresolved = (materials, missing) if materials else (scenery, optional)
        path = targets.pop()
        if path in visited:
            continue
        visited.add(path)
        if path not in fs:
            unresolved.add(path)
            continue
        files.add(path)
        try:
            mat = _parse_material(fs, path, lambda p: files.add(_asset_name(p)))
        except ValueError:
            # A packed patch may reference a parent VMT found only in a missing
            # game archive. Surface this as partial coverage for this material.
            unresolved.add(path)
            continue
        if mat.get('%compilenodraw') == '1':
            continue
        for key, value in mat.items():
            name = value.strip().casefold()
            if not name or name.startswith(('_rt_', 'env_cubemap', '$')):
                continue
            kind = VarType.from_name(key)
            if kind == VarType.MATERIAL or key == '$fallbackmaterial':
                ref = _material_path(name, '.vmt')
                if ref in fs:
                    targets.add(ref)
            elif kind == VarType.TEXTURE or key in ('$basetexture', '$basetexture2'):
                ref = _material_path(name, '.vtf')
                if ref in fs:
                    files.add(ref)
                elif key in ('$basetexture', '$basetexture2'):
                    unresolved.add(ref)
                else:
                    optional.add(ref)
    return files, sorted(missing), sorted(optional - missing)


def _write_assets(path, folder, embedded, store, required, cancelled):
    """Keep every packaged graphics resource and only the referenced game dependencies."""
    from zlib import crc32
    packed = {_asset_name(i.filename): i for i in embedded.infolist()
              if not i.is_dir() and i.filename.lower().endswith(('.vtf', '.vmt', '.mdl', '.vtx', '.vvd', '.vhv'))}
    paths = sorted(packed.keys() | required)
    if len(paths) > MAX_FILES:
        raise ValueError('Too many map assets.')
    with ZipFile(path, 'w') as output:
        total = 0
        for name in paths:
            _check_cancel(cancelled)
            if name in packed:
                member = packed[name]
                src = folder / member.filename
                if src.stat().st_size != member.file_size:
                    raise ValueError(f'BSPSource extracted an incomplete copy of {name}.')
                data = src.read_bytes()
                if crc32(data) != member.CRC:
                    raise ValueError(f'BSPSource asset checksum mismatch for {name}.')
            else:
                with store.open_bin(name) as stream:
                    data = stream.read(MAX_ASSET + 1)
            total += len(data)
            if len(data) > MAX_ASSET or total > MAX_ARCHIVE:
                raise ValueError(f'Map assets exceed cache limits at {name}.')
            # Use the same ZIP metadata on Windows and Linux for reproducible cache hashes.
            member = ZipInfo(name)
            member.create_system = 3
            output.writestr(member, data)
    return len(paths), len(paths) - len(packed)


def prepare(stem, *, root=CACHE, game=None, maps_dir=maps.MAPS, rebuild=False, download=True,
            cancelled=lambda: False):
    """Build one verified, self-contained cache. Keep the previous build on failure."""
    from srctools.filesys import FileSystemChain, ZipFileSystem
    root = Path(root)
    target = _directory(stem, root)
    with WRITER:
        _check_cancel(cancelled)
        old = status(stem, root=root)
        if old and not rebuild and not old['missing']:
            return verify(stem, root=root)
        root.mkdir(parents=True, exist_ok=True)
        game = _game(game)
        data = _load_map(stem, game, maps_dir, cached_bsp(stem, root=root))
        entry = STEMS[stem]
        if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise ValueError(f'BSP verification failed for {stem}.')
        with tempfile.TemporaryDirectory(dir=root) as tmp, _pak(data) as pak:
            stage = Path(tmp) / 'stage'
            stage.mkdir()
            bsp = Path(tmp) / (stem + '.bsp')
            bsp.write_bytes(data)
            folder = _unpack(_extractor(root, download, cancelled), bsp, cancelled)
            fs = FileSystemChain(ZipFileSystem(bsp, pak), *_packages(game))
            refs, missing, optional = _dependencies(data, fs, cancelled)
            if old and set(missing).difference(old['missing']):
                raise ValueError(f'Missing game assets for {stem}. Previous cache retained.')
            content = stage / 'content.zip'
            count, external = _write_assets(content, folder, pak, fs, refs, cancelled)
            info = dict(stem=stem, version=VERSION, sha256=entry['sha256'], asset_id=_sha256(content),
                        files=count, external=external, missing=missing, optional_missing=optional,
                        bytes=len(data) + content.stat().st_size, extractor=f'BSPSource {BSP_VERSION}')
            bsp.rename(stage / bsp.name)
            (stage / 'manifest.json').write_text(json.dumps(info, indent=2) + '\n', encoding='utf-8', newline='\n')
            _check_cancel(cancelled)
            backup = Path(tmp) / 'previous'
            if target.exists():
                owned = {bsp.name, 'content.zip', 'manifest.json'}
                if any(p.is_symlink() or not p.is_file() or p.name not in owned for p in target.iterdir()):
                    raise ValueError(f'Unexpected files in {target}. Please move them before rebuilding.')
                target.rename(backup)
            try:
                stage.rename(target)
            except OSError:
                if backup.exists():
                    backup.rename(target)
                raise
            return info
