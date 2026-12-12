import argparse
import re
from collections import Counter
from pathlib import Path

from common import IMAGES, digest, files, read_json, write_json
from traj_extract import HASH

EXCLUDE = re.compile(
    r'(^|[._ -])(tests?|tmp|work|previews?|draft|shots?|thumbs?|textures?|qa|debug|crops?|ref(?:erence)?s?|zoom|edge|overlay|compare|cmp|vs|dbg|vp|viewport|seed|sheet|grid|montage|topleft)\d*([._ -]|$)',
    re.IGNORECASE,
)


def select(root, info):
    paths = [path for path in files(root) if path.suffix.lower() in IMAGES]
    inputs = {Path(name.replace('\\', '/')).name for name in info['inputs']}
    events = {Path(name.replace('\\', '/')).name: number for number, name in enumerate(info['events'])}

    def series(path):
        return path.parent, re.sub(r'\d+$', '', path.stem)

    counts = Counter(map(series, paths))
    references, ranked = [], []
    for path in paths:
        if HASH.fullmatch(path.stem) or path.name in inputs:
            references.append(path)
        elif counts[series(path)] < 24 and not any(
            EXCLUDE.search(part) for part in path.relative_to(root).parts
        ):
            ranked.append(
                (path.name in info['summary'], events.get(path.name, -1), path.stat().st_mtime_ns, path)
            )
    results, seen = [], set()
    for _, _, _, path in sorted(ranked, reverse=True):
        fingerprint = digest(path)
        if fingerprint not in seen:
            seen.add(fingerprint)
            results.append(path)
        if len(results) == 12:
            break
    return results, references


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('workspace', type=Path)
    parser.add_argument('trajectory', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    final, refs = select(args.workspace, read_json(args.trajectory))
    write_json(args.out, {'renders': list(map(str, final)), 'references': list(map(str, refs))})
