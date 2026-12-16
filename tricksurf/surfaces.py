"""Resolve the static, camera-independent part of a textured Source scene."""
from dataclasses import dataclass
import hashlib
import io
import math
import re
import struct

from tricksurf import core, scene


def number(value, default):
    try:
        n = float(value)
        return n if math.isfinite(n) and abs(n) < 1e7 else default
    except (TypeError, ValueError):
        return default


def color(value, default=(1., 1., 1.)):
    if not value:
        return default
    parts = value.strip(' []{}').split()
    if len(parts) == 1:
        parts *= 3
    if len(parts) < 3:
        return default
    divisor = 255 if '{' in value else 1
    return tuple(number(v, 1.) / divisor for v in parts[:3])


def uv_transform(value):
    """VMT's center, scale, rotation in degrees, then translation."""
    parts = value.lower().split()

    def arg(key, offset, default):
        try:
            return number(parts[parts.index(key) + offset], default)
        except (ValueError, IndexError):
            return default

    x, y = arg('center', 1, .5), arg('center', 2, .5)
    sx, sy = arg('scale', 1, 1.), arg('scale', 2, 1.)
    a = math.radians(arg('rotate', 1, 0.))
    c, s = math.cos(a), math.sin(a)
    return ((sx*c, -sy*s, x - x*sx*c + y*sy*s + arg('translate', 1, 0.)),
            (sx*s, sy*c, y - x*sx*s - y*sy*c + arg('translate', 2, 0.)))


def fog_settings(data):
    for item in scene.lump(data, 0, 1).decode('latin1').lower().split('}'):
        if '"env_fog_controller"' not in item:
            continue
        fields = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', item))
        if fields.get('fogenable') == '1':
            low = number(fields.get('fogstart'), 0)
            high = max(low + 1., number(fields.get('fogend'), 10000))
            density = number(fields.get('fogmaxdensity'), 1.)
            return (low, high, density), color('{' + fields.get('fogcolor', '255 255 255') + '}')
    return (0., 1., 0.), (0., 0., 0.)


@dataclass(frozen=True)
class Surface:
    base: str
    second: str
    tint: tuple
    transform: tuple
    effects: tuple
    transparent: bool
    additive: bool
    reflection: tuple
    detail: str
    detail_params: tuple
    environment: str
    bump: str
    mask: str
    modulate: bool


def surface(mat, texture):
    shader = mat.get('shader', '').lower()
    if mat.get('%compilenodraw') == '1':
        return None
    modulate = shader in ('decalmodulate', 'modulate')
    water = shader in ('water', 'refract')
    base = texture(mat.get('$basetexture', ''))
    second = texture(mat.get('$basetexture2', ''))
    multiplier = mat.get('$color') or mat.get('$color2')
    tint = color(multiplier)
    if multiplier and '{' not in multiplier:
        # Bracket and scalar multipliers are linear, the viewport shades in display space.
        tint = tuple(max(0., k)**(1./2.2) for k in tint)
    alpha = number(mat.get('$alpha'), 1.)
    additive = mat.get('$additive') == '1'
    transparent = alpha < 1. or mat.get('$translucent') == '1' or additive or water or modulate
    if water:
        tint = color(mat.get('$fogcolor') or mat.get('$refracttint'), (.22, .55, .68))
        alpha *= .58
    mask = number(mat.get('$alphatestreference'), .5) if mat.get('$alphatest') == '1' else 0.
    env = color(mat.get('$envmaptint')) if mat.get('$envmap') or water else (0., 0., 0.)
    effects = (mask, float(shader.startswith('unlit') or modulate), float(mat.get('$selfillum') == '1'), float(water))
    return Surface(base, second, (*tint, alpha), uv_transform(mat.get('$basetexturetransform', '')),
                   effects, transparent, additive, env,
                   mat.get('$detail', ''), (number(mat.get('$detailscale'), 4.), number(mat.get('$detailblendfactor'), 1.)),
                   mat.get('$envmap', ''), mat.get('$bumpmap') or mat.get('$normalmap', ''),
                   mat.get('$envmapmask', ''), modulate)


SKY_SIDES = ('rt', 'lf', 'bk', 'ft', 'up', 'dn')
SKY_MATERIAL = 'tools/toolsskybox'

# Fixed display gains for the catalog revisions. Trim the largest differences
# against the clean 720p tour, with conservative limits so moving the camera
# never makes exposure pump or copies the game's temporary fade to black.
EXPOSURE = {
    'tsurf_appreciation_b09': .80,
    'tsurf_concretejungle_b16': 1.42,
    'tsurf_innovation_b01': 1.25,
    'tsurf_japan_ptad_b05': .69,
    'tsurf_parc_colore_b06': 1.20,
    'tsurf_shimmer_b01': 1.10,
    'tsurf_ski_2_gxds06_fix': 1.06,
    'tsurf_strafes_b02': 1.08,
}


@dataclass
class World:
    mesh: object
    materials: dict
    images: dict
    sky: tuple
    fog: tuple
    missing: tuple
    exposure: float = 1.

    @property
    def size(self):
        return (sum(batch.nbytes for batch in self.mesh.batches.values()) + self.mesh.lightmap.nbytes
                + sum(len(pixels) for _, _, pixels in self.images.values()))


def load_world(stem, *, cached_only=False, cancelled=lambda: False):
    """Run on a worker. Only verified catalog inputs reach the detailed decoders."""
    from tricksurf import assets

    entry = next((v for v in core.CATALOG.values() if v['bsp'] == stem), None)
    if not entry:
        raise ValueError('Detailed preview requires a catalogued map.')
    if cached_only or assets.cached_bsp(stem):
        store = assets.AssetStore(stem)
    else:
        store = assets.AssetStore(stem, data=scene.map_data(stem))
    with store:
        return prepare(store, entry, cancelled)


def cubemap(store, name):
    """Stack the six VTF sides vertically for use with the same projection as the sky."""
    from srctools.vtf import VTF, CubeSide

    raw = store.read('materials/' + name + '.vtf')
    width, height, _, frames = struct.unpack_from('<HHIH', raw, 16)
    if width != height or not 0 < width <= 512 or frames != 1:
        raise ValueError('Invalid reflection map dimensions')
    image = VTF.read(io.BytesIO(raw))
    return width, height*6, b''.join(bytes(memoryview(image.get(side=CubeSide(i)))) for i in range(6))


def prepare(store, entry, cancelled):
    from tricksurf import mesh

    data = store.data
    if hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ValueError('Cached BSP differs from the verified map.')
    geometry = mesh.build(data, store.read, material=store.material)
    images, materials, missing, skipped = {}, {}, set(), set()

    def texture(name):
        key = name.lower().replace('\\', '/').strip()
        if not key or key.startswith('_rt_') or key in missing:
            return ''
        if key not in images:
            try:
                image = store.texture(key, max_size=1024 if key.startswith('skybox/') else 512)
            except (ValueError, OSError, NotImplementedError):
                image = None
            if not image:
                missing.add(key)
                return ''
            images[key] = image
        return key

    for key in geometry.batches:
        if cancelled():
            raise InterruptedError('Preview superseded')
        if key == SKY_MATERIAL:
            continue
        mat = store.material(key)
        if not mat:
            missing.add(key + '.vmt')
        item = materials[key] = surface(mat, texture)
        if not item:
            continue
        for name in (item.detail, item.environment, item.bump if item.environment or item.effects[3] else '', item.mask):
            if not name or name in skipped or name in images or name.lower() == 'env_cubemap':
                continue
            try:
                if name == item.environment:
                    result = cubemap(store, name.lower().replace('\\', '/'))
                else:
                    result = store.texture(name, max_size=512)
            except (ValueError, OSError, LookupError, NotImplementedError, struct.error):
                result = None
            if result:
                images[name] = result
            else:
                skipped.add(name)
    sky = []
    for side in SKY_SIDES:
        key = 'skybox/' + geometry.sky.lower() + side
        sky.append(texture(store.material(key).get('$basetexture', key)))
    return World(geometry, materials, images, tuple(sky), fog_settings(data), tuple(sorted(missing)),
                 EXPOSURE.get(entry['bsp'], 1.))
