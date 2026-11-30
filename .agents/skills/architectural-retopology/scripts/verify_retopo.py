"""
Standalone Retopology Quality Auditor, Closeup Wireframe Verifier & WebP Encoder.

Usage (headless Blender 4.x/5.x):
  blender -b --factory-startup --python-exit-code 1 -P verify_retopo.py -- \
      --blend "<asset_retopo.blend>" --hi "<orig_high.fbx|glb>" --out "<out_dir>" \
      [--root-name "MedievalHouse_Retopo"] [--render-closeups] [--closeups-json "..."] [--encode-webp]

Validates every mandatory invariant across LODs:
  - open_edges_above_ground (z > 0.012) == 0
  - non_manifold == 0
  - zero_area_faces (3D area < 1e-8) == 0
  - degen_uv (UV area < 1e-8) == 0 on LOD0
  - BVHTree LO->HI surface deviations (flags >12mm verts/faces)
  - Optional 6-angle wireframe-over-shaded closeup collage (with use_even_offset=False!)
  - Optional PNG->WebP conversion via bpy/Pillow fallback
"""

import argparse
import json
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from arch_retopo_core import stitch_grid_bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", required=True)
    ap.add_argument("--hi", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--root-name", default="")
    ap.add_argument("--render-closeups", action="store_true")
    ap.add_argument("--closeups-json", default="")
    ap.add_argument("--encode-webp", action="store_true")
    ap.add_argument("--skip-audit-exit", action="store_true", help="Report findings in JSON even if open_edges > 0")
    ns = ap.parse_args(argv)
    ns.blend = os.path.abspath(ns.blend)
    ns.out = os.path.abspath(ns.out)
    if ns.hi:
        ns.hi = os.path.abspath(ns.hi)
    if ns.closeups_json:
        ns.closeups_json = os.path.abspath(ns.closeups_json)
    return ns


def import_hi(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    hi = max(meshes, key=lambda o: len(o.data.polygons))
    bpy.ops.object.select_all(action='DESELECT')
    hi.select_set(True)
    bpy.context.view_layer.objects.active = hi
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bvh_hi = BVHTree.FromObject(hi, bpy.context.evaluated_depsgraph_get())
    return hi, bvh_hi


def check_mesh_health(obj, bvh_hi=None):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()

    open_edges = []
    non_manifold = []
    for e in bm.edges:
        if len(e.link_faces) == 1:
            if e.verts[0].co.z > 0.012 or e.verts[1].co.z > 0.012:
                mid = (e.verts[0].co + e.verts[1].co) * 0.5
                open_edges.append(([round(c, 4) for c in mid], round(e.calc_length(), 4)))
        elif len(e.link_faces) > 2:
            mid = (e.verts[0].co + e.verts[1].co) * 0.5
            non_manifold.append([round(c, 4) for c in mid])

    zero_area = []
    degen_uv = []
    uv_lay = bm.loops.layers.uv.active
    for f in bm.faces:
        if f.calc_area() < 1e-8:
            c = f.calc_center_median()
            zero_area.append((f.index, [round(v, 4) for v in c]))
        if uv_lay is not None:
            uvs = [l[uv_lay].uv for l in f.loops]
            ua = abs(sum(uvs[k].x * uvs[(k + 1) % len(uvs)].y - uvs[(k + 1) % len(uvs)].x * uvs[k].y
                         for k in range(len(uvs)))) * 0.5
            if ua < 1e-8:
                c = f.calc_center_median()
                degen_uv.append((f.index, [round(v, 4) for v in c]))

    vert_devs = []
    face_devs = []
    if bvh_hi is not None:
        for v in bm.verts:
            loc, _, _, dist = bvh_hi.find_nearest(v.co)
            if loc is not None and dist > 0.012:
                vert_devs.append((round(dist, 4), [round(c, 4) for c in v.co], [round(c, 4) for c in loc]))
        vert_devs.sort(reverse=True, key=lambda x: x[0])

        for f in bm.faces:
            c = f.calc_center_median()
            loc, _, _, dist = bvh_hi.find_nearest(c)
            if loc is not None and dist > 0.012:
                face_devs.append((round(dist, 4), [round(x, 4) for x in c], [round(x, 4) for x in loc]))
        face_devs.sort(reverse=True, key=lambda x: x[0])

    bm.free()
    return {
        "verts": len(obj.data.vertices),
        "polys": len(obj.data.polygons),
        "tris": sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons),
        "open_edges_above_ground_count": len(open_edges),
        "open_edges_sample": open_edges[:25],
        "non_manifold_count": len(non_manifold),
        "non_manifold_sample": non_manifold[:25],
        "zero_area_faces_count": len(zero_area),
        "zero_area_faces_sample": zero_area[:15],
        "degen_uv_count": len(degen_uv),
        "degen_uv_sample": degen_uv[:15],
        "worst_lo_vert_devs_count_over_12mm": len(vert_devs),
        "worst_lo_verts": vert_devs[:20],
        "worst_lo_face_devs_count_over_12mm": len(face_devs),
        "worst_lo_faces": face_devs[:20],
    }


def render_closeups_from_blend(blend_path, target_name, out_dir, closeups_json):
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    sc = bpy.context.scene
    meshes = [o for o in sc.objects if o.type == 'MESH']
    target_obj = bpy.data.objects.get(target_name) if target_name else max(meshes, key=lambda o: len(o.data.polygons))

    for o in meshes:
        o.hide_render = (o != target_obj)
        o.hide_viewport = (o != target_obj)

    wire_obj = bpy.data.objects.new("CloseUp_WireOverlay", target_obj.data.copy())
    sc.collection.objects.link(wire_obj)
    wmat = bpy.data.materials.new("M_WireOverlay")
    wmat.use_nodes = True
    nt = wmat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value = (0.04, 0.04, 0.05, 1.0)
    nt.links.new(emit.outputs[0], out.inputs[0])
    wire_obj.data.materials.clear()
    wire_obj.data.materials.append(wmat)

    wmod = wire_obj.modifiers.new("Wireframe", 'WIREFRAME')
    wmod.thickness = 0.0005
    wmod.offset = 1.0
    wmod.use_replace = True
    wmod.use_boundary = True
    wmod.use_even_offset = False  # Critical: prevents thin-wedge thickness blowup!

    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 16
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = 'Standard'
    if not sc.world:
        sc.world = bpy.data.worlds.new("W")
    sc.world.use_nodes = True
    wb = sc.world.node_tree.nodes.get("Background")
    if wb:
        wb.inputs[0].default_value = (0.32, 0.34, 0.37, 1.0)
        wb.inputs[1].default_value = 0.85

    for o in list(sc.objects):
        if o.type == 'LIGHT':
            bpy.data.objects.remove(o, do_unlink=True)
    for name, rot_deg, energy, col in [
        ("KeySun", (48, 0, -40), 2.8, (1.0, 0.98, 0.95)),
        ("FillSun", (55, 0, 140), 1.5, (0.85, 0.90, 1.0)),
        ("UpFill", (-35, 0, 20), 0.7, (0.95, 0.95, 1.0)),
    ]:
        ld = bpy.data.lights.new(name, 'SUN')
        ld.energy, ld.color = energy, col
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        sc.collection.objects.link(lo)

    cam_d = bpy.data.cameras.new("CloseUpCam")
    cam_d.type, cam_d.lens, cam_d.clip_start, cam_d.clip_end = 'PERSP', 45, 0.005, 50.0
    cam = bpy.data.objects.new("CloseUpCam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = 800, 600

    if closeups_json and os.path.exists(closeups_json):
        shots = json.load(open(closeups_json, encoding="utf-8"))
    else:
        bb = [Vector(c) for c in target_obj.bound_box]
        mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
        mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
        ctr = (mn + mx) * 0.5
        sz = mx - mn
        d = max(sz.x, sz.y, sz.z)
        shots = [
            ["front_low", [ctr.x - d * 0.12, mn.y - d * 0.42, ctr.z * 0.62], [ctr.x - d * 0.05, mn.y, ctr.z * 0.55]],
            ["sw_eave",   [mn.x - d * 0.28, mn.y - d * 0.28, ctr.z * 0.75], [mn.x + sz.x * 0.15, mn.y + sz.y * 0.15, ctr.z * 0.90]],
            ["left_negX", [mn.x - d * 0.48, ctr.y - sz.y * 0.25, ctr.z * 1.1], [mn.x, ctr.y, ctr.z * 1.05]],
            ["front_top", [ctr.x - d * 0.22, mn.y - d * 0.44, ctr.z * 1.45], [ctr.x, mn.y, ctr.z * 1.3]],
            ["se_eave",   [mx.x + d * 0.34, mn.y - d * 0.34, ctr.z * 1.35], [mx.x - sz.x * 0.15, mn.y + sz.y * 0.10, ctr.z * 1.25]],
            ["back_ne",   [mx.x + d * 0.34, mx.y + d * 0.38, ctr.z * 1.15], [ctr.x + sz.x * 0.1, mx.y, ctr.z * 1.0]],
        ]

    cu_files = []
    for tag, pos, tgt in shots:
        cam.location = Vector(pos)
        cam.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat('-Z', 'Y').to_euler()
        fp = os.path.join(out_dir, f"_cu_{tag}.png")
        sc.render.filepath = fp
        bpy.ops.render.render(write_still=True)
        cu_files.append(fp)

    cols = 3 if len(cu_files) > 4 else 2
    rows = (len(cu_files) + cols - 1) // cols
    stitch_grid_bpy(cu_files, cols, rows, os.path.join(out_dir, "retopo_closeups.png"))
    for fp in cu_files:
        if os.path.exists(fp):
            os.remove(fp)


def encode_textures_webp(out_dir):
    tex_dir = os.path.join(out_dir, "textures")
    if not os.path.isdir(tex_dir):
        return []
    encoded = []
    img_settings = bpy.context.scene.render.image_settings
    prev_fmt = img_settings.file_format
    prev_qual = img_settings.quality
    try:
        for fn in os.listdir(tex_dir):
            if fn.lower().endswith(".png"):
                src = os.path.join(tex_dir, fn)
                dst = os.path.splitext(src)[0] + ".webp"
                im = bpy.data.images.load(src, check_existing=False)
                _ = im.size[0]  # Ensure pixel buffer loads from src before save_render
                try:
                    img_settings.file_format = 'WEBP'
                    img_settings.quality = 85
                    im.save_render(filepath=dst, scene=bpy.context.scene)
                    encoded.append((dst, round(os.path.getsize(dst) / 1024, 1)))
                finally:
                    bpy.data.images.remove(im)
    finally:
        img_settings.file_format = prev_fmt
        img_settings.quality = prev_qual
    return encoded


def main():
    args = parse_args()
    os.makedirs(args.out, exist_ok=True)

    bvh_hi = None
    if args.hi and os.path.exists(args.hi):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        _, bvh_hi = import_hi(args.hi)
        with bpy.data.libraries.load(args.blend, link=False) as (df, dt):
            dt.objects = list(df.objects)
        lo_objs = [o for o in dt.objects if o is not None and o.type == 'MESH']
        for o in lo_objs:
            bpy.context.scene.collection.objects.link(o)
    else:
        bpy.ops.wm.open_mainfile(filepath=args.blend)
        lo_objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']

    root_obj = bpy.data.objects.get(args.root_name) if args.root_name else max(lo_objs, key=lambda o: len(o.data.polygons))
    report = {"blend": args.blend, "lods": {}}
    for ob in sorted(lo_objs, key=lambda o: o.name):
        use_bvh = bvh_hi if (ob == root_obj) else None
        report["lods"][ob.name] = check_mesh_health(ob, bvh_hi=use_bvh)

    if args.encode_webp:
        report["webp_exports"] = encode_textures_webp(args.out)

    rep_path = os.path.join(args.out, "_audit_report.json")
    with open(rep_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    r0 = report["lods"][root_obj.name]
    print(f"[Verify] {root_obj.name}: tris={r0['tris']}, open_edges={r0['open_edges_above_ground_count']}, "
          f"non_manifold={r0['non_manifold_count']}, zero_area={r0['zero_area_faces_count']}, degen_uv={r0['degen_uv_count']}")

    if args.render_closeups:
        render_closeups_from_blend(args.blend, root_obj.name, args.out, args.closeups_json)

    if not args.skip_audit_exit:
        if r0["open_edges_above_ground_count"] > 0 or r0["non_manifold_count"] > 0 or r0["zero_area_faces_count"] > 0 or r0["degen_uv_count"] > 0:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
