import argparse
import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def load(source):
    if source == 'NONE':
        return
    suffix = Path(source).suffix.lower()
    if suffix == '.blend':
        bpy.ops.wm.open_mainfile(filepath=source, use_scripts=False)
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    loaders = {
        '.stl': bpy.ops.wm.stl_import,
        '.obj': bpy.ops.wm.obj_import,
        '.glb': bpy.ops.import_scene.gltf,
        '.fbx': bpy.ops.import_scene.fbx,
        '.usd': bpy.ops.wm.usd_import,
        '.usda': bpy.ops.wm.usd_import,
        '.usdc': bpy.ops.wm.usd_import,
    }
    loaders[suffix](filepath=source)


def frame(objects):
    points = [obj.matrix_world @ Vector(point) for obj in objects for point in obj.bound_box]
    center = Vector([(max(axis) + min(axis)) / 2 for axis in zip(*points)])
    return center, max((point - center).length for point in points)


def studio(out, count, preview, limit, source):
    scene = bpy.context.scene
    meshes = [
        obj
        for obj in scene.objects
        if obj.type in ('MESH', 'CURVE', 'FONT', 'SURFACE')
        and not obj.hide_render
        and obj.dimensions.length > 0
    ]
    if not meshes:
        raise SystemExit(2)
    meshes.sort(key=lambda obj: obj.dimensions.length, reverse=True)
    focus = [
        obj
        for obj in meshes
        if obj.dimensions.z > 0.002 * obj.dimensions.length
        or not any(word in obj.name.lower() for word in ('floor', 'ground', 'plane'))
    ] or meshes
    if len(focus) > 2 and focus[0].dimensions.length > 8 * focus[1].dimensions.length:
        focus = focus[1:]
    focus = [obj for obj in focus if obj.dimensions.length > 0.01 * focus[0].dimensions.length]
    if preview and source.lower().endswith(('.usd', '.usda', '.usdc', '.fbx')):
        for obj in meshes:
            if obj.type == 'MESH':
                import bmesh

                edit = bmesh.new()
                edit.from_mesh(obj.data)
                bmesh.ops.recalc_face_normals(edit, faces=edit.faces[:])
                edit.to_mesh(obj.data)
                edit.free()
                triangles = sum(len(face.vertices) - 2 for face in obj.data.polygons)
                if limit and triangles > limit:
                    obj.modifiers.new('Preview', 'DECIMATE').ratio = limit / triangles
        bpy.ops.export_scene.gltf(filepath=str(out / 'model.glb'), export_apply=True, export_yup=True)
        import json

        points = [obj.matrix_world @ Vector(point) for obj in meshes for point in obj.bound_box]
        dimensions = [max(axis) - min(axis) for axis in zip(*points)]
        faces = sum(
            len(face.vertices) - 2 for obj in meshes if obj.type == 'MESH' for face in obj.data.polygons
        )
        (out / 'geometry.json').write_text(
            json.dumps({'unit': 'm', 'dimensions': dimensions, 'triangles': faces}), encoding='utf-8'
        )
    for obj in scene.objects:
        if obj.type == 'LIGHT':
            obj.hide_render = True
    scene.world = bpy.data.worlds.new('Studio')
    scene.world.color = (0.32, 0.34, 0.38)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = int(os.getenv('ARTIFACT_SAMPLES', '8'))
    scene.cycles.use_denoising = True
    scene.render.use_compositing = scene.render.use_sequencer = scene.render.film_transparent = False
    if os.getenv('ARTIFACT_RENDER_THREADS'):
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = int(os.environ['ARTIFACT_RENDER_THREADS'])
    size = int(os.getenv('ARTIFACT_RES', '960' if preview else '800'))
    scene.render.resolution_percentage = 100
    scene.render.resolution_x = size
    scene.render.resolution_y = size * 3 // 4 if preview else size
    scene.render.image_settings.file_format = 'PNG'
    if preview or os.getenv('ARTIFACT_STATIC_CAD') == '1':
        clay = bpy.data.materials.new('Satin')
        clay.diffuse_color = (0.52, 0.67, 0.79, 1)
        bpy.context.view_layer.material_override = clay
    for angles, energy in [((0.6, -0.55, 0.4), 3), ((1, 0.7, 2.8), 1.4), ((-1.2, 0, 0), 2)]:
        light = bpy.data.lights.new('Studio', 'SUN')
        light.energy = energy
        obj = bpy.data.objects.new('Studio', light)
        scene.collection.objects.link(obj)
        obj.rotation_euler = angles
    camera = bpy.data.objects.new('Shot', bpy.data.cameras.new('Shot'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = 'ORTHO'

    def shot(objects, name, angle, pitch=0.48):
        center, radius = frame(objects)
        offset = Vector(
            (math.cos(angle) * math.cos(pitch), math.sin(angle) * math.cos(pitch), math.sin(pitch))
        )
        camera.location = center + offset * radius * 4
        camera.rotation_euler = (-offset).to_track_quat('-Z', 'Y').to_euler()
        camera.data.ortho_scale = radius * (2.9 if preview else 2.25)
        camera.data.clip_start = max(0.00001, radius * 0.001)
        camera.data.clip_end = max(100, radius * 12)
        scene.render.filepath = str(out / (name + '.png'))
        bpy.ops.render.render(write_still=True)

    if preview:
        shot(focus, 'preview', -0.8)
        return
    for index in range(count):
        shot(focus, f'orbit-{index + 1:02}', 2 * math.pi * index / count)
    shot(focus, 'top', 0, math.pi / 2)
    for number, obj in enumerate(focus[: int(os.getenv('ARTIFACT_DETAIL_COUNT', '3'))]):
        for other in meshes:
            other.hide_render = other != obj
        for index in range(5):
            shot([obj], f'detail-{number + 1}-{index + 1}', 2 * math.pi * index / 5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('out', type=Path)
    parser.add_argument('count', type=int, nargs='?', default=8)
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--max-tris', type=int, default=0)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else None)
    args.out.mkdir(parents=True, exist_ok=True)
    load(args.source)
    studio(args.out.resolve(), args.count, args.preview, args.max_tris, args.source)
