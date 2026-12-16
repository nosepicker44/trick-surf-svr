"""Measure camera registration against a native 720p60 tour using high-contrast reference corners.

Compare middle-quarter frames on each cut, avoiding end fades and the HUD.
The score is a local correspondence check, independent of absolute brightness.
An ambiguous or missing patch is reported separately from a measured offset.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tricksurf.storage import save_json

RADIUS = 12
SEARCH = 6


def gradients(intensity):
    import numpy as np

    y, x = np.gradient(intensity.astype('f4'))
    return np.stack([x, y], axis=2).clip(-35, 35)


def landmarks(ref):
    """Choose one well-defined corner per region using only the reference image."""
    import numpy as np

    # Minimum eigenvalue of each 9x9 structure tensor.
    def box(values):
        integral = values.cumsum(0, dtype='f8').cumsum(1)
        return integral[9:, 9:] - integral[9:, :-9] - integral[:-9, 9:] + integral[:-9, :-9]

    x, y = ref[..., 0], ref[..., 1]
    a, b, c = box(x*x), box(x*y), box(y*y)
    score = (a + c - np.hypot(a - c, 2 * b)) * .5
    for top in range(132, 552, 140):
        for left in range(90, 1190, 220):
            tile = score[top:top+140, left:left+220]
            i, j = np.unravel_index(tile.argmax(), tile.shape)
            if tile[i, j] >= 500:
                yield int(top + i + 5), int(left + j + 5)


def measure(ref, test, locations):
    """Normalized gradient correlation. Reject weak and non-unique correspondences."""
    import numpy as np

    edges = gradients(test)
    points = []
    r, d = RADIUS, RADIUS + SEARCH
    for y, x in locations:
        target = ref[y-r:y+r+1, x-r:x+r+1]
        field = edges[y-d:y+d+1, x-d:x+d+1]
        windows = np.lib.stride_tricks.sliding_window_view(field, target.shape[:2], axis=(0, 1))
        dot = np.einsum('ijcxy,xyc->ij', windows, target)
        energy = np.einsum('ijcxy,ijcxy->ij', windows, windows)
        score = dot / np.sqrt(np.maximum(1., energy * np.sum(target * target)))
        i, j = np.unravel_index(score.argmax(), score.shape)
        peak = float(score[i, j])
        score[max(i-2, 0):i+3, max(j-2, 0):j+3] = -1
        if peak >= .55 and peak - float(score.max()) >= .07:
            points.append(dict(x=x, y=y, dx=int(j)-SEARCH, dy=int(i)-SEARCH, score=round(peak, 3)))
    return points


def compare(frame, path):
    import av
    with av.open(str(path)) as decoder:
        test = next(decoder.decode(video=0)).to_ndarray(format='gray')
    if test.shape != (720, 1280):
        raise ValueError(f'Expected a 1280 × 720 PNG: {path}')
    ref = gradients(frame)
    locations = list(landmarks(ref))
    points = measure(ref, test, locations)
    within = sum(p['dx']**2 + p['dy']**2 <= 4 for p in points)
    return dict(candidates=len(locations), matched=len(points), within_two_px=within, points=points)


def main():
    import av
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, required=True, help='Native 60 fps map-tour MP4')
    parser.add_argument('--preview', type=Path, default=ROOT / 'build/research/view')
    parser.add_argument('--blender', type=Path, help='Folder containing tools/blender_trial.py outputs')
    parser.add_argument('--out', type=Path, default=ROOT / 'build/research/landmarks.json')
    args = parser.parse_args()
    rows = json.loads((args.preview / 'report.json').read_text(encoding='utf-8'))['maps']
    wanted = {row['frames'][i]: stem for stem, row in rows.items() for i in (5, 10, 15)}
    folders = {'preview': args.preview}
    if args.blender:
        folders['blender'] = args.blender
    details = {}
    with av.open(str(args.reference)) as reader:
        video = reader.streams.video[0]
        if (video.width, video.height, video.frames, video.average_rate) != (1280, 720, 9120, 60):
            parser.error('Expected a 9120-frame 720p60 tour')
        video.thread_type = 'AUTO'
        for index, frame in enumerate(reader.decode(video)):
            if index in wanted:
                stem = wanted.pop(index)
                gray = frame.to_ndarray(format='gray')
                details[index] = dict(map=stem)
                for label, folder in folders.items():
                    details[index][label] = compare(gray, folder / stem / f'{index:06d}.png')
            if not wanted:
                break
    if wanted:
        raise ValueError('The movie ended before all selected frames were decoded.')
    totals = {}
    for label in folders:
        totals[label] = {k: sum(item[label][k] for item in details.values())
                         for k in ('candidates', 'matched', 'within_two_px')}
        print(label, totals[label])
    save_json(args.out, dict(totals=totals, frames=details))


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT / 'build' / ('editor' if sys.platform == 'win32' else 'editor-linux')))
    main()
