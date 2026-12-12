import argparse
import json
import struct
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dump_render_params import describe


def volume_only(mat):
    if not mat or not mat.use_nodes:
        return False
    return any(
        node.type == 'OUTPUT_MATERIAL'
        and node.inputs['Volume'].is_linked
        and not node.inputs['Surface'].is_linked
        for node in mat.node_tree.nodes
    )


def export(args):
    bpy.ops.wm.open_mainfile(filepath=str(args.source), use_scripts=False)
    params = describe()
    args.dest.parent.mkdir(parents=True, exist_ok=True)
    objects = list(bpy.context.scene.objects)
    omitted, simplified, materials = [], [], []
    lights = sorted(
        [obj for obj in objects if obj.type == 'LIGHT'], key=lambda obj: obj.data.energy, reverse=True
    )
    for obj in objects:
        if (
            obj.hide_render
            or obj in lights[args.max_lights :]
            or (obj.type == 'MESH' and obj.data.materials and all(map(volume_only, obj.data.materials)))
        ):
            omitted.append(obj.name)
            bpy.data.objects.remove(obj, do_unlink=True)
    objects = list(bpy.context.scene.objects)
    meshes = {
        obj: sum(len(face.vertices) - 2 for face in obj.data.polygons)
        for obj in objects
        if obj.type == 'MESH'
    }
    total = sum(meshes.values())
    ratio = min(args.decimate, args.max_triangles / max(1, total)) if args.max_triangles else args.decimate
    for obj in objects:
        if obj.type == 'CURVE':
            if args.curve_resolution is not None:
                obj.data.resolution_u = min(args.curve_resolution, obj.data.resolution_u)
            if args.bevel_resolution is not None:
                obj.data.bevel_resolution = min(args.bevel_resolution, obj.data.bevel_resolution)
            if args.curve_point_decimate > 1:
                for spline in list(obj.data.splines):
                    if spline.type not in ('POLY', 'NURBS') or len(spline.points) < 5:
                        continue
                    indices = list(range(0, len(spline.points) - 1, args.curve_point_decimate)) + [
                        len(spline.points) - 1
                    ]
                    new = obj.data.splines.new(spline.type)
                    new.points.add(len(indices) - 1)
                    for point, index in zip(new.points, indices):
                        point.co = spline.points[index].co
                        point.radius = spline.points[index].radius
                    new.use_cyclic_u = spline.use_cyclic_u
                    new.material_index = spline.material_index
                    if new.type == 'NURBS':
                        new.order_u = min(spline.order_u, len(indices))
                        new.use_endpoint_u = spline.use_endpoint_u
                    obj.data.splines.remove(spline)
                    simplified.append(obj.name)
        if args.subsurf_cap is not None:
            for modifier in obj.modifiers:
                if modifier.type == 'SUBSURF':
                    modifier.levels = min(modifier.levels, args.subsurf_cap)
        if (
            obj in meshes
            and ratio < 1
            and (args.max_triangles or meshes[obj] >= args.decimate_threshold)
            and not obj.data.shape_keys
            and not obj.find_armature()
        ):
            obj.modifiers.new('Delivery', 'DECIMATE').ratio = ratio
            simplified.append(obj.name)
    for mat in bpy.data.materials:
        if mat.use_nodes and not mat.library:
            for node in mat.node_tree.nodes:
                if node.type == 'BSDF_PRINCIPLED':
                    color = node.inputs['Base Color']
                    if color.is_linked and color.links[0].from_node.type in {
                        'TEX_NOISE',
                        'TEX_VORONOI',
                        'VALTORGB',
                    }:
                        origin = color.links[0].from_node
                        color.default_value = (
                            origin.color_ramp.evaluate(0.5)
                            if origin.type == 'VALTORGB'
                            else mat.diffuse_color
                        )
                        mat.node_tree.links.remove(color.links[0])
                        materials.append(mat.name)
    animated = args.animations if args.animations is not None else bool(bpy.data.actions)
    options = {
        'filepath': str(args.dest),
        'export_format': 'GLB',
        'export_lights': True,
        'export_cameras': True,
        'export_animations': animated,
        'export_apply': bool(simplified) and not any(obj.data.shape_keys for obj in meshes),
    }
    if not meshes and not any(obj.type in ('CURVE', 'FONT', 'SURFACE') for obj in objects):
        raise ValueError('scene has no renderable geometry')
    try:
        result = bpy.ops.export_scene.gltf(**options, export_draco_mesh_compression_enable=args.draco)
    except (RuntimeError, TypeError) as error:
        if not args.draco:
            raise
        print('Draco fallback:', type(error).__name__)
        result = bpy.ops.export_scene.gltf(**options)
    if 'FINISHED' not in result:
        raise RuntimeError('GLB export failed')
    with args.dest.open('rb') as stream:
        stream.seek(12)
        length, chunk = struct.unpack('<I4s', stream.read(8))
        if chunk != b'JSON':
            raise ValueError('expected GLB JSON chunk')
        gltf = json.loads(stream.read(length))
    if not gltf.get('meshes'):
        raise ValueError('exported GLB contains no mesh')
    stats = {
        'omitted': omitted,
        'simplified': simplified,
        'approximate_colors': materials,
        'rawTriangles': total,
        'extensions': gltf.get('extensionsUsed', []),
        'animated': bool(gltf.get('animations')),
    }
    for filename, value in [('glb_stats.json', stats), ('render_params.json', params)]:
        args.dest.with_name(filename).write_text(
            json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8'
        )


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('dest', type=Path)
    parser.add_argument('--max-lights', type=int, default=12)
    parser.add_argument('--max-triangles', type=int)
    parser.add_argument('--decimate', type=float, default=1)
    parser.add_argument('--decimate-threshold', type=int, default=200000)
    parser.add_argument('--curve-resolution', type=int)
    parser.add_argument('--bevel-resolution', type=int)
    parser.add_argument('--subsurf-cap', type=int)
    parser.add_argument('--curve-point-decimate', type=int, default=1)
    parser.add_argument('--animations', action=argparse.BooleanOptionalAction)
    parser.add_argument('--draco', action='store_true')
    export(parser.parse_args(sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else None))
