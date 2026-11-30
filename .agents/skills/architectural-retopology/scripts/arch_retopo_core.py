"""
Reusable Constructive Architectural Retopology Core (Blender 4.x / 5.x).

Distilled and hardened from production retopology of Lineage-style buildings
(medieval_house_3d_model.fbx & dom1.fbx). Prevents all known defects by design:
- Component-isolated BMesh building with outward winding hints
- Unified wall context with 2-pointer T-junction-free belt & soffit stitching
- Automatic BVHTree opening arch curve fitting (gothic / cambered / rect)
- Zero-degeneracy frame/sill separation (sz1 = z_sill - 0.0028, fw_zb = 0.003)
- Conformal LSCM UV unwrap with architectural corner + sharp crease (>1.15 rad) seams
- Color-Only (Base Color Emit) Cycles baking with 7-pass internal pixel healing
- UV DATA_TRANSFER across LOD1/LOD2 + post-bake WeightedNormal + FBX/Draco GLB export
"""

import json
import math
import os
import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree


# ============================================================
# 1. COMPONENT-ISOLATED BMESH BUILDER
# ============================================================

class ArchMesh:
    """Builds multi-component watertight BMesh shells with guaranteed outward normals."""

    def __init__(self, name="Asset_Retopo"):
        self.name = name
        self.bm = bmesh.new()
        self.grp_verts = []
        self.grp_faces = []

    def new_group(self):
        self.grp_verts = []
        self.grp_faces = []

    def v(self, x, y=None, z=None):
        p = Vector(x) if y is None else Vector((x, y, z))
        vert = self.bm.verts.new(p)
        self.grp_verts.append(vert)
        return vert

    def face(self, verts, outward_hint=None):
        clean = []
        for vt in verts:
            if not clean or vt != clean[-1]:
                clean.append(vt)
        if len(clean) >= 2 and clean[0] == clean[-1]:
            clean.pop()
        if len(clean) < 3 or len(set(clean)) < 3:
            return None
        try:
            f = self.bm.faces.new(clean)
        except ValueError:
            return None
        if outward_hint is not None:
            f.normal_update()
            if f.normal.length > 1e-10 and f.normal.dot(Vector(outward_hint)) < 0.0:
                f.normal_flip()
        f.smooth = True
        self.grp_faces.append(f)
        return f

    def quad(self, v0, v1, v2, v3, outward_hint=None):
        return self.face([v0, v1, v2, v3], outward_hint=outward_hint)

    def mark_seam(self, v0, v1):
        for e in v0.link_edges:
            if e.other_vert(v0) == v1:
                e.seam = True
                return e
        return None

    def mark_sharp(self, v0, v1, also_seam=False):
        for e in v0.link_edges:
            if e.other_vert(v0) == v1:
                e.smooth = False
                if also_seam:
                    e.seam = True
                return e
        return None

    def weld_group(self, dist=0.0004):
        alive = [vt for vt in self.grp_verts if vt.is_valid]
        if len(alive) > 1:
            bmesh.ops.remove_doubles(self.bm, verts=alive, dist=dist)
        self.grp_verts = [vt for vt in self.grp_verts if vt.is_valid]
        self.grp_faces = [fc for fc in self.grp_faces if fc.is_valid]

    def stitch_ring(self, r0, r1, closed=True, outward_center=None):
        n = len(r0)
        limit = n if closed else n - 1
        for i in range(limit):
            j = (i + 1) % n
            pts = [r0[i], r0[j], r1[j], r1[i]]
            hint = None
            if outward_center is not None:
                mid = (r0[i].co + r0[j].co + r1[j].co + r1[i].co) * 0.25
                hint = mid - Vector(outward_center)
            self.face(pts, outward_hint=hint)

    def bridge_strip(self, va, vb, key_fn, n_hint):
        """Bridge two monotonic vertex chains with exact 2-pointer triangulation (zero T-junctions)."""
        i, j = 0, 0
        while i < len(va) - 1 or j < len(vb) - 1:
            if i < len(va) - 1 and j < len(vb) - 1 and abs(key_fn(va[i + 1].co) - key_fn(vb[j + 1].co)) < 2e-4:
                self.quad(va[i], vb[j], vb[j + 1], va[i + 1], n_hint)
                i += 1
                j += 1
            elif j == len(vb) - 1 or (i < len(va) - 1 and key_fn(va[i + 1].co) <= key_fn(vb[j + 1].co)):
                self.face([va[i], vb[j], va[i + 1]], n_hint)
                i += 1
            else:
                self.face([va[i], vb[j], vb[j + 1]], n_hint)
                j += 1

    def finalize_to_object(self, add_weighted_normal=False, sharp_angle_deg=38.0, weld_dist=0.0003):
        if weld_dist > 0:
            bmesh.ops.remove_doubles(self.bm, verts=list(self.bm.verts), dist=weld_dist)
        self.bm.normal_update()
        cos_thresh = math.cos(math.radians(sharp_angle_deg))
        for e in self.bm.edges:
            if not e.is_valid:
                continue
            if len(e.link_faces) == 2:
                n0, n1 = e.link_faces[0].normal, e.link_faces[1].normal
                if n0.length > 1e-8 and n1.length > 1e-8 and n0.dot(n1) < cos_thresh:
                    e.smooth = False
            elif len(e.link_faces) == 1:
                e.smooth = False
                e.seam = True

        me = bpy.data.meshes.new(self.name + "_Mesh")
        self.bm.to_mesh(me)
        self.bm.free()

        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()

        obj = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(obj)
        if add_weighted_normal:
            mod = obj.modifiers.new("WeightedNormal", 'WEIGHTED_NORMAL')
            mod.keep_sharp = True
            mod.weight = 50
        return obj


# ============================================================
# 2. GEOMETRIC PRIMITIVES WITH OUTWARD WINDING & CLEAN SEAMS
# ============================================================

def add_box(am: ArchMesh, x0, x1, y0, y1, z0, z1, skip=(), seam_all=False):
    am.new_group()
    v = [
        am.v(x0, y0, z0), am.v(x1, y0, z0), am.v(x1, y1, z0), am.v(x0, y1, z0),
        am.v(x0, y0, z1), am.v(x1, y0, z1), am.v(x1, y1, z1), am.v(x0, y1, z1),
    ]
    sides = [
        ('-z', [v[0], v[3], v[2], v[1]], (0, 0, -1)),
        ('+z', [v[4], v[5], v[6], v[7]], (0, 0,  1)),
        ('-y', [v[0], v[1], v[5], v[4]], (0, -1, 0)),
        ('+y', [v[2], v[3], v[7], v[6]], (0,  1, 0)),
        ('-x', [v[3], v[0], v[4], v[7]], (-1, 0, 0)),
        ('+x', [v[1], v[2], v[6], v[5]], ( 1, 0, 0)),
    ]
    for tag, fverts, nh in sides:
        if tag in skip:
            continue
        f = am.face(fverts, outward_hint=nh)
        if f:
            for i in range(4):
                am.mark_sharp(fverts[i], fverts[(i + 1) % 4], also_seam=seam_all)
    if not seam_all:
        for va, vb in [(v[4], v[5]), (v[5], v[6]), (v[6], v[7]), (v[0], v[4]), (v[0], v[1]), (v[1], v[2]), (v[2], v[3])]:
            am.mark_seam(va, vb)
    am.weld_group()


def add_beam(am: ArchMesh, p0, p1, half_w, half_h, cap0=True, cap1=True):
    am.new_group()
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    if d.length < 1e-6:
        return
    tangent = d.normalized()
    up_ref = Vector((0, 0, 1)) if abs(tangent.z) < 0.94 else Vector((1, 0, 0))
    side = tangent.cross(up_ref).normalized()
    up = side.cross(tangent).normalized()

    def ring_at(pt):
        return [
            am.v(pt - side * half_w - up * half_h),
            am.v(pt + side * half_w - up * half_h),
            am.v(pt + side * half_w + up * half_h),
            am.v(pt - side * half_w + up * half_h),
        ]

    r0, r1 = ring_at(p0), ring_at(p1)
    am.stitch_ring(r0, r1, closed=True, outward_center=(p0 + p1) * 0.5)
    if cap0:
        am.face([r0[3], r0[2], r0[1], r0[0]], outward_hint=-tangent)
        for i in range(4):
            am.mark_sharp(r0[i], r0[(i + 1) % 4], also_seam=True)
    if cap1:
        am.face([r1[0], r1[1], r1[2], r1[3]], outward_hint=tangent)
        for i in range(4):
            am.mark_sharp(r1[i], r1[(i + 1) % 4], also_seam=True)
    for i in range(4):
        am.mark_sharp(r0[i], r1[i], also_seam=(i == 0))
    am.weld_group()


def add_cylinder_segment(am: ArchMesh, p0, p1, r0, r1=None, segs=8, cap0=True, cap1=True):
    am.new_group()
    if r1 is None:
        r1 = r0
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    if d.length < 1e-6:
        return
    t = d.normalized()
    up_ref = Vector((0, 0, 1)) if abs(t.z) < 0.94 else Vector((0, 1, 0))
    u = t.cross(up_ref).normalized()
    v = u.cross(t).normalized()

    def mk_ring(pt, rad):
        return [am.v(pt + (u * math.cos(2 * math.pi * k / segs) + v * math.sin(2 * math.pi * k / segs)) * rad)
                for k in range(segs)]

    ring0, ring1 = mk_ring(p0, r0), mk_ring(p1, r1)
    am.stitch_ring(ring0, ring1, closed=True, outward_center=(p0 + p1) * 0.5)
    am.mark_seam(ring0[0], ring1[0])
    if cap0 and r0 > 1e-5:
        c0 = am.v(p0)
        for k in range(segs):
            k2 = (k + 1) % segs
            am.face([c0, ring0[k2], ring0[k]], outward_hint=-t)
            am.mark_sharp(ring0[k], ring0[k2], also_seam=True)
    if cap1 and r1 > 1e-5:
        c1 = am.v(p1)
        for k in range(segs):
            k2 = (k + 1) % segs
            am.face([c1, ring1[k], ring1[k2]], outward_hint=t)
            am.mark_sharp(ring1[k], ring1[k2], also_seam=True)
    am.weld_group()


def add_lathe_z(am: ArchMesh, center_xy, profile_rz, segs=8, cap_bot=True, cap_top=True):
    am.new_group()
    cx, cy = center_xy
    rings = []
    for r, z in profile_rz:
        if r <= 1e-5:
            rings.append([am.v(cx, cy, z)])
        else:
            rings.append([am.v(cx + r * math.cos(2 * math.pi * k / segs),
                               cy + r * math.sin(2 * math.pi * k / segs), z) for k in range(segs)])

    for idx in range(len(rings) - 1):
        ra, rb = rings[idx], rings[idx + 1]
        zc = 0.5 * (profile_rz[idx][1] + profile_rz[idx + 1][1])
        if len(ra) == 1 and len(rb) > 1:
            apex = ra[0]
            for k in range(segs):
                k2 = (k + 1) % segs
                am.face([apex, rb[k2], rb[k]], outward_hint=(rb[k].co - Vector((cx, cy, zc))))
        elif len(rb) == 1 and len(ra) > 1:
            apex = rb[0]
            for k in range(segs):
                k2 = (k + 1) % segs
                am.face([ra[k], ra[k2], apex], outward_hint=(ra[k].co - Vector((cx, cy, zc))))
        elif len(ra) > 1 and len(rb) > 1:
            am.stitch_ring(ra, rb, closed=True, outward_center=(cx, cy, zc))
            am.mark_seam(ra[0], rb[0])

    if cap_bot and len(rings[0]) > 1 and profile_rz[0][0] > 0.002:
        cb = am.v(cx, cy, profile_rz[0][1])
        for k in range(segs):
            k2 = (k + 1) % segs
            am.face([cb, rings[0][k2], rings[0][k]], outward_hint=(0, 0, -1))
            am.mark_sharp(rings[0][k], rings[0][k2], also_seam=True)
    if cap_top and len(rings[-1]) > 1 and profile_rz[-1][0] > 0.002:
        ct = am.v(cx, cy, profile_rz[-1][1])
        for k in range(segs):
            k2 = (k + 1) % segs
            am.face([ct, rings[-1][k], rings[-1][k2]], outward_hint=(0, 0, 1))
            am.mark_sharp(rings[-1][k], rings[-1][k2], also_seam=True)
    am.weld_group()


# ============================================================
# 3. WALL & OPENING BUILDERS WITH BVH ARCH PROBE
# ============================================================

def probe_arch_curve(bvh_high: BVHTree, axis, out_sign, wall_d, ui0, ui1, z_spring, z_apex, rec_d, kind):
    """Sample left/right inner arch edge points at ~40% and ~74% arch height from bvh_high."""
    uc = 0.5 * (ui0 + ui1)
    hw = 0.5 * (ui1 - ui0)
    ah = max(1e-4, z_apex - z_spring)
    if kind == 'cambered':
        a_L1 = [uc - hw * 0.86, z_spring + ah * 0.42]
        a_L2 = [uc - hw * 0.48, z_spring + ah * 0.82]
        a_R1 = [uc + hw * 0.86, a_L1[1]]
        a_R2 = [uc + hw * 0.48, a_L2[1]]
    else:
        a_L1 = [uc - hw * 0.80, z_spring + ah * 0.40]
        a_L2 = [uc - hw * 0.45, z_spring + ah * 0.74]
        a_R1 = [uc + hw * 0.80, a_L1[1]]
        a_R2 = [uc + hw * 0.45, a_L2[1]]

    if bvh_high is None:
        return tuple(a_L1), tuple(a_L2), tuple(a_R2), tuple(a_R1)

    start_d = wall_d + out_sign * 0.032
    ray_dir = Vector((0, -out_sign, 0)) if axis == 'x' else Vector((-out_sign, 0, 0))
    thresh = -max(0.005, rec_d * 0.45)

    def scan_span(z_val, prev_l, prev_r):
        n_st = 64
        hits_u = []
        for k in range(n_st + 1):
            u = ui0 + (ui1 - ui0) * (k / n_st)
            orig = Vector((u, start_d, z_val)) if axis == 'x' else Vector((start_d, u, z_val))
            loc, _, _, _ = bvh_high.ray_cast(orig, ray_dir, 0.12)
            if loc is not None:
                dv = loc.y if axis == 'x' else loc.x
                rel = (dv - wall_d) * out_sign
                if rel < thresh:
                    hits_u.append(u)
        if len(hits_u) >= 3:
            uL = max(prev_l, min(uc - 0.004, hits_u[0]))
            uR = min(prev_r, max(uc + 0.004, hits_u[-1]))
            if uR - uL >= 0.008:
                return uL, uR
        return None

    s1 = scan_span(a_L1[1], ui0, ui1)
    if s1:
        a_L1[0], a_R1[0] = s1[0], s1[1]
    s2 = scan_span(a_L2[1], a_L1[0], a_R1[0])
    if s2:
        a_L2[0], a_R2[0] = s2[0], s2[1]
    return tuple(a_L1), tuple(a_L2), tuple(a_R2), tuple(a_R1)


def make_wall_ctx(am: ArchMesh, bvh_high: BVHTree, axis, out_sign, lod=0, shared_vc=None):
    """Creates facade builder functions (gv, wquad, wgrid, bridge_stops, emit_opening, side_pier_gothic)."""
    out_n = Vector((0, out_sign, 0)) if axis == 'x' else Vector((out_sign, 0, 0))
    vc = shared_vc if shared_vc is not None else {}

    def wp(u, d, z):
        return (u, d, z) if axis == 'x' else (d, u, z)

    def gv(u, d, z):
        px, py, pz = wp(u, d, z)
        k = (round(px, 5), round(py, 5), round(pz, 5))
        if k not in vc:
            vc[k] = am.v(px, py, pz)
        return vc[k]

    def wquad(pts_uzd, n_hint=None):
        vs = [gv(u, d, z) for u, d, z in pts_uzd]
        am.quad(vs[0], vs[1], vs[2], vs[3], n_hint or out_n)

    def wgrid(us, z_depths, z_top_override=None):
        for j in range(len(z_depths) - 1):
            za, da = z_depths[j]
            zb, db = z_depths[j + 1]
            for i in range(len(us) - 1):
                u0, u1 = us[i], us[i + 1]
                zt0 = z_top_override(u0) if (z_top_override and j == len(z_depths) - 2) else zb
                zt1 = z_top_override(u1) if (z_top_override and j == len(z_depths) - 2) else zb
                am.quad(gv(u0, da, za), gv(u1, da, za), gv(u1, db, zt1), gv(u0, db, zt0), out_n)

    def bridge_stops(u_bot, z_bot, d_bot, u_top, z_top, d_top, z_top_fn=None):
        i, j = 0, 0
        def tp(u):
            return z_top_fn(u) if z_top_fn else z_top
        while i < len(u_bot) - 1 or j < len(u_top) - 1:
            if i < len(u_bot) - 1 and j < len(u_top) - 1 and abs(u_bot[i + 1] - u_top[j + 1]) < 1e-4:
                am.quad(gv(u_bot[i], d_bot, z_bot), gv(u_bot[i + 1], d_bot, z_bot),
                        gv(u_top[j + 1], d_top, tp(u_top[j + 1])), gv(u_top[j], d_top, tp(u_top[j])), out_n)
                i += 1; j += 1
            elif j == len(u_top) - 1 or (i < len(u_bot) - 1 and u_bot[i + 1] < u_top[j + 1]):
                am.face([gv(u_bot[i], d_bot, z_bot), gv(u_bot[i + 1], d_bot, z_bot), gv(u_top[j], d_top, tp(u_top[j]))], out_n)
                i += 1
            else:
                am.face([gv(u_bot[i], d_bot, z_bot), gv(u_top[j + 1], d_top, tp(u_top[j + 1])), gv(u_top[j], d_top, tp(u_top[j]))], out_n)
                j += 1

    def emit_opening(wall_d, o):
        kind = o['kind']
        uo0, uo1 = o['u_out']
        zo0, zo1 = o['z_out']
        ui0, ui1 = o['u_in']
        uc = 0.5 * (ui0 + ui1)
        z_sill, z_spring, z_apex = o['z_sill'], o['z_spring'], o['z_apex']
        rec_d = o['recess'] if lod < 2 else max(0.008, o['recess'] * 0.65)
        frame_out = o.get('frame_out', 0.0) if lod == 0 else 0.0
        frame_w = o.get('frame_w', 0.014)
        frame_top = o.get('frame_top', frame_w)
        sill_out = o.get('sill_out', 0.0) if lod < 2 else 0.0
        sill_h = o.get('sill_h', 0.016)
        has_sill = sill_out > 1e-5
        has_mullion = o.get('mullion', False) and (lod == 0)
        mullion_u = o.get('mullion_u', uc)
        glass_d = wall_d - out_sign * rec_d
        trim_d = wall_d + out_sign * frame_out

        if kind in ('gothic', 'cambered'):
            z_mid_b = z_spring + 0.55 * (zo1 - z_spring)
            a_L1, a_L2, a_R2, a_R1 = probe_arch_curve(
                bvh_high, axis, out_sign, wall_d, ui0, ui1, z_spring, z_apex, rec_d, kind
            )
            mouth_coords = [
                (ui0, z_sill), (uc, z_sill), (ui1, z_sill),
                (ui1, z_spring), a_R1, a_R2, (uc, z_apex),
                a_L2, a_L1, (ui0, z_spring),
            ]
            w_BL, w_BLi, w_BC, w_BRi, w_BR = [gv(u, wall_d, zo0) for u in (uo0, ui0, uc, ui1, uo1)]
            w_Lsill, w_Lspr, w_Lmid, w_TL = [gv(uo0, wall_d, z) for z in (z_sill, z_spring, z_mid_b, zo1)]
            w_TC, w_TR = gv(uc, wall_d, zo1), gv(uo1, wall_d, zo1)
            w_Rmid, w_Rspr, w_Rsill = [gv(uo1, wall_d, z) for z in (z_mid_b, z_spring, z_sill)]

            if frame_out > 1e-5:
                fw_l = min(o.get('frame_w_l', frame_w), max(0.001, (ui0 - uo0) - 0.001))
                fw_r = min(o.get('frame_w_r', frame_w), max(0.001, (uo1 - ui1) - 0.001))
                fw_zb = 0.003 if has_sill else min(frame_w, max(0.002, (z_sill - zo0) - 0.001))
                fw_zt = min(frame_top, max(0.002, (zo1 - z_apex) - 0.002))
                exp_dirs = [
                    (-1.0, -1.0), (0.0, -1.0), (1.0, -1.0),
                    (1.0, 0.0), (0.86, 0.50), (0.58, 0.80), (0.0, 1.0),
                    (-0.58, 0.80), (-0.86, 0.50), (-1.0, 0.0),
                ]
                outer_frame = [
                    (
                        max(uo0 + 0.001, min(uo1 - 0.001, mu + dx * (fw_l if dx < 0 else fw_r))),
                        mz + dz * (fw_zb if dz < 0 else fw_zt)
                    )
                    for (mu, mz), (dx, dz) in zip(mouth_coords, exp_dirs)
                ]
                f_w = [gv(u, wall_d, z) for u, z in outer_frame]
                f_p = [gv(u, trim_d, z) for u, z in outer_frame]
                m_f = [gv(u, trim_d, z) for u, z in mouth_coords]
                m_b = [gv(u, glass_d, z) for u, z in mouth_coords]

                am.quad(w_BL, w_BLi, f_w[0], w_Lsill, out_n)
                am.quad(w_BLi, w_BC, f_w[1], f_w[0], out_n)
                am.quad(w_BC, w_BRi, f_w[2], f_w[1], out_n)
                am.quad(w_BRi, w_BR, w_Rsill, f_w[2], out_n)
                am.quad(w_Lsill, f_w[0], f_w[9], w_Lspr, out_n)
                am.quad(f_w[2], w_Rsill, w_Rspr, f_w[3], out_n)
                am.quad(w_Lspr, f_w[9], f_w[8], w_Lmid, out_n)
                am.quad(w_Lmid, f_w[8], f_w[7], w_TL, out_n)
                am.quad(w_TL, f_w[7], f_w[6], w_TC, out_n)
                am.quad(w_TC, f_w[6], f_w[5], w_TR, out_n)
                am.quad(w_TR, f_w[5], f_w[4], w_Rmid, out_n)
                am.quad(w_Rmid, f_w[4], f_w[3], w_Rspr, out_n)
                am.stitch_ring(f_w, f_p, closed=True)
                am.stitch_ring(f_p, m_f, closed=True)
                for i in range(10):
                    j = (i + 1) % 10
                    am.mark_sharp(f_w[i], f_w[j], also_seam=True)
                    am.mark_sharp(f_p[i], f_p[j], also_seam=True)
                    am.mark_sharp(m_f[i], m_f[j], also_seam=True)
                am.mark_seam(f_w[0], f_p[0]); am.mark_seam(f_p[0], m_f[0])
            else:
                m_f = [gv(u, wall_d, z) for u, z in mouth_coords]
                m_b = [gv(u, glass_d, z) for u, z in mouth_coords]
                am.quad(w_BL, w_BLi, m_f[0], w_Lsill, out_n)
                am.quad(w_BLi, w_BC, m_f[1], m_f[0], out_n)
                am.quad(w_BC, w_BRi, m_f[2], m_f[1], out_n)
                am.quad(w_BRi, w_BR, w_Rsill, m_f[2], out_n)
                am.quad(w_Lsill, m_f[0], m_f[9], w_Lspr, out_n)
                am.quad(m_f[2], w_Rsill, w_Rspr, m_f[3], out_n)
                am.quad(w_Lspr, m_f[9], m_f[8], w_Lmid, out_n)
                am.quad(w_Lmid, m_f[8], m_f[7], w_TL, out_n)
                am.quad(w_TL, m_f[7], m_f[6], w_TC, out_n)
                am.quad(w_TC, m_f[6], m_f[5], w_TR, out_n)
                am.quad(w_TR, m_f[5], m_f[4], w_Rmid, out_n)
                am.quad(w_Rmid, m_f[4], m_f[3], w_Rspr, out_n)
                for i in range(10):
                    am.mark_sharp(m_f[i], m_f[(i + 1) % 10], also_seam=True)

            for i in range(10):
                j = (i + 1) % 10
                hint = wp(uc - 0.5 * (mouth_coords[i][0] + mouth_coords[j][0]), 0.0,
                          0.5 * (z_sill + z_apex) - 0.5 * (mouth_coords[i][1] + mouth_coords[j][1]))
                am.quad(m_f[i], m_b[i], m_b[j], m_f[j], outward_hint=hint)
                am.mark_sharp(m_b[i], m_b[j], also_seam=(i in (0, 2, 6)))
            am.mark_seam(m_f[0], m_b[0])

            g_Cspr, g_Ca1, g_Ca2 = gv(uc, glass_d, z_spring), gv(uc, glass_d, a_L1[1]), gv(uc, glass_d, a_L2[1])
            am.quad(m_b[0], m_b[1], g_Cspr, m_b[9], out_n)
            am.quad(m_b[9], g_Cspr, g_Ca1, m_b[8], out_n)
            am.quad(m_b[8], g_Ca1, g_Ca2, m_b[7], out_n)
            am.face([m_b[7], g_Ca2, m_b[6]], out_n)
            am.quad(m_b[1], m_b[2], m_b[3], g_Cspr, out_n)
            am.quad(g_Cspr, m_b[3], m_b[4], g_Ca1, out_n)
            am.quad(g_Ca1, m_b[4], m_b[5], g_Ca2, out_n)
            am.face([g_Ca2, m_b[5], m_b[6]], out_n)

            if has_mullion:
                mw = 0.0034
                md_in, md_out = glass_d - out_sign * 0.002, glass_d + out_sign * 0.0055
                mz_top = z_apex - 0.005 if abs(mullion_u - uc) < 0.004 else (a_R2[1] if mullion_u > uc else a_L2[1])
                if axis == 'x':
                    add_box(am, mullion_u - mw, mullion_u + mw, min(md_in, md_out), max(md_in, md_out), z_sill + 0.001, mz_top)
                else:
                    add_box(am, min(md_in, md_out), max(md_in, md_out), mullion_u - mw, mullion_u + mw, z_sill + 0.001, mz_top)
        else:
            w_BL, w_BC, w_BR = [gv(u, wall_d, zo0) for u in (uo0, uc, uo1)]
            w_TL, w_TC, w_TR = [gv(u, wall_d, zo1) for u in (uo0, uc, uo1)]
            mouth_rect = [(ui0, z_sill), (uc, z_sill), (ui1, z_sill), (ui1, z_apex), (uc, z_apex), (ui0, z_apex)]
            if frame_out > 1e-5:
                fw_u = min(frame_w, max(0.001, min(ui0 - uo0, uo1 - ui1) - 0.001))
                fw_zb = 0.003 if has_sill else min(frame_w, max(0.002, (z_sill - zo0) - 0.001))
                fw_zt = min(frame_top, max(0.001, (zo1 - z_apex) - 0.001))
                frm_rect = [(ui0 - fw_u, z_sill - fw_zb), (uc, z_sill - fw_zb), (ui1 + fw_u, z_sill - fw_zb),
                            (ui1 + fw_u, z_apex + fw_zt), (uc, z_apex + fw_zt), (ui0 - fw_u, z_apex + fw_zt)]
                f_w = [gv(u, wall_d, z) for u, z in frm_rect]
                f_p = [gv(u, trim_d, z) for u, z in frm_rect]
                m_f = [gv(u, trim_d, z) for u, z in mouth_rect]
                m_b = [gv(u, glass_d, z) for u, z in mouth_rect]
                am.quad(w_BL, w_BC, f_w[1], f_w[0], out_n)
                am.quad(w_BC, w_BR, f_w[2], f_w[1], out_n)
                am.quad(w_BR, w_TR, f_w[3], f_w[2], out_n)
                am.quad(w_TR, w_TC, f_w[4], f_w[3], out_n)
                am.quad(w_TC, w_TL, f_w[5], f_w[4], out_n)
                am.quad(w_TL, w_BL, f_w[0], f_w[5], out_n)
                am.stitch_ring(f_w, f_p, closed=True)
                am.stitch_ring(f_p, m_f, closed=True)
                for i in range(6):
                    j = (i + 1) % 6
                    am.mark_sharp(f_w[i], f_w[j], also_seam=True)
                    am.mark_sharp(f_p[i], f_p[j], also_seam=True)
                    am.mark_sharp(m_f[i], m_f[j], also_seam=True)
            else:
                m_f = [gv(u, wall_d, z) for u, z in mouth_rect]
                m_b = [gv(u, glass_d, z) for u, z in mouth_rect]
                am.quad(w_BL, w_BC, m_f[1], m_f[0], out_n)
                am.quad(w_BC, w_BR, m_f[2], m_f[1], out_n)
                am.quad(w_BR, w_TR, m_f[3], m_f[2], out_n)
                am.quad(w_TR, w_TC, m_f[4], m_f[3], out_n)
                am.quad(w_TC, w_TL, m_f[5], m_f[4], out_n)
                am.quad(w_TL, w_BL, m_f[0], m_f[5], out_n)
                for i in range(6):
                    am.mark_sharp(m_f[i], m_f[(i + 1) % 6], also_seam=True)

            for i in range(6):
                j = (i + 1) % 6
                hint = wp(uc - 0.5 * (mouth_rect[i][0] + mouth_rect[j][0]), 0.0,
                          0.5 * (z_sill + z_apex) - 0.5 * (mouth_rect[i][1] + mouth_rect[j][1]))
                am.quad(m_f[i], m_b[i], m_b[j], m_f[j], outward_hint=hint)
                am.mark_sharp(m_b[i], m_b[j], also_seam=(i in (0, 2, 4)))
            am.mark_seam(m_f[0], m_b[0])
            am.quad(m_b[0], m_b[1], m_b[4], m_b[5], out_n)
            am.quad(m_b[1], m_b[2], m_b[3], m_b[4], out_n)
            if has_mullion:
                mw = 0.0034
                md_in, md_out = glass_d - out_sign * 0.002, glass_d + out_sign * 0.0055
                if axis == 'x':
                    add_box(am, mullion_u - mw, mullion_u + mw, min(md_in, md_out), max(md_in, md_out), z_sill + 0.001, z_apex - 0.001)
                else:
                    add_box(am, min(md_in, md_out), max(md_in, md_out), mullion_u - mw, mullion_u + mw, z_sill + 0.001, z_apex - 0.001)

        if has_sill:
            su0, su1 = o.get('sill_u', (max(uo0 + 0.001, ui0 - frame_w - 0.003), min(uo1 - 0.001, ui1 + frame_w + 0.003)))
            sz0 = o.get('sill_z0', max(zo0 + 0.001, z_sill - sill_h))
            sz1 = z_sill - 0.0028  # 0.2mm inside frame bottom (3mm), 2.8mm below z_sill -> 0 Z-fighting!
            sd_in, sd_out = wall_d - out_sign * 0.003, wall_d + out_sign * sill_out
            if axis == 'x':
                add_box(am, su0, su1, min(sd_in, sd_out), max(sd_in, sd_out), sz0, sz1)
            else:
                add_box(am, min(sd_in, sd_out), max(sd_in, sd_out), su0, su1, sz0, sz1)

    def side_pier_gothic(wall_d, u0, u1, o, z_stops_left=None, z_stops_right=None):
        zo0, zo1 = o['z_out']
        z_mid = o['z_spring'] + 0.55 * (zo1 - o['z_spring'])
        zo = [zo0, o['z_sill'], o['z_spring'], z_mid, zo1]
        z_l = z_stops_left if z_stops_left is not None else zo
        z_r = z_stops_right if z_stops_right is not None else zo
        i, j = 0, 0
        while i < len(z_l) - 1 or j < len(z_r) - 1:
            if i < len(z_l) - 1 and j < len(z_r) - 1 and abs(z_l[i + 1] - z_r[j + 1]) < 1e-4:
                am.quad(gv(u0, wall_d, z_l[i]), gv(u1, wall_d, z_r[j]), gv(u1, wall_d, z_r[j + 1]), gv(u0, wall_d, z_l[i + 1]), out_n)
                i += 1; j += 1
            elif j == len(z_r) - 1 or (i < len(z_l) - 1 and z_l[i + 1] < z_r[j + 1]):
                am.face([gv(u0, wall_d, z_l[i]), gv(u1, wall_d, z_r[j]), gv(u0, wall_d, z_l[i + 1])], out_n)
                i += 1
            else:
                am.face([gv(u0, wall_d, z_l[i]), gv(u1, wall_d, z_r[j]), gv(u1, wall_d, z_r[j + 1])], out_n)
                j += 1

    return gv, wquad, wgrid, bridge_stops, emit_opening, side_pier_gothic, out_n


# ============================================================
# 4. UV UNWRAP, COLOR BAKE, LOD TRANSFER & EXPORTS
# ============================================================

def unwrap_and_pack_clean_uvs(obj, corners_xy=(), ridge_z_cutoff=0.80, sharp_crease_rad=1.15):
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')

    me = obj.data
    if not me.uv_layers:
        me.uv_layers.new(name="UVMap")

    bm = bmesh.from_edit_mesh(me)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            v0, v1 = e.verts[0].co, e.verts[1].co
            if corners_xy and abs(v0.x - v1.x) < 0.005 and abs(v0.y - v1.y) < 0.005 and abs(v0.z - v1.z) > 0.02:
                mx, my = 0.5 * (v0.x + v1.x), 0.5 * (v0.y + v1.y)
                for cx, cy in corners_xy:
                    if abs(mx - cx) < 0.006 and abs(my - cy) < 0.006:
                        e.seam = True
                        break
            n0, n1 = e.link_faces[0].normal, e.link_faces[1].normal
            if n0.z < 0.2 and n1.z < 0.2 and (v0.z > ridge_z_cutoff or v1.z > ridge_z_cutoff):
                e.seam = True
            elif e.calc_face_angle(0.0) > sharp_crease_rad:
                e.seam = True
    bmesh.update_edit_mesh(me)

    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.unwrap(method='CONFORMAL', fill_holes=True, correct_aspect=True, margin=0.005)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=True, rotate_method='CARDINAL', scale=True, merge_overlap=False, margin_method='SCALED', margin=0.004, shape_method='CONCAVE')
    bpy.ops.object.mode_set(mode='OBJECT')


def bake_color_only(hi_obj, lo_obj, out_png_path, size=2048, mat_name="M_Asset_Color", samples=8):
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples

    hi_mat = hi_obj.data.materials[0].copy()
    hi_mat.name = "M_HighColorEmit"
    nt = hi_mat.node_tree
    tex_node = next((n for n in nt.nodes if n.type == 'TEX_IMAGE' and n.image), None)
    out_node = next((n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    emit_node = nt.nodes.new('ShaderNodeEmission')
    emit_node.inputs['Strength'].default_value = 1.0
    if tex_node and tex_node.image:
        tex_node.image.colorspace_settings.name = 'sRGB'
        nt.links.new(tex_node.outputs['Color'], emit_node.inputs['Color'])
    nt.links.new(emit_node.outputs['Emission'], out_node.inputs['Surface'])
    hi_obj.data.materials[0] = hi_mat

    img = bpy.data.images.new(os.path.splitext(os.path.basename(out_png_path))[0], width=size, height=size, alpha=True, float_buffer=False)
    img.colorspace_settings.name = 'sRGB'
    img.pixels.foreach_set([0.0] * (size * size * 4))

    mat_bake = bpy.data.materials.new("M_BakeTarget")
    mat_bake.use_nodes = True
    bnt = mat_bake.node_tree
    bnt.nodes.clear()
    bo = bnt.nodes.new('ShaderNodeOutputMaterial')
    bb = bnt.nodes.new('ShaderNodeBsdfPrincipled')
    bt = bnt.nodes.new('ShaderNodeTexImage')
    bt.image = img
    bnt.links.new(bb.outputs['BSDF'], bo.inputs['Surface'])
    bt.select = True
    bnt.nodes.active = bt

    lo_obj.data.materials.clear()
    lo_obj.data.materials.append(mat_bake)
    bpy.ops.object.select_all(action='DESELECT')
    hi_obj.select_set(True)
    lo_obj.select_set(True)
    bpy.context.view_layer.objects.active = lo_obj

    sc.render.bake.use_selected_to_active = True
    sc.render.bake.cage_extrusion = 0.020
    sc.render.bake.max_ray_distance = 0.044
    sc.render.bake.margin = 7
    sc.render.bake.margin_type = 'EXTEND'
    sc.render.bake.use_clear = False
    bpy.ops.object.bake(type='EMIT')

    buf = np.empty(size * size * 4, dtype=np.float32)
    img.pixels.foreach_get(buf)
    arr = buf.reshape((size, size, 4))
    alpha = arr[..., 3]
    if (alpha <= 0.5).any():
        rgb = arr[..., :3].copy()
        valid = alpha > 0.5
        for _ in range(7):
            if valid.all():
                break
            acc = np.zeros_like(rgb)
            cnt = np.zeros(valid.shape, dtype=np.float32)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                sv = np.roll(valid, shift=(dy, dx), axis=(0, 1))
                acc += np.roll(rgb, shift=(dy, dx), axis=(0, 1)) * sv[..., None]
                cnt += sv
            fill = (~valid) & (cnt > 0)
            rgb[fill] = acc[fill] / cnt[fill, None]
            valid[fill] = True
        rgb[~valid] = 0.14
        arr[..., :3] = np.clip(rgb, 0.0, 1.0)
        arr[..., 3] = 1.0
        img.pixels.foreach_set(arr.ravel())

    os.makedirs(os.path.dirname(out_png_path), exist_ok=True)
    img.filepath_raw = out_png_path
    img.file_format = 'PNG'
    img.save()

    bpy.data.materials.remove(mat_bake)
    bpy.data.materials.remove(hi_mat)

    mat_final = bpy.data.materials.new(mat_name)
    mat_final.use_nodes = True
    fnt = mat_final.node_tree
    fnt.nodes.clear()
    f_out = fnt.nodes.new('ShaderNodeOutputMaterial')
    f_bsdf = fnt.nodes.new('ShaderNodeBsdfPrincipled')
    f_bsdf.inputs['Metallic'].default_value = 0.0
    f_bsdf.inputs['Roughness'].default_value = 0.88
    if 'Specular IOR Level' in f_bsdf.inputs:
        f_bsdf.inputs['Specular IOR Level'].default_value = 0.25
    f_tex = fnt.nodes.new('ShaderNodeTexImage')
    f_tex.image = img
    f_uv = fnt.nodes.new('ShaderNodeTexCoord')
    fnt.links.new(f_uv.outputs['UV'], f_tex.inputs['Vector'])
    fnt.links.new(f_tex.outputs['Color'], f_bsdf.inputs['Base Color'])
    fnt.links.new(f_bsdf.outputs['BSDF'], f_out.inputs['Surface'])

    lo_obj.data.materials.clear()
    lo_obj.data.materials.append(mat_final)
    return img, mat_final


def transfer_uv_and_finish(src_lod0, dst_obj, mat_final):
    dst_obj.data.materials.clear()
    dst_obj.data.materials.append(mat_final)
    if not dst_obj.data.uv_layers:
        dst_obj.data.uv_layers.new(name="UVMap")
    bpy.ops.object.select_all(action='DESELECT')
    src_lod0.select_set(True)
    dst_obj.select_set(True)
    bpy.context.view_layer.objects.active = dst_obj
    dt = dst_obj.modifiers.new("UVTransfer", 'DATA_TRANSFER')
    dt.object = src_lod0
    dt.use_loop_data = True
    dt.data_types_loops = {'UV'}
    dt.loop_mapping = 'POLYINTERP_NEAREST'
    bpy.ops.object.modifier_apply(modifier=dt.name)

    wn = dst_obj.modifiers.new("WeightedNormal", 'WEIGHTED_NORMAL')
    wn.keep_sharp = True
    wn.weight = 50


def poly_stats(obj):
    me = obj.data
    return {
        "tris": sum(max(0, len(p.vertices) - 2) for p in me.polygons),
        "polys": len(me.polygons),
        "quads": sum(1 for p in me.polygons if len(p.vertices) == 4),
        "pure_tris": sum(1 for p in me.polygons if len(p.vertices) == 3),
        "ngons": sum(1 for p in me.polygons if len(p.vertices) > 4),
        "verts": len(me.vertices),
    }


def export_assets(lod_objs, lod0, asset_prefix, out_dir):
    """Packs textures and exports .blend, standalone LOD0 .fbx, and multi-LOD Draco .glb."""
    os.makedirs(out_dir, exist_ok=True)
    bpy.ops.file.pack_all()
    blend_path = os.path.join(out_dir, f"{asset_prefix}.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)

    bpy.ops.object.select_all(action='DESELECT')
    lod0.select_set(True)
    bpy.context.view_layer.objects.active = lod0
    fbx_out = os.path.join(out_dir, f"{asset_prefix}_lod0.fbx")
    bpy.ops.export_scene.fbx(
        filepath=fbx_out, use_selection=True, apply_scale_options='FBX_SCALE_ALL',
        use_mesh_modifiers=True, path_mode='COPY', embed_textures=True, mesh_smooth_type='FACE',
    )

    bpy.ops.object.select_all(action='DESELECT')
    for ob in lod_objs:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = lod0
    glb_out = os.path.join(out_dir, f"{asset_prefix}.glb")
    export_kw = dict(
        filepath=glb_out, export_format='GLB', use_selection=True, export_apply=True,
        export_normals=True, export_yup=True, export_draco_mesh_compression_enable=True,
        export_draco_mesh_compression_level=6,
    )
    try:
        bpy.ops.export_scene.gltf(**export_kw, export_image_format='WEBP')
    except TypeError:
        bpy.ops.export_scene.gltf(**export_kw)

    return {
        "blend_path": blend_path,
        "fbx_path": fbx_out,
        "glb_path": glb_out,
        "fbx_kb": round(os.path.getsize(fbx_out) / 1024, 1),
        "glb_kb": round(os.path.getsize(glb_out) / 1024, 1),
        "blend_kb": round(os.path.getsize(blend_path) / 1024, 1),
    }


def stitch_grid_bpy(img_paths, cols, rows, out_png_path):
    """Stitches images into a cols x rows grid purely inside Blender using bpy.data.images + NumPy."""
    loaded = [bpy.data.images.load(p, check_existing=False) for p in img_paths]
    w, h = loaded[0].size[0], loaded[0].size[1]
    canvas = np.zeros((h * rows, w * cols, 4), dtype=np.float32)
    for idx, im in enumerate(loaded):
        buf = np.empty(w * h * 4, dtype=np.float32)
        im.pixels.foreach_get(buf)
        tile = buf.reshape((h, w, 4))
        c = idx % cols
        # Image pixels in Blender are bottom-up Y=0 at bottom row!
        r_from_top = idx // cols
        r_bottom = (rows - 1) - r_from_top
        canvas[r_bottom * h:(r_bottom + 1) * h, c * w:(c + 1) * w, :] = tile
        bpy.data.images.remove(im)

    out_im = bpy.data.images.new(os.path.basename(out_png_path), width=w * cols, height=h * rows, alpha=False)
    out_im.colorspace_settings.name = 'sRGB'
    out_im.pixels.foreach_set(canvas.ravel())
    out_im.filepath_raw = out_png_path
    out_im.file_format = 'PNG'
    out_im.save()
    bpy.data.images.remove(out_im)

