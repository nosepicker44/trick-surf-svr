"""Translate the flat SVR INIs to Studio settings. Never execute text from a project."""

import hashlib
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid

from tricksurf.storage import publish_new
from tricksurf.themes import DEFAULT_THEME, THEMES

BASE_PROFILE = 'profiles/default.ini'
TRICKSURF_PROFILE = 'profiles/tricksurf.ini'
PROFILE_FILES = (BASE_PROFILE, TRICKSURF_PROFILE)
GAME_FILE = 'games/cstrike_steam.ini'
OTHER_GAMES = ('games/csgo_steam.ini', 'games/tf2_steam.ini')
START = 'cfg/svr_movie_start.cfg'
END = 'cfg/svr_movie_end.cfg'
START_USER = 'cfg/svr_movie_start_user.cfg'
END_USER = 'cfg/svr_movie_end_user.cfg'
COMMAND_FILES = (GAME_FILE, START, START_USER, END, END_USER)
EDITABLE = (*PROFILE_FILES, GAME_FILE, *OTHER_GAMES, START_USER, END_USER)

MODES = {
    '1080p · supersampled': (2560, 1440, True),
    '1080p': (1920, 1080, False),
    '1440p': (2560, 1440, False),
    '720p': (1280, 720, False),
}
PRESETS = ('ultrafast', 'superfast', 'veryfast', 'faster', 'fast', 'medium', 'slow', 'slower', 'veryslow')
ENCODERS = {'libx264': 'H.264 · 4:2:0', 'libx264_444': 'H.264 · 4:4:4', 'dnxhr': 'DNxHR · 4:2:2'}
WEIGHTS = (
    'thin',
    'extralight',
    'light',
    'semilight',
    'normal',
    'medium',
    'semibold',
    'bold',
    'extrabold',
    'black',
    'extrablack',
)
# Studio keeps these settings with the cut list. Keys added after the first
# project format are also the migration defaults for older queued renders.
ADVANCED = dict(
    video_encoder='libx264',
    video_x264_intra=False,
    video_dnxhr_profile='hq',
    audio_enabled=False,
    velo_style='tricksurf',
    velo_font='Arial',
    velo_font_size=28,
    velo_font_style='normal',
    velo_font_weight='semibold',
    velo_align='-100 100',
    velo_anchor='right',
    velo_fps=0,
    velo_color='255 255 255 255',
    velo_border_color='0 0 0 255',
    velo_border_size=0,
    velo_shadow_offset=0,
    input_style='tricksurf',
    input_align='100 100',
    input_active_color='auto',
    input_inactive_color='218 226 231 255',
)
RENDER_DEFAULTS = dict(
    size=next(iter(MODES)),
    fps=120,
    crf=13,
    preset='fast',
    samples=8,
    exposure=0.32,
    hdr_percent=0,
    fade=240,
    theme=DEFAULT_THEME,
    velocity='xy',
    key_scale=100,
    show_credit=True,
    show_speed=True,
    show_keys=True,
    **ADVANCED,
)
# Live changes to these fields require rebuilding fonts, brushes, or game state.
RESTART = ('size', 'hdr_percent', 'headless') + tuple(
    k for k in ADVANCED if k.startswith(('velo_', 'input_'))
)
CHOICES = dict(
    size=MODES,
    theme=tuple(THEMES),
    velocity=('xy', 'xyz', 'z'),
    preset=PRESETS,
    video_encoder=ENCODERS,
    video_dnxhr_profile=('lb', 'sq', 'hq'),
    velo_style=('classic', 'tricksurf'),
    velo_font_style=('normal', 'italic', 'extraitalic'),
    velo_font_weight=WEIGHTS,
    velo_anchor=('left', 'center', 'right'),
    input_style=('arrows', 'tricksurf'),
)
LIMITS = dict(
    fps=(1, 1000),
    samples=(1, 32),
    crf=(0, 52),
    fade=(0, 2000),
    exposure=(0, 1),
    hdr_percent=(0, 300),
    key_scale=(50, 500),
    velo_fps=(0, 9999),
    velo_font_size=(16, 192),
    velo_border_size=(0, 192),
    velo_shadow_offset=(0, 192),
)
COLORS = ('velo_color', 'velo_border_color', 'input_active_color', 'input_inactive_color')
ALIGNMENTS = ('velo_align', 'input_align')
# Direct bindings. Zero speed refresh means follow the output frame rate.
NATIVE = dict(
    fps='video_fps',
    crf='video_x264_crf',
    preset='video_x264_preset',
    exposure='motion_blur_exposure',
    fade='playlist_fade_ms',
    theme='hud_theme',
    velocity='velo_length',
    key_scale='input_scale',
    show_credit='title_enabled',
    show_speed='velo_enabled',
    show_keys='input_enabled',
    **{k: k for k in ADVANCED},
)
CONTROLLED = frozenset(NATIVE.values()) | {
    'motion_blur_enabled',
    'motion_blur_fps_mult',
    'playlist_downsample',
    'audio_encoder',
    'lagcomp_override',
}


def suffix(options):
    return '.mov' if options.get('video_encoder') == 'dnxhr' else '.mp4'


def movie_settings(options):
    """Inactive codec choices and preferences cannot change an existing review."""
    values = {k: options[k] for k in RENDER_DEFAULTS}
    if values['video_encoder'] == 'dnxhr':
        for key in ('crf', 'preset', 'video_x264_intra'):
            del values[key]
    else:
        del values['video_dnxhr_profile']
    if values['samples'] == 1:
        del values['exposure']
    if not values['velo_border_size'] and not values['velo_shadow_offset']:
        del values['velo_border_color']
    values['velo_fps'] = min(values['velo_fps'] or values['fps'], values['fps'])
    return values


def codec_text(options):
    codec = options.get('video_encoder', 'libx264')
    if codec == 'dnxhr':
        return 'DNxHR ' + options['video_dnxhr_profile'].upper()
    return ENCODERS[codec] + (' · Intra' if options.get('video_x264_intra') else '')


def vector(text, color=False):
    parts = text.split()
    count, low, high = (4, 0, 255) if color else (2, -100, 100)
    if len(parts) != count or not all(
        re.fullmatch(r'[+-]?[0-9]{1,3}', v) and low <= int(v) <= high for v in parts
    ):
        raise ValueError(f'Expected {count} integers in the range {low} to {high}.')
    return tuple(map(int, parts))


def validate_settings(settings):
    """Validate individual fields, including values supplied by a project or journal."""
    for key, value in settings.items():
        if key not in RENDER_DEFAULTS or type(value) is not type(RENDER_DEFAULTS[key]):
            raise ValueError(f'Invalid project setting {key}')
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f'Invalid {key}. Choose from {", ".join(CHOICES[key])}.')
        if key in LIMITS:
            lo, hi = LIMITS[key]
            if not lo <= value <= hi:
                raise ValueError(f'Invalid {key}. Use {lo} to {hi}.')
        if key == 'velo_font' and (
            not value.strip()
            or value != value.strip()
            or len(value.encode('utf-8')) >= 128
            or not value.isprintable()
            or '=' in value
        ):
            raise ValueError('Use a font family name of 1–127 UTF-8 bytes on a single line.')
        if key in ALIGNMENTS or key in COLORS:
            if key == 'input_active_color' and value == 'auto':
                continue
            try:
                canonical = ' '.join(map(str, vector(value, key in COLORS)))
            except ValueError as exc:
                raise ValueError(f'{key} — {exc}') from exc
            if canonical != value:
                raise ValueError(f'Invalid {key}. Separate numbers with a single space.')


def check_combination(settings):
    if settings['velo_border_size'] and settings['velo_shadow_offset']:
        raise ValueError('Choose either a speed border or a shadow. Set the other size to zero.')
    if settings['samples'] == 1 and MODES[settings['size']][2]:
        raise ValueError('Supersampling needs at least two samples. Choose regular 1080p to disable blur.')


def resolve_conflicts(settings, warnings=None):
    """Keep offline startup possible if two layers set incompatible defaults."""
    if settings['velo_border_size'] and settings['velo_shadow_offset']:
        if warnings is not None:
            warnings.append('Speed border and shadow are both set. Using the border.')
        settings['velo_shadow_offset'] = 0
    if settings['samples'] == 1 and MODES[settings['size']][2]:
        if warnings is not None:
            warnings.append('Supersampling needs motion blur. Using native 1440p.')
        settings['size'] = '1440p'


def profile(options):
    """Complete, validated effective profile for a playlist, including inherited options."""
    opts = RENDER_DEFAULTS | {k: options[k] for k in RENDER_DEFAULTS if k in options}
    validate_settings(opts)
    values = {name: int(opts[k]) if type(opts[k]) is bool else opts[k] for k, name in NATIVE.items()}
    values.update(
        motion_blur_enabled=int(opts['samples'] > 1),
        motion_blur_fps_mult=max(2, opts['samples']),
        playlist_downsample=int(MODES[opts['size']][2]),
        velo_fps=opts['velo_fps'] or opts['fps'],
        audio_encoder='aac',
        lagcomp_override=0,
    )
    # Native theme selection is signalled by the absence of this override.
    if opts['input_active_color'] == 'auto':
        del values['input_active_color']
    return values


def profile_text(options):
    """Keep the display mode and game-side HDR scale round-trippable as SVR comments."""
    values = profile(options)
    return (
        '# TrickSurf Studio · SVR playlist profile\n'
        + studio_comments(options)
        + ''.join(f'{k}={v}\n' for k, v in values.items())
    )


def studio_comments(options):
    return ''.join(
        f'# studio_{key}={options.get(key, RENDER_DEFAULTS[key])}\n' for key in ('size', 'hdr_percent')
    )


def read_studio_comments(text, values):
    """Only these two typed fields may be supplied via profile comments."""
    for key, raw in re.findall(r'(?m)^# studio_(size|hdr_percent)=([^\r\n]*)', text):
        value = decode_value(key, raw)
        if key == 'size':
            # A changed native downsample switch takes priority over a stale comment.
            if MODES[value][2] != MODES[values['size']][2]:
                continue
        values[key] = value


def render_profile(text, options, *, local=False):
    """Replace controlled lines in place. Keep comments and unrelated settings."""
    values = profile(options)
    if local:
        # This setting is for demo playback only. Preserve it on disk.
        del values['lagcomp_override']
    kept = []
    for line in text.splitlines():
        key = line.partition('=')[0].strip().lower()
        if key in ('# studio_size', '# studio_hdr_percent'):
            continue
        if key not in CONTROLLED or (local and key == 'lagcomp_override'):
            kept.append(line)
        elif key in values:
            kept.append(f'{key}={values.pop(key)}')
        # Drop stale duplicates and any formerly fixed color set to Auto.
    if values:
        kept.extend(['', '# Additional TrickSurf Studio settings'])
        kept.extend(f'{k}={v}' for k, v in values.items())
    return '\n'.join(kept) + '\n' + studio_comments(options)


def parse_ini(text, strict=True):
    result = {}
    for n, raw in enumerate(text.lstrip('\ufeff').splitlines(), 1):
        if strict and ('\0' in raw or len(raw.encode('utf-8')) >= 8192):
            raise ValueError(f'Line {n} — use a shorter line of plain text.')
        if not raw.strip() or raw.lstrip().startswith('#'):
            continue
        name, sep, value = raw.lstrip().partition('=')
        key = name.strip().lower()
        if not sep or not re.fullmatch('[a-z0-9_]+', key) or not value.strip():
            if strict:
                raise ValueError(f'Line {n} — expected key=value or a # comment.')
            continue
        if strict and (key in result or name != name.strip() or value != value.strip()):
            raise ValueError(f'Line {n} — duplicate {key} or unwanted spaces around the value.')
        # svr_ini_section_find_kv returns the first match, ignoring case.
        result.setdefault(key, value.strip())
    return result


def boolean(value):
    if value not in ('0', '1'):
        raise ValueError('Expected 0 or 1.')
    return value == '1'


def integer(value):
    if not re.fullmatch(r'[+-]?[0-9]{1,10}', value):
        raise ValueError('Expected a whole number.')
    return int(value)


def decode_value(key, text):
    default = RENDER_DEFAULTS[key]
    if isinstance(default, bool):
        value = boolean(text)
    elif type(default) is int:
        value = integer(text)
    elif type(default) is float:
        value = float(text)
    elif key in ALIGNMENTS or key in COLORS:
        value = ' '.join(map(str, vector(text, key in COLORS)))
    elif key in CHOICES:
        value = text.lower()
    else:
        value = text
    if key == 'velo_fps' and value == 0:
        raise ValueError('Use at least 1 update per second.')
    validate_settings({key: value})
    return value


def read_ini_options(values, seed=None, *, strict=True, warnings=None, dimensions=None):
    """Resolve native option combinations to one set of Studio controls."""
    opts = RENDER_DEFAULTS | (seed or {})

    def error(name, exc):
        msg = f'{name} — {exc}'
        if strict:
            raise ValueError(msg) from exc
        if warnings is not None:
            warnings.append(msg)

    if 'hud_theme' in values and 'input_active_color' not in values:
        opts['input_active_color'] = 'auto'
    for key, native in NATIVE.items():
        if native not in values:
            continue
        try:
            opts[key] = decode_value(key, values[native])
        except ValueError as exc:
            error(native, exc)
    if 'velo_fps' in values and opts['velo_fps'] == opts['fps']:
        opts['velo_fps'] = 0
    for native in (
        'audio_encoder',
        'lagcomp_override',
        'motion_blur_enabled',
        'motion_blur_fps_mult',
        'playlist_downsample',
    ):
        if native not in values:
            continue
        value = values[native]
        try:
            if native == 'audio_encoder' and value.lower() != 'aac':
                raise ValueError('Only AAC is available.')
            if native == 'lagcomp_override' and not 0 <= float(value) <= 0.2:
                raise ValueError('Use 0 to 0.2 seconds for demos.')
            if native == 'motion_blur_enabled' and not boolean(value):
                opts['samples'] = 1
            if native == 'motion_blur_fps_mult':
                factor = integer(value)
                if factor < 2:
                    raise ValueError('Use at least 2.')
                if values.get('motion_blur_enabled') != '0':
                    if factor > 32:
                        raise ValueError('Studio supports at most 32 samples per frame.')
                    opts['samples'] = factor
            if native == 'motion_blur_enabled' and value == '1' and opts['samples'] == 1:
                opts['samples'] = RENDER_DEFAULTS['samples']
            if native == 'playlist_downsample':
                enabled = boolean(value)
                if enabled:
                    opts['size'] = next(iter(MODES))
                elif MODES[opts['size']][2]:
                    opts['size'] = '1440p'
        except ValueError as exc:
            error(native, exc)
    if dimensions:
        downsample = MODES[opts['size']][2] and dimensions == (2560, 1440)
        size = next((k for k, m in MODES.items() if m == (*dimensions, downsample)), None)
        if size:
            opts['size'] = size
        else:
            error('CS:S resolution', ValueError('Choose a supported Studio resolution.'))
    if strict:
        if opts['samples'] == 1 and 'playlist_downsample' not in values and MODES[opts['size']][2]:
            opts['size'] = '1440p'
        check_combination(opts)
    else:
        resolve_conflicts(opts, warnings)
    return opts


def game_dimensions(args):
    w = re.search(r'(?:^|\s)-(?:w|width)\s+"?(\d{1,6})"?(?=\s|$)', args, re.I)
    h = re.search(r'(?:^|\s)-(?:h|height)\s+"?(\d{1,6})"?(?=\s|$)', args, re.I)
    return (int(w[1]), int(h[1])) if w and h else None


def installed_options(runtime):
    """Layer tricksurf.ini over the native base, with TrickSurf defaults for offline editing."""
    merged, warnings, base = {}, [], None
    dimensions = None
    studio = ''
    for name in (*PROFILE_FILES, GAME_FILE):
        try:
            text = (runtime / 'data' / name).read_text(encoding='utf-8-sig')
            try:
                raw = parse_ini(text)
            except ValueError as exc:
                warnings.append(f'{name} — {exc}')
                raw = parse_ini(text, strict=False)
            if name == GAME_FILE:
                dimensions = game_dimensions(raw.get('args', ''))
                validate_file(name, text)
            else:
                if name == TRICKSURF_PROFILE:
                    if CONTROLLED.isdisjoint(raw):
                        raise ValueError('No recognized TrickSurf profile settings.')
                    studio = text
                else:
                    # A bad override must fall back to the installed base value.
                    base = read_ini_options(raw, strict=False)
                if 'hud_theme' in raw:
                    merged.pop('input_active_color', None)
                merged.update(raw)
        except (OSError, ValueError) as exc:
            warnings.append(f'{name} — {exc}')
            if name == TRICKSURF_PROFILE:
                # The conventional demo profile alone would disable the replay HUD
                # and silently change the movie format to DNxHR.
                merged, base = {}, None
                warnings.append('Using built-in TrickSurf defaults. Restore tricksurf.ini before rendering.')
    result = read_ini_options(merged, base, strict=False, warnings=warnings, dimensions=dimensions)
    try:
        read_studio_comments(studio, result)
    except ValueError as exc:
        warnings.append(f'{TRICKSURF_PROFILE} — {exc}')
    return result, warnings


def import_profile(text, current):
    values = parse_ini(text)
    if not CONTROLLED.intersection(values):
        raise ValueError(
            'No SVR movie profile settings found. Use Import .ini on a cut for replay overrides.'
        )
    unknown = values.keys() - CONTROLLED
    if unknown:
        raise ValueError('Unrecognized SVR profile settings — ' + ', '.join(sorted(unknown)))
    result = read_ini_options(values, current)
    read_studio_comments(text, result)
    return result


def game_executable(info):
    """Return either a Steamapps-relative game path or an absolute local CS:S path."""
    if bool(info.get('steam_path')) == bool(info.get('other_path')):
        raise ValueError('cstrike_steam.ini needs exactly one of steam_path and other_path.')
    relative = 'steam_path' in info
    name = info.get('steam_path') or info['other_path']
    name = name.replace('\\', '/')
    if not relative and os.name != 'nt' and name[:3].lower() == 'z:/':
        name = name[2:]
    path = Path(name)
    if path.name.lower() != 'cstrike_win64.exe' or '..' in path.parts:
        raise ValueError('Point the CS:S game profile at cstrike_win64.exe.')
    if relative:
        if path.is_absolute() or ':' in name:
            raise ValueError('steam_path must be relative to the Steamapps directory.')
    elif (
        not path.is_absolute()
        or len(path.parents) < 3
        or (os.name != 'nt' and not info['other_path'].lower().startswith('z:'))
    ):
        raise ValueError('Use an absolute Windows path for other_path. Under Proton use the Z: drive.')
    return path


def game_args(args, width, height, audio):
    # Keep the native launcher below its 1024-byte command buffer. Studio owns
    # the render surface dimensions and must not request two different sizes.
    if '\0' in args or '\n' in args or '\r' in args:
        raise ValueError('Use a single line for the launch arguments.')
    base = re.sub(
        r'(?<!\S)-(?:w|width|h|height)\s+"?\d+"?(?=\s|$)|(?<!\S)-(?:fullscreen|windowed|noborder|nosound)(?=\s|$)',
        '',
        args,
        flags=re.I,
    ).strip()
    result = f'{base} -windowed -noborder -w {width} -h {height}' + ('' if audio else ' -nosound')
    if len(result.encode()) > 780:
        raise ValueError('Shorten the CS:S launch arguments to fit SVR’s command buffer.')
    return result


def validate_file(name, text):
    if name not in EDITABLE or '\0' in text:
        raise ValueError('Choose an editable Studio configuration file containing plain text.')
    if name.endswith('.cfg'):
        return
    values = parse_ini(text)
    if name in OTHER_GAMES:
        if not values.get('name') or bool(values.get('steam_path')) == bool(values.get('other_path')):
            raise ValueError('Include a game name and exactly one of steam_path and other_path.')
        return
    if name == GAME_FILE:
        if not values.get('name') or not values.get('args'):
            raise ValueError('Include a game name and launch arguments.')
        game_executable(values)
        if not re.search(r'(?:^|\s)-game\s+"?cstrike"?(?:\s|$)', values['args'], re.I):
            raise ValueError('The CS:S launch arguments must include -game cstrike.')
        game_args(values['args'], 2560, 1440, False)
        return
    if not values:
        raise ValueError('Keep at least one setting in this profile.')
    # The conventional profile can contain higher sampling multipliers and
    # unknown keys. Preserve them in the file, even if Studio cannot use them.
    native = values.copy()
    if 'motion_blur_fps_mult' in native:
        factor = integer(native['motion_blur_fps_mult'])
        if not 2 <= factor <= 2147483647:
            raise ValueError('A motion blur multiplier must be at least 2.')
        if name == BASE_PROFILE:
            native.pop('motion_blur_fps_mult')
    read_studio_comments(text, read_ini_options(native))


def original_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def command_digest(runtime):
    digest = hashlib.sha256()
    for name in COMMAND_FILES:
        data = original_bytes(runtime / 'data' / name)
        digest.update(name.encode())
        digest.update(hashlib.sha256(data).digest() if data is not None else b'-')
    return digest.hexdigest()


def edit_bytes(text, original):
    """Retain the existing byte-order mark, line ending style and final newline."""
    original = original or b''
    eol = '\r\n' if b'\r\n' in original else '\n'
    prefix = b'\xef\xbb\xbf' if original.startswith(b'\xef\xbb\xbf') else b''
    return prefix + text.replace('\r\n', '\n').replace('\n', eol).encode('utf-8')


def save_file(path, content, expected):
    """Edit one explicitly selected local file. Never silently discard an external edit."""
    if path.is_symlink() or original_bytes(path) != expected:
        raise ValueError(f'{path.name} changed on disk or is a link. Reopen it before saving.')
    if expected == content:
        return None
    backup = None
    out = tempfile.NamedTemporaryFile(dir=path.parent, prefix='.svr-', suffix='.tmp', delete=False)
    stage = Path(out.name)
    try:
        with out:
            out.write(content)
            out.flush()
            os.fsync(out.fileno())
        if expected is not None:
            if os.name != 'nt':
                stage.chmod(stat.S_IMODE(path.stat().st_mode) & 0o777)
            backup = path.with_name(f'{path.name}.{uuid.uuid4().hex[:10]}.bak')
            with backup.open('xb') as old:
                old.write(expected)
                old.flush()
                os.fsync(old.fileno())
        if original_bytes(path) != expected or path.is_symlink():
            raise ValueError(f'{path.name} changed during save. Reopen the file.')
        if expected is None:
            publish_new(stage, path)
        else:
            os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)
    return backup
