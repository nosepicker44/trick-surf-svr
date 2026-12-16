"""Deterministic timing and camera inputs for tests, independent of the public map tour."""

import gzip
import json
from pathlib import Path


def recording(x, y, z):
    # The 100 Hz trace crosses the yaw boundary and switches buttons at tick 50.
    rows = ['10|80|0.7|500']
    for tick in range(100):
        yaw, buttons = (179, 520) if tick < 50 else (-179, 263558)
        rows.append(f'{x + tick}|{y}|{z}|0|{yaw}|{buttons}')
    return ('\n'.join(rows) + '\n').encode('ascii')


def write_stock_fixtures(parent: Path) -> Path:
    """Create a fresh set under a test's own scratch or smoke output directory."""
    folder = parent / 'stock'
    folder.mkdir()
    dust = 'dust compressed.replay'
    train = 'train.replay'
    (folder / dust).write_bytes(gzip.compress(recording(-832, -760, 176), mtime=0))
    (folder / train).write_bytes(recording(-1760, 1568, -208))
    a, b = f'de_dust2|{dust}', f'de_train|{train}'
    (folder / 'playlist.txt').write_text(f'{a}\n{b}\n{a}\n', encoding='utf-8')
    (folder / 'custom.txt').write_text(
        '# Repeated file with independent cuts.\n'
        f'{a}|range=full|title=Full run|hud_theme=glacier|fade_out_ms=0\n'
        f'{a}|start=30|end=69|speed=0.5|hold_in_ms=100|hold_out_ms=100|smooth=0|fov=75'
        '|title=Half speed|player=Zoë|hud_theme=ember|fade_in_ms=0|fade_out_ms=0\n'
        f'{b}|range=full|speed=1.25|hud_theme=mono|accent=#A6FFBD|title=Train|fade_in_ms=0\n'
        f'{a}|range=full|hud_theme=classic|input_enabled=0|title=Classic\n'
        '# Inherit the movie profile.\n'
        f'{a}\n',
        encoding='utf-8',
    )

    # Keep a version 1 project with partial settings to exercise migration and
    # the exact 119-frame freeze used by the live camera vs encoded movie check.
    first = dict(
        start='11', end='80', fov_keys='11:85,50:65,80:85', speed_keys='11:0.5,41:1,80:2',
        freeze='50:300', hud_theme='glacier', title='Through the arch', player='Zoë',
        hud_layout='-65,-85,-85,85,85,85,13434111,11466487,4114126,120,120,110,95,110,2',
    )
    second = dict(
        start='11', end='80', title='Second angle', camera='cinematic',
        camera_z='11:0,50:18,80:0', camera_yaw='11:0,50:17,80:0', hud_theme='ember',
    )
    project = dict(
        version=1,
        clips=[
            dict(file=dust, map='de_dust2', options=first, markers={20: 'Approach', 50: 'Freeze', 72: 'Exit'}),
            dict(file=dust, map='de_dust2', options=second, markers={50: 'Raised camera'}),
            dict(file=train, map='de_train', options=dict(title='Train', hud_theme='mono', range='full')),
            dict(file=dust, map='de_dust2', options=dict(title='Uncut alternate', range='full'), enabled=False),
        ],
        settings=dict(
            size='1080p', fps=120, samples=4, exposure=0.32, hdr_percent=50, fade=100,
            theme='glacier', velocity='xy', key_scale=100, show_credit=True, show_speed=True,
            show_keys=True, crf=16, preset='fast',
        ),
        selected=0,
        tick=50,
    )
    (folder / 'timing.svrproject').write_text(json.dumps(project, ensure_ascii=False), encoding='utf-8')
    return folder
