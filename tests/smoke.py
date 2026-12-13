import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import wave

import numpy as np

KIT = Path(__file__).resolve().parents[1] / 'skills/done-video/kit'
PAGE = """<!doctype html>
<main><h1>Edit draft</h1>
<form action="saved.html"><input style="position:fixed;bottom:52px;left:52px"></form>
<button style="position:fixed;bottom:52px;right:52px;width:120px;height:48px"
 onclick="this.hidden=true">Save</button></main>"""
POSITIONS = {
    'b0a': 'right', 'b0': 'right', 'b1': 'right', 'b2': 'left',
    'b3': 'right', 'b4': 'off', 'b5': 'off', 'b6': 'left', 'b7': 'right',
}


def prepare(work):
    for pattern in ('*.py', '*.mjs', '*.sh', 'beats.json'):
        for path in KIT.glob(pattern):
            shutil.copy(path, work)
    (work / 'page.html').write_text(PAGE)
    (work / 'saved.html').write_text('<body style="background:#b4efd9">Saved</body>')
    (work / 'audio').mkdir()
    (work / 'avatar').mkdir()
    for pose, colour in [('closed', 'blue'), ('open', 'red')]:
        subprocess.run([
            'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
            f'color=black@0:s=128x128,format=rgba,drawbox=x=32:y=32:w=64:h=64:c={colour}:t=fill:replace=1',
            '-frames:v', '1', str(work / 'avatar' / f'{pose}.png'),
        ], check=True)

    beats = json.loads((work / 'beats.json').read_text())
    for index, beat in enumerate(beats):
        beat['seconds'] = 1.2
        if beat['id'] == 'b4':
            beat['key'] = 'Enter'
        frequency = 1000 + 100 * index
        t = np.arange(28800) / 24000
        signal = np.where((t >= .1) & (t < .5), 8000 * np.sin(2 * np.pi * frequency * t), 0)
        with wave.open(str(work / 'audio' / f"{beat['id']}_000.wav"), 'wb') as wav:
            wav.setparams((1, 2, 24000, 0, 'NONE', ''))
            wav.writeframes(signal.astype('<i2').tobytes())
    (work / 'timings.json').write_text(json.dumps(beats))


def check_themes(work, env):
    palettes = {'ssw': ('cc4141', 'cc4141'), 'signal': ('ffab8e', '8be5bc'),
                'tinacms': ('ec4815', 'ec4815')}
    for name, colours in palettes.items():
        theme = KIT / 'themes' / f'{name}.css'
        subprocess.run(['node', 'cards.mjs'], cwd=work, check=True, env=dict(env, CARD_THEME=str(theme)))
        for card, colour in zip(('before', 'after'), colours):
            png = work / 'cards' / f'card-{card}.png'
            raw = subprocess.check_output([
                'ffmpeg', '-v', 'error', '-i', png, '-vf', 'scale=192:108',
                '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-',
            ])
            frame = np.frombuffer(raw, np.uint8).reshape(108, 192, 3)
            red, green, blue = frame[22:80, 128:185].T
            cross = np.count_nonzero((red > 160) & (green < 55) & (blue < 55)) > 20
            tick = np.count_nonzero((green > 130) & (red < 75) & (blue < 75)) > 20
            assert (cross, tick) == (card == 'before', card == 'after'), f'Wrong mark on {name} {card}'
            sprite = subprocess.check_output([
                'ffmpeg', '-v', 'error', '-i', work / 'cards' / f'cursor-{card}.png',
                '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-',
            ])
            poses = np.frombuffer(sprite, np.uint8).reshape(2, 80, 80, 3)
            for pose in poses:
                assert pose[40, 31].tobytes().hex() == colour, f'Wrong pointer on {name} {card}'


def check_movie(movie, enabled, card_colours, cursor_colour):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_streams', '-of', 'json', movie,
    ]))
    video, audio = info['streams']
    assert (video['codec_name'], video['width'], video['height']) == ('h264', 1920, 1080)
    assert (audio['codec_name'], audio['channels'], audio['sample_rate']) == ('aac', 2, '44100')

    def decode(*args):
        return subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-i', movie, *args, '-'])

    samples = np.frombuffer(decode('-ar', '8000', '-ac', '1', '-f', 'f32le'), '<f4')
    windows = samples[:len(samples) // 800 * 800].reshape(-1, 800)
    spectrum = abs(np.fft.rfft(windows, axis=1))
    frames = np.frombuffer(decode('-vf', 'fps=10,scale=192:108', '-pix_fmt', 'rgb24',
                                  '-f', 'rawvideo'), np.uint8).reshape(-1, 108, 192, 3)
    # Save sits at (1780, 985) in the 1080p video. Its centre must stay under the arrow tip.
    crop = decode('-vf', 'crop=80:80:1756:960', '-pix_fmt', 'rgb24', '-f', 'rawvideo')
    pointer = np.frombuffer(crop, np.uint8).reshape(-1, 80, 80, 3).astype(int)
    matches = np.max(abs(pointer - cursor_colour), axis=3) < 45
    shaft = matches[:, 62:68, 40:48].sum(axis=(1, 2)) > 13
    head = matches[:, 39:45, 28:36].sum(axis=(1, 2)) > 30
    ring = matches[:, 3:9, 19:29].sum(axis=(1, 2)) > 6
    pixels = frames[:, 90, [17, 174]].astype(int)
    red = (pixels[:, :, 0] > 180) & (pixels[:, :, 2] < 60)
    blue = (pixels[:, :, 2] > 180) & (pixels[:, :, 0] < 60)
    previous = -1
    for i, (beat, side) in enumerate(POSITIONS.items()):
        if not enabled:
            side = 'off'
        tone = spectrum[:, 100 + 10 * i]
        active = np.flatnonzero(tone > max(1, tone.max() * .6))
        assert 3 <= len(active) <= 5 and active[0] > previous, f'{beat} audio missing or out of order'
        middle = previous = active[len(active) // 2]
        if beat == 'b2':
            window = slice((middle + 10) * 3, (middle + 40) * 3)
            assert not head[middle * 3:window.start].any(), 'The click started during narration'
            pressed = np.flatnonzero((ring & head & ~shaft)[window])
            assert len(pressed), 'Missing press at the arrow tip'
            hover = (shaft & head & ~ring)[window][:pressed[0]]
            assert len(hover) >= 16 and hover[-16:].all(), 'Hold the pointer over Save before clicking'
        if beat == 'b4':
            saved = np.all(abs(frames[:, 40, 40].astype(int) - [180, 239, 217]) < 10, axis=1)
            visible = frames[:, 87:93, 89:103].mean(axis=(1, 2, 3)) < 130
            assert not (saved | visible)[middle:middle + 10].any(), 'Enter fired during narration'
            transition = middle + np.flatnonzero(saved[middle:])[0]
            assert visible[transition - 5:transition + 12].all(), 'Show Enter before and after saving'
            assert not visible[transition + 17], 'The keycap did not clear'
        if beat in card_colours:
            card = frames[middle - 17, 8, 8]
            assert np.allclose(card, card_colours[beat], atol=8), f'Wrong card before {beat}: {card}'
        expected = [side == 'left', side == 'right']
        assert red[middle].tolist() == expected and not blue[middle].any(), (
            f'{beat} expected speech on {side} at {middle / 10}s')
        rest = middle + 6
        assert blue[rest].tolist() == expected and not red[rest].any(), (
            f'{beat} expected rest on {side} at {rest / 10}s')
    if not enabled:
        assert not (red.any() or blue.any()), 'An avatar appeared while disabled'
    print(f'The audio and avatar frames match with the avatar {"on" if enabled else "off"}.')
    return video['nb_frames']


def main():
    if not __debug__:
        sys.exit('Run the smoke test without Python optimisation so assertions are enabled.')
    if not os.environ.get('APP_DIR'):
        sys.exit('Set APP_DIR to an app with @playwright/test and Chromium installed.')
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        prepare(work)
        page = (work / 'page.html').as_uri()
        env = dict(os.environ, APP_DIR=str(Path(os.environ['APP_DIR']).resolve()),
                   DONE_VIDEO_HOME=str(work), PYTHON=sys.executable, CAPTIONS='off',
                   PR_URL=page, ADMIN_URL=page, OUT_NAME='test')
        env.pop('AVATAR_DIR', None)
        env.pop('CARD_THEME', None)
        check_themes(work, env)
        for segment in ('intro', 'before', 'after'):
            subprocess.run(['node', 'record.mjs'], cwd=work, check=True, env=dict(env, SEGMENT=segment))
        for segment, action in [('before', 'b2'), ('after', 'b4')]:
            timeline = json.loads((work / 'clips' / f'{segment}.timeline.json').read_text())
            start = next(b['start'] for b in timeline['beats'] if b['id'] == action)
            if segment == 'before':
                assert not timeline['keycaps'] and timeline['cursor'][0]['at'] >= start + 1.2
                cursor = timeline['cursor']
                press = next(i for i, point in enumerate(cursor) if point.get('pressed'))
                assert cursor[press - 1]['at'] - cursor[0]['at'] >= 1, 'The pointer crossed too fast'
            else:
                assert not timeline['clicks'] and not timeline['cursor']
                key, = timeline['keycaps']
                assert key['label'] == 'Enter' and key['at'] >= start + 1.2

        beats = json.loads((work / 'beats.json').read_text())
        for beat in beats:
            if beat['id'] in ('b5', 'b6'):
                beat['avatar'] = POSITIONS[beat['id']]
        (work / 'beats.json').write_text(json.dumps(beats))
        (work / 'cards.css').write_text(
            'body { --cursor-color: #8335cc }\n'
            'body[data-card="before"] { background: #713453 }\n'
            'body[data-card="after"] { background: #106248 }\n'
        )
        subprocess.run(['./assemble.sh'], cwd=work, check=True, env=env)
        themed = {'b1': (113, 52, 83), 'b4': (16, 98, 72)}
        frame_count = check_movie(work / 'test.mp4', True, themed, (131, 53, 204))
        defaults = dict(env, AVATAR_DIR='off', CARD_THEME='default')
        subprocess.run(['./assemble.sh'], cwd=work, check=True, env=defaults)
        plain = dict.fromkeys(('b1', 'b4'), (17, 18, 20))
        plain_count = check_movie(work / 'test.mp4', False, plain, (236, 72, 21))
        assert plain_count == frame_count, 'The avatar or card theme changed video length'
        print('The smoke test passed.')


if __name__ == '__main__':
    main()
