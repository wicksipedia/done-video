from functools import cache
import json
import pathlib
import subprocess
import sys

import numpy as np

from pitch import read_wav

FPS = 30
SIZE, INSET = 288, 32
WIDTH, HEIGHT = 1920, 1080
POSES = ['closed', 'small', 'open', 'wide']
SIDES = ('left', 'right', 'off')
X = {'left': INSET, 'right': WIDTH - INSET - SIZE}
GATE = 0.18
FLOOR = 50.0


def fail(message):
    sys.exit(f'avatar: {message}')


def load_poses(folder):
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        fail(f'{folder} is not a directory')
    present = [p for p in POSES if (folder / f'{p}.png').is_file()]
    for required in ('closed', 'open'):
        if required not in present:
            fail(f'{folder} has no {required}.png')
    sizes = set()
    frames = []
    for name in present:
        path = folder / f'{name}.png'
        probe = subprocess.run(
            ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
             '-show_entries', 'stream=width,height', '-of', 'csv=p=0', str(path)],
            capture_output=True, text=True,
        )
        if probe.returncode or not probe.stdout.strip():
            fail(f'cannot read {path}')
        w, h = (int(v) for v in probe.stdout.strip().split(',')[:2])
        if w != h:
            fail(f'{path} is {w}x{h}, not square')
        sizes.add(w)
        raw = subprocess.run(
            ['ffmpeg', '-v', 'error', '-i', str(path),
             '-vf', f'scale={SIZE}:{SIZE}:flags=lanczos',
             '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'],
            capture_output=True,
        )
        if raw.returncode or len(raw.stdout) != SIZE * SIZE * 4:
            fail(f'cannot decode {path}')
        rgba = np.frombuffer(raw.stdout, dtype=np.uint8).reshape(SIZE, SIZE, 4)
        if not rgba[..., 3].any():
            fail(f'{path} is entirely transparent')
        if rgba[..., 3].min() == 255:
            fail(f'{path} has no transparency')
        frames.append(rgba)
    if len(sizes) > 1:
        fail(f'poses in {folder} differ in size: {sorted(sizes)}')
    return frames


def intersects(rect, box):
    x, y, w, h = rect
    bx, by, bw, bh = box
    return x < bx + bw and bx < x + w and y < by + bh and by < y + h


def corner(side):
    return (X[side] / WIDTH, (HEIGHT - INSET - SIZE) / HEIGHT,
            SIZE / WIDTH, SIZE / HEIGHT)


def resolve_side(beat, override):
    if override is not None:
        return override
    rects = [(r['x'], r['y'], r['width'], r['height']) for r in beat.get('protect', [])]
    for side in ('right', 'left'):
        if not any(intersects(r, corner(side)) for r in rects):
            return side
    return 'off'


def loudness(path):
    samples, sr = read_wav(path)
    edges = np.arange(0, len(samples), sr / FPS).astype(int)
    if not len(edges):
        fail(f'{path} has no samples')
    energy = np.add.reduceat(samples ** 2, edges)
    rms = np.sqrt(energy / np.diff(edges, append=len(samples)))
    smoothed = np.convolve(np.pad(rms, 1), np.ones(3) / 3, mode='valid')
    peak = np.percentile(smoothed, 95)
    if peak < FLOOR:
        return np.zeros_like(smoothed)
    return np.clip(smoothed / peak, 0.0, 1.0)


def pose_index(level, count):
    if level < GATE:
        return 0
    return 1 + min(count - 2, int((level - GATE) / (1 - GATE) * (count - 1)))


def main(argv):
    if len(argv) != 4:
        fail('usage: avatar.py AVATAR_DIR SEGMENT TRIM OUT.mov')
    folder, segment, trim, out = argv[0], argv[1], float(argv[2]), argv[3]
    poses = load_poses(folder)

    overrides = {}
    for entry in json.loads(pathlib.Path('beats.json').read_text()):
        side = entry.get('avatar')
        if side is not None and side not in SIDES:
            fail(f'beat {entry["id"]} has avatar {side!r}; use left, right or off')
        overrides[entry['id']] = side

    timeline = json.loads(
        pathlib.Path(f'clips/{segment}.timeline.calibrated.json').read_text()
    )
    beats = timeline['beats']
    if not beats:
        fail(f'{segment} has no beats')

    starts = [round((b['start'] - trim) * FPS) for b in beats]
    sides = [resolve_side(b, overrides.get(b['id'])) for b in beats]
    levels = np.zeros(max(1, round((beats[-1]['end'] - trim) * FPS)) + 1)
    for beat, start in zip(beats, starts):
        curve = loudness(f'audio/{beat["id"]}_000.wav')
        target = levels[start:start + len(curve)]
        target[:] = curve[:len(target)]
    levels[-1] = 0

    @cache
    def strip(side, pose):
        frame = np.zeros((SIZE, WIDTH, 4), dtype=np.uint8)
        if side != 'off':
            frame[:, X[side]:X[side] + SIZE] = poses[pose]
        return frame.tobytes()

    with subprocess.Popen(
        ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgba',
         '-s', f'{WIDTH}x{SIZE}', '-r', str(FPS), '-i', '-',
         '-c:v', 'qtrle', '-pix_fmt', 'argb', out],
        stdin=subprocess.PIPE,
    ) as encoder:
        beat = 0
        for frame, level in enumerate(levels):
            while beat + 1 < len(starts) and frame >= starts[beat + 1]:
                beat += 1
            side = sides[beat]
            pose = 0 if side == 'off' else pose_index(level, len(poses))
            encoder.stdin.write(strip(side, pose))
    if encoder.returncode:
        fail(f'ffmpeg could not write {out}')
    placed = ' '.join(f"{b['id']}={s}" for b, s in zip(beats, sides))
    print(f'{segment}: avatar {placed}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
