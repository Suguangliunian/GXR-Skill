import argparse
import os
import shutil
import tempfile
from pathlib import Path

from common import DRAWINGS, bpy_run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--tolerance', type=float, default=0.1)
    parser.add_argument('--trust-code', action='store_true')
    args = parser.parse_args()
    if args.source.suffix.lower() in DRAWINGS:
        from cad_render_svg import render_svg

        render_svg(args.source, args.out / 'preview.svg')
        return
    from cad_extract_3d import extract

    mesh, _ = extract(args.source, args.tolerance, args.trust_code)
    if os.getenv('BLENDER_PYTHON') or os.getenv('BLENDER') or shutil.which('blender'):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'geometry.stl'
            mesh.export(source)
            bpy_run('shot_artifact.py', source, args.out, 8)
        return
    from render_cad_preview import render

    resolution = int(os.getenv('ARTIFACT_RES', '800'))
    size = (resolution, resolution)
    for index in range(8):
        render(mesh, args.out / f'orbit-{index + 1:02}.png', 45 * index, 25, size)
    render(mesh, args.out / 'top.png', 0, 90, size)
    parts = sorted(mesh.split(only_watertight=False), key=lambda part: part.area, reverse=True)
    for part_index, part in enumerate(parts[: int(os.getenv('ARTIFACT_DETAIL_COUNT', '3'))]):
        for index in range(5):
            render(part, args.out / f'detail-{part_index + 1}-{index + 1}.png', 72 * index, 28, size)


if __name__ == '__main__':
    main()
