# ============================================================
#  build_loose_bolt_glb.py — 3D моб loose_bolt (Атлас + Ключ + 3 LOD)
#
#  Запуск (headless Blender 5.2):
#    blender -b --factory-startup --python scripts/build_loose_bolt_glb.py
#
#  Вход (client/assets/mobs/loose_bolt/):
#    main.fbx            — базовый меш (1694 tris, 65 костей mixamorig)
#    Happy Idle.fbx      — клип idle
#    Walking.fbx         — клип walk
#    Run Forward.fbx     — клип run
#    kluch.fbx           — 3D модель гаечного ключа (323 tris)
#    textures/bolt.jpg   — текстура моба (4K)
#    textures/kluch.jpg  — текстура ключа (4K)
#    client/assets/Characters/engi/man/animations/ — Mixamo клипы для punch, attack, die
#
#  Выход (client/assets/mobs/loose_bolt/):
#    textures/loose_bolt_atlas.webp       — 2×1 атлас (1024×512) тело + ключ
#    textures/loose_bolt_atlas_lod1.webp  — 2×1 атлас LOD1 (512×256)
#    textures/loose_bolt_atlas_lod2.webp  — 2×1 атлас LOD2 (256×128)
#    loose_bolt.glb      — LOD0 Draco GLB (тело + ключ, единый атлас, 7 клипов)
#    loose_bolt_lod1.glb — LOD1 Draco GLB (~45% tris, 512×256 атлас, без клипов)
#    loose_bolt_lod2.glb — LOD2 Draco GLB (~20% tris, 256×128 атлас, без клипов)
#    kluch.glb           — отдельный Draco GLB ключа (для совместимости с шоурумом)
# ============================================================
import bpy
import bmesh
import os
import sys
import math
import json
import struct
import subprocess
import tempfile
from mathutils import Vector, Matrix, Quaternion, Euler
from mathutils.kdtree import KDTree

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MDIR = os.path.join(ROOT, 'client', 'assets', 'mobs', 'loose_bolt')
TEX_DIR = os.path.join(MDIR, 'textures')
MAN_ANIM_DIR = os.path.join(ROOT, 'client', 'assets', 'Characters', 'engi', 'man', 'animations')

TARGET_HEIGHT = 1.35    # соответствует shared/mob-db.js loose_bolt scale: 1.35
KLUCH_WORLD_LEN = 0.65  # длина гаечного ключа в метрах
OUT_FPS = 30
HIPS = 'mixamorig:Hips'

PYTHON_CANDIDATES = [
    r'C:\ProgramData\miniconda3\python.exe',
    r'C:\Python314\python.exe',
    'python',
]
PYTHON_PATH = next((p for p in PYTHON_CANDIDATES if p == 'python' or os.path.exists(p)), 'python')

# Нативные клипы loose_bolt (в той же папке)
MOB_OWN_CLIPS = {
    'Happy Idle.fbx': 'idle',
    'Walking.fbx': 'walk',
    'Run Forward.fbx': 'run',
}

# Дополнительные боевые/смертельные клипы (punch.fbx и die.fbx в папке являются
# пустыми копиями main.fbx без анимаций → ретаргетим из Mixamo-библиотеки man/animations)
EXTRA_RETARGET_CLIPS = {
    'Boxing.fbx': 'punch',
    'Sword And Shield Slash.fbx': 'attack',
    'Sword And Shield Death.fbx': 'die',
    'Flying Back Death.fbx': 'death_back',
}

IN_PLACE = {'idle', 'walk', 'run'}
LOCO_CLEARANCE_CLIPS = {'walk', 'run'}  # небольшой отвод правого плеча, чтобы ключ не задевал ногу

# Раскладка 2×1 атласа (Bolt слева [0..0.5], Kluch справа [0.5..1.0]) + поля от mipmap bleed
ATLAS_PAD_FRAC = 1 / 128
ATLAS_SPECS = [
    ('loose_bolt_atlas.webp', 1024, 512),
    ('loose_bolt_atlas_lod1.webp', 512, 256),
    ('loose_bolt_atlas_lod2.webp', 256, 128),
]
LOD_RATIOS = [
    ('loose_bolt_lod1.glb', 0.45, 1),
    ('loose_bolt_lod2.glb', 0.20, 2),
]
KLUCH_ATTACH_POS = Vector((0.004, 0.088, -0.022))
KLUCH_ATTACH_ROT = Euler((0.0, 0.0, 1.918), 'XYZ').to_matrix().to_4x4()


def log(*a):
    print('[loose_bolt]', *a, flush=True)


def build_atlases(bolt_jpg, kluch_jpg, out_dir, quality=82):
    """Собирает 2×1 WebP-атласы (Bolt + Kluch) с edge-padding для LOD0/LOD1/LOD2."""
    os.makedirs(out_dir, exist_ok=True)
    specs_json = json.dumps([[os.path.join(out_dir, f), w, h] for f, w, h in ATLAS_SPECS])
    py_code = f"""
import json, numpy as np
from PIL import Image, features
assert features.check('webp'), 'Pillow WebP required'
bolt = Image.open(r"{bolt_jpg}").convert('RGB')
kluch = Image.open(r"{kluch_jpg}").convert('RGB')
pad_frac = {ATLAS_PAD_FRAC}
for out_path, w, h in json.loads(r'''{specs_json}'''):
    qw = w // 2
    qh = h
    pad_x = max(1, round(qw * pad_frac))
    pad_y = max(1, round(qh * pad_frac))
    in_w = qw - 2 * pad_x
    in_h = qh - 2 * pad_y
    atlas = Image.new('RGB', (w, h))
    for col, src in ((0, bolt), (1, kluch)):
        tile = np.asarray(src.resize((in_w, in_h), Image.Resampling.LANCZOS))
        tile = np.pad(tile, ((pad_y, pad_y), (pad_x, pad_x), (0, 0)), mode='edge')
        atlas.paste(Image.fromarray(tile), (col * qw, 0))
    atlas.save(out_path, 'WEBP', quality={quality}, method=6)
"""
    subprocess.run([PYTHON_PATH, '-c', py_code], check=True)
    paths = []
    for fname, w, h in ATLAS_SPECS:
        p = os.path.join(out_dir, fname)
        log(f'Atlas {fname} ({w}x{h}) -> {os.path.getsize(p)/1024:.1f} KB')
        paths.append(p)
    return paths


def remap_mesh_uv_tile(mesh_obj, col, num_cols=2, pad_frac=ATLAS_PAD_FRAC):
    """Перекладывает UV в колонку col атласа с отступом pad_frac."""
    if not mesh_obj.data.uv_layers:
        return
    u0 = col / float(num_cols)
    cw = 1.0 / float(num_cols)
    pad_u = cw * pad_frac
    pad_v = pad_frac
    su = cw - 2.0 * pad_u
    sv = 1.0 - 2.0 * pad_v
    uv_data = mesh_obj.data.uv_layers.active.data
    for loop in uv_data:
        u = max(0.0, min(1.0, loop.uv[0]))
        v = max(0.0, min(1.0, loop.uv[1]))
        loop.uv[0] = u0 + pad_u + u * su
        loop.uv[1] = pad_v + v * sv


def make_webp_temp(src_img_path, max_dim=1024, quality=82):
    """Конвертирует JPG/PNG в оптимизированный WebP во временном файле для встраивания в GLB."""
    fd, tmp_webp = tempfile.mkstemp(suffix='.webp', prefix='ps_lb_')
    os.close(fd)
    py_code = f"""
from PIL import Image
src = r"{src_img_path}"
dst = r"{tmp_webp}"
with Image.open(src) as img:
    if img.mode not in ('RGB', 'RGBA'):
        img = img.convert('RGBA' if 'A' in img.mode else 'RGB')
    w, h = img.size
    if max(w, h) > {max_dim}:
        s = {max_dim} / max(w, h)
        img = img.resize((int(w * s), int(h * s)), Image.Resampling.LANCZOS)
    img.save(dst, 'WEBP', quality={quality}, method=6)
"""
    subprocess.run([PYTHON_PATH, '-c', py_code], check=True)
    log(f'WebP {os.path.basename(src_img_path)} -> {os.path.getsize(tmp_webp)/1024:.1f} KB')
    return tmp_webp


def import_fbx(path):
    before = set(bpy.data.objects)
    acts_before = set(bpy.data.actions)
    bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False)
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    new = [o for o in bpy.data.objects if o not in before]
    acts = [a for a in bpy.data.actions if a not in acts_before]
    return new, acts, fps


def delete_objs(objs):
    for o in list(objs):
        bpy.data.objects.remove(o, do_unlink=True)


def select_only(objs, active=None):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objs[0] if objs else None)


def set_principled_webp(mat_name, webp_path, roughness=0.72, metallic=0.15):
    mat = bpy.data.materials.new(mat_name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images.load(webp_path)
    nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    bsdf.inputs['Roughness'].default_value = roughness
    bsdf.inputs['Metallic'].default_value = metallic
    return mat


def deg_euler(x, y, z):
    return Euler((math.radians(x), math.radians(y), math.radians(z)), 'XYZ').to_quaternion()


# ─── 1. Сборка kluch.glb ─────────────────────────────────────
log('Building kluch.glb...')
tmp_kluch_webp = make_webp_temp(os.path.join(TEX_DIR, 'kluch.jpg'), max_dim=1024, quality=82)
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    k_new, k_acts, _ = import_fbx(os.path.join(MDIR, 'kluch.fbx'))
    kluch = next(o for o in k_new if o.type == 'MESH')
    delete_objs([o for o in k_new if o is not kluch])
    for a in k_acts:
        bpy.data.actions.remove(a)

    # Нормализация: центр хвата рукояти (z=0.25 в исходнике) -> (0,0,0),
    # ось от торца рукояти к губкам ключа -> +Z (в glTF станет +Y), длина KLUCH_WORLD_LEN
    mw_k = kluch.matrix_world.copy()
    orig_zs = [(mw_k @ v.co).z for v in kluch.data.vertices]
    orig_len = max(orig_zs) - min(orig_zs)
    ks = KLUCH_WORLD_LEN / orig_len
    grip_orig = Vector((-0.007, 0.011, 0.25))
    kluch.data.transform(Matrix.Scale(ks, 4) @ Matrix.Translation(-grip_orig) @ mw_k)
    kluch.matrix_world = Matrix.Identity(4)
    kluch.name = 'Kluch'
    kluch.data.name = 'Kluch'

    k_mat = set_principled_webp('kluch_mat', tmp_kluch_webp, roughness=0.42, metallic=0.68)
    kluch.data.materials.clear()
    kluch.data.materials.append(k_mat)

    out_kluch_glb = os.path.join(MDIR, 'kluch.glb')
    select_only([kluch], kluch)
    bpy.ops.export_scene.gltf(
        filepath=out_kluch_glb,
        export_format='GLB',
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials='EXPORT',
        export_image_format='AUTO',
        export_animations=False,
        export_draco_mesh_compression_enable=True,
        export_draco_mesh_compression_level=7,
        export_draco_position_quantization=14,
        export_draco_normal_quantization=10,
        export_draco_texcoord_quantization=12,
    )
    log(f'Exported kluch.glb: {os.path.getsize(out_kluch_glb)/1024:.1f} KB')
finally:
    if os.path.exists(tmp_kluch_webp):
        os.remove(tmp_kluch_webp)


# ─── 2. Сборка loose_bolt.glb (+ Атлас 2×1, встроенный Kluch, 3 LOD) ──
log('Building 2x1 WebP atlases and loose_bolt LOD0/LOD1/LOD2...')
atlas_paths = build_atlases(
    os.path.join(TEX_DIR, 'bolt.jpg'),
    os.path.join(TEX_DIR, 'kluch.jpg'),
    TEX_DIR,
    quality=82,
)
tmp_bolt_webp = None
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    src_new, src_acts, _ = import_fbx(os.path.join(MDIR, 'main.fbx'))
    arm = next(o for o in src_new if o.type == 'ARMATURE')
    mesh = next(o for o in src_new if o.type == 'MESH')
    delete_objs([o for o in src_new if o not in (arm, mesh)])
    for a in src_acts:
        bpy.data.actions.remove(a)

    arm.name = 'Armature'
    arm.data.name = 'Armature'
    mesh.name = 'LooseBolt'
    mesh.data.name = 'LooseBolt'

    # Масштабируем в TARGET_HEIGHT (1.35м), ноги на z=0, центр X=0
    mw_m = mesh.matrix_world.copy()
    mesh.parent = None
    mesh.matrix_world = mw_m
    bpy.context.view_layer.update()
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    xs = [(mesh.matrix_world @ v.co).x for v in mesh.data.vertices]
    src_h = max(zs) - min(zs)
    S = TARGET_HEIGHT / src_h
    x_center = (min(xs) + max(xs)) / 2.0
    fix = Matrix.Scale(S, 4) @ Matrix.Translation((-x_center, 0, -min(zs)))
    for o in [arm, mesh]:
        o.matrix_world = fix @ o.matrix_world
    select_only([arm, mesh], arm)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    log(f'Scaled {src_h:.4f}m -> {TARGET_HEIGHT:.4f}m (x{S:.3f})')

    mesh.parent = arm
    mesh.matrix_parent_inverse = Matrix.Identity(4)
    for m in [m for m in mesh.modifiers if m.type == 'ARMATURE']:
        mesh.modifiers.remove(m)
    mesh.modifiers.new('Armature', 'ARMATURE').object = arm
    remap_mesh_uv_tile(mesh, 0)

    # Симметричное исправление правой руки/кисти/пальцев по зеркалу левой стороны
    # (в исходном main.fbx кости RightHand были перевёрнуты, что вызывало скручивание предплечья на -172°)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    eb = arm.data.edit_bones
    def mirror_vec(v):
        return Vector((-v.x, v.y, v.z))

    for lb in [b for b in eb if b.name.startswith('mixamorig:Left') and any(k in b.name for k in ('Shoulder', 'Arm', 'Hand'))]:
        r_name = lb.name.replace('mixamorig:Left', 'mixamorig:Right')
        if r_name not in eb:
            continue
        rb = eb[r_name]
        rb.head = mirror_vec(lb.head)
        rb.tail = mirror_vec(lb.tail)
        y_ax = (rb.tail - rb.head).normalized()
        z_orig = mirror_vec(lb.z_axis).normalized()
        x_ax = y_ax.cross(z_orig).normalized()
        z_ax = x_ax.cross(y_ax).normalized()
        rb.align_roll(z_ax)
    bpy.ops.object.mode_set(mode='OBJECT')

    # Зеркалируем веса вершин на правой кисти с левой стороны через KDTree
    kd = KDTree(len(mesh.data.vertices))
    for i, v in enumerate(mesh.data.vertices):
        if v.co.x > 0.05:
            kd.insert(v.co, i)
    kd.balance()

    gn = {g.index: g.name for g in mesh.vertex_groups}
    def get_vw(vi):
        return {gn[ge.group]: ge.weight for ge in mesh.data.vertices[vi].groups if ge.weight > 0}
    def set_vw(vi, wdict):
        for g in mesh.vertex_groups:
            g.remove([vi])
        for name, val in wdict.items():
            grp = mesh.vertex_groups.get(name) or mesh.vertex_groups.new(name=name)
            grp.add([vi], val, 'REPLACE')

    x_wrist_thresh = -0.34 * S
    mirrored_cnt = 0
    for i, v in enumerate(mesh.data.vertices):
        if v.co.x < x_wrist_thresh:
            mir = Vector((-v.co.x, v.co.y, v.co.z))
            _, idx, _ = kd.find(mir)
            lw = get_vw(idx)
            rw = {}
            for k, val in lw.items():
                rk = k.replace('mixamorig:Left', 'mixamorig:Right') if 'mixamorig:Left' in k else k
                rw[rk] = rw.get(rk, 0.0) + val
            s = sum(rw.values())
            if s > 0:
                set_vw(i, {k: val / s for k, val in rw.items()})
                mirrored_cnt += 1
    log(f'Mirrored right-hand vertex weights: {mirrored_cnt} verts')

    # Жёсткая привязка головы (болт, глаза, мигалка, антенна) на 100% к mixamorig:Head
    # и очистка паразитного влияния Head на плечи / плечевых костей на шею.
    n_verts = len(mesh.data.vertices)
    adj = [[] for _ in range(n_verts)]
    for e in mesh.data.edges:
        a, b = e.vertices
        adj[a].append(b)
        adj[b].append(a)
    vis = [False] * n_verts
    head_verts = set()
    for start_i in range(n_verts):
        if vis[start_i]:
            continue
        stack = [start_i]
        vis[start_i] = True
        comp = []
        while stack:
            u = stack.pop()
            comp.append(u)
            for nb in adj[u]:
                if not vis[nb]:
                    vis[nb] = True
                    stack.append(nb)
        min_z = min(mesh.data.vertices[idx].co.z for idx in comp)
        if min_z >= 0.635 * S:
            head_verts.update(comp)

    for vi in head_verts:
        set_vw(vi, {'mixamorig:Head': 1.0})

    stripped_body_head = 0
    stripped_neck_arm = 0
    for i, v in enumerate(mesh.data.vertices):
        if i in head_verts:
            continue
        w = get_vw(i)
        changed = False
        if 'mixamorig:Head' in w and len(w) > 1:
            del w['mixamorig:Head']
            changed = True
            stripped_body_head += 1
        # На узкой шее под головой убираем паразитное влияние плеч/рук
        if v.co.z >= 0.605 * S and abs(v.co.x) < 0.045 * S:
            for b_arm in ('mixamorig:LeftShoulder', 'mixamorig:RightShoulder', 'mixamorig:LeftArm', 'mixamorig:RightArm'):
                if b_arm in w and len(w) > 1:
                    del w[b_arm]
                    changed = True
                    stripped_neck_arm += 1
        if changed:
            s = sum(w.values())
            if s > 0:
                set_vw(i, {k: val / s for k, val in w.items()})
    log(f'Rigid head lock: {len(head_verts)} head verts -> 100% Head; stripped Head from body={stripped_body_head}, Shoulder from neck={stripped_neck_arm}')

    # Лимит <=4 весов на вершину (стандарт glTF / Three.js)
    for v in mesh.data.vertices:
        w = get_vw(v.index)
        items = sorted(w.items(), key=lambda kv: -kv[1])[:4]
        items = [(n, x) for n, x in items if x >= 0.01] or items[:1]
        s = sum(x for _, x in items)
        nw = {n: x / s for n, x in items}
        if nw != w:
            set_vw(v.index, nw)
    used_g = {ge.group for v in mesh.data.vertices for ge in v.groups}
    for gname in [g.name for g in mesh.vertex_groups if g.index not in used_g]:
        mesh.vertex_groups.remove(mesh.vertex_groups[gname])

    arm.data.pose_position = 'POSE'
    for b in arm.data.bones:
        b.use_deform = not b.name.endswith('_End')
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.matrix_basis = Matrix.Identity(4)

    # Встраиваем Kluch в кость mixamorig:RightHand с общим 2×1 атласом (колонка 1)
    k_new, k_acts, _ = import_fbx(os.path.join(MDIR, 'kluch.fbx'))
    kluch_mesh = next(o for o in k_new if o.type == 'MESH')
    delete_objs([o for o in k_new if o is not kluch_mesh])
    for a in k_acts:
        bpy.data.actions.remove(a)

    mw_k = kluch_mesh.matrix_world.copy()
    orig_zs = [(mw_k @ v.co).z for v in kluch_mesh.data.vertices]
    orig_len = max(orig_zs) - min(orig_zs)
    ks = KLUCH_WORLD_LEN / orig_len
    grip_orig = Vector((-0.007, 0.011, 0.25))
    norm_mat = Matrix.Scale(ks, 4) @ Matrix.Translation(-grip_orig) @ mw_k
    rh_mat_local = arm.data.bones['mixamorig:RightHand'].matrix_local.copy()
    rx_m90 = Euler((-math.pi / 2.0, 0.0, 0.0), 'XYZ').to_matrix().to_4x4()
    kluch_to_arm = rh_mat_local @ Matrix.Translation(KLUCH_ATTACH_POS) @ KLUCH_ATTACH_ROT @ rx_m90 @ norm_mat
    kluch_mesh.data.transform(kluch_to_arm)
    kluch_mesh.matrix_world = Matrix.Identity(4)
    kluch_mesh.name = 'Kluch'
    kluch_mesh.data.name = 'Kluch'
    kluch_mesh.parent = arm
    kluch_mesh.matrix_parent_inverse = Matrix.Identity(4)
    for mod in [m for m in kluch_mesh.modifiers if m.type == 'ARMATURE']:
        kluch_mesh.modifiers.remove(mod)
    kluch_mesh.modifiers.new('Armature', 'ARMATURE').object = arm
    kluch_mesh.vertex_groups.clear()
    rh_vg = kluch_mesh.vertex_groups.new(name='mixamorig:RightHand')
    rh_vg.add(list(range(len(kluch_mesh.data.vertices))), 1.0, 'REPLACE')
    remap_mesh_uv_tile(kluch_mesh, 1)

    # Единый материал с 2×1 WebP-атласом 1024×512 (тело + ключ = 1 материал / 1 draw call в инстансах)
    atlas_mat = set_principled_webp('loose_bolt_atlas_mat', atlas_paths[0], roughness=0.62, metallic=0.25)
    for mobj in (mesh, kluch_mesh):
        mobj.data.materials.clear()
        mobj.data.materials.append(atlas_mat)
    for img in list(bpy.data.images):
        if not img.users:
            bpy.data.images.remove(img)
    for m in list(bpy.data.materials):
        if not m.users and m is not atlas_mat:
            bpy.data.materials.remove(m)

    # ─── Ретаргет анимаций ────────────────────────────────────
    tgt_rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
    tgt_dir = {b.name: (b.tail_local - b.head_local) for b in arm.data.bones}
    tgt_parent = {b.name: (b.parent.name if b.parent else None) for b in arm.data.bones}
    order = []
    def _walk(b):
        order.append(b.name)
        for c in b.children:
            _walk(c)
    for b in arm.data.bones:
        if not b.parent:
            _walk(b)

    LEG_CHAIN = [
        ('mixamorig:LeftUpLeg', 'mixamorig:LeftLeg', 'mixamorig:LeftFoot'),
        ('mixamorig:RightUpLeg', 'mixamorig:RightLeg', 'mixamorig:RightFoot'),
    ]
    def leg_len(head_of):
        return sum((head_of(a) - head_of(b)).length + (head_of(b) - head_of(c)).length for a, b, c in LEG_CHAIN) / 2
    tgt_leg = leg_len(lambda n: tgt_rest[n].translation)

    # Сэмплы тела и стоп для ground_fix
    FOOT_BONES = {f'mixamorig:{s}{b}' for s in ('Left', 'Right') for b in ('Foot', 'ToeBase', 'Toe_End')}
    GROUND_TOL_BODY = 0.003
    GROUND_TOL_FOOT = 0.002
    GROUND_SAMPLES = {}
    _gn = {g.index: g.name for g in mesh.vertex_groups}
    for _v in mesh.data.vertices:
        inf = [(_gn[g.group], g.weight) for g in _v.groups if g.weight > 0 and _gn[g.group] in tgt_rest]
        if inf:
            dom = max(inf, key=lambda x: x[1])[0]
            s = sum(w for _, w in inf)
            GROUND_SAMPLES.setdefault(dom, []).append([(bn, w / s, tgt_rest[bn].inverted() @ _v.co) for bn, w in inf])

    def _smooth(vals, r=2):
        n = len(vals)
        win = lambda seq, i: seq[max(0, i - r):min(n, i + r + 1)]
        mx = [max(win(vals, i)) for i in range(n)]
        return [sum(win(mx, i)) / len(win(mx, i)) for i in range(n)]

    def _min_z(P, bones):
        m = 9.0
        for bn in bones:
            for vert in GROUND_SAMPLES.get(bn, ()):
                z = sum(w * (P[b] @ p).z for b, w, p in vert)
                if z < m:
                    m = z
        return m

    def ground_fix(clip_name, keys, poses):
        rt_h = tgt_rest[HIPS]
        body_bones = [b for b in GROUND_SAMPLES if b not in FOOT_BONES]
        lift = [max(0.0, -_min_z(P, body_bones) - GROUND_TOL_BODY) for P in poses]
        if max(lift) > 0:
            lift = _smooth(lift)
            for k, P in enumerate(poses):
                if lift[k] <= 0:
                    continue
                T = Matrix.Translation((0, 0, lift[k]))
                for bn in P:
                    P[bn] = T @ P[bn]
                loc, rot = keys[HIPS][k]
                Bk = Matrix.Translation(loc) @ rot.to_matrix().to_4x4()
                loc2, rot2, _ = (rt_h.inverted() @ T @ rt_h @ Bk).decompose()
                keys[HIPS][k] = (loc2, rot2)
        ik = {}
        for side in ('Left', 'Right'):
            up, leg, foot = (f'mixamorig:{side}{b}' for b in ('UpLeg', 'Leg', 'Foot'))
            fb = [b for b in FOOT_BONES if b.startswith(f'mixamorig:{side}')]
            need = [max(0.0, -_min_z(P, fb) - GROUND_TOL_FOOT) for P in poses]
            ik[side] = max(need)
            if max(need) <= 0:
                continue
            need = _smooth(need)
            a = (tgt_rest[leg].translation - tgt_rest[up].translation).length
            b = (tgt_rest[foot].translation - tgt_rest[leg].translation).length
            for k, P in enumerate(poses):
                if need[k] <= 1e-4:
                    continue
                H, K, A = P[up].translation, P[leg].translation, P[foot].translation
                dv = A + Vector((0, 0, need[k])) - H
                d = min(max(dv.length, abs(a - b) + 1e-4), a + b - 1e-4)
                u = dv.normalized()
                A2 = H + u * d
                nrm = (K - H).cross(A - H)
                if nrm.length < 1e-7:
                    nrm = P[up].to_quaternion() @ Vector((1, 0, 0))
                nrm.normalize()
                al = math.acos(max(-1.0, min(1.0, (a * a + d * d - b * b) / (2 * a * d))))
                K1 = H + (Quaternion(nrm, al) @ u) * a
                K2 = H + (Quaternion(nrm, -al) @ u) * a
                K2 = K1 if (K1 - K).length <= (K2 - K).length else K2
                q_up = (K - H).normalized().rotation_difference((K2 - H).normalized())
                q_leg = (A - K).normalized().rotation_difference((A2 - K2).normalized())
                Pu = Matrix.Translation(H) @ (q_up @ P[up].to_quaternion()).to_matrix().to_4x4()
                Pl = Matrix.Translation(K2) @ (q_leg @ P[leg].to_quaternion()).to_matrix().to_4x4()
                Pf = Matrix.Translation(A2) @ P[foot].to_quaternion().to_matrix().to_4x4()
                for bn, Pn, Ppar in ((up, Pu, P[tgt_parent[up]]), (leg, Pl, Pu), (foot, Pf, Pl)):
                    base = Ppar @ tgt_rest[tgt_parent[bn]].inverted() @ tgt_rest[bn]
                    keys[bn][k] = (keys[bn][k][0], base.to_quaternion().inverted() @ Pn.to_quaternion())
                P[up], P[leg], P[foot] = Pu, Pl, Pf
        if max(lift) > 0.002 or max(ik.values()) > 0.002:
            log(f'  {clip_name}: ground lift {max(lift)*100:.1f} cm, foot IK L {ik["Left"]*100:.1f} R {ik["Right"]*100:.1f} cm')

    def new_action(name):
        act = bpy.data.actions.new(name)
        slot = act.slots.new(id_type='OBJECT', name='Armature')
        layer = act.layers.new('Layer')
        strip = layer.strips.new(type='KEYFRAME')
        cb = strip.channelbag(slot, ensure=True)
        return act, slot, cb

    def retarget(src_arm, src_act, src_fps, clip_name, is_own_mob_clip):
        sc = bpy.context.scene
        if src_arm.animation_data:
            src_arm.animation_data.action = None
        sc.frame_set(0)
        bpy.context.view_layer.update()

        mw0 = src_arm.matrix_world.copy()
        src_rest_w = {b.name: mw0 @ b.matrix_local for b in src_arm.data.bones}
        src_names = {b.name for b in src_arm.data.bones}
        align = {}
        for b in src_arm.data.bones:
            sd = (mw0 @ b.tail_local) - (mw0 @ b.head_local)
            td = tgt_dir.get(b.name)
            if td is not None and sd.length > 1e-6 and td.length > 1e-6:
                align[b.name] = td.normalized().rotation_difference(sd.normalized())

        ratio = tgt_leg / leg_len(lambda n: src_rest_w[n].translation)

        ad = src_arm.animation_data or src_arm.animation_data_create()
        ad.action = src_act
        if src_act.slots and ad.action_slot is None:
            ad.action_slot = src_act.slots[0]
        lo, hi = src_act.frame_range[0], src_act.frame_range[1]
        dur = (hi - lo) / src_fps
        n = int(round(dur * OUT_FPS)) + 1

        keys = {bn: [] for bn in order}
        hips_track = []
        poses = []
        # Предотвод правого плеча на клипах бега/ходьбы, чтобы гаечный ключ свободно проходил мимо бедра
        q_arm_clear = Quaternion(Vector((0, 1, 0)), math.radians(-8.0)) if clip_name in LOCO_CLEARANCE_CLIPS else None

        for f_i in range(n):
            f = lo + f_i * src_fps / OUT_FPS
            fi = int(math.floor(f))
            sc.frame_set(fi, subframe=f - fi)
            mw = src_arm.matrix_world
            pose_t = {}
            for bn in order:
                rt = tgt_rest[bn]
                rq = align.get(bn, Quaternion()) @ rt.to_quaternion()

                if is_own_mob_clip and bn == 'mixamorig:RightHand':
                    # Снимаем 180°-скручивание запястья, сохраняя направление кисти Y и дорсальную ось Z от предплечья
                    pb_s = src_arm.pose.bones[bn]
                    y_target = (mw @ pb_s.matrix).to_3x3().col[1].normalized()
                    z_dorsal = pose_t['mixamorig:RightForeArm'].to_3x3().col[2].normalized()
                    x_hand = y_target.cross(z_dorsal).normalized()
                    z_hand = x_hand.cross(y_target).normalized()
                    q_t = Matrix((x_hand, y_target, z_hand)).transposed().to_quaternion()
                elif is_own_mob_clip and bn.startswith('mixamorig:RightHand') and bn != 'mixamorig:RightHand':
                    # В нативных клипах у исходника правые пальцы были перепутаны — оставляем мягкий раскрытый покой
                    # (при экипировке kluch их мгновенно сжимает кулак в шоуруме)
                    q_t = None
                elif bn in src_names:
                    pb = src_arm.pose.bones[bn]
                    d = (mw @ pb.matrix).to_quaternion() @ src_rest_w[bn].to_quaternion().inverted()
                    if q_arm_clear is not None and bn == 'mixamorig:RightArm':
                        d = q_arm_clear @ d
                    q_t = d @ rq
                else:
                    q_t = None

                par = tgt_parent[bn]
                if par is None:
                    hp = (mw @ src_arm.pose.bones[bn].matrix).translation
                    pos = rt.translation + (hp - src_rest_w[bn].translation) * ratio
                    q_t = q_t or rt.to_quaternion()
                    P = Matrix.Translation(pos) @ q_t.to_matrix().to_4x4()
                    B = rt.inverted() @ P
                else:
                    Pp, Rp = pose_t[par], tgt_rest[par]
                    base = Pp @ Rp.inverted() @ rt
                    bq = Quaternion() if q_t is None else base.to_quaternion().inverted() @ q_t
                    B = bq.to_matrix().to_4x4()
                    P = base @ B
                pose_t[bn] = P
                loc, rot, _ = B.decompose()
                keys[bn].append((loc, rot))
            hips_track.append(pose_t[HIPS].translation.copy())
            poses.append(pose_t)

        if clip_name in IN_PLACE and n > 1:
            d0, d1 = hips_track[0], hips_track[-1]
            drift = Vector((d1.x - d0.x, d1.y - d0.y, 0))
            if drift.length > 0.02:
                rt = tgt_rest[HIPS]
                for f_i in range(n):
                    t = f_i / (n - 1)
                    wp = hips_track[f_i] - drift * t
                    q = keys[HIPS][f_i][1]
                    P = Matrix.Translation(wp) @ (rt.to_quaternion() @ q).to_matrix().to_4x4()
                    loc, rot, _ = (rt.inverted() @ P).decompose()
                    keys[HIPS][f_i] = (loc, rot)
                log(f'  {clip_name}: removed root drift {drift.length:.3f} m')

        ground_fix(clip_name, keys, poses)

        act, slot, cb = new_action(clip_name)
        for bn in order:
            seq = keys[bn]
            prev = None
            qs = []
            for _, q in seq:
                q = q.copy()
                if prev is not None and prev.dot(q) < 0:
                    q.negate()
                qs.append(q)
                prev = q
            pbp = f'pose.bones["{bn}"]'
            for i in range(4):
                fc = cb.fcurves.new(pbp + '.rotation_quaternion', index=i, group_name=bn)
                fc.keyframe_points.add(n)
                co = []
                for f_i in range(n):
                    co += [float(f_i), qs[f_i][i]]
                fc.keyframe_points.foreach_set('co', co)
                fc.keyframe_points.foreach_set('interpolation', [1] * n)
                fc.update()
            if bn == HIPS:
                for i in range(3):
                    fc = cb.fcurves.new(pbp + '.location', index=i, group_name=bn)
                    fc.keyframe_points.add(n)
                    co = []
                    for f_i in range(n):
                        co += [float(f_i), seq[f_i][0][i]]
                    fc.keyframe_points.foreach_set('co', co)
                    fc.keyframe_points.foreach_set('interpolation', [1] * n)
                    fc.update()
        act.use_fake_user = True
        log(f'  clip {clip_name}: {n} frames, {dur:.2f}s (fps={src_fps})')
        return act, slot

    clips = []
    for fname, cname in MOB_OWN_CLIPS.items():
        new, acts, fps = import_fbx(os.path.join(MDIR, fname))
        sa = next(o for o in new if o.type == 'ARMATURE')
        act = sa.animation_data.action if sa.animation_data and sa.animation_data.action else acts[0]
        clips.append(retarget(sa, act, fps, cname, True))
        delete_objs(new)
        for a in acts:
            bpy.data.actions.remove(a)

    for fname, cname in EXTRA_RETARGET_CLIPS.items():
        fpath = os.path.join(MAN_ANIM_DIR, fname)
        if not os.path.exists(fpath):
            continue
        new, acts, fps = import_fbx(fpath)
        sa = next(o for o in new if o.type == 'ARMATURE')
        act = sa.animation_data.action if sa.animation_data and sa.animation_data.action else acts[0]
        clips.append(retarget(sa, act, fps, cname, False))
        delete_objs(new)
        for a in acts:
            bpy.data.actions.remove(a)

    bpy.context.scene.render.fps = OUT_FPS
    bpy.context.scene.render.fps_base = 1.0

    ad = arm.animation_data or arm.animation_data_create()
    ad.action = None
    for act, slot in clips:
        tr = ad.nla_tracks.new()
        tr.name = act.name
        st = tr.strips.new(act.name, 0, act)
        try:
            st.action_slot = slot
        except Exception:
            pass
        tr.mute = True

    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.scene.frame_set(0)

    # Печатаем эталонные кватернионы сжатого кулака для RightHand* (для Three.js / showroom.js)
    # Важно: так как при экспорте export_yup=True переводит (x, y, z) -> (x, z, -y) глобально,
    # локальные оси костей в Three.js совпадают с осями костей Blender (X, Y, Z), поэтому
    # локальный quaternion позы в Blender == bone.quaternion в Three.js!
    # Проверим это сразу через повторный импорт GLB внизу!
    FIST_POSE_EULER_DEG = {
        'RightHandIndex1': (-65, 0, -5),
        'RightHandIndex2': (-85, 0, 0),
        'RightHandIndex3': (-70, 0, 0),
        'RightHandMiddle1': (-68, 0, 0),
        'RightHandMiddle2': (-88, 0, 0),
        'RightHandMiddle3': (-70, 0, 0),
        'RightHandRing1': (-72, 0, 4),
        'RightHandRing2': (-90, 0, 0),
        'RightHandRing3': (-70, 0, 0),
        'RightHandPinky1': (-75, 0, 8),
        'RightHandPinky2': (-90, 0, 0),
        'RightHandPinky3': (-70, 0, 0),
        'RightHandThumb1': (-18, -10, 40),
        'RightHandThumb2': (-22, 0, 28),
        'RightHandThumb3': (-15, 0, 18),
    }

    def export_bolt_glb(filepath, objs, include_anims):
        select_only(objs, arm)
        bpy.ops.export_scene.gltf(
            filepath=filepath,
            export_format='GLB',
            use_selection=True,
            export_apply=False,
            export_yup=True,
            export_texcoords=True,
            export_normals=True,
            export_tangents=False,
            export_materials='EXPORT',
            export_image_format='AUTO',
            export_skins=True,
            export_all_influences=False,
            export_def_bones=False,
            export_animations=include_anims,
            export_animation_mode='ACTIONS',
            export_force_sampling=True,
            export_frame_step=1,
            export_optimize_animation_size=True,
            export_anim_single_armature=True,
            export_reset_pose_bones=True,
            export_morph=False,
            export_draco_mesh_compression_enable=True,
            export_draco_mesh_compression_level=7,
            export_draco_position_quantization=14,
            export_draco_normal_quantization=10,
            export_draco_texcoord_quantization=12,
            export_draco_generic_quantization=12,
        )

    def count_tris(mesh_obj):
        mesh_obj.data.calc_loop_triangles()
        return len(mesh_obj.data.loop_triangles)

    def normalize_max4_weights(mesh_obj):
        gnames = {g.index: g.name for g in mesh_obj.vertex_groups}
        for v in mesh_obj.data.vertices:
            items = [(gnames[ge.group], ge.weight) for ge in v.groups if ge.weight > 0]
            if not items:
                continue
            items.sort(key=lambda kv: -kv[1])
            items = [(n, x) for n, x in items[:4] if x >= 0.01] or items[:1]
            s = sum(x for _, x in items)
            for g in mesh_obj.vertex_groups:
                g.remove([v.index])
            for n, x in items:
                mesh_obj.vertex_groups[n].add([v.index], x / s, 'REPLACE')

    def make_lod_mesh(src_obj, ratio, suffix):
        dup = src_obj.copy()
        dup.data = src_obj.data.copy()
        bpy.context.collection.objects.link(dup)
        dup.parent = arm
        dup.matrix_parent_inverse = Matrix.Identity(4)
        for mod in [m for m in dup.modifiers if m.type == 'ARMATURE']:
            dup.modifiers.remove(mod)
        dec = dup.modifiers.new(name=f'LOD_{suffix}', type='DECIMATE')
        dec.decimate_type = 'COLLAPSE'
        dec.ratio = ratio
        dec.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = dup
        bpy.ops.object.modifier_apply(modifier=dec.name)
        dup.data.validate(verbose=False)
        normalize_max4_weights(dup)
        dup.modifiers.new('Armature', 'ARMATURE').object = arm
        return dup

    # Экспорт loose_bolt.glb (LOD0 + 7 клипов + встроенный Kluch)
    out_bolt_glb = os.path.join(MDIR, 'loose_bolt.glb')
    export_bolt_glb(out_bolt_glb, [arm, mesh, kluch_mesh], include_anims=True)
    log(
        f'Exported loose_bolt.glb (LOD0): {os.path.getsize(out_bolt_glb)/1024:.1f} KB '
        f'| tris: body={count_tris(mesh)}, kluch={count_tris(kluch_mesh)}, total={count_tris(mesh) + count_tris(kluch_mesh)}'
    )

    # Переключаем арматуру в REST pose для генерации LOD1 / LOD2 без анимаций
    arm.data.pose_position = 'REST'
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()

    mesh.name = 'LooseBolt_LOD0'
    mesh.data.name = 'LooseBolt_LOD0'
    kluch_mesh.name = 'Kluch_LOD0'
    kluch_mesh.data.name = 'Kluch_LOD0'
    tex_node = next(n for n in atlas_mat.node_tree.nodes if n.type == 'TEX_IMAGE')
    for lod_fname, ratio, atlas_idx in LOD_RATIOS:
        old_img = tex_node.image
        tex_node.image = bpy.data.images.load(atlas_paths[atlas_idx])
        if old_img and not old_img.users:
            bpy.data.images.remove(old_img)

        lod_body = make_lod_mesh(mesh, ratio, f'lod{atlas_idx}')
        lod_kluch = make_lod_mesh(kluch_mesh, max(ratio, 0.25), f'lod{atlas_idx}_k')
        lod_body.name = 'LooseBolt'
        lod_body.data.name = 'LooseBolt'
        lod_kluch.name = 'Kluch'
        lod_kluch.data.name = 'Kluch'
        out_lod_glb = os.path.join(MDIR, lod_fname)
        export_bolt_glb(out_lod_glb, [arm, lod_body, lod_kluch], include_anims=False)
        log(
            f'Exported {lod_fname} (LOD{atlas_idx}): {os.path.getsize(out_lod_glb)/1024:.1f} KB '
            f'| tris: body={count_tris(lod_body)}, kluch={count_tris(lod_kluch)}, total={count_tris(lod_body) + count_tris(lod_kluch)}'
        )
        delete_objs([lod_body, lod_kluch])
        for mb in list(bpy.data.meshes):
            if not mb.users:
                bpy.data.meshes.remove(mb)
    mesh.name = 'LooseBolt'
    mesh.data.name = 'LooseBolt'
    kluch_mesh.name = 'Kluch'
    kluch_mesh.data.name = 'Kluch'

    # Вычисляем точные glTF-координаты костей кисти из самого бинарного JSON чанка GLB!
    with open(out_bolt_glb, 'rb') as f:
        magic, ver, length = struct.unpack('<III', f.read(12))
        clen, ctype = struct.unpack('<II', f.read(8))
        gltf_json = json.loads(f.read(clen).decode('utf-8'))

    nodes = gltf_json['nodes']
    node_by_name = {nd.get('name'): idx for idx, nd in enumerate(nodes) if nd.get('name')}
    # Note: In glTF, node['rotation'] = [x, y, z, w] is the bone's rest local rotation relative to its parent!
    # Wait: in Three.js AnimationMixer + manual bone.quaternion.copy(fistQ):
    # What is the bone's REST rotation in Three.js vs its animated rotation?
    # In Three.js GLTFLoader, node.quaternion starts at rest_gltf = [rx, ry, rz, rw],
    # and the animation track stores ABSOLUTE node.quaternion = rest_gltf * pose_delta!
    # SO LOCKED_FIST_QUATERNIONS MUST BE: rest_gltf * pose_delta_local!!
    # (Whereas in showroom.js for woman/man, those bones had identity rest in GLB or included rest!).
    # Let's compute rest_gltf * pose_delta AND print exact [x, y, z, w] for Three.js!!
    print('\n// === LOCKED_FIST_QUATERNIONS_LOOSE_BOLT (exact glTF node quaternions!) ===')
    for bshort, (dx, dy, dz) in FIST_POSE_EULER_DEG.items():
        bname = 'mixamorig:' + bshort
        # Notice Blender GLTF exporter can sanitize ':' or keep it: check both
        ni = node_by_name.get(bname)
        if ni is None:
            ni = node_by_name.get(bname.replace(':', ''))
        if ni is None:
            ni = node_by_name.get(bname.replace(':', '_'))
        nd = nodes[ni]
        r_arr = nd.get('rotation', [0.0, 0.0, 0.0, 1.0])
        # glTF is (x,y,z,w), mathutils Quaternion is (w,x,y,z)
        q_rest_gltf = Quaternion((r_arr[3], r_arr[0], r_arr[1], r_arr[2]))
        q_pose = deg_euler(dx, dy, dz)
        q_total = q_rest_gltf @ q_pose
        print(f"  {bshort}: new THREE.Quaternion({q_total.x:.5f}, {q_total.y:.5f}, {q_total.z:.5f}, {q_total.w:.5f}),")

    # Также вычислим точное положение и ориентацию kluch в RightHand node space (в системе Three.js)!
    # Blender bone local space == glTF node space (т.к. bone Y = distal, X = pinky, Z = dorsal)!
    # Проверим: в glTF node space (Three.js), RightHand имеет child RightHandMiddle1 с translation = (tx, ty, tz)
    rh_idx = node_by_name.get('mixamorig:RightHand') or node_by_name.get('mixamorigRightHand')
    mid_idx = node_by_name.get('mixamorig:RightHandMiddle1') or node_by_name.get('mixamorigRightHandMiddle1')
    print('// RightHandMiddle1 glTF translation (relative to RightHand):', nodes[mid_idx].get('translation'))
    print('// RightHandIndex1 glTF translation:', nodes[node_by_name.get('mixamorig:RightHandIndex1') or node_by_name.get('mixamorigRightHandIndex1')].get('translation'))
    print('// RightHandThumb1 glTF translation:', nodes[node_by_name.get('mixamorig:RightHandThumb1') or node_by_name.get('mixamorigRightHandThumb1')].get('translation'))

    # В Blender RightHand local space:
    # kluch origin (0,0,0) = центр хвата в кулаке (0.005, 0.090, -0.022)
    # kluch +Z (в glTF +Y!) должен смотреть в направлении (-1.0, -0.35, 0.0).normalized() (вперёд и слегка вверх!)
    # kluch +Y (в glTF -Z!, тонкая сторона ключа) смотрит вдоль +Z_RH (между ладонью и пальцами)
    # Так как в glTF: kluch(x, y_gltf, z_gltf) = (x_bl, z_bl, -y_bl),
    # то ось рукояти ключа в kluch.glb = +Y_gltf!
    # Найдём Three.js quaternion/euler переводящий (0, 1, 0) -> kZ_dir и (0, 0, -1) -> kY_dir!
    kZ_dir = Vector((-1.0, -0.35, 0.0)).normalized()
    kY_approx = Vector((0.0, 0.0, 1.0))
    kX_dir = kY_approx.cross(kZ_dir).normalized()
    kY_dir = kZ_dir.cross(kX_dir).normalized()
    # В glTF базис kluch: col0 = kX_dir, col1 = kZ_dir (+Y_gltf = +Z_bl), col2 = -kY_dir (+Z_gltf = -Y_bl)
    m_gltf = Matrix((kX_dir, kZ_dir, -kY_dir)).transposed()
    e_gltf = m_gltf.to_euler('XYZ')
    print(f"// KLUCH_ATTACH_POS (in RightHand local meters): [0.005, 0.090, -0.022]")
    print(f"// KLUCH_ATTACH_ROT_XYZ (in RightHand local rad): [{e_gltf.x:.4f}, {e_gltf.y:.4f}, {e_gltf.z:.4f}]")

    # Опциональный быстрый рендер-чек (PREVIEW_DIR=... blender ...)
    preview_dir = os.environ.get('PREVIEW_DIR')
    if preview_dir:
        os.makedirs(preview_dir, exist_ok=True)
        old_img = tex_node.image
        tex_node.image = bpy.data.images.load(atlas_paths[0])
        if old_img and not old_img.users:
            bpy.data.images.remove(old_img)
        arm.data.pose_position = 'POSE'
        idle_act = next((a for a, _ in clips if a.name == 'idle'), None)
        if idle_act:
            ad.action = idle_act
        bpy.context.scene.frame_set(0)
        for bshort, (dx, dy, dz) in FIST_POSE_EULER_DEG.items():
            pb = arm.pose.bones.get('mixamorig:' + bshort)
            if pb:
                pb.rotation_mode = 'QUATERNION'
                pb.rotation_quaternion = deg_euler(dx, dy, dz)
        bpy.context.view_layer.update()

        sc = bpy.context.scene
        sc.render.engine = 'BLENDER_EEVEE'
        sc.render.resolution_x = 640
        sc.render.resolution_y = 640
        if sc.world is None:
            sc.world = bpy.data.worlds.new('World')
        sc.world.use_nodes = True
        bg = sc.world.node_tree.nodes.get('Background')
        if bg:
            bg.inputs[0].default_value = (0.18, 0.22, 0.26, 1.0)
            bg.inputs[1].default_value = 1.2
        sun_d = bpy.data.lights.new('Sun', type='SUN')
        sun_d.energy = 3.0
        sun_o = bpy.data.objects.new('Sun', sun_d)
        sun_o.rotation_euler = Euler((math.radians(45), 0, math.radians(-30)), 'XYZ')
        bpy.context.collection.objects.link(sun_o)

        cam_d = bpy.data.cameras.new('Cam')
        cam_o = bpy.data.objects.new('Cam', cam_d)
        bpy.context.collection.objects.link(cam_o)
        sc.camera = cam_o

        def render_view(pos, target_pt, fname):
            cam_o.location = Vector(pos)
            direction = Vector(target_pt) - cam_o.location
            cam_o.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
            sc.render.filepath = os.path.join(preview_dir, fname)
            bpy.ops.render.render(write_still=True)

        render_view((1.1, -2.1, 0.95), (0.0, 0.0, 0.68), 'loose_bolt_lod0_front.png')
        rh_pos = arm.matrix_world @ arm.pose.bones['mixamorig:RightHand'].head
        render_view((rh_pos.x - 0.55, rh_pos.y - 0.65, rh_pos.z + 0.15), (rh_pos.x - 0.05, rh_pos.y - 0.05, rh_pos.z), 'loose_bolt_hand_closeup.png')

finally:
    if tmp_bolt_webp and os.path.exists(tmp_bolt_webp):
        os.remove(tmp_bolt_webp)

log('DONE!')

