"""CS:S static instances, LOD0 studio meshes and their compiled lighting.

The BSP 20 version of sprp 10 stores SDK lightmap flags at byte 64. Its
layout differs from BSP 21's version 10. See SourceUtils/ValveBsp/StaticProps,
ValveVertexFile, ValveTriangleFile and ValveVertexLightingFile for reference.
"""

from dataclasses import dataclass
from itertools import chain
import lzma
import re
import struct

import numpy as np

from tricksurf.scene import lump


@dataclass(frozen=True)
class Prop:
    model: str
    origin: tuple
    angles: tuple
    flags: int
    skin: int
    lighting_origin: tuple
    leaves: np.ndarray | None
    scale: float = 1.


def _uint(data, at):
    return struct.unpack_from('<I', data, at)[0]


def _sprp(data):
    """Read the game lump by its own LZMA length, including the last byte."""
    start, size = struct.unpack_from('<II', data, 8 + 35 * 16)
    if not size:
        return b''
    end = start + size
    if end > len(data) or size < 4 or data[:8] != b'VBSP\x14\0\0\0':
        raise ValueError('Expected BSP 20 game data')
    count = _uint(data, start)
    if 4 + count * 16 > size or count > 256:
        raise ValueError('Invalid BSP game lump directory')
    for i in range(count):
        key, flags, version, offset, length = struct.unpack_from('<4sHHII', data, start + 4 + i * 16)
        if key != b'prps' or not length:
            continue
        if version != 10 or length > 64 << 20 or not start + 4 + count * 16 <= offset < end:
            raise ValueError('Invalid or unsupported static props')
        if not flags & 1:
            if offset + length > end:
                raise ValueError('Truncated static props')
            return data[offset:offset + length]
        tag, expected, packed = struct.unpack_from('<4sII', data, offset)
        last = offset + 17 + packed
        if tag != b'LZMA' or length != expected or last > end:
            raise ValueError('Invalid compressed static prop length')
        stream = data[offset + 12:offset + 17] + struct.pack('<Q', length) + data[offset + 17:last]
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=128 << 20)
        raw = decoder.decompress(stream, max_length=length + 1)
        if len(raw) != length:
            raise ValueError('Incomplete static prop data')
        return raw
    return b''


def _path(value):
    name = value.decode('cp1252', 'replace').replace('\\', '/').strip('/').lower()
    pieces = name.split('/')
    if '..' in pieces or ':' in name:
        raise ValueError('Invalid studio asset name')
    return '/'.join(p for p in pieces if p and p != '.')


def instances(data):
    """Iterate in BSP order so instance numbers match sp_<number>.vhv."""
    raw = _sprp(data)
    if not raw:
        return
    num = _uint(raw, 0)
    at = 4 + num * 128
    if num > 65536 or at + 4 > len(raw):
        raise ValueError('Invalid model dictionary')
    names = [_path(raw[i:i+128].partition(b'\0')[0]) for i in range(4, at, 128)]
    leaves = np.frombuffer(raw, '<u2', _uint(raw, at), at + 4)
    at += 4 + leaves.nbytes
    count = _uint(raw, at)
    at += 4
    if count > 65536 or at + 72 * count != len(raw):
        raise ValueError('Expected BSP 20 static prop records')
    for i in range(at, len(raw), 72):
        model, first, n, skin = struct.unpack_from('<3H2xi', raw, i + 24)
        flags = _uint(raw, i + 64)
        origin = struct.unpack_from('<3f', raw, i)
        angles = struct.unpack_from('<3f', raw, i + 12)
        lighting = struct.unpack_from('<3f', raw, i + 44) if flags & 2 else origin
        if model >= num or first + n > len(leaves) or not names[model].endswith('.mdl'):
            raise ValueError('Invalid static prop reference')
        if not all(abs(v) <= 1e6 for v in (*origin, *angles, *lighting)):
            raise ValueError('Invalid static prop transform')
        yield Prop(names[model], origin, angles, flags, skin, lighting, leaves[first:first+n])


def dynamic_instances(data):
    """Initially visible dynamic scenery, frozen at its authored transform."""
    for entity in lump(data, 0, 1).split(b'}'):
        if b'"prop_dynamic' not in entity:
            continue
        fields = dict(re.findall(br'"([^"]+)"\s*"([^"]*)"', entity))
        if fields.get(b'classname') not in (b'prop_dynamic', b'prop_dynamic_override'):
            continue
        if (fields.get(b'StartDisabled') == b'1' or fields.get(b'rendermode') == b'10'
                or fields.get(b'renderamt') == b'0'):
            continue
        model = _path(fields.get(b'model', b''))
        if not model.startswith('models/') or not model.endswith('.mdl'):
            continue
        origin = tuple(map(float, fields.get(b'origin', b'0 0 0').split()))
        angles = tuple(map(float, fields.get(b'angles', b'0 0 0').split()))
        scale = float(fields.get(b'modelscale', b'1'))
        if (len(origin) != 3 or len(angles) != 3 or not 0 < scale <= 1000
                or not all(abs(v) <= 1e6 for v in (*origin, *angles))):
            raise ValueError('Invalid dynamic prop transform')
        yield Prop(model, origin, angles, 0, int(fields.get(b'skin', b'0')), origin, None, scale)


def _string(data, at):
    return _path(data[at:data.index(b'\0', at, at + 1024)])


def material_paths(mdl):
    """Yield the ordered VMT candidates for each texture in a studio model."""
    count, offset, paths, table = struct.unpack_from('<4I', mdl, 204)
    if count > 4096 or paths > 256 or offset + count * 64 > len(mdl):
        raise ValueError('Invalid studio material table')
    dirs = []
    for i in range(paths):
        # Some compiled models retain a workstation's absolute authoring
        # directory before their valid, game-relative material directories.
        try:
            dirs.append(_string(mdl, _uint(mdl, table + i*4)))
        except ValueError:
            continue
    for at in range(offset, offset + count * 64, 64):
        name = _string(mdl, at + _uint(mdl, at)).removesuffix('.vmt')
        yield tuple(dict.fromkeys((d + '/' + name).strip('/') for d in (*dirs, '')))


def _resolve(read, candidates):
    for name in candidates:
        try:
            if read('materials/' + name + '.vmt'):
                return name
        except FileNotFoundError:
            continue
    return candidates[0]


def _vertices(vvd):
    count = _uint(vvd, 16)
    n, table, at = struct.unpack_from('<3I', vvd, 48)
    vertices = np.frombuffer(vvd, '<f4', 12 * count, at).reshape(-1, 12)[:, 4:]
    if n:
        # LOD0 uses every fixup, in fixup table order.
        spans = np.frombuffer(vvd, '<u4', 3 * n, table).reshape(-1, 3)
        if n > count or spans[:, 2].sum() != count or np.any(spans[:, 1:].sum(axis=1) > count):
            raise ValueError('Invalid VVD fixup table')
        vertices = np.concatenate([vertices[first:first+size] for _, first, size in spans])
    return vertices


def _group(vtx, at, vertices):
    n, vert, size, offset, strips, start = struct.unpack_from('<6I', vtx, at)
    # Vertex_t.origMeshVertID is at byte four of each packed nine-byte record.
    order = np.ndarray(n, '<u2', buffer=vtx, offset=at + vert + 4, strides=(9,))
    indices = np.frombuffer(vtx, '<u2', size, at + offset)
    if strips > size or size > 3_000_000:
        raise ValueError('Invalid VTX strip group size')
    triangles = []
    for i in range(strips):
        strip = at + start + i * 27
        length, first = struct.unpack_from('<2I', vtx, strip)
        if first + length > size or length < 3:
            raise ValueError('Invalid VTX strip')
        ids = indices[first:first+length]
        if not vtx[strip+18] & 1:
            ids = np.lib.stride_tricks.sliding_window_view(ids, 3).copy()
            ids[1::2] = ids[1::2, ::-1]
            ids = ids.ravel()
        if len(ids) % 3:
            raise ValueError('Expected VTX triangles')
        triangles.append(ids)
    return vertices[order], np.concatenate(triangles)


def _groups(mdl, vtx, vertices):
    """Pair each MDL body/model/mesh with its VTX strip groups at LOD0."""
    bodies, body = struct.unpack_from('<2I', mdl, 232)
    if bodies != _uint(vtx, 28):
        raise ValueError('Inconsistent studio body parts')
    group_id = base = 0
    for b in range(bodies):
        bp = body + b * 16
        vb = _uint(vtx, 32) + b * 8
        models = _uint(mdl, bp + 4)
        if models != _uint(vtx, vb):
            raise ValueError('Inconsistent studio models')
        for m in range(models):
            model = bp + _uint(mdl, bp + 12) + m * 148
            vmodel = vb + _uint(vtx, vb + 4) + m * 8
            lod = vmodel + _uint(vtx, vmodel + 4)
            meshes, table, count = struct.unpack_from('<3I', mdl, model + 72)
            if count and meshes != _uint(vtx, lod):
                raise ValueError('Inconsistent studio meshes')
            for j in range(meshes):
                mesh = model + table + j * 116
                vm = lod + _uint(vtx, lod + 4) + j * 9
                groups, offset = struct.unpack_from('<2I', vtx, vm)
                # Static props use the default bodygroup. Still count all
                # groups for the per-instance VHV lookup below.
                if m == 0:
                    first = base + _uint(mdl, mesh + 12)
                    vs = vertices[first:first + _uint(mdl, mesh + 8)]
                    for g in range(groups):
                        yield _uint(mdl, mesh), group_id + g, *_group(vtx, vm + offset + g * 25, vs)
                group_id += groups
            base += count


def _model(read, model):
    mdl = read(model)
    vvd = read(model[:-4] + '.vvd')
    vtx = read(model[:-4] + '.dx90.vtx')
    if mdl[:4] != b'IDST' or vvd[:8] != b'IDSV\4\0\0\0' or _uint(vtx, 0) != 7:
        raise ValueError('Unsupported studio files')
    if mdl[8:12] != vvd[8:12] or mdl[8:12] != vtx[16:20]:
        raise ValueError('Inconsistent studio checksum')
    names = [_resolve(read, paths) for paths in material_paths(mdl)]
    cols, rows, at = struct.unpack_from('<3I', mdl, 220)
    skins = np.frombuffer(mdl, '<u2', cols * rows, at).reshape(rows, cols)
    return mdl[8:12], names, skins, list(_groups(mdl, vtx, _vertices(vvd)))


def _lighting(read, index, checksum, hdr):
    for prefix in (('sp_hdr_', 'sp_') if hdr else ('sp_',)):
        try:
            vhv = read(prefix + str(index) + '.vhv')
        except FileNotFoundError:
            continue
        if not vhv or vhv[4:8] != checksum or _uint(vhv, 0) != 2 or _uint(vhv, 12) != 4:
            continue
        colors = []
        for i in range(_uint(vhv, 20)):
            lod, count, offset = struct.unpack_from('<3I', vhv, 40 + 28 * i)
            if not lod:
                raw = np.frombuffer(vhv, 'u1', count * 4, offset).reshape(-1, 4)
                colors.append(raw[:, 2::-1].astype('f4') / 127.5)
        return colors
    return []


def _rotation(angles):
    pitch, yaw, roll = np.deg2rad(angles)
    cp, cy, cr = np.cos((pitch, yaw, roll))
    sp, sy, sr = np.sin((pitch, yaw, roll))
    return np.array(((cp*cy, cp*sy, -sp),
                     (sr*sp*cy - cr*sy, sr*sp*sy + cr*cy, sr*cp),
                     (cr*sp*cy + sr*sy, cr*sp*sy - sr*cy, cr*cp)), dtype='f4')


class _Ambient:
    """Sample the nearest compiled leaf probes for props without vertex lighting."""

    def __init__(self, data, hdr):
        self.bounds = np.frombuffer(lump(data, 10, 32), '<i2').reshape(-1, 16)[:, 4:10]
        self.index = np.frombuffer(lump(data, 51 if hdr else 52, 4), '<u2').reshape(-1, 2)
        self.samples = np.frombuffer(lump(data, 55 if hdr else 56, 28), 'u1').reshape(-1, 28)

    def cube(self, prop):
        if not len(self.index):
            return None
        leaves = prop.leaves
        if leaves is None:
            # Dynamic scenery has no precomputed leaf list. Pick a lit
            # volume touching the instance, including origins on the floor.
            point = np.asarray(prop.origin, 'f4')
            dist = np.maximum(np.maximum(self.bounds[:, :3] - point, point - self.bounds[:, 3:]), 0)
            distance2 = (dist ** 2).sum(axis=1)
            distance2[self.index[:, 0] == 0] = np.inf
            leaves = np.array([distance2.argmin()])
        first = self.index[leaves].astype('i4')
        n = first[:, 0]
        if not n.sum():
            return None
        first_idx = np.repeat(first[:, 1] - (np.cumsum(n) - n), n)
        samples = self.samples[first_idx + np.arange(len(first_idx))]
        bounds = np.repeat(self.bounds[leaves].astype('f4'), n, axis=0)
        points = bounds[:, :3] + (bounds[:, 3:] - bounds[:, :3]) * (samples[:, 24:27] / 255.)
        dist = ((points - prop.lighting_origin) ** 2).sum(axis=1)
        near = np.argsort(dist)[:4]
        colors = samples[near, :24].reshape(-1, 6, 4)
        # Leaf cubes already encode normalized linear intensity. Face
        # samples use the same RGBExp format but a 0..255 energy scale.
        rgb = np.ldexp(colors[:, :, :3].astype('f4'), colors[:, :, 3:].view('i1'))
        return np.average(rgb, axis=0, weights=1 / (dist[near] + 1)).astype('f4')


class _Sun:
    """Test one ray per static lighting origin against the world in sun space."""

    def __init__(self, data, hdr, batches):
        lights = struct.iter_unpack('<9f3i7f3i', lump(data, 54 if hdr else 15, 88))
        self.active = False
        for light in lights:
            if light[10] == 3 and light[11] == 0:  # emit_skylight, default style
                self.energy = np.array(light[3:6], 'f4')
                self.toward = -np.array(light[6:9], 'f4')
                break
        else:
            return
        faces = [part[:, :3] for name, parts in batches.items()
                 if name != 'tools/toolsskybox' and 'water' not in name for part in parts]
        if not faces:
            return
        self.active = True
        # Flatten the world perpendicular to the incoming ray. Compare a
        # prop only to triangles whose projected bounds contain its origin.
        side = np.cross(self.toward, np.eye(3, dtype='f4')[np.argmin(abs(self.toward))])
        self.basis = np.array([side, np.cross(side, self.toward), self.toward]).T
        tri = (np.concatenate(faces) @ self.basis).reshape(-1, 3, 3)
        a, b, c = tri.transpose(1, 0, 2)
        self.a, self.u, self.v = a, b-a, c-a
        self.lo = tri.min(axis=1)
        self.hi = tri.max(axis=1)

    def visible(self, point):
        if not self.active:
            return False
        p = point @ self.basis
        x, y, z = p
        lo, hi = self.lo, self.hi
        mask = ((lo[:, 0] <= x) & (hi[:, 0] >= x) & (lo[:, 1] <= y) & (hi[:, 1] >= y) & (hi[:, 2] > z+1))
        a, u, v = self.a[mask], self.u[mask], self.v[mask]
        det = u[:, 0]*v[:, 1] - v[:, 0]*u[:, 1]
        good = abs(det) > 1e-6
        a, u, v, det = a[good], u[good], v[good], det[good]
        dx, dy = x - a[:, 0], y - a[:, 1]
        s = (dx*v[:, 1] - dy*v[:, 0]) / det
        t = (dy*u[:, 0] - dx*u[:, 1]) / det
        depth = a[:, 2] + s*u[:, 2] + t*v[:, 2]
        return not np.any((s >= 0) & (t >= 0) & (s+t <= 1) & (depth > z+1))


def append(data, read, batches, neutral, stats, hdr):
    cache = {}
    ambient = None
    blockers = {name: tuple(parts) for name, parts in batches.items()}
    stats.update(props=0, prop_triangles=0, missing_props=0, vertex_lit_props=0, ambient_props=0,
                 dynamic_props=0, missing_dynamic_props=0, dynamic_triangles=0)
    for i, prop in enumerate(chain(instances(data), dynamic_instances(data))):
        if prop.flags & 4:
            continue
        dynamic = prop.leaves is None
        try:
            if prop.model not in cache:
                cache[prop.model] = _model(read, prop.model)
            checksum, names, skins, groups = cache[prop.model]
        except FileNotFoundError:
            stats['missing_dynamic_props' if dynamic else 'missing_props'] += 1
            continue
        skin = skins[prop.skin if 0 <= prop.skin < len(skins) else 0]
        rotation = _rotation(prop.angles)
        colors = [] if dynamic else _lighting(read, i, checksum, hdr)
        cube = None
        sunlit = False
        if colors:
            stats['vertex_lit_props'] += 1
        else:
            if ambient is None:
                ambient = _Ambient(data, hdr)
                sun = _Sun(data, hdr, blockers)
            cube = ambient.cube(prop)
            if cube is not None:
                if not dynamic:
                    stats['ambient_props'] += 1
                sunlit = sun.visible(prop.lighting_origin)
        for material, index, vertices, ids in groups:
            stats['dynamic_triangles' if dynamic else 'prop_triangles'] += len(ids) // 3
            if stats['prop_triangles'] + stats['dynamic_triangles'] > 3_000_000:
                raise ValueError('Static props exceed preview triangle limit')
            batch = np.empty((len(vertices), 14), dtype='f4')
            batch[:, :3] = vertices[:, :3] @ (rotation * prop.scale) + prop.origin
            batch[:, 3:5] = vertices[:, 6:8]
            batch[:, 5:7] = neutral
            normals = vertices[:, 3:6] @ rotation
            if index < len(colors) and len(vertices) == len(colors[index]):
                batch[:, 7:10] = colors[index]
            elif cube is not None:
                light = np.maximum(normals, 0) ** 2 @ cube[::2] + np.minimum(normals, 0) ** 2 @ cube[1::2]
                if sunlit:
                    light += np.maximum(0, normals @ sun.toward)[:, None] * sun.energy
                batch[:, 7:10] = np.minimum(light, 4) ** (1/2.2)
            else:
                batch[:, 7:10] = 1
            batch[:, 10:13] = normals
            batch[:, 13] = 0
            batches[names[skin[material]]].append(batch[ids])
        stats['dynamic_props' if dynamic else 'props'] += 1
