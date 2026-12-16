"""Build matched contact sheets and measured per-frame RGB differences for the map tour."""
import argparse
import json
from pathlib import Path
import hashlib
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if sys.platform == 'linux':
    sys.path.insert(1, str(ROOT / 'build/editor-linux'))

import av
import numpy as np
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QFont
from PySide6.QtCore import QRect, Qt

from tricksurf.storage import save_json


def reference(movie, target, wanted):
    target.mkdir(parents=True, exist_ok=True)
    with movie.open('rb') as stream:
        key = hashlib.file_digest(stream, 'sha256').hexdigest()
    stamp = target / 'source.sha256'
    if stamp.exists() and stamp.read_text() == key and all((target / f'{i:06d}.png').exists() for i in wanted):
        return
    with av.open(str(movie)) as decoder:
        stream = decoder.streams.video[0]
        if stream.frames != 9120 or stream.average_rate != 60 or (stream.width, stream.height) != (1280, 720):
            raise ValueError('Expected a 9120-frame, 720p60 tour')
        stream.thread_type = 'AUTO'
        for i, frame in enumerate(decoder.decode(stream)):
            if i in wanted:
                data = frame.to_ndarray(format='rgb24')
                if not QImage(data.data, 1280, 720, QImage.Format_RGB888).save(str(target / f'{i:06d}.png'), 'PNG', 90):
                    raise OSError('Unable to write reference frame')
    stamp.write_text(key)


def rgb(image):
    raw = image.convertToFormat(QImage.Format_RGB888)
    return np.frombuffer(raw.constBits(), 'u1').reshape(720, 1280, 3).astype('i2')


def sheet(rows, title, labels, path, size):
    width, height = size, size*9//16
    gutter, margin = 6, 16
    sheet = QImage(2*margin+len(labels)*(width+gutter)-gutter, 60+len(rows)*(height+28), QImage.Format_RGB32)
    sheet.fill(QColor('#0d151d'))
    painter = QPainter(sheet)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    font = QFont('Sans Serif')
    font.setPixelSize(16)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor('#88dae9'))
    painter.drawText(margin, 24, title)
    for col, label in enumerate(labels):
        painter.drawText(margin + col*(width+gutter), 50, label)
    font.setPixelSize(14)
    painter.setFont(font)
    painter.setPen(QColor('#f8fafb'))
    for row, (caption, paths) in enumerate(rows):
        y = 60 + row*(height + 28)
        for i, item in enumerate(paths):
            dest = QRect(margin + i*(width+gutter), y, width, height)
            if item.is_file():
                painter.drawImage(dest, QImage(str(item)))
            else:
                painter.drawText(dest, Qt.AlignCenter, 'No completed render')
        painter.drawText(margin, y+height+18, caption)
    painter.end()
    if not sheet.save(str(path), 'JPEG', 92):
        raise OSError(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview', type=Path, default=ROOT / 'build/research/view')
    parser.add_argument('--movie', type=Path, default=ROOT / 'dist/previews/tricksurf-map-tour.mp4')
    parser.add_argument('--reference', type=Path, default=ROOT / 'build/research/reference')
    parser.add_argument('--blender', type=Path)
    parser.add_argument('--out', type=Path, default=ROOT / 'dist/previews/comparison')
    parser.add_argument('--summary-only', action='store_true')
    args = parser.parse_args()
    app = QGuiApplication([])
    report = json.loads((args.preview / 'report.json').read_text())
    args.out.mkdir(parents=True, exist_ok=True)
    reference(args.movie, args.reference, {n for row in report['maps'].values() for n in row['frames']})
    overview = []
    for stem, data in report['maps'].items():
        rows = []
        samples = data['comparisons'] = []
        for i, index in enumerate(data['frames']):
            if args.summary_only and i != 10:
                continue
            name = f'{index:06d}.png'
            files = [args.reference / name, args.preview / stem / name]
            if args.blender:
                files.append(args.blender / stem / name)
            actual = rgb(QImage(str(files[0])))
            measurements = {'frame': index}
            for j, label in enumerate(['preview', 'blender'][:len(files)-1], 1):
                if not files[j].is_file():
                    if j == 1:
                        raise FileNotFoundError(files[j])
                    continue
                diff = np.abs(actual - rgb(QImage(str(files[j]))))
                # The original reference movie contains the HUD, credits and fades.
                measurements[label + '_center_mae'] = round(float(diff[115:570, 70:1210].mean()), 2)
                if j == 1:
                    delta = (diff * 2).clip(0, 255).astype('u1')
                    dest = args.preview / stem / ('diff-' + name)
                    if not QImage(delta.data, 1280, 720, QImage.Format_RGB888).save(str(dest), 'PNG', 85):
                        raise OSError(dest)
            samples.append(measurements)
            caption = f"{stem}   /   {index:06d}"
            if i == 10:
                overview.append((caption, files.copy()))
            rows.append((caption, files + [dest]))
        labels = ['CS:S   /   SVR', 'Studio   /   OpenGL'] + (['Blender   /   EEVEE'] if args.blender else [])
        if not args.summary_only:
            sheet(rows, stem, labels + ['Preview difference   ×2'], args.out / (stem + '.jpg'), 416)
    sheet(overview, 'TRICKSURF    /    MAP TOUR     •     Matched replay cameras', labels,
          args.out / 'overview.jpg', 480)
    save_json(args.out / 'results.json', report)
    app.quit()


if __name__ == '__main__':
    main()
