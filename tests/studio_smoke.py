"""Optional real CS:S checks against an extracted app. See docs/BUILD.md.

This script starts the game, installs the offline replay camera and creates
movies in a new directory. It never discovers a different Steam library.
"""

import argparse
import hashlib
import os
from pathlib import Path
import re
import sys
import threading
import time
from unittest.mock import patch


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sample_bgr(pixels):
    # Both sources use packed BGRA. Exclude alpha and sample every 17th
    # pixel, walking a different set of columns on each 1280-pixel row.
    return b''.join(pixels[c :: 4 * 17] for c in range(3))


def live(engine, clip, rec, options):
    job = engine.Engine([clip], options)
    job.seek(rec, 50, options, None, False)
    ticks = []
    targets = [4, 21, 36, 50, 62, 75, 89, 105, 117, 118]
    samples = {}

    def inspect():
        try:
            deadline = time.monotonic() + 150
            while not job.cancel.wait(0.02) and time.monotonic() < deadline:
                image = job.image
                if not image or image[1] != job.seq:
                    continue
                _, _, w, h, pixels, tick = image
                if (w, h) != (1280, 720) or len(pixels) != w * h * 4:
                    return
                if len(ticks) < 3:
                    ticks.append(tick)
                    if len(ticks) == 1:
                        job.seek(rec, 49, options, None, False)
                        continue
                    if len(ticks) == 2:
                        job.seek(rec, 50, options, rec.time_at(50), False)
                        continue
                else:
                    index = targets[len(samples)]
                    if tick != engine.frame_tick(rec, index, options):
                        return
                    samples[index] = sample_bgr(pixels)
                    if len(samples) == len(targets):
                        return
                milliseconds = targets[len(samples)] * 1000 / options['fps']
                job.seek(rec, rec.at_ms(milliseconds), options, milliseconds, False)
        finally:
            job.cancel.set()

    thread = threading.Thread(target=inspect, daemon=True)
    thread.start()
    try:
        job.run(print)
    finally:
        job.cancel.set()
        thread.join()
    last = engine.frame_tick(rec, int(rec.time_at(50) * options['fps'] / 1000), options)
    require(ticks == [50, 49, last] and 49 < last < 50, f'Unexpected live images or source labels {ticks}')
    require(list(samples) == targets, f'Missing live sample after frames {list(samples)}')
    print('Verified exact and shutter-sampled live ticks', ticks)
    return samples


def movie(engine, project, clip, rec, options, folder, samples):
    import av

    output = folder / 'proof.mp4'
    require(engine.Engine([clip], options, output).run(print) == output, 'No encoded proof')
    with av.open(str(output)) as media:
        stream = media.streams.video[0]
        require((stream.width, stream.height, stream.average_rate) == (1280, 720, 120), 'Wrong proof profile')
        hashes, differences = [], []
        for index, frame in enumerate(media.decode(stream)):
            hashes.append(hashlib.sha256(bytes(frame.planes[0])).digest())
            if index in samples:
                plane = frame.reformat(format='bgra').planes[0]
                raw = bytes(plane)
                packed = b''.join(
                    raw[y * plane.line_size : y * plane.line_size + 1280 * 4] for y in range(720)
                )
                decoded = sample_bgr(packed)
                total = sum(abs(a - b) for a, b in zip(decoded, samples[index], strict=True))
                differences.append(round(total / len(decoded), 2))
    require(len(hashes) == 119, 'Unexpected variable speed and freeze schedule')
    # Encoding converts RGB to subsampled YUV. A large divergence on this
    # static scene can indicate uncontrolled HDR adaptation or a stale pose.
    print('Live vs MP4 mean absolute channel differences (0–255)', differences)
    require(max(differences) < 15, 'Inspect brightness, HUD and camera alignment on Dust II')
    start = int(rec.time_at(50) * options['fps'] / 1000) + 16
    require(len(set(hashes[:start])) > 10, 'No camera motion before freeze')
    require(len(set(hashes[start : start + 16])) == 1, 'Scene changes during freeze')
    copy = folder / 'reviewed.mp4'
    require(project.publish_copy(output, copy, threading.Event()), 'Copy cancelled')
    with output.open('rb') as src, copy.open('rb') as dst:
        require(
            hashlib.file_digest(src, 'sha256').digest() == hashlib.file_digest(dst, 'sha256').digest(),
            'Reviewed export differs',
        )
    print('Verified all 119 frames, the frozen interval and byte-identical publication')


def cancel(engine, clip, options, folder, late):
    output = folder / ('late.mp4' if late else 'early.mp4')
    job = engine.Engine([clip] * 4, dict(options, preset='medium', samples=4), output)
    target = 'Finalizing' if late else 'Rendering clip 2'

    def status(text):
        print(text)
        if text.startswith(target):
            job.cancel.set()

    result = job.run(status)
    require(job.cancel.is_set(), f'Missed the {target} phase. Repeat with a new output folder.')
    require(
        not result and not output.exists() and not any(folder.glob('*.partial.mp4')),
        f'File left after Stop during {target}',
    )
    print('Verified Stop during', target)


def train(engine, clip, options, folder, index):
    # A transient 480 x 270 effects target used to select the wrong startup size.
    import av

    output = folder / f'train-{index}.mp4'
    require(engine.Engine([clip], options, output).run(print) == output, 'No Train movie')
    with av.open(str(output)) as media:
        stream = media.streams.video[0]
        require((stream.width, stream.height, stream.average_rate) == (1920, 1080, 120), 'Wrong backbuffer')
        require(sum(1 for _ in media.decode(stream)) == 120, 'Unexpected Train frame count')
    print('Verified 1080p120 Train launch', index)


def profiles(core, engine, folder, stock):
    """Real encodes, including classic arrows and an independent MOV review."""
    import av
    from tricksurf import config, project

    dust = core.Clip(
        'de_dust2',
        stock / 'dust compressed.replay',
        dict(range='full', title='Profile test', player='Zoë'),
    )
    train_clip = core.Clip('de_train', stock / 'train.replay', dict(range='full', title='Train'))
    base = dict(
        engine.DEFAULTS,
        size='720p',
        samples=2,
        fps=60,
        fade=0,
        hdr_percent=50,
        preset='ultrafast',
        crf=15,
        audio_enabled=True,
    )
    h264 = dict(
        base,
        video_encoder='libx264_444',
        video_x264_intra=True,
        velo_style='classic',
        velo_align='-90 80',
        velo_font_size=44,
        velo_fps=15,
        velo_color='110 255 80 255',
        velo_border_size=1,
        input_active_color='255 100 202 255',
        input_style='arrows',
        input_align='72 70',
        key_scale=110,
    )
    dnx = dict(
        base,
        video_encoder='dnxhr',
        video_dnxhr_profile='sq',
        velo_fps=24,
        velo_font_weight='black',
        velo_font_style='italic',
        velo_font_size=38,
        velo_align='0 -50',
        velo_shadow_offset=2,
        velo_color='255 150 60 255',
        input_align='-75 45',
        input_active_color='20 250 20 255',
    )
    for options, clips, codec, pixels in [
        (h264, [dust, train_clip], 'h264', 'yuv444p'),
        (dnx, [dust], 'dnxhd', 'yuv422p'),
    ]:
        target = folder / ('profile-' + codec + config.suffix(options))
        profile = config.profile_text(options)
        restored = config.import_profile(profile, engine.DEFAULTS)
        require(config.profile(restored) == config.profile(options), 'Profile round trip failed')
        require(engine.Engine(clips, restored, target).run(print) == target, 'Profile capture failed')
        with av.open(str(target)) as media:
            stream = media.streams.video[0]
            require((stream.name, stream.format.name) == (codec, pixels), 'Wrong codec or chroma')
            require(
                (stream.width, stream.height, stream.average_rate) == (1280, 720, 60), 'Wrong movie format'
            )
            count = 0
            for frame in media.decode(video=0):
                require(frame.key_frame, 'Expected a keyframe for every movie frame')
                if codec == 'h264' and count == 33:
                    # Keep the Jump/Duck labels outside the tested rectangle. On
                    # Proton an opacity mask could draw text but lose every arrow.
                    rgb = frame.reformat(format='rgb24')
                    plane = rgb.planes[0]
                    data = bytes(plane)
                    pressed = 0
                    for y in range(426, 560):
                        for x in range(914, 1117):
                            i = y * plane.line_size + x * 3
                            r, g, b = data[i : i + 3]
                            pressed += r > 185 and r - g > 65 and b - g > 40
                    require(pressed > 100, f'Missing pressed direction arrows ({pressed} pixels)')
                count += 1
            require(count == 60 * len(clips), f'Unexpected {codec} duration')
        with av.open(str(target)) as media:
            stream = media.streams.audio[0]
            samples = sum(frame.samples for frame in media.decode(audio=0))
            require(stream.name == 'aac' and stream.channels == 2, 'Wrong audio format')
            require(abs(samples / stream.rate - len(clips)) < 0.1, 'Unexpected audio duration')
        if codec == 'dnxhd':
            copy = folder / 'reviewed.mov'
            require(project.publish_copy(target, copy, threading.Event()), 'MOV export cancelled')
            with target.open('rb') as src, copy.open('rb') as dst:
                require(
                    hashlib.file_digest(src, 'sha256').digest()
                    == hashlib.file_digest(dst, 'sha256').digest(),
                    'Reviewed MOV bytes changed',
                )
        print('Verified profile', codec, pixels, count, 'keyframes, stereo AAC and publication')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', type=Path, help='Extracted app directory')
    parser.add_argument('game', type=Path, help='CS:S installation to use and register the replay camera in')
    parser.add_argument('output', type=Path, help='New output directory for logs and movies')
    parser.add_argument('--train-runs', type=int, default=1)
    parser.add_argument(
        '--profiles', action='store_true', help='Also test H.264 4:4:4, DNxHR, arrows and AAC'
    )
    args = parser.parse_args()
    app, game, output = (p.resolve() for p in (args.app, args.game, args.output))
    require(args.train_runs >= 0, 'Expected a nonnegative run count')
    require((game / 'cstrike_win64.exe').is_file(), 'Expected the Windows x64 game')
    require(
        (app / 'svr_launcher64.exe').is_file() and (app / 'tricksurf/engine.py').is_file(),
        'Expected an extracted app',
    )
    sys.path.insert(0, str(app))
    if os.name != 'nt':
        sys.path.insert(1, str(app / 'build/editor-linux'))
    from tricksurf import core, engine, project

    # The packaged Windows interpreter omits the script directory from sys.path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from stock_fixtures import write_stock_fixtures

    require(core.RUNTIME == app, 'Wrong renderer root')
    output.mkdir(parents=True)
    stock = write_stock_fixtures(output)
    clips, _, settings, _, _ = project.load_project(stock / 'timing.svrproject')
    require([c.enabled for c in clips] == [True, True, True, False], 'Wrong timing fixture')
    authored = engine.DEFAULTS | settings
    opts = dict(authored, size='720p', samples=2, preset='ultrafast', crf=0, fade=0)
    rec = core.Recording(clips[0])
    stage = engine.stage

    def isolated_stage(folder, options):
        # Pin only the throwaway session to the explicit installation, including
        # when a second Steam library has its own version of the same game.
        stage(folder, options)
        ini = folder / 'data/games/cstrike_steam.ini'
        path = str(game / 'cstrike_win64.exe')
        if os.name != 'nt':
            path = 'Z:' + path.replace('/', '\\')
        text = re.sub(r'(?m)^(?:steam|other)_path=.*\n?', '', ini.read_text(encoding='utf-8'))
        ini.write_text(text.rstrip() + '\nother_path=' + path + '\n', encoding='utf-8')

    print('Writing logs and movies to', output, flush=True)
    with (
        patch.object(core, 'find_game', return_value=game),
        patch.object(engine, 'stage', isolated_stage),
        patch.object(engine, 'DIAGNOSTICS', output / 'sessions'),
    ):
        samples = live(engine, clips[0], rec, opts)
        movie(engine, project, clips[0], rec, opts, output, samples)
        for late in (False, True):
            cancel(engine, clips[0], opts, output, late)
        for index in range(1, args.train_runs + 1):
            train(engine, clips[2], authored, output, index)
        if args.profiles:
            profiles(core, engine, output, stock)


if __name__ == '__main__':
    main()
