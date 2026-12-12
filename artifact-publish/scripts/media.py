import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import write_json


def ffmpeg(*args):
    binary = os.getenv('FFMPEG') or shutil.which('ffmpeg')
    if not binary:
        from imageio_ffmpeg import get_ffmpeg_exe

        binary = get_ffmpeg_exe()
    subprocess.run([binary, '-nostdin', '-v', 'error', '-y', *map(str, args)], check=True)


def compress(source, target):
    ffmpeg(
        '-i',
        source,
        '-map',
        '0:v:0',
        '-map',
        '0:a:0?',
        '-vf',
        "scale='min(960,iw)':'min(960,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
        '-c:v',
        'libx264',
        '-pix_fmt',
        'yuv420p',
        '-crf',
        '25',
        '-c:a',
        'aac',
        '-b:a',
        '96k',
        '-movflags',
        '+faststart',
        target,
    )


def process_video(source, out):
    probe_binary = (
        os.getenv('FFPROBE') or shutil.which('ffprobe', path=str(Path(sys.executable).parent)) or 'ffprobe'
    )
    probe = subprocess.check_output(
        [
            probe_binary,
            '-v',
            'error',
            '-select_streams',
            'v:0',
            '-show_entries',
            'stream=width,height,avg_frame_rate:format=duration',
            '-of',
            'json',
            str(source),
        ]
    )
    info = json.loads(probe)
    duration = float(info['format']['duration'])
    if not info['streams'] or not duration > 0:
        raise ValueError('video stream or duration missing')
    write_json(out / 'video.json', info)
    for index in range(12):
        path = out / f'frame-{index + 1:02}.png'
        time = duration * (index + 0.5) / 12
        ffmpeg('-ss', time, '-i', source, '-frames:v', '1', path)
        if not path.exists():
            ffmpeg('-sseof', '-1', '-i', source, '-update', '1', path)
        if not path.is_file():
            raise RuntimeError(f'missing frame {index + 1}')
    compress(source, out / 'preview.mp4')
