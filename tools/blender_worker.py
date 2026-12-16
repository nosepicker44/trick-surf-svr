"""Headless SourceIO fidelity probe. Launched by blender_trial.py, inside Blender."""
import json
import math
from pathlib import Path
import sys
from time import perf_counter, sleep


def camera_parameters(eye, pitch, yaw, fov, scale):
    """Source uses 4:3 horizontal FOV. Blender uses -Z forward, +Y up."""
    p, y = math.radians(pitch), math.radians(yaw)
    sp, cp, sy, cy = math.sin(p), math.cos(p), math.sin(y), math.cos(y)
    right = (sy, -cy, 0)
    up = (cy * sp, sy * sp, cp)
    back = (-cy * cp, -sy * cp, sp)
    # Vertical sensor fit makes the same lens work at every output aspect ratio.
    lens = 24 * (2 / 3) / math.tan(math.radians(fov or 90) / 2)
    return tuple(x * scale for x in eye), tuple(zip(right, up, back)), lens


def camera_shift(height):
    """Match D3D9's integer pixel centres. Vertical sensor fit scales both shifts by height."""
    return -.5 / height, .5 / height


def add_mesh(scene, verts, scale, material):
    """Each batch is a list of triangles. Preserve the per-corner texture coordinates."""
    import bpy
    import numpy as np

    mesh = bpy.data.meshes.new('BSP')
    size = len(verts)
    mesh.vertices.add(size)
    mesh.vertices.foreach_set('co', (verts[:, :3] * scale).ravel())
    mesh.loops.add(size)
    mesh.loops.foreach_set('vertex_index', np.arange(size, dtype=np.int32))
    mesh.polygons.add(size // 3)
    mesh.polygons.foreach_set('loop_start', np.arange(0, size, 3, dtype=np.int32))
    mesh.update()
    for label, index in [('UV', 3), ('Lightmap', 5)]:
        layer = mesh.uv_layers.new(name=label)
        layer.data.foreach_set('uv', verts[:, index:index + 2].ravel())
    color = mesh.color_attributes.new('Vertex light', 'FLOAT_COLOR', 'POINT')
    rgba = np.ones((size, 4), dtype=np.float32)
    rgba[:, :3] = verts[:, 7:10]
    rgba[:, 3] = verts[:, 13]
    color.data.foreach_set('color', rgba.ravel())
    mesh.materials.append(material)
    scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))


def baked_scene(scene, data, scale):
    """Render the preview geometry and lighting without Blender's extra light pass."""
    import bpy
    import numpy as np

    with np.load(data['path'], allow_pickle=False) as arrays:
        textures = {}

        def image(name):
            if name not in textures:
                rgba = arrays[name]
                height, width, channels = rgba.shape
                tex = bpy.data.images.new(name, width, height, alpha=True)
                tex.colorspace_settings.name = 'Non-Color'
                tex.alpha_mode = 'CHANNEL_PACKED'
                tex.pixels.foreach_set((rgba.astype(np.float32) / 255).ravel())
                tex.update()
                textures[name] = tex
            return textures[name]

        scene.world = bpy.data.worlds.new('Source sky')
        scene.world.use_nodes = True
        tree = scene.world.node_tree
        env = tree.nodes.new('ShaderNodeTexEnvironment')
        env.image = image('sky')
        tree.links.new(env.outputs[0], tree.nodes.get('Background').inputs[0])
        if 'portals' in arrays:
            mat = bpy.data.materials.new('Sky portals')
            mat.use_nodes = True
            tree = mat.node_tree
            node, link = tree.nodes.new, tree.links.new
            env = node('ShaderNodeTexEnvironment')
            env.image = image('sky')
            direction = node('ShaderNodeVectorMath')
            direction.operation = 'SCALE'
            direction.inputs['Scale'].default_value = -1
            link(node('ShaderNodeNewGeometry').outputs['Incoming'], direction.inputs[0])
            link(direction.outputs[0], env.inputs[0])
            emit = node('ShaderNodeEmission')
            link(env.outputs[0], emit.inputs[0])
            link(emit.outputs[0], tree.nodes.get('Material Output').inputs[0])
            add_mesh(scene, arrays['portals'], scale, mat)
        for surface in data['surfaces']:
            mat = bpy.data.materials.new(surface['batch'])
            mat.use_nodes = True
            tree = mat.node_tree
            node, link = tree.nodes.new, tree.links.new

            def mix(first, second, factor, mode='MIX'):
                mixer = node('ShaderNodeMixRGB')
                mixer.blend_type = mode
                for socket, value in zip(mixer.inputs, (factor, first, second)):
                    if isinstance(value, bpy.types.NodeSocket):
                        link(value, socket)
                    else:
                        socket.default_value = value
                return mixer.outputs[0]

            def texture(key, uv):
                tex = node('ShaderNodeTexImage')
                tex.image = image(key)
                link(uv, tex.inputs[0])
                return tex

            base_uv = node('ShaderNodeUVMap')
            base_uv.uv_map = 'UV'
            uv = base_uv.outputs[0]
            base = texture(surface['image'], uv)
            vertex = node('ShaderNodeVertexColor')
            vertex.layer_name = 'Vertex light'
            color = base.outputs[0]
            if surface['second']:
                color = mix(color, texture(surface['second'], uv).outputs[0], vertex.outputs['Alpha'])
            if surface['detail']:
                frequency, strength = surface['detail_params']
                detail_uv = node('ShaderNodeVectorMath')
                detail_uv.operation = 'SCALE'
                detail_uv.inputs['Scale'].default_value = frequency
                link(uv, detail_uv.inputs[0])
                detail = texture(surface['detail'], detail_uv.outputs[0])
                color = mix(color, mix(detail.outputs[0], detail.outputs[0], 1., 'ADD'), strength, 'MULTIPLY')
            color = mix(color, vertex.outputs[0], 1., 'MULTIPLY')
            if not surface['unlit']:
                light_uv = node('ShaderNodeUVMap')
                light_uv.uv_map = 'Lightmap'
                atlas = texture('atlas', light_uv.outputs[0])
                atlas.extension = 'EXTEND'
                baked = mix(atlas.outputs[0], atlas.outputs[0], 1., 'ADD')
                lit = mix(color, baked, 1., 'MULTIPLY')
                color = mix(lit, color, base.outputs['Alpha']) if surface['selfillum'] else lit
            (low, high, density), fog = data['fog']
            if density:
                # Fog depth comes from the projected view axis, in Blender metres.
                depth = node('ShaderNodeMapRange')
                depth.inputs['From Min'].default_value = low * scale
                depth.inputs['From Max'].default_value = high * scale
                link(node('ShaderNodeCameraData').outputs['View Z Depth'], depth.inputs[0])
                limit = node('ShaderNodeMath')
                limit.operation = 'MINIMUM'
                limit.inputs[1].default_value = density
                link(depth.outputs[0], limit.inputs[0])
                color = mix(color, (*fog, 1.), limit.outputs[0])
            emission = node('ShaderNodeEmission')
            link(color, emission.inputs[0])
            shader = emission
            if surface['transparent'] or surface['mask']:
                mat.surface_render_method = 'BLENDED'
                alpha = node('ShaderNodeMath')
                alpha.operation = 'GREATER_THAN' if surface['mask'] else 'MULTIPLY'
                alpha.inputs[1].default_value = surface['mask'] or surface['alpha']
                link(base.outputs['Alpha'], alpha.inputs[0])
                transparent = node('ShaderNodeBsdfTransparent')
                if surface.get('additive'):
                    # Pass through the background. Black texels add no light.
                    link(alpha.outputs[0], emission.inputs['Strength'])
                    shader = node('ShaderNodeAddShader')
                    link(transparent.outputs[0], shader.inputs[0])
                    link(emission.outputs[0], shader.inputs[1])
                else:
                    shader = node('ShaderNodeMixShader')
                    link(alpha.outputs[0], shader.inputs[0])
                    link(transparent.outputs[0], shader.inputs[1])
                    link(emission.outputs[0], shader.inputs[2])
            link(shader.outputs[0], tree.nodes.get('Material Output').inputs[0])
            add_mesh(scene, arrays[surface['batch']], scale, mat)


def sourceio_scene(scene, request, scale, folder):
    import bpy
    from SourceIO.blender_bindings.utils import texture_utils
    from SourceIO.library.utils import TinyPath

    # SourceIO otherwise prefers creating image sequences in the game directory.
    frame_dir = folder / 'sequences'
    frame_dir.mkdir(exist_ok=True)
    texture_utils.get_frame_cache_dir = lambda asset_roots=None: TinyPath(str(frame_dir))

    settings = scene.sourceio_props
    settings.use_instances = True
    settings.import_materials = True
    for path in request['mounts']:
        item = settings.mounted_resources.add()
        item.path = path
        item.hash = item.name = Path(path).name
    imported = bpy.ops.sourceio.bsp(
        filepath=request['bsp'], steam_app_id='240', discover_resources=False,
        scale=scale, load_static_props=True, import_textures=True,
    )
    if 'FINISHED' not in imported:
        raise RuntimeError('Failed to import BSP')
    pak = settings.mounted_resources.add()
    pak.path = request['bsp']
    pak.hash = pak.name = Path(pak.path).name
    props = [o for o in scene.objects if o.get('entity_data', {}).get('type') == 'static_props']
    if props:
        bpy.ops.object.select_all(action='DESELECT')
        for obj in props:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = props[0]
        bpy.ops.sourceio.load_placeholder()
    return props


def run(folder):
    import bpy
    from mathutils import Matrix

    scale = 0.01905  # SourceIO 6.1.0's default metres per Source 1 unit.
    request = json.loads((folder / 'request.json').read_text(encoding='utf-8'))
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    scene = bpy.context.scene
    start = perf_counter()
    if 'baked' in request:
        details = request['baked']
        baked_scene(scene, details, scale)
        prop_count = details['stats']['props']
        unresolved = details['missing']
    else:
        props = sourceio_scene(scene, request, scale, folder)
        prop_count = len(props)
        unresolved = [o.name for o in props if not o.instance_collection]
    report = dict(
        version=bpy.app.version_string,
        import_seconds=round(perf_counter() - start, 3),
        meshes=sum(o.type == 'MESH' for o in scene.objects),
        lights=sum(o.type == 'LIGHT' for o in scene.objects),
        static_props=prop_count, unresolved=unresolved,
        materials=len(bpy.data.materials), images=len(bpy.data.images), frames=[],
    )

    if 'baked' in request:
        report['stats'] = details['stats']

    def checkpoint():
        (folder / 'result.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')

    checkpoint()
    camera = bpy.data.cameras.new('TrickSurf')
    camera.sensor_fit = 'VERTICAL'
    camera.sensor_height = 24
    camera.shift_x, camera.shift_y = camera_shift(request['size'][1])
    camera.clip_start = 2 * scale
    camera.clip_end = 70000 * scale
    scene.camera = bpy.data.objects.new('Replay', camera)
    scene.collection.objects.link(scene.camera)
    scene.render.engine = 'BLENDER_EEVEE_NEXT'
    scene.eevee.taa_render_samples = request['samples']
    scene.render.resolution_x, scene.render.resolution_y = request['size']
    scene.render.resolution_percentage = 100
    scene.render.fps = request['fps']
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGB'
    scene.render.image_settings.compression = 10
    scene.view_settings.view_transform = 'Raw' if 'baked' in request else 'Standard'
    if 'baked' in request:
        # Studio stores an RGB multiplier. Blender's exposure unit is stops.
        scene.view_settings.exposure = math.log2(details.get('exposure', 1.))
    spool = Path(request['spool']) if 'spool' in request else None
    for frame in request['frames']:
        scene.frame_set(frame['local'] + 1)
        loc, rot, camera.lens = camera_parameters(
            frame['eye'], frame['pitch'], frame['yaw'], frame['fov'], scale,
        )
        scene.camera.matrix_world = Matrix.Translation(loc) @ Matrix(rot).to_4x4()
        index = frame['frame']
        frame_path = spool / 'render.png' if spool else folder / f'{index:06d}.png'
        if spool:
            expires = perf_counter() + request['timeout']
            while (spool / f'{index - 2:06d}.png').exists():
                if perf_counter() >= expires:
                    raise TimeoutError('Trial encoder stopped consuming frames')
                sleep(.01)
        scene.render.filepath = str(frame_path)
        start = perf_counter()
        result = bpy.ops.render.render(write_still=True)
        if 'FINISHED' not in result or not frame_path.stat().st_size:
            raise RuntimeError(f'Missing frame {frame_path.name}')
        if spool:
            frame_path.replace(spool / f'{index:06d}.png')
        report['frames'].append(dict(frame=index, seconds=round(perf_counter() - start, 4)))
        if not spool or len(report['frames']) % 120 == 0:
            checkpoint()
    if spool:
        checkpoint()


if __name__ == '__main__':
    run(Path(sys.argv[sys.argv.index('--') + 1]))
