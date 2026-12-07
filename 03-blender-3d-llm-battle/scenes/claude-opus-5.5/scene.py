# Japandi Golden-Hour Living Room — procedural build for Blender 4.5 LTS (revision 2)
import bpy, bmesh, math, random
from mathutils import Vector, Euler, Matrix

rng = random.Random(1234)
scene = bpy.context.scene

# ------------------------------------------------------------------ clear
for ob in list(bpy.data.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
for coll in (bpy.data.meshes, bpy.data.lights, bpy.data.cameras, bpy.data.materials, bpy.data.curves):
    for blk in list(coll):
        try:
            coll.remove(blk)
        except Exception:
            pass

def link(ob):
    scene.collection.objects.link(ob)

# ------------------------------------------------------------------ material helpers
def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes.get('Principled BSDF')
    if b is None:
        b = nt.nodes.new('ShaderNodeBsdfPrincipled')
        out = nt.nodes.get('Material Output') or nt.nodes.new('ShaderNodeOutputMaterial')
        nt.links.new(b.outputs[0], out.inputs['Surface'])
    return m, nt, b

def sv(node, key, val):
    if key in node.inputs:
        try:
            node.inputs[key].default_value = val
        except Exception:
            pass

def rgba(c):
    return (c[0], c[1], c[2], 1.0)

def coords(nt, scale=(1, 1, 1), loc=(0, 0, 0), kind='Object'):
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = scale
    mp.inputs['Location'].default_value = loc
    nt.links.new(tc.outputs[kind], mp.inputs['Vector'])
    return mp.outputs['Vector']

def ramp(nt, stops, interp='LINEAR'):
    r = nt.nodes.new('ShaderNodeValToRGB')
    cr = r.color_ramp
    cr.interpolation = interp
    els = cr.elements
    els[0].position = stops[0][0]
    els[0].color = rgba(stops[0][1])
    els[1].position = stops[-1][0]
    els[1].color = rgba(stops[-1][1])
    for pos, col in stops[1:-1]:
        e = els.new(pos)
        e.color = rgba(col)
    return r

def mix_rgb(nt, blend='MIX', fac=1.0):
    n = nt.nodes.new('ShaderNodeMix')
    n.data_type = 'RGBA'
    n.blend_type = blend
    n.inputs[0].default_value = fac
    a = [s for s in n.inputs if s.name == 'A' and s.type == 'RGBA'][0]
    b = [s for s in n.inputs if s.name == 'B' and s.type == 'RGBA'][0]
    out = [s for s in n.outputs if s.type == 'RGBA'][0]
    return n, a, b, out

def add_bump(nt, height_socket, strength, distance=0.02, normal_in=None, invert=False):
    bp = nt.nodes.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = strength
    bp.inputs['Distance'].default_value = distance
    bp.invert = invert
    nt.links.new(height_socket, bp.inputs['Height'])
    if normal_in is not None:
        nt.links.new(normal_in, bp.inputs['Normal'])
    return bp.outputs['Normal']

def basic(name, color, rough=0.5, metal=0.0, extra=None):
    m, nt, b = new_mat(name)
    sv(b, 'Base Color', rgba(color))
    sv(b, 'Roughness', rough)
    sv(b, 'Metallic', metal)
    if extra:
        for k, v in extra.items():
            sv(b, k, v)
    return m

def wood(name, light, dark, rough=0.42, axis='X', coat=0.0):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    rs = 38.0
    sc = {'X': (2.0, rs, rs), 'Y': (rs, 2.0, rs), 'Z': (rs, rs, 2.0)}[axis]
    v = coords(nt, sc, (rng.uniform(-3, 3), rng.uniform(-3, 3), rng.uniform(-3, 3)))
    wv = N.new('ShaderNodeTexWave')
    wv.wave_type = 'RINGS'
    wv.rings_direction = 'SPHERICAL'
    wv.inputs['Scale'].default_value = 1.0
    wv.inputs['Distortion'].default_value = 6.0
    wv.inputs['Detail'].default_value = 3.0
    wv.inputs['Detail Scale'].default_value = 1.2
    L.new(v, wv.inputs['Vector'])
    mid = tuple((light[i] * 0.7 + dark[i] * 0.3) for i in range(3))
    r = ramp(nt, [(0.0, light), (0.6, mid), (1.0, dark)])
    L.new(wv.outputs['Fac'], r.inputs['Fac'])
    v2 = coords(nt, (1, 1, 1))
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 5.0
    nz.inputs['Detail'].default_value = 6.0
    L.new(v2, nz.inputs['Vector'])
    r2 = ramp(nt, [(0.3, (0.82, 0.82, 0.82)), (0.7, (1.0, 1.0, 1.0))])
    L.new(nz.outputs['Fac'], r2.inputs['Fac'])
    mx, a, bb, out = mix_rgb(nt, 'MULTIPLY', 1.0)
    L.new(r.outputs['Color'], a)
    L.new(r2.outputs['Color'], bb)
    L.new(out, b.inputs['Base Color'])
    sv(b, 'Roughness', rough)
    sv(b, 'Coat Weight', coat)
    nrm = add_bump(nt, wv.outputs['Fac'], 0.05, 0.01)
    L.new(nrm, b.inputs['Normal'])
    return m

def floor_mat():
    m, nt, b = new_mat('Oak_Floor_Planks')
    N, L = nt.nodes, nt.links
    v = coords(nt, (1, 1, 1))
    br = N.new('ShaderNodeTexBrick')
    br.offset = 0.37
    br.offset_frequency = 1
    br.squash = 1.0
    br.squash_frequency = 1
    br.inputs['Scale'].default_value = 1.0
    br.inputs['Mortar Size'].default_value = 0.0018
    br.inputs['Mortar Smooth'].default_value = 0.5
    br.inputs['Bias'].default_value = 0.0
    br.inputs['Brick Width'].default_value = 1.2
    br.inputs['Row Height'].default_value = 0.18
    br.inputs['Color1'].default_value = rgba((0.52, 0.35, 0.21))
    br.inputs['Color2'].default_value = rgba((0.62, 0.44, 0.28))
    br.inputs['Mortar'].default_value = rgba((0.36, 0.24, 0.15))
    L.new(v, br.inputs['Vector'])
    vg = coords(nt, (1.6, 42.0, 42.0), (0.3, 1.7, 0.0))
    wv = N.new('ShaderNodeTexWave')
    wv.wave_type = 'RINGS'
    wv.rings_direction = 'SPHERICAL'
    wv.inputs['Distortion'].default_value = 7.0
    wv.inputs['Detail'].default_value = 3.0
    L.new(vg, wv.inputs['Vector'])
    rg = ramp(nt, [(0.0, (1.0, 1.0, 1.0)), (0.65, (0.88, 0.88, 0.88)), (1.0, (0.66, 0.64, 0.62))])
    L.new(wv.outputs['Fac'], rg.inputs['Fac'])
    mx, a, bb, out = mix_rgb(nt, 'MULTIPLY', 1.0)
    L.new(br.outputs['Color'], a)
    L.new(rg.outputs['Color'], bb)
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 1.5
    nz.inputs['Detail'].default_value = 5.0
    L.new(v, nz.inputs['Vector'])
    rn = ramp(nt, [(0.3, (0.86, 0.86, 0.86)), (0.7, (1.0, 1.0, 1.0))])
    L.new(nz.outputs['Fac'], rn.inputs['Fac'])
    mx2, a2, b2, out2 = mix_rgb(nt, 'MULTIPLY', 1.0)
    L.new(out, a2)
    L.new(rn.outputs['Color'], b2)
    L.new(out2, b.inputs['Base Color'])
    sv(b, 'Roughness', 0.42)
    sv(b, 'Coat Weight', 0.08)
    n1 = add_bump(nt, br.outputs['Fac'], 0.12, 0.004, invert=True)
    n2 = add_bump(nt, wv.outputs['Fac'], 0.04, 0.01, normal_in=n1)
    L.new(n2, b.inputs['Normal'])
    return m

def plaster(name, color, var=0.07):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    v = coords(nt)
    n1 = N.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = 4.0
    n1.inputs['Detail'].default_value = 12.0
    n1.inputs['Roughness'].default_value = 0.6
    L.new(v, n1.inputs['Vector'])
    dark = tuple(c * (1 - var) for c in color)
    r = ramp(nt, [(0.3, dark), (0.7, color)])
    L.new(n1.outputs['Fac'], r.inputs['Fac'])
    L.new(r.outputs['Color'], b.inputs['Base Color'])
    n2 = N.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 60.0
    n2.inputs['Detail'].default_value = 6.0
    L.new(v, n2.inputs['Vector'])
    nrm = add_bump(nt, n2.outputs['Fac'], 0.06, 0.01)
    L.new(nrm, b.inputs['Normal'])
    sv(b, 'Roughness', 0.92)
    return m

def fabric(name, color, rough=0.92, sheen=0.5, fine=300.0, bump=0.18, var=0.08):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    v = coords(nt)
    n1 = N.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = 10.0
    n1.inputs['Detail'].default_value = 4.0
    L.new(v, n1.inputs['Vector'])
    dark = tuple(c * (1 - var) for c in color)
    lite = tuple(min(1.0, c * (1 + var * 0.5)) for c in color)
    r = ramp(nt, [(0.3, dark), (0.7, lite)])
    L.new(n1.outputs['Fac'], r.inputs['Fac'])
    L.new(r.outputs['Color'], b.inputs['Base Color'])
    n2 = N.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = fine
    n2.inputs['Detail'].default_value = 3.0
    L.new(v, n2.inputs['Vector'])
    wv = N.new('ShaderNodeTexWave')
    wv.wave_type = 'BANDS'
    wv.bands_direction = 'DIAGONAL'
    wv.inputs['Scale'].default_value = fine * 0.6
    wv.inputs['Distortion'].default_value = 1.5
    L.new(v, wv.inputs['Vector'])
    nb1 = add_bump(nt, n2.outputs['Fac'], bump, 0.005)
    nb2 = add_bump(nt, wv.outputs['Fac'], bump * 0.5, 0.003, normal_in=nb1)
    L.new(nb2, b.inputs['Normal'])
    sv(b, 'Roughness', rough)
    sv(b, 'Sheen Weight', sheen)
    sv(b, 'Sheen Roughness', 0.5)
    return m

def leather(name, color):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    v = coords(nt)
    n1 = N.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = 6.0
    n1.inputs['Detail'].default_value = 6.0
    L.new(v, n1.inputs['Vector'])
    r = ramp(nt, [(0.3, tuple(c * 0.72 for c in color)), (0.7, color)])
    L.new(n1.outputs['Fac'], r.inputs['Fac'])
    L.new(r.outputs['Color'], b.inputs['Base Color'])
    vo = N.new('ShaderNodeTexVoronoi')
    vo.inputs['Scale'].default_value = 220.0
    L.new(v, vo.inputs['Vector'])
    nrm = add_bump(nt, vo.outputs['Distance'], 0.12, 0.003)
    L.new(nrm, b.inputs['Normal'])
    sv(b, 'Roughness', 0.42)
    sv(b, 'Coat Weight', 0.15)
    sv(b, 'Coat Roughness', 0.35)
    return m

def ceramic(name, color, rough=0.35, speck=True, coat=0.3):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    v = coords(nt)
    if speck:
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 90.0
        nz.inputs['Detail'].default_value = 2.0
        L.new(v, nz.inputs['Vector'])
        r = ramp(nt, [(0.0, color), (0.68, color), (0.72, tuple(c * 0.55 for c in color))], 'CONSTANT')
        L.new(nz.outputs['Fac'], r.inputs['Fac'])
        L.new(r.outputs['Color'], b.inputs['Base Color'])
        nrm = add_bump(nt, nz.outputs['Fac'], 0.03, 0.005)
        L.new(nrm, b.inputs['Normal'])
    else:
        sv(b, 'Base Color', rgba(color))
    sv(b, 'Roughness', rough)
    sv(b, 'Coat Weight', coat)
    return m

def rug_mat():
    m, nt, b = new_mat('Wool_Rug')
    N, L = nt.nodes, nt.links
    v = coords(nt)
    wv = N.new('ShaderNodeTexWave')
    wv.wave_type = 'BANDS'
    wv.bands_direction = 'X'
    wv.inputs['Scale'].default_value = 1.1
    wv.inputs['Distortion'].default_value = 2.5
    wv.inputs['Detail'].default_value = 2.0
    L.new(v, wv.inputs['Vector'])
    cream = (0.74, 0.68, 0.58)
    sand = (0.56, 0.46, 0.34)
    char = (0.16, 0.14, 0.13)
    r = ramp(nt, [(0.0, cream), (0.62, sand), (0.78, cream), (0.93, char), (0.96, cream)], 'CONSTANT')
    L.new(wv.outputs['Fac'], r.inputs['Fac'])
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 25.0
    nz.inputs['Detail'].default_value = 5.0
    L.new(v, nz.inputs['Vector'])
    rn = ramp(nt, [(0.3, (0.84, 0.84, 0.84)), (0.7, (1, 1, 1))])
    L.new(nz.outputs['Fac'], rn.inputs['Fac'])
    mx, a, bb, out = mix_rgb(nt, 'MULTIPLY', 1.0)
    L.new(r.outputs['Color'], a)
    L.new(rn.outputs['Color'], bb)
    L.new(out, b.inputs['Base Color'])
    n2 = N.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 400.0
    L.new(v, n2.inputs['Vector'])
    nrm = add_bump(nt, n2.outputs['Fac'], 0.35, 0.004)
    L.new(nrm, b.inputs['Normal'])
    sv(b, 'Roughness', 1.0)
    sv(b, 'Sheen Weight', 0.6)
    return m

def art_mat(name, offset, palette):
    m, nt, b = new_mat(name)
    N, L = nt.nodes, nt.links
    v = coords(nt, (1, 1, 1), offset)
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 1.6
    nz.inputs['Detail'].default_value = 2.0
    nz.inputs['Distortion'].default_value = 1.2
    L.new(v, nz.inputs['Vector'])
    r = ramp(nt, palette, 'CONSTANT')
    L.new(nz.outputs['Fac'], r.inputs['Fac'])
    L.new(r.outputs['Color'], b.inputs['Base Color'])
    n2 = N.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 150.0
    L.new(v, n2.inputs['Vector'])
    nrm = add_bump(nt, n2.outputs['Fac'], 0.15, 0.003)
    L.new(nrm, b.inputs['Normal'])
    sv(b, 'Roughness', 0.85)
    return m

def glass_mat():
    m, nt, b = new_mat('Window_Glass')
    sv(b, 'Base Color', (0.92, 0.96, 0.98, 1))
    sv(b, 'Roughness', 0.02)
    sv(b, 'IOR', 1.45)
    sv(b, 'Alpha', 0.1)
    try:
        m.surface_render_method = 'BLENDED'
    except Exception:
        pass
    try:
        m.blend_method = 'BLEND'
    except Exception:
        pass
    return m

def emissive(name, color, emit_col, strength, rough=0.85):
    return basic(name, color, rough, 0.0, {'Emission Color': rgba(emit_col), 'Emission Strength': strength})

# ------------------------------------------------------------------ geometry helpers
def finish(name, bm, mat, parent):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    link(ob)
    if mat:
        me.materials.append(mat)
    if parent:
        ob.parent = parent
    return ob

def set_smooth(ob):
    for p in ob.data.polygons:
        p.use_smooth = True

def box(name, size, loc, mat, bevel=0.0, seg=2, rot=(0, 0, 0), parent=None, soft=0):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    ob = finish(name, bm, mat, parent)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel > 0:
        md = ob.modifiers.new('Bevel', 'BEVEL')
        md.width = bevel
        md.segments = seg
        md.limit_method = 'ANGLE'
        if soft == 0:
            md.harden_normals = True
        set_smooth(ob)
    if soft > 0:
        s = ob.modifiers.new('Soft', 'SUBSURF')
        s.levels = soft
        s.render_levels = soft
        set_smooth(ob)
    return ob

def cyl(name, r, h, loc, mat, r2=None, seg=40, rot=(0, 0, 0), parent=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg,
                          radius1=r, radius2=(r if r2 is None else r2), depth=h)
    for v in bm.verts:
        v.co.z += h / 2.0
    bm.normal_update()
    for f in bm.faces:
        f.smooth = abs(f.normal.z) < 0.7
    ob = finish(name, bm, mat, parent)
    ob.location = loc
    ob.rotation_euler = rot
    if bevel > 0:
        md = ob.modifiers.new('Bevel', 'BEVEL')
        md.width = bevel
        md.segments = 3
        md.limit_method = 'ANGLE'
        md.harden_normals = True
    return ob

def sphere(name, r, loc, mat, scale=(1, 1, 1), seg=24, rot=(0, 0, 0), parent=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(8, seg // 2), radius=r)
    for v in bm.verts:
        v.co.x *= scale[0]
        v.co.y *= scale[1]
        v.co.z *= scale[2]
    ob = finish(name, bm, mat, parent)
    set_smooth(ob)
    ob.location = loc
    ob.rotation_euler = rot
    return ob

def lathe(name, prof, loc, mat, seg=48, parent=None, solidify=0.0):
    bm = bmesh.new()
    rings = []
    for (r, z) in prof:
        if r < 1e-5:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * j / seg),
                                        r * math.sin(2 * math.pi * j / seg), z)) for j in range(seg)])
    for a, b in zip(rings[:-1], rings[1:]):
        if len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1:
            for j in range(seg):
                bm.faces.new((a[0], b[j], b[(j + 1) % seg]))
        elif len(b) == 1:
            for j in range(seg):
                bm.faces.new((a[j], a[(j + 1) % seg], b[0]))
        else:
            for j in range(seg):
                bm.faces.new((a[j], a[(j + 1) % seg], b[(j + 1) % seg], b[j]))
    for f in bm.faces:
        f.smooth = True
    ob = finish(name, bm, mat, parent)
    ob.location = loc
    if solidify > 0:
        md = ob.modifiers.new('Solid', 'SOLIDIFY')
        md.thickness = solidify
        md.offset = 0.0
    return ob

def group(name, loc=(0, 0, 0), rz=0.0):
    e = bpy.data.objects.new(name, None)
    link(e)
    e.empty_display_size = 0.25
    e.location = loc
    e.rotation_euler = (0, 0, rz)
    return e

def leaf(name, base, L, w, yaw, pitch, mat, parent=None, roll=0.0):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=1.0)
    for v in bm.verts:
        x, y, z = v.co.x, v.co.y, v.co.z
        nx = x * w
        ny = (y + 1.0) * 0.5 * L
        t = ny / L
        nz = z * 0.004 + 0.35 * abs(nx) - 0.22 * L * t * t
        v.co = Vector((nx, ny, nz))
    ob = finish(name, bm, mat, parent)
    set_smooth(ob)
    ob.location = base
    ob.rotation_euler = (pitch, roll, yaw)
    return ob

def curtain(name, y0, y1, xb, z0, z1, mat, folds=6, amp=0.033):
    bm = bmesh.new()
    nu, nv = 84, 16
    rows = []
    for j in range(nv + 1):
        t = j / nv
        z = z0 + (z1 - z0) * t
        row = []
        for i in range(nu + 1):
            u = i / nu
            y = y0 + (y1 - y0) * u
            a = amp * (1.0 + 0.35 * (1.0 - t))
            x = xb + a * math.sin(u * folds * 2 * math.pi + 0.6 * math.sin(t * 3.0))
            row.append(bm.verts.new((x, y, z)))
        rows.append(row)
    for j in range(nv):
        for i in range(nu):
            bm.faces.new((rows[j][i], rows[j][i + 1], rows[j + 1][i + 1], rows[j + 1][i]))
    ob = finish(name, bm, mat, None)
    set_smooth(ob)
    md = ob.modifiers.new('Solid', 'SOLIDIFY')
    md.thickness = 0.004
    md.offset = 0.0
    return ob

# ------------------------------------------------------------------ materials
M = {}
M['floor'] = floor_mat()
M['plaster'] = plaster('Plaster_WarmWhite', (0.80, 0.76, 0.70))
M['plaster_back'] = plaster('Limewash_Greige', (0.64, 0.56, 0.47), 0.09)
for ax in ('X', 'Y', 'Z'):
    M['oak_' + ax] = wood('Oak_' + ax, (0.74, 0.56, 0.38), (0.46, 0.31, 0.19), 0.42, ax, 0.1)
    M['walnut_' + ax] = wood('Walnut_' + ax, (0.42, 0.27, 0.16), (0.17, 0.10, 0.06), 0.38, ax, 0.15)
M['trim'] = basic('Trim_Paint', (0.82, 0.80, 0.76), 0.45)
M['black'] = basic('Black_Metal', (0.025, 0.024, 0.023), 0.38, 1.0)
M['brass'] = basic('Brushed_Brass', (0.80, 0.60, 0.32), 0.28, 1.0)
M['glass'] = glass_mat()
M['sofa'] = fabric('Boucle_Oatmeal', (0.70, 0.64, 0.54), 0.95, 0.6, 350.0, 0.25)
M['pillow_terra'] = fabric('Linen_Terracotta', (0.58, 0.28, 0.16), 0.9, 0.4, 260.0)
M['pillow_sage'] = fabric('Linen_Sage', (0.40, 0.46, 0.33), 0.9, 0.4, 260.0)
M['pillow_cream'] = fabric('Linen_Cream', (0.82, 0.78, 0.70), 0.9, 0.4, 260.0)
M['blanket'] = fabric('Knit_Charcoal', (0.22, 0.20, 0.18), 0.95, 0.5, 120.0, 0.35)
M['knit'] = fabric('Knit_Ivory', (0.78, 0.73, 0.64), 0.95, 0.5, 110.0, 0.35)
M['leather'] = leather('Cognac_Leather', (0.46, 0.22, 0.10))
M['rug'] = rug_mat()
M['cer_white'] = ceramic('Stoneware_White', (0.84, 0.81, 0.75), 0.4)
M['cer_dark'] = ceramic('Stoneware_Charcoal', (0.13, 0.12, 0.11), 0.55, True, 0.1)
M['cer_terra'] = ceramic('Terracotta_Pot', (0.62, 0.36, 0.24), 0.7, True, 0.0)
M['cer_sand'] = ceramic('Stoneware_Sand', (0.72, 0.60, 0.46), 0.5)
M['shade'] = emissive('Linen_Shade_Glow', (0.92, 0.86, 0.74), (1.0, 0.72, 0.42), 2.5)
M['leaf'] = basic('Leaf_Green', (0.10, 0.22, 0.07), 0.45, 0.0, {'Subsurface Weight': 0.08, 'Coat Weight': 0.2})
M['leaf2'] = basic('Leaf_Green_Light', (0.17, 0.32, 0.10), 0.5, 0.0, {'Subsurface Weight': 0.08})
M['stem'] = basic('Stem_Brown', (0.25, 0.17, 0.10), 0.7)
M['soil'] = fabric('Soil', (0.10, 0.07, 0.05), 1.0, 0.0, 200.0, 0.5)
M['branch'] = basic('Dry_Branch', (0.28, 0.20, 0.13), 0.8)
M['bud'] = basic('Dry_Bud', (0.70, 0.62, 0.48), 0.8)
M['paper'] = basic('Mat_Paper', (0.86, 0.84, 0.79), 0.9)
M['art1'] = art_mat('Art_Abstract_Earth', (0.3, 0.0, 0.2),
                    [(0.0, (0.55, 0.28, 0.17)), (0.40, (0.78, 0.68, 0.52)), (0.52, (0.88, 0.84, 0.76)),
                     (0.62, (0.42, 0.45, 0.33)), (0.74, (0.15, 0.13, 0.12))])
M['art2'] = art_mat('Art_Abstract_Sage', (4.1, 0.0, 2.3),
                    [(0.0, (0.86, 0.82, 0.74)), (0.45, (0.47, 0.52, 0.40)), (0.6, (0.86, 0.82, 0.74)),
                     (0.72, (0.70, 0.52, 0.36))])
M['curtain'] = basic('Sheer_Linen', (0.90, 0.87, 0.81), 0.9, 0.0, {'Alpha': 0.85, 'Sheen Weight': 0.4})
try:
    M['curtain'].surface_render_method = 'DITHERED'
except Exception:
    pass
M['wax'] = basic('Candle_Wax', (0.92, 0.88, 0.80), 0.5, 0.0, {'Subsurface Weight': 0.3})
M['flame'] = emissive('Candle_Flame', (1.0, 0.7, 0.3), (1.0, 0.62, 0.25), 25.0)
M['ground'] = basic('Exterior_Grass', (0.22, 0.27, 0.14), 1.0)
M['tree'] = basic('Exterior_Foliage', (0.12, 0.19, 0.08), 0.9)
M['rattan'] = fabric('Woven_Rattan', (0.62, 0.46, 0.28), 0.8, 0.0, 60.0, 0.6, 0.15)
BOOK_COLS = [(0.80, 0.75, 0.64), (0.55, 0.27, 0.16), (0.40, 0.44, 0.32), (0.20, 0.24, 0.30),
             (0.70, 0.53, 0.25), (0.14, 0.13, 0.12), (0.62, 0.55, 0.45), (0.50, 0.35, 0.30)]
BOOK_MATS = [basic('Book_%d' % i, c, rng.uniform(0.55, 0.8)) for i, c in enumerate(BOOK_COLS)]

# ------------------------------------------------------------------ architecture
RX, RY, H, T = 3.2, 2.5, 3.0, 0.15
WY0, WY1, WZ0, WZ1 = -0.6, 1.6, 0.51, 2.4
SILL_Z = 0.47
FRONT_EXT = 1.0

# floor slab extended toward the camera so no exterior plane shows in frame
fy0, fy1 = -RY - FRONT_EXT, RY + T
box('Floor_Slab', (2 * RX + 2 * T, fy1 - fy0, 0.12), (0, (fy0 + fy1) / 2, -0.06), M['floor'], bevel=0.004)
box('Wall_Back', (2 * RX + 2 * T, T, H), (0, RY + T / 2, H / 2), M['plaster_back'])
box('Wall_Right', (T, 2 * RY, H), (RX + T / 2, 0, H / 2), M['plaster'])
xl = -RX - T / 2
box('Wall_Left_Front', (T, WY0 + RY, H), (xl, (-RY + WY0) / 2, H / 2), M['plaster'])
box('Wall_Left_Back', (T, RY - WY1, H), (xl, (RY + WY1) / 2, H / 2), M['plaster'])
box('Wall_Left_Below', (T, WY1 - WY0, SILL_Z), (xl, (WY0 + WY1) / 2, SILL_Z / 2), M['plaster'])
box('Wall_Left_Above', (T, WY1 - WY0, H - WZ1), (xl, (WY0 + WY1) / 2, (H + WZ1) / 2), M['plaster'])

# slim cornices finishing the wall tops (no ceiling — open cutaway)
box('Cornice_Back', (2 * RX, 0.04, 0.06), (0, RY - 0.02, H - 0.03), M['trim'], bevel=0.005)
box('Cornice_Right', (0.04, 2 * RY - 0.04, 0.06), (RX - 0.02, -0.02, H - 0.03), M['trim'], bevel=0.005)
box('Cornice_Left', (0.04, 2 * RY - 0.04, 0.06), (-RX + 0.02, -0.02, H - 0.03), M['trim'], bevel=0.005)

# compact exterior landscape patch visible only through the window
box('Exterior_Ground', (6.0, 9.0, 0.02), (-6.35, 0.5, -0.13), M['ground'])
for i, (tx, ty, tr) in enumerate([(-6.8, -1.6, 1.1), (-8.0, 0.9, 1.5), (-6.6, 2.9, 1.0), (-8.4, -3.2, 1.3)]):
    cyl('Tree_Trunk_%d' % i, 0.08, tr * 1.1, (tx, ty, -0.12), M['branch'], r2=0.05, seg=10)
    sphere('Tree_%d' % i, tr, (tx, ty, tr * 1.6), M['tree'], (1, 1, 1.15), 20)

# window: sill, casing, black steel frame, glass
cx = (WY0 + WY1) / 2
box('Window_Sill', (0.24, WY1 - WY0 + 0.16, 0.04), (-3.23, cx, SILL_Z + 0.02), M['oak_Y'], bevel=0.006)
box('Casing_L', (0.02, 0.07, WZ1 + 0.07 - WZ0), (-3.19, WY0 - 0.035, (WZ0 + WZ1 + 0.07) / 2), M['trim'], bevel=0.003)
box('Casing_R', (0.02, 0.07, WZ1 + 0.07 - WZ0), (-3.19, WY1 + 0.035, (WZ0 + WZ1 + 0.07) / 2), M['trim'], bevel=0.003)
box('Casing_Top', (0.02, WY1 - WY0 + 0.14, 0.07), (-3.19, cx, WZ1 + 0.035), M['trim'], bevel=0.003)
fx = -3.29
box('WinFrame_JambL', (0.05, 0.05, WZ1 - WZ0), (fx, WY0 + 0.025, (WZ0 + WZ1) / 2), M['black'], bevel=0.003)
box('WinFrame_JambR', (0.05, 0.05, WZ1 - WZ0), (fx, WY1 - 0.025, (WZ0 + WZ1) / 2), M['black'], bevel=0.003)
box('WinFrame_Head', (0.05, WY1 - WY0, 0.05), (fx, cx, WZ1 - 0.025), M['black'], bevel=0.003)
box('WinFrame_Bottom', (0.05, WY1 - WY0, 0.05), (fx, cx, WZ0 + 0.025), M['black'], bevel=0.003)
box('WinFrame_Mullion', (0.045, 0.04, WZ1 - WZ0 - 0.1), (fx, cx, (WZ0 + WZ1) / 2), M['black'], bevel=0.003)
box('WinFrame_Transom', (0.045, WY1 - WY0 - 0.1, 0.04), (fx, cx, 1.95), M['black'], bevel=0.003)
g = box('Window_Glass', (0.008, WY1 - WY0 - 0.08, WZ1 - WZ0 - 0.08), (fx, cx, (WZ0 + WZ1) / 2), M['glass'])
try:
    g.visible_shadow = False
except Exception:
    pass

# curtain rod + sheer curtains
CX = -3.05
cyl('Curtain_Rod', 0.012, 3.3, (CX, -1.2, 2.62), M['black'], rot=(-math.pi / 2, 0, 0), seg=20)
sphere('Rod_Finial_A', 0.025, (CX, -1.2, 2.62), M['black'])
sphere('Rod_Finial_B', 0.025, (CX, 2.1, 2.62), M['black'])
for i, yb in enumerate((-1.0, 0.5, 1.95)):
    box('Rod_Bracket_%d' % i, (0.15, 0.015, 0.015), (-3.125, yb, 2.62), M['black'])
curtain('Curtain_Front', -1.1, -0.45, CX, 0.02, 2.6, M['curtain'])
curtain('Curtain_Back', 1.45, 2.1, CX, 0.02, 2.6, M['curtain'])

# skirting boards
box('Skirting_Back', (2 * RX, 0.012, 0.08), (0, RY - 0.006, 0.04), M['trim'], bevel=0.002)
box('Skirting_Right', (0.012, 2 * RY - 0.012, 0.08), (RX - 0.006, -0.006, 0.04), M['trim'], bevel=0.002)
box('Skirting_Left', (0.012, 2 * RY - 0.012, 0.08), (-RX + 0.006, -0.006, 0.04), M['trim'], bevel=0.002)

# ------------------------------------------------------------------ rug
box('Rug', (3.0, 2.0, 0.015), (0, 0.4, 0.0075), M['rug'], bevel=0.004)
RUG_TOP = 0.015

# ------------------------------------------------------------------ sofa
sofa = group('Sofa', (0, 1.975, 0))
for lx in (-1.1, 0.0, 1.1):
    for ly in (-0.4, 0.4):
        cyl('Sofa_Leg', 0.018, 0.12, (lx, ly, 0), M['walnut_Z'], r2=0.024, seg=24, parent=sofa)
box('Sofa_Base', (2.0, 0.95, 0.24), (0, 0, 0.24), M['sofa'], bevel=0.025, seg=3, parent=sofa)
for sx in (-1.1, 1.1):
    box('Sofa_Arm', (0.2, 0.95, 0.54), (sx, 0, 0.39), M['sofa'], bevel=0.05, seg=4, parent=sofa)
box('Sofa_Back', (2.0, 0.2, 0.44), (0, 0.375, 0.58), M['sofa'], bevel=0.04, seg=4, parent=sofa)
for i in (-1, 0, 1):
    box('Seat_Cushion', (0.655, 0.72, 0.16), (i * 0.6667, -0.095, 0.445), M['sofa'],
        bevel=0.035, seg=2, soft=2, parent=sofa)
    box('Back_Cushion', (0.655, 0.18, 0.42), (i * 0.6667, 0.15, 0.745), M['sofa'],
        bevel=0.04, seg=2, soft=2, rot=(-0.17, 0, 0), parent=sofa)
box('Pillow_Sage', (0.46, 0.13, 0.46), (-0.72, -0.06, 0.76), M['pillow_sage'], bevel=0.05, seg=2, soft=2,
    rot=(-0.28, 0, 0.12), parent=sofa)
box('Pillow_Terracotta', (0.46, 0.13, 0.46), (0.76, -0.06, 0.76), M['pillow_terra'], bevel=0.05, seg=2, soft=2,
    rot=(-0.28, 0, -0.15), parent=sofa)
box('Pillow_Lumbar', (0.5, 0.12, 0.3), (0.22, -0.1, 0.685), M['pillow_cream'], bevel=0.04, seg=2, soft=2,
    rot=(-0.25, 0, 0.05), parent=sofa)
box('Throw_Top', (0.24, 0.5, 0.012), (-1.1, 0.0, 0.666), M['blanket'], bevel=0.004, parent=sofa)
box('Throw_Side', (0.012, 0.5, 0.36), (-1.206, 0.0, 0.49), M['blanket'], bevel=0.004, parent=sofa)
cyl('Throw_Fold', 0.009, 0.5, (-1.205, -0.25, 0.666), M['blanket'], rot=(-math.pi / 2, 0, 0), seg=12, parent=sofa)

# ------------------------------------------------------------------ coffee table + styling
ct = group('Coffee_Table', (0, 0.55, RUG_TOP))
cyl('CT_Top', 0.5, 0.035, (0, 0, 0.36), M['oak_X'], seg=64, bevel=0.01, parent=ct)
for k in range(4):
    a = math.pi / 4 + k * math.pi / 2
    cyl('CT_Leg', 0.022, 0.36, (0.34 * math.cos(a), 0.34 * math.sin(a), 0), M['oak_Z'], r2=0.028, seg=24, parent=ct)
cyl('CT_Shelf', 0.42, 0.02, (0, 0, 0.10), M['oak_X'], seg=64, bevel=0.005, parent=ct)
TS = 0.395
box('CT_Book1', (0.30, 0.22, 0.035), (-0.18, 0.06, TS + 0.0175), BOOK_MATS[0], bevel=0.003, rot=(0, 0, 0.3), parent=ct)
box('CT_Book2', (0.24, 0.17, 0.028), (-0.17, 0.06, TS + 0.035 + 0.014), BOOK_MATS[3], bevel=0.003, rot=(0, 0, 0.12), parent=ct)
lathe('CT_Vase', [(0, 0), (0.05, 0), (0.075, 0.06), (0.07, 0.13), (0.035, 0.2), (0.03, 0.24),
                  (0.024, 0.24), (0.02, 0.21), (0, 0.21)], (0.17, 0.12, TS), M['cer_dark'], parent=ct)
for i in range(4):
    base = Vector((0.17, 0.12, TS + 0.2))
    eul = Euler((rng.uniform(-0.35, 0.35), rng.uniform(-0.35, 0.35), 0))
    hgt = rng.uniform(0.35, 0.55)
    cyl('CT_Branch', 0.0045, hgt, base, M['branch'], r2=0.002, seg=8, rot=eul, parent=ct)
    dvec = eul.to_matrix() @ Vector((0, 0, 1))
    for j in range(7):
        t = rng.uniform(0.45, 1.0) * hgt
        p = base + dvec * t + Vector((rng.uniform(-0.012, 0.012), rng.uniform(-0.012, 0.012), 0))
        sphere('CT_Bud', 0.008, p, M['bud'], (1, 1, 1.4), 10, parent=ct)
box('CT_Tray', (0.32, 0.18, 0.015), (0.10, -0.24, TS + 0.0075), M['walnut_X'], bevel=0.004, parent=ct)
cyl('CT_Candle', 0.035, 0.09, (0.20, -0.24, TS + 0.015), M['wax'], seg=24, parent=ct)
cyl('CT_Wick', 0.0015, 0.012, (0.20, -0.24, TS + 0.105), M['black'], seg=6, parent=ct)
sphere('CT_Flame', 0.008, (0.20, -0.24, TS + 0.128), M['flame'], (1, 1, 2.4), 10, parent=ct)
lathe('CT_Bowl', [(0, 0), (0.03, 0), (0.06, 0.035), (0.055, 0.037), (0.027, 0.008), (0, 0.008)],
      (0.03, -0.24, TS + 0.015), M['cer_sand'], parent=ct)
lathe('CT_Mug', [(0, 0), (0.038, 0), (0.042, 0.09), (0.037, 0.09), (0.034, 0.008), (0, 0.008)],
      (-0.30, -0.25, TS), M['cer_white'], parent=ct)

# ------------------------------------------------------------------ armchair
ac = group('Armchair', (2.05, 0.15, 0), math.radians(-65))
for sx in (-0.34, 0.34):
    for sy in (-0.33, 0.33):
        cyl('AC_Leg', 0.022, 0.58, (sx, sy, 0), M['oak_Z'], r2=0.024, seg=24, parent=ac)
    box('AC_Armrest', (0.065, 0.8, 0.03), (sx, 0, 0.595), M['oak_Y'], bevel=0.008, parent=ac)
    box('AC_Stretcher', (0.025, 0.66, 0.03), (sx, 0, 0.14), M['oak_Y'], bevel=0.004, parent=ac)
for sy in (-0.33, 0.33):
    box('AC_Rail', (0.66, 0.035, 0.06), (0, sy, 0.31), M['oak_X'], bevel=0.004, parent=ac)
box('AC_Seat', (0.62, 0.59, 0.13), (0, -0.055, 0.405), M['leather'], bevel=0.03, seg=2, soft=2, parent=ac)
box('AC_BackPanel', (0.64, 0.022, 0.52), (0, 0.279, 0.71), M['oak_X'], bevel=0.005, rot=(-0.28, 0, 0), parent=ac)
box('AC_BackCushion', (0.6, 0.14, 0.5), (0, 0.2, 0.73), M['leather'], bevel=0.035, seg=2, soft=2,
    rot=(-0.28, 0, 0), parent=ac)

# ------------------------------------------------------------------ side table + table lamp
st = group('Side_Table', (1.6, 2.1, 0))
cyl('ST_Base', 0.18, 0.025, (0, 0, 0), M['walnut_X'], seg=48, bevel=0.006, parent=st)
cyl('ST_Column', 0.04, 0.505, (0, 0, 0.025), M['walnut_Z'], seg=32, parent=st)
cyl('ST_Top', 0.25, 0.025, (0, 0, 0.53), M['walnut_X'], seg=56, bevel=0.006, parent=st)
SZ = 0.555
lathe('TL_Base', [(0, 0), (0.06, 0), (0.085, 0.05), (0.09, 0.1), (0.07, 0.17), (0.03, 0.21), (0.02, 0.24), (0, 0.24)],
      (0.03, 0.04, SZ), M['cer_terra'], parent=st)
cyl('TL_Stem', 0.006, 0.12, (0.03, 0.04, SZ + 0.24), M['brass'], seg=12, parent=st)
lathe('TL_Shade', [(0.17, 0.0), (0.12, 0.22)], (0.03, 0.04, SZ + 0.245), M['shade'], seg=56, parent=st, solidify=0.003)
box('ST_Book', (0.16, 0.11, 0.03), (-0.12, -0.1, SZ + 0.015), BOOK_MATS[1], bevel=0.003, rot=(0, 0, -0.4), parent=st)

# ------------------------------------------------------------------ floor lamp
fl = group('Floor_Lamp', (-1.6, 2.15, 0))
lathe('FL_Base', [(0, 0), (0.16, 0), (0.16, 0.012), (0.14, 0.028), (0.02, 0.032), (0, 0.032)], (0, 0, 0), M['black'], parent=fl)
cyl('FL_Pole', 0.011, 1.60, (0, 0, 0.03), M['black'], seg=16, parent=fl)
lathe('FL_Shade', [(0.21, 0.0), (0.21, 0.30)], (0, 0, 1.33), M['shade'], seg=64, parent=fl, solidify=0.003)
box('FL_Spider_X', (0.42, 0.006, 0.006), (0, 0, 1.6), M['black'], parent=fl)
box('FL_Spider_Y', (0.006, 0.42, 0.006), (0, 0, 1.6), M['black'], parent=fl)
sphere('FL_Finial', 0.015, (0, 0, 1.645), M['brass'], parent=fl)

# ------------------------------------------------------------------ knit pouf
pf = group('Pouf', (-1.9, 0.2, 0))
lathe('Pouf_Body', [(0, 0), (0.26, 0), (0.29, 0.03), (0.30, 0.2), (0.29, 0.37), (0.26, 0.4), (0, 0.4)],
      (0, 0, 0), M['knit'], seg=56, parent=pf)
box('Pouf_Book', (0.22, 0.16, 0.025), (0.02, -0.03, 0.4125), BOOK_MATS[4], bevel=0.003, rot=(0, 0, 0.4), parent=pf)

# ------------------------------------------------------------------ fiddle-leaf plant
pl = group('Plant_Fiddle', (-2.4, 1.95, 0))
lathe('Plant_Pot', [(0, 0), (0.16, 0), (0.17, 0.015), (0.205, 0.41), (0.21, 0.43), (0.195, 0.43), (0.19, 0.38), (0, 0.38)],
      (0, 0, 0), M['cer_white'], seg=56, parent=pl)
cyl('Plant_Soil', 0.188, 0.01, (0, 0, 0.375), M['soil'], seg=48, parent=pl)
for s in range(3):
    base = Vector((rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05), 0.385))
    eul = Euler((rng.uniform(-0.12, 0.08), rng.uniform(-0.1, 0.12), 0))
    hgt = 0.95 + s * 0.18
    cyl('Plant_Stem', 0.012, hgt, base, M['stem'], r2=0.007, seg=10, rot=eul, parent=pl)
    dvec = eul.to_matrix() @ Vector((0, 0, 1))
    nl = 13
    for j in range(nl):
        t = 0.35 + 0.65 * (j / (nl - 1))
        p = base + dvec * (t * hgt)
        Lf = rng.uniform(0.2, 0.28)
        leaf('Plant_Leaf', p, Lf, Lf * 0.42, rng.uniform(0, 2 * math.pi), rng.uniform(0.05, 0.75),
             M['leaf'] if rng.random() < 0.6 else M['leaf2'], parent=pl, roll=rng.uniform(-0.3, 0.3))

# ------------------------------------------------------------------ wall art
AY = RY - 0.015
box('Art_Frame_T', (1.3, 0.03, 0.03), (0, AY, 1.91), M['walnut_X'], bevel=0.003)
box('Art_Frame_B', (1.3, 0.03, 0.03), (0, AY, 1.09), M['walnut_X'], bevel=0.003)
box('Art_Frame_L', (0.03, 0.03, 0.79), (-0.635, AY, 1.5), M['walnut_Z'], bevel=0.003)
box('Art_Frame_R', (0.03, 0.03, 0.79), (0.635, AY, 1.5), M['walnut_Z'], bevel=0.003)
box('Art_Mat', (1.24, 0.008, 0.79), (0, RY - 0.01, 1.5), M['paper'])
box('Art_Canvas', (0.84, 0.004, 0.52), (0, RY - 0.0155, 1.52), M['art1'])
ax2, az2 = 2.4, 1.55
box('Art2_Frame_T', (0.45, 0.025, 0.025), (ax2, RY - 0.0125, az2 + 0.2875), M['oak_X'], bevel=0.003)
box('Art2_Frame_B', (0.45, 0.025, 0.025), (ax2, RY - 0.0125, az2 - 0.2875), M['oak_X'], bevel=0.003)
box('Art2_Frame_L', (0.025, 0.025, 0.55), (ax2 - 0.2125, RY - 0.0125, az2), M['oak_Z'], bevel=0.003)
box('Art2_Frame_R', (0.025, 0.025, 0.55), (ax2 + 0.2125, RY - 0.0125, az2), M['oak_Z'], bevel=0.003)
box('Art2_Canvas', (0.40, 0.006, 0.55), (ax2, RY - 0.006, az2), M['art2'])

# ------------------------------------------------------------------ built-in shelving on right wall
SX0, SX1 = 2.83, 3.185
SD = SX1 - SX0
SXc = (SX0 + SX1) / 2
SY0, SY1 = 0.1, 1.9
box('Shelf_Side_A', (SD, 0.025, 2.0), (SXc, SY0 + 0.0125, 1.0), M['oak_Z'], bevel=0.003)
box('Shelf_Side_B', (SD, 0.025, 2.0), (SXc, SY1 - 0.0125, 1.0), M['oak_Z'], bevel=0.003)
box('Shelf_Top', (SD, 1.75, 0.025), (SXc, 1.0, 1.9875), M['oak_Y'], bevel=0.003)
box('Shelf_BackPanel', (0.012, 1.75, 1.975), (SX1 - 0.006, 1.0, 0.9875), M['oak_Z'])
box('Shelf_Plinth', (SD - 0.04, 1.75, 0.08), (SXc + 0.02, 1.0, 0.04), M['walnut_Y'])
box('Cabinet_Bottom', (SD - 0.02, 1.75, 0.02), (SXc + 0.01, 1.0, 0.09), M['oak_Y'])
box('Cabinet_Top', (SD, 1.75, 0.025), (SXc, 1.0, 0.6125), M['oak_Y'], bevel=0.003)
box('Shelf_Mid1', (SD - 0.012, 1.75, 0.025), (SXc - 0.006, 1.0, 1.0375), M['oak_Y'], bevel=0.003)
box('Shelf_Mid2', (SD - 0.012, 1.75, 0.025), (SXc - 0.006, 1.0, 1.4875), M['oak_Y'], bevel=0.003)
dw = (1.75 - 0.006) / 2
for d in range(2):
    yc = 0.125 + dw / 2 + d * (dw + 0.006)
    box('Cabinet_Door', (0.018, dw, 0.495), (2.84, yc, 0.349), M['oak_Z'], bevel=0.002)
    nsl = 20
    pitch = dw / nsl
    for k in range(nsl):
        ys = yc - dw / 2 + pitch * (k + 0.5)
        box('Door_Flute', (0.012, pitch - 0.006, 0.47), (2.825, ys, 0.349), M['oak_Z'], bevel=0.0045, seg=3)
    ky = yc + (dw / 2 - 0.04) * (1 if d == 0 else -1)
    cyl('Door_Knob', 0.008, 0.022, (2.819, ky, 0.52), M['brass'], seg=16, rot=(0, -math.pi / 2, 0))

def books_row(y0, y1, z, front=2.86):
    y = y0
    while True:
        t = rng.uniform(0.022, 0.048)
        if y + t > y1:
            break
        h = rng.uniform(0.19, 0.3)
        dpt = rng.uniform(0.15, 0.22)
        box('Book', (dpt, t, h), (front + dpt / 2, y + t / 2, z + h / 2), rng.choice(BOOK_MATS), bevel=0.002)
        y += t + rng.uniform(0.0005, 0.003)

def books_stack(yc, z, n, front=2.87):
    zz = z
    for i in range(n):
        th = rng.uniform(0.025, 0.04)
        sx = rng.uniform(0.17, 0.22)
        sy = rng.uniform(0.22, 0.27)
        box('Book_Flat', (sx, sy, th), (front + 0.12, yc, zz + th / 2), rng.choice(BOOK_MATS), bevel=0.002,
            rot=(0, 0, rng.uniform(-0.08, 0.08)))
        zz += th

books_row(0.14, 0.85, 0.625)
lathe('Shelf_Vase', [(0, 0), (0.05, 0), (0.07, 0.08), (0.06, 0.2), (0.035, 0.26), (0.03, 0.3), (0.025, 0.3), (0.02, 0.27), (0, 0.27)],
      (3.0, 1.15, 0.625), M['cer_dark'])
lathe('Shelf_Bowl', [(0, 0), (0.04, 0), (0.09, 0.06), (0.085, 0.062), (0.035, 0.01), (0, 0.01)],
      (3.0, 1.6, 0.625), M['cer_sand'])
lathe('Shelf_PlantPot', [(0, 0), (0.06, 0), (0.07, 0.11), (0.065, 0.11), (0.06, 0.095), (0, 0.095)],
      (3.0, 0.35, 1.05), M['cer_terra'])
for i in range(9):
    leaf('Shelf_Leaf', (3.0 + rng.uniform(-0.02, 0.02), 0.35 + rng.uniform(-0.02, 0.02), 1.145),
         rng.uniform(0.08, 0.12), 0.04, rng.uniform(0, 2 * math.pi), rng.uniform(0.2, 0.9), M['leaf2'])
books_row(0.6, 1.25, 1.05)
books_stack(1.6, 1.05, 3)
books_row(0.14, 0.55, 1.5)
lathe('Shelf_Jug', [(0, 0), (0.05, 0), (0.065, 0.06), (0.06, 0.14), (0.04, 0.19), (0.045, 0.22), (0.04, 0.22), (0.035, 0.2), (0, 0.2)],
      (3.0, 0.95, 1.5), M['cer_white'])
th = 0.12
fz = 1.5 + 0.125 * math.cos(th) + 0.0075 * math.sin(th) + 0.001
box('Photo_Frame', (0.015, 0.2, 0.25), (3.12, 1.55, fz), M['walnut_Z'], bevel=0.002, rot=(0, th, 0))
box('Photo_Print', (0.002, 0.16, 0.21), (3.112, 1.55, fz), M['art2'], rot=(0, th, 0))
lathe('Top_Vase', [(0, 0), (0.06, 0), (0.08, 0.1), (0.05, 0.22), (0.04, 0.26), (0.034, 0.26), (0, 0.24)],
      (3.0, 0.5, 2.0), M['cer_sand'])
for i in range(3):
    base = Vector((3.0, 0.5, 2.22))
    eul = Euler((rng.uniform(-0.4, 0.4), rng.uniform(-0.3, 0.1), 0))
    cyl('Top_Branch', 0.004, rng.uniform(0.3, 0.45), base, M['branch'], r2=0.002, seg=8, rot=eul)
books_stack(1.4, 2.0, 2)

bk = group('Basket', (2.75, -0.55, 0))
lathe('Basket_Body', [(0, 0), (0.17, 0), (0.2, 0.05), (0.21, 0.34), (0.2, 0.35), (0.195, 0.34), (0.185, 0.05), (0, 0.04)],
      (0, 0, 0), M['rattan'], seg=48, parent=bk)
cyl('Basket_Throw_A', 0.06, 0.45, (-0.04, -0.03, 0.04), M['knit'], seg=24, rot=(0.15, -0.12, 0), parent=bk, bevel=0.02)
cyl('Basket_Throw_B', 0.055, 0.42, (0.06, 0.05, 0.04), M['pillow_terra'], seg=24, rot=(-0.12, 0.14, 0), parent=bk, bevel=0.02)

# ------------------------------------------------------------------ lighting
def add_light(name, ltype, loc, energy, color, target=None, **kw):
    ld = bpy.data.lights.new(name, ltype)
    ld.energy = energy
    ld.color = color
    for k, v in kw.items():
        try:
            setattr(ld, k, v)
        except Exception:
            pass
    ob = bpy.data.objects.new(name, ld)
    link(ob)
    ob.location = loc
    if target is not None:
        d = Vector(target) - Vector(loc)
        ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    try:
        ob.visible_camera = False
    except Exception:
        pass
    return ob

# low golden-hour sun entering through the window, throwing a warm patch on floor/rug
add_light('Golden_Sun_Spot', 'SPOT', (-6.5, 0.0, 2.9), 7000.0, (1.0, 0.66, 0.38), (0.3, 0.8, 0.0),
          spot_size=math.radians(45), spot_blend=0.3, shadow_soft_size=0.12)
add_light('Window_Sky_Fill', 'AREA', (-3.6, 0.5, 1.45), 80.0, (0.78, 0.86, 1.0), (0.0, 0.5, 1.0),
          shape='RECTANGLE', size=2.1, size_y=1.8)
add_light('Front_Soft_Fill', 'AREA', (0.8, -3.4, 3.2), 55.0, (1.0, 0.92, 0.82), (0.0, 1.0, 0.8),
          shape='RECTANGLE', size=4.0, size_y=2.5)
add_light('FloorLamp_Bulb', 'POINT', (-1.6, 2.15, 1.47), 45.0, (1.0, 0.66, 0.38), shadow_soft_size=0.04)
add_light('TableLamp_Bulb', 'POINT', (1.63, 2.14, 0.9), 22.0, (1.0, 0.66, 0.38), shadow_soft_size=0.03)
add_light('Candle_Glow', 'POINT', (0.20, 0.31, RUG_TOP + TS + 0.13), 0.6, (1.0, 0.6, 0.3), shadow_soft_size=0.01)

# world: warm horizon to soft dusk zenith
world = scene.world if scene.world else bpy.data.worlds.new('World')
scene.world = world
world.use_nodes = True
wnt = world.node_tree
bg = wnt.nodes.get('Background') or wnt.nodes.new('ShaderNodeBackground')
wout = wnt.nodes.get('World Output') or wnt.nodes.new('ShaderNodeOutputWorld')
wnt.links.new(bg.outputs['Background'], wout.inputs['Surface'])
tcw = wnt.nodes.new('ShaderNodeTexCoord')
sep = wnt.nodes.new('ShaderNodeSeparateXYZ')
wnt.links.new(tcw.outputs['Generated'], sep.inputs['Vector'])
wr = ramp(wnt, [(0.0, (1.0, 0.74, 0.50)), (0.3, (0.88, 0.78, 0.70)), (1.0, (0.60, 0.66, 0.80))])
wnt.links.new(sep.outputs['Z'], wr.inputs['Fac'])
wnt.links.new(wr.outputs['Color'], bg.inputs['Color'])
bg.inputs['Strength'].default_value = 0.4

# ------------------------------------------------------------------ camera
cam_data = bpy.data.cameras.new('HeroCam')
cam_data.lens = 24
cam_data.sensor_width = 36
cam_data.clip_end = 100
cam = bpy.data.objects.new('HeroCam', cam_data)
link(cam)
cam_loc = Vector((0.8, -4.7, 1.45))
cam_tgt = Vector((-0.15, 1.1, 0.72))
cam.location = cam_loc
cam.rotation_euler = (cam_tgt - cam_loc).to_track_quat('-Z', 'Y').to_euler()
cam_data.dof.use_dof = True
cam_data.dof.focus_distance = (Vector((0, 0.55, 0.45)) - cam_loc).length
cam_data.dof.aperture_fstop = 8.0
scene.camera = cam

# ------------------------------------------------------------------ render settings
scene.render.engine = 'CYCLES'
try:
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 128
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.use_denoising = True
except Exception:
    pass
scene.render.resolution_x = 1280
scene.render.resolution_y = 720
scene.render.resolution_percentage = 100
try:
    scene.eevee.taa_render_samples = 64
    scene.eevee.use_raytracing = True
except Exception:
    pass
try:
    scene.view_settings.view_transform = 'AgX'
except Exception:
    pass
for lk in ('AgX - Medium High Contrast', 'Medium High Contrast'):
    try:
        scene.view_settings.look = lk
        break
    except Exception:
        pass
scene.view_settings.exposure = -0.15

print("Japandi golden-hour living room built:", len(bpy.data.objects), "objects")
