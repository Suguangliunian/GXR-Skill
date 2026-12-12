import argparse
import hashlib
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from common import (
    DRAWINGS,
    IMAGES,
    SCRIPTS,
    cad_file,
    digest,
    files,
    inside,
    make_site,
    read_json,
    staging,
    write_json,
)


def catalog_entries(root, catalog):
    index = root / 'DATASET.INDEX.json'
    if catalog or index.is_file():
        data = read_json(catalog or index)
        groups = data.get('categories', data.get('catalog', data)) if isinstance(data, dict) else data
        if isinstance(groups, dict):
            groups = [{'name': name, 'items': items} for name, items in groups.items()]
        for group in groups:
            label = group.get('name') or group.get('id') or group.get('category', 'CAD')
            entries = group.get('items', group.get('cases'))
            if entries is None:
                entries = [group]
                label = group.get('category', 'CAD')
            for item in entries:
                if isinstance(item, str):
                    item = {'path': item}
                identifier = str(item.get('id', Path(item.get('path', '')).stem))
                location = inside(root, item.get('path', f'{label}/{identifier}'))
                yield str(label), identifier, location, item
    elif (root / 'index.json').is_file() and (root / 'cases').is_dir():
        cases = inside(root, 'cases')
        for item in read_json(root / 'index.json'):
            track, slot = item['track'], str(item['slot'])
            if any(part in ('', '..', '.') or '/' in part or '\\' in part for part in (track, slot)):
                raise ValueError('invalid track/slot')
            yield track, slot, inside(cases, f'{track}/{slot}'), {}
    elif (root / 'prompt.md').is_file():
        yield root.parent.name, root.name, root, {}
    else:
        for path in files(root):
            if cad_file(path):
                yield path.parent.name if path.parent != root else 'CAD', path.stem, path, {}


def photo(source, site, limit=1200):
    from PIL import Image, ImageOps

    relative = f'images/{digest(source)}-{limit}.jpg'
    destination = site / relative
    if not destination.is_file():
        destination.parent.mkdir(exist_ok=True)
        with Image.open(source) as original:
            image = ImageOps.exif_transpose(original).convert('RGB')
            image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            image.save(destination, quality=85 if limit >= 1200 else 82)
    return relative


def related(base, category, identifier):
    if not base:
        return []
    result = []
    for folder in (inside(base, category), base):
        location = inside(base, folder / identifier)
        if location.is_dir():
            result.extend(path for path in files(location) if path.suffix.lower() in IMAGES)
        result.extend(
            path
            for path in folder.glob('*')
            if path.stem == identifier
            and path.suffix.lower() in IMAGES
            and path.is_file()
            and not path.is_symlink()
        )
        if result:
            break
    return sorted(result)


def prepare_case(root, entry, args, site):
    category, identifier, location, info = entry
    if not location.exists() or not identifier:
        raise ValueError(f'题目路径或编号无效：{location}')
    paths = list(files(location))
    models = [path for path in paths if cad_file(path)]
    references = [path for path in paths if path.suffix.lower() in IMAGES]
    for base in (args.refs_dir, args.figures_dir):
        references.extend(related(base, category, identifier))
    for ref in info.get('images', []):
        references.append(inside(root, ref))
    prompt = info.get('prompt', '')
    if location.is_dir() and (location / 'prompt.md').is_file():
        prompt = inside(location, 'prompt.md').read_text(encoding='utf-8-sig')
    title = info.get('title') or (prompt.splitlines()[0].lstrip('# ').strip() if prompt else identifier)
    case = {
        'category': category,
        'id': identifier,
        'title': title,
        'prompt': prompt,
        'images': list(dict.fromkeys(photo(ref, site) for ref in references)),
        'models': [],
        'sources': len(models),
    }
    return case, models


def convert(job):
    path, cache, args, version = job
    try:
        key = hashlib.sha256((version + digest(path) + path.suffix.lower()).encode()).hexdigest()
        reusable = path.suffix.lower() in {
            '.step',
            '.stp',
            '.igs',
            '.iges',
            '.fcstd',
            '.stl',
            '.ply',
            '.vtk',
            '.glb',
        }
        if not reusable:
            key = hashlib.sha256((key + str(path)).encode()).hexdigest()
        dest = cache / key
        marker = dest / 'result.json'
        if reusable and marker.exists():
            record = read_json(marker)
            if all(
                (dest / name).is_file() and digest(dest / name) == stamp
                for name, stamp in record['files'].items()
            ):
                return key, record, True
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            work = Path(directory)
            suffix = path.suffix.lower()
            drawing = suffix in DRAWINGS
            if suffix == '.xml':
                from defusedxml.ElementTree import parse

                drawing = parse(path).getroot().tag.lower().endswith('cpacs')
            if not drawing:
                from render_cad_preview import preview

                try:
                    preview(path, work, args.tolerance, args.max_tris, args.cycles, args.trust_code)
                except ValueError:
                    if suffix != '.fcstd':
                        raise
                    drawing = True
            if drawing:
                from cad_render_svg import render_svg

                render_svg(path, work / 'preview.svg')
            record = {'files': {file.name: digest(file) for file in work.iterdir() if file.is_file()}}
            if not drawing:
                record['geometry'] = read_json(work / 'geometry.json')
            write_json(work / 'result.json', record)
            dest.mkdir(exist_ok=True)
            for file in sorted(work.iterdir(), key=lambda file: file.name == 'result.json'):
                os.replace(file, dest / file.name)
        return key, record, False
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        RuntimeError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        return None, f'{type(exc).__name__}: {exc}', False


def build(args):
    root, out = args.workspace.resolve(), args.out.resolve()
    if out.is_relative_to(root) or root.is_relative_to(out):
        raise ValueError('输入与输出应使用独立目录')
    if out.exists() and any(out.iterdir()) and not (out / '.artifact-output').is_file():
        raise ValueError('请使用空输出目录')
    cache = out / '_work' / 'cad'
    cache.mkdir(parents=True, exist_ok=True)
    (out / '.artifact-output').touch()
    options = (args.cycles, args.tolerance, args.max_tris, args.trust_code)
    converters = ['cad_extract_3d.py', 'step2stl.py', 'render_cad_preview.py']
    if args.cycles:
        converters.append('shot_artifact.py')
    version = repr(options) + ''.join(digest(SCRIPTS / name) for name in converters)
    report = {'cases': 0, 'sources': 0, 'completed': 0, 'cached': 0, 'errors': []}
    with staging(out, 'site') as site:
        cases, links, banners = [], {}, {}
        for entry in catalog_entries(root, args.catalog):
            if args.case and f'{entry[0]}/{entry[1]}' != args.case:
                continue
            case, models = prepare_case(root, entry, args, site)
            cases.append(case)
            report['sources'] += len(models)
            category = case['category']
            if args.refs_dir and category not in banners:
                matches = related(args.refs_dir, '_dataset_banners', category)
                if matches:
                    banners[category] = photo(matches[0], site)
            if not args.no_render:
                for path in models:
                    links.setdefault(path, []).append(case)
        if not cases:
            raise ValueError('目录中没有可识别的题目或 CAD 文件')
        report['cases'] = len(cases)
        if links:
            jobs = [(path, cache, args, version) for path in links]
            with ProcessPoolExecutor(max_workers=min(args.workers, len(jobs))) as pool:
                for path, (key, record, cached) in zip(links, pool.map(convert, jobs)):
                    if not key:
                        report['errors'].append({'source': str(path), 'message': record})
                        continue
                    report['completed'] += 1
                    report['cached'] += int(cached)
                    folder = f'assets/{key}'
                    target = site / folder
                    if not target.exists():
                        target.mkdir(parents=True)
                        for name in ('model.glb', 'preview.png', 'preview.svg'):
                            if name in record['files']:
                                shutil.copyfile(cache / key / name, target / name)
                    model = {'name': path.name, 'preview': folder + '/preview.svg'}
                    if 'geometry' in record:
                        model.update(
                            preview=folder + '/preview.png', glb=folder + '/model.glb', **record['geometry']
                        )
                    if path.suffix.lower() == '.xml' and 'glb' in model:
                        model['name'] += ' · 运动学骨架'
                    for case in links[path]:
                        case['models'].append(model)
        data = {
            'title': args.title or root.stem,
            'cases': cases,
            'banners': banners,
            'hasModels': any('glb' in model for case in cases for model in case['models']),
        }
        write_json(out / '_work' / 'cad-report.json', report)
        if links and not report['completed']:
            raise ValueError(report['errors'][0]['message'])
        make_site(site, data, 'catalog')
    print({key: value if key != 'errors' else len(value) for key, value in report.items()})
    if report['errors']:
        raise SystemExit('部分模型转换失败，请查看 _work/cad-report.json')


def cad_options(parser):
    parser.add_argument('--case', help='仅构建指定的 分类/题号，如 edit/034')
    for name in ('catalog', 'figures-dir', 'refs-dir'):
        parser.add_argument('--' + name, type=Path)
    parser.add_argument('--no-render', action='store_true')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--tolerance', type=float, default=0.1)
    parser.add_argument('--max-tris', type=int, default=0)
    parser.add_argument('--cycles', action='store_true')
    parser.add_argument('--trust-code', action='store_true')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('workspace', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--title')
    cad_options(parser)
    build(parser.parse_args())
