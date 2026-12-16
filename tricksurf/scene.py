"""Read Source BSP world surfaces for the desktop replay preview."""
from array import array
import bz2
import ctypes as C
from functools import lru_cache
import hashlib
import lzma
import math
import re
import struct

from tricksurf import maps
from tricksurf.core import CATALOG, check_map, find_game, native


def map_data(stem):
    name = check_map(stem) + '.bsp'
    entry = next((e for e in CATALOG.values() if e['bsp'] == stem), None)
    if entry:
        from tricksurf.assets import cached_bsp
        cached = cached_bsp(stem)
        if cached and maps.file_matches(cached, entry):
            return cached.read_bytes()
    try:
        root = find_game() / 'cstrike'
    except (OSError, ValueError):
        root = None
    if root:
        for path in [root / 'maps' / name, *(root / 'custom').glob('*/maps/'+name)]:
            if path.is_file() and (not entry or maps.file_matches(path, entry)):
                return path.read_bytes()
    archive = maps.MAPS / (name + '.bz2')
    if entry and archive.is_file():
        with bz2.open(archive, 'rb') as f:
            data = f.read(entry['size'] + 1)
        if hashlib.sha256(data).hexdigest() == entry['sha256']:
            return data
        raise ValueError('Map archive failed verification.')
    raise FileNotFoundError(f'{name} missing. Install it in CS:S to preview in 3D.')


def lump(data, index, stride):
    offset, size, _, unpacked = struct.unpack_from('<4I', data, 8+index*16)
    if offset + size > len(data) or max(size, unpacked) > 64*1024**2:
        raise ValueError('Invalid BSP section length')
    block = data[offset:offset+size]
    if unpacked:
        # VBSP prefixes the five LZMA properties with its own two lengths.
        tag, length, packed = struct.unpack_from('<4sII', block)
        if tag != b'LZMA' or length != unpacked or packed + 17 > len(block):
            raise ValueError('Invalid compressed BSP section')
        stream = block[12:17] + struct.pack('<Q', length) + block[17:17+packed]
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=128*1024**2)
        block = decoder.decompress(stream, max_length=length+1)
        if len(block) != length:
            raise ValueError('Truncated BSP section')
    if len(block) % stride:
        raise ValueError('Unexpected BSP format')
    return block


def material_color(normal, reflectance, flags):
    if flags & 8:  # warp / water
        return 0x238caa
    x, y, z = normal
    brightness = .68 + .32 * (.45*x - .38*y + .78*z)
    rgb = [min(1, max(.04, v))**.5 for v in reflectance]
    if .04 < abs(z) < .97:  # highlight the inclined surf ramps
        rgb = [rgb[0]*.55, rgb[1]*1.1, rgb[2]*1.28]
    return sum(max(0, min(255, int((35 + v * 220)*brightness + k*9))) << (16-k*8)
               for k, v in enumerate(rgb))


def brush_faces(data, face_count, extra=()):
    """Include visible inline brush models at their authored origins, excluding triggers."""
    models = list(struct.iter_unpack('<9f3i', lump(data, 14, 48)))
    instances = {0: (0., 0., 0.)}
    for entity in lump(data, 0, 1).decode('ascii', 'ignore').split('}'):
        if '"model" "*' not in entity:
            continue
        pairs = dict(re.findall(r'"([^"]+)"\s*"([^"]*)"', entity))
        if pairs.get('classname') not in ('func_brush', 'func_illusionary', 'func_wall', 'func_detail',
                                          'func_door', 'func_breakable', *extra) or pairs.get('StartDisabled') == '1':
            continue
        model = pairs.get('model', '')
        if model.startswith('*') and model[1:].isdigit():
            origin = tuple(map(float, pairs.get('origin', '0 0 0').split()))
            if len(origin) == 3 and all(math.isfinite(v) and abs(v) < 1e6 for v in origin):
                instances[int(model[1:])] = origin
    seen = set()
    for index, origin in instances.items():
        first, count = models[index][-2:]
        if first < 0 or count < 0 or first + count > face_count:
            raise ValueError('Invalid BSP model')
        translated = {}
        for i in range(first, first+count):
            if i in seen:
                raise ValueError('Overlapping BSP models')
            seen.add(i)
            yield i, origin if index else None, translated


class Scene:
    def __init__(self, data):
        if data[:4] != b'VBSP' or len(data) < 1036:
            raise ValueError('Expected a Source BSP')
        self.vertices = array('f', lump(data, 3, 12))
        if any(not math.isfinite(v) or abs(v) > 1e6 for v in self.vertices):
            raise ValueError('Invalid map vertex')
        planes = lump(data, 1, 20)
        materials = lump(data, 2, 32)
        textures = lump(data, 6, 72)
        faces = lump(data, 7, 56) or lump(data, 58, 56)
        edges = array('H', lump(data, 12, 4))
        surf = array('i', lump(data, 13, 4))
        lights = lump(data, 8, 4) or lump(data, 53, 4)
        vertex_count = len(self.vertices)//3
        self.triangles = array('I')
        for i, origin, translated in brush_faces(data, len(faces)//56):
            plane, side, _, start, n, texture = struct.unpack_from('<HBBihh', faces, i*56)
            if texture < 0 or n < 3:
                continue
            flags, material = struct.unpack_from('<Ii', textures, texture*72+64)
            if flags & (0x2 | 0x4 | 0x80 | 0x100 | 0x200) or material < 0:
                continue  # sky, nodraw, hint, skip
            normal = struct.unpack_from('<3f', planes, plane*20)
            if side:
                normal = [-a for a in normal]
            reflectance = struct.unpack_from('<3f', materials, material*32)
            # Average a few baked light samples rather than loading the game's material system.
            offset, _, _, sx, sy = struct.unpack_from('<i4x4i', faces, i*56+20)
            samples = (sx+1)*(sy+1)
            if offset >= 0 and samples > 0 and offset+4*samples <= len(lights):
                total = [0., 0., 0.]
                for j in range(4):
                    r, g, b, exponent = struct.unpack_from('<BBBb', lights, offset+4*((samples-1)*j//3))
                    energy = 2.**exponent
                    total[0] += r*energy
                    total[1] += g*energy
                    total[2] += b*energy
                reflectance = [v*min(2., .15+light/310) for v, light in zip(reflectance, total)]
            color = material_color(normal, reflectance, flags)
            if start < 0 or start+n > len(surf) or len(self.triangles) > 4000000:
                raise ValueError('Invalid BSP surface')
            points = [edges[abs(e)*2 + (e < 0)] for e in surf[start:start+n]]
            if max(points) >= vertex_count:
                raise ValueError('Invalid BSP edge')
            if origin:
                for j, vertex in enumerate(points):
                    if vertex not in translated:
                        translated[vertex] = len(self.vertices)//3
                        self.vertices.extend(self.vertices[vertex*3+k]+origin[k] for k in range(3))
                    points[j] = translated[vertex]
            for j in range(2, n):
                self.triangles.extend((points[0], points[j-1], points[j], color))
        if not self.triangles:
            raise ValueError('No preview geometry in this BSP')

    def draw(self, pose, fov, width, height):
        buffer = bytearray(width*height*4)
        if not native().preview_draw(C.addressof(C.c_char.from_buffer(buffer)), width, height,
                                     self.vertices.buffer_info()[0], len(self.vertices)//3,
                                     self.triangles.buffer_info()[0], len(self.triangles)//4,
                                     pose.eye, pose.pitch, pose.yaw, fov or 90):
            raise ValueError('Could not draw this camera pose')
        return buffer


@lru_cache(maxsize=3)
def load_scene(stem):
    return Scene(map_data(stem))
