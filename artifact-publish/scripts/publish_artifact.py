import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from build_cad_dataset_site import cad_options
from common import MOVIES, SCRIPTS, bpy_run, cad_file, files, staging, write_json
from deployment import deploy_zip_agent_office


def detect(root, args):
    if not root.exists():
        raise FileNotFoundError(root)
    if (root / 'Assets').is_dir() and (root / 'ProjectSettings').is_dir():
        manifest = root / 'Packages/manifest.json'
        hdrp = manifest.exists() and 'render-pipelines.high-definition' in manifest.read_text(
            encoding='utf-8'
        )
        return 'unity-desktop' if hdrp or args.desktop else 'unity', [root]
    if (root / 'index.html').is_file() and any((root / 'Build').glob('*.loader.js')):
        return 'unity-webgl', [root]
    if (root / 'project.godot').is_file():
        return 'godot', [root]
    if (
        args.catalog
        or (root / 'DATASET.INDEX.json').is_file()
        or ((root / 'cases').is_dir() and (root / 'index.json').is_file())
    ):
        return 'cad-dataset', [root]
    if (root / 'index.html').is_file():
        return 'static-site', [root]
    paths = list(files(root))
    blends = [path for path in paths if path.suffix.lower() == '.blend']
    if blends:
        return 'blend-site' if args.trajectory else 'blend', blends
    models = [path for path in paths if cad_file(path)]
    if models:
        return 'cad', models
    movies = [path for path in paths if path.suffix.lower() in MOVIES]
    if movies:
        return 'video', movies
    raise ValueError('没有找到支持的产物')


def dataset_command(args, root, out, title):
    cmd = [
        os.getenv('CADQUERY_PYTHON') or sys.executable,
        '-B',
        SCRIPTS / 'build_cad_dataset_site.py',
        root,
        '--out',
        out,
        '--title',
        title,
        '--workers',
        args.workers,
        '--max-tris',
        args.max_tris,
        '--tolerance',
        args.tolerance,
    ]
    if args.case:
        cmd.extend(['--case', args.case])
    for name in ('catalog', 'refs_dir', 'figures_dir', 'trust_code', 'no_render', 'cycles'):
        value = getattr(args, name)
        if value:
            cmd.append('--' + name.replace('_', '-'))
            if isinstance(value, Path):
                cmd.append(value.resolve())
    return list(map(str, cmd))


def copy_static(root, site):
    for path in files(root):
        if path.suffix.lower() in {'.key', '.pfx', '.pem', '.p12', '.env'}:
            raise ValueError(f'请使用整理好的静态构建目录，检测到 {path.name}')
        dest = site / path.relative_to(root)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)


def shots(source, target, args):
    if source.suffix.lower() in {'.stl', '.glb', '.obj', '.fbx', '.usd', '.usda', '.usdc', '.blend'}:
        bpy_run('shot_artifact.py', source, target, 8)
    else:
        command = [
            os.getenv('CADQUERY_PYTHON') or sys.executable,
            '-B',
            SCRIPTS / 'cad_shots.py',
            source,
            target,
            '--tolerance',
            str(args.tolerance),
        ]
        if args.trust_code:
            command.append('--trust-code')
        subprocess.run(command, check=True)


def publish(args):
    root = args.workspace.resolve()
    mode, paths = detect(root, args)
    name = args.name or root.stem
    title = args.title or name
    out = args.out.resolve() if args.out else root.with_name(root.stem + '-published')
    inputs = [root] + [
        path.resolve() for path in (args.refs_dir, args.figures_dir, args.trajectory, args.catalog) if path
    ]
    for source in inputs:
        if not source.exists():
            raise FileNotFoundError(source)
        if out.is_relative_to(source) or source.is_relative_to(out):
            raise ValueError('输出目录应与所有输入路径分开')
    if args.shots_only and mode != 'cad':
        raise ValueError('--shots-only 适用于普通 CAD 文件或目录')
    if args.case and mode != 'cad-dataset':
        raise ValueError('--case 需要题库根目录')
    if args.trajectory and mode != 'blend-site':
        raise ValueError('需要包含 .blend 文件的产物目录')
    if args.workers < 1 or args.max_tris < 0 or args.tolerance <= 0:
        raise ValueError('workers 和 tolerance 必须为正，max-tris 应为非负整数')
    local_only = args.shots_only or mode in {'blend', 'video', 'unity-desktop'}
    deploy = not local_only and not args.no_deploy and bool(os.getenv('MOONGATE_ACCESS_TOKEN'))
    if args.deploy and (local_only or not deploy):
        raise ValueError('部署需要站点类型和 MOONGATE_ACCESS_TOKEN')
    cmd = dataset_command(args, root, out, title) if mode.startswith('cad') and not args.shots_only else None
    engine = {
        'unity': 'compile_unity_webgl.py',
        'godot': 'web_export.py',
        'blend-site': 'build_blend_site.py',
        'video': 'ffprobe + ffmpeg',
        'blend': 'shot_artifact.py',
        'cad': 'cad_shots.py / shot_artifact.py',
        'unity-desktop': 'collect_desktop',
    }.get(mode, 'copy_static')
    plan = {
        'mode': mode,
        'name': name,
        'out': str(out),
        'inputs': len(paths),
        'deploy': deploy,
        'command': cmd or [engine, str(root), str(out)],
    }
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    if out.exists() and any(out.iterdir()) and not (out / '.artifact-output').exists():
        raise ValueError('请使用空目录或该工具之前创建的输出目录')
    out.mkdir(parents=True, exist_ok=True)
    (out / '.artifact-output').touch()
    lock = out / '.building'
    lock.mkdir()
    try:
        write_json(out / 'result.json', {**plan, 'ok': False})
        if cmd:
            subprocess.run(cmd, check=True)
        elif local_only:
            with staging(out, 'media') as media:
                if mode == 'unity-desktop':
                    from compile_unity_webgl import collect_desktop

                    collect_desktop(root, media)
                else:
                    from media import process_video

                    for index, source in enumerate(paths):
                        dest = media if len(paths) == 1 else media / f'{index + 1:03}-{source.stem}'
                        dest.mkdir(exist_ok=True)
                        if mode == 'video':
                            process_video(source, dest)
                        else:
                            shots(source, dest, args)
        else:
            with staging(out, 'site') as site:
                if mode == 'blend-site':
                    from build_blend_site import build

                    build(root, paths, args, out, site, title)
                elif mode == 'unity':
                    from compile_unity_webgl import compile_webgl

                    compile_webgl(root, site)
                elif mode == 'godot':
                    from web_export import export

                    export(root, site / 'index.html')
                else:
                    copy_static(root, site)
                if not (site / 'index.html').is_file():
                    raise ValueError('missing index.html')
                if mode.startswith('unity') and not any((site / 'Build').glob('*.wasm*')):
                    raise ValueError('missing Unity wasm')
        plan['output'] = 'media' if local_only else 'site'
        if deploy:
            plan['deployment'] = deploy_zip_agent_office(out, name, title, mode.startswith('unity'))
        write_json(out / 'result.json', {**plan, 'ok': True})
        print(mode, '->', out / plan['output'])
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(
        description='构建 CAD、Blender、视频与游戏产物。存在 MOONGATE_ACCESS_TOKEN 时默认部署网站，离线运行请加 --no-deploy。'
    )
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--title')
    parser.add_argument('--name')
    parser.add_argument('--trajectory', type=Path)
    for flag in ('shots-only', 'dry-run', 'light', 'desktop'):
        parser.add_argument('--' + flag, action='store_true')
    deployment = parser.add_mutually_exclusive_group()
    deployment.add_argument('--no-deploy', action='store_true')
    deployment.add_argument('--deploy', action='store_true')
    cad_options(parser)
    try:
        publish(parser.parse_args())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, ImportError) as exc:
        parser.exit(2, f'artifact-publish: {exc}\n')


if __name__ == '__main__':
    main()
