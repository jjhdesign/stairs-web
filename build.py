"""Assemble the single-file page: src/template.html + data/*.json -> dist/index.html

    python build.py            three.js from the jsDelivr CDN (what gets published)
    python build.py --local    three.js from ./node_modules (offline; run `npm i three@0.160.0` first)

Then serve the folder and open it, e.g.  python -m http.server 8000  ->  http://localhost:8000/dist/index.html
(opening the file directly with file:// will not load the ES modules).
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
local = '--local' in sys.argv
base = '../node_modules/three' if local else 'https://cdn.jsdelivr.net/npm/three@0.160.0'
importmap = {'imports': {'three': f'{base}/build/three.module.js', 'three/addons/': f'{base}/examples/jsm/'}}

html = (ROOT / 'src/template.html').read_text(encoding='utf-8')
html = html.replace('__SOUNDS__', (ROOT / 'data/sounds.json').read_text(encoding='utf-8'))
html = html.replace('__TEXTURE__', (ROOT / 'data/texture.json').read_text(encoding='utf-8'))
import base64
html = html.replace('__FONT__', base64.b64encode((ROOT / 'assets/fonts/anton-latin.woff2').read_bytes()).decode())
html = html.replace('__DATA__', (ROOT / 'data/modules.json').read_text(encoding='utf-8'))
html = html.replace('__IMPORTMAP__', json.dumps(importmap))
out = ROOT / 'dist' / ('local.html' if local else 'index.html')
out.parent.mkdir(exist_ok=True)
out.write_text(html, encoding='utf-8')
print('wrote', out.relative_to(ROOT), f'({len(html) // 1024} KB)')
if not local:                                   # GitHub Pages serves the docs/ folder of main
    pages = ROOT / 'docs' / 'index.html'
    pages.parent.mkdir(exist_ok=True)
    pages.write_text(html, encoding='utf-8')
    print('wrote', pages.relative_to(ROOT))
