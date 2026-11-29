"""A surface image -> data/texture.json (seamless 1024px tile, base64 JPEG) for the page.

    python tools/process_texture.py assets/textures/porcelain-pale-blue.png --albedo   # the picture itself is the colour
    python tools/process_texture.py assets/textures/porcelain-source.png               # only its fine mottling, on the module colour

Both: crop a square, cross-fade it with a half-shifted copy so the edges meet.
--albedo : keep the colours as they are (the page uses the image as Base Color).
default  : flatten the slow shading, exaggerate the remaining mottling and keep it as one grey channel centred just below white;
           the page multiplies it with the module colour.
Needs pillow and numpy.
"""
import base64, io, json, sys
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
N = 1024
BOOST = 2.6          # grain mode: how much the mottling is exaggerated (that source is very quiet)
CENTER = 0.955       # grain mode: mean grey

args = [a for a in sys.argv[1:] if not a.startswith('--')]
albedo = '--albedo' in sys.argv
path = Path(args[0]) if args else ROOT / 'assets/textures/porcelain-source.png'
src = Image.open(path).convert('RGB' if albedo else 'L')
w, h = src.size
sq = src.crop(((w - h) // 2, 0, (w - h) // 2 + h, h)) if w >= h else src.crop((0, (h - w) // 2, w, (h - w) // 2 + w))
a = np.asarray(sq.resize((N, N), Image.LANCZOS), dtype=np.float64)
if a.ndim == 2: a = a[:, :, None]

# seamless: one axis at a time, the picture in the middle and a half-shifted copy at the edges, so the copy's own seam is never visible
t = np.abs(np.linspace(-1, 1, N))
win = np.cos(t * np.pi / 2) ** 2                        # 1 in the middle, 0 at the edges
a = a * win[None, :, None] + np.roll(a, N // 2, axis=1) * (1 - win[None, :, None])
a = a * win[:, None, None] + np.roll(a, N // 2, axis=0) * (1 - win[:, None, None])

if not albedo:
    # flatten slow shading: gaussian blur in the frequency domain, periodic by nature so the tile stays seamless
    f = np.fft.fftfreq(N)
    G = np.exp(-2 * (np.pi ** 2) * 70 ** 2 * (f[None, :] ** 2 + f[:, None] ** 2))
    g = a[:, :, 0]
    blur = np.real(np.fft.ifft2(np.fft.fft2(g) * G))
    d = g / np.maximum(blur, 1)
    d = 1 + (d - 1) * BOOST
    a = (d / d.mean() * CENTER * 255)[:, :, None]

a = np.clip(a, 0, 255)
img = Image.fromarray(a.astype(np.uint8)[:, :, 0] if a.shape[2] == 1 else a.astype(np.uint8), 'L' if a.shape[2] == 1 else 'RGB')
buf = io.BytesIO(); img.save(buf, 'JPEG', quality=90, optimize=True)
mean = (a.mean((0, 1)) / 255).tolist(); mean = mean * 3 if len(mean) == 1 else mean
(ROOT / 'data/texture.json').write_text(json.dumps({'map': 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode(),
                                                     'mean': [round(m, 4) for m in mean], 'albedo': albedo}), encoding='utf-8')
e = np.asarray(img, float)
print('wrote data/texture.json', len(buf.getvalue()) // 1024, 'KB  mean', [round(m * 255) for m in mean], ' std', round(float(e.std()), 2),
      ' seam LR', round(float(np.abs(e[:, 0] - e[:, -1]).mean()), 2), 'TB', round(float(np.abs(e[0] - e[-1]).mean()), 2),
      ' neighbour', round(float(np.abs(e[:, 1:] - e[:, :-1]).mean()), 2))
img.save(ROOT / 'assets/textures/porcelain-tile-preview.png')
