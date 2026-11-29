"""Export the stair modules from the Blender file into data/modules.json for the web page.

What it writes, per module type (P, C4, S3, S4, C1, Q):
  pos/idx  mesh in a canonical frame: x = width, y = run, z = rise, 1 unit = one cube (48.7 mm)
  cells    the solid end cubes; ports are the full square faces of those cubes (the joining rule)
  path     a line over the treads (used only to seed walkers)
  vox      16-per-unit occupancy bitmap (base64) used for "outer surface only" walking
and the artist's assemblies from 'Collection 2' / 'Collection 3' as module + 4x4 matrix lists.
Base modules live in the collection '기본요소들복사'.
"""
import bpy, sys, mathutils, json, itertools, os
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
# Usage (either):
#   python tools/export_modules.py assets/blend/stairs_ver2.blend data/modules.json      (needs `pip install bpy`)
#   blender -b assets/blend/stairs_ver2.blend --python tools/export_modules.py -- data/modules.json
args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
if len(args) == 2: bpy.ops.wm.open_mainfile(filepath=args[0]); OUT = args[1]
else: OUT = args[0] if args else 'data/modules.json'
U=48.7
base=list(bpy.data.collections['기본요소들복사'].objects)
short={'stair3':'S3','stair4':'S4','Ceramic-21100838-JeongJaeHyun-Stair01':'C1','Ceramic-21100838-JeongJaeHyun-Stair04':'C4','Stair.031':'Q','Plane.001':'P'}
sigmap={(len(o.data.vertices),len(o.data.polygons)):short[o.name] for o in base}
out={'types':{}, 'assemblies':[]}
Cmats={}
def build(verts,polys):
    return BVHTree.FromPolygons(verts,polys)
def inside(bvh,p):
    # parity along +x and +y; require agreement
    res=[]
    for d in (Vector((1,0.013,0.007)),Vector((0.011,1,0.017)),Vector((0.009,0.013,1))):
        n=0; o=p.copy()
        for _ in range(50):
            hit=bvh.ray_cast(o,d)
            if hit[0] is None: break
            n+=1; o=hit[0]+d*1e-3
        res.append(n%2==1)
    return sum(res)>=2
for o in base:
    t=short[o.name]
    me=o.data; me.calc_loop_triangles()
    vs=[v.co.copy() for v in me.vertices]
    mn=Vector([min(v[i] for v in vs) for i in range(3)])
    vs=[v-mn for v in vs]
    dims=[max(v[i] for v in vs) for i in range(3)]
    # canonical axes
    if max(dims)>120:
        run=max(range(3),key=lambda i:dims[i])
        rest=[i for i in range(3) if i!=run]
        rise=max(rest,key=lambda i:dims[i]); wid=[i for i in rest if i!=rise][0]
    else:
        run,rise,wid=1,2,0
    P=Matrix(((0,)*3,)*3)
    P=Matrix.Identity(3)*0
    P[0][wid]=1; P[1][run]=1; P[2][rise]=1
    if P.determinant()<0: P[0][wid]=-1
    C=P.to_4x4()
    vv=[C@v for v in vs]
    m2=Vector([min(v[i] for v in vv) for i in range(3)])
    C=Matrix.Translation(-m2)@C
    vv=[C@v for v in vs]
    tris=[tuple(lt.vertices) for lt in me.loop_triangles]
    bvh=build(vv,tris)
    D=[max(v[i] for v in vv) for i in range(3)]
    def profiles(bvh,vv,D,cx):
        top=[];bot=[]
        ys=[i*D[1]/240 for i in range(1,240)]
        for y in ys:
            h=bvh.ray_cast(Vector((cx,y,D[2]+10)),Vector((0,0,-1)))
            top.append(h[0].z if h[0] else None)
            h=bvh.ray_cast(Vector((cx,y,-10)),Vector((0,0,1)))
            bot.append(h[0].z if h[0] else None)
        return ys,top,bot
    # cells
    def cands(i):
        s={0.0, round(D[i]-U,2)} if D[i]>U+1 else {0.0}
        return sorted(s)
    def filled(c):
        pts=[Vector(c)+Vector((U/2,U/2,U/2))]
        for dx,dy,dz in itertools.product((8,U-8),repeat=3):
            pts.append(Vector(c)+Vector((dx,dy,dz)))
        r=[inside(bvh,p) for p in pts]
        return r[0] and sum(r)>=7
    cells=[c for c in itertools.product(cands(0),cands(1),cands(2)) if filled(c)]
    if max(D)<=120: cells=[(0.0,0.0,0.0)]
    if max(D)>120:
        cx=cells[0][0]+U/2
        ys,top,bot=profiles(bvh,vv,D,cx)
        def flat(pr):
            mid=[h for y,h in zip(ys,pr) if U<y<D[1]-U and h is not None]
            return sum(1 for a,b in zip(mid,mid[1:]) if abs(a-b)<0.3)/max(1,len(mid)-1)
        dt=flat(top); db=flat([D[2]-h if h is not None else None for h in bot])
        if db>dt:
            F=Matrix(((-1,0,0,D[0]),(0,1,0,0),(0,0,-1,D[2]),(0,0,0,1)))
            C=F@C; vv=[C@v for v in vs]; bvh=build(vv,tris)
            cells=[c for c in itertools.product(cands(0),cands(1),cands(2)) if filled(c)]
            cx=cells[0][0]+U/2
    # ports
    ports=[]
    for ci,c in enumerate(cells):
        for ax in range(3):
            for sg in (-1,1):
                n=Vector((0,0,0)); n[ax]=sg
                fc=Vector(c)+Vector((U/2,U/2,U/2))+n*(U/2)
                o1,o2=[a for a in range(3) if a!=ax]
                good=0
                for a,b in itertools.product((-U/2+4,0,U/2-4),repeat=2):
                    p=fc.copy(); p[o1]+=a; p[o2]+=b
                    if inside(bvh,p-n*1.5) and not inside(bvh,p+n*1.5): good+=1
                ok = good>=6
                if ok: ports.append({'c':[round(x/U,4) for x in fc],'n':[int(x) for x in n],'cell':ci})
    # path
    path=[]
    if max(D)>120:
        cx=cells[0][0]+U/2
        ys,top,bot=profiles(bvh,vv,D,cx)
        prev=None
        ys=[U/2]+[y for y in ys if U/2<y<D[1]-U/2]+[D[1]-U/2]
        for y in ys:
            h=bvh.ray_cast(Vector((cx,y,D[2]+10)),Vector((0,0,-1)))
            z=h[0].z if h[0] else 0
            path.append([round(cx/U,4),round(y/U,4),round(z/U,4)])
    else:
        h=bvh.ray_cast(Vector((U/2,U/2,D[2]+10)),Vector((0,0,-1)))
        path=[[0.5,0.5,round(h[0].z/U,4)]]
    Cmats[t]=(C,mn)
    import math, base64
    RES=16; Dd=[max(v[i] for v in vv) for i in range(3)]
    n=[int(math.ceil(Dd[i]/U*RES))+1 for i in range(3)]
    bits=bytearray((n[0]*n[1]*n[2]+7)//8)
    k=0
    for z in range(n[2]):
        for y in range(n[1]):
            for x in range(n[0]):
                p=Vector(((x+0.5)/RES*U,(y+0.5)/RES*U,(z+0.5)/RES*U))
                if inside(bvh,p): bits[k>>3]|=1<<(k&7)
                k+=1
    vox={'n':n,'r':RES,'b':base64.b64encode(bytes(bits)).decode()}
    out['types'][t]={'pos':[round(x/U,4) for v in vv for x in v],'idx':[i for tr in tris for i in tr],
        'dims':[round(x/U,4) for x in [max(v[i] for v in vv) for i in range(3)]],
        'cells':[[round(x/U,4) for x in c] for c in cells],'ports':ports,'path':path,'vox':vox}
    print(t,'dims',out['types'][t]['dims'],'cells',out['types'][t]['cells'],'ports',len(ports),'path',path[0],path[-1],len(path))
# assemblies
for cn in ['Collection 2','Collection 3']:
    objs=[]
    for o in bpy.data.collections[cn].objects:
        t=sigmap[(len(o.data.vertices),len(o.data.polygons))]
        C,mn0=Cmats[t]
        vs=[v.co for v in o.data.vertices]
        mn=Vector([min(v[i] for v in vs) for i in range(3)])
        Mw=o.matrix_world@Matrix.Translation(mn)@C.inverted()
        ws=[o.matrix_world@v for v in vs]
        objs.append({'t':t,'m':[round(Mw[r][c]/(U if (c==3 and r<3) else 1),4) for c in range(4) for r in range(4)],
            'mn':[min(v[i] for v in ws) for i in range(3)],'mx':[max(v[i] for v in ws) for i in range(3)]})
    # cluster
    par=list(range(len(objs)))
    def f(i):
        while par[i]!=i: par[i]=par[par[i]]; i=par[i]
        return i
    for i,j in itertools.combinations(range(len(objs)),2):
        a,b=objs[i],objs[j]
        if all(min(a['mx'][k],b['mx'][k])-max(a['mn'][k],b['mn'][k])>-2 for k in range(3)): par[f(i)]=f(j)
    groups={}
    for i,o in enumerate(objs): groups.setdefault(f(i),[]).append(o)
    for g in groups.values():
        if len(g)<8: continue
        out['assemblies'].append([{'t':o['t'],'m':o['m']} for o in g])
print('assemblies',[len(a) for a in out['assemblies']])
json.dump(out,open(OUT,'w'),separators=(',',':'))
print('wrote', OUT)
