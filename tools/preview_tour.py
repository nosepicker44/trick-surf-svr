"""Exercise the textured viewport at the same poses as the Blender trial, with only cached maps."""
import argparse
from pathlib import Path
import statistics
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform == 'linux':
    sys.path.insert(1, str(ROOT / 'build/editor-linux'))

from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor
from tricksurf import assets, config, core, engine, jobs, scene, surfaces
from tricksurf.storage import save_json
from tricksurf.ui.gl_scene import Renderer
from tricksurf.ui.creative import paint_hud
from tools.blender_trial import publish_movie


def offline(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo'):
        raise AssertionError('Unexpected network request during offline test')


def record(renderer, rec, offset, count, movie):
    """Save the same textured view and Qt overlay used while editing."""
    import av

    profile = config.profile(engine.DEFAULTS)
    fade = min(round(engine.DEFAULTS['fade'] * .06), count//4)
    for n in range(count):
        tick, pose = rec.exposure(n*2 + 1, 120, n == count - 1)
        image = renderer.draw(pose, rec.fov_at(tick), 1280, 720)
        p = QPainter(image)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            paint_hud(p, 1280, 720, rec.info, profile, pose)
            if fade:
                t = min(1., min(n, count-1-n)/fade)
                p.fillRect(image.rect(), QColor(0, 0, 0, round(255*(1.-t*t*(3.-2.*t)))))
        finally:
            p.end()
        raw = image.convertToFormat(QImage.Format_ARGB32)
        frame = av.VideoFrame(1280, 720, 'bgra')
        frame.planes[0].update(raw.constBits())
        movie.encode(frame.reformat(format='yuv420p'), offset+n)


def test_map(renderer, clip, offset, count, args, movie):
    stem = clip.map
    info = assets.verify(stem)
    t0 = perf_counter()
    world = surfaces.load_world(stem, cached_only=True)
    t1 = perf_counter()
    renderer.install(world)
    t2 = perf_counter()
    rec = core.Recording(clip)
    indices = sorted({round((count - 1) * i / 20) for i in range(21)})
    folder = args.out / stem
    folder.mkdir(parents=True, exist_ok=True)
    timings = []
    images = []
    for run in range(args.runs):
        for n in indices:
            tick, pose = rec.exposure(n*2 + 1, 120, n == count - 1)
            start = perf_counter()
            image = renderer.draw(pose, rec.fov_at(tick), 1280, 720)
            timings.append((perf_counter() - start)*1000.)
            if run == 0:
                images.append((offset+n, image))
    if movie:
        record(renderer, rec, offset, count, movie)
    for index, image in images:
        if not image.save(str(folder / f'{index:06d}.png'), 'PNG', 85):
            raise OSError(f'Could not save frame {index}')
    p95 = statistics.quantiles(timings, n=20, method='inclusive')[-1]
    return dict(frames=[n for n, _ in images], stats=world.mesh.stats, missing=world.missing,
                textures=len(world.images), sky=world.mesh.sky, bytes=world.size, cache_bytes=info['bytes'],
                load_ms=round((t1-t0)*1000), upload_ms=round((t2-t1)*1000),
                median_ms=round(statistics.median(timings), 2), p95_ms=round(p95, 2),
                fps=round(1000/statistics.mean(timings), 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('maps', nargs='*', help='BSP stems (defaults to all 15)')
    parser.add_argument('--out', type=Path, default=ROOT / 'build/research/view')
    parser.add_argument('--movie', type=Path, help='Save a complete 720p60 offline viewport demonstration')
    parser.add_argument('--runs', type=int, default=3)
    args = parser.parse_args()
    clips = core.read_playlist(ROOT / 'examples/playlist.txt')[0]
    if args.runs < 1 or set(args.maps) - {c.map for c in clips}:
        parser.error('Use catalogued stems and at least one run')
    if args.movie and args.maps:
        parser.error('--movie requires the complete map tour')
    app = QGuiApplication([])
    renderer = Renderer()
    sys.addaudithook(offline)
    rows = {}
    print(renderer.device, flush=True)
    try:
        with (publish_movie(args.movie, 60, 9120) as movie,
              patch.object(core, 'find_game', side_effect=AssertionError('Unexpected game access')),
              patch.object(scene, 'find_game', side_effect=AssertionError('Unexpected game access'))):
            if movie:
                movie.stream.options = dict(crf='17', preset='veryfast')
            offset = 0
            for clip, count in zip(clips, jobs.scan(clips, 60, jobs.Inspector())[1], strict=True):
                if not args.maps or clip.map in args.maps:
                    r = rows[clip.map] = test_map(renderer, clip, offset, count, args, movie)
                    print(clip.map, r['textures'], r['fps'], 'fps', r['p95_ms'], 'ms p95', r['missing'][:5], flush=True)
                    save_json(args.out / 'report.json', dict(device=renderer.device, runs=args.runs, maps=rows))
                offset += count
            assert offset == 9120
    finally:
        renderer.release()
    app.quit()


if __name__ == '__main__':
    main()
