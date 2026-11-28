# ============================================================
#  SCRIPTS / MARKET-SQUARE / RENDER_WATER_FX.PY  (headless Blender, Cycles)
#  Кадры спрайтовой анимации воды для фонтанов и колодцев (как flipbook-эффекты L2):
#   - splash — брызги в месте падения струи: тысячи капель-частиц с гравитацией, светом
#     и размытием движения, у основания пена;
#   - mist   — водяная пыль: объёмные клубы, медленно поднимаются и тают.
#  Это рендер физической симуляции частиц, а не нарисованный узор.
#  16 кадров по 128² на каждый эффект, прозрачный фон → PNG в выходную папку.
#  Лист собирает scripts/market-square/fx_textures.py (он же и запускает этот скрипт).
#  Запуск: blender -b --factory-startup -P render_water_fx.py -- <папка кадров>
# ============================================================
import math
import os
import sys

import bpy

OUT = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else os.path.join(os.getcwd(), '_fx_frames')
os.makedirs(OUT, exist_ok=True)
FRAMES = 16
WARM = 70          # кадр начала записи: система уже в устойчивом режиме


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = 48
    sc.cycles.use_denoising = True
    sc.render.resolution_x = 128
    sc.render.resolution_y = 128
    sc.render.film_transparent = True
    sc.render.use_motion_blur = True
    sc.render.motion_blur_shutter = 0.55
    sc.render.fps = 24
    sc.view_settings.view_transform = 'Standard'
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'
    world = bpy.data.worlds.new('w')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (0.62, 0.72, 0.82, 1)
    world.node_tree.nodes['Background'].inputs[1].default_value = 0.9
    sc.world = world
    sun = bpy.data.lights.new('sun', 'SUN')
    sun.energy = 3.2
    so = bpy.data.objects.new('sun', sun)
    so.rotation_euler = (math.radians(40), math.radians(15), math.radians(25))
    sc.collection.objects.link(so)
    return sc


def camera(sc, cz, scale):
    cd = bpy.data.cameras.new('cam')
    cd.type = 'ORTHO'
    cd.ortho_scale = scale
    cam = bpy.data.objects.new('cam', cd)
    cam.location = (0, -6, cz)
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(cam)
    sc.camera = cam


def material_droplet():
    m = bpy.data.materials.new('drop')
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = (0.74, 0.83, 0.90, 1)
    b.inputs['Roughness'].default_value = 0.1
    b.inputs['Alpha'].default_value = 0.8
    if 'Specular IOR Level' in b.inputs:
        b.inputs['Specular IOR Level'].default_value = 0.8
    if 'Emission Color' in b.inputs:
        b.inputs['Emission Color'].default_value = (0.55, 0.68, 0.78, 1)
        b.inputs['Emission Strength'].default_value = 0.15
    m.blend_method = 'BLEND'
    return m


def material_mist(radius):
    m = bpy.data.materials.new('mist')
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type == 'BSDF_PRINCIPLED':
            nt.nodes.remove(n)
    out = nt.nodes['Material Output']
    vol = nt.nodes.new('ShaderNodeVolumePrincipled')
    vol.inputs['Color'].default_value = (0.9, 0.94, 0.97, 1)
    # плотность спадает к краю клуба и рвётся шумом — мягкая пыль, а не шары
    tc = nt.nodes.new('ShaderNodeTexCoord')
    ln = nt.nodes.new('ShaderNodeVectorMath')
    ln.operation = 'LENGTH'
    nt.links.new(tc.outputs['Object'], ln.inputs[0])
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = 0.0
    mr.inputs['From Max'].default_value = radius
    mr.inputs['To Min'].default_value = 1.0
    mr.inputs['To Max'].default_value = 0.0
    nt.links.new(ln.outputs['Value'], mr.inputs['Value'])
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 18.0
    nz.inputs['Detail'].default_value = 4.0
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    mul = nt.nodes.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    nt.links.new(mr.outputs['Result'], mul.inputs[0])
    nt.links.new(nz.outputs['Fac'], mul.inputs[1])
    sc_ = nt.nodes.new('ShaderNodeMath')
    sc_.operation = 'MULTIPLY'
    sc_.inputs[1].default_value = 3.0
    nt.links.new(mul.outputs['Value'], sc_.inputs[0])
    nt.links.new(sc_.outputs['Value'], vol.inputs['Density'])
    nt.links.new(vol.outputs['Volume'], out.inputs['Volume'])
    return m


def kill_floor(z=-0.01):
    """Невидимый пол: упавшие капли гаснут (иначе уходят за низ кадра)."""
    bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, z))
    pl = bpy.context.active_object
    pl.modifiers.new('col', 'COLLISION')
    pl.collision.use_particle_kill = True
    pl.hide_render = True
    return pl


def emitter(name, radius, z=0.0):
    bpy.ops.mesh.primitive_circle_add(vertices=16, radius=radius, fill_type='NGON', location=(0, 0, z))
    ob = bpy.context.active_object
    ob.name = name
    return ob


def instance_sphere(name, r, mat, flat=1.0):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=r, location=(0, 0, -50))
    ob = bpy.context.active_object
    ob.name = name
    ob.scale = (1, 1, flat)
    ob.data.materials.append(mat)
    return ob


def particles(ob, inst, count, life, normal, rnd, size_rnd, grav=1.0, frame_end=400):
    ob.modifiers.new('ps', 'PARTICLE_SYSTEM')
    ps = ob.particle_systems[0].settings
    ps.count = count
    ps.frame_start = 1
    ps.frame_end = frame_end
    ps.lifetime = life
    ps.lifetime_random = 0.35
    ps.emit_from = 'FACE'
    ps.normal_factor = normal
    ps.factor_random = rnd
    ps.render_type = 'OBJECT'
    ps.instance_object = inst
    ps.particle_size = 1.0
    ps.size_random = size_rnd
    ps.physics_type = 'NEWTON'
    ps.effector_weights.gravity = grav
    ps.use_rotations = True
    ps.rotation_factor_random = 1.0
    ob.show_instancer_for_render = False
    return ps


def render(sc, prefix):
    for f in range(1, WARM):
        sc.frame_set(f)
    for i in range(FRAMES):
        sc.frame_set(WARM + i)
        sc.render.filepath = os.path.join(OUT, '%s_%02d.png' % (prefix, i))
        bpy.ops.render.render(write_still=True)
    print('[fx] %s: %d кадров → %s' % (prefix, FRAMES, OUT))


# ---- брызги у места падения струи ----
sc = reset()
camera(sc, 0.52, 1.1)
kill_floor()
drop = material_droplet()
d_small = instance_sphere('drop', 0.013, drop)
foam = instance_sphere('foam', 0.03, drop, flat=0.6)
e1 = emitter('splash', 0.06, 0.02)
particles(e1, d_small, 7000, 22, 2.0, 1.0, 0.75)
# пенная корона у основания: короткие белые всплески во все стороны
e2 = emitter('foam', 0.14, 0.03)
particles(e2, foam, 4200, 16, 0.95, 0.65, 0.7, grav=0.9)
render(sc, 'splash')

# ---- водяная пыль ----
sc = reset()
camera(sc, 0.95, 2.0)
mist = material_mist(0.2)
puff = instance_sphere('puff', 0.2, mist)
e3 = emitter('mist', 0.25, 0.22)
particles(e3, puff, 700, 52, 0.36, 0.35, 0.5, grav=0.02)
render(sc, 'mist')
