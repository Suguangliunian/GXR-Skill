import argparse
import json
import subprocess
import sys
import tarfile
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from common import SCRIPTS, digest, inside, read_json


def unpack(archive, dest):
    with tarfile.open(archive) as stream:
        for member in stream:
            if not member.isfile() and not member.isdir():
                raise ValueError('links and special files are unsupported')
            inside(dest, member.name)
            stream.extract(member, dest, filter='data')
    children = list(dest.iterdir())
    return children[0] if len(children) == 1 and children[0].is_dir() else dest


def run(row, args, previous):
    identifier = str(row.get('id') or row.get('task_id') or '')
    record = {'id': identifier, 'ok': False}
    try:
        if not identifier or Path(identifier).name != identifier or identifier in ('.', '..'):
            raise ValueError('invalid job id')
        root = args.manifest.resolve().parent
        archive = root / (row.get('artifact_tar') or row['workspace_code_tar'])
        trajectory = root / row['trajectory_path'] if row.get('trajectory_path') else None
        fingerprint = digest(archive) + (digest(trajectory) if trajectory else '') + str(args.deploy)
        out = inside(args.out_root, identifier)
        old = previous.get(identifier, {})
        record['fingerprint'] = fingerprint
        if old.get('ok') and old.get('fingerprint') == fingerprint and (out / 'result.json').exists():
            result = read_json(out / 'result.json')
            if result.get('ok') and (out / result['output']).is_dir():
                return None
        with tempfile.TemporaryDirectory() as temp:
            workspace = unpack(archive, Path(temp))
            cmd = [
                sys.executable,
                SCRIPTS / 'publish_artifact.py',
                workspace,
                '--name',
                identifier,
                '--out',
                out,
                '--deploy' if args.deploy else '--no-deploy',
            ]
            if trajectory:
                cmd += ['--trajectory', trajectory]
            subprocess.run(cmd, check=True)
        result = read_json(out / 'result.json')
        record.update(ok=result['ok'], url=result.get('deployment', {}).get('url'))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, tarfile.TarError) as exc:
        record['error'] = str(exc)
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--out-root', type=Path, required=True)
    parser.add_argument('--concurrency', type=int, default=2)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--deploy', action='store_true')
    action.add_argument('--no-deploy', action='store_true')
    args = parser.parse_args()
    rows = [
        json.loads(line)
        for line in args.manifest.read_text(encoding='utf-8-sig').splitlines()
        if line.strip()
    ]
    ids = [str(row.get('id') or row.get('task_id') or '').casefold() for row in rows]
    if len(set(ids)) != len(ids):
        parser.error('duplicate task ids')
    args.out_root.mkdir(parents=True, exist_ok=True)
    log = args.out_root / 'results.jsonl'
    previous = {}
    if log.exists():
        for line in log.read_text(encoding='utf-8').splitlines():
            entry = json.loads(line)
            previous[entry['id']] = entry
    failures = 0
    with ThreadPoolExecutor(args.concurrency) as pool, log.open('a', encoding='utf-8') as stream:
        for job in as_completed([pool.submit(run, row, args, previous) for row in rows]):
            record = job.result()
            if record is not None:
                print(json.dumps(record, ensure_ascii=False), file=stream, flush=True)
                failures += int(not record['ok'])
    return int(bool(failures))


if __name__ == '__main__':
    sys.exit(main())
