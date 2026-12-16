"""Compare SourceIO and EEVEE at exact joined-tour exposure times, without launching CS:S.

Use --blender PATH and --sourceio PATH to select the Blender executable and
the official 6.1.0 release ZIP. --cached uses SourceIO with prepared assets.
--baked uses the editor's cached meshes and lightmaps directly in Blender.
Each map gets a fresh process to prevent texture and model name collisions.
"""
import argparse
import bz2
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter, sleep
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tricksurf import assets, core, jobs, maps
from tricksurf.storage import publish_new, save_bytes, save_json

RESEARCH = ROOT / 'build/research'
SOURCEIO_HASH = 'dbfb12ec8904e5ccb5b109fe424317a76a4d8530075d9b5bcea3fab51d932da2'
WORKER = Path(__file__).with_name('blender_worker.py').resolve()


def blender_path():
    found = shutil.which('blender')
    if found:
        return Path(found)
    local = sorted(RESEARCH.glob('blender-4.5.*-linux-x64/blender'))
    if os.name == 'nt':
        local.extend(sorted((Path(os.environ['ProgramFiles']) / 'Blender Foundation').glob('Blender 4.5*/blender.exe')))
    return local[-1] if local else None


def private_env(folder, archive):
    config, scripts = folder / 'config', folder / 'scripts'
    if archive is not None:
        with archive.open('rb') as src:
            if hashlib.file_digest(src, 'sha256').hexdigest() != SOURCEIO_HASH:
                raise ValueError('Expected the official SourceIO.zip release for 6.1.0.')
        with ZipFile(archive) as package:
            package.extractall(scripts / 'addons')
    config.mkdir(parents=True)
    scripts.mkdir(parents=True, exist_ok=True)
    return dict(os.environ, BLENDER_USER_CONFIG=str(config), BLENDER_USER_SCRIPTS=str(scripts))


def sample_frames(clip, offset, count, fps, positions, temporal):
    rec = core.Recording(clip)
    if positions is None:
        indices = range(count)
    elif positions == 1:
        indices = [count // 2]
    else:
        indices = sorted({round((count - 1) * i / (positions - 1)) for i in range(positions)})
    frames = []
    for n in indices:
        # The 60 fps reference tour uses two samples and a 0.32 shutter.
        # Only the final sample contributes to that shutter.
        tick, pose = rec.exposure((n + 1) * temporal - 1, fps * temporal, n == count - 1)
        frames.append(dict(
            frame=offset + n, local=n, tick=tick, eye=list(pose.eye),
            pitch=pose.pitch, yaw=pose.yaw, fov=rec.fov_at(tick) or 90,
        ))
    return frames


def load_map(stem, game, archives, folder):
    entry = next(row for row in core.CATALOG.values() if row['bsp'] == stem)
    name = stem + '.bsp'
    cstrike = game / 'cstrike'
    for candidate in [cstrike / 'maps' / name, *(cstrike / 'custom').glob('*/maps/' + name)]:
        if maps.file_matches(candidate, entry):
            return candidate
    packed = archives / (name + '.bz2')
    with packed.open('rb') as source:
        if hashlib.file_digest(source, 'sha256').hexdigest() != entry['bz2_sha256']:
            raise ValueError(f'Archive failed verification: {packed}')
    with bz2.open(packed, 'rb') as source:
        data = source.read(entry['size'] + 1)
    if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ValueError(f'BSP failed verification: {packed}')
    save_bytes(folder / name, data)
    return folder / name


def panorama(world, width=2048):
    """Sample the viewport's six Source cube faces onto a Blender environment."""
    import numpy as np

    height = width // 2
    lon = (0.5 - (np.arange(width, dtype=np.float32) + 0.5) / width) * (2 * np.pi)
    lat = ((np.arange(height, dtype=np.float32)[:, None] + 0.5) / height - 0.5) * np.pi
    x, y, z = np.broadcast_arrays(np.cos(lon) * np.cos(lat), np.sin(lon) * np.cos(lat), np.sin(lat))
    axis = np.argmax(np.abs([x, y, z]), axis=0)
    out = np.empty((height, width, 4), dtype=np.uint8)
    out[:] = (101, 144, 178, 255)
    sides = ((x, -y, -z), (-x, y, -z), (y, x, -z), (-y, -x, -z), (z, -y, x), (-z, -y, -x))
    for i, (d, u, v) in enumerate(sides):
        if world.sky[i]:
            w, h, pixels = world.images[world.sky[i]]
            source = np.frombuffer(pixels, np.uint8).reshape(h, w, 4)
            mask = (axis == i // 2) & (d > 0)
            cols = ((u[mask] / d[mask] + 1) * (w / 2)).astype(int).clip(0, w - 1)
            rows = ((v[mask] / d[mask] + 1) * (h / 2)).astype(int).clip(0, h - 1)
            out[mask] = source[rows, cols]
    return out


def prepare_scene(stem, target):
    """Transfer the same lightmaps and triangles as the interactive viewport."""
    import numpy as np
    from tricksurf.surfaces import load_world, SKY_MATERIAL

    world = load_world(stem, cached_only=True)
    arrays = dict(atlas=world.mesh.lightmap, sky=panorama(world))
    surfaces = []
    images = {}

    def image_key(name):
        if name not in images:
            key = f'image{len(images)}'
            w, h, pixels = world.images.get(name, (1, 1, b'\xff' * 4))
            arrays[key] = np.frombuffer(pixels, np.uint8).reshape(h, w, 4)
            images[name] = key
        return images[name]

    for name, vertices in world.mesh.batches.items():
        if name == SKY_MATERIAL:
            arrays['portals'] = vertices
            continue
        mat = world.materials[name]
        if not mat:
            continue
        key = f'batch{len(surfaces)}'
        buf = vertices.copy()
        matrix = np.array(mat.transform, dtype=np.float32)
        buf[:, 3:5] = buf[:, 3:5] @ matrix[:, :2].T + matrix[:, 2]
        buf[:, 7:10] *= mat.tint[:3]
        arrays[key] = buf
        surfaces.append(dict(
            batch=key, image=image_key(mat.base), alpha=mat.tint[3], mask=mat.effects[0],
            second=image_key(mat.second) if mat.second else None,
            detail=image_key(mat.detail) if mat.detail in world.images else None, detail_params=mat.detail_params,
            unlit=bool(mat.effects[1]), selfillum=bool(mat.effects[2]),
            transparent=mat.transparent, additive=mat.additive,
        ))
    np.savez(target, **arrays)
    return dict(path=str(target), surfaces=surfaces, stats=world.mesh.stats,
                missing=world.missing, fog=world.fog, exposure=world.exposure)


class TrialMovie:
    """Small, synchronous PyAV encoder used by the source-only fidelity trial."""

    def __init__(self, path, fps):
        import av

        self.output = av.open(str(path), 'w')
        self.stream = self.output.add_stream('libx264', rate=fps)
        self.stream.width, self.stream.height = 1280, 720
        self.stream.pix_fmt = 'yuv420p'
        self.stream.options = dict(crf='15', preset='fast')
        self.count = 0
        self.time_base = Fraction(1, fps)

    def add(self, path, index):
        import av

        with av.open(str(path), 'r') as source:
            raw = next(source.decode(video=0), None)
            if raw is None or (raw.width, raw.height) != (1280, 720):
                raise ValueError(f'Invalid 720p frame {index}')
            frame = raw.reformat(format='yuv420p')
        self.encode(frame, index)

    def encode(self, frame, index):
        if index != self.count:
            raise ValueError(f'Frame {index} arrived out of order, expected {self.count}')
        frame.pts, frame.time_base = index, self.time_base
        self.output.mux(self.stream.encode(frame))
        self.count += 1

    def finish(self):
        self.output.mux(self.stream.encode())


@contextmanager
def publish_movie(path, fps, count):
    """Publish only a complete, verified movie, with no overwrite of existing files."""
    if path is None:
        yield None
        return
    import av

    if path.suffix.lower() != '.mp4' or path.exists():
        raise ValueError('Choose an unused .mp4 path for the trial movie.')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tricksurf-', dir=path.parent) as tmp:
        staging = Path(tmp) / 'movie.mp4'
        movie = TrialMovie(staging, fps)
        try:
            yield movie
            movie.finish()
        finally:
            movie.output.close()
        with av.open(str(staging)) as check:
            video = check.streams.video[0]
            if movie.count != count or video.frames != count or video.average_rate != fps:
                raise ValueError('Movie frame count or timing does not match the playlist.')
        publish_new(staging, path)


def encode_frames(command, env, log, timeout, frames, spool, movie):
    """Consume atomically handed-off files. The worker can lead by at most two images."""
    with subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT) as child:
        try:
            for item in frames:
                path = spool / f"{item['frame']:06d}.png"
                expires = perf_counter() + timeout
                while not path.exists():
                    if child.poll() is not None and not path.exists():
                        raise ValueError(f"Blender stopped before frame {item['frame']}. See {log.name}")
                    if perf_counter() >= expires:
                        raise subprocess.TimeoutExpired(command, timeout)
                    sleep(.01)
                movie.add(path, item['frame'])
                path.unlink()
            return child.wait(timeout=timeout)
        finally:
            if child.poll() is None:
                child.kill()


def render(args, env, clip, offset, count, folder, movie):
    folder.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    if args.baked or args.cached:
        assets.verify(clip.map)
    if args.baked:
        path = Path(env['BLENDER_USER_CONFIG']) / 'scene.npz'
        scene = prepare_scene(clip.map, path)
        mounts = []
        bsp = assets.cached_bsp(clip.map)
    elif args.cached:
        bsp = assets.cached_bsp(clip.map)
        # SourceIO recognises zip mounts by the .pk3 suffix.
        archive = Path(env['BLENDER_USER_CONFIG']) / f'{folder.name}.pk3'
        try:
            os.link(bsp.parent / 'content.zip', archive)
        except OSError:
            shutil.copyfile(bsp.parent / 'content.zip', archive)
        mounts = [str(archive)]
    else:
        game = core.find_game()
        bsp = load_map(clip.map, game, args.maps_dir, folder)
        mounts = [str(game / 'cstrike/gameinfo.txt')]
    frames = sample_frames(clip, offset, count, args.fps, None if movie else args.positions, args.temporal)
    request = dict(
        bsp=str(bsp), mounts=mounts, size=[1280, 720],
        samples=args.samples, fps=args.fps, temporal=args.temporal, frames=frames,
    )
    if args.baked:
        request['baked'] = scene
    if movie:
        spool = Path(env['BLENDER_USER_CONFIG']) / 'spool'
        spool.mkdir(exist_ok=True)
        request.update(spool=str(spool), timeout=args.timeout)
    save_json(folder / 'request.json', request)
    command = [
        args.blender, '--background', '--factory-startup', '--disable-autoexec',
        *([] if args.baked else ['--addons', 'SourceIO']),
        '--python-exit-code', '1', '--python', WORKER, '--', folder,
    ]
    report = folder / 'result.json'
    report.unlink(missing_ok=True)
    with (folder / 'worker.log').open('wb') as log:
        if movie:
            code = encode_frames(command, env, log, args.timeout, frames, spool, movie)
        else:
            code = subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=args.timeout).returncode
    seconds = round(perf_counter() - start, 3)
    data = json.loads(report.read_text(encoding='utf-8')) if report.exists() else {}
    if code or [f['frame'] for f in data.get('frames', [])] != [f['frame'] for f in frames]:
        data['error'] = f'Incomplete render, exit code {code}. See {folder.name}/worker.log'
    return dict(data, total_seconds=seconds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--blender', type=Path, default=blender_path())
    parser.add_argument('--sourceio', type=Path, default=RESEARCH / 'SourceIO-6.1.0.zip')
    parser.add_argument('--maps-dir', type=Path, default=maps.MAPS, help='Verified .bsp.bz2 map archive folder')
    parser.add_argument('--out', type=Path, default=RESEARCH / 'blender-trial')
    parser.add_argument('--movie', type=Path, help='Render all frames to a silent H.264 MP4 with no HUD or transitions')
    parser.add_argument('--playlist', type=Path, default=ROOT / 'examples/playlist.txt', help='Ordered replay playlist')
    parser.add_argument('--baked', action='store_true', help='Compare cached preview geometry and baked lightmaps in EEVEE')
    parser.add_argument('--cached', action='store_true', help='Read only verified offline maps and content')
    parser.add_argument('--timeout', type=int, default=240, help='Timeout in seconds per map, or per frame in movie mode')
    parser.add_argument('--positions', type=int, default=21, help='Evenly spaced frames per map')
    parser.add_argument('--samples', type=int, default=1, help='EEVEE spatial samples per pose')
    parser.add_argument('--temporal', type=int, default=2, help='Sample the last pose of this many shutter intervals')
    parser.add_argument('--fps', type=int, default=60)
    parser.add_argument('maps', nargs='*', help='BSP stems, defaults to the full tour')
    args = parser.parse_args()
    if not args.blender or not args.blender.is_file():
        parser.error('Use --blender PATH to select a Blender 4.5 LTS executable')
    if args.temporal > 64 or args.fps > 1000 or args.positions > 10000:
        parser.error('Maximums are 64 temporal samples, 1000 fps and 10000 positions')
    if min(args.positions, args.fps, args.timeout, args.samples, args.temporal) < 1:
        parser.error('Options must be positive integers')
    clips = core.read_playlist(args.playlist)[0]
    if set(args.maps) - {c.map for c in clips}:
        parser.error('Expected BSP stems from the selected playlist')
    if args.movie and args.maps:
        clips = [c for c in clips if c.map in args.maps]
    reports, counts = jobs.scan(clips, args.fps, jobs.Inspector())
    tour = []
    offset = 0
    for clip, report, count in zip(clips, reports, counts):
        if report.problem:
            parser.error(report.problem)
        if clip.map not in assets.STEMS:
            parser.error('Only verified catalog maps are supported')
        if not args.maps or clip.map in args.maps:
            tour.append((clip, offset, count))
        offset += count
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.baked or args.movie:
        sys.path.insert(0, str(ROOT / 'build' / ('editor' if os.name == 'nt' else 'editor-linux')))
    results = {}
    with (tempfile.TemporaryDirectory(prefix='private-', dir=out) as tmp,
          publish_movie(args.movie, args.fps, offset) as movie):
        env = private_env(Path(tmp), None if args.baked else args.sourceio)
        for clip, start, count in tour:
            stem = clip.map if clip.map not in results else f'{clip.map}-{start}'
            print('Rendering', stem, flush=True)
            try:
                row = render(args, env, clip, start, count, out / stem, movie)
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                row = dict(error=str(error))
            results[stem] = row
            print(stem, row.get('error', f"{len(row.get('frames', []))} frames in {row.get('total_seconds')}s"), flush=True)
            save_json(out / 'report.json', results)
            if movie and 'error' in row:
                raise ValueError(row['error'])
    return int(any('error' in row for row in results.values()))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, ImportError) as exc:
        sys.exit(str(exc))
