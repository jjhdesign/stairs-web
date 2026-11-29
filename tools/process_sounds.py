"""Turn the raw phone recordings into the short clips the page plays, and pack them into data/sounds.json.

    python tools/process_sounds.py          (needs ffmpeg on PATH and numpy)

Each placing recording (place-1..4) has one hit: it is cut from just before the hit to where the ring
dies away, given a gentle low cut (~70 Hz), short fades and a peak of 0.7. walk.m4a holds two footsteps;
5a is the first one (the one the page uses), 5b the second, which the recording cuts off.
Keys in sounds.json: "1".."4" = placing, "5a" / "5b" = footsteps.
"""
import base64, json, subprocess, wave
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW, CLIPS = ROOT / 'assets/sounds/raw', ROOT / 'assets/sounds/clips'
# name: (source file, start sec, end sec or None) -- start is just before the hit
CUTS = {'1': ('place-1.m4a', 0.67, None), '2': ('place-2.m4a', 0.59, None), '3': ('place-3.m4a', 0.65, None),
        '4': ('place-4.m4a', 0.71, None), '5a': ('walk.m4a', 0.43, 1.19), '5b': ('walk.m4a', 1.21, None)}


def read(path):
    tmp = CLIPS / '_tmp.wav'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(path), '-ac', '1', '-ar', '44100', str(tmp)], check=True)
    w = wave.open(str(tmp)); sr = w.getframerate()
    x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float) / 32768
    w.close(); tmp.unlink()
    return x, sr


def clip(x, sr, s, e):
    seg = x[max(0, int((s - 0.012) * sr)):(int(e * sr) if e else len(x))].copy()
    on = np.argmax(np.abs(seg) > np.abs(seg).max() * 0.08)
    seg = seg[max(0, on - int(0.004 * sr)):]
    env = np.convolve(np.abs(seg), np.ones(441) / 441, 'same'); pk = env.max(); end = len(seg)
    for j in range(int(0.05 * sr), len(seg)):
        if env[j] < pk * 0.004: end = j; break
    seg = seg[:min(len(seg), end + int(0.05 * sr))]
    y = np.zeros_like(seg); prev = px = 0.0
    for n, v in enumerate(seg): prev = 0.99 * (prev + v - px); px = v; y[n] = prev      # one-pole high-pass
    fi = int(0.003 * sr); y[:fi] *= np.linspace(0, 1, fi)
    fo = min(len(y) // 3, int(0.06 * sr)); y[-fo:] *= np.linspace(1, 0, fo) ** 2
    return y / np.abs(y).max() * 0.7


def main():
    CLIPS.mkdir(parents=True, exist_ok=True)
    out = {}
    for k, (src, s, e) in CUTS.items():
        x, sr = read(RAW / src)
        y = clip(x, sr, s, e)
        wav, mp3 = CLIPS / f'clip{k}.wav', CLIPS / f'clip{k}.mp3'
        w = wave.open(str(wav), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((y * 32767).astype(np.int16).tobytes()); w.close()
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(wav), '-c:a', 'libmp3lame', '-b:a', '112k', str(mp3)], check=True)
        out[k] = 'data:audio/mpeg;base64,' + base64.b64encode(mp3.read_bytes()).decode()
        print(k, f'{len(y) / sr:.3f}s')
    (ROOT / 'data/sounds.json').write_text(json.dumps(out))
    print('wrote data/sounds.json')


if __name__ == '__main__':
    main()
