import argparse
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path


def export(root, dest, godot=None):
    engine = godot or os.getenv('GODOT') or shutil.which('godot4') or shutil.which('godot')
    if not engine:
        raise ValueError('请设置 GODOT 并安装与引擎同版本的导出模板')
    if any(root.rglob('*.csproj')):
        raise ValueError('当前工作流面向 Godot 4 standard 项目')
    web = dest.suffix == '.html'
    platform = 'Web' if web else 'macOS'
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        project = Path(scratch) / 'project'
        shutil.copytree(root, project, ignore=shutil.ignore_patterns('.godot', '.git', '.mono'))
        override = project / 'override.cfg'
        with override.open('a', encoding='utf-8') as stream:
            stream.write(
                '\n[display]\nwindow/stretch/mode="canvas_items"\nwindow/dpi/allow_hidpi=true\n'
                '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'
                'textures/vram_compression/import_etc2_astc=true\n'
            )
        identifier = re.sub('[^a-z0-9-]', '-', dest.stem.lower())
        options = (
            'variant/extensions_support=false\nvariant/thread_support=false\n'
            'html/canvas_resize_policy=2\nhtml/experimental_virtual_keyboard=false\n'
            'progressive_web_app/background_color=Color(0, 0, 0, 1)\n'
            if web
            else f'application/bundle_identifier="org.artifact.game-{identifier}"\n'
            'binary_format/architecture="universal"\ncodesign/codesign=0\n'
        )
        preset = (
            f'[preset.0]\nname="{platform}"\nplatform="{platform}"\nrunnable=true\n'
            'export_filter="all_resources"\ninclude_filter=""\nexclude_filter=""\n'
            '[preset.0.options]\ntexture_format/s3tc_bptc=true\ntexture_format/etc2_astc=true\n' + options
        )
        (project / 'export_presets.cfg').write_text(preset, encoding='utf-8')
        command = [engine, '--headless', '--path', str(project)]
        subprocess.run(command + ['--import'], check=True, timeout=900)
        subprocess.run(
            command + ['--export-release', platform, str(dest.resolve())], check=True, timeout=1800
        )
        if web:
            for suffix in ('.html', '.wasm', '.pck', '.js'):
                if not dest.with_suffix(suffix).stat().st_size:
                    raise ValueError(f'empty Godot {suffix}')
        else:
            with zipfile.ZipFile(dest) as archive:
                names = [item.filename for item in archive.infolist() if item.file_size]
                if not any(name.endswith('.app/Contents/Info.plist') for name in names) or not any(
                    '.app/Contents/MacOS/' in name for name in names
                ):
                    raise ValueError('incomplete macOS bundle')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--godot')
    args = parser.parse_args()
    export(args.project, args.out / 'index.html', args.godot)
