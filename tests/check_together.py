"""Headless checks for the shared room ("함께"). Run after `python build.py` (or `--local`).

    python tests/check_together.py            # uses dist/index.html
    python tests/check_together.py --local    # uses dist/local.html

Tabs of one browser talk through a BroadcastChannel instead of WebRTC (page opened with ?net=bc), so no network is needed
for the sync logic itself. Checks: a joiner adopts the room instead of wiping it, add/del reach everyone, undo only takes back
my own pieces, friends' characters show up and move, a third latecomer does not disturb the room, leaving clears the friend.
"""
import asyncio, functools, http.server, os, sys, threading
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE = 'dist/local.html' if '--local' in sys.argv else 'dist/index.html'
PORT = 8766


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

IDS = "__dbg.mods.map(m=>m.id).sort().join()"

async def until(pg, expr, ms=6000, step=100):
    for _ in range(ms // step):
        if await pg.evaluate(expr): return True
        await pg.wait_for_timeout(step)
    return False


async def main():
    ok = True
    def check(name, cond):
        nonlocal ok
        print(('ok   ' if cond else 'FAIL ') + name); ok &= bool(cond)

    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        ctx = await b.new_context(viewport={'width': 900, 'height': 640})
        errs = []
        async def open_page(url):
            pg = await ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(url); await pg.wait_for_timeout(800); return pg

        A = await open_page(f'http://127.0.0.1:{PORT}/{PAGE}?net=bc')
        await A.wait_for_function('!__dbg.intro.active', timeout=40000)        # the opening plays first and locks the dock
        n0 = await A.evaluate('__dbg.mods.length')
        await A.click('#bTogether'); await A.wait_for_timeout(300)
        room = await A.evaluate('location.hash'); check('room link in url', room.startswith('#r='))
        check('creator keeps the opening scene', await A.evaluate('__dbg.mods.length') == n0 and n0 > 0)

        B = await open_page(f'http://127.0.0.1:{PORT}/{PAGE}?net=bc{room}')
        check('joiner gets no opening animation or spin', await B.evaluate('!__dbg.intro.active && !__dbg.title.mesh.visible && __dbg.W.rotation.z === 0'))
        check('joiner starts empty then adopts the room', await until(B, f'__dbg.mods.length === {n0}'))
        check('same piece ids on both', await A.evaluate(IDS) == await B.evaluate(IDS))
        check('each sees one friend', await until(A, '__dbg.NET && __dbg.NET.peers.size === 1') and await until(B, '__dbg.NET && __dbg.NET.peers.size === 1'))
        check('distinct colours', await A.evaluate('__dbg.NET.c') != await B.evaluate('__dbg.NET.c'))

        # a piece placed by A reaches B, with the same owner
        a_id = await A.evaluate("""(()=>{const d=__dbg;const m=d.mods[0];const fp=m.ports.filter(p=>!p.link);
          for(const p of fp) for(const t of ['C1','Q','P']){const c=d.candidates(t,p); if(c.length) return d.place(t,c[0]).id;} return null;})()""")
        check('A placed a piece', a_id is not None)
        check('B receives it', await until(B, f'__dbg.mods.some(m=>m.id==={a_id!r})'))
        check('B sees A as owner', await B.evaluate(f'__dbg.mods.find(m=>m.id==={a_id!r}).owner') == await A.evaluate('__dbg.UID'))

        # B places one, then A "undoes": only A's own piece goes, B's stays
        await A.evaluate('__dbg.snapshot()')
        a2 = await A.evaluate("""(()=>{const d=__dbg;for(const m of d.mods){for(const p of m.ports.filter(p=>!p.link)) for(const t of ['C1','Q']){const c=d.candidates(t,p); if(c.length) return d.place(t,c[0]).id;}} return null;})()""")
        b1 = await B.evaluate("""(()=>{const d=__dbg;for(const m of d.mods){for(const p of m.ports.filter(p=>!p.link)) for(const t of ['C1','Q']){const c=d.candidates(t,p); if(c.length) return d.place(t,c[0]).id;}} return null;})()""")
        check('both placed another piece', a2 and b1)
        await until(A, f'__dbg.mods.some(m=>m.id==={b1!r})'); await until(B, f'__dbg.mods.some(m=>m.id==={a2!r})')
        await A.evaluate('__dbg.restore(__dbg.undo.pop())')
        check('undo removed my piece on A', not await A.evaluate(f'__dbg.mods.some(m=>m.id==={a2!r})'))
        check('undo left the friend piece on A', await A.evaluate(f'__dbg.mods.some(m=>m.id==={b1!r})'))
        check('removal reached B', await until(B, f'!__dbg.mods.some(m=>m.id==={a2!r})'))
        check('B kept its own piece', await B.evaluate(f'__dbg.mods.some(m=>m.id==={b1!r})'))

        # B deletes a piece of A; A's undo must not bring back what a friend removed on purpose
        await B.evaluate(f'__dbg.removeModule(__dbg.mods.find(m=>m.id==={a_id!r}))')
        check('A loses the piece B removed', await until(A, f'!__dbg.mods.some(m=>m.id==={a_id!r})'))
        check('both rooms agree', await until(A, f'{IDS} === ' + repr(await B.evaluate(IDS))))

        # characters
        check('my character stands somewhere', await until(A, '__dbg.NET.me && __dbg.NET.me.node && __dbg.NET.me.g.visible'))
        check('A sees B\'s character moving', await until(A, "[...__dbg.NET.peers.values()].some(p=>p.init && p.vis)"))
        p1 = await A.evaluate("[...__dbg.NET.peers.values()][0].tp.toArray()"); await A.wait_for_timeout(1500)
        p2 = await A.evaluate("[...__dbg.NET.peers.values()][0].tp.toArray()")
        check('friend character walks', sum(abs(x - y) for x, y in zip(p1, p2)) > 0.01)
        await A.click('#bFollow'); await A.wait_for_timeout(200)
        check('follow button takes my own character', await A.evaluate("document.getElementById('bFollow').getAttribute('aria-pressed') === 'true'"))
        await A.keyboard.press('Escape')

        # a third latecomer adopts, never wipes
        total = await A.evaluate('__dbg.mods.length')
        C = await open_page(f'http://127.0.0.1:{PORT}/{PAGE}?net=bc{room}')
        check('latecomer adopts', await until(C, f'__dbg.mods.length === {total}'))
        await A.wait_for_timeout(500)
        check('room untouched by latecomer', await A.evaluate('__dbg.mods.length') == total and await B.evaluate('__dbg.mods.length') == total)
        check('A sees two friends', await until(A, '__dbg.NET.peers.size === 2'))
        cols = await A.evaluate('[__dbg.NET.c, ...[...__dbg.NET.peers.values()].map(p=>p.c)]')
        check('three distinct colours', len(set(cols)) == 3)

        # leaving
        await B.click('#bLeave')
        check('A no longer sees B', await until(A, '__dbg.NET.peers.size === 1'))
        check('B left the room', await B.evaluate('!__dbg.NET && !location.hash'))

        print('page errors', errs); ok &= not errs
        await b.close()
    print('PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


asyncio.run(main())
