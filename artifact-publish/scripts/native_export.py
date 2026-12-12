import argparse
from pathlib import Path

from web_export import export

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('platform', choices=['macos'])
    parser.add_argument('out', type=Path)
    parser.add_argument('projects', nargs='+')
    parser.add_argument('--godot')
    args = parser.parse_args()
    for item in args.projects:
        name, project = item.split('=', 1)
        if not name or Path(name).name != name or name in ('.', '..'):
            parser.error('use name=project')
        export(Path(project), args.out / (name + '.zip'), args.godot)
