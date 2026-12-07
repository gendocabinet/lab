import bpy
import bmesh
import math
import random
from mathutils import Vector, Matrix, Euler

# ==============================================================================
# 1. SCENE RESET & CORE MESH UTILITIES
# ==============================================================================

random.seed(42)


def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for col_data in (bpy.data.meshes, bpy.data.materials, bpy.data.lights,
                     bpy.data.cameras, bpy.data.curves):
        for block in list(col_data):
            col_data.remove(block)
    for col in list(bpy.data.collections):
        if col != bpy.context.scene.collection:
            bpy.data.collections.remove(col)


def get_collection(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link_obj(obj, col_name="Scene"):
    col = get_collection(col_name)
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    col.objects.link(obj)
    return obj


def set_smooth(obj, smooth=True):
    if obj.type == 'MESH' and obj.data:
        for p in obj.data.polygons:
            p.use_smooth = smooth


def assign_mat(obj, mat):
    if obj.type == 'MESH' and mat is not None:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(mat)
        else:
            obj.data.materials[0] = mat


def make_obj(name, bm, mat=None, col="Scene", smooth=True, loc=(0, 0, 0), rot=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = rot
    link_obj(obj, col)
    assign_mat(obj, mat)
    set_smooth(obj, smooth)
    return obj


def make_box(name, size, loc=(0, 0, 0), rot=(0, 0, 0), bevel=0.0, segs=2,
             mat=None, col="Scene", smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, min(size) * 0.45),
                        segments=segs, affect='EDGES', clamp_overlap=True)
    return make_obj(name, bm, mat=mat, col=col, smooth=smooth, loc=loc, rot=rot)


def make_cyl(name, r1, r2, depth, segs=28, loc=(0, 0, 0), rot=(0, 0, 0),
             bevel=0.0, mat=None, col="Scene", smooth=True, cap=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=segs,
                          radius1=r1, radius2=r2, depth=depth)
    if bevel > 0.0 and cap:
        cap_edges = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-4]
        bmesh.ops.bevel(bm, geom=cap_edges, offset=bevel, segments=2,
                        affect='EDGES', clamp_overlap=True)
    return make_obj(name, bm, mat=mat, col=col, smooth=smooth, loc=loc, rot=rot)


def make_lathe(name, profile_rz, segs=36, loc=(0, 0, 0), rot=(0, 0, 0),
               mat=None, col="Scene", smooth=True, close_bot=True, close_top=False):
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        ring = []
        for i in range(segs):
            a = 2.0 * math.pi * i / segs
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
        rings.append(ring)
    for j in range(len(rings) - 1):
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((rings[j][i], rings[j][ni], rings[j + 1][ni], rings[j + 1][i]))
    if close_bot and rings:
        bm.faces.new(list(reversed(rings[0])))
    if close_top and rings:
        bm.faces.new(rings[-1])
    return make_obj(name, bm, mat=mat, col=col, smooth=smooth, loc=loc, rot=rot)


def make_cushion(name, size, puff=0.032, bevel=0.042, loc=(0, 0, 0), rot=(0, 0, 0),
                 mat=None, col="Scene"):
    sx, sy, sz = size
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, min(size) * 0.42),
                    segments=3, affect='EDGES', clamp_overlap=True)
    bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=2, use_grid_fill=True)
    for v in bm.verts:
        nx = v.co.x / (sx * 0.5 + 1e-6)
        ny = v.co.y / (sy * 0.5 + 1e-6)
        nz = v.co.z / (sz * 0.5 + 1e-6)
        v.co.z += (1.0 if v.co.z >= 0 else -1.0) * puff * max(0.0, 1.0 - 0.55 * (nx * nx + ny * ny))
        v.co.y += (1.0 if v.co.y >= 0 else -1.0) * puff * 0.4 * max(0.0, 1.0 - 0.55 * (nx * nx + nz * nz))
        v.co.x += (1.0 if v.co.x >= 0 else -1.0) * puff * 0.3 * max(0.0, 1.0 - 0.6 * (ny * ny + nz * nz))
    return make_obj(name, bm, mat=mat, col=col, smooth=True, loc=loc, rot=rot)


def make_curve_tube(name, points, radius=0.012, mat=None, col="Scene", res=16):
    curve = bpy.data.curves.new(name=name, type='CURVE')
    curve.dimensions = '3D'
    curve.resolution_u = res
    curve.bevel_depth = radius
    curve.bevel_resolution = 6
    curve.use_fill_caps = True
    spline = curve.splines.new('NURBS')
    spline.points.add(len(points) - 1)
    for i, pt in enumerate(points):
        spline.points[i].co = (pt[0], pt[1], pt[2], 1.0)
    spline.use_endpoint_u = True
    obj = bpy.data.objects.new(name, curve)
    link_obj(obj, col)
    if mat is not None:
        obj.data.materials.append(mat)
    return obj


# ==============================================================================
# 2. PROCEDURAL PBR MATERIALS (BLENDER 4.5 LTS)
# ==============================================================================

def build_materials():
    mats = {}

    def new_mat(name):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.clear()
        out = nt.nodes.new('ShaderNodeOutputMaterial')
        out.location = (600, 0)
        bsdf = nt.nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.location = (260, 0)
        nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
        return m, nt, bsdf, out

    def tex_map(nt, scale=(1, 1, 1), rot=(0, 0, 0), coord='Object'):
        tc = nt.nodes.new('ShaderNodeTexCoord')
        tc.location = (-900, 0)
        mp = nt.nodes.new('ShaderNodeMapping')
        mp.location = (-700, 0)
        mp.inputs['Scale'].default_value = scale
        mp.inputs['Rotation'].default_value = rot
        nt.links.new(tc.outputs[coord], mp.inputs['Vector'])
        return mp

    def add_bump(nt, bsdf, height_out, strength=0.06, dist=0.004):
        b = nt.nodes.new('ShaderNodeBump')
        b.location = (40, -210)
        b.inputs['Strength'].default_value = strength
        b.inputs['Distance'].default_value = dist
        nt.links.new(height_out, b.inputs['Height'])
        nt.links.new(b.outputs['Normal'], bsdf.inputs['Normal'])

    # Realistic Stretched-Grain Procedural Wood with Per-Object Tonal Variation
    def make_wood(name, scale, col0, col1, col2, rough=0.36, coat=0.10, bump_str=0.04, var_amt=0.12):
        m, nt, bsdf, _ = new_mat(name)
        mp = tex_map(nt, scale=scale, coord='Object')

        # Per-object random offset so adjacent planks/slats never repeat identically
        oi = nt.nodes.new('ShaderNodeObjectInfo')
        oi.location = (-900, -260)
        v_add = nt.nodes.new('ShaderNodeVectorMath')
        v_add.operation = 'ADD'
        v_add.location = (-520, 40)
        nt.links.new(mp.outputs['Vector'], v_add.inputs[0])
        nt.links.new(oi.outputs['Location'], v_add.inputs[1])

        # Fine anisotropic stretched noise for organic wood fibers (no zebra stripes!)
        noise_grain = nt.nodes.new('ShaderNodeTexNoise')
        noise_grain.location = (-340, 120)
        noise_grain.inputs['Scale'].default_value = 4.2
        noise_grain.inputs['Detail'].default_value = 10.0
        noise_grain.inputs['Roughness'].default_value = 0.62
        noise_grain.inputs['Distortion'].default_value = 0.55
        nt.links.new(v_add.outputs['Vector'], noise_grain.inputs['Vector'])

        ramp = nt.nodes.new('ShaderNodeValToRGB')
        ramp.location = (-120, 140)
        ramp.color_ramp.elements[0].position = 0.25
        ramp.color_ramp.elements[0].color = col0
        e = ramp.color_ramp.elements.new(0.55)
        e.color = col1
        ramp.color_ramp.elements[1].position = 0.85
        ramp.color_ramp.elements[1].color = col2
        nt.links.new(noise_grain.outputs['Fac'], ramp.inputs['Fac'])

        # Subtle per-plank/panel brightness variation via Hue/Saturation/Value
        hsv = nt.nodes.new('ShaderNodeHueSaturation')
        hsv.location = (80, 140)
        mr = nt.nodes.new('ShaderNodeMapRange')
        mr.location = (-120, -140)
        mr.inputs['To Min'].default_value = 1.0 - var_amt
        mr.inputs['To Max'].default_value = 1.0 + var_amt
        nt.links.new(oi.outputs['Random'], mr.inputs['Value'])
        nt.links.new(mr.outputs['Result'], hsv.inputs['Value'])
        nt.links.new(ramp.outputs['Color'], hsv.inputs['Color'])
        nt.links.new(hsv.outputs['Color'], bsdf.inputs['Base Color'])

        # Subtle roughness variation along grain
        mr_r = nt.nodes.new('ShaderNodeMapRange')
        mr_r.location = (40, -40)
        mr_r.inputs['To Min'].default_value = max(0.15, rough - 0.06)
        mr_r.inputs['To Max'].default_value = min(0.85, rough + 0.08)
        nt.links.new(noise_grain.outputs['Fac'], mr_r.inputs['Value'])
        nt.links.new(mr_r.outputs['Result'], bsdf.inputs['Roughness'])

        bsdf.inputs['Coat Weight'].default_value = coat
        bsdf.inputs['Coat Roughness'].default_value = 0.25
        add_bump(nt, bsdf, noise_grain.outputs['Fac'], bump_str, 0.002)
        return m

    # Warm honey-oak floorboards (grain stretched along Y)
    mats['oak_floor'] = make_wood(
        "Mat_Oak_Floor", (6.5, 0.9, 6.5),
        (0.18, 0.11, 0.055, 1), (0.28, 0.18, 0.095, 1), (0.37, 0.25, 0.135, 1),
        rough=0.38, coat=0.08, bump_str=0.04, var_amt=0.14
    )
    # Warm natural oak for vertical slats, baseboards, sill, frames (grain stretched along Z)
    mats['oak_warm'] = make_wood(
        "Mat_Oak_Warm", (6.0, 6.0, 0.8),
        (0.20, 0.125, 0.062, 1), (0.32, 0.21, 0.11, 1), (0.42, 0.29, 0.16, 1),
        rough=0.42, coat=0.06, bump_str=0.04, var_amt=0.10
    )
    # Rich dark American walnut for furniture
    mats['walnut'] = make_wood(
        "Mat_Walnut", (5.5, 1.2, 5.5),
        (0.045, 0.024, 0.012, 1), (0.095, 0.052, 0.025, 1), (0.145, 0.082, 0.042, 1),
        rough=0.32, coat=0.12, bump_str=0.035, var_amt=0.08
    )

    # Warm Sand Limewash Plaster
    m, nt, bsdf, _ = new_mat("Mat_Plaster")
    mp = tex_map(nt, scale=(0.8, 0.8, 0.8))
    n1 = nt.nodes.new('ShaderNodeTexNoise')
    n1.inputs['Scale'].default_value = 1.8
    n1.inputs['Detail'].default_value = 8.0
    n1.inputs['Roughness'].default_value = 0.65
    nt.links.new(mp.outputs['Vector'], n1.inputs['Vector'])
    n2 = nt.nodes.new('ShaderNodeTexNoise')
    n2.inputs['Scale'].default_value = 36.0
    n2.inputs['Detail'].default_value = 6.0
    nt.links.new(mp.outputs['Vector'], n2.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.22
    ramp.color_ramp.elements[0].color = (0.58, 0.53, 0.46, 1)
    ramp.color_ramp.elements[1].position = 0.80
    ramp.color_ramp.elements[1].color = (0.72, 0.67, 0.59, 1)
    nt.links.new(n1.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.88
    add_bump(nt, bsdf, n2.outputs['Fac'], 0.04, 0.003)
    mats['plaster'] = m

    # Dark Acoustic Felt
    m, nt, bsdf, _ = new_mat("Mat_Acoustic_Felt")
    bsdf.inputs['Base Color'].default_value = (0.035, 0.035, 0.038, 1)
    bsdf.inputs['Roughness'].default_value = 0.96
    mats['felt'] = m

    # Warm Oatmeal Boucle
    m, nt, bsdf, _ = new_mat("Mat_Boucle")
    mp = tex_map(nt, scale=(20, 20, 20))
    vor = nt.nodes.new('ShaderNodeTexVoronoi')
    vor.inputs['Scale'].default_value = 20.0
    nt.links.new(mp.outputs['Vector'], vor.inputs['Vector'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 5.0
    nt.links.new(mp.outputs['Vector'], n.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.56, 0.51, 0.44, 1)
    ramp.color_ramp.elements[1].color = (0.72, 0.67, 0.59, 1)
    nt.links.new(n.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.92
    if 'Sheen Weight' in bsdf.inputs:
        bsdf.inputs['Sheen Weight'].default_value = 0.45
    add_bump(nt, bsdf, vor.outputs['Distance'], 0.25, 0.004)
    mats['boucle'] = m

    # Woven Greige Wool Rug
    m, nt, bsdf, _ = new_mat("Mat_Rug")
    mp = tex_map(nt, scale=(1.0, 1.0, 1.0))
    w1 = nt.nodes.new('ShaderNodeTexWave')
    w1.bands_direction = 'X'
    w1.inputs['Scale'].default_value = 38.0
    w1.inputs['Distortion'].default_value = 1.2
    nt.links.new(mp.outputs['Vector'], w1.inputs['Vector'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 85.0
    n.inputs['Detail'].default_value = 6.0
    nt.links.new(mp.outputs['Vector'], n.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.2
    ramp.color_ramp.elements[0].color = (0.44, 0.39, 0.33, 1)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.59, 0.54, 0.47, 1)
    nt.links.new(w1.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.95
    if 'Sheen Weight' in bsdf.inputs:
        bsdf.inputs['Sheen Weight'].default_value = 0.38
    add_bump(nt, bsdf, n.outputs['Fac'], 0.34, 0.006)
    mats['rug'] = m

    # Darker Woven Rug Border
    m, nt, bsdf, _ = new_mat("Mat_Rug_Border")
    bsdf.inputs['Base Color'].default_value = (0.32, 0.27, 0.22, 1)
    bsdf.inputs['Roughness'].default_value = 0.95
    mats['rug_border'] = m

    # Honed Travertine Stone
    m, nt, bsdf, _ = new_mat("Mat_Travertine")
    mp = tex_map(nt, scale=(1.2, 3.8, 1.8))
    noise_t = nt.nodes.new('ShaderNodeTexNoise')
    noise_t.inputs['Scale'].default_value = 3.2
    noise_t.inputs['Detail'].default_value = 9.0
    noise_t.inputs['Distortion'].default_value = 1.4
    nt.links.new(mp.outputs['Vector'], noise_t.inputs['Vector'])
    vor = nt.nodes.new('ShaderNodeTexVoronoi')
    vor.inputs['Scale'].default_value = 46.0
    nt.links.new(mp.outputs['Vector'], vor.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.25
    ramp.color_ramp.elements[0].color = (0.50, 0.44, 0.36, 1)
    ramp.color_ramp.elements[1].position = 0.82
    ramp.color_ramp.elements[1].color = (0.72, 0.66, 0.57, 1)
    nt.links.new(noise_t.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.38
    bsdf.inputs['Coat Weight'].default_value = 0.10
    add_bump(nt, bsdf, vor.outputs['Distance'], 0.06, 0.002)
    mats['travertine'] = m

    # Accent Fabrics
    def make_fabric(name, c0, c1, bump_s=0.18):
        m, nt, bsdf, _ = new_mat(name)
        mp = tex_map(nt, scale=(24, 24, 24))
        n = nt.nodes.new('ShaderNodeTexNoise')
        n.inputs['Scale'].default_value = 10.0
        n.inputs['Detail'].default_value = 8.0
        nt.links.new(mp.outputs['Vector'], n.inputs['Vector'])
        ramp = nt.nodes.new('ShaderNodeValToRGB')
        ramp.color_ramp.elements[0].color = c0
        ramp.color_ramp.elements[1].color = c1
        nt.links.new(n.outputs['Fac'], ramp.inputs['Fac'])
        nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
        bsdf.inputs['Roughness'].default_value = 0.89
        if 'Sheen Weight' in bsdf.inputs:
            bsdf.inputs['Sheen Weight'].default_value = 0.44
        add_bump(nt, bsdf, n.outputs['Fac'], bump_s, 0.003)
        return m

    mats['terracotta'] = make_fabric("Mat_Terracotta", (0.34, 0.11, 0.05, 1), (0.48, 0.17, 0.08, 1))
    mats['sage'] = make_fabric("Mat_Sage", (0.14, 0.20, 0.13, 1), (0.24, 0.31, 0.21, 1))
    mats['ochre'] = make_fabric("Mat_Ochre", (0.44, 0.28, 0.09, 1), (0.58, 0.39, 0.14, 1))
    mats['throw'] = make_fabric("Mat_Throw", (0.34, 0.28, 0.22, 1), (0.46, 0.39, 0.31, 1), 0.24)

    # Rich Cognac Leather
    m, nt, bsdf, _ = new_mat("Mat_Cognac_Leather")
    mp = tex_map(nt, scale=(14, 14, 14))
    vor = nt.nodes.new('ShaderNodeTexVoronoi')
    vor.inputs['Scale'].default_value = 28.0
    nt.links.new(mp.outputs['Vector'], vor.inputs['Vector'])
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 3.5
    nt.links.new(mp.outputs['Vector'], n.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.20, 0.072, 0.024, 1)
    ramp.color_ramp.elements[1].color = (0.35, 0.135, 0.048, 1)
    nt.links.new(n.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.36
    bsdf.inputs['Coat Weight'].default_value = 0.18
    add_bump(nt, bsdf, vor.outputs['Distance'], 0.08, 0.002)
    mats['leather'] = m

    # Sheer Warm Linen Curtain
    m, nt, bsdf, out = new_mat("Mat_Curtain")
    bsdf.inputs['Base Color'].default_value = (0.78, 0.74, 0.67, 1)
    bsdf.inputs['Roughness'].default_value = 0.86
    trans = nt.nodes.new('ShaderNodeBsdfTranslucent')
    trans.inputs['Color'].default_value = (0.86, 0.81, 0.72, 1)
    mix_s = nt.nodes.new('ShaderNodeMixShader')
    mix_s.inputs['Fac'].default_value = 0.42
    nt.links.new(bsdf.outputs['BSDF'], mix_s.inputs[1])
    nt.links.new(trans.outputs['BSDF'], mix_s.inputs[2])
    nt.links.new(mix_s.outputs['Shader'], out.inputs['Surface'])
    mats['curtain'] = m

    # Metals
    def make_metal(name, col, rough=0.28):
        m, nt, bsdf, _ = new_mat(name)
        bsdf.inputs['Base Color'].default_value = col
        bsdf.inputs['Metallic'].default_value = 1.0
        bsdf.inputs['Roughness'].default_value = rough
        return m

    mats['brass'] = make_metal("Mat_Brass", (0.74, 0.55, 0.25, 1), 0.25)
    mats['bronze'] = make_metal("Mat_Bronze", (0.07, 0.065, 0.06, 1), 0.34)
    mats['black_metal'] = make_metal("Mat_Black_Metal", (0.035, 0.035, 0.04, 1), 0.36)

    # Clear Architectural Window Glass (transparent to shadow rays)
    m, nt, bsdf, out = new_mat("Mat_Glass")
    bsdf.inputs['Base Color'].default_value = (0.96, 0.98, 0.99, 1)
    bsdf.inputs['Roughness'].default_value = 0.02
    bsdf.inputs['IOR'].default_value = 1.48
    bsdf.inputs['Transmission Weight'].default_value = 0.96
    lp = nt.nodes.new('ShaderNodeLightPath')
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    ms = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Shadow Ray'], ms.inputs['Fac'])
    nt.links.new(bsdf.outputs['BSDF'], ms.inputs[1])
    nt.links.new(tr.outputs['BSDF'], ms.inputs[2])
    nt.links.new(ms.outputs['Shader'], out.inputs['Surface'])
    mats['glass'] = m

    # Ceramics
    def make_ceramic(name, col, rough=0.35, coat=0.25):
        m, nt, bsdf, _ = new_mat(name)
        bsdf.inputs['Base Color'].default_value = col
        bsdf.inputs['Roughness'].default_value = rough
        bsdf.inputs['Coat Weight'].default_value = coat
        return m

    mats['ceramic_cream'] = make_ceramic("Mat_Ceramic_Cream", (0.76, 0.72, 0.65, 1), 0.42, 0.15)
    mats['ceramic_clay'] = make_ceramic("Mat_Ceramic_Clay", (0.45, 0.22, 0.14, 1), 0.55, 0.05)
    mats['ceramic_charcoal'] = make_ceramic("Mat_Ceramic_Charcoal", (0.11, 0.11, 0.12, 1), 0.36, 0.20)
    mats['ceramic_sage'] = make_ceramic("Mat_Ceramic_Sage", (0.26, 0.34, 0.26, 1), 0.32, 0.28)

    # Warm Lamp Shade & Opal Glass Emissive
    m, nt, bsdf, _ = new_mat("Mat_Lampshade")
    bsdf.inputs['Base Color'].default_value = (0.85, 0.78, 0.68, 1)
    bsdf.inputs['Roughness'].default_value = 0.80
    bsdf.inputs['Emission Color'].default_value = (1.0, 0.76, 0.45, 1)
    bsdf.inputs['Emission Strength'].default_value = 1.4
    mats['lampshade'] = m

    m, nt, bsdf, _ = new_mat("Mat_Opal_Glow")
    bsdf.inputs['Base Color'].default_value = (0.95, 0.89, 0.78, 1)
    bsdf.inputs['Roughness'].default_value = 0.22
    bsdf.inputs['Emission Color'].default_value = (1.0, 0.78, 0.48, 1)
    bsdf.inputs['Emission Strength'].default_value = 2.8
    mats['opal_glow'] = m

    m, nt, bsdf, _ = new_mat("Mat_LED_Strip")
    bsdf.inputs['Base Color'].default_value = (1.0, 0.84, 0.60, 1)
    bsdf.inputs['Emission Color'].default_value = (1.0, 0.78, 0.46, 1)
    bsdf.inputs['Emission Strength'].default_value = 4.5
    mats['led_strip'] = m

    # Foliage, Bark & Soil
    m, nt, bsdf, _ = new_mat("Mat_Leaf")
    mp = tex_map(nt, scale=(8, 8, 8))
    n = nt.nodes.new('ShaderNodeTexNoise')
    n.inputs['Scale'].default_value = 4.5
    nt.links.new(mp.outputs['Vector'], n.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].color = (0.045, 0.11, 0.035, 1)
    ramp.color_ramp.elements[1].color = (0.11, 0.22, 0.07, 1)
    nt.links.new(n.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = 0.40
    bsdf.inputs['Coat Weight'].default_value = 0.16
    mats['leaf'] = m

    m, nt, bsdf, _ = new_mat("Mat_Bark")
    bsdf.inputs['Base Color'].default_value = (0.14, 0.095, 0.06, 1)
    bsdf.inputs['Roughness'].default_value = 0.88
    mats['bark'] = m

    m, nt, bsdf, _ = new_mat("Mat_Soil")
    bsdf.inputs['Base Color'].default_value = (0.06, 0.04, 0.025, 1)
    bsdf.inputs['Roughness'].default_value = 0.95
    mats['soil'] = m

    # Frame TV Art Mode: Moody Warm Sunset Landscape Gradient (Generated Z + subtle mountain noise)
    m, nt, bsdf, _ = new_mat("Mat_TV_Art")
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Generated'], sep.inputs['Vector'])
    n_mtn = nt.nodes.new('ShaderNodeTexNoise')
    n_mtn.inputs['Scale'].default_value = 2.8
    n_mtn.inputs['Detail'].default_value = 4.0
    nt.links.new(tc.outputs['Generated'], n_mtn.inputs['Vector'])
    add_z = nt.nodes.new('ShaderNodeMath')
    add_z.operation = 'MULTIPLY_ADD'
    add_z.inputs[1].default_value = 0.22
    nt.links.new(n_mtn.outputs['Fac'], add_z.inputs[0])
    nt.links.new(sep.outputs['Z'], add_z.inputs[2])
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.28
    ramp.color_ramp.elements[0].color = (0.07, 0.065, 0.065, 1)  # Deep charcoal foreground
    e1 = ramp.color_ramp.elements.new(0.48)
    e1.color = (0.28, 0.14, 0.08, 1)  # Warm sienna ridge
    e2 = ramp.color_ramp.elements.new(0.68)
    e2.color = (0.62, 0.42, 0.26, 1)  # Golden horizon
    ramp.color_ramp.elements[1].position = 0.92
    ramp.color_ramp.elements[1].color = (0.78, 0.72, 0.62, 1)  # Soft cream sky
    nt.links.new(add_z.outputs['Value'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Base Color'])
    nt.links.new(ramp.outputs['Color'], bsdf.inputs['Emission Color'])
    bsdf.inputs['Emission Strength'].default_value = 0.22
    bsdf.inputs['Roughness'].default_value = 0.35
    mats['tv_art'] = m

    # Minimalist Tactile Art Palette
    mats['art_bg'] = make_ceramic("Mat_Art_BG", (0.78, 0.73, 0.65, 1), 0.88, 0.0)
    mats['art_terra'] = make_ceramic("Mat_Art_Terra", (0.46, 0.18, 0.10, 1), 0.85, 0.0)
    mats['art_ochre'] = make_ceramic("Mat_Art_Ochre", (0.58, 0.39, 0.16, 1), 0.85, 0.0)
    mats['art_charcoal'] = make_ceramic("Mat_Art_Charcoal", (0.10, 0.095, 0.09, 1), 0.85, 0.0)

    # Book Covers
    book_cols = [
        ("book_cream", (0.74, 0.69, 0.61, 1)),
        ("book_terra", (0.42, 0.16, 0.09, 1)),
        ("book_olive", (0.18, 0.24, 0.16, 1)),
        ("book_navy", (0.09, 0.13, 0.19, 1)),
        ("book_charcoal", (0.12, 0.12, 0.125, 1)),
        ("book_ochre", (0.54, 0.36, 0.14, 1)),
    ]
    for k, c in book_cols:
        m, nt, bsdf, _ = new_mat(f"Mat_{k}")
        bsdf.inputs['Base Color'].default_value = c
        bsdf.inputs['Roughness'].default_value = 0.72
        mats[k] = m

    m, nt, bsdf, _ = new_mat("Mat_Paper")
    bsdf.inputs['Base Color'].default_value = (0.82, 0.78, 0.71, 1)
    bsdf.inputs['Roughness'].default_value = 0.88
    mats['paper'] = m

    return mats


# ==============================================================================
# 3. ARCHITECTURAL ENVELOPE (OPEN CUTAWAY, FLOOR TOP AT Z = 0.0)
# ==============================================================================

def build_architecture(mats):
    col = "Architecture"
    W, D, H = 5.6, 4.6, 2.95
    wall_t = 0.22

    # Subfloor slab below finished floor
    make_box("Subfloor_Slab", (W + wall_t + 0.1, D + wall_t + 0.1, 0.14),
             loc=(-wall_t * 0.5, wall_t * 0.5, -0.085), mat=mats['plaster'], col=col, smooth=False)

    # Finished Oak Plank Floor (top surface strictly at Z = 0.0)
    plank_w = 0.20
    plank_h = 0.015
    num_x = int(round(W / plank_w))
    for ix in range(num_x):
        px = -W * 0.5 + (ix + 0.5) * plank_w
        stagger = (ix % 3) * 0.85
        y_curr = -D * 0.5 - stagger
        seg_idx = 0
        while y_curr < D * 0.5:
            plen = 1.85 + ((ix * 7 + seg_idx * 3) % 3) * 0.35
            y0 = max(-D * 0.5, y_curr)
            y1 = min(D * 0.5, y_curr + plen - 0.002)
            if y1 - y0 > 0.08:
                make_box(f"Floor_Plank_{ix}_{seg_idx}",
                         (plank_w - 0.0025, y1 - y0, plank_h),
                         loc=(px, (y0 + y1) * 0.5, -plank_h * 0.5),
                         bevel=0.0015, segs=1, mat=mats['oak_floor'], col=col, smooth=False)
            y_curr += plen
            seg_idx += 1

    # North Wall (Y = +2.3 to +2.52)
    make_box("Wall_North", (W + wall_t, wall_t, H),
             loc=(-wall_t * 0.5, D * 0.5 + wall_t * 0.5, H * 0.5),
             mat=mats['plaster'], col=col, smooth=False)

    # West Wall with Large Picture Window Opening (Y = -1.35 to +1.45, Z = 0.38 to 2.65)
    wx = -W * 0.5 - wall_t * 0.5
    win_y0, win_y1 = -1.35, 1.45
    win_z0, win_z1 = 0.38, 2.65

    sy_len = win_y0 - (-D * 0.5)
    make_box("Wall_West_South", (wall_t, sy_len, H),
             loc=(wx, -D * 0.5 + sy_len * 0.5, H * 0.5), mat=mats['plaster'], col=col, smooth=False)
    ny_len = (D * 0.5) - win_y1
    make_box("Wall_West_North", (wall_t, ny_len, H),
             loc=(wx, win_y1 + ny_len * 0.5, H * 0.5), mat=mats['plaster'], col=col, smooth=False)
    make_box("Wall_West_SillWall", (wall_t, win_y1 - win_y0, win_z0),
             loc=(wx, (win_y0 + win_y1) * 0.5, win_z0 * 0.5), mat=mats['plaster'], col=col, smooth=False)
    top_h = H - win_z1
    make_box("Wall_West_Header", (wall_t, win_y1 - win_y0, top_h),
             loc=(wx, (win_y0 + win_y1) * 0.5, win_z1 + top_h * 0.5), mat=mats['plaster'], col=col, smooth=False)

    # Architectural Window Frame, Mullions, Oak Sill & Glass
    win_yc = (win_y0 + win_y1) * 0.5
    win_w = win_y1 - win_y0
    win_h = win_z1 - win_z0
    frame_x = -W * 0.5 - 0.11

    make_box("Window_Sill", (wall_t + 0.06, win_w + 0.10, 0.036),
             loc=(wx + 0.02, win_yc, win_z0 + 0.018), bevel=0.005, mat=mats['oak_warm'], col=col)

    ft = 0.048
    fd = 0.075
    make_box("Win_Frame_Bot", (fd, win_w, ft), loc=(frame_x, win_yc, win_z0 + 0.036 + ft * 0.5), mat=mats['bronze'], col=col)
    make_box("Win_Frame_Top", (fd, win_w, ft), loc=(frame_x, win_yc, win_z1 - ft * 0.5), mat=mats['bronze'], col=col)
    make_box("Win_Frame_L", (fd, ft, win_h), loc=(frame_x, win_y0 + ft * 0.5, (win_z0 + win_z1) * 0.5), mat=mats['bronze'], col=col)
    make_box("Win_Frame_R", (fd, ft, win_h), loc=(frame_x, win_y1 - ft * 0.5, (win_z0 + win_z1) * 0.5), mat=mats['bronze'], col=col)
    for my in (win_y0 + win_w / 3.0, win_y0 + 2.0 * win_w / 3.0):
        make_box(f"Win_Mullion_{my:.2f}", (fd * 0.85, 0.036, win_h - 0.04),
                 loc=(frame_x, my, (win_z0 + win_z1) * 0.5), mat=mats['bronze'], col=col)
    make_box("Win_Transom", (fd * 0.80, win_w - 0.04, 0.032),
             loc=(frame_x, win_yc, win_z1 - 0.45), mat=mats['bronze'], col=col)
    make_box("Win_Glass", (0.010, win_w - 0.06, win_h - 0.06),
             loc=(frame_x, win_yc, (win_z0 + win_z1) * 0.5), mat=mats['glass'], col=col, smooth=False)

    # Baseboards
    make_box("Baseboard_North", (W, 0.016, 0.09), loc=(0.0, D * 0.5 - 0.008, 0.045),
             bevel=0.003, mat=mats['oak_warm'], col=col)
    make_box("Baseboard_West", (0.016, D, 0.09), loc=(-W * 0.5 + 0.008, 0.0, 0.045),
             bevel=0.003, mat=mats['oak_warm'], col=col)

    # Cutaway Perimeter Ceiling Fascia (open middle for top-down visibility)
    make_box("Ceiling_Rim_North", (W + wall_t, 0.28, 0.08),
             loc=(-wall_t * 0.5, D * 0.5 + wall_t - 0.14, H + 0.04), mat=mats['plaster'], col=col, smooth=False)
    make_box("Ceiling_Rim_West", (0.28, D + wall_t, 0.08),
             loc=(-W * 0.5 - wall_t + 0.14, wall_t * 0.5, H + 0.04), mat=mats['plaster'], col=col, smooth=False)

    # North Wall Acoustic Oak Slat Feature Panel (X = -1.55 to +1.05)
    slat_x0, slat_x1 = -1.55, 1.05
    slat_w = slat_x1 - slat_x0
    slat_h = H - 0.12
    slat_zc = 0.09 + slat_h * 0.5
    make_box("Slat_Backing", (slat_w, 0.014, slat_h),
             loc=((slat_x0 + slat_x1) * 0.5, D * 0.5 - 0.007, slat_zc),
             mat=mats['felt'], col=col, smooth=False)
    pitch = 0.048
    n_slats = int(slat_w / pitch)
    for i in range(n_slats):
        sx = slat_x0 + 0.024 + i * pitch
        make_box(f"Oak_Slat_{i}", (0.028, 0.024, slat_h),
                 loc=(sx, D * 0.5 - 0.026, slat_zc), bevel=0.002, segs=1,
                 mat=mats['oak_warm'], col=col)

    # Curtain Rod & Pleated Sheer Linen Curtains (West Window)
    rod_x = -W * 0.5 + 0.085
    rod_z = 2.80
    make_cyl("Curtain_Rod", 0.012, 0.012, win_w + 0.65, segs=20,
             loc=(rod_x, win_yc, rod_z), rot=(math.pi * 0.5, 0, 0), mat=mats['bronze'], col=col)
    for by in (win_y0 - 0.26, win_yc, win_y1 + 0.26):
        make_box(f"Rod_Bracket_{by:.2f}", (0.09, 0.018, 0.028),
                 loc=(rod_x - 0.045, by, rod_z), mat=mats['bronze'], col=col)

    def build_curtain_panel(name, y_start, y_end):
        bm = bmesh.new()
        nx_seg = 28
        nz_seg = 16
        z_bot, z_top = 0.02, rod_z - 0.02
        verts_grid = []
        for iz in range(nz_seg + 1):
            tz = iz / nz_seg
            z = z_bot + tz * (z_top - z_bot)
            row = []
            for ix in range(nx_seg + 1):
                tx = ix / nx_seg
                y = y_start + tx * (y_end - y_start)
                amp = 0.042 * (0.65 + 0.45 * (1.0 - tz))
                pleat = math.sin(tx * 7.5 * math.pi) * amp
                drape = 0.015 * math.sin(tz * math.pi) * math.cos(tx * 3.0 * math.pi)
                x = rod_x + pleat + drape
                row.append(bm.verts.new((x, y, z)))
            verts_grid.append(row)
        for iz in range(nz_seg):
            for ix in range(nx_seg):
                bm.faces.new((
                    verts_grid[iz][ix],
                    verts_grid[iz][ix + 1],
                    verts_grid[iz + 1][ix + 1],
                    verts_grid[iz + 1][ix],
                ))
        obj = make_obj(name, bm, mat=mats['curtain'], col=col, smooth=True)
        mod = obj.modifiers.new("Solidify", 'SOLIDIFY')
        mod.thickness = 0.005
        return obj

    build_curtain_panel("Curtain_South", win_y0 - 0.28, win_y0 + 0.30)
    build_curtain_panel("Curtain_North", win_y1 - 0.30, win_y1 + 0.28)


# ==============================================================================
# 4. HERO FURNITURE
# ==============================================================================

def build_rug(mats):
    col = "Furniture"
    # Outer darker woven border + inner greige wool field (no Z-fighting)
    make_box("Area_Rug_Border", (3.55, 2.58, 0.012),
             loc=(-0.20, -0.05, 0.006), bevel=0.005, segs=2, mat=mats['rug_border'], col=col)
    make_box("Area_Rug", (3.34, 2.38, 0.014),
             loc=(-0.20, -0.05, 0.007), bevel=0.005, segs=2, mat=mats['rug'], col=col)


def build_sofa(mats):
    col = "Furniture"
    cx, cy = -0.40, -1.08  # Faces +Y (North)
    w, d = 2.44, 0.96
    arm_w = 0.20

    # Recessed Walnut Legs (Z = 0.0 to 0.11)
    leg_h = 0.11
    for lx in (-w * 0.44, -0.25, 0.25, w * 0.44):
        for ly in (-d * 0.38, d * 0.38):
            make_cyl(f"Sofa_Leg_{lx:.2f}_{ly:.2f}", 0.022, 0.030, leg_h, segs=18,
                     loc=(cx + lx, cy + ly, leg_h * 0.5), mat=mats['walnut'], col=col)

    # Walnut Plinth Rail (Z = 0.10 to 0.16)
    make_box("Sofa_Plinth", (w - 0.04, d - 0.04, 0.06),
             loc=(cx, cy, 0.13), bevel=0.008, mat=mats['walnut'], col=col)

    # Upholstered Lower Deck (Z = 0.16 to 0.28)
    make_box("Sofa_Deck", (w, d, 0.12),
             loc=(cx, cy, 0.22), bevel=0.024, segs=3, mat=mats['boucle'], col=col)

    # Left & Right Sculpted Armrests (Z = 0.28 to 0.62, cleanly above Deck, no coplanar overlap)
    for side, sx in (("L", -w * 0.5 + arm_w * 0.5), ("R", w * 0.5 - arm_w * 0.5)):
        make_box(f"Sofa_Arm_{side}", (arm_w, d - 0.02, 0.36),
                 loc=(cx + sx, cy, 0.45), bevel=0.052, segs=3, mat=mats['boucle'], col=col)

    # Backrest Frame tucked cleanly between Armrests (zero coplanar faces!)
    inner_w = w - 2.0 * arm_w
    make_box("Sofa_BackFrame", (inner_w + 0.02, 0.19, 0.46),
             loc=(cx, cy - d * 0.5 + 0.105, 0.50), bevel=0.044, segs=3, mat=mats['boucle'], col=col)

    # 3 Plump Seat Cushions (Z = 0.28 to 0.44)
    cw = inner_w / 3.0 - 0.008
    for i in range(3):
        px = cx - inner_w * 0.5 + (i + 0.5) * (inner_w / 3.0)
        make_cushion(f"Sofa_SeatCushion_{i}", (cw, 0.74, 0.155), puff=0.028, bevel=0.042,
                     loc=(px, cy + 0.085, 0.358), mat=mats['boucle'], col=col)

    # 3 Plush Back Cushions
    for i in range(3):
        px = cx - inner_w * 0.5 + (i + 0.5) * (inner_w / 3.0)
        make_cushion(f"Sofa_BackCushion_{i}", (cw - 0.01, 0.19, 0.40), puff=0.032, bevel=0.050,
                     loc=(px, cy - 0.265, 0.595), rot=(math.radians(-14), 0, 0),
                     mat=mats['boucle'], col=col)

    # 4 Layered Accent Throw Pillows
    pillows = [
        ("Pillow_Terra_L", (0.44, 0.14, 0.40), (cx - 0.76, cy - 0.11, 0.58),
         (math.radians(-18), math.radians(6), math.radians(24)), mats['terracotta']),
        ("Pillow_Sage_L", (0.38, 0.13, 0.34), (cx - 0.48, cy - 0.05, 0.55),
         (math.radians(-22), math.radians(-4), math.radians(10)), mats['sage']),
        ("Pillow_Ochre_R", (0.43, 0.14, 0.39), (cx + 0.74, cy - 0.11, 0.57),
         (math.radians(-16), math.radians(-8), math.radians(-22)), mats['ochre']),
        ("Pillow_Terra_R", (0.36, 0.12, 0.30), (cx + 0.46, cy - 0.07, 0.53),
         (math.radians(-20), math.radians(5), math.radians(-8)), mats['terracotta']),
    ]
    for pname, psize, ploc, prot, pmat in pillows:
        make_cushion(pname, psize, puff=0.035, bevel=0.045, loc=ploc, rot=prot, mat=pmat, col=col)

    # Folded Throw Blanket Draped Over Right Armrest
    bm = bmesh.new()
    pts = [
        (cx + w * 0.5 - 0.24, cy + 0.08, 0.445),
        (cx + w * 0.5 - 0.18, cy + 0.08, 0.642),
        (cx + w * 0.5 - 0.02, cy + 0.08, 0.644),
        (cx + w * 0.5 + 0.022, cy + 0.08, 0.55),
        (cx + w * 0.5 + 0.026, cy + 0.08, 0.26),
    ]
    w_throw = 0.46
    rows = []
    for p in pts:
        row = []
        for j in range(7):
            ty = (j / 6.0 - 0.5) * w_throw
            ripple = 0.008 * math.sin(j * 1.4)
            row.append(bm.verts.new((p[0] + ripple, p[1] + ty, p[2] + ripple * 0.4)))
        rows.append(row)
    for i in range(len(rows) - 1):
        for j in range(6):
            bm.faces.new((rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]))
    throw_obj = make_obj("Sofa_Throw", bm, mat=mats['throw'], col=col, smooth=True)
    mod_sub = throw_obj.modifiers.new("Subsurf", 'SUBSURF')
    mod_sub.levels = 2
    mod_sub.render_levels = 2
    mod_sol = throw_obj.modifiers.new("Solidify", 'SOLIDIFY')
    mod_sol.thickness = 0.016


def build_coffee_table(mats):
    col = "Furniture"
    cx, cy = -0.35, 0.18

    # Oval / Pill-Shaped Honed Travertine Top (Z = 0.345 to 0.390)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=56,
                          radius1=0.38, radius2=0.38, depth=0.045)
    bmesh.ops.scale(bm, vec=(1.68, 0.96, 1.0), verts=bm.verts)
    cap_edges = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-4]
    bmesh.ops.bevel(bm, geom=cap_edges, offset=0.010, segments=3, affect='EDGES', clamp_overlap=True)
    make_obj("CoffeeTable_Top", bm, mat=mats['travertine'], col=col, smooth=True, loc=(cx, cy, 0.3675))

    # Two Fluted Walnut Pedestal Columns (Z = 0.014 on rug to 0.345)
    ped_h = 0.335
    for side, px in (("L", cx - 0.36), ("R", cx + 0.36)):
        make_cyl(f"CoffeeTable_Ped_{side}", 0.135, 0.135, ped_h, segs=32,
                 loc=(px, cy, 0.012 + ped_h * 0.5), mat=mats['walnut'], col=col)
        n_ribs = 18
        for k in range(n_ribs):
            ang = 2.0 * math.pi * k / n_ribs
            rx = px + 0.138 * math.cos(ang)
            ry = cy + 0.138 * math.sin(ang)
            make_cyl(f"CoffeeTable_Rib_{side}_{k}", 0.012, 0.012, ped_h - 0.01, segs=10,
                     loc=(rx, ry, 0.012 + ped_h * 0.5), mat=mats['walnut'], col=col)


def build_lounge_chair(mats):
    col = "Furniture"
    # Positioned clearly in right midground so it is a star of the hero render!
    cx, cy = 1.28, 0.15
    yaw = math.radians(126)
    rot_m = Matrix.Rotation(yaw, 4, 'Z')
    trans_m = Matrix.Translation((cx, cy, 0.0)) @ rot_m

    def place(obj):
        obj.matrix_world = trans_m @ obj.matrix_world
        return obj

    # Angled Mid-Century Walnut Legs (strictly touching Z = 0.0)
    leg_specs = [
        ((-0.31, 0.28, 0.0), (-0.29, 0.24, 0.36)),
        ((0.31, 0.28, 0.0), (0.29, 0.24, 0.36)),
        ((-0.31, -0.34, 0.0), (-0.29, -0.22, 0.31)),
        ((0.31, -0.34, 0.0), (0.29, -0.22, 0.31)),
    ]
    for i, (p0, p1) in enumerate(leg_specs):
        v0, v1 = Vector(p0), Vector(p1)
        vec = v1 - v0
        mid = (v0 + v1) * 0.5
        q = Vector((0, 0, 1)).rotation_difference(vec.normalized())
        leg = make_cyl(f"Chair_Leg_{i}", 0.018, 0.024, vec.length, segs=18,
                       loc=mid, rot=q.to_euler(), mat=mats['walnut'], col=col)
        place(leg)

    # Side Frame Rails & Sculpted Armrests
    for side, sx in (("L", -0.30), ("R", 0.30)):
        rail = make_box(f"Chair_Rail_{side}", (0.036, 0.54, 0.042),
                        loc=(sx, 0.01, 0.33), rot=(math.radians(-7), 0, 0),
                        bevel=0.008, mat=mats['walnut'], col=col)
        place(rail)
        fp = make_cyl(f"Chair_ArmPostF_{side}", 0.016, 0.018, 0.23, segs=16,
                      loc=(sx, 0.23, 0.45), mat=mats['walnut'], col=col)
        place(fp)
        bp = make_cyl(f"Chair_ArmPostB_{side}", 0.016, 0.018, 0.44, segs=16,
                      loc=(sx, -0.25, 0.51), rot=(math.radians(-18), 0, 0), mat=mats['walnut'], col=col)
        place(bp)
        arm = make_box(f"Chair_Arm_{side}", (0.058, 0.56, 0.032),
                       loc=(sx, 0.0, 0.565), rot=(math.radians(-4), 0, 0),
                       bevel=0.012, mat=mats['walnut'], col=col)
        place(arm)

    for sy, sz in ((0.20, 0.33), (-0.20, 0.29)):
        st = make_box(f"Chair_Stretcher_{sy:.2f}", (0.58, 0.036, 0.038),
                      loc=(0.0, sy, sz), bevel=0.006, mat=mats['walnut'], col=col)
        place(st)

    # Cognac Leather Seat & Backrest Cushions
    seat = make_cushion("Chair_Seat", (0.56, 0.56, 0.115), puff=0.022, bevel=0.034,
                        loc=(0.0, 0.03, 0.405), rot=(math.radians(-7), 0, 0),
                        mat=mats['leather'], col=col)
    place(seat)
    back = make_cushion("Chair_Back", (0.56, 0.11, 0.44), puff=0.022, bevel=0.034,
                        loc=(0.0, -0.25, 0.62), rot=(math.radians(-18), 0, 0),
                        mat=mats['leather'], col=col)
    place(back)


def build_side_table(mats):
    col = "Furniture"
    cx, cy = 1.78, -0.55
    # Round Honed Travertine Top (Z = 0.485 to 0.520)
    make_cyl("SideTable_Top", 0.23, 0.23, 0.035, segs=40,
             loc=(cx, cy, 0.5025), bevel=0.006, mat=mats['travertine'], col=col)
    # Walnut Cylindrical Base + Brass Collar (Z = 0.0 to 0.485)
    make_cyl("SideTable_Stem", 0.095, 0.068, 0.465, segs=32,
             loc=(cx, cy, 0.2325), mat=mats['walnut'], col=col)
    make_cyl("SideTable_Collar", 0.072, 0.072, 0.022, segs=32,
             loc=(cx, cy, 0.474), mat=mats['brass'], col=col)


def build_media_console(mats):
    col = "Furniture"
    cx, cy = -0.25, 2.02
    w, d, h = 2.24, 0.46, 0.50
    t = 0.028

    # 5 Tapered Walnut Legs (Z = 0.0 to 0.14)
    leg_h = 0.14
    for lx in (-w * 0.45, 0.0, w * 0.45):
        for ly in (-d * 0.36, d * 0.36):
            if lx == 0.0 and ly > 0:
                continue
            make_cyl(f"Console_Leg_{lx:.2f}_{ly:.2f}", 0.015, 0.024, leg_h, segs=16,
                     loc=(cx + lx, cy + ly, leg_h * 0.5), mat=mats['walnut'], col=col)

    # True Open-Bay Carcass: Top, Bottom, Back, Left/Right Closed Cabinets + Recessed Open Center
    make_box("Console_Top", (w, d, t), loc=(cx, cy, 0.50 - t * 0.5),
             bevel=0.005, mat=mats['walnut'], col=col)
    make_box("Console_Bottom", (w, d, t), loc=(cx, cy, 0.14 + t * 0.5),
             bevel=0.005, mat=mats['walnut'], col=col)
    make_box("Console_Back", (w - 0.02, 0.018, 0.36 - 2 * t),
             loc=(cx, cy + d * 0.5 - 0.009, 0.32), mat=mats['felt'], col=col, smooth=False)

    # Left & Right Side Cabinets
    cab_w = 0.74
    for side, dx in (("L", -0.75), ("R", 0.75)):
        make_box(f"Console_Cab_{side}", (cab_w, d - 0.02, 0.36 - 2 * t),
                 loc=(cx + dx, cy + 0.01, 0.32), bevel=0.004, mat=mats['walnut'], col=col)
        # Fluted Front Door
        door_w = 0.72
        make_box(f"Console_Door_{side}", (door_w, 0.020, 0.304),
                 loc=(cx + dx, cy - d * 0.5 + 0.006, 0.32), bevel=0.003, mat=mats['walnut'], col=col)
        for k in range(15):
            rx = cx + dx - door_w * 0.46 + k * (door_w * 0.92 / 14.0)
            make_box(f"Console_Flute_{side}_{k}", (0.018, 0.010, 0.288),
                     loc=(rx, cy - d * 0.5 - 0.008, 0.32), bevel=0.003, mat=mats['walnut'], col=col)
        px = cx + dx + (0.28 if side == "L" else -0.28)
        make_cyl(f"Console_Handle_{side}", 0.006, 0.006, 0.11, segs=12,
                 loc=(px, cy - d * 0.5 - 0.022, 0.32), mat=mats['brass'], col=col)

    # Recessed Center Shelf & Media Receiver / Art Books inside Open Bay
    make_box("Console_MidShelf", (0.74, d - 0.05, 0.022), loc=(cx, cy + 0.01, 0.31),
             bevel=0.003, mat=mats['walnut'], col=col)
    make_box("Console_Amp", (0.42, 0.28, 0.065), loc=(cx - 0.10, cy + 0.02, 0.321 + 0.0325),
             bevel=0.004, mat=mats['black_metal'], col=col)
    make_box("Console_BayBook1", (0.24, 0.18, 0.026), loc=(cx + 0.16, cy - 0.02, 0.168 + 0.013),
             bevel=0.003, mat=mats['book_cream'], col="Decor")
    make_box("Console_BayBook2", (0.21, 0.16, 0.024), loc=(cx + 0.16, cy - 0.02, 0.168 + 0.038),
             bevel=0.003, mat=mats['book_terra'], col="Decor")

    # Minimalist Soundbar on Console Top (Z = 0.50 to 0.555)
    make_box("Soundbar", (0.86, 0.09, 0.055), loc=(cx, cy - 0.04, 0.5275),
             bevel=0.010, mat=mats['black_metal'], col=col)

    # Slim Frame TV Mounted on Slat Wall (Z = 0.95 to 1.73)
    tv_w, tv_h = 1.38, 0.78
    tv_y = 2.24
    tv_z = 1.34
    make_box("TV_Frame", (tv_w, 0.032, tv_h), loc=(cx, tv_y, tv_z),
             bevel=0.004, mat=mats['oak_warm'], col=col)
    make_box("TV_Bezel", (tv_w - 0.03, 0.034, tv_h - 0.03), loc=(cx, tv_y - 0.002, tv_z),
             mat=mats['black_metal'], col=col, smooth=False)
    make_box("TV_Screen", (tv_w - 0.06, 0.010, tv_h - 0.06), loc=(cx, tv_y - 0.018, tv_z),
             mat=mats['tv_art'], col=col, smooth=False)


def build_bookcase(mats):
    col = "Furniture"
    cx, cy = 1.92, 2.08
    w, d, h = 1.18, 0.38, 2.42
    t = 0.032

    make_box("Bookcase_Back", (w - 0.02, 0.016, h - 0.02),
             loc=(cx, cy + d * 0.5 - 0.008, h * 0.5), mat=mats['plaster'], col=col, smooth=False)
    make_box("Bookcase_Side_L", (t, d, h), loc=(cx - w * 0.5 + t * 0.5, cy, h * 0.5),
             bevel=0.004, mat=mats['walnut'], col=col)
    make_box("Bookcase_Side_R", (t, d, h), loc=(cx + w * 0.5 - t * 0.5, cy, h * 0.5),
             bevel=0.004, mat=mats['walnut'], col=col)
    make_box("Bookcase_Top", (w, d, t), loc=(cx, cy, h - t * 0.5),
             bevel=0.004, mat=mats['walnut'], col=col)
    make_box("Bookcase_Base", (w, d, 0.08), loc=(cx, cy, 0.04),
             bevel=0.004, mat=mats['walnut'], col=col)

    make_box("Bookcase_CabTop", (w - 2 * t, d, t), loc=(cx, cy, 0.62), mat=mats['walnut'], col=col)
    for side, dx in (("L", -0.275), ("R", 0.275)):
        make_box(f"Bookcase_Door_{side}", (0.54, 0.022, 0.52),
                 loc=(cx + dx, cy - d * 0.5 + 0.012, 0.35), bevel=0.004, mat=mats['walnut'], col=col)
        make_cyl(f"Bookcase_Knob_{side}", 0.012, 0.012, 0.018, segs=16,
                 loc=(cx + dx + (0.21 if side == "L" else -0.21), cy - d * 0.5 - 0.010, 0.48),
                 rot=(math.pi * 0.5, 0, 0), mat=mats['brass'], col=col)

    shelf_zs = [1.04, 1.46, 1.88]
    for idx, sz in enumerate(shelf_zs):
        make_box(f"Bookcase_Shelf_{idx}", (w - 2 * t, d - 0.01, t),
                 loc=(cx, cy + 0.005, sz), bevel=0.003, mat=mats['walnut'], col=col)
        make_box(f"Bookcase_LED_{idx}", (w - 0.14, 0.012, 0.006),
                 loc=(cx, cy + d * 0.5 - 0.05, sz - t * 0.5 - 0.003),
                 mat=mats['led_strip'], col=col, smooth=False)

    book_mats = [mats['book_cream'], mats['book_terra'], mats['book_olive'],
                 mats['book_navy'], mats['book_charcoal'], mats['book_ochre']]

    def add_book_row(x_start, y_pos, z_base, count, lean_last=False):
        x = x_start
        for i in range(count):
            bw = random.uniform(0.026, 0.044)
            bh = random.uniform(0.20, 0.29)
            bd = random.uniform(0.16, 0.21)
            m = book_mats[(i + int(z_base * 10)) % len(book_mats)]
            rot = (0, math.radians(-12), 0) if (lean_last and i == count - 1) else (0, 0, 0)
            make_box(f"Book_{z_base:.2f}_{x:.2f}_{i}", (bw, bd, bh),
                     loc=(x + bw * 0.5 + (0.02 if lean_last and i == count - 1 else 0),
                          y_pos, z_base + bh * 0.5),
                     rot=rot, bevel=0.003, mat=m, col="Decor")
            x += bw + 0.004

    add_book_row(cx - 0.50, cy, 0.636, 9, lean_last=True)
    make_lathe("Shelf0_Vase", [(0.055, 0.0), (0.088, 0.09), (0.068, 0.21), (0.040, 0.26), (0.046, 0.28)],
               loc=(cx + 0.24, cy, 0.636), mat=mats['ceramic_cream'], col="Decor")

    make_lathe("Shelf1_Bowl", [(0.05, 0.0), (0.11, 0.06), (0.125, 0.11), (0.115, 0.115)],
               loc=(cx - 0.28, cy, 1.056), mat=mats['ceramic_clay'], col="Decor")
    add_book_row(cx + 0.04, cy, 1.056, 10)

    add_book_row(cx - 0.48, cy, 1.476, 8)
    for k, (bm_k, bw_k) in enumerate([(mats['book_cream'], 0.26), (mats['book_olive'], 0.23), (mats['book_terra'], 0.20)]):
        make_box(f"Shelf2_HBook_{k}", (bw_k, 0.18, 0.032),
                 loc=(cx + 0.22, cy, 1.476 + 0.016 + k * 0.033), bevel=0.003, mat=bm_k, col="Decor")
    bm_s = bmesh.new()
    bmesh.ops.create_uvsphere(bm_s, u_segments=24, v_segments=16, radius=0.055)
    make_obj("Shelf2_Sphere", bm_s, mat=mats['brass'], col="Decor", loc=(cx + 0.22, cy, 1.476 + 0.099 + 0.055))

    make_lathe("Shelf3_VaseA", [(0.05, 0.0), (0.095, 0.11), (0.042, 0.24), (0.048, 0.28)],
               loc=(cx - 0.26, cy, 1.896), mat=mats['ceramic_sage'], col="Decor")
    make_lathe("Shelf3_VaseB", [(0.045, 0.0), (0.075, 0.08), (0.060, 0.17), (0.032, 0.20)],
               loc=(cx - 0.04, cy + 0.02, 1.896), mat=mats['ceramic_charcoal'], col="Decor")
    add_book_row(cx + 0.14, cy, 1.896, 7)


# ==============================================================================
# 5. LIGHTING FIXTURES, PLANTS, WALL ART & TABLETOP DECOR
# ==============================================================================

def build_lamps(mats):
    col = "Lighting"

    # 1. Brushed Brass Arc Floor Lamp (SW window corner arcing over sofa)
    bx, by = -2.18, -1.28
    make_cyl("ArcLamp_Base", 0.18, 0.17, 0.045, segs=36,
             loc=(bx, by, 0.0225), bevel=0.006, mat=mats['travertine'], col=col)
    make_cyl("ArcLamp_Collar", 0.028, 0.024, 0.05, segs=20,
             loc=(bx, by, 0.068), mat=mats['brass'], col=col)

    arc_pts = [
        (bx, by, 0.06),
        (bx, by, 1.15),
        (bx + 0.08, by + 0.06, 1.88),
        (bx + 0.42, by + 0.24, 2.18),
        (bx + 0.80, by + 0.42, 2.02),
        (bx + 0.86, by + 0.45, 1.86),
    ]
    make_curve_tube("ArcLamp_Stem", arc_pts, radius=0.011, mat=mats['brass'], col=col, res=24)

    sx, sy, sz = bx + 0.86, by + 0.45, 1.73
    make_cyl("ArcLamp_Shade", 0.22, 0.18, 0.24, segs=44,
             loc=(sx, sy, sz), cap=False, mat=mats['lampshade'], col=col)
    bm_b = bmesh.new()
    bmesh.ops.create_uvsphere(bm_b, u_segments=20, v_segments=14, radius=0.045)
    make_obj("ArcLamp_Bulb", bm_b, mat=mats['opal_glow'], col=col, loc=(sx, sy, sz + 0.01))

    # 2. Smooth Sculpted Opal Glass Mushroom Table Lamp on Side Table (Z = 0.520)
    tx, ty, tz = 1.78, -0.55, 0.520
    make_cyl("TableLamp_Base", 0.065, 0.048, 0.14, segs=36,
             loc=(tx, ty, tz + 0.07), bevel=0.005, mat=mats['brass'], col=col)
    # High-resolution smooth dome profile
    dome_profile = [
        (0.052, 0.000), (0.115, 0.006), (0.148, 0.022), (0.158, 0.045),
        (0.156, 0.072), (0.145, 0.098), (0.125, 0.124), (0.098, 0.146),
        (0.066, 0.163), (0.032, 0.173), (0.004, 0.177),
    ]
    make_lathe("TableLamp_Shade", dome_profile, segs=48,
               loc=(tx, ty, tz + 0.135), mat=mats['opal_glow'], col=col, close_bot=True, close_top=True)


def build_indoor_trees(mats):
    col = "Plants"

    # 1. Lush Potted Indoor Olive / Ficus Tree in Sunlit NW Corner
    px, py = -2.18, 1.62
    make_lathe("Planter_Main", [
        (0.15, 0.0), (0.21, 0.16), (0.22, 0.32), (0.195, 0.42), (0.175, 0.42), (0.175, 0.36)
    ], segs=36, loc=(px, py, 0.0), mat=mats['ceramic_cream'], col=col)
    make_cyl("Planter_Soil", 0.18, 0.18, 0.03, segs=24,
             loc=(px, py, 0.36), mat=mats['soil'], col=col)

    trunk_pts = [
        (px, py, 0.35),
        (px + 0.03, py - 0.02, 0.72),
        (px - 0.02, py + 0.03, 1.12),
        (px + 0.02, py + 0.01, 1.48),
    ]
    make_curve_tube("Tree_Trunk", trunk_pts, radius=0.024, mat=mats['bark'], col=col)

    branch_tips = [
        (px + 0.32, py - 0.22, 1.72),
        (px - 0.26, py - 0.20, 1.62),
        (px + 0.26, py + 0.24, 1.84),
        (px - 0.20, py + 0.22, 1.78),
        (px + 0.04, py - 0.04, 1.98),
        (px + 0.35, py + 0.04, 1.38),
        (px - 0.28, py + 0.02, 1.28),
        (px + 0.14, py - 0.28, 1.46),
        (px - 0.10, py + 0.26, 1.52),
    ]
    for bi, tip in enumerate(branch_tips):
        z_start = 0.92 + (bi % 3) * 0.22
        b_pts = [
            (px, py, z_start),
            ((px + tip[0]) * 0.5, (py + tip[1]) * 0.5, (z_start + tip[2]) * 0.52),
            tip,
        ]
        make_curve_tube(f"Tree_Branch_{bi}", b_pts, radius=0.010, mat=mats['bark'], col=col, res=10)

    bm_leaves = bmesh.new()
    for bi, tip in enumerate(branch_tips):
        tvec = Vector(tip)
        for li in range(36):
            off = Vector((
                random.uniform(-0.22, 0.22),
                random.uniform(-0.22, 0.22),
                random.uniform(-0.16, 0.18),
            ))
            pos = tvec + off
            yaw = random.uniform(0, 2.0 * math.pi)
            pitch = random.uniform(-0.65, 0.65)
            roll = random.uniform(-0.4, 0.4)
            scale_l = random.uniform(0.070, 0.115)
            rot_m = Euler((pitch, roll, yaw)).to_matrix().to_4x4()
            local_pts = [
                Vector((0.0, 0.0, 0.0)),
                Vector((scale_l * 0.42, scale_l * 0.38, scale_l * 0.08)),
                Vector((scale_l, 0.0, -scale_l * 0.05)),
                Vector((scale_l * 0.42, -scale_l * 0.38, scale_l * 0.08)),
            ]
            vs = [bm_leaves.verts.new(pos + (rot_m @ p)) for p in local_pts]
            bm_leaves.faces.new(vs)
    make_obj("Tree_Foliage", bm_leaves, mat=mats['leaf'], col=col, smooth=True)

    # 2. Small Architectural Snake Plant on Console Right Edge (Z = 0.50)
    sx, sy, sz = 0.68, 2.02, 0.50
    make_lathe("Console_Pot", [(0.055, 0.0), (0.075, 0.08), (0.072, 0.14), (0.062, 0.14)],
               segs=24, loc=(sx, sy, sz), mat=mats['ceramic_clay'], col=col)
    bm_sp = bmesh.new()
    for k in range(10):
        ang = 2.0 * math.pi * k / 10.0 + random.uniform(-0.15, 0.15)
        h_leaf = random.uniform(0.18, 0.30)
        r_off = random.uniform(0.01, 0.035)
        base = Vector((sx + r_off * math.cos(ang), sy + r_off * math.sin(ang), sz + 0.11))
        rot_m = Matrix.Rotation(ang, 4, 'Z') @ Matrix.Rotation(random.uniform(-0.12, 0.12), 4, 'X')
        pts = [
            Vector((-0.014, 0, 0)), Vector((0.014, 0, 0)),
            Vector((0.018, 0.01, h_leaf * 0.55)), Vector((-0.018, 0.01, h_leaf * 0.55)),
            Vector((0.0, 0.018, h_leaf)),
        ]
        vs = [bm_sp.verts.new(base + (rot_m @ p)) for p in pts]
        bm_sp.faces.new((vs[0], vs[1], vs[2], vs[3]))
        bm_sp.faces.new((vs[3], vs[2], vs[4]))
    make_obj("Console_SnakePlant", bm_sp, mat=mats['leaf'], col=col, smooth=True)


def build_wall_art_and_decor(mats):
    col = "Decor"

    # 1. Framed Mid-Century / Japandi Tactile Relief Art on North Wall (X = -2.18, Y = 2.275)
    ax, ay, az = -2.18, 2.275, 1.56
    aw, ah = 0.72, 0.96
    make_box("WallArt_Frame", (aw + 0.048, 0.038, ah + 0.048), loc=(ax, ay, az),
             bevel=0.004, mat=mats['oak_warm'], col=col)
    make_box("WallArt_Mat", (aw, 0.020, ah), loc=(ax, ay - 0.014, az),
             mat=mats['paper'], col=col, smooth=False)
    make_box("WallArt_Canvas", (aw - 0.10, 0.012, ah - 0.10), loc=(ax, ay - 0.022, az),
             mat=mats['art_bg'], col=col, smooth=False)

    # Sculpted 3D Minimalist Geometric Relief Shapes on Canvas (Zero Zebra Stripes!)
    # Terracotta Arch
    make_box("Art_ArchBase", (0.28, 0.006, 0.36), loc=(ax - 0.06, ay - 0.030, az - 0.12),
             bevel=0.002, mat=mats['art_terra'], col=col)
    make_cyl("Art_ArchTop", 0.14, 0.14, 0.006, segs=32,
             loc=(ax - 0.06, ay - 0.030, az + 0.06), rot=(math.pi * 0.5, 0, 0),
             mat=mats['art_terra'], col=col)
    # Warm Ochre Sun Disc
    make_cyl("Art_OchreDisc", 0.115, 0.115, 0.007, segs=32,
             loc=(ax + 0.10, ay - 0.032, az + 0.18), rot=(math.pi * 0.5, 0, 0),
             mat=mats['art_ochre'], col=col)
    # Charcoal Architectural Accent Bar
    make_box("Art_CharcoalLine", (0.34, 0.008, 0.026), loc=(ax + 0.02, ay - 0.034, az - 0.22),
             mat=mats['art_charcoal'], col=col)

    # Brass Picture Light Above Canvas
    make_box("ArtLight_Back", (0.08, 0.025, 0.04), loc=(ax, ay + 0.005, az + ah * 0.5 + 0.09),
             mat=mats['brass'], col=col)
    make_cyl("ArtLight_Bar", 0.012, 0.012, 0.36, segs=18,
             loc=(ax, ay - 0.14, az + ah * 0.5 + 0.11), rot=(0, math.pi * 0.5, 0),
             mat=mats['brass'], col=col)
    make_cyl("ArtLight_Arm", 0.006, 0.006, 0.15, segs=12,
             loc=(ax, ay - 0.07, az + ah * 0.5 + 0.10), rot=(math.pi * 0.5, 0, 0),
             mat=mats['brass'], col=col)

    # 2. Coffee Table Styling (All resting cleanly on Z = 0.390, centered around (-0.35, 0.18))
    tz = 0.390
    make_box("CT_Tray_Base", (0.38, 0.26, 0.014), loc=(-0.59, 0.20, tz + 0.007),
             bevel=0.004, mat=mats['walnut'], col=col)
    for rx, ry, sx, sy in (
        (-0.59, 0.325, 0.38, 0.012), (-0.59, 0.075, 0.38, 0.012),
        (-0.775, 0.20, 0.012, 0.26), (-0.405, 0.20, 0.012, 0.26),
    ):
        make_box(f"CT_TrayRim_{rx:.2f}_{ry:.2f}", (sx, sy, 0.026),
                 loc=(rx, ry, tz + 0.020), bevel=0.002, mat=mats['walnut'], col=col)

    tray_z = tz + 0.014
    make_lathe("CT_Teapot", [
        (0.048, 0.0), (0.068, 0.035), (0.062, 0.085), (0.040, 0.105), (0.044, 0.118), (0.012, 0.128)
    ], segs=28, loc=(-0.64, 0.21, tray_z), mat=mats['ceramic_charcoal'], col=col, close_top=True)
    for ci, (cx_c, cy_c) in enumerate([(-0.50, 0.25), (-0.49, 0.14)]):
        make_lathe(f"CT_Cup_{ci}", [(0.024, 0.0), (0.032, 0.025), (0.034, 0.052), (0.030, 0.052)],
                   segs=22, loc=(cx_c, cy_c, tray_z), mat=mats['ceramic_cream'], col=col)

    make_box("CT_Book1", (0.28, 0.22, 0.028), loc=(-0.10, 0.14, tz + 0.014),
             rot=(0, 0, math.radians(-8)), bevel=0.003, mat=mats['book_cream'], col=col)
    make_box("CT_Book2", (0.24, 0.19, 0.024), loc=(-0.09, 0.14, tz + 0.040),
             rot=(0, 0, math.radians(4)), bevel=0.003, mat=mats['book_terra'], col=col)
    make_cyl("CT_Candle", 0.036, 0.038, 0.065, segs=24,
             loc=(-0.09, 0.14, tz + 0.052 + 0.0325), bevel=0.004, mat=mats['brass'], col=col)

    make_lathe("CT_Vase", [
        (0.045, 0.0), (0.082, 0.06), (0.075, 0.14), (0.036, 0.21), (0.042, 0.24)
    ], segs=30, loc=(0.13, 0.26, tz), mat=mats['ceramic_sage'], col=col)

    # 3. Media Console Left-Side Decor (Z = 0.500)
    cz = 0.500
    make_lathe("Console_Vase", [
        (0.052, 0.0), (0.098, 0.10), (0.080, 0.20), (0.040, 0.27), (0.046, 0.30)
    ], segs=32, loc=(-1.05, 2.02, cz), mat=mats['ceramic_cream'], col=col)
    make_box("Console_Book1", (0.26, 0.20, 0.028), loc=(-0.82, 2.00, cz + 0.014),
             rot=(0, 0, math.radians(6)), bevel=0.003, mat=mats['book_olive'], col=col)
    make_box("Console_Book2", (0.22, 0.17, 0.024), loc=(-0.82, 2.00, cz + 0.040),
             rot=(0, 0, math.radians(-3)), bevel=0.003, mat=mats['book_ochre'], col=col)


# ==============================================================================
# 6. LIGHTING, WORLD, CAMERA & RENDER SETTINGS
# ==============================================================================

def setup_lighting_and_camera():
    scene = bpy.context.scene

    # World: Warm Golden-Hour Sky visible through window, controlled low-intensity ambient
    # so the open architectural cutaway never washes out interior light & shadow depth!
    world = bpy.data.worlds.new("LivingRoom_World")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    out.location = (500, 0)

    sky = nt.nodes.new('ShaderNodeTexSky')
    sky.location = (-360, 0)
    sky.sky_type = 'NISHITA'
    sky.sun_disc = False
    sky.sun_elevation = math.radians(18)
    sky.sun_rotation = math.radians(-112)
    sky.air_density = 1.4
    sky.dust_density = 1.8

    bg_cam = nt.nodes.new('ShaderNodeBackground')
    bg_cam.location = (0, 120)
    bg_cam.inputs['Strength'].default_value = 0.26  # Bright, warm golden sky seen through window
    nt.links.new(sky.outputs['Color'], bg_cam.inputs['Color'])

    bg_amb = nt.nodes.new('ShaderNodeBackground')
    bg_amb.location = (0, -80)
    bg_amb.inputs['Strength'].default_value = 0.045  # Sheltered ambient fill (preserves rich shadows!)
    nt.links.new(sky.outputs['Color'], bg_amb.inputs['Color'])

    lp = nt.nodes.new('ShaderNodeLightPath')
    lp.location = (0, 280)
    mix_bg = nt.nodes.new('ShaderNodeMixShader')
    mix_bg.location = (260, 40)
    nt.links.new(lp.outputs['Is Camera Ray'], mix_bg.inputs['Fac'])
    nt.links.new(bg_amb.outputs['Background'], mix_bg.inputs[1])
    nt.links.new(bg_cam.outputs['Background'], mix_bg.inputs[2])
    nt.links.new(mix_bg.outputs['Shader'], out.inputs['Surface'])

    col = "Lighting"

    def add_light(name, ltype, loc, rot=(0, 0, 0), energy=100, color=(1, 1, 1),
                  size=1.0, size_y=None, angle=None):
        ld = bpy.data.lights.new(name=name, type=ltype)
        ld.energy = energy
        ld.color = color
        if ltype == 'AREA':
            if size_y is not None:
                ld.shape = 'RECTANGLE'
                ld.size = size
                ld.size_y = size_y
            else:
                ld.shape = 'DISK'
                ld.size = size
        elif ltype == 'SUN' and angle is not None:
            ld.angle = angle
        elif ltype == 'POINT':
            ld.shadow_soft_size = size
        obj = bpy.data.objects.new(name, ld)
        obj.location = loc
        obj.rotation_euler = rot
        link_obj(obj, col)
        return obj

    # 1. Warm Golden-Hour Sun Streaming Through West Window
    add_light("Key_Sun", 'SUN', loc=(-4.5, -0.5, 3.8),
              rot=(math.radians(62), math.radians(10), math.radians(-70)),
              energy=2.4, color=(1.0, 0.80, 0.56), angle=math.radians(2.2))

    # 2. Cool-Neutral Sky Fill Outside West Window (creates warm/cool depth)
    add_light("Window_Fill", 'AREA', loc=(-3.35, 0.05, 1.55),
              rot=(0, math.radians(90), 0),
              energy=68.0, color=(0.86, 0.92, 1.0), size=2.1, size_y=2.6)

    # 3. Gentle Interior Bounce (keeps shadows soft without washing out room)
    add_light("Soft_Bounce", 'AREA', loc=(0.2, -0.1, 3.10),
              rot=(0, 0, 0),
              energy=18.0, color=(1.0, 0.92, 0.82), size=3.4, size_y=2.8)

    # 4. Warm Practical Accent Lamps (now clearly glowing against golden-hour shadows!)
    add_light("ArcLamp_Light", 'POINT', loc=(-1.32, -0.83, 1.66),
              energy=36.0, color=(1.0, 0.74, 0.44), size=0.14)
    add_light("TableLamp_Light", 'POINT', loc=(1.78, -0.55, 0.72),
              energy=28.0, color=(1.0, 0.72, 0.42), size=0.12)
    add_light("ArtLight_Spot", 'AREA', loc=(-2.18, 2.08, 2.12),
              rot=(math.radians(32), 0, 0),
              energy=14.0, color=(1.0, 0.78, 0.50), size=0.34, size_y=0.06)

    # Hero Camera (Framed to showcase ALL hero furniture including cognac lounge chair & side table)
    cam_data = bpy.data.cameras.new("Hero_Camera")
    cam_data.lens = 26.5
    cam_data.sensor_width = 36.0
    cam_data.dof.use_dof = True
    cam_data.dof.focus_distance = 4.6
    cam_data.dof.aperture_fstop = 8.0

    cam_obj = bpy.data.objects.new("Hero_Camera", cam_data)
    cam_pos = Vector((3.18, -2.85, 1.52))
    target = Vector((-0.22, 0.35, 0.90))
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = (target - cam_pos).to_track_quat('-Z', 'Y').to_euler()
    link_obj(cam_obj, "Camera")
    scene.camera = cam_obj

    # Render & Color Management Settings (Cycles CPU + AgX)
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 96
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100

    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except Exception:
        pass
    scene.view_settings.exposure = -0.15


# ==============================================================================
# 7. MAIN ENTRY POINT
# ==============================================================================

def main():
    clear_scene()
    mats = build_materials()
    build_architecture(mats)
    build_rug(mats)
    build_sofa(mats)
    build_coffee_table(mats)
    build_lounge_chair(mats)
    build_side_table(mats)
    build_media_console(mats)
    build_bookcase(mats)
    build_lamps(mats)
    build_indoor_trees(mats)
    build_wall_art_and_decor(mats)
    setup_lighting_and_camera()


if __name__ == "__main__":
    main()
