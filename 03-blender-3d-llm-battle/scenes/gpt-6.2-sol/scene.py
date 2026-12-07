import bpy
import bmesh
import math
import random
from math import sin, cos, pi
from mathutils import Vector, Matrix

# SIENNA COURT — revised presentation model.
# The south and east elevations and the ceiling are intentionally omitted.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
rng = random.Random(72410)

def group(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c

C = group("01 | Section, plaster and oak")
U = 2 * pi

def mesh(name, verts, faces, mat, smooth=False, normals=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    if normals:
        bm = bmesh.new()
        bm.from_mesh(data)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.to_mesh(data)
        bm.free()
    ob = bpy.data.objects.new(name, data)
    C.objects.link(ob)
    if mat:
        data.materials.append(mat)
    if smooth:
        for f in data.polygons:
            f.use_smooth = True
    return ob

def edge(ob, radius, segments=3):
    if radius > 0:
        mod = ob.modifiers.new("Soft edges", "BEVEL")
        mod.width = radius
        mod.segments = segments
        mod.limit_method = "ANGLE"
        mod.harden_normals = True
        wn = ob.modifiers.new("Face-weighted normals", "WEIGHTED_NORMAL")
        wn.keep_sharp = True
    return ob

def box(name, loc, size, mat, radius=0, yaw=0):
    a, b, c = (v / 2 for v in size)
    vs = [(-a,-b,-c),(a,-b,-c),(a,b,-c),(-a,b,-c),
          (-a,-b,c),(a,-b,c),(a,b,c),(-a,b,c)]
    ob = mesh(name, vs, [(3,2,1,0),(4,5,6,7),(0,1,5,4),
                         (1,2,6,5),(2,3,7,6),(3,0,4,7)], mat)
    ob.location = loc
    ob.rotation_euler.z = yaw
    return edge(ob, radius)

def lines(name, paths, mat, r, loop=False, detail=2):
    d = bpy.data.curves.new(name, "CURVE")
    d.dimensions = "3D"
    d.bevel_depth = r
    d.bevel_resolution = detail
    d.use_fill_caps = True
    for path in paths:
        s = d.splines.new("POLY")
        s.points.add(len(path)-1)
        for p, v in zip(s.points, path):
            p.co = (*v, 1)
        s.use_cyclic_u = loop
    ob = bpy.data.objects.new(name, d)
    C.objects.link(ob)
    d.materials.append(mat)
    return ob

def ring(t, r, z):
    return (r*cos(t), r*sin(t), z)

def lathe(name, loc, profile, mat, n=64):
    # Single vertices at the two poles, rather than coincident axis rings.
    verts, faces, rings = [], [], []
    for r,z in profile:
        start = len(verts)
        verts.extend([ring(U*i/n, r, z) for i in range(n)] if r else [(0,0,z)])
        rings.append(list(range(start, len(verts))))
    for a,b in zip(rings,rings[1:]):
        for i in range(n):
            j = (i+1)%n
            if len(a)==1:
                faces.append((a[0],b[j],b[i]))
            elif len(b)==1:
                faces.append((a[i],a[j],b[0]))
            else:
                faces.append((a[i],a[j],b[j],b[i]))
    ob = mesh(name, verts, faces, mat, True, True)
    ob.location = loc
    return ob

def disk(name, x,y,z,r,h,mat):
    d = min(h*.22, r*.12, .008)
    return lathe(name,(x,y,z),[(0,0),(r-d,0),(r,d),(r,h-d),(r-d,h),(0,h)],mat)

def rod(name,a,b,r,mat,top=None,n=20):
    a,b = Vector(a),Vector(b)
    ob = lathe(name,a,[(0,0),(r,0),(top or r,(b-a).length),(0,(b-a).length)],mat,n)
    ob.rotation_euler = (b-a).to_track_quat("Z","Y").to_euler()
    return ob

def foot(name, a, b, r0, r1, mat):
    # Raked sides with horizontal soles; the lowest ring is the actual bearing plane.
    a,b = Vector(a),Vector(b)
    n=24
    vs=[]
    for t,r in ((0,r0*.90),(.026,r0),(.95,r1),(1,r1*.95)):
        p=a.lerp(b,t)
        vs.extend(tuple(p+Vector(ring(U*i/n,r,0))) for i in range(n))
    fs=[tuple(reversed(range(n))),tuple(range(3*n,4*n))]
    for j in range(3):
        for i in range(n):
            k=(i+1)%n
            fs.append((j*n+i,j*n+k,(j+1)*n+k,(j+1)*n+i))
    ob=mesh(name,vs,fs,mat)
    for p in list(ob.data.polygons)[2:]:
        p.use_smooth=True
    return ob

def signpow(x,p):
    return math.copysign(abs(x)**p,x)

def cushion(name, loc, dims, mat, welt=None, rot=(0,0,0), p=.58,q=.52, ripple=.012):
    a,b,c=(s/2 for s in dims)
    n=72
    k=32
    def point(t,u):
        s=cos(u)**p
        crinkle=1+ripple*(.6*sin(8*t+.4)+.4*sin(15*t-1))*cos(u)**8
        return (a*s*signpow(cos(t),q)*crinkle,
                b*s*signpow(sin(t),q)*crinkle,
                c*signpow(sin(u),p))
    vs=[point(U*i/n,-pi/2+pi*j/k) for j in range(1,k) for i in range(n)]
    vs.extend([(0,0,-c),(0,0,c)])
    fs=[]
    for j in range(k-2):
        for i in range(n):
            h=(i+1)%n
            fs.append((j*n+i,j*n+h,(j+1)*n+h,(j+1)*n+i))
    for i in range(n):
        j=(i+1)%n
        fs.extend([(len(vs)-2,j,i),((k-2)*n+i,(k-2)*n+j,len(vs)-1)])
    ob=mesh(name,vs,fs,mat,True)
    ob.location,ob.rotation_euler=loc,rot
    if welt:
        ob2=lines(name+" | corded welt",[[point(U*i/144,0) for i in range(144)]],welt,.0026,True)
        ob2.location,ob2.rotation_euler=loc,rot
    return ob

def pillow(name, loc, w,h,d,mat,welt,lean=-.2,tilt=0,yaw=0):
    rot=(Matrix.Rotation(yaw,4,'Z') @ Matrix.Rotation(tilt,4,'Y') @
         Matrix.Rotation(pi/2+lean,4,'X')).to_euler()
    return cushion(name,loc,(w,h,d),mat,welt,rot,.68,.62,.022)

def sheet(name, nu,nv, fn, mat, thickness):
    vs=[fn(i/nu,j/nv) for j in range(nv+1) for i in range(nu+1)]
    fs=[]
    for j in range(nv):
        for i in range(nu):
            a=j*(nu+1)+i
            fs.append((a,a+1,a+nu+2,a+nu+1))
    ob=mesh(name,vs,fs,mat,True)
    m=ob.modifiers.new("Turned material thickness","SOLIDIFY")
    m.thickness=thickness
    m.offset=0
    return ob

def cat(points, t, closed=False):
    v=[Vector(p) for p in points]
    count=len(v) if closed else len(v)-1
    j=min(int(t*count), count-1)
    u=t*count-j
    def at(i):
        return v[i%len(v)] if closed else v[max(0,min(i,len(v)-1))]
    a,b,c,d=(at(i) for i in (j-1,j,j+1,j+2))
    return .5*(2*b+(-a+c)*u+(2*a-5*b+4*c-d)*u*u+(-a+3*b-3*c+d)*u*u*u)

def mat(name,color,rough=.5,metal=0,**params):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*color,1)
    m.use_nodes=True
    p=m.node_tree.nodes.get("Principled BSDF")
    for k,v in {"Base Color":(*color,1),"Roughness":rough,"Metallic":metal,**params}.items():
        p.inputs[k].default_value=v
    return m

def tactile(m, lo,hi, scale, height, strength=.24, weave=False, varied=False):
    nt=m.node_tree
    n,l=nt.nodes,nt.links
    p=n.get("Principled BSDF")
    tc=n.new("ShaderNodeTexCoord")
    v=n.new("ShaderNodeVectorMath")
    v.operation="MULTIPLY"
    v.inputs[1].default_value=scale
    l.new(tc.outputs["Object"],v.inputs[0])
    tex=n.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value=1
    tex.inputs["Detail"].default_value=3.0
    l.new(v.outputs[0],tex.inputs["Vector"])
    fac=tex.outputs["Fac"]
    if varied:
        info=n.new("ShaderNodeObjectInfo")
        mix=n.new("ShaderNodeMix")
        mix.data_type="FLOAT"
        mix.inputs[0].default_value=.20
        l.new(fac,mix.inputs[2])
        l.new(info.outputs["Random"],mix.inputs[3])
        fac=mix.outputs[0]
    ramp=n.new("ShaderNodeValToRGB")
    for el, pos,col in zip(ramp.color_ramp.elements,(.20,.80),(lo,hi)):
        el.position=pos
        el.color=(*col,1)
    l.new(fac,ramp.inputs[0])
    l.new(ramp.outputs["Color"],p.inputs["Base Color"])
    if weave:
        micro=n.new("ShaderNodeTexNoise")
        micro.inputs["Scale"].default_value=460
        micro.inputs["Detail"].default_value=2
        l.new(tc.outputs["Object"],micro.inputs["Vector"])
        fac=micro.outputs["Fac"]
        for axis in ('X','Y'):
            w=n.new("ShaderNodeTexWave")
            w.bands_direction=axis
            w.inputs["Scale"].default_value=72
            w.inputs["Distortion"].default_value=1.1
            w.inputs["Detail Scale"].default_value=.7
            l.new(tc.outputs["Object"],w.inputs["Vector"])
            mix=n.new("ShaderNodeMath")
            mix.operation="ADD"
            l.new(fac,mix.inputs[0])
            l.new(w.outputs["Color"],mix.inputs[1])
            fac=mix.outputs[0]
    bump=n.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value=strength
    bump.inputs["Distance"].default_value=height
    l.new(fac,bump.inputs["Height"])
    l.new(bump.outputs["Normal"],p.inputs["Normal"])
    return m

def fabric(name,a,b):
    return tactile(mat(name,b,.86,**{"Sheen Weight":.21}),a,b,(15,15,19),.00085,.22,True)

plaster=tactile(mat("Limewash | warm chalk",(.70,.59,.47),.85),
                (.62,.523,.43),(.76,.675,.574),(8,8,8),.003,.15)
trim=mat("Window reveals | chalk paint",(.72,.635,.527),.62)
oak=tactile(mat("Quartered white oak | soap finish",(.47,.30,.15),.46),
             (.29,.163,.083),(.59,.401,.226),(2.9,136,90),.0019,.23,varied=True)
wood=tactile(mat("Smoked oak | horizontal grain",(.23,.112,.052),.42),
              (.103,.043,.020),(.272,.135,.060),(3.3,110,92),.0021)
upright=tactile(mat("Smoked oak | upright grain",(.22,.104,.047),.42),
                 (.098,.040,.019),(.265,.126,.056),(115,81,3),.0021)
stone=tactile(mat("Honed travertine | fine sediment",(.68,.49,.31),.53),
               (.465,.317,.188),(.80,.663,.482),(7,8,75),.0034,.25)
clay=tactile(mat("Unglazed red clay",(.43,.136,.064),.55),
              (.28,.071,.034),(.52,.169,.085),(37,31,43),.0024)
bronze=mat("Oil-rubbed bronze",(.124,.071,.043),.36,.76)
brass=mat("Brushed antique brass",(.46,.253,.086),.29,.73)
dark=mat("Burnished umber",(.064,.043,.033),.70)
porcelain=mat("Cream shino glaze",(.78,.687,.55),.29,**{"Coat Weight":.23})
green=mat("Celadon | pooled glaze",(.108,.203,.145),.25,**{"Coat Weight":.32})
paper=mat("Laid book paper",(.818,.75,.625),.85)
flax=fabric("Sofa | ivory flax bouclé",(.57,.488,.381),(.80,.727,.608))
welt=fabric("Sofa | flax cord",(.40,.309,.219),(.58,.486,.367))
olive=fabric("Reading chair | olive wool",(.098,.142,.068),(.233,.29,.135))
olive_welt=mat("Olive welt",(.084,.117,.054),.85)
rust=fabric("Paprika mohair",(.31,.061,.027),(.59,.183,.089))
rust_welt=mat("Paprika welt",(.26,.062,.027),.85)
blue=fabric("Petrol blue linen",(.044,.102,.13),(.103,.212,.241))
oat=fabric("Unbleached linen",(.505,.402,.289),(.739,.622,.455))
throw_mat=fabric("Tobacco wool throw",(.132,.057,.026),(.365,.171,.069))
rug=fabric("Handwoven oat wool",(.441,.351,.262),(.643,.542,.416))
rug_line=fabric("Rug | walnut warp",(.197,.115,.068),(.343,.216,.123))
rug_accent=fabric("Rug | muted cypress thread",(.124,.157,.106),(.227,.258,.168))
glow=mat("Opal diffuser",(.88,.67,.39),.44,
         **{"Emission Color":(1,.55,.21,1),"Emission Strength":2.2})
shade_mat=mat("Flax lampshade",(.75,.551,.319),.80,
              **{"Emission Color":(1,.49,.20,1),"Emission Strength":.30})
tactile(shade_mat,(.56,.401,.222),(.81,.634,.386),(35,35,45),.0007,.14,True)

# Continuous substrate covers the west wall toe. Staggered joints never leave sliver boards.
shell=[]
shell.append(box("Section | shadow plinth",(-.09,.049,-.202),(7.66,5.82,.118),dark,.026))
shell.append(box("Section | oak fascia",(-.09,.049,-.085),(7.62,5.78,.127),wood,.012))
box("Subfloor | dark expansion joints",(-.095,.045,-.023),(7.45,5.68,.033),dark,.002)
for j in range(29):
    y=-2.795+(j+.5)*5.495/29
    cuts=[-3.63, -3.63+rng.uniform(.43,1.78)]
    while 3.63-cuts[-1]>2.12:
        t=cuts[-1]+rng.uniform(1.33,1.94)
        if 3.63-t<.32:
            break
        cuts.append(t)
    cuts.append(3.63)
    for a,b in zip(cuts,cuts[1:]):
        box("White oak | staggered board",((a+b)/2,y,-.013),
            (b-a-.0019,5.495/29-.0015,.026),oak,.0012)
shell.append(box("North | continuous lime plaster",(0,2.795,1.55),(7.64,.19,3.10),plaster,.009))
for label,y,z,w,h in (
        ("sill wall",-.0475,.2675,5.495,.535),("lintel",-.0475,2.9325,5.495,.335),
        ("south return",-2.3975,1.65,.795,2.23),("north return",2.205,1.65,.99,2.23)):
    shell.append(box("West | "+label,(-3.725,y,z),(.19,w,h),plaster,.006))
# Split the skirting at the cabinet bay for a flush-fitting case.
box("North | painted skirting",(-.8,2.686,.057),(5.66,.027,.114),trim,.006)
box("North | skirting beyond case",(3.53,2.686,.057),(.19,.027,.114),trim,.006)
box("West | painted skirting",(-3.616,-.047,.057),(.027,5.49,.114),trim,.006)

wy0,wy1=-2.0,1.71
wy=(wy0+wy1)/2
box("Window | cantilevered stone stool",(-3.694,wy,.549),(.303,3.78,.052),stone,.009)
for y in (wy0+.025,wy1-.025):
    box("Window | painted jamb liner",(-3.722,y,1.655),(.184,.061,2.17),trim,.004)
box("Window | head liner",(-3.722,wy,2.739),(.184,3.69,.052),trim,.004)
rails=[.590,2.307,2.695]
stiles=[-1.942,-.739,.477,1.652]
for y in stiles:
    box("Window | bronze glazing bar",(-3.725,y,1.65),(.061,.041,2.158),bronze,.004)
for z in rails:
    box("Window | bronze rail",(-3.725,(stiles[0]+stiles[-1])/2,z),
        (.061,stiles[-1]-stiles[0]+.038,.041),bronze,.004)
# Thin, mostly transparent glazing. A subdued transmitted-sky tint prevents the
# section's brown presentation backdrop from reading as a dark mirror in the glass.
glass=mat("Low-iron glass | thin pane",(.80,.89,.92),.19,
          **{"Transmission Weight":.92,"IOR":1.45})
nt=glass.node_tree
n,l=nt.nodes,nt.links
tc=n.new("ShaderNodeTexCoord")
sep=n.new("ShaderNodeSeparateXYZ")
l.new(tc.outputs["Object"],sep.inputs[0])
mp=n.new("ShaderNodeMapRange")
mp.inputs["From Min"].default_value=.58
mp.inputs["From Max"].default_value=2.71
l.new(sep.outputs["Z"],mp.inputs[0])
ramp=n.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].color=(.44,.49,.48,1)
ramp.color_ramp.elements[1].color=(.67,.80,.92,1)
l.new(mp.outputs[0],ramp.inputs[0])
sky=n.new("ShaderNodeEmission")
sky.inputs["Strength"].default_value=.78
l.new(ramp.outputs[0],sky.inputs["Color"])
clear=n.new("ShaderNodeBsdfTransparent")
reflect=n.new("ShaderNodeMixShader")
reflect.inputs[0].default_value=.055
l.new(clear.outputs[0],reflect.inputs[1])
l.new(n.get("Principled BSDF").outputs[0],reflect.inputs[2])
lp=n.new("ShaderNodeLightPath")
mult=n.new("ShaderNodeMath")
mult.operation="MULTIPLY"
mult.inputs[1].default_value=.83
l.new(lp.outputs["Is Camera Ray"],mult.inputs[0])
mix=n.new("ShaderNodeMixShader")
l.new(mult.outputs[0],mix.inputs[0])
l.new(reflect.outputs[0],mix.inputs[1])
l.new(sky.outputs[0],mix.inputs[2])
l.new(mix.outputs[0],n.get("Material Output").inputs["Surface"])
for a,b in zip(stiles,stiles[1:]):
    for c,d in zip(rails,rails[1:]):
        mesh("Window | low-iron pane",
             [(-3.726,a+.014,c+.014),(-3.726,b-.014,c+.014),
              (-3.726,b-.014,d-.014),(-3.726,a+.014,d-.014)],[(0,1,2,3)],glass)

C=group("02 | Tailored window treatment")
rail_x,rail_z=-3.42,2.864
rod("Drapery | brass pole",(rail_x,-2.29,rail_z),(rail_x,2.06,rail_z),.013,brass)
for y in (-2.21,1.99):
    rod("Drapery | wall bracket",(-3.629,y,rail_z),(rail_x,y,rail_z),.010,brass)
    rod("Drapery | wall rosette",(-3.632,y,rail_z),(-3.610,y,rail_z),.029,bronze)
for y in (-2.295,2.065):
    cushion("Drapery | turned finial",(rail_x,y,rail_z),(.042,.059,.042),brass,p=1,q=1,ripple=0)
for y,w,k in ((-2.235,.43,4),(1.35,.64,6)):
    def drape(u,v):
        t=U*(k*u+.035*sin(pi*v)*sin(7*u))
        return (rail_x+(.029+.034*(1-v))*cos(t)+.017*sin(pi*v),
                y+w*u+(.016*sin(pi*v)+.035*(1-v))*(2*u-1),
                .027+2.793*v+.007*cos(t)*(1-v)**5)
    sheet("Drapery | full-drop flax panel",80,36,drape,oat,.0025)
    lines("Drapery | weighted hem",[[drape(i/100,0) for i in range(101)]],oat,.0023)
    for i in range(k+1):
        x,yy,z=drape(i/k,1)
        lines("Drapery | rings",[[(rail_x+.022*cos(U*j/32),yy,rail_z+.022*sin(U*j/32))
                                  for j in range(32)]],brass,.0025,True)
        rod("Drapery | sewn ring hook",(x,yy,z),(rail_x,yy,rail_z-.020),.0026,brass,n=10)

C=group("03 | Textile relief and fitted library")
ax,az=.02,1.932
aw,ah=2.59,1.152
box("Gallery | cleat",(ax,2.683,az+.29),(1.70,.035,.059),wood,.005)
box("Gallery | backed linen panel",(ax,2.648,az),(aw,.058,ah),wood,.009)
box("Gallery | woven ground",(ax,2.609,az),(aw-.069,.023,ah-.069),oat,.004)
for s in (-1,1):
    box("Gallery | oak long frame",(ax,2.598,az+s*(ah/2-.015)),(aw,.048,.030),wood,.005)
    box("Gallery | oak short frame",(ax+s*(aw/2-.015),2.598,az),(.030,.048,ah-.06),upright,.005)
sand=fabric("Relief | ochre dyed flax",(.48,.271,.121),(.69,.466,.237))
ink=fabric("Relief | bay blue",(.026,.070,.079),(.088,.166,.171))
salt=fabric("Relief | salt white",(.658,.547,.401),(.83,.735,.583))

def relief(name, pts, y, m, smooth=True):
    if smooth:
        pts=[cat(pts,i/(len(pts)*10),True) for i in range(len(pts)*10)]
    ob=mesh(name,[(ax+x,y,az+z) for x,z in pts],[tuple(range(len(pts)))],m)
    md=ob.modifiers.new("Bonded textile relief","SOLIDIFY")
    md.thickness=.003
    md.offset=1

relief("Relief | the dune", [(-1.17,-.30),(-.94,-.10),(-.57,-.045),(-.19,.135),
       (.115,.252),(.40,.13),(.74,-.079),(1.15,-.235),(1.11,-.422),(-1.08,-.42)],2.595,sand)
relief("Relief | setting sun",[(.69+.222*cos(U*i/96),.20+.222*sin(U*i/96))
      for i in range(96)],2.590,rust,False)
relief("Relief | tidal inlet",[(-1.17,-.31),(-.831,-.19),(-.47,-.212),(-.12,-.104),
       (.29,-.166),(.59,-.29),(1.15,-.38),(1.07,-.451),(-.98,-.445)],2.585,ink)
relief("Relief | salt ribbon",[(-1.12,-.312),(-.80,-.273),(-.43,-.297),(-.07,-.234),
       (.26,-.264),(.68,-.389),(.22,-.318),(-.11,-.323),(-.48,-.364),(-.86,-.327)],2.579,salt)
stitches=[]
for k in range(3):
    for i in range(36):
        x=-1.09+.040*i
        stitches.append([(ax+x+t*.024,2.580,az+.109+k*.036+.027*sin((x+t*.024)*4.3+k*.3))
                         for t in (0,.5,1)])
lines("Relief | couched metallic thread",stitches,brass,.00125)
picture_z=2.631
box("Picture light | wall plate",(ax,2.679,picture_z),(.137,.044,.073),bronze,.009)
rod("Picture light | arm",(ax,2.662,picture_z),(ax,2.449,picture_z-.018),.012,brass)
box("Picture light | brass hood",(ax,2.444,picture_z-.018),(.86,.056,.034),brass,.014)
box("Picture light | lens",(ax,2.442,picture_z-.037),(.81,.034,.008),glow,.003)

sx=2.77
box("Library | shadow plinth",(sx,2.47,.041),(1.17,.397,.082),dark,.008)
box("Library | full-height back",(sx,2.669,1.435),(1.29,.053,2.71),upright,.008)
for x in (sx-.617,sx+.617):
    box("Library | solid side cheek",(x,2.432,1.445),(.063,.472,2.734),upright,.008)
levels=(.103,.690,1.273,1.858,2.805)
shelf_h=.052
for z in levels:
    box("Library | shelf with nosing",(sx,2.432,z),(1.215,.476,shelf_h),wood,.007)
for j in range(36):
    box("Library | oak reeding",(sx-.557+j*.0318,2.637,1.747),(.020,.030,2.064),upright,.007)
for s in (-1,1):
    x=sx+s*.292
    box("Library | inset door",(x,2.213,.396),(.568,.049,.528),upright,.009)
    box("Library | framed door panel",(x,2.185,.396),(.496,.014,.452),upright,.009)
    hx=x-s*.18
    for z in (.453,.537):
        rod("Library | pull stud",(hx,2.181,z),(hx,2.146,z),.008,brass)
    rod("Library | finger pull",(hx,2.146,.443),(hx,2.146,.547),.009,brass)
for z in levels[2:]:
    box("Library | recessed light channel",(sx,2.253,z-.028),(.99,.031,.009),bronze,.002)
    box("Library | recessed opal strip",(sx,2.253,z-.033),(.969,.017,.004),glow,.001)
box("Library | oak crown",(sx,2.432,2.842),(1.32,.491,.032),wood,.008)

C=group("04 | Wool carpet and seating")
ry=-.285
half_x,half_y=2.77,1.89
pile=.014
box("Carpet | bound wool foundation",(0,ry,pile/2),(2*half_x,2*half_y,pile),rug,.005)
for d,w,m in ((.063,.023,rug_line),(.118,.011,rug_line),(.17,.014,rug_accent)):
    x,y=half_x-d,half_y-d
    lines("Carpet | inlaid border",[[(-x,ry-y,pile),(x,ry-y,pile),(x,ry+y,pile),(-x,ry+y,pile)]],
          m,w/2,True,1).scale.z=1
    # Flatten the round spline in mesh space without lowering its center line.
    ob=list(C.objects)[-1]
    # Replace the raised curve with flat, joined woven inlay pieces.
    cu=ob.data
    bpy.data.objects.remove(ob,do_unlink=True)
    bpy.data.curves.remove(cu)
    z=pile+.00023
    for s in (-1,1):
        box("Carpet | flat side inlay",(s*x,ry,z),(w,2*y+w,.0010),m,.00025)
        box("Carpet | flat end inlay",(0,ry+s*y,z),(2*x-w,w,.0010),m,.00025)
fr=[]
for s in (-1,1):
    for i in range(183):
        x=-half_x+.045+i*(2*half_x-.09)/182
        y=ry+s*(half_y-.01)
        fr.append([(x,y,.0095),(x+rng.uniform(-.004,.004),y+s*.032,.006),
                   (x+rng.uniform(-.011,.011),y+s*rng.uniform(.054,.079),.0022)])
lines("Carpet | hand-tied fringe",fr,oat,.00135,detail=1)

# A lower seat crown and a shorter coffee-table reach. The rear feet bear on
# oak, and the front pair is dimensioned to the carpet instead of cutting into it.
sofax=.02
box("Sofa | recessed smoked oak base",(sofax,1.635,.136),(3.23,.93,.094),wood,.032)
for s in (-1,1):
    for y in (1.235,2.009):
        foot("Sofa | solid oak raked foot",(sofax+s*1.474,y,pile if y<1.6 else 0),
             (sofax+s*1.438,y,.166),.043,.054,upright)
box("Sofa | upholstered deck",(sofax,1.646,.252),(3.47,1.119,.205),flax,.076)
box("Sofa | padded back shell",(sofax,2.097,.531),(3.40,.208,.624),flax,.077)
for s in (-1,1):
    x=sofax+s*1.607
    cushion("Sofa | padded track arm",(x,1.629,.502),(.269,1.128,.455),flax,
            p=.34,q=.42,ripple=.005)
for x in (-.978,.02,1.018):
    cushion("Sofa | feather seat",(x,1.535,.387),(.978,.864,.199),flax,welt,p=.52,q=.43)
    pillow("Sofa | loose back on raked shell",(x,1.962,.677),.979,.557,.221,
           flax,welt,lean=-.205)
pillow("Sofa | paprika scatter",(-1.228,1.748,.694),.447,.438,.164,rust,rust_welt,-.34,-.19,.12)
pillow("Sofa | flax lumbar",(-.784,1.694,.609),.388,.269,.128,oat,welt,-.31,.14,-.16)
pillow("Sofa | petrol linen scatter",(1.274,1.743,.673),.444,.408,.152,blue,olive_welt,-.29,.25,-.19)

# Sample the actual superellipsoid seat crown. The folding cloth transitions
# below the waterfall only after it clears both cushion and upholstered deck.
throw_path=[(1.000,.203),(1.018,.304),(1.066,.403),(1.124,.457),
            (1.214,.487),(1.381,.494),(1.546,.497)]
def draped_throw(u,v):
    y,z=cat(throw_path,v)
    fold=.64*sin(7*pi*u+1.7*v)+.25*sin(15*pi*u-3*v)
    x=.738+.549*u+.066*(v-.5)+.013*sin(5*v+u)
    return (x,y+.025*fold*(1-v)**2,z+(.007+.008*(1-v))*fold)
sheet("Sofa | folded tobacco blanket",45,60,draped_throw,throw_mat,.003)
for u in (.026,.064,.915,.951,.980):
    lines("Blanket | contrast woven stripe",
          [[(x,y-.001,z+.0018) for x,y,z in (draped_throw(u,i/80) for i in range(81))]],oat,.00155)
tassels=[]
for i in range(28):
    x,y,z=draped_throw(i/27,0)
    tassels.append([(x,y,z),(x+.004,y-.007,z-.016),
                    (x+rng.uniform(-.005,.005),y-.004,z-rng.uniform(.027,.044))])
lines("Blanket | twisted knots",tassels,throw_mat,.0017)

cx,cy,ca=-2.104,-.035,1.58
def chair(p):
    x,y,z=p
    return (cx+x*cos(ca)-y*sin(ca),cy+x*sin(ca)+y*cos(ca),z)

box("Reading chair | oak seat frame",chair((0,0,.302)),(.748,.693,.079),wood,.025,ca)
for s in (-1,1):
    foot("Chair | front upright with level sole",chair((s*.374,-.349,pile)),
         chair((s*.327,-.283,.600)),.027,.036,upright)
    foot("Chair | raked rear upright with level sole",chair((s*.372,.372,pile)),
         chair((s*.330,.269,.853)),.026,.032,upright)
    points=[(s*.327,-.291,.594),(s*.352,-.233,.618),(s*.36,-.043,.615),
            (s*.346,.164,.594),(s*.338,.298,.573)]
    lines("Chair | steam-bent oak arm",
          [[chair(cat(points,i/52)) for i in range(53)]],wood,.034,detail=4)
    rod("Chair | side stretcher",chair((s*.353,-.325,.201)),chair((s*.353,.353,.201)),.017,wood)
for z,y in ((.486,.315),(.722,.287)):
    rod("Chair | exposed ladder rail",chair((-.338,y,z)),chair((.338,y,z)),.028,wood)
cushion("Chair | olive seat",chair((0,-.057,.387)),(.690,.690,.153),olive,olive_welt,(0,0,ca))
pillow("Chair | olive back",chair((0,.227,.645)),.685,.454,.171,olive,olive_welt,-.22,yaw=ca)
pillow("Chair | small linen lumbar",chair((.012,.064,.554)),.385,.199,.099,oat,welt,-.29,.10,ca)

px,py=1.78,-1.027
disk("Ottoman | inset oak plinth",px,py,pile,.286,.053,wood)
cushion("Ottoman | saddle-stitched paprika wool",(px,py,.227),(.720,.720,.348),
        rust,rust_welt,p=.43,q=1,ripple=0)
channels=[]
for i in range(24):
    t=U*i/24
    path=[]
    for j in range(49):
        u=-1.27+2.54*j/48
        r=.3606*cos(u)**.43
        path.append((px+r*cos(t),py+r*sin(t),.227+.1746*signpow(sin(u),.43)))
    channels.append(path)
lines("Ottoman | stitched channels",channels,rust_welt,.0015)

C=group("05 | Travertine, turning and collected objects")
# 0.45 m from the nearest sofa edge to the tabletop, with a clear approach
# from the open east elevation. Both table supports are on the wool pile.
tx,ty=.055,.245
n=120
shape=[(1.023*(cos(t)+.069*sin(2*t)-.035*sin(3*t)),
        .478*(sin(t)+.13*cos(2*t)+.075*sin(3*t))) for t in (U*i/n for i in range(n))]
v=[(x,y,z) for z in (0,.078) for x,y in shape]
f=[tuple(reversed(range(n))),tuple(range(n,2*n))]
f.extend([(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)])
top_base=.319
table=edge(mesh("Coffee table | hand-shaped travertine slab",v,f,stone),.025,5)
table.location=(tx,ty,top_base)
for i,x in enumerate((-.50,.55)):
    h=top_base-pile+.006
    box("Coffee table | softened solid pedestal",(tx+x,ty-.041,pile+h/2),
        (.365,.435,h),stone,.096,(-.19,.27)[i])
top=top_base+.078

def pot(name,x,y,z,r,h,m,form="vase"):
    if form=="bowl":
        prof=[(0,0),(.42,0),(.51,.09),(.66,.22),(.84,.49),(.982,.86),(1,1),
              (.943,1),(.915,.82),(.771,.48),(.57,.235),(.37,.157),(0,.15)]
    elif form=="planter":
        prof=[(0,0),(.65,0),(.74,.035),(.81,.096),(.95,.25),(1,.59),
              (.985,.83),(.994,.956),(.981,1),(.904,1),(.885,.944),
              (.899,.75),(.896,.55),(.805,.22),(.61,.11),(0,.11)]
    else:
        prof=[(0,0),(.51,0),(.60,.038),(.78,.11),(.96,.25),(1,.43),
              (.92,.58),(.76,.70),(.51,.795),(.36,.871),(.36,.95),(.408,.985),
              (.397,1),(.309,1),(.289,.956),(.29,.87),(.44,.775),
              (.68,.68),(.835,.56),(.907,.43),(.86,.27),(.60,.13),(0,.105)]
    return lathe(name,(x,y,z),[(a*r,b*h) for a,b in prof],m)

book_olive=mat("Bookcloth | lichen",(.225,.264,.136),.83)
book_ink=mat("Bookcloth | ink",(.043,.092,.116),.82)
book_rus=mat("Bookcloth | burnt ochre",(.39,.135,.050),.82)
def book(name,x,y,z,w,d,h,m,a=0):
    def part(label,xx,yy,zz,size,ma,r):
        return box(name+" | "+label,(x+xx*cos(a)-yy*sin(a),y+xx*sin(a)+yy*cos(a),z+zz),
                   size,ma,r,a)
    part("page block",0,.002,h/2,(w-.010,d-.009,h-.005),paper,.0017)
    for zz in (.0017,h-.0017):
        part("cloth board",0,0,zz,(w,d,.0034),m,.001)
    part("rounded spine",0,-d/2+.001,h/2,(w,.008,h),m,.002)
    for xx in (-.32*w,.27*w,.34*w):
        part("foil stamp",xx,-d/2-.003,h*.52,(.006,.0011,h*.48),brass,.0003)
    return z+h

z=book("Design annual",tx-.476,ty-.060,top,.398,.267,.037,book_olive,-.15)
z=book("Field notes",tx-.459,ty-.050,z,.322,.222,.028,book_rus,.094)
for i,w in enumerate((.114,.071,.042)):
    box("Field notes | cover foil",(tx-.464,ty-.051-.018*i,z+.00045),(w,.004,.001),brass,.0003,.094)
vx,vy=tx+.058,ty+.124
pot("Iron-red bud vase",vx,vy,top,.088,.181,clay)
bx,by=tx+.595,ty-.058
pot("Celadon catchall",bx,by,top,.167,.050,green,"bowl")
for i in range(3):
    r=.019+.002*i
    cushion("Tumbled stone",(bx-.043+i*.043,by+.016*(i%2),top+.0075+.43*r),
            (r*1.9,r*1.38,r*.86),(stone,dark,porcelain)[i],p=.87,q=.9,rot=(0,0,i))
# Tea table is inside the rug edge; the journal and tea fit inside the turned lip.
ox,oy=-2.353,-.963
disk("Tea table | bronze weighted foot",ox,oy,pile,.165,.036,bronze)
rod("Tea table | tapered column",(ox,oy,.044),(ox,oy,.494),.039,bronze,.023)
disk("Tea table | turned oak top",ox,oy,.483,.267,.038,wood)
ot=.521
cup_x,cup_y=ox-.083,oy+.022
pot("Tea table | shallow saucer",cup_x,cup_y,ot,.094,.016,porcelain,"bowl")
cz=ot+.0024
lathe("Tea table | hollow celadon cup",(cup_x,cup_y,cz),
      [(0,0),(.033,0),(.04,.008),(.046,.051),(.051,.081),(.049,.086),
       (.043,.086),(.042,.074),(.035,.019),(0,.016)],green)
disk("Tea | still surface",cup_x,cup_y,cz+.063,.042,.003,dark)
lines("Cup | pulled handle",[[(cup_x+.044+.031*sin(pi*i/36),cup_y,cz+.044+.027*cos(pi*i/36))
                              for i in range(37)]],green,.008)
book("Pocket journal",ox+.102,oy-.053,ot,.108,.151,.019,book_ink,-.21)

low,mid,high=(z+shelf_h/2 for z in levels[1:4])
z=low
for i,(w,d,h,m) in enumerate(((.377,.221,.038,book_olive),(.329,.206,.034,book_ink),
                              (.292,.195,.031,book_rus))):
    z=book("Library | stacked design annual",sx-.31+i*.017,2.422,z,w,d,h,m,(i-1)*.085)
pot("Library | shino serving bowl",sx+.249,2.442,low,.158,.087,porcelain,"bowl")
for i in range(8):
    x=sx-.488+i*.047
    h=rng.uniform(.189,.311)
    y=2.444+rng.uniform(-.015,.021)
    m=(book_ink,book_rus,book_olive,oat)[i%4]
    box("Library | upright book pages",(x,y,mid+h/2),(.034,.167,h-.006),paper,.001)
    for s in (-1,1):
        box("Library | upright cloth boards",(x+s*.0195,y,mid+h/2),(.0037,.177,h),m,.001)
    box("Library | upright spine",(x,y-.088,mid+h/2),(.042,.010,h),m,.002)
    for v in (.24,.72,.78):
        box("Library | spine gilding",(x,y-.0934,mid+h*v),(.024,.0011,.0032),brass,.0003)
pot("Library | green moon jar",sx+.302,2.433,mid,.132,.272,green)
pot("Library | tall red earthenware",sx-.318,2.446,high,.134,.475,clay)
pot("Library | companion bottle",sx-.068,2.444,high,.078,.296,porcelain)
z=book("Library | archival folio",sx+.279,2.423,high,.382,.233,.046,book_ink,-.07)
pot("Library | offering dish",sx+.288,2.419,z,.092,.054,brass,"bowl")

C=group("06 | Olive and eucalyptus")
leaf_mats=[mat("Olive leaf | "+label,c,.46,**{"Subsurface Weight":.055})
           for label,c in (("deep",(.062,.128,.043)),("sage",(.127,.213,.084)),
                           ("young",(.206,.308,.119)),("eucalyptus",(.117,.248,.183)))]
bark=tactile(mat("Olive bark",(.156,.10,.048),.81),
             (.092,.057,.026),(.233,.162,.084),(62,64,12),.0017,.22)
vein=mat("Leaf rib | sage",(.214,.293,.111),.76)

def leaf(name, a, axis, length, width, m, roll):
    a=Vector(a)
    f=Vector(axis).normalized()
    r=f.cross(Vector((0,0,1))).normalized()
    if r.length<.1:
        r=Vector((1,0,0))
    r.rotate(Matrix.Rotation(roll,3,f))
    up=r.cross(f).normalized()
    def surface(u,v):
        span=width*(.009+.991*sin(pi*v)**.82)
        return tuple(a+f*length*v+up*length*(.11*sin(pi*v)-.135*v*v)
                     +r*span*(2*u-1)-up*.29*span*(2*u-1)**2)
    sheet(name,4,9,surface,m,.00048)
    return [tuple(Vector(surface(.5,i/10))+up*.00055) for i in range(11)]

gx,gy=-2.69,1.83
pot("Olive | hand-thrown terracotta planter",gx,gy,0,.302,.469,clay,"planter")
disk("Olive | dark soil",gx,gy,.381,.266,.023,dark)
trunk=[(gx-.038,gy,.393),(gx+.020,gy-.032,.773),(gx-.066,gy+.016,1.104),
       (gx-.028,gy+.048,1.491),(gx+.047,gy+.021,1.962)]
for i in range(4):
    rod("Olive | young trunk",trunk[i],trunk[i+1],.031-i*.0055,bark,.026-i*.0055)
ribs=[]
for i in range(17):
    a=i*2.39996
    t=i/16
    root=cat(trunk,.38+.60*t)
    ext=(.275+.22*sin(pi*(.17+.82*t)))*rng.uniform(.80,1.12)
    end=root+Vector((ext*cos(a),ext*sin(a),.29+rng.uniform(-.026,.19)))
    elbow=root.lerp(end,.52)+Vector((0,0,.057))
    rod("Olive | lateral stem",root,elbow,.009,bark,.005,12)
    rod("Olive | lateral tip",elbow,end,.005,bark,.0018,12)
    for j in range(9):
        v=.09+.9*j/8
        p=root.lerp(elbow,v/.52) if v<=.52 else elbow.lerp(end,(v-.52)/.48)
        th=a+(1 if j%2 else -1)*rng.uniform(.54,1.59)
        ribs.append(leaf("Olive | lanceolate leaf",p,(cos(th),sin(th),rng.uniform(-.37,.63)),
                         rng.uniform(.081,.148),rng.uniform(.011,.021),
                         rng.choice(leaf_mats[:3]),rng.uniform(-.7,.7)))
    for s in (-1,1):
        p=elbow.lerp(end,.43 if s==1 else .68)
        th=a+s*1.13
        e=p+Vector((.172*cos(th),.172*sin(th),.107))
        rod("Olive | fine fork",p,e,.003,bark,.001,10)
        for j in range(4):
            d=th+(-.9 if j%2 else .9)
            ribs.append(leaf("Olive | new growth",p.lerp(e,(j+1)/4),
                        (cos(d),sin(d),.27),.112,.014,rng.choice(leaf_mats[:3]),s*.51))
lines("Olive | midrib detail",ribs,vein,.00045,detail=1)
ribs=[]
for i in range(5):
    a=i*2.4
    p=Vector((vx+.009*cos(a),vy+.009*sin(a),top+.145))
    q=p+Vector((.069*cos(a),.063*sin(a),.166+.039*i))
    rod("Eucalyptus | cut stem",p,q,.0027,bark,.00125,10)
    for j in range(4):
        v=.48+.17*j
        th=a+pi*(j%2)
        ribs.append(leaf("Eucalyptus | silver dollar leaf",p.lerp(q,v),
                         (cos(th),sin(th),.29),.047+.006*j,.023,leaf_mats[3],.32*sin(i+j)))
lines("Eucalyptus | ribs",ribs,vein,.00042,detail=1)

C=group("07 | Practical lighting, daylight and hero")
lx,ly=2.251,1.122
disk("Floor lamp | weighted foot",lx,ly,pile,.183,.038,bronze)
rod("Floor lamp | brass standard",(lx,ly,.049),(lx,ly,1.611),.014,brass)
disk("Floor lamp | socket",lx,ly,1.327,.039,.092,bronze)
lathe("Floor lamp | open flax shade",(lx,ly,1.365),
      [(.235,0),(.238,.010),(.160,.300),(.157,.308),(.150,.308),
       (.149,.299),(.229,.010),(.229,0),(.235,0)],shade_mat,96)
for r,z in ((.235,1.369),(.156,1.670)):
    lines("Floor lamp | bound shade rim",
          [[(lx+r*cos(U*i/112),ly+r*sin(U*i/112),z) for i in range(112)]],oat,.0031,True)
for i in range(3):
    t=i*U/3
    rod("Floor lamp | shade spider",(lx,ly,1.609),
        (lx+.155*cos(t),ly+.155*sin(t),1.662),.0029,bronze)
cushion("Floor lamp | opal bulb",(lx,ly,1.459),(.082,.082,.117),glow,p=.86,q=1,ripple=0)
rod("Floor lamp | top finial",(lx,ly,1.610),(lx,ly,1.645),.019,brass)
# Cable follows the pile to the rug's rear edge, then continues at oak level.
cable=[(lx,ly+.157,pile+.016),(lx+.077,ly+.217,pile+.004),
       (lx+.175,1.492,pile+.004),(lx+.238,1.592,pile+.004),
       (lx+.246,1.660,.004),(lx+.233,1.843,.004),(lx+.211,2.196,.004)]
lines("Floor lamp | braided cord",[[cat(cable,i/90) for i in range(91)]],dark,.0034)

def aim(ob,target):
    ob.rotation_euler=(Vector(target)-ob.location).to_track_quat("-Z","Y").to_euler()

def light(name, kind, loc, color, power, target=None, size=None, width=None):
    d=bpy.data.lights.new(name,kind)
    d.color=color
    d.energy=power
    ob=bpy.data.objects.new(name,d)
    C.objects.link(ob)
    ob.location=loc
    if target is not None:
        aim(ob,target)
    if kind=="AREA":
        d.shape="RECTANGLE" if width else "DISK"
        d.size=size
        if width:
            d.size_y=width
    return ob

sun=light("West | late sun through bronze mullions","SUN",(-7.8,-2.1,4.2),(1,.80,.59),
          2.20,(.9,.18,.43))
sun.data.angle=math.radians(3.5)
light("West | cool diffuse sky","AREA",(-4.04,-.31,1.84),(.77,.87,1),325,(-.15,.32,.70),3.35,2.10)
light("Open elevation | soft bounced daylight","AREA",(1.42,-3.80,4.40),(1,.91,.80),
      258,(0,1.55,.78),4.6)
light("Open elevation | soft rim","AREA",(4.7,.4,4.2),(.78,.86,1),77,(.2,1.24,.78),3.1)
practical=light("Floor lamp | warm pool","POINT",(lx,ly,1.417),(1,.62,.34),18)
practical.data.shadow_soft_size=.09
light("Gallery | warm grazing wash","AREA",(ax,2.422,picture_z-.049),(1,.72,.43),
      10,(ax,2.592,az+.13),.79,.041)
for z,p in zip(levels[2:],(4.4,4.5,5.3)):
    light("Library | integrated warm light","AREA",(sx,2.256,z-.042),(1,.67,.39),
          p,(sx,2.52,z-.38),.95,.035)

world=bpy.data.worlds.new("Sienna Court | warm grey backdrop and cool ambient sky")
scene.world=world
world.use_nodes=True
n,l=world.node_tree.nodes,world.node_tree.links
ambient=n.get("Background")
ambient.inputs["Color"].default_value=(.63,.73,.87,1)
ambient.inputs["Strength"].default_value=.245
back=n.new("ShaderNodeBackground")
back.inputs["Color"].default_value=(.173,.151,.134,1)
back.inputs["Strength"].default_value=.77
lp=n.new("ShaderNodeLightPath")
ms=n.new("ShaderNodeMixShader")
l.new(lp.outputs["Is Camera Ray"],ms.inputs[0])
l.new(ambient.outputs[0],ms.inputs[1])
l.new(back.outputs[0],ms.inputs[2])
l.new(ms.outputs[0],n.get("World Output").inputs["Surface"])

scene.render.engine="CYCLES"
scene.cycles.samples=48
scene.cycles.use_denoising=True
scene.cycles.transparent_max_bounces=12
scene.render.resolution_x=1280
scene.render.resolution_y=720
scene.render.resolution_percentage=100
scene.render.film_transparent=False
scene.view_settings.view_transform="AgX"
scene.view_settings.look="AgX - Medium High Contrast"
scene.view_settings.exposure=.10

cd=bpy.data.cameras.new("Sienna Court | presentation lens")
cam=bpy.data.objects.new("Sienna Court | presentation lens",cd)
C.objects.link(cam)
cam.location=(7.35,-13.50,6.05)
aim(cam,(-.08,.18,1.18))
cd.type="ORTHO"
cd.clip_end=100
scene.camera=cam
# Fit the actual section silhouette, not the diagonal of an imaginary closed
# room. Center both projected extrema; the upper corner and plinth get margins.
bpy.context.view_layer.update()
q=cam.rotation_euler.to_quaternion()
iq=q.inverted()
pts=[iq @ (ob.matrix_world @ Vector(p)-cam.location) for ob in shell for p in ob.bound_box]
xmin,xmax=min(p.x for p in pts),max(p.x for p in pts)
ymin,ymax=min(p.y for p in pts),max(p.y for p in pts)
cam.location += q @ Vector(((xmin+xmax)/2,(ymin+ymax)/2,0))
aspect=scene.render.resolution_x/scene.render.resolution_y
cd.ortho_scale=max((xmax-xmin)/.908,(ymax-ymin)*aspect/.894)

scene["Concept"]="SIENNA COURT | West light in oak, flax, travertine and burnt clay"
scene["Finished floor datum (m)"]=0.0
scene["Section"]="South and east open, no ceiling. Furniture stands on the oak datum or the 14 mm carpet."
bpy.ops.object.select_all(action="DESELECT")
