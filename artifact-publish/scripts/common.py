import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
SCRIPTS = ROOT / 'scripts'
IMAGES = {'.jpg', '.jpeg', '.png', '.webp'}
MOVIES = {'.mp4', '.mov', '.webm'}
DRAWINGS = {'.kicad_pcb', '.vsp3', '.cpacs'}
MODELS = {
    '.step',
    '.stp',
    '.igs',
    '.iges',
    '.fcstd',
    '.stl',
    '.obj',
    '.ply',
    '.glb',
    '.3dm',
    '.vtk',
    '.urdf',
    '.usd',
    '.usda',
    '.usdc',
    '.fbx',
}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
    os.replace(stream.name, path)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inside(root, relative):
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError(f'路径超出输入范围：{relative}')
    return target


def files(root):
    if root.is_file():
        yield root
        return
    for directory, names, filenames in os.walk(root):
        base = Path(directory)
        names[:] = sorted(
            name
            for name in names
            if not name.startswith('.')
            and name not in {'__pycache__', 'node_modules', 'inspection'}
            and not (base / name).is_symlink()
            and not (base / name).is_junction()
        )
        for name in sorted(filenames):
            path = base / name
            if not name.startswith('.') and path.is_file() and not path.is_symlink():
                yield path


def cad_file(path):
    ext = path.suffix.lower()
    if path.name == 'HullParameterization.py' and path.with_name('design.csv').exists():
        return True
    if ext in MODELS | DRAWINGS:
        return True
    if ext in {'.xml', '.py'}:
        with path.open('rb') as stream:
            header = stream.read(4096).lower()
        return any(tag in header for tag in (b'<mujoco', b'<cpacs', b'import cadquery', b'from cadquery'))
    return False


def bpy_run(script, *args):
    bpy_python = os.getenv('BLENDER_PYTHON')
    blender = os.getenv('BLENDER') or shutil.which('blender')
    if blender and not bpy_python:
        command = [
            blender,
            '-b',
            '--factory-startup',
            '--disable-autoexec',
            '--python-exit-code',
            '2',
            '-P',
            str(SCRIPTS / script),
            '--',
        ]
    else:
        command = [bpy_python or sys.executable, str(SCRIPTS / script)]
    subprocess.run([*command, *map(str, args)], check=True)


@contextmanager
def staging(out, name):
    target = out / name
    if target.exists() and not (out / '.artifact-output').exists():
        raise ValueError(f'请使用单独输出目录，已有 {target}')
    with tempfile.TemporaryDirectory(dir=out, prefix='.stage-') as scratch:
        stage = Path(scratch) / name
        stage.mkdir()
        yield stage
        backup = Path(scratch) / 'previous'
        if target.exists():
            target.rename(backup)
        try:
            stage.rename(target)
        except BaseException:
            if backup.exists():
                backup.rename(target)
            raise
        (out / '.artifact-output').touch()


def make_site(site, data, page):
    for filename in ('studio.css', 'viewer.js', f'{page}.js'):
        shutil.copyfile(ASSETS / filename, site / filename)
    metadata = json.dumps(data, ensure_ascii=False, allow_nan=False).replace('<', r'\u003c')
    (site / 'content.js').write_text('const content = ' + metadata + ';\n', encoding='utf-8')
    html = (ASSETS / f'{page}.html').read_text(encoding='utf-8')
    if data.get('hasModels'):
        vendor = ASSETS / 'vendor'
        for source in vendor.iterdir():
            if source.is_dir() and data.get('draco'):
                shutil.copytree(source, site / 'vendor' / source.name, dirs_exist_ok=True)
            elif source.is_file():
                (site / 'vendor').mkdir(exist_ok=True)
                shutil.copyfile(source, site / 'vendor' / source.name)
    else:
        html = html.replace('<script type="module" src="vendor/model-viewer.min.js"></script>', '')
    (site / 'index.html').write_text(html, encoding='utf-8')
