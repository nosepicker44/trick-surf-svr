"""Build a renderer-independent, textured Source scene from a CS:S BSP.

Each batch consists of float32 triangles in Source coordinates. Vertices
contain XYZ, UV, lightmap UV, vertex RGB, normal XYZ and displacement blend.
Textures start at the top left. Multiply base RGB by vertex RGB and twice
the lightmap RGB in display space. The atlas stores 2x overbright lighting.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math
import re
import struct

import numpy as np

from tricksurf import decals, props
from tricksurf.scene import brush_faces, lump

# Render these at their authored positions. Movement would require running
# entity logic, which an offline static scene does not do.
EXTRA_BRUSHES = ('func_conveyor', 'func_rotating', 'func_water_analog', 'func_button', 'func_rot_button')


@dataclass
class Mesh:
    batches: dict[str, np.ndarray]
    lightmap: np.ndarray
    sky: str
    stats: dict[str, int]


FACE = np.dtype([
    ('plane', '<u2'), ('side', 'u1'), ('node', 'u1'), ('first', '<i4'), ('edges', '<i2'),
    ('tex', '<i2'), ('disp', '<i2'), ('fog', '<i2'), ('styles', '4u1'), ('light', '<i4'),
    ('area', '<f4'), ('mins', '2<i4'), ('size', '2<i4'), ('extra', 'V12'),
])

# BSP face light samples are RGBExp32, with the exponent stored as an int8.
# A lookup avoids repeatedly decoding the same shared/style samples.
def _light_table():
    energy = np.ldexp(np.arange(256) / 255., np.arange(256, dtype='u1').view('i1')[:, None])
    return np.rint(np.minimum(energy, 4) ** (1 / 2.2) * 127.5).astype('u1')


_GAMMA = _light_table()


def _atlas(faces, lights):
    """Pack the first style of each face with a duplicated one-texel border.

    As in SourceUtils LightmapLayout, Size is an extent, so the unpadded
    rectangle contains (size + 1) samples per dimension. UVs address the
    centers of the first and last samples, not the edges of the rectangle.
    """
    offsets = faces['light']
    sizes = faces['size'] + 1
    lit, = np.nonzero(offsets >= 0)
    extents = sizes[lit]
    if len(lit) and (extents.min() <= 0 or extents.max() > 512 or (offsets[lit] % 4).any()):
        raise ValueError('Invalid lightmap extents')
    area = int((extents + 2).prod(axis=1).sum())
    if area > 4096**2:
        raise ValueError('Lightmap atlas exceeds preview limit')
    width = max(64, math.ceil(math.sqrt(area) / 64) * 64, int(extents.max(initial=0)) + 2)
    origins = np.zeros((len(faces), 2), dtype='i4')
    x, y, row = 0, 1, 0  # Reserve a neutral texel at (0, 0).
    rects = []
    for i in lit[np.argsort(-extents[:, 1])]:
        w, h = map(int, sizes[i])
        at = int(offsets[i]) // 4
        if at + w*h > len(lights):
            raise ValueError('Truncated face lighting')
        if x + w + 2 > width:
            x, y, row = 0, y + row, 0
        origins[i] = x + 1, y + 1
        rects.append((x, y, w, h, at))
        x += w + 2
        row = max(row, h + 2)
    height = y + row
    if height > 4096:
        raise ValueError('Lightmap atlas exceeds preview height')
    atlas = np.full((height, width, 4), 128, 'u1')
    atlas[:, :, 3] = 255
    for x, y, w, h, at in rects:
        samples = lights[at:at+w*h].reshape(h, w, 4)
        region = atlas[y:y+h+2, x:x+w+2, :3]
        region[1:-1, 1:-1] = _GAMMA[samples[:, :, 3:], samples[:, :, :3]]
        region[0] = region[1]
        region[-1] = region[-2]
        region[:, 0] = region[:, 1]
        region[:, -1] = region[:, -2]
    return atlas, origins.astype('f4') + .5


def _materials(data, texdata):
    table = np.frombuffer(lump(data, 44, 4), '<u4')
    names = lump(data, 43, 1)
    materials = []
    for offset in table[texdata[:, 3]]:
        end = names.index(b'\0', offset)
        name = names[offset:end].decode('cp1252', 'replace').lower().replace('\\', '/')
        materials.append(name.strip('/'))
    return materials


def _select(data, faces, texinfo):
    """Return each visible inline face exactly once, translated at draw time."""
    origins = np.zeros((len(faces), 3), 'f4')
    visible = np.zeros(len(faces), bool)
    for i, origin, _ in brush_faces(data, len(faces), EXTRA_BRUSHES):
        if origin:
            origins[i] = origin
        visible[i] = True
    ids, = np.nonzero(visible & (faces['edges'] >= 3) & (faces['tex'] >= 0))
    info = texinfo[faces['tex'][ids]]
    # Sky faces occlude geometry beyond the map. Only nodraw, hint and skip
    # surfaces disappear completely.
    keep = ((info[:, 16] & 0x380) == 0) & (info[:, 17] >= 0)
    selected = ids[keep]
    # The vertex-normal index list walks every face, including hidden brush
    # models. Its offsets do not correspond to the surfedge indices.
    normal_start = faces['edges'].cumsum() - faces['edges']
    return faces[selected], origins[selected], info[keep], normal_start[selected], selected


def _corners(data, faces, normal_start):
    """Flat ragged array of face vertices and a start index per polygon."""
    surf = np.frombuffer(lump(data, 13, 4), '<i4')
    edges = np.frombuffer(lump(data, 12, 4), '<u2').reshape(-1, 2)
    verts = np.frombuffer(lump(data, 3, 12), '<f4').reshape(-1, 3)
    counts = faces['edges'].astype('i4')
    first = faces['first']
    if (counts.sum() > 1_500_000 or np.any(first < 0)
            or np.any(first > len(surf) - counts) or np.any(np.abs(verts) > 1e6)):
        raise ValueError('Invalid BSP surface bounds')
    starts = counts.cumsum() - counts
    signed = surf[np.repeat(first - starts, counts) + np.arange(counts.sum())]
    if np.any((signed >= len(edges)) | (signed <= -len(edges))):
        raise ValueError('Invalid BSP edge')
    corners = verts[edges[abs(signed), (signed < 0).astype('i4')]]
    lookup = np.frombuffer(lump(data, 31, 2), '<u2')
    if len(lookup):
        normals = np.frombuffer(lump(data, 30, 12), '<f4').reshape(-1, 3)
        indices = lookup[np.repeat(normal_start - starts, counts) + np.arange(counts.sum())]
        normals = normals[indices]
    else:
        # BSP 20 contains pairs of opposing planes. The face's plane index
        # already encodes the side, so no additional sign change is needed.
        planes = np.frombuffer(lump(data, 1, 20), '<f4').reshape(-1, 5)
        normals = np.repeat(planes[faces['plane'], :3], counts, axis=0)
    return corners, starts, normals


def _polygons(faces, origins, info, points, starts, normals, sizes, uv_bias, scale, batches, names):
    """Vectorize the ordinary convex polygon fans, grouped by material."""
    plain, = np.nonzero(faces['disp'] < 0)
    f = faces[plain]
    counts = f['edges'].astype('i4') - 2
    owners = np.repeat(plain, counts)
    edge = np.arange(len(owners)) - np.repeat(counts.cumsum() - counts, counts)
    triangles = np.column_stack((starts[owners], starts[owners] + edge + 1, starts[owners] + edge + 2))
    xyz = points[triangles]
    axes = info[:, :16].view('<f4').reshape(-1, 4, 4)[owners]
    # Texture and lightmap vectors were compiled in brush-local coordinates.
    coords = np.einsum('tij,tkj->tik', xyz, axes[:, :, :3]) + axes[:, None, :, 3]
    coord_lm = coords[:, :, 2:] - faces['mins'][owners, None]
    np.clip(coord_lm, 0, np.maximum(faces['size'][owners, None], 0), out=coord_lm)
    coord_lm[faces['light'][owners] < 0] = 0
    vertices = np.empty((len(owners), 3, 14), 'f4')
    vertices[:, :, :3] = xyz + origins[owners, None]
    vertices[:, :, 3:5] = coords[:, :, :2] / sizes[owners, None]
    vertices[:, :, 5:7] = (coord_lm + uv_bias[owners, None]) / scale
    vertices[:, :, 7:10] = 1
    vertices[:, :, 10:13] = normals[triangles]
    vertices[:, :, 13] = 0
    keys = info[owners, 17].copy()
    keys[(info[owners, 16] & 6) != 0] = -1
    order = np.argsort(keys, kind='stable')
    ids, counts = np.unique(keys, return_counts=True)
    start = 0
    for key, n in zip(ids, counts):
        name = 'tools/toolsskybox' if key == -1 else names[key]
        if name != 'tools/toolstrigger':
            batches[name].append(vertices[order[start:start+n]].reshape(-1, 14))
        start += n
    return owners, vertices


@lru_cache(maxsize=3)
def _grid(power):
    if not 2 <= power <= 4:
        raise ValueError('Invalid displacement power')
    width = 2 ** power + 1
    y, x = np.indices((width, width))
    uv = np.column_stack((x.ravel(), y.ravel())).astype('f4') / (width-1)
    # Source switches diagonals on alternating cells of the displacement grid.
    a = (x + width * y)[:-1, :-1].ravel()
    b, c, d = a + width, a + width + 1, a + 1
    tris = np.column_stack((a, b, c, a, c, d))
    odd = (a & 1) != 0
    tris[odd] = np.column_stack((a, b, d, b, c, d))[odd]
    return uv, tris.ravel()


def _displacements(data, faces, origins, info, points, starts, sizes, uv_bias, scale, batches, names):
    desc = lump(data, 26, 176)
    vertices = np.frombuffer(lump(data, 33, 20), '<f4').reshape(-1, 5)
    for i in np.flatnonzero(faces['disp'] >= 0):
        f = faces[i]
        at = int(f['disp']) * 176
        start = struct.unpack_from('<3f', desc, at)
        first, power = struct.unpack_from('<i4xi', desc, at+12)
        uv, indices = _grid(power)
        if f['edges'] != 4 or first < 0 or first + len(uv) > len(vertices):
            raise ValueError('Invalid displacement grid')
        quad = points[starts[i]:starts[i]+4]
        corner = np.argmin(((quad - start) ** 2).sum(axis=1))
        a, b, c, d = np.roll(quad, -corner, axis=0)
        u, v = uv[:, :1], uv[:, 1:]
        flat = (a + u * (d-a)) * (1-v) + (b + u * (c-b)) * v
        control = vertices[first:first+len(uv)]
        xyz = flat + control[:, :3] * control[:, 3:4]
        dim = 2 ** power + 1
        dy, dx = np.gradient(xyz.reshape(dim, dim, 3), axis=(0, 1))
        normal = np.cross(dx, dy).reshape(-1, 3)
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-8)
        vectors = info[i, :8].view('<f4').reshape(2, 4)
        batch = np.empty((len(xyz), 14), 'f4')
        batch[:, :3] = xyz + origins[i]
        batch[:, 3:5] = (flat @ vectors[:, :3].T + vectors[:, 3]) / sizes[i]
        batch[:, 5:7] = (uv * (f['size'] if f['light'] >= 0 else 0) + uv_bias[i]) / scale
        batch[:, 7:10] = 1
        batch[:, 10:13] = normal
        batch[:, 13] = np.clip(control[:, 4] / 255., 0, 1)
        batches[names[info[i, 17]]].append(batch[indices])


def build(data, read, *, hdr=False, material=None):
    """Load one verified catalog BSP and resolve its static models via read()."""
    if data[:8] != b'VBSP\x14\0\0\0' or len(data) < 1036:
        raise ValueError('Expected a CS:S BSP 20 map')
    hdr = bool(hdr and all(struct.unpack_from('<I', data, 12 + 16*i)[0] for i in (53, 58)))
    faces = np.frombuffer(lump(data, 58 if hdr else 7, 56), FACE)
    texdata = np.frombuffer(lump(data, 2, 32), '<i4').reshape(-1, 8)
    texinfo = np.frombuffer(lump(data, 6, 72), '<i4').reshape(-1, 18)
    faces, origins, info, normal_start, selected = _select(data, faces, texinfo)
    if not len(faces):
        raise ValueError('Map contains no visible surfaces')
    names = _materials(data, texdata)
    sizes = np.maximum(texdata[info[:, 17], 4:6], 1).astype('f4')
    lights = np.frombuffer(lump(data, 53 if hdr else 8, 4), 'u1').reshape(-1, 4)
    atlas, uv_bias = _atlas(faces, lights)
    scale = np.array([atlas.shape[1], atlas.shape[0]], 'f4')
    points, starts, normals = _corners(data, faces, normal_start)
    batches = defaultdict(list)
    owners, triangles = _polygons(faces, origins, info, points, starts, normals, sizes, uv_bias, scale, batches, names)
    _displacements(data, faces, origins, info, points, starts, sizes, uv_bias, scale, batches, names)
    stats = dict(faces=len(faces), displacements=int((faces['disp'] >= 0).sum()),
                 lightmaps=int((faces['light'] >= 0).sum()), hdr=int(hdr))
    decals.append(data, read, material, texinfo, names, selected[owners], triangles, batches, stats)
    props.append(data, read, batches, .5 / scale, stats, hdr)
    geometry = {}
    while batches:
        name, parts = batches.popitem()
        batch = np.concatenate(parts) if len(parts) > 1 else parts[0]
        if not np.isfinite(batch).all():
            raise ValueError('Non-finite map geometry')
        geometry[name] = np.ascontiguousarray(batch)
    stats['triangles'] = sum(len(b) for b in geometry.values()) // 3
    sky = re.search(br'"skyname"\s*"([^"]+)"', lump(data, 0, 1), re.I)
    return Mesh(geometry, atlas, sky[1].decode('cp1252').lower() if sky else '', stats)
