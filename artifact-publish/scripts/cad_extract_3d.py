import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import trimesh
from common import inside
from defusedxml import ElementTree


def combined(meshes):
    if not meshes:
        raise ValueError('no readable mesh data')
    return trimesh.util.concatenate(meshes)


def vtk_mesh(path):
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkFiltersCore import vtkTriangleFilter
    from vtkmodules.vtkIOLegacy import vtkPolyDataReader

    reader = vtkPolyDataReader()
    reader.SetFileName(str(path))
    triangles = vtkTriangleFilter()
    triangles.SetInputConnection(reader.GetOutputPort())
    triangles.Update()
    data = triangles.GetOutput()
    if not data.GetNumberOfPolys():
        raise ValueError('VTK PolyData contains no polygons')
    return trimesh.Trimesh(
        vtk_to_numpy(data.GetPoints().GetData()).copy(),
        vtk_to_numpy(data.GetPolys().GetConnectivityArray()).reshape(-1, 3).copy(),
    )


def rhino(path):
    import rhino3dm as rw

    scene = rw.File3dm.Read(str(path))
    meshes = []
    for item in scene.Objects:
        geom = item.Geometry
        if isinstance(geom, rw.Surface):
            geom = rw.Brep.CreateFromSurface(geom)
        parts = (
            [face.GetMesh(rw.MeshType.Render) for face in geom.Faces] if isinstance(geom, rw.Brep) else [geom]
        )
        for part in parts:
            if not isinstance(part, rw.Mesh):
                continue
            faces = []
            for first, second, third, fourth in part.Faces:
                faces.append([first, second, third])
                if third != fourth:
                    faces.append([first, third, fourth])
            meshes.append(trimesh.Trimesh([(pt.X, pt.Y, pt.Z) for pt in part.Vertices], faces))
    mesh = combined(meshes)
    factors = {
        'Millimeters': 0.001,
        'Meters': 1,
        'Centimeters': 0.01,
        'Inches': 0.0254,
        'Feet': 0.3048,
        'Kilometers': 1000,
        'Yards': 0.9144,
    }
    mesh.apply_scale(factors[scene.Settings.ModelUnitSystem.name])
    return mesh


def numbers(node, key, default='0 0 0'):
    return np.array([float(value) for value in node.get(key, default).split()])


def urdf(path):
    def pose(parent):
        origin = parent.find('origin')
        if origin is None:
            return np.eye(4)
        transform = trimesh.transformations.euler_matrix(*numbers(origin, 'rpy'))
        transform[:3, 3] = numbers(origin, 'xyz')
        return transform

    root = ElementTree.parse(path).getroot()
    parents = {
        joint.find('child').get('link'): (joint.find('parent').get('link'), pose(joint))
        for joint in root.findall('joint')
    }
    meshes = []
    for link in root.findall('link'):
        name = link.get('name')
        relative = np.eye(4)
        seen = set()
        while name in parents:
            if name in seen:
                raise ValueError('cyclic URDF tree')
            seen.add(name)
            name, transform = parents[name]
            relative = transform @ relative
        for visual in link.findall('visual') or link.findall('collision'):
            geom = visual.find('geometry')[0]
            if geom.tag == 'mesh':
                filename = geom.attrib['filename'].removeprefix('package://')
                mesh = trimesh.load_mesh(inside(path.parent, filename), skip_materials=True)
                mesh.apply_scale(numbers(geom, 'scale', '1 1 1'))
            elif geom.tag == 'box':
                mesh = trimesh.creation.box(numbers(geom, 'size'))
            elif geom.tag == 'sphere':
                mesh = trimesh.creation.icosphere(radius=float(geom.attrib['radius']))
            elif geom.tag == 'cylinder':
                mesh = trimesh.creation.cylinder(float(geom.attrib['radius']), float(geom.attrib['length']))
            else:
                raise ValueError(f'unsupported URDF geometry {geom.tag}')
            color = visual.find('material/color')
            if color is not None:
                mesh.visual.face_colors = (255 * numbers(color, 'rgba')).astype('uint8')
            meshes.append(mesh.apply_transform(relative @ pose(visual)))
    return combined(meshes)


def skeleton(path):
    root = ElementTree.parse(path).getroot()
    compiler = root.find('compiler')
    degrees = compiler is None or compiler.get('angle') != 'radian'
    positions, segments, joints = {}, [], []

    def visit(body, parent):
        angles = numbers(body, 'euler')
        pose = trimesh.transformations.euler_matrix(*(np.radians(angles) if degrees else angles), axes='rxyz')
        if 'quat' in body.attrib:
            pose = trimesh.transformations.quaternion_matrix(numbers(body, 'quat'))
        pose[:3, 3] = numbers(body, 'pos')
        world = parent @ pose
        center = world[:3, 3]
        positions[body.get('name')] = center
        segments.append((parent[:3, 3], center))
        for joint in body.findall('joint'):
            joints.append(center + world[:3, :3] @ numbers(joint, 'pos'))
        for geom in body.findall('geom'):
            if 'fromto' in geom.attrib:
                segments.append(trimesh.transform_points(numbers(geom, 'fromto').reshape(2, 3), world))
        for child in body.findall('body'):
            visit(child, world)

    for body in root.findall('worldbody/body'):
        visit(body, np.eye(4))
    for constraint in root.findall('equality/*'):
        if all(constraint.get(key) in positions and constraint.get(key) for key in ('body1', 'body2')):
            segments.append(tuple(positions[constraint.get(key)] for key in ('body1', 'body2')))
    lengths = [np.linalg.norm(end - start) for start, end in segments]
    if not any(lengths):
        raise ValueError('no kinematic links')
    radius = max(lengths) * 0.018
    meshes = [
        trimesh.creation.cylinder(radius=radius, segment=[start, end])
        for start, end in segments
        if np.linalg.norm(end - start) > 1e-10
    ]
    meshes.extend(trimesh.creation.icosphere(2, radius * 2).apply_translation(pt) for pt in joints)
    return combined(meshes)


def trusted_script(path, trust):
    if not trust:
        raise ValueError('需要先审核脚本并显式传入 --trust-code')
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / 'result.stl'
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in {'SYSTEMROOT', 'TEMP', 'TMP', 'PATH', 'WINDIR', 'LANG', 'LD_LIBRARY_PATH'}
        }
        subprocess.run(
            [
                sys.executable,
                '-I',
                str(Path(__file__).with_name('run_design.py')),
                str(path.resolve()),
                str(target),
            ],
            check=True,
            timeout=180,
            cwd=temp,
            env=env,
        )
        return trimesh.load_mesh(target)


def extract(path, tolerance=0.1, trust=False):
    ext = path.suffix.lower()
    if ext in {'.step', '.stp', '.iges', '.igs', '.fcstd'}:
        from step2stl import tessellate

        return tessellate(path, tolerance), 'mm'
    if ext == '.3dm':
        return rhino(path), 'm'
    if ext == '.vtk':
        return vtk_mesh(path), 'unknown'
    if ext == '.urdf':
        return urdf(path), 'm'
    if ext == '.xml':
        return skeleton(path), 'm'
    if ext == '.py':
        return trusted_script(path, trust), 'm' if path.name == 'HullParameterization.py' else 'mm'
    scene = trimesh.load_scene(path, skip_materials=True, allow_remote=False)
    return scene.to_mesh(), 'm' if ext == '.glb' else 'unknown'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--trust-code', action='store_true')
    args = parser.parse_args()
    extract(args.source, trust=args.trust_code)[0].export(args.out)
