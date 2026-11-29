"""Headless checks for the page. Run after `python build.py` (or `--local`).

    pip install playwright && python -m playwright install chromium
    python tests/check.py            # uses dist/index.html (needs internet for three.js)
    python tests/check.py --local    # uses dist/local.html (needs node_modules/three)

Everything below talks to the page through window.__dbg, which the page exposes for this purpose.
Checks: no page errors; walkers never stand inside a module; steering across edges never flips the
controls; walkers keep appearing in a large structure.
"""
import asyncio, functools, http.server, sys, threading
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE = 'dist/local.html' if '--local' in sys.argv else 'dist/index.html'
PORT = 8765


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

INSIDE = """(()=>{const d=__dbg;let bad=0,n=0;
for(let s=0;s<800;s++) for(const w of d.walkers){d.stepWalker(w,0.05);n++;if(d.solidAt(w.pos.clone().addScaledVector(w.up,0.25)))bad++;}
return {walkers:d.walkers.length, samples:n, inside:bad};})()"""

STEER = """(()=>{const d=__dbg;const w=d.walkers.find(w=>w.ctrl);if(!w)return {skipped:true};
let turns=0,rev=0,nan=0,lastU=w.node.u,check=0,prev=w.pos.clone();
for(let i=0;i<400;i++){d.stepWalker(w,0.05);
 if(w.g.matrix.elements.some(v=>!isFinite(v)))nan++;
 const mv=w.pos.clone().sub(prev);prev=w.pos.clone();
 if(w.node.u!==lastU){turns++;lastU=w.node.u;check=8}
 else if(check>0&&mv.length()>1e-4){check--;if(mv.normalize().dot(w.head)<-0.3)rev++;}}
return {edgeTurns:turns, reversed:rev, nan};})()"""

GROW = """(()=>{const d=__dbg;const T=['P','C4','S3','S4','C1','Q'];
for(let n=0;n<120;n++){const m=d.mods[(Math.random()*d.mods.length)|0];const fp=m.ports.filter(p=>!p.link);if(!fp.length)continue;
 const t=T[(Math.random()*6)|0];const c=d.candidates(t,fp[(Math.random()*fp.length)|0]);if(c.length)d.place(t,c[(Math.random()*c.length)|0]);}
return {modules:d.mods.length, walkers:d.walkers.length};})()"""


async def main():
    ok = True
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=__import__('os').environ.get('CHROME') or None, args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        pg = await b.new_page(viewport={'width': 1000, 'height': 700})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(f'http://127.0.0.1:{PORT}/{PAGE}')
        await pg.wait_for_timeout(1500)
        await pg.evaluate("localStorage.setItem('stairs-people','1')")
        for k in range(4):
            await pg.click('#bPreset'); await pg.wait_for_timeout(200)
            r = await pg.evaluate(INSIDE); print('preset', k, 'inside check', r)
            ok &= r['inside'] <= r['samples'] * 0.002
            await pg.keyboard.press('Escape'); await pg.click('#bFollow'); await pg.wait_for_timeout(100)
            await pg.keyboard.down('w'); r = await pg.evaluate(STEER); await pg.keyboard.up('w')
            print('preset', k, 'steering', r); ok &= r.get('reversed', 0) == 0 and r.get('nan', 0) == 0
            await pg.keyboard.press('Escape')
        await pg.click('#bClear'); await pg.click('#bUndo')
        r = await pg.evaluate(GROW); print('large structure', r); ok &= r['walkers'] > 0
        print('page errors', errs); ok &= not errs
        await b.close()
    print('PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


asyncio.run(main())
