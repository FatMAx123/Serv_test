"""
Phase-1 Architectural High-Poly Inspector & 1mm BVHTree Blueprint Scanner.

Usage (headless Blender 4.x/5.x):
  blender -b --factory-startup --python-exit-code 1 -P inspect_and_blueprint.py -- \
      --input "<model.fbx|glb|obj>" --out "<retopo_dir>" [--tex "<basecolor.jpg>"]

Outputs in <retopo_dir>:
  - orig_metrics.json   (tris, verts, world BBox min/max/size, image count)
  - _blueprints.txt     (1mm facade plane slices, Z level transitions, roof slope ridges)
  - orig_4views.png     (2x2 perspective grid)
  - orig_orthos.png     (2x2 ortho facades: -Y, +Y, -X, +X)
  - orig_top.png        (900x900 top-down ortho)
"""

import argparse
import json
import math
import os
import sys
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from arch_retopo_core import stitch_grid_bpy


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="High-poly FBX/GLB/OBJ path")
    ap.add_argument("--out", required=True, help="Output directory")
    ap.add_argument("--tex", default="", help="Optional fallback Base Color image path")
    ns = ap.parse_args(argv)
    ns.input = os.path.abspath(ns.input)
    ns.out = os.path.abspath(ns.out)
    if ns.tex:
        ns.tex = os.path.abspath(ns.tex)
    return ns


def import_model(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise ValueError(f"Unsupported input format: {ext}")


def main():
    args = parse_args()
    os.makedirs(args.out, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    import_model(args.input)

    if args.tex and os.path.exists(args.tex):
        for img in bpy.data.images:
            if img.packed_file is None and not os.path.exists(bpy.path.abspath(img.filepath or "")):
                img.filepath = args.tex
                img.reload()

    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    if not meshes:
        raise RuntimeError("No MESH objects found in input model.")

    bpy.ops.object.select_all(action='DESELECT')
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    total_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)
    total_verts = sum(len(o.data.vertices) for o in meshes)

    hi_obj = max(meshes, key=lambda o: len(o.data.polygons))
    if len(meshes) > 1:
        hi_copy = hi_obj.copy()
        hi_copy.data = hi_obj.data.copy()
        bpy.context.scene.collection.objects.link(hi_copy)
        bpy.ops.object.select_all(action='DESELECT')
        for o in meshes:
            c = o.copy(); c.data = o.data.copy()
            bpy.context.scene.collection.objects.link(c)
            c.select_set(True)
        bpy.context.view_layer.objects.active = bpy.context.selected_objects[0]
        bpy.ops.object.join()
        bvh_target = bpy.context.view_layer.objects.active
    else:
        bvh_target = hi_obj

    deps = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(bvh_target, deps)

    w_mn = Vector((1e9, 1e9, 1e9))
    w_mx = Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        for v in o.data.vertices:
            for i in range(3):
                if v.co[i] < w_mn[i]: w_mn[i] = v.co[i]
                if v.co[i] > w_mx[i]: w_mx[i] = v.co[i]

    metrics = {
        "input": args.input,
        "meshes": len(meshes),
        "tris": total_tris,
        "verts": total_verts,
        "bbox_min": [round(v, 5) for v in w_mn],
        "bbox_max": [round(v, 5) for v in w_mx],
        "size": [round(w_mx[i] - w_mn[i], 5) for i in range(3)],
        "images": [{"name": im.name, "size": list(im.size)} for im in bpy.data.images],
    }
    with open(os.path.join(args.out, "orig_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    # Probe 1mm facade & roof slices into _blueprints.txt
    size = w_mx - w_mn
    center = (w_mn + w_mx) * 0.5
    lines = [
        f"=== 1MM BVHTREE BLUEPRINTS: {os.path.basename(args.input)} ===",
        f"BBox min={metrics['bbox_min']} max={metrics['bbox_max']} size={metrics['size']}",
        f"Tris={total_tris:,}, Verts={total_verts:,}",
        "",
    ]

    # Sample horizontal slices across Z (plinth / mid-floor / eave / gable)
    for frac in [0.05, 0.14, 0.25, 0.35, 0.50, 0.65]:
        z = w_mn.z + size.z * frac
        lines.append(f"--- Z-slice z={z:.4f} ({frac*100:.0f}% height) ---")
        # Front (-Y) & Back (+Y) scans along X
        xs = [w_mn.x + size.x * (0.08 + 0.84 * k / 16) for k in range(17)]
        f_hits, b_hits = [], []
        for x in xs:
            lf, _, _, _ = bvh.ray_cast(Vector((x, w_mn.y - 0.15, z)), Vector((0, 1, 0)), size.y + 0.3)
            lb, _, _, _ = bvh.ray_cast(Vector((x, w_mx.y + 0.15, z)), Vector((0, -1, 0)), size.y + 0.3)
            f_hits.append(f"({x:.3f}:{'None' if not lf else f'{lf.y:.4f}'})")
            b_hits.append(f"({x:.3f}:{'None' if not lb else f'{lb.y:.4f}'})")
        lines.append("  Front (-Y -> +Y): " + " ".join(f_hits))
        lines.append("  Back  (+Y -> -Y): " + " ".join(b_hits))

        # Left (-X) & Right (+X) scans along Y
        ys = [w_mn.y + size.y * (0.08 + 0.84 * k / 16) for k in range(17)]
        l_hits, r_hits = [], []
        for y in ys:
            ll, _, _, _ = bvh.ray_cast(Vector((w_mn.x - 0.15, y, z)), Vector((1, 0, 0)), size.x + 0.3)
            lr, _, _, _ = bvh.ray_cast(Vector((w_mx.x + 0.15, y, z)), Vector((-1, 0, 0)), size.x + 0.3)
            l_hits.append(f"({y:.3f}:{'None' if not ll else f'{ll.x:.4f}'})")
            r_hits.append(f"({y:.3f}:{'None' if not lr else f'{lr.x:.4f}'})")
        lines.append("  Left  (-X -> +X): " + " ".join(l_hits))
        lines.append("  Right (+X -> -X): " + " ".join(r_hits))

    # Top-down roof deck height map on 13x13 grid
    lines.append("")
    lines.append("--- Top-down Roof Z-Grid (13x13) ---")
    for r in range(13):
        y = w_mn.y + size.y * (r / 12.0)
        row_s = []
        for c in range(13):
            x = w_mn.x + size.x * (c / 12.0)
            loc, _, _, _ = bvh.ray_cast(Vector((x, y, w_mx.z + 0.15)), Vector((0, 0, -1)), size.z + 0.25)
            row_s.append(f"{loc.z:.3f}" if loc else "  .  ")
        lines.append(f"  y={y:+.3f}: " + " ".join(row_s))

    with open(os.path.join(args.out, "_blueprints.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    if bvh_target not in meshes:
        bpy.data.objects.remove(bvh_target, do_unlink=True)

    # Render Cycles inspection views
    sc = bpy.context.scene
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
        wb.inputs[0].default_value = (0.35, 0.37, 0.40, 1.0)
        wb.inputs[1].default_value = 0.85

    for name, rot_deg, energy, col in [
        ("KeySun", (48, 0, -40), 3.0, (1.0, 0.98, 0.95)),
        ("FillSun", (55, 0, 140), 1.4, (0.85, 0.90, 1.0)),
    ]:
        ld = bpy.data.lights.new(name, 'SUN')
        ld.energy, ld.color = energy, col
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        sc.collection.objects.link(lo)

    diag = max(size.x, size.y, size.z, 1e-4)
    cam_d = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam

    def look_at(pos, tgt):
        cam.location = Vector(pos)
        cam.rotation_euler = (Vector(tgt) - Vector(pos)).to_track_quat('-Z', 'Y').to_euler()

    sc.render.resolution_x, sc.render.resolution_y = 800, 600
    cam_d.type, cam_d.lens = 'PERSP', 50
    cam_d.clip_start, cam_d.clip_end = diag * 0.005, diag * 50.0
    dist = diag * 1.65

    persp_files = []
    for tag, pos in [
        ("fl", (-dist * 0.68, -dist * 0.68, center.z + dist * 0.42)),
        ("fr", ( dist * 0.68, -dist * 0.68, center.z + dist * 0.42)),
        ("bl", (-dist * 0.68,  dist * 0.68, center.z + dist * 0.42)),
        ("br", ( dist * 0.68,  dist * 0.68, center.z + dist * 0.42)),
    ]:
        look_at((center.x + pos[0], center.y + pos[1], pos[2]), center)
        fp = os.path.join(args.out, f"_orig_{tag}.png")
        sc.render.filepath = fp
        bpy.ops.render.render(write_still=True)
        persp_files.append(fp)

    cam_d.type = 'ORTHO'
    cam_d.ortho_scale = max(size.x, size.y, size.z) * 1.18
    od = diag * 2.5
    ortho_files = []
    for tag, pos in [
        ("negY", (center.x, center.y - od, center.z)),
        ("posY", (center.x, center.y + od, center.z)),
        ("negX", (center.x - od, center.y, center.z)),
        ("posX", (center.x + od, center.y, center.z)),
    ]:
        look_at(pos, center)
        fp = os.path.join(args.out, f"_ortho_{tag}.png")
        sc.render.filepath = fp
        bpy.ops.render.render(write_still=True)
        ortho_files.append(fp)

    sc.render.resolution_x, sc.render.resolution_y = 900, 900
    cam_d.ortho_scale = max(size.x, size.y) * 1.2
    cam.location = (center.x, center.y, w_mx.z + od)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    sc.render.filepath = os.path.join(args.out, "orig_top.png")
    bpy.ops.render.render(write_still=True)

    stitch_grid_bpy(persp_files, 2, 2, os.path.join(args.out, "orig_4views.png"))
    stitch_grid_bpy(ortho_files, 2, 2, os.path.join(args.out, "orig_orthos.png"))
    for fp in persp_files + ortho_files:
        if os.path.exists(fp):
            os.remove(fp)

    print(f"[Inspect] Done: {args.out} (tris={total_tris:,}, size={[round(s,4) for s in size]})")


if __name__ == "__main__":
    main()
