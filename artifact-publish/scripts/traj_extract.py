import argparse
import base64
import json
import re
from pathlib import Path

from common import write_json

REMINDERS = re.compile(
    r'<(system-reminder|available_agents|environment_context|system|harness)\b[^>]*>.*?</\1>',
    re.IGNORECASE | re.DOTALL,
)
SAVE = re.compile(r'([^\s\'"()=,]+\.blend)\b', re.IGNORECASE)
IMAGE = re.compile(r'([^\s\'"()=,]+\.(?:png|jpe?g|webp))\b', re.IGNORECASE)
HASH = re.compile(r'^(?:[\da-f]{24,64}|[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})$', re.IGNORECASE)


def blocks(content):
    if isinstance(content, str):
        return [{'type': 'text', 'text': content}]
    return [block for block in content or [] if isinstance(block, dict)]


def extract(source, work):
    work.mkdir(parents=True, exist_ok=True)
    info = {
        'query': '',
        'summary': '',
        'inputs': [],
        'events': [],
        'saves': [],
        'hints': [],
        'attachments': [],
    }
    tools = {}
    started = False
    with source.open(encoding='utf-8-sig') as stream:
        for line in stream:
            if not line.strip():
                continue
            entry = json.loads(line)
            for raw in entry.get('messages', [entry]):
                message = raw.get('message', raw)
                role = message.get('role', raw.get('type'))
                for block in blocks(message.get('content')):
                    kind = block.get('type')
                    if kind == 'text':
                        text = REMINDERS.sub('', block.get('text', '')).strip()
                        if (
                            role == 'user'
                            and not info['query']
                            and text
                            and not text.startswith(('<command-', 'Available agents:'))
                        ):
                            info['query'] = text
                        if role == 'assistant' and text:
                            info['summary'] = text
                    elif kind == 'image' and role == 'user' and not started:
                        data = block.get('source', {})
                        if data.get('type') == 'base64' and data.get('data'):
                            path = work / f'input-{len(info["attachments"])}.png'
                            path.write_bytes(base64.b64decode(data['data'], validate=True))
                            info['attachments'].append(path.name)
                    elif kind == 'tool_use':
                        name = block.get('name', '').lower()
                        args = block.get('input', {})
                        command = str(args.get('command') or args.get('code') or '')
                        text = command + ' ' + str(args.get('file_path', args.get('path', '')))
                        probe = re.search(
                            r'^\s*(?:find|which|where|ls)\b|python\S*\s+-c\s+[\'\"]import bpy(?:;\s*print\(bpy.app.version.*)?[\'\"]\s*$',
                            command,
                            re.IGNORECASE,
                        )
                        if not probe and (
                            'blender' in name
                            or re.search(r'blender\s+(?:-b|--background)|import bpy|bpy\.ops', command)
                        ):
                            started = True
                        images = IMAGE.findall(text)
                        tools[block.get('id')] = (name, images, started)
                        for path in images:
                            if HASH.fullmatch(Path(path).stem) or ('read' in name and not started):
                                info['inputs'].append(path)
                            elif started and ('render' in text.lower() or 'read' in name):
                                info['events'].append(path)
                        if 'save' in text.lower() or 'save' in name:
                            info['saves'].extend(SAVE.findall(text))
                        info['hints'].extend(
                            re.findall(r'(?:samples|exposure|resolution_[xy])\s*=\s*[-.\d]+', text)
                        )
                    elif kind == 'tool_result':
                        tool, images, active = tools.get(block.get('tool_use_id'), ('', [], False))
                        if active and any(
                            part.get('type') == 'image' for part in blocks(block.get('content'))
                        ):
                            info['events'].extend(images or ['viewport:' + tool])
    write_json(work / 'trajectory.json', info)
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('trajectory', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    extract(args.trajectory, args.out)
