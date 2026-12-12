import argparse
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import trimesh
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.IFSelect import IFSelect_RetDone
from OCP.IGESControl import IGESControl_Reader
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Shape


def shapes(source):
    suffix = source.suffix.lower()
    if suffix == '.fcstd':
        with zipfile.ZipFile(source) as archive, tempfile.TemporaryDirectory() as tmp:
            brep = Path(tmp) / 'shape.brp'
            for item in archive.infolist():
                if item.filename.lower().endswith(('.brp', '.brep')):
                    brep.write_bytes(archive.read(item))
                    shape = TopoDS_Shape()
                    if BRepTools.Read_s(shape, str(brep), BRep_Builder()):
                        yield shape
        return
    reader = IGESControl_Reader() if suffix in {'.igs', '.iges'} else STEPControl_Reader()
    if reader.ReadFile(str(source)) != IFSelect_RetDone or reader.TransferRoots() == 0:
        raise ValueError('OCP could not transfer CAD roots')
    yield reader.OneShape()


def tessellate(source, tolerance=0.1):
    if tolerance <= 0:
        raise ValueError('tolerance must be positive')
    vertices, faces = [], []
    for shape in shapes(source):
        BRepMesh_IncrementalMesh(shape, tolerance, False, 0.35, False)
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            face = TopoDS.Face_s(explorer.Current())
            explorer.Next()
            location = TopLoc_Location()
            mesh = BRep_Tool.Triangulation_s(face, location)
            if mesh is None:
                continue
            transform = location.Transformation()
            base = len(vertices) - 1
            vertices.extend(
                mesh.Node(index).Transformed(transform).Coord() for index in range(1, mesh.NbNodes() + 1)
            )
            reverse = face.Orientation() == TopAbs_REVERSED
            for index in range(1, mesh.NbTriangles() + 1):
                triangle = mesh.Triangle(index).Get()
                faces.append(tuple(base + node for node in (triangle[::-1] if reverse else triangle)))
    if not faces:
        raise ValueError('no triangulable surface')
    return trimesh.Trimesh(np.asarray(vertices), np.asarray(faces), units='mm')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tolerance', type=float, default=0.1)
    args = parser.parse_args()
    tessellate(args.source, args.tolerance).export(args.out, file_type='stl')
