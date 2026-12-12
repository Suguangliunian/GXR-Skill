import os
import shlex
import shutil
from pathlib import Path

from build_cad_dataset_site import photo
from calibrate_exposure import calibrate
from common import MOVIES, bpy_run, digest, files, make_site, read_json, write_json
from media import compress
from select_final_renders import EXCLUDE, select
from traj_extract import extract


def build(root, paths, args, out, site, title):
    work = out / '_work'
    info = extract(args.trajectory, work)
    saves = [Path(name.replace('\\', '/')).name for name in reversed(info['saves'])]
    final = next(
        (path for name in saves for path in paths if path.name == name),
        max(paths, key=lambda path: path.stat().st_mtime_ns),
    )
    renders, references = select(root, info)
    references.extend(work / name for name in info['attachments'])
    exports = (
        ['--max-triangles', '800000', '--subsurf-cap', '1', '--curve-resolution', '6'] if args.light else []
    )
    exports += shlex.split(os.getenv('GLB_EXTRA_ARGS', ''))
    bpy_run('export_glb.py', final, work / 'model.glb', *exports)
    params, stats = read_json(work / 'render_params.json'), read_json(work / 'glb_stats.json')
    shutil.copyfile(work / 'model.glb', site / 'model.glb')
    lights = 'KHR_lights_punctual' in stats['extensions']
    exposure = 0.12 * 2 ** params['exposure'] * (0.005 if lights else 1)
    data = {
        'title': title,
        'hasModels': True,
        'query': info['query'],
        'engine': params['engine'],
        'tone': {'AgX': 'agx', 'Filmic': 'aces'}.get(params['view_transform'], 'neutral'),
        'exposure': exposure,
        'environment': 'none' if lights else 'neutral',
        'draco': 'KHR_draco_mesh_compression' in stats['extensions'],
        'animated': stats['animated'],
        'renders': [photo(path, site, 960) for path in renders],
        'refs': [photo(path, site) for path in references],
        'videos': [],
        'downloads': [],
        'name': final.name,
        'size': final.stat().st_size,
        'sha256': digest(final),
    }
    for path in files(root):
        suffix = path.suffix.lower()
        if suffix in MOVIES and len(data['videos']) < 4 and not EXCLUDE.search(path.stem):
            transcode = path.stat().st_size > 50 * 1024**2 or suffix == '.mov'
            name = f'video-{len(data["videos"]) + 1}' + ('.mp4' if transcode else suffix)
            if transcode:
                compress(path, site / name)
            else:
                shutil.copyfile(path, site / name)
            data['videos'].append(name)
        elif path.name.lower() in {'readme.md', 'readme.txt'} or (
            suffix == '.py' and path.name in info['summary']
        ):
            name = f'delivery-{len(data["downloads"])}{suffix}'
            shutil.copyfile(path, site / name)
            data['downloads'].append({'name': path.name, 'url': name})
    make_site(site, data, 'blend')
    reference = next(
        (path for path in renders if path.stem == Path(params['render']).stem),
        renders[0] if renders else None,
    )
    outcome = calibrate(site, reference, exposure)
    write_json(work / 'calibration.json', outcome)
    print('Exposure:', outcome['status'])
    if outcome['exposure'] != exposure:
        data['exposure'] = outcome['exposure']
        make_site(site, data, 'blend')
