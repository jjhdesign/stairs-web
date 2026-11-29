"""Headless checks for the phone version. Run after `python build.py` (or `--local`).

    python tests/check_mobile.py            # uses dist/index.html
    python tests/check_mobile.py --local    # uses dist/local.html

The page is opened the way a phone opens it (390 x 844, touch, mobile emulation), with no ?mobile=1, so the detection itself is tested.
Touches (stick, drags, taps, pinch) are real touch events sent through the DevTools protocol.
Flow checked: the opening plays (words, turn) with the structure left whole and the people walking -> the view is yours in third person
(drag turns it, pinch zooms) -> tapping a person puts you in their eyes (stick, drag to look, jump, next person) -> the "whole view" button
goes back out -> info window, photo, loading another combination.
"""
import asyncio, functools, http.server, os, sys, threading
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
PAGE = 'dist/local.html' if '--local' in sys.argv else 'dist/index.html'
PORT = 8767


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()


async def main():
    ok = True
    def check(name, cond, extra=''):
        nonlocal ok
        print(('ok   ' if cond else 'FAIL ') + name + (('  ' + str(extra)) if extra != '' else '')); ok &= bool(cond)

    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'])
        ctx = await b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        pg = await ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        cdp = await ctx.new_cdp_session(pg)

        async def touch(kind, *pts):
            await cdp.send('Input.dispatchTouchEvent', {'type': kind, 'touchPoints': [{'x': x, 'y': y, 'id': i} for i, (x, y) in enumerate(pts)] if kind != 'touchEnd' else []})

        async def tap(x, y):
            await touch('touchStart', (x, y)); await touch('touchEnd'); await pg.wait_for_timeout(150)

        async def center(sel):
            return await pg.evaluate('(s)=>{const r=document.querySelector(s).getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}', sel)

        await pg.goto(f'http://127.0.0.1:{PORT}/{PAGE}')
        await pg.wait_for_function('window.__dbg && __dbg.intro.started', timeout=30000)

        check('detected as a phone', await pg.evaluate('__dbg.MOBILE && document.body.classList.contains("mobile")'))

        # ---- the opening: words and the turn, the structure whole, people walking, nothing to touch yet
        op = await pg.evaluate('({active:__dbg.intro.active, locked:__dbg.intro.locked, mobile:__dbg.intro.mobile, title:__dbg.title.mesh.visible, mods:__dbg.mods.length, turned:__dbg.W.rotation.z>0.001, people:__dbg.walkers.length, follow:!!__dbg.follow})')
        check('the opening plays on a phone', op['active'] and op['locked'] and op['mobile'] and op['title'] and op['turned'], op)
        ink = await pg.evaluate('''(()=>{const c=__dbg.title.cv,g=c.getContext("2d"),d=g.getImageData(0,0,c.width,c.height).data;let x0=1e9,x1=-1,y0=1e9,y1=-1;
          for(let y=0;y<c.height;y+=2)for(let x=0;x<c.width;x+=2)if(d[(y*c.width+x)*4+3]>40){if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y}
          return {x0:x0/c.width,x1:x1/c.width,y0:y0/c.height,y1:y1/c.height,vert:__dbg.title.uniforms?__dbg.title.uniforms.uVert.value:null}})()''')
        check('the word runs down the right edge, turned a quarter (Figma frame 2)', ink['x0'] > 0.40 and ink['x1'] > 0.97 and ink['y0'] < 0.03 and ink['y1'] > 0.95, ink)
        lbl = await pg.evaluate('''(()=>{const r=s=>{const b=document.querySelector(s).getBoundingClientRect();return [Math.round(b.left),Math.round(b.top),Math.round(b.width),Math.round(b.height)]};
          return {mode:getComputedStyle(document.querySelector(".lbl.l1")).writingMode,l1:r(".lbl.l1"),l2:r(".lbl.l2"),l3:r(".lbl.l3"),l2show:getComputedStyle(document.querySelector(".lbl.l2")).display}})()''')
        check('the small lines are turned and sit on the left edge: top, middle, bottom', lbl['mode'] == 'vertical-rl' and lbl['l2show'] != 'none' and lbl['l1'][0] < 20 and lbl['l1'][1] < 20 and lbl['l2'][0] < 40 and 250 < lbl['l2'][1] < 340 and lbl['l3'][0] < 20 and lbl['l3'][1] + lbl['l3'][3] > 800, lbl)
        check('the structure is whole and people are walking while it plays', op['mods'] == 32 and op['people'] >= 5 and not op['follow'], (op['mods'], op['people']))
        await pg.wait_for_timeout(2500)
        mid = await pg.evaluate('({mods:__dbg.mods.length, people:__dbg.walkers.length, active:__dbg.intro.active})')
        check('it is whole part-way through and after (nothing is taken apart)', mid['mods'] == 32, mid)          # (how far the 5 s opening has got depends on the machine's speed)
        await pg.wait_for_function('document.body.classList.contains("intro-out")', timeout=20000); await pg.wait_for_timeout(200)
        names = await pg.evaluate('[...document.querySelectorAll(".lbl")].map(l=>getComputedStyle(l).animationName)')
        check('all three small lines leave the same way (none replays its entrance)', names == ['lblOut', 'lblOut', 'lblOut'], names)
        await pg.wait_for_function('!__dbg.intro.active', timeout=20000)
        end = await pg.evaluate('({mods:__dbg.mods.length, locked:__dbg.intro.locked, ctl:__dbg.controls.enabled, rot:Math.abs(__dbg.W.rotation.z), title:__dbg.title.mesh.visible, dock:document.getElementById("dock").inert, follow:!!__dbg.follow, fov:__dbg.camera.fov})')
        check('after the opening: whole structure, controls open, third person', end['mods'] == 32 and not end['locked'] and end['ctl'] and end['rot'] < 1e-9 and not end['title'] and not end['dock'] and not end['follow'] and end['fov'] == 28, end)

        vis = await pg.evaluate('''(()=>{const d=id=>getComputedStyle(document.getElementById(id)).display; const ids=["mods","bRot","bDel","bUndo","bClear","bPeople","bFollow","bTogether","bLeave","bNext","bOverview","bPreset","bSound","bExport","bAbout","joy","jumpBtn"];
          return Object.fromEntries(ids.map(i=>[i,d(i)]))})()''')
        check('building tools are gone', all(vis[i] == 'none' for i in ['mods', 'bRot', 'bDel', 'bUndo', 'bClear', 'bPeople', 'bFollow', 'bTogether', 'bLeave']))
        check('in the overview the dock has: next person, combinations, sound, photo, info (no stick, no way-out yet)',
              all(vis[i] != 'none' for i in ['bNext', 'bPreset', 'bSound', 'bExport', 'bAbout']) and all(vis[i] == 'none' for i in ['bOverview', 'joy', 'jumpBtn']), vis)

        # ---- third person: drag turns the view, pinch zooms, taps on the scene build nothing
        ids0 = await pg.evaluate('__dbg.mods.map(m=>m.id).sort().join()')
        cam0 = await pg.evaluate('(()=>{const c=__dbg.camera.position,t=__dbg.controls.target;return {p:[c.x,c.y,c.z],d:c.distanceTo(t)}})()')
        await touch('touchStart', (120, 300))
        for i in range(1, 9): await touch('touchMove', (120 + i * 22, 300)); await pg.wait_for_timeout(30)
        await touch('touchEnd'); await pg.wait_for_timeout(500)
        cam1 = await pg.evaluate('(()=>{const c=__dbg.camera.position,t=__dbg.controls.target;return {p:[c.x,c.y,c.z],d:c.distanceTo(t)}})()')
        moved = sum(abs(a - c) for a, c in zip(cam0['p'], cam1['p']))
        check('dragging on the scene turns the view around the structure', moved > 3 and abs(cam1['d'] - cam0['d']) < 1.5, round(moved, 2))
        await touch('touchStart', (150, 420), (240, 420))
        for i in range(1, 8): await touch('touchMove', (150 - i * 14, 420), (240 + i * 14, 420)); await pg.wait_for_timeout(30)
        await touch('touchEnd'); await pg.wait_for_timeout(500)
        cam2 = await pg.evaluate('__dbg.camera.position.distanceTo(__dbg.controls.target)')
        check('pinching zooms in', cam2 < cam1['d'] - 2, (round(cam1['d'], 1), round(cam2, 1)))
        # and back out again, so the people are in view for the next steps
        await touch('touchStart', (60, 420), (330, 420))
        for i in range(1, 9): await touch('touchMove', (60 + i * 14, 420), (330 - i * 14, 420)); await pg.wait_for_timeout(30)
        await touch('touchEnd'); await pg.wait_for_timeout(500)
        cam3 = await pg.evaluate('__dbg.camera.position.distanceTo(__dbg.controls.target)')
        check('pinching the other way zooms out', cam3 > cam2 + 2, (round(cam2, 1), round(cam3, 1)))
        await pg.evaluate('(()=>{const d=__dbg;d.camera.position.sub(d.controls.target).setLength(26).add(d.controls.target)})()'); await pg.wait_for_timeout(400)
        check('taps and drags build, move and remove nothing', await pg.evaluate('__dbg.mods.map(m=>m.id).sort().join()') == ids0)

        # a drag that starts right on a person only moves the view; it must not pull you into them
        dspot = await pg.evaluate('''(()=>{const d=__dbg;for(const w of d.walkers){if(!w.node||w.me)continue;const p=w.pos.clone().addScaledVector(w.up,0.28),[x,y]=d.scr(p);if(x>40&&x<300&&y>110&&y<640)return [x,y]}return null})()''')
        check('a person is on screen for the drag test', dspot is not None)
        if dspot:
            camA = await pg.evaluate('__dbg.camera.position.toArray()')
            await touch('touchStart', tuple(dspot))
            for i in range(1, 9): await touch('touchMove', (dspot[0] + i * 12, dspot[1])); await pg.wait_for_timeout(30)
            await touch('touchEnd'); await pg.wait_for_timeout(400)
            camB = await pg.evaluate('__dbg.camera.position.toArray()')
            check('a drag starting on a person turns the view, not first person', not await pg.evaluate('!!__dbg.follow') and sum(abs(a - c) for a, c in zip(camA, camB)) > 1)

        # ---- tap a person: into their eyes
        spot = await pg.evaluate('''(()=>{const d=__dbg;for(const w of d.walkers){if(!w.node||w.me)continue;const p=w.pos.clone().addScaledVector(w.up,0.28),[x,y]=d.scr(p);if(x>30&&x<360&&y>110&&y<640)return [x,y]}return null})()''')
        check('a person is on screen to tap', spot is not None)
        if spot: await tap(*spot)
        fp = await pg.evaluate('({follow:!!__dbg.follow, fp:!!__dbg.follow&&__dbg.follow.fp, fov:__dbg.camera.fov, ownBody:__dbg.follow&&__dbg.follow.w.g.visible, ctl:__dbg.controls.enabled})')
        check('tapping a person puts you in their eyes (wide view, own body hidden)', fp['follow'] and fp['fp'] and fp['fov'] > 80 and not fp['ownBody'] and not fp['ctl'], fp)
        vis2 = await pg.evaluate('''(()=>{const d=id=>getComputedStyle(document.getElementById(id)).display;return {joy:d("joy"),jump:d("jumpBtn"),out:d("bOverview")}})()''')
        check('stick, jump and the way back out appear', all(v != 'none' for v in vis2.values()), vis2)

        # stick
        jx, jy = await center('#joy')
        await touch('touchStart', (jx, jy)); await touch('touchMove', (jx, jy - 40)); await pg.wait_for_timeout(250)
        ctl = await pg.evaluate('__dbg.keyCtl()')
        # (the person may happen to face a wall: turn in 45 degree steps until the stick gets them going)
        moved = await pg.evaluate('''(()=>{const d=__dbg,w=d.follow.w;let best=0;for(let k=0;k<8&&best<=0.3;k++){if(k)w.head.applyAxisAngle(w.up,0.785);const a=w.pos.clone();for(let i=0;i<20;i++)d.stepWalker(w,0.05);best=Math.max(best,w.pos.distanceTo(a))}return best})()''')
        await touch('touchMove', (jx, jy - 70)); await pg.wait_for_timeout(200)
        run = await pg.evaluate('__dbg.keyCtl().run')
        await touch('touchEnd'); await pg.wait_for_timeout(200)
        after = await pg.evaluate('__dbg.keyCtl()')
        check('stick up = forward, and the person walks', ctl['f'] == 1 and ctl['s'] == 0 and moved > 0.3, (ctl, round(moved, 3)))
        check('pushing the stick to the rim runs; letting go stops', run is True and after['f'] == 0 and after['s'] == 0 and after['run'] is False)

        # look around
        h0 = await pg.evaluate('(()=>{const h=__dbg.follow.w.head;return [h.x,h.y,h.z]})()'); pitch0 = await pg.evaluate('__dbg.follow.fpPitch')
        await touch('touchStart', (120, 420))
        for i in range(1, 7): await touch('touchMove', (120 + i * 18, 420 - i * 10)); await pg.wait_for_timeout(30)
        await touch('touchEnd'); await pg.wait_for_timeout(150)
        h1 = await pg.evaluate('(()=>{const h=__dbg.follow.w.head;return [h.x,h.y,h.z]})()'); pitch1 = await pg.evaluate('__dbg.follow.fpPitch')
        dot = sum(a * c for a, c in zip(h0, h1))
        check('dragging turns the person and tilts the view up', dot < 0.95 and pitch1 > pitch0 + 0.15, (round(dot, 3), round(pitch1, 3)))

        # jump
        jbx, jby = await center('#jumpBtn'); await touch('touchStart', (jbx, jby)); await touch('touchEnd')
        jumped = await pg.evaluate('''new Promise(res=>{const w=__dbg.follow.w;let n=0;const f=()=>{if(w.air||w.fly||w.jumpT>=0){res(true)}else if(n++>40){res(false)}else requestAnimationFrame(f)};f()})''')
        check('the jump button makes the person jump', jumped)

        # another person
        w0 = await pg.evaluate('__dbg.follow.w.g.id')
        nx, ny = await center('#bNext'); await tap(nx, ny); await pg.wait_for_timeout(150)
        w1 = await pg.evaluate('({id:__dbg.follow.w.g.id, fp:__dbg.follow.fp})')
        check('"next person" moves into someone else, still first person', w1['id'] != w0 and w1['fp'], w1)

        # back out
        ox, oy = await center('#bOverview'); await tap(ox, oy); await pg.wait_for_timeout(200)
        out = await pg.evaluate('''({follow:!!__dbg.follow, fov:__dbg.camera.fov, near:__dbg.camera.near, ctl:__dbg.controls.enabled, joy:getComputedStyle(document.getElementById("joy")).display,
          people:__dbg.walkers.filter(w=>!w.me).every(w=>w.g.visible), onFp:document.body.classList.contains("fp")})''')
        check('"whole view" goes back out: third person, controls back, everyone visible', not out['follow'] and out['fov'] == 28 and out['ctl'] and out['joy'] == 'none' and out['people'] and not out['onFp'], out)

        # next person works from the overview too
        await tap(nx, ny); await pg.wait_for_timeout(200)
        check('"next person" also works from the overview', await pg.evaluate('!!__dbg.follow && __dbg.follow.fp'))
        await tap(ox, oy); await pg.wait_for_timeout(200)

        # ---- info: the notice, then the statement
        ax, ay = await center('#bAbout'); await tap(ax, ay); await pg.wait_for_timeout(500)
        info = await pg.evaluate('''(()=>{const n=document.getElementById("aboutNotice");return {open:document.getElementById("about").classList.contains("on"),shown:!n.hidden&&getComputedStyle(n).display!=="none",text:n.textContent,hasStatement:document.getElementById("aboutBody").textContent.includes("엘리베이터")}})()''')
        check('info shows the "limited on mobile" notice and the statement below', info['open'] and info['shown'] and '제한' in info['text'] and 'PC' in info['text'] and info['hasStatement'], info['text'])
        full = await pg.evaluate('''(()=>{const c=document.querySelector("#about .card"),r=c.getBoundingClientRect(),cs=getComputedStyle(c),n=getComputedStyle(document.getElementById("aboutNotice"));
          return {w:Math.round(r.width),h:Math.round(r.height),iw:innerWidth,ih:innerHeight,radius:cs.borderTopLeftRadius,border:cs.borderTopWidth,shadow:cs.boxShadow,noticeBg:n.backgroundColor,noticePad:n.paddingLeft}})()''')
        check('on a phone the statement covers the whole screen, no card edge', full['w'] == full['iw'] and full['h'] == full['ih'] and full['radius'] == '0px' and full['border'] == '0px' and full['shadow'] == 'none', full)
        check('the notice is plain text, not a box', full['noticeBg'] in ('rgba(0, 0, 0, 0)', 'transparent') and full['noticePad'] == '0px', (full['noticeBg'], full['noticePad']))
        cx, cy = await center('#aboutClose'); await tap(cx, cy); await pg.wait_for_timeout(400)
        check('the close button closes it', not await pg.evaluate('document.getElementById("about").classList.contains("on")'))

        # ---- photo
        ex, ey = await center('#bExport'); await tap(ex, ey); await pg.wait_for_timeout(400)
        menu = await pg.evaluate('document.getElementById("exp").classList.contains("on")')
        bx, by = await center('#exp button[data-bg="1"]')
        async with pg.expect_download(timeout=30000) as dl:
            await touch('touchStart', (bx, by)); await touch('touchEnd')
        path = await (await dl.value).path()
        from PIL import Image
        im = Image.open(path).convert('RGB'); W_, H_ = im.size
        rows = [y for y in range(int(H_ * 0.9), H_) if sum(1 for x in range(0, int(W_ * 0.3)) if sum(im.getpixel((x, y))) > 600) >= 2]       # the name, bottom left
        span = (max(rows) - min(rows) + 1) if rows else 0; want = 13.33 * W_ / 390 * 0.88
        check('on a phone the name and the copyright are about 10 pt (capital height)', rows and 0.8 * want <= span <= 1.25 * want, (span, round(want, 1), im.size))
        im = Image.open(path)
        im = Image.open(path); check('the photo menu opens and a PNG is saved', menu and im.format == 'PNG' and im.size[0] >= 700, im.size)
        await pg.wait_for_timeout(500)

        # ---- another combination, while in someone's eyes: the person is replaced, so you land back in the overview
        mods0 = await pg.evaluate('__dbg.mods.length')
        await tap(nx, ny); await pg.wait_for_timeout(200)
        px, py = await center('#bPreset'); await tap(px, py); await pg.wait_for_timeout(1200)
        st2 = await pg.evaluate('({mods:__dbg.mods.length, follow:!!__dbg.follow, people:__dbg.walkers.length})')
        check('loading another combination replaces the structure and the people keep walking', st2['mods'] != mods0 and st2['people'] >= 3, (mods0, st2))

        check('no page errors', not errs, errs)
        await b.close()
    print('PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


asyncio.run(main())
