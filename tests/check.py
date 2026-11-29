"""Headless checks for the page. Run after `python build.py` (or `--local`).

    pip install playwright pillow && python -m playwright install chromium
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
        # opening: words and a turned structure at first; nothing can be touched; at the end one stair is left and the camera is close
        await pg.wait_for_function('__dbg.intro.started', timeout=20000)
        on = await pg.evaluate('__dbg.intro.active && __dbg.title.mesh.visible && __dbg.intro.locked && document.getElementById("dock").inert && getComputedStyle(document.getElementById("dock")).opacity === "0"')       # the bar is hidden while the words play
        # the turn eases out over 4 s, so how far it has got depends on how slow the machine is: check that it began turned and is still turning
        turned = await pg.evaluate('__dbg.intro.SPIN > 0.5 && __dbg.W.rotation.z > 0.001')
        n_before = await pg.evaluate('__dbg.mods.length')
        await pg.mouse.move(300, 500); await pg.mouse.down(); await pg.mouse.up(); await pg.keyboard.press('2'); await pg.mouse.wheel(0, -300)
        still = await pg.evaluate('__dbg.intro.active && __dbg.mods.length === %d' % n_before)         # a click, a key and the wheel changed nothing
        await pg.wait_for_function('!__dbg.intro.active', timeout=40000)
        end = await pg.evaluate('''(()=>{const d=__dbg;return {mods:d.mods.map(m=>m.t).join(), free:!d.intro.locked && d.controls.enabled && !document.getElementById("dock").inert,
          home:Math.abs(d.W.rotation.z) < 1e-9, dist:d.camera.position.distanceTo(d.controls.target), people:d.walkers.length, words:d.title.mesh.visible}})()''')
        print('opening:', dict(locked=on, turned=turned, ignoredInput=still), end)
        ok &= bool(on and turned and still and end['mods'] == 'P' and end['free'] and end['home'] and abs(end['dist'] - 8.5) < 0.2 and end['people'] == 1 and not end['words'])
        # steering: walking speed, running (Shift / Ctrl) and jumping, on an open stretch of floor
        mv = await pg.evaluate("""(()=>{const d=__dbg,w=d.walkers[0],R=16;if(!w)return {skipped:true};
          let lane=null; for(let x=-60;x<=60&&!lane;x+=4)for(let y=-60;y<=60&&!lane;y+=4)for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){let ok=true;for(let i=0;i<=75;i++)if(!d.isNode(x+dx*i,y+dy*i,0,4)){ok=false;break}if(ok){lane={x,y,dx,dy};break}}
          if(!lane)return {noLane:true};
          const put=()=>{w.node={x:lane.x,y:lane.y,z:0,u:4};w.pos.set((lane.x+.5)/R,(lane.y+.5)/R,0);w.disp=w.pos.clone();w.to.copy(w.pos);w.wps=null;w.upTarget=4;w.up.set(0,0,1);w.head.set(lane.dx,lane.dy,0);w.fwd.copy(w.head);w.prev=null;w.q=null;w.pause=0;w.jumpT=-1;w.jumpReq=false;w.ctrl=true};
          const dist=()=>Math.hypot(w.pos.x-(lane.x+.5)/R,w.pos.y-(lane.y+.5)/R);
          const run=(keys,n)=>{put();d.held.clear();keys.forEach(k=>d.held.add(k));for(let i=0;i<n;i++)d.stepWalker(w,0.05);const r=dist();d.held.clear();return r};
          const walk=run(['w'],20), sprintShift=run(['w','shift'],20), sprintCtrl=run(['w','control'],20);
          put(); w.jumpReq=true; let peak=0,airFrames=0; for(let i=0;i<20;i++){d.stepWalker(w,0.05);peak=Math.max(peak,w.g.matrix.elements[14]);if(w.air)airFrames++}
          const landed=w.g.matrix.elements[14]; d.held.clear(); w.ctrl=false;
          return {walk:+walk.toFixed(3),shift:+sprintShift.toFixed(3),ctrl:+sprintCtrl.toFixed(3),expectWalk:+d.STEER_SPEED.toFixed(3),runX:d.RUN_MULT,peak:+peak.toFixed(3),landed:+landed.toFixed(3),airFrames};})()""")
        print('steering speeds (units per second):', mv)
        if mv.get('noLane') or mv.get('skipped'): ok = False; print('FAIL: no open floor lane to test on')
        else:
            ok &= abs(mv['walk'] / mv['expectWalk'] - 1) < 0.12                       # 1.5x the old steering speed
            ok &= 1.6 < mv['shift'] / mv['walk'] < 2.0 and 1.6 < mv['ctrl'] / mv['walk'] < 2.0          # both Shift and Ctrl run
            ok &= mv['peak'] > 0.15 and mv['landed'] < 0.04 and 10 <= mv['airFrames'] <= 14            # a hop of about 0.2 that comes back down in about 0.57 s
        # jumping from the top of a piece leaps off it and falls; from a side wall it is still the plain hop
        lp = await pg.evaluate("""(()=>{const d=__dbg,w=d.walkers[0],R=16;
          const stand=(n,hx,hy,hz)=>{w.node={x:n.x,y:n.y,z:n.z,u:n.u};const dv=[[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]][n.u];w.pos.set((n.x+.5-dv[0]*.5)/R,(n.y+.5-dv[1]*.5)/R,(n.z+.5-dv[2]*.5)/R);w.disp=w.pos.clone();w.to.copy(w.pos);w.wps=null;w.upTarget=n.u;w.up.set(...dv);w.head.set(hx,hy,hz);w.fwd.copy(w.head);w.prev=null;w.q=null;w.pause=0;w.jumpT=-1;w.jumpReq=false;w.fly=null;w.ctrl=true};
          let best=null;for(let x=-60;x<=60;x++)for(let y=-60;y<=60;y++)for(let z=6;z<=60;z++)if(d.isNode(x,y,z,4)&&(!best||z>best.z))best={x,y,z};
          if(!best)return {noTop:true};
          let edge=null;for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){let c={x:best.x,y:best.y},k=0;while(k<80&&d.isNode(c.x+dx,c.y+dy,best.z,4)){c.x+=dx;c.y+=dy;k++}
            let open=true;for(let j=1;j<=6;j++)if(d.solidV(c.x+dx*j,c.y+dy*j,best.z)||d.solidV(c.x+dx*j,c.y+dy*j,best.z+3))open=false; if(open&&k>0){edge={x:c.x,y:c.y,dx,dy};break}}
          if(!edge)return {noEdge:true,best};
          stand({x:edge.x,y:edge.y,z:best.z,u:4},edge.dx,edge.dy,0); d.held.clear(); d.held.add('w'); w.jumpReq=true;
          let sawFly=false,low=1e9; for(let i=0;i<160;i++){d.stepWalker(w,0.05);if(w.fly)sawFly=true;if(w.pos.z<low)low=w.pos.z}
          d.held.clear(); const out={startZ:best.z/R,sawFly,landed:{u:w.node.u,z:w.node.z},flying:!!w.fly,lowest:+low.toFixed(3)};
          // a side wall: the old hop (no flight)
          let side=null;for(let x=-40;x<=40&&!side;x++)for(let y=-40;y<=40&&!side;y++)for(let z=2;z<=20&&!side;z++)for(const u of [0,1,2,3])if(d.isNode(x,y,z,u)){side={x,y,z,u};break}
          if(!side)return {...out,noSide:true};
          stand(side,0,0,1); w.jumpReq=true; d.stepWalker(w,0.05); out.sideHop={fly:!!w.fly,air:w.air,jumpT:w.jumpT>=0}; w.ctrl=false; w.fly=null; return out;})()""")
        print('leap from a top face:', lp)
        if lp.get('noTop') or lp.get('noEdge') or lp.get('noSide'): ok = False; print('FAIL: could not set up the leap test', lp)
        else:
            ok &= bool(lp['sawFly'] and not lp['flying'] and lp['landed']['u'] == 4 and lp['landed']['z'] * 1.0 / 16 < lp['startZ'] - 0.3)   # left the top and came down lower
            ok &= bool(lp['sideHop']['air'] and not lp['sideHop']['fly'] and lp['sideHop']['jumpT'])                       # walls keep the plain hop
        # dock tooltips: no browser title boxes; hovering shows a dark grey pill with white words above the bar
        await pg.hover('#bUndo'); await pg.wait_for_timeout(700)
        tip = await pg.evaluate('''(()=>{const t=document.getElementById("tip"),cs=getComputedStyle(t),r=t.getBoundingClientRect(),d=document.getElementById("dock").getBoundingClientRect();
          return {on:t.classList.contains("on"),text:t.textContent,bg:cs.backgroundColor,color:cs.color,above:r.bottom<=d.top,titles:document.querySelectorAll("#dock [title]").length}})()''')
        print('tooltip:', tip); ok &= bool(tip['on'] and tip['text'] == '되돌리기 (Ctrl+Z)' and tip['bg'] == 'rgba(58, 57, 54, 0.94)' and tip['color'] == 'rgb(244, 242, 237)' and tip['above'] and tip['titles'] == 0)
        await pg.mouse.move(500, 200); await pg.wait_for_timeout(300)
        # volume: hovering the sound button opens the slider at once; it sets the level in 1 % steps, saves it, and the wheel nudges it
        start = await pg.evaluate('({slider:document.getElementById("volRange").value,shown:document.getElementById("volNum").textContent})')          # a new visitor starts at 70 %
        await pg.hover('#bSound'); await pg.wait_for_timeout(120)
        opened = await pg.evaluate('document.getElementById("vol").classList.contains("on")')
        await pg.evaluate('''(()=>{const r=document.getElementById("volRange");r.value="37";r.dispatchEvent(new Event("input",{bubbles:true}))})()''')
        v1 = await pg.evaluate('({saved:localStorage.getItem("stairs-volume"),shown:document.getElementById("volNum").textContent,fill:document.getElementById("volRange").style.getPropertyValue("--v")})')
        await pg.mouse.wheel(0, -100); await pg.wait_for_timeout(100)
        v2 = await pg.evaluate('({saved:localStorage.getItem("stairs-volume"),shown:document.getElementById("volNum").textContent})')
        await pg.mouse.move(500, 200); await pg.wait_for_timeout(700)
        closed = await pg.evaluate('!document.getElementById("vol").classList.contains("on")')
        print('volume:', dict(start=start, opened=opened, set=v1, wheel=v2, closedAfterLeaving=closed))
        ok &= bool(start == {'slider': '70', 'shown': '70'} and opened and v1 == {'saved': '0.37', 'shown': '37', 'fill': '37%'} and v2 == {'saved': '0.41', 'shown': '41'} and closed)
        await pg.evaluate('localStorage.setItem("stairs-volume","1")')
        # saving a photo: both kinds are PNGs at about 3 x the screen; the see-through one has clear corners and a solid structure
        from PIL import Image
        shots = {}
        for bg in ('1', '0'):
            await pg.click('#bExport'); await pg.wait_for_timeout(250)
            menu = await pg.evaluate('document.getElementById("exp").classList.contains("on")')
            async with pg.expect_download(timeout=20000) as dl:
                await pg.click(f'#exp button[data-bg="{bg}"]')
            path = await (await dl.value).path()
            im = Image.open(path).convert('RGBA'); w_, h_ = im.size
            box = im.crop((int(w_ * 0.66), int(h_ * 0.94), w_, h_)); px = list(box.getdata()); lit = sum(1 for r_, g_, b_, a_ in px if a_ > 60 and r_ > 170 and g_ > 170 and b_ > 170)    # the copyright line
            shots[bg] = dict(menu=menu, size=im.size, name=(await dl.value).suggested_filename, copyrightPixels=lit, namePixels=sum(1 for r_, g_, b_, a_ in im.crop((0, int(h_ * 0.94), int(w_ * 0.34), h_)).getdata() if a_ > 60 and r_ > 170 and g_ > 170 and b_ > 170), corner=im.getpixel((3, 3))[3], middle=im.getpixel((w_ // 2, int(h_ * 0.55)))[3], minAlpha=im.getchannel('A').getextrema()[0])
            await pg.wait_for_timeout(300)
        back = await pg.evaluate('({capturing:false, canvas:document.getElementById("c").width, css:getComputedStyle(document.getElementById("c")).width, ghostBack:true, floor:true})')
        print('photos:', shots)
        okp = all(v['menu'] and v['size'][0] >= 2400 for v in shots.values())
        okp &= shots['1']['minAlpha'] == 255 and shots['1']['corner'] == 255 and 'transparent' not in shots['1']['name']          # with background: nothing see-through
        okp &= all(v['namePixels'] > 150 for v in shots.values())                                                                        # the work's name is in the bottom left of both
        okp &= all(v['copyrightPixels'] > 150 for v in shots.values())                                                                 # the line is in the bottom right of both
        okp &= shots['0']['corner'] == 0 and shots['0']['middle'] == 255 and 'transparent' in shots['0']['name']                    # see-through: clear corner, solid structure
        # the screen is back to normal afterwards (floor drawn, canvas at the screen size)
        after = await pg.evaluate('(()=>{const c=document.getElementById("c");return {w:c.width,h:c.height,iw:innerWidth,ih:innerHeight,pr:Math.min(devicePixelRatio,2)}})()')
        okp &= after['w'] == round(after['iw'] * after['pr']) and after['h'] == round(after['ih'] * after['pr'])
        print('photo ok:', okp, after); ok &= bool(okp)
        # the artist's statement: the button opens a window with the words, Esc and a click outside close it, and nothing stays locked afterwards
        await pg.click('#bAbout'); await pg.wait_for_timeout(400)
        ab = await pg.evaluate('''(()=>{const a=document.getElementById("about");return {open:a.classList.contains("on"),title:document.getElementById("aboutTitle").textContent,
          text:document.getElementById("aboutBody").textContent,focus:document.activeElement.id,dockInert:document.getElementById("dock").inert,canvasInert:document.getElementById("c").inert}})()''')
        links = await pg.evaluate('''[...document.querySelectorAll("#about .links a")].map(a=>({href:a.href,target:a.target,rel:a.rel,text:a.textContent.trim()}))''')
        await pg.keyboard.press('Tab'); tab1 = await pg.evaluate('document.activeElement.tagName + ":" + (document.activeElement.textContent||"").trim()')
        for _ in range(3): await pg.keyboard.press('Tab')
        tab2 = await pg.evaluate('document.activeElement.id')            # three more links... then around to the close button
        print('links:', links, '| tab:', tab1, tab2)
        ok &= bool(links and all(l['target'] == '_blank' and 'noopener' in l['rel'] and l['href'].startswith('https://') for l in links) and tab1.startswith('A:') and tab2 == 'aboutClose' and len(links) == 3 and [l['text'] for l in links] == ['Instagram', 'Behance', 'Portfolio'])
        await pg.keyboard.press('Escape'); await pg.wait_for_timeout(400)
        ab_closed = await pg.evaluate('({open:document.getElementById("about").classList.contains("on"),dockInert:document.getElementById("dock").inert,canvasInert:document.getElementById("c").inert})')
        await pg.click('#bAbout'); await pg.wait_for_timeout(300); await pg.mouse.click(8, 8); await pg.wait_for_timeout(400)
        ab_click = await pg.evaluate('document.getElementById("about").classList.contains("on")')
        print('statement:', ab['open'], ab['title'], ab['focus'], '| closed by Esc:', not ab_closed['open'], '| closed by click:', not ab_click)
        ok &= bool(ab['open'] and ab['title'] == 'Distortion' and '엘리베이터' in ab['text'] and '연결' in ab['text'] and '이 웹' in ab['text'] and '사진으로 가져갈' in ab['text'] and '돌아설 곳이 없어' in ab['text'] and '해체하고 왜곡(Distortion)함으로써 연결의 기능성을 부여했다' in ab['text'] and '해체하고 왜곡함으로써 연결의 기능성을 부여했듯' in ab['text'] and '뒤틀린' not in ab['text'] and '왜곡되고 해체된 계단의 조각' in ab['text'] and '걸음은 멈추지 않는다' not in ab['text'] and ab['focus'] == 'aboutClose' and ab['dockInert'] and ab['canvasInert']
                   and not ab_closed['open'] and not ab_closed['dockInert'] and not ab_closed['canvasInert'] and not ab_click)
        # Esc skips the opening straight to its end
        pg2 = await b.new_page(viewport={'width': 1000, 'height': 700}); pg2.on('pageerror', lambda e: errs.append(str(e)))
        await pg2.goto(f'http://127.0.0.1:{PORT}/{PAGE}'); await pg2.wait_for_function('__dbg.intro.started', timeout=20000)
        await pg2.wait_for_timeout(700); await pg2.keyboard.press('Escape')
        await pg2.wait_for_function('!__dbg.intro.active', timeout=3000)
        sk = await pg2.evaluate('''(()=>{const d=__dbg;return {mods:d.mods.map(m=>m.t).join(), free:d.controls.enabled && !document.getElementById("dock").inert, home:Math.abs(d.W.rotation.z)<1e-9,
          dist:d.camera.position.distanceTo(d.controls.target), words:d.title.mesh.visible, people:d.walkers.length}})()''')
        print('Esc skip:', sk); ok &= bool(sk['mods'] == 'P' and sk['free'] and sk['home'] and abs(sk['dist'] - 8.5) < 0.2 and not sk['words'] and sk['people'] == 1)
        await pg2.wait_for_timeout(5500)                       # the cancelled timeline must not fire later
        late = await pg2.evaluate('__dbg.mods.map(m=>m.t).join() + "|" + __dbg.intro.active + "|" + __dbg.title.mesh.visible')
        print('after the old timeline would have ended:', late); ok &= late == 'P|false|false'
        await pg2.close()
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
