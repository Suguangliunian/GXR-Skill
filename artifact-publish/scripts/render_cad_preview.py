import argparse
from pathlib import Path

import numpy as np
import trimesh
from common import bpy_run, write_json
from numba import njit
from PIL import Image


@njit
def raster(points, faces, colors, width, height):
    depth = np.full((height, width), -np.inf)
    frame = np.empty((height, width, 3), dtype=np.uint8)
    frame[:, :, 0] = 25
    frame[:, :, 1] = 35
    frame[:, :, 2] = 46
    for index, face in enumerate(faces):
        ax, ay, az = points[face[0]]
        bx, by, bz = points[face[1]]
        cx, cy, cz = points[face[2]]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(area) < 1e-12:
            continue
        for row in range(max(0, int(min(ay, by, cy))), min(height, int(max(ay, by, cy)) + 1)):
            for col in range(max(0, int(min(ax, bx, cx))), min(width, int(max(ax, bx, cx)) + 1)):
                beta = ((col - ax) * (cy - ay) - (row - ay) * (cx - ax)) / area
                gamma = ((row - ay) * (bx - ax) - (col - ax) * (by - ay)) / area
                if min(beta, gamma, 1 - beta - gamma) < -1e-8:
                    continue
                distance = az + beta * (bz - az) + gamma * (cz - az)
                if distance > depth[row, col]:
                    depth[row, col] = distance
                    frame[row, col] = colors[index]
    return frame


def render(mesh, path, azimuth=38, elevation=29, size=(960, 720)):
    yaw, pitch = np.radians([azimuth, elevation])
    eye = np.array([np.sin(yaw) * np.cos(pitch), -np.cos(yaw) * np.cos(pitch), np.sin(pitch)])
    right = np.array([np.cos(yaw), np.sin(yaw), 0.0])
    up = np.cross(eye, right)
    projected = (mesh.vertices - mesh.bounds.mean(axis=0)) @ np.array([right, -up, eye]).T
    plane = projected[:, :2]
    canvas = np.array(size) * 2
    scale = 0.84 * min(canvas / np.maximum(np.ptp(plane, axis=0), 1e-12))
    plane -= (plane.max(axis=0) + plane.min(axis=0)) / 2
    plane[:] = plane * scale + canvas / 2
    normals = mesh.face_normals.copy()
    normals[normals @ eye < 0] *= -1
    key = np.clip(normals @ (0.63 * up - 0.50 * right + 0.58 * eye), 0, 1)
    rim = np.clip(normals @ (0.88 * right + 0.43 * up), 0, 1)
    light = 0.38 + 0.59 * key + 0.28 * rim
    colors = np.clip(light[:, None] * [183, 212, 230] + 20 * key[:, None] ** 16, 0, 255).astype('uint8')
    image = Image.fromarray(raster(np.asarray(projected), np.asarray(mesh.faces), colors, *canvas))
    image.resize(size, Image.Resampling.LANCZOS).save(path)


def preview(source, out, tolerance=0.1, max_tris=0, cycles=False, trust=False):
    from cad_extract_3d import extract

    out.mkdir(parents=True, exist_ok=True)
    if source.suffix.lower() in {'.usd', '.usda', '.usdc', '.fbx'}:
        bpy_run('shot_artifact.py', source, out, 1, '--preview', '--max-tris', max_tris)
        return
    mesh, units = extract(source, tolerance, trust)
    if mesh.is_empty or not np.isfinite(mesh.vertices).all() or mesh.area <= 0:
        raise ValueError('empty or invalid geometry')
    original = len(mesh.faces)
    dimensions = mesh.extents.tolist()
    if max_tris and original > max_tris:
        mesh = mesh.simplify_quadric_decimation(face_count=max_tris)
    if mesh.is_watertight and mesh.volume < 0:
        mesh.invert()
    glb = mesh.copy()
    if units == 'mm':
        glb.apply_scale(0.001)
    glb.apply_transform(trimesh.transformations.rotation_matrix(-np.pi / 2, [1, 0, 0]))
    if not glb.visual.defined:
        material = trimesh.visual.material.PBRMaterial(
            baseColorFactor=[169, 199, 222, 255], metallicFactor=0.17, roughnessFactor=0.44, doubleSided=True
        )
        glb.visual = trimesh.visual.TextureVisuals(material=material)
    glb.export(out / 'model.glb', include_normals=True)
    if cycles:
        bpy_run('shot_artifact.py', out / 'model.glb', out, 1, '--preview')
    else:
        render(mesh, out / 'preview.png')
    write_json(
        out / 'geometry.json',
        {
            'unit': units,
            'dimensions': dimensions,
            'up': 'Y',
            'triangles': len(mesh.faces),
            'original': original,
            'renderer': 'Cycles' if cycles else 'CPU orthographic',
        },
    )


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--max-tris', type=int, default=0)
    parser.add_argument('--cycles', action='store_true')
    parser.add_argument('--tolerance', type=float, default=0.1)
    args = parser.parse_args()
    preview(args.source, args.out, args.tolerance, args.max_tris, args.cycles)
