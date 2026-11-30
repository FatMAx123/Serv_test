# ============================================================
#  SCRIPTS / TELEPORT-ZONE / TP_MESH.PY
#  Clean BMesh geometry, UV-atlas mapping, 3-LOD Draco GLB export,
#  and Blender Workbench multi-angle preview helpers for Teleport Zone.
# ============================================================
import json
import math
import os
import sys
import bpy
import bmesh
from contextlib import contextmanager
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OUT_DIR = os.path.join(ROOT, 'client', 'assets', 'props', 'teleport')
LAYOUT_PATH = os.path.join(HERE, 'atlas-layout.json')

with open(LAYOUT_PATH, 'r', encoding='utf-8') as _f:
    ATLASES = json.load(_f)

U_SPAN = 4.0  # meters per full horizontal UV repeat on strips
TEX_BASE = os.path.join(ROOT, 'client', 'assets', 'props', 'textures')

MAT_SPECS = {
    'tp_arch_atlas': {'roughness': 0.86, 'metallic': 0.05, 'img': 'tp_arch_atlas.webp'},
    'tp_mech_atlas': {'roughness': 0.42, 'metallic': 0.72, 'img': 'tp_mech_atlas.webp'},
    'tav_glow': {'roughness': 0.35, 'metallic': 0.0, 'emissive': (1.0, 0.72, 0.32), 'img': 'tav_glow.webp'},
}


def get_strip_v(atlas_name, strip_name, frac):
    st = ATLASES[atlas_name]['strips'][strip_name]
    f = max(0.02, min(0.98, frac))
    return st['v0'] + (st['v1'] - st['v0']) * f


def get_cell_uv(atlas_name, cell_name, fu, fv):
    if atlas_name == 'tav_glow' or cell_name == 'glow':
        return (0.2 + 0.6 * max(0.0, min(1.0, fu)), 0.2 + 0.6 * max(0.0, min(1.0, fv)))
    c = ATLASES[atlas_name]['cells'][cell_name]
    u = max(0.0, min(1.0, fu))
    v = max(0.0, min(1.0, fv))
    return (c['u0'] + (c['u1'] - c['u0']) * u, c['v0'] + (c['v1'] - c['v0']) * v)


def _norm(n):
    v = Vector(n)
    if v.length < 1e-8:
        return (0.0, 0.0, 1.0)
    v.normalize()
    return (v.x, v.y, v.z)


class MB:
    """Fast indexed polygon accumulator with stacked transforms & smooth groups."""
    def __init__(self, atlas='tp_arch_atlas'):
        self.atlas = atlas
        self.v = []
        self.uv = []
        self.f = []
        self.fn = []
        self.sm = []
        self.skey = []
        self.stack = [Matrix.Identity(4)]

    @property
    def M(self):
        return self.stack[-1]

    @contextmanager
    def xform(self, mat):
        self.stack.append(self.M @ mat)
        try:
            yield
        finally:
            self.stack.pop()

    def poly(self, pts, uvs, n=None, smooth=False, skey=None):
        if len(pts) < 3:
            return
        M = self.M
        tpts = [tuple(M @ Vector(p)) for p in pts]
        if n is None:
            e1 = Vector(tpts[1]) - Vector(tpts[0])
            e2 = Vector(tpts[2]) - Vector(tpts[0])
            nn = _norm(e1.cross(e2))
        else:
            RM = M.to_3x3()
            nn = _norm(RM @ Vector(n))
        # Ensure winding matches outward normal
        e1 = Vector(tpts[1]) - Vector(tpts[0])
        e2 = Vector(tpts[2]) - Vector(tpts[0])
        if e1.cross(e2).dot(Vector(nn)) < 0:
            tpts = list(reversed(tpts))
            uvs = list(reversed(uvs))
        i0 = len(self.v)
        self.v.extend(tpts)
        self.uv.extend(uvs)
        self.f.append(list(range(i0, i0 + len(tpts))))
        self.fn.append(nn)
        self.sm.append(bool(smooth))
        self.skey.append(skey or '')

    def tris(self):
        return sum(max(0, len(face) - 2) for face in self.f)

    def to_object(self, name, material):
        bm = bmesh.new()
        uv_layer = bm.loops.layers.uv.new('UVMap')
        verts = [bm.verts.new(p) for p in self.v]
        bm.verts.ensure_lookup_table()
        for f_idx, idx_list in enumerate(self.f):
            fverts = [verts[i] for i in idx_list]
            try:
                face = bm.faces.new(fverts)
            except ValueError:
                continue
            face.smooth = self.sm[f_idx]
            for loop, vi in zip(face.loops, idx_list):
                loop[uv_layer].uv = self.uv[vi]
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        mesh.materials.append(material)
        ob = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(ob)
        return ob


def T(x, y, z):
    return Matrix.Translation((x, y, z))


def R(axis, rad):
    return Matrix.Rotation(rad, 4, axis.upper())


def S(sx, sy=None, sz=None):
    if sy is None:
        sy = sx
    if sz is None:
        sz = sx
    return Matrix.Diagonal((sx, sy, sz, 1.0))


def cell_uv(mb, cell, fu, fv):
    return get_cell_uv(mb.atlas, cell, fu, fv)


def strip_uv(mb, strip, u_m, fv):
    return (u_m / U_SPAN, get_strip_v(mb.atlas, strip, fv))


def quad_cell(mb, pts, cell, n=None, smooth=False, skey=None):
    mb.poly(pts, [
        cell_uv(mb, cell, 0.05, 0.05),
        cell_uv(mb, cell, 0.95, 0.05),
        cell_uv(mb, cell, 0.95, 0.95),
        cell_uv(mb, cell, 0.05, 0.95),
    ], n=n, smooth=smooth, skey=skey)


def quad_cell_full(mb, pts, cell, n=None):
    mb.poly(pts, [
        cell_uv(mb, cell, 0.0, 0.0),
        cell_uv(mb, cell, 1.0, 0.0),
        cell_uv(mb, cell, 1.0, 1.0),
        cell_uv(mb, cell, 0.0, 1.0),
    ], n=n)


def decal(mb, center, right_dir, up_dir, w, h, cell, n=None):
    C = Vector(center)
    rx = Vector(right_dir).normalized() * (w * 0.5)
    ux = Vector(up_dir).normalized() * (h * 0.5)
    pts = [tuple(C - rx - ux), tuple(C + rx - ux), tuple(C + rx + ux), tuple(C - rx + ux)]
    quad_cell_full(mb, pts, cell, n=n)


def box_cell(mb, cx, cy, z0, sx, sy, sz, cell, top=True, bottom=True):
    hx, hy = sx * 0.5, sy * 0.5
    x0, x1, y0, y1, z1 = cx - hx, cx + hx, cy - hy, cy + hy, z0 + sz
    sides = [
        ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0)),
        ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0)),
        ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], (0, 1, 0)),
        ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], (-1, 0, 0)),
    ]
    for pts, n in sides:
        quad_cell(mb, pts, cell, n=n)
    if top:
        quad_cell(mb, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], cell, n=(0, 0, 1))
    if bottom:
        quad_cell(mb, [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], cell, n=(0, 0, -1))


def obox_cell(mb, center, ax, ay, az, hx, hy, hz, cell, skip=()):
    ax = Vector(ax).normalized()
    ay = Vector(ay).normalized()
    az = Vector(az).normalized()
    C = Vector(center)
    def P(i, j, k):
        return tuple(C + ax * (i * hx) + ay * (j * hy) + az * (k * hz))
    faces = {
        '-y': ([P(-1, -1, -1), P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1)], tuple(-ay)),
        '+y': ([P(1, 1, -1), P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1)], tuple(ay)),
        '-x': ([P(-1, 1, -1), P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1)], tuple(-ax)),
        '+x': ([P(1, -1, -1), P(1, 1, -1), P(1, 1, 1), P(1, -1, 1)], tuple(ax)),
        '+z': ([P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1)], tuple(az)),
        '-z': ([P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1), P(-1, -1, -1)], tuple(-az)),
    }
    for k, (pts, n) in faces.items():
        if k not in skip:
            quad_cell(mb, pts, cell, n=n)


def box_strip(mb, p0, p1, z0, z1, strip, n=None, u0=0.0):
    A, B = Vector(p0), Vector(p1)
    L = (B - A).length
    if L < 1e-5 or z1 <= z0 + 1e-5:
        return
    hm = ATLASES[mb.atlas]['strips'][strip]['heightM']
    max_h = max(0.35, hm * 0.90)
    zc = z0
    while zc < z1 - 1e-5:
        zn = min(z1, zc + max_h)
        v_top = min(0.96, 0.04 + (zn - zc) / hm * 0.92)
        mb.poly([(A.x, A.y, zc), (B.x, B.y, zc), (B.x, B.y, zn), (A.x, A.y, zn)], [
            strip_uv(mb, strip, u0, 0.04),
            strip_uv(mb, strip, u0 + L, 0.04),
            strip_uv(mb, strip, u0 + L, v_top),
            strip_uv(mb, strip, u0, v_top),
        ], n=n)
        zc = zn


def box_arch(mb, cx, cy, z0, sx, sy, sz, strip='stone_dark', top_cell=None, s_top=None):
    hx, hy = sx * 0.5, sy * 0.5
    x0, x1, y0, y1, z1 = cx - hx, cx + hx, cy - hy, cy + hy, z0 + sz
    u = 0.0
    for a, b, n in [((x0, y0), (x1, y0), (0, -1, 0)), ((x1, y0), (x1, y1), (1, 0, 0)),
                    ((x1, y1), (x0, y1), (0, 1, 0)), ((x0, y1), (x0, y0), (-1, 0, 0))]:
        box_strip(mb, a, b, z0, z1, strip, n=n, u0=u)
        u += math.hypot(b[0] - a[0], b[1] - a[1])
    if s_top:
        hm = ATLASES[mb.atlas]['strips'][s_top]['heightM']
        fv = min(0.95, 0.05 + sy / hm * 0.9)
        mb.poly([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], [
            strip_uv(mb, s_top, 0.0, 0.05),
            strip_uv(mb, s_top, sx, 0.05),
            strip_uv(mb, s_top, sx, fv),
            strip_uv(mb, s_top, 0.0, fv),
        ], n=(0, 0, 1))
    elif top_cell:
        quad_cell(mb, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], top_cell, n=(0, 0, 1))


def beam_pts(mb, a, b, w, h=None, up=(0, 0, 1), strip=None, cell=None):
    h = h or w
    A, B = Vector(a), Vector(b)
    d = B - A
    L = d.length
    if L < 1e-5:
        return
    ax = d / L
    U = Vector(up)
    ay = U.cross(ax)
    if ay.length < 1e-5:
        ay = Vector((0, 1, 0)).cross(ax)
    ay.normalize()
    az = ax.cross(ay).normalized()
    if strip:
        hw, hh = w * 0.5, h * 0.5
        def P(i, j, k):
            return tuple((A + B) * 0.5 + ax * (i * L * 0.5) + ay * (j * hw) + az * (k * hh))
        for p_list, nn in [
            ([P(-1, -1, -1), P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1)], tuple(-ay)),
            ([P(1, 1, -1), P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1)], tuple(ay)),
            ([P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1)], tuple(az)),
            ([P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1), P(-1, -1, -1)], tuple(-az)),
            ([P(-1, 1, -1), P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1)], tuple(-ax)),
            ([P(1, -1, -1), P(1, 1, -1), P(1, 1, 1), P(1, -1, 1)], tuple(ax)),
        ]:
            mb.poly(p_list, [
                strip_uv(mb, strip, 0.0, 0.1), strip_uv(mb, strip, L, 0.1),
                strip_uv(mb, strip, L, 0.85), strip_uv(mb, strip, 0.0, 0.85),
            ], n=nn)
    else:
        obox_cell(mb, (A + B) * 0.5, ax, ay, az, L * 0.5, w * 0.5, h * 0.5, cell or 'pal_iron')


def lathe(mb, prof, seg, cell=None, strip=None, cap_top=True, cap_bot=False, cap_cell=None, smooth=True, phase=0.0):
    acc = [0.0]
    for i in range(1, len(prof)):
        acc.append(acc[-1] + math.hypot(prof[i][0] - prof[i - 1][0], prof[i][1] - prof[i - 1][1]))
    tot = max(acc[-1], 1e-6)
    ring = [(math.cos(phase + 2 * math.pi * k / seg), math.sin(phase + 2 * math.pi * k / seg)) for k in range(seg + 1)]
    key = 'lt_%d' % len(mb.v)
    for i in range(len(prof) - 1):
        (ra, za), (rb, zb) = prof[i], prof[i + 1]
        if ra < 1e-6 and rb < 1e-6:
            continue
        fa, fb = acc[i] / tot, acc[i + 1] / tot
        for k in range(seg):
            (c0, s0), (c1, s1) = ring[k], ring[k + 1]
            pts = [(ra * c0, ra * s0, za), (ra * c1, ra * s1, za), (rb * c1, rb * s1, zb), (rb * c0, rb * s0, zb)]
            if cell:
                uvs = [cell_uv(mb, cell, k / seg, fa), cell_uv(mb, cell, (k + 1) / seg, fa),
                       cell_uv(mb, cell, (k + 1) / seg, fb), cell_uv(mb, cell, k / seg, fb)]
            else:
                uvs = [strip_uv(mb, strip, k / seg * U_SPAN, fa), strip_uv(mb, strip, (k + 1) / seg * U_SPAN, fa),
                       strip_uv(mb, strip, (k + 1) / seg * U_SPAN, fb), strip_uv(mb, strip, k / seg * U_SPAN, fb)]
            nr, nz = (zb - za), -(rb - ra)
            mc, ms = (c0 + c1) * 0.5, (s0 + s1) * 0.5
            mb.poly(pts, uvs, n=(mc * nr, ms * nr, nz), smooth=smooth, skey=key)
    cc = cap_cell or cell or ('stone_dark' if mb.atlas == 'tp_arch_atlas' else 'pal_iron')
    if cap_top and prof[-1][0] > 1e-5:
        r, z = prof[-1]
        pts = [(r * ring[k][0], r * ring[k][1], z) for k in range(seg)]
        if cc in ATLASES[mb.atlas]['cells']:
            uvs = [cell_uv(mb, cc, 0.5 + 0.45 * ring[k][0], 0.5 + 0.45 * ring[k][1]) for k in range(seg)]
        else:
            uvs = [strip_uv(mb, cc, 0.5 * U_SPAN + r * ring[k][0], 0.5 + 0.4 * ring[k][1]) for k in range(seg)]
        mb.poly(pts, uvs, n=(0, 0, 1))
    if cap_bot and prof[0][0] > 1e-5:
        r, z = prof[0]
        pts = [(r * ring[k][0], r * ring[k][1], z) for k in reversed(range(seg))]
        if cc in ATLASES[mb.atlas]['cells']:
            uvs = [cell_uv(mb, cc, 0.5 + 0.45 * ring[k][0], 0.5 + 0.45 * ring[k][1]) for k in reversed(range(seg))]
        else:
            uvs = [strip_uv(mb, cc, 0.5 * U_SPAN + r * ring[k][0], 0.5 + 0.4 * ring[k][1]) for k in reversed(range(seg))]
        mb.poly(pts, uvs, n=(0, 0, -1))


def limb(mb, p0, p1, r0, r1, seg=8, cell='cell_bronze_armor', strip=None, caps=True, cap_cell=None):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = d.length
    if L < 1e-5:
        return
    z = d / L
    ref = Vector((0, 0, 1)) if abs(z.z) < 0.95 else Vector((1, 0, 0))
    x = ref.cross(z).normalized()
    y = z.cross(x)
    M = Matrix(((x.x, y.x, z.x, p0.x), (x.y, y.y, z.y, p0.y), (x.z, y.z, z.z, p0.z), (0, 0, 0, 1)))
    with mb.xform(M):
        lathe(mb, [(r0, 0.0), (r1, L)], seg, cell=cell if not strip else None, strip=strip,
              cap_top=caps, cap_bot=caps, cap_cell=cap_cell)


def tube(mb, pts, radius, seg=8, cell='cell_copper_strip'):
    pts = [Vector(p) for p in pts]
    if len(pts) < 2:
        return
    rings, norms = [], []
    n_prev = None
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
        if n_prev is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
            n = t.cross(ref).normalized()
        else:
            n = n_prev - t * n_prev.dot(t)
            if n.length < 1e-5:
                ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
                n = t.cross(ref).normalized()
            else:
                n.normalize()
        n_prev = n
        b = t.cross(n).normalized()
        ring, rn = [], []
        for j in range(seg):
            a = 2 * math.pi * j / seg
            od = (math.cos(a) * n + math.sin(a) * b).normalized()
            ring.append(tuple(p + radius * od))
            rn.append(od)
        rings.append(ring)
        norms.append(rn)
    key = 'tb_%d' % len(mb.v)
    for i in range(len(rings) - 1):
        rA, rB, nA, nB = rings[i], rings[i + 1], norms[i], norms[i + 1]
        for j in range(seg):
            j1 = (j + 1) % seg
            out = (nA[j] + nA[j1] + nB[j1] + nB[j]) * 0.25
            mb.poly([rA[j], rA[j1], rB[j1], rB[j]], [
                cell_uv(mb, cell, 0.1, j / seg),
                cell_uv(mb, cell, 0.1, (j + 1) / seg),
                cell_uv(mb, cell, 0.9, (j + 1) / seg),
                cell_uv(mb, cell, 0.9, j / seg),
            ], n=out, smooth=True, skey=key)


def sphere(mb, c, r, seg=8, rings=5, cell='cell_brass_brushed'):
    prof = [(r * math.sin(math.pi * i / rings), -r * math.cos(math.pi * i / rings)) for i in range(rings + 1)]
    with mb.xform(T(*c)):
        lathe(mb, prof, seg, cell=cell, cap_top=False, cap_bot=False)


def annulus_ring(mb, r_in, r_out, z0, z1, seg=24, cell='cell_cast_iron', strip=None):
    """Concentric ring band with flat top/bottom and inner/outer cylindrical rims."""
    ring = [(math.cos(2 * math.pi * k / seg), math.sin(2 * math.pi * k / seg)) for k in range(seg + 1)]
    for k in range(seg):
        c0, s0 = ring[k]
        c1, s1 = ring[k + 1]
        if cell:
            # Top face
            mb.poly([(r_in * c0, r_in * s0, z1), (r_out * c0, r_out * s0, z1),
                     (r_out * c1, r_out * s1, z1), (r_in * c1, r_in * s1, z1)], [
                cell_uv(mb, cell, k / seg, 0.1), cell_uv(mb, cell, k / seg, 0.9),
                cell_uv(mb, cell, (k + 1) / seg, 0.9), cell_uv(mb, cell, (k + 1) / seg, 0.1),
            ], n=(0, 0, 1))
            # Outer wall
            mb.poly([(r_out * c0, r_out * s0, z0), (r_out * c1, r_out * s1, z0),
                     (r_out * c1, r_out * s1, z1), (r_out * c0, r_out * s0, z1)], [
                cell_uv(mb, cell, k / seg, 0.2), cell_uv(mb, cell, (k + 1) / seg, 0.2),
                cell_uv(mb, cell, (k + 1) / seg, 0.8), cell_uv(mb, cell, k / seg, 0.8),
            ], n=((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0))
            # Inner wall
            mb.poly([(r_in * c1, r_in * s1, z0), (r_in * c0, r_in * s0, z0),
                     (r_in * c0, r_in * s0, z1), (r_in * c1, r_in * s1, z1)], [
                cell_uv(mb, cell, (k + 1) / seg, 0.2), cell_uv(mb, cell, k / seg, 0.2),
                cell_uv(mb, cell, k / seg, 0.8), cell_uv(mb, cell, (k + 1) / seg, 0.8),
            ], n=(-(c0 + c1) * 0.5, -(s0 + s1) * 0.5, 0))
        else:
            u0 = 2 * math.pi * r_out * k / seg
            u1 = 2 * math.pi * r_out * (k + 1) / seg
            mb.poly([(r_in * c0, r_in * s0, z1), (r_out * c0, r_out * s0, z1),
                     (r_out * c1, r_out * s1, z1), (r_in * c1, r_in * s1, z1)], [
                strip_uv(mb, strip, u0, 0.08), strip_uv(mb, strip, u0, 0.92),
                strip_uv(mb, strip, u1, 0.92), strip_uv(mb, strip, u1, 0.08),
            ], n=(0, 0, 1))
            mb.poly([(r_out * c0, r_out * s0, z0), (r_out * c1, r_out * s1, z0),
                     (r_out * c1, r_out * s1, z1), (r_out * c0, r_out * s0, z1)], [
                strip_uv(mb, strip, u0, 0.1), strip_uv(mb, strip, u1, 0.1),
                strip_uv(mb, strip, u1, 0.9), strip_uv(mb, strip, u0, 0.9),
            ], n=((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0))
            mb.poly([(r_in * c1, r_in * s1, z0), (r_in * c0, r_in * s0, z0),
                     (r_in * c0, r_in * s0, z1), (r_in * c1, r_in * s1, z1)], [
                strip_uv(mb, strip, u1, 0.1), strip_uv(mb, strip, u0, 0.1),
                strip_uv(mb, strip, u0, 0.9), strip_uv(mb, strip, u1, 0.9),
            ], n=(-(c0 + c1) * 0.5, -(s0 + s1) * 0.5, 0))


def disc_cell(mb, r, thick, seg, face_cell, rim_cell=None):
    rim_cell = rim_cell or face_cell
    ring = [(math.cos(2 * math.pi * k / seg), math.sin(2 * math.pi * k / seg)) for k in range(seg)]
    for k in range(seg):
        c0, s0 = ring[k]
        c1, s1 = ring[(k + 1) % seg]
        mb.poly([(r * c0, r * s0, 0), (r * c1, r * s1, 0), (r * c1, r * s1, thick), (r * c0, r * s0, thick)], [
            cell_uv(mb, rim_cell, k / seg, 0.15), cell_uv(mb, rim_cell, (k + 1) / seg, 0.15),
            cell_uv(mb, rim_cell, (k + 1) / seg, 0.85), cell_uv(mb, rim_cell, k / seg, 0.85),
        ], n=((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0))
    mb.poly([(r * c, r * s, thick) for c, s in ring],
            [cell_uv(mb, face_cell, 0.5 + 0.48 * c, 0.5 + 0.48 * s) for c, s in ring], n=(0, 0, 1))
    mb.poly([(r * c, r * s, 0) for c, s in reversed(ring)],
            [cell_uv(mb, rim_cell, 0.5 + 0.45 * c, 0.5 + 0.45 * s) for c, s in reversed(ring)], n=(0, 0, -1))


def gear_wheel(mb, r_out, r_root, r_hub, teeth, thick, rim_cell='cell_brass_brushed', hub_cell='cell_bronze_armor', spokes=0):
    """Cogwheel in XY centered at Z=0..thick. LOD0 uses spoked teeth, LOD2 drops teeth count cleanly."""
    prof = []
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4)
        rr = r_out if (i % 4) in (1, 2) else r_root
        prof.append((rr * math.cos(a), rr * math.sin(a)))
    n = len(prof)
    for i in range(n):
        a, b = prof[i], prof[(i + 1) % n]
        quad_cell(mb, [(a[0], a[1], 0), (b[0], b[1], 0), (b[0], b[1], thick), (a[0], a[1], thick)], rim_cell)
    # Faces
    for z, sgn in ((thick, 1), (0.0, -1)):
        for i in range(0, n, 2):
            a, b, c = prof[i], prof[(i + 1) % n], prof[(i + 2) % n]
            ang = [math.atan2(p[1], p[0]) for p in (a, c)]
            r_in = r_root * (0.72 if spokes > 0 else 0.35)
            ia = (r_in * math.cos(ang[0]), r_in * math.sin(ang[0]))
            ic = (r_in * math.cos(ang[1]), r_in * math.sin(ang[1]))
            pts = [(ia[0], ia[1], z), (a[0], a[1], z), (b[0], b[1], z), (c[0], c[1], z), (ic[0], ic[1], z)]
            uvs = [cell_uv(mb, rim_cell, 0.5 + 0.46 * p[0] / r_out, 0.5 + 0.46 * p[1] / r_out) for p in pts]
            mb.poly(pts, uvs, n=(0, 0, sgn))
    # Central axle hub + optional heavy spokes
    with mb.xform(T(0, 0, -0.02)):
        lathe(mb, [(r_hub, 0), (r_hub, thick + 0.04)], max(6, min(12, teeth)), cell=hub_cell)
    if spokes > 0:
        for k in range(spokes):
            a = 2 * math.pi * k / spokes
            beam_pts(mb, (r_hub * 0.7 * math.cos(a), r_hub * 0.7 * math.sin(a), thick * 0.5),
                     (r_root * 0.85 * math.cos(a), r_root * 0.85 * math.sin(a), thick * 0.5),
                     w=thick * 0.8, h=thick * 0.85, cell=hub_cell)


def lantern_head(mb_mech, mb_glow, cx, cy, cz, scale=1.0, lod=0):
    s = scale
    # Brass base cup & roof pyramid cap
    with mb_mech.xform(T(cx, cy, cz)):
        lathe(mb_mech, [(0.08 * s, -0.24 * s), (0.16 * s, -0.18 * s), (0.16 * s, -0.14 * s)], 6, cell='cell_brass_brushed')
        lathe(mb_mech, [(0.19 * s, 0.14 * s), (0.04 * s, 0.28 * s), (0.04 * s, 0.36 * s)], 6, cell='cell_brass_brushed')
        if lod == 0:
            for k in range(4):
                a = math.pi / 4 + k * math.pi / 2
                beam_pts(mb_mech, (0.13 * s * math.cos(a), 0.13 * s * math.sin(a), -0.15 * s),
                         (0.14 * s * math.cos(a), 0.14 * s * math.sin(a), 0.15 * s),
                         w=0.025 * s, cell='pal_dark_iron')
    if mb_glow is not None:
        w = 0.22 * s
        box_cell(mb_glow, cx, cy, cz - 0.14 * s, w, w, 0.28 * s, 'glow', top=False, bottom=False)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.objects):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def make_material(name):
    m = bpy.data.materials.new(name=name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    spec = MAT_SPECS[name]
    bsdf.inputs['Roughness'].default_value = spec['roughness']
    bsdf.inputs['Metallic'].default_value = spec['metallic']
    tex_path = os.path.join(TEX_BASE, spec['img'])
    if os.path.exists(tex_path):
        tex_node = nt.nodes.new('ShaderNodeTexImage')
        tex_node.image = bpy.data.images.load(tex_path, check_existing=True)
        nt.links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])
        if 'emissive' in spec and 'Emission Color' in bsdf.inputs:
            nt.links.new(tex_node.outputs['Color'], bsdf.inputs['Emission Color'])
            if 'Emission Strength' in bsdf.inputs:
                bsdf.inputs['Emission Strength'].default_value = 2.0
    return m


def export_piece(name, build_fn, meta, manifest, fx_list_ref):
    clear_scene()
    os.makedirs(OUT_DIR, exist_ok=True)
    del fx_list_ref[:]
    b0 = build_fn(0)
    fx_pts = list(fx_list_ref)
    del fx_list_ref[:]
    b1 = build_fn(1)
    del fx_list_ref[:]
    b2 = build_fn(2)
    del fx_list_ref[:]
    builds = [b0, b1, b2]

    def combine_parts(part_list):
        out = []
        for suffix, mb, mat_name in part_list:
            if mb and mb.f:
                out.append((suffix, mb, mat_name))
        return out

    p0 = combine_parts(builds[0][0])
    vx = [v[0] for _, mb, _ in p0 for v in mb.v]
    vy = [v[1] for _, mb, _ in p0 for v in mb.v]
    vz = [v[2] for _, mb, _ in p0 for v in mb.v]
    bx0, bx1, by0, by1, bz0, bz1 = min(vx), max(vx), min(vy), max(vy), min(vz), max(vz)
    ox, oy, oz = (bx0 + bx1) * 0.5, (by0 + by1) * 0.5, bz0

    tris = [sum(mb.tris() for _, mb, _ in combine_parts(b[0])) for b in builds]
    kept = [0]
    for lod in (1, 2):
        if tris[lod] <= 0.70 * tris[kept[-1]]:
            kept.append(lod)
    if len(kept) != 3:
        raise RuntimeError(f'{name}: LOD reduction failed (tris={tris}, kept={kept}) - tune LOD1/LOD2!')

    objs = []
    for lod in kept:
        for suffix, mb, mat_name in combine_parts(builds[lod][0]):
            mb.v = [(v[0] - ox, v[1] - oy, v[2] - oz) for v in mb.v]
            nm = name + suffix if lod == 0 else '%s%s_LOD%d' % (name, suffix, lod)
            objs.append(mb.to_object(nm, make_material(mat_name)))

    bpy.ops.object.select_all(action='DESELECT')
    for ob in objs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    out_path = os.path.join(OUT_DIR, name + '.glb')
    bpy.ops.export_scene.gltf(
        filepath=out_path, export_format='GLB', use_selection=True, export_apply=True,
        export_texcoords=True, export_normals=True, export_materials='EXPORT', export_image_format='NONE',
        export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7,
        export_draco_position_quantization=14, export_draco_normal_quantization=10,
        export_draco_texcoord_quantization=14, export_yup=True,
    )

    game_cols = []
    for item in builds[0][1]:
        cx, cy, sx, sy, h, z0 = item[:6]
        entry = {
            'x': round(cx - ox, 3), 'z': round(-(cy - oy), 3),
            'w': round(sx, 3), 'd': round(sy, 3), 'h': round(h, 3), 'y0': round(z0 - oz, 3),
        }
        if len(item) > 6 and item[6]:
            entry['walkable'] = True
        if len(item) > 7 and item[7]:
            entry['shape'] = item[7]
        game_cols.append(entry)

    manifest['pieces'][name] = {
        'file': 'teleport/' + name + '.glb',
        'size': [round(bx1 - bx0, 3), round(bz1 - bz0, 3), round(by1 - by0, 3)],
        'anchorShift': [round(ox, 4), round(oz, 4), round(-oy, 4)],
        'tris': tris,
        'lods': kept,
        'bytes': os.path.getsize(out_path),
        'colliders': game_cols,
        **meta,
    }
    if fx_pts:
        manifest['pieces'][name]['fx'] = [
            {'t': k, 'p': [round(p[0] - ox, 3), round(p[2] - oz, 3), round(-(p[1] - oy), 3)], 's': s}
            for k, p, s in fx_pts
        ]
    print('[tp_kit] %-22s tris=%5d/%5d/%5d  LODs=%s -> %6d B' % (name, tris[0], tris[1], tris[2], kept, os.path.getsize(out_path)))


def render_preview(name, build_fn, out_png, cam_angle=(0.75, -1.05, 0.55)):
    """Render textured Workbench screenshot of LOD0 in Blender 5.2."""
    clear_scene()
    parts, _ = build_fn(0)
    objs = []
    for suffix, mb, mat_name in parts:
        if mb and mb.f:
            objs.append(mb.to_object(name + suffix, make_material(mat_name)))
    vx = [v.co[0] for ob in objs for v in ob.data.vertices]
    vy = [v.co[1] for ob in objs for v in ob.data.vertices]
    vz = [v.co[2] for ob in objs for v in ob.data.vertices]
    cx, cy, cz = (min(vx) + max(vx)) * 0.5, (min(vy) + max(vy)) * 0.5, (min(vz) + max(vz)) * 0.5
    span = max(max(vx) - min(vx), max(vy) - min(vy), max(vz) - min(vz), 1.0)

    cam_data = bpy.data.cameras.new('Cam')
    cam_obj = bpy.data.objects.new('Cam', cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj
    dir_v = Vector(cam_angle).normalized()
    pos = Vector((cx, cy, cz)) + dir_v * (span * 1.68)
    cam_obj.location = pos
    rot_quat = (Vector((cx, cy, cz)) - pos).to_track_quat('-Z', 'Y')
    cam_obj.rotation_euler = rot_quat.to_euler()

    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'STUDIO'
    sc.display.shading.color_type = 'TEXTURE'
    sc.render.resolution_x = 1200
    sc.render.resolution_y = 850
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
