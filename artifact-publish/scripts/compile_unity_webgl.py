import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from common import ASSETS, IMAGES, MOVIES, files


def collect_desktop(root, target):
    binaries = [
        path
        for path in files(root)
        if path.suffix.lower() in {'.x86_64', '.exe'} and (path.parent / (path.stem + '_Data')).is_dir()
    ]
    if not binaries:
        raise ValueError('需要包含同名 _Data 目录的 Unity 桌面构建')
    for binary in binaries:
        dest = target / binary.stem
        dest.mkdir(exist_ok=True)
        for child in binary.parent.iterdir():
            if child.name == binary.stem + '_Data' or child.name == 'MonoBleedingEdge':
                shutil.copytree(child, dest / child.name, dirs_exist_ok=True)
            elif child == binary or child.name in {
                'UnityPlayer.so',
                'UnityPlayer.dll',
                'GameAssembly.dll',
                'GameAssembly.so',
            }:
                shutil.copy2(child, dest / child.name)
    for path in files(root):
        if path.name == 'verification.json' or (
            path.suffix.lower() in IMAGES | MOVIES
            and any(name.lower() in ('screenshots', 'gameplay', 'verification') for name in path.parts)
        ):
            dest = target / 'evidence' / path.relative_to(root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)


def compile_webgl(root, target):
    unity = os.getenv('UNITY') or shutil.which('Unity')
    if not unity:
        raise ValueError('请设置 UNITY 为已安装 WebGL 模块的 Unity 可执行文件路径')
    with tempfile.TemporaryDirectory() as scratch:
        project = Path(scratch) / 'project'
        for name in ('Assets', 'ProjectSettings', 'Packages'):
            if (root / name).is_dir():
                shutil.copytree(root / name, project / name)
        editor = project / 'Assets/Editor'
        editor.mkdir(exist_ok=True)
        shutil.copyfile(ASSETS / 'WebGLBuildCmd.cs', editor / 'WebGLBuildCmd.cs')
        subprocess.run(
            [
                unity,
                '-batchmode',
                '-nographics',
                '-quit',
                '-projectPath',
                str(project),
                '-buildTarget',
                'WebGL',
                '-executeMethod',
                'WebGLBuildCmd.Build',
                '-logFile',
                '-',
            ],
            check=True,
            timeout=3600,
        )
        build = project / 'Build/WebGL'
        if not (build / 'index.html').exists() or not any((build / 'Build').glob('*.wasm*')):
            raise ValueError('Unity WebGL build incomplete')
        shutil.copytree(build, target, dirs_exist_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    compile_webgl(args.project, args.out)
