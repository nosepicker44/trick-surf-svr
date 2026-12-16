"""Project map overlays and static infodecals onto the baked world triangles."""

import re
import struct

import numpy as np

from tricksurf.scene import lump


def _clip(triangle):
    """Clip to the unit square, interpolating every vertex attribute."""
    polygon = list(triangle)
    for axis, limit, sign in ((3, 0, 1), (3, 1, -1), (4, 0, 1), (4, 1, -1)):
        output = []
        a = polygon[-1]
        da = sign * (a[axis] - limit)
        for b in polygon:
            db = sign * (b[axis] - limit)
            if da * db < 0:
                output.append(a + (b-a) * (da / (da-db)))
            if db >= 0:
                output.append(b)
            a, da = b, db
        if len(output) < 3:
            return
        polygon = output
    for j in range(2, len(polygon)):
        yield polygon[0]
        yield polygon[j-1]
        yield polygon[j]


def _project(triangles, uv, normal, bounds=(0., 1., 0., 1.)):
    # Mesh positions and lightmap UVs come from the receiving surface. Only
    # replace the diffuse UVs, then offset slightly above the underlying face.
    keep = ((uv.min(axis=1) < 1) & (uv.max(axis=1) > 0)).all(axis=1)
    clipped = triangles[keep]
    clipped[:, :, 3:5] = uv[keep]
    out = np.asarray([v for tri in clipped for v in _clip(tri)], dtype='f4')
    if len(out):
        out[:, :3] += normal * .25
        out[:, 3:5] = out[:, 3:5] * (bounds[1]-bounds[0], bounds[3]-bounds[2]) + (bounds[0], bounds[2])
        out[:, 13] = 0
    return out


def _overlays(data, texinfo, names, face_id, triangles):
    # BSP 20 stores basis U in the z fields of the first three handles and
    # the sign of basis V in the fourth. The XY handles can form a skew quad.
    overlays = lump(data, 45, 352)
    for offset in range(0, len(overlays), 352):
        tex, count_order = struct.unpack_from('<HH', overlays, offset+4)
        count = count_order & 0x3fff
        if count > 64:
            raise ValueError('Invalid overlay face count')
        faces = np.frombuffer(overlays, '<u4', count, offset+8)
        targets = triangles[np.isin(face_id, faces)]
        if not len(targets):
            continue
        info = np.frombuffer(overlays, '<f4', 22, offset+264)
        handles = info[4:16].reshape(4, 3)
        origin, normal = info[16:19], info[19:]
        u = handles[:3, 2]
        v = np.cross(normal, u) * (-1 if handles[3, 2] else 1)
        a, b, c, d = handles[:, :2]
        # Invert the bilinear mapping in its affine basis. Most authored
        # quads are rectangles, so the correction is zero.
        basis = np.stack((d-a, b-a))
        if abs(np.linalg.det(basis)) < 1e-6:
            continue
        inverse = np.linalg.inv(basis)
        xy = (targets[:, :, :3] - origin) @ np.stack((u, v), axis=1)
        corners = (handles[:, :2] - a) @ inverse
        p = (xy - a) @ inverse
        uv = p
        skew = corners[2] - 1
        if abs(skew).max() > 1e-5:
            valid = ((xy.max(axis=1) >= handles[:, :2].min(axis=0))
                     & (xy.min(axis=1) <= handles[:, :2].max(axis=0))).all(axis=1)
            targets, p = targets[valid], p[valid]
            uv = p.copy()
            for _ in range(5):
                uv = p - np.clip(uv, 0, 1).prod(axis=2, keepdims=True) * skew
        name = names[texinfo[tex, 17]]
        yield name, _project(targets, uv, normal, info[:4])


def _size(read, mat):
    base = mat.get('$basetexture', '').replace('\\', '/').lower()
    if not base:
        return None
    scale = float(mat.get('$decalscale', 1.))
    try:
        data = read(f'materials/{base}.vtf')
    except FileNotFoundError:
        return None
    width, height = struct.unpack_from('<HH', data, 16)
    return np.array([width, height], 'f4') * scale


def _infodecals(entities, read, material, triangles):
    # Hammer places infodecals immediately off a face. Find the closest
    # matching triangle and project over adjacent coplanar triangles too.
    xyz = triangles[:, :, :3]
    a, b, c = xyz.transpose(1, 0, 2)
    normal = np.cross(c-a, b-a)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-8)
    low, high = xyz.min(axis=1), xyz.max(axis=1)
    sizes = {}
    for entity in entities.split(b'}'):
        if b'"infodecal"' not in entity:
            continue
        keys = dict(re.findall(br'"([^"]+)"\s*"([^"]*)"', entity))
        if keys.get(b'classname') != b'infodecal' or keys.get(b'targetname'):
            continue
        name = keys[b'texture'].decode('cp1252').lower().replace('\\', '/')
        if name not in sizes:
            sizes[name] = _size(read, material(name))
        size = sizes[name]
        if size is None or size.min() <= 0:
            continue
        point = np.array(keys[b'origin'].split(), 'f4')
        distance = ((point - a) * normal).sum(axis=1)
        close = ((point >= low-4) & (point <= high+4)).all(axis=1) & (abs(distance) < 4)
        candidates, = np.nonzero(close & (np.abs(normal).sum(axis=1) > .5))
        # Slender ramp triangles often have overlapping bounding boxes.
        # Require the projected center to be inside all three edge planes,
        # allowing a small tolerance at the shared edges of a split face.
        for start, end in ((a, b), (b, c), (c, a)):
            edge = end[candidates] - start[candidates]
            area = np.cross(edge, point - start[candidates])
            signed = (area * normal[candidates]).sum(axis=1)
            candidates = candidates[signed <= .5 * np.linalg.norm(edge, axis=1)]
        if not len(candidates):
            continue
        best = candidates[abs(distance[candidates]).argmin()]
        n = normal[best]
        ref = (0., 1., 0.) if abs(n[2]) > .707 else (0., 0., 1.)
        u = np.cross(ref, n)
        u /= np.linalg.norm(u)
        v = np.cross(u, n)
        targets = triangles[(abs(distance) < 4) & ((normal @ n) > .95)]
        uv = (targets[:, :, :3] - point) @ np.stack((u, v), axis=1) / size + .5
        yield name, _project(targets, uv, n)


def append(data, read, material, texinfo, names, face_id, triangles, batches, stats):
    stats.update(overlays=0, decals=0)
    for name, projected in _overlays(data, texinfo, names, face_id, triangles):
        if len(projected):
            batches[name].append(projected)
            stats['overlays'] += 1
    entities = lump(data, 0, 1)
    if material and b'"infodecal"' in entities:
        for name, projected in _infodecals(entities, read, material, triangles):
            if len(projected):
                batches[name].append(projected)
                stats['decals'] += 1
