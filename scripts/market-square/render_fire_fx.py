# ============================================================
#  SCRIPTS / MARKET-SQUARE / RENDER_FIRE_FX.PY  (headless Blender: Mantaflow + Cycles)
#  Кадры спрайтовой анимации огня камина (flipbook, как огонь в L2): физическая симуляция
#  горения (Mantaflow, тип FIRE — топливо с поленьев, вихри пламени, дробление шумом),
#  рендер объёма пламени в Cycles: цвет по температуре пламени (тёмно-красный → оранжевый →
#  жёлто-белое ядро), чёрный фон — спрайт кладётся аддитивно.
#  Пишет 40 кадров 128×256 (PNG) в папку; лист 8×4 с бесшовной петлёй собирает
#  scripts/market-square/fire_textures.py (он же и запускает этот скрипт).
#  Запуск: blender -b --factory-startup -P render_fire_fx.py -- <папка кадров> [--res 96]
# ============================================================
import math
import os
import shutil
import sys
import tempfile

import bpy

ARGS = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
OUT = ARGS[0] if ARGS else os.path.join(os.getcwd(), '_fire_frames')
RES = int(ARGS[ARGS.index('--res') + 1]) if '--res' in ARGS else 128
os.makedirs(OUT, exist_ok=True)
WARM = 52            # с этого кадра пламя уже устоялось
FRAMES = 40          # 32 кадра петли + 8 на перекрёстное затухание конца в начало
NREND = int(ARGS[ARGS.index('--frames') + 1]) if '--frames' in ARGS else FRAMES   # для пробы: меньше кадров
W, H = 1.0, 2.0      # домен симуляции (м): ширина/глубина и высота


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 96
    sc.cycles.use_denoising = True
    sc.cycles.volume_step_rate = 0.5
    sc.cycles.max_bounces = 0
    sc.render.resolution_x = 128
    sc.render.resolution_y = 256
    sc.render.film_transparent = False
    sc.render.fps = 24
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGB'
    world = bpy.data.worlds.new('w')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (0, 0, 0, 1)
    world.node_tree.nodes['Background'].inputs[1].default_value = 0.0
    sc.world = world
    return sc


def cube(name, sx, sy, sz, loc):
    me = bpy.data.meshes.new(name)
    v = [(x * sx / 2, y * sy / 2, z * sz / 2) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me.from_pydata(v, [], f)
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    return ob


def log(name, a, b, r, seg=10):
    """Полено — цилиндр между точками a и b."""
    import mathutils
    A, B = mathutils.Vector(a), mathutils.Vector(b)
    d = (B - A)
    L = d.length
    z = d.normalized()
    x = z.cross(mathutils.Vector((0, 0, 1)))
    if x.length < 1e-6:
        x = mathutils.Vector((1, 0, 0))
    x.normalize()
    y = z.cross(x)
    verts, faces = [], []
    for k in range(2):
        for i in range(seg):
            an = 2 * math.pi * i / seg
            p = A + d * k + (x * math.cos(an) + y * math.sin(an)) * r
            verts.append(tuple(p))
    for i in range(seg):
        j = (i + 1) % seg
        faces.append((i, j, seg + j, seg + i))
    faces.append(tuple(range(seg - 1, -1, -1)))
    faces.append(tuple(seg + i for i in range(seg)))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def fire_material():
    """Объём пламени: свечение по полю flame (и температуре), без дыма — спрайт аддитивный."""
    mat = bpy.data.materials.new('fire')
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    att = nt.nodes.new('ShaderNodeAttribute')
    att.attribute_name = 'flame'
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    el = ramp.color_ramp.elements
    el[0].position, el[0].color = 0.0, (0.0, 0.0, 0.0, 1)
    el[1].position, el[1].color = 1.0, (1.0, 0.93, 0.72, 1)
    for pos, col in ((0.08, (0.22, 0.015, 0.0, 1)), (0.25, (0.85, 0.16, 0.01, 1)), (0.5, (1.0, 0.45, 0.05, 1)),
                     (0.75, (1.0, 0.72, 0.25, 1))):
        e = el.new(pos)
        e.color = col
    mul = nt.nodes.new('ShaderNodeMath')
    mul.operation = 'POWER'
    mul.inputs[1].default_value = 2.4
    k = nt.nodes.new('ShaderNodeMath')
    k.operation = 'MULTIPLY'
    k.inputs[1].default_value = 24.0
    em = nt.nodes.new('ShaderNodeEmission')
    nt.links.new(att.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(att.outputs['Fac'], mul.inputs[0])
    nt.links.new(mul.outputs[0], k.inputs[0])
    nt.links.new(ramp.outputs['Color'], em.inputs['Color'])
    nt.links.new(k.outputs[0], em.inputs['Strength'])
    nt.links.new(em.outputs[0], out.inputs['Volume'])
    return mat


def main():
    sc = reset()
    cache = tempfile.mkdtemp(prefix='fire_cache_')
    dom = cube('domain', W, W, H, (0, 0, H / 2))
    m = dom.modifiers.new('Fluid', 'FLUID')
    m.fluid_type = 'DOMAIN'
    ds = m.domain_settings
    ds.domain_type = 'GAS'
    ds.resolution_max = RES
    ds.cache_directory = cache
    ds.cache_type = 'ALL'
    ds.cache_frame_start = 1
    ds.cache_frame_end = WARM + FRAMES + 2
    ds.use_noise = False      # без дробления шумом: языки пламени цельные, без «шерсти»
    ds.vorticity = 0.12
    ds.flame_vorticity = 1.5
    ds.burning_rate = 0.55
    ds.flame_smoke = 0.0
    ds.flame_max_temp = 2.6
    ds.flame_ignition = 1.3
    ds.alpha = 0.6
    ds.beta = 2.8
    ds.use_dissolve_smoke = True
    ds.dissolve_speed = 4
    ds.use_adaptive_domain = False
    dom.data.materials.append(fire_material())
    # поленья костра и угли под ними — источник топлива
    logs = [
        log('l1', (-0.36, -0.08, 0.10), (0.34, 0.05, 0.13), 0.07),
        log('l2', (-0.30, 0.12, 0.12), (0.32, -0.10, 0.16), 0.065),
        log('l3', (-0.15, -0.17, 0.24), (0.20, 0.15, 0.27), 0.055),
        log('l4', (-0.04, -0.22, 0.05), (0.04, 0.22, 0.08), 0.055),
    ]
    for ob in logs:
        f = ob.modifiers.new('Fluid', 'FLUID')
        f.fluid_type = 'FLOW'
        fs = f.flow_settings
        fs.flow_type = 'FIRE'
        fs.flow_behavior = 'INFLOW'
        fs.flow_source = 'MESH'
        fs.surface_distance = 0.045
        fs.fuel_amount = 1.6
        fs.temperature = 1.4
        fs.subframes = 1
        ob.hide_render = True
    sc.frame_start, sc.frame_end = 1, WARM + FRAMES + 2
    with bpy.context.temp_override(scene=sc, object=dom, active_object=dom, selected_objects=[dom], view_layer=sc.view_layers[0]):
        print('[fire] симуляция: домен %d, кадры 1..%d' % (RES, sc.frame_end), flush=True)
        bpy.ops.fluid.bake_all()
    # камера: ортографическая, вид сбоку на весь домен
    cd = bpy.data.cameras.new('cam')
    cd.type = 'ORTHO'
    cd.ortho_scale = H
    cam = bpy.data.objects.new('cam', cd)
    cam.location = (0, -6, H / 2)
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(cam)
    sc.camera = cam
    for i in range(NREND):
        sc.frame_set(WARM + i)
        sc.render.filepath = os.path.join(OUT, 'fire_%02d.png' % i)
        bpy.ops.render.render(write_still=True)
        print('[fire] кадр %d/%d' % (i + 1, FRAMES), flush=True)
    shutil.rmtree(cache, ignore_errors=True)


main()
