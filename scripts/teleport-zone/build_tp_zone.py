# ============================================================
#  SCRIPTS / TELEPORT-ZONE / BUILD_TP_ZONE.PY
#  Procedural Blender 5.2 generator for the Steampunk-Medieval
#  Teleport Master Zone ("Зона Мастера Телепорта").
#
#  Generates 12 bespoke, multi-material, 3-LOD Draco GLBs under:
#    client/assets/props/teleport/<piece>.glb
#  plus manifest:
#    scripts/teleport-zone/tp-manifest.json
#
#  Run in headless Blender:
#    blender -b --factory-startup -P scripts/teleport-zone/build_tp_zone.py -- [--preview out_dir]
# ============================================================
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from mathutils import Matrix, Vector
from tp_mesh import (
    ATLASES, MB, T, R, S,
    cell_uv, strip_uv, quad_cell, quad_cell_full, decal,
    box_cell, obox_cell, box_strip, box_arch, beam_pts,
    lathe, limb, tube, sphere, annulus_ring, disc_cell,
    gear_wheel, lantern_head, export_piece, render_preview,
)

MANIFEST_PATH = os.path.join(HERE, 'tp-manifest.json')
FX_POINTS = []


def fx(kind, p, size):
    FX_POINTS.append((kind, tuple(p), float(size)))


def cbox(col_list, cx, cy, sx, sy, h, z0, walkable=False, shape='box'):
    if walkable:
        col_list.append((cx, cy, sx, sy, h, z0, True, shape))
    elif shape != 'box':
        col_list.append((cx, cy, sx, sy, h, z0, False, shape))
    else:
        col_list.append((cx, cy, sx, sy, h, z0))


def segs(lod, hi, mid, lo):
    return hi if lod == 0 else (mid if lod == 1 else lo)


# ============================================================
#  1. TP_PLAZA — Circular Turntable Cobble & Cast-Iron Track Plaza
# ============================================================
def build_plaza(lod):
    """32m circular cobbled turntable deck with dual iron railway tracks,
    bronze corner deck plates, flush clockwork cog mosaics, stone retaining skirt,
    and 4 wide walkable stepped approach terraces (S/W/E/N) blending into sloped terrain."""
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    cols = []

    seg_o = segs(lod, 36, 20, 12)
    seg_i = segs(lod, 28, 16, 12)
    r_deck = 15.2
    skirt_z = -2.25

    # Retaining outer stone apron (extends to -1.65m so sloped terrain never leaves floating gaps)
    with arch.xform(T(0, 0, 0)):
        ring = [(math.cos(2 * math.pi * k / seg_o), math.sin(2 * math.pi * k / seg_o)) for k in range(seg_o + 1)]
        for k in range(seg_o):
            c0, s0 = ring[k]
            c1, s1 = ring[k + 1]
            # Outer flared battered masonry skirt
            u0 = k / seg_o * 2 * math.pi * r_deck
            u1 = (k + 1) / seg_o * 2 * math.pi * r_deck
            v_lo = strip_uv(arch, 'stone_dark', u0, 0.05)[1]
            v_hi = strip_uv(arch, 'stone_dark', u0, 0.92)[1]
            arch.poly([
                (16.1 * c0, 16.1 * s0, skirt_z),
                (16.1 * c1, 16.1 * s1, skirt_z),
                (r_deck * c1, r_deck * s1, 0.0),
                (r_deck * c0, r_deck * s0, 0.0),
            ], [
                (u0 / 4.0, v_lo), (u1 / 4.0, v_lo), (u1 / 4.0, v_hi), (u0 / 4.0, v_hi)
            ], n=((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.25))

    # Concentric tiled deck bands
    # Outer flagstone curb ring (r 13.7..15.2, raised +0.04m)
    annulus_ring(arch, 13.7, r_deck, -0.02, 0.05, seg=seg_o, cell=None, strip='cobble_flags')
    # Outer cobbled ring (r 10.6..13.7)
    annulus_ring(arch, 10.6, 13.7, -0.02, 0.01, seg=seg_o, cell=None, strip='cobble_plaza')
    # Mid cobbled ring (r 7.2..10.2)
    annulus_ring(arch, 7.2, 10.2, -0.02, 0.01, seg=seg_i, cell=None, strip='cobble_plaza')
    # Inner cobblestone circle under center iron hub (r 0..6.95) with true un-stretched planar tiling
    ring_i = [(math.cos(2 * math.pi * k / seg_i), math.sin(2 * math.pi * k / seg_i)) for k in range(seg_i + 1)]
    r_inner = 6.95
    n_rad = 4
    hm_cob = ATLASES['tp_arch_atlas']['strips']['cobble_plaza']['heightM']
    for ir in range(n_rad):
        ra = r_inner * ir / n_rad
        rb = r_inner * (ir + 1) / n_rad
        for k in range(seg_i):
            c0, s0 = ring_i[k]
            c1, s1 = ring_i[k + 1]
            # Tile U horizontally by X, and wrap V cleanly inside cobble_plaza strip (flip ping-pong per 2m band)
            def uv_p(xx, yy):
                fy = (yy / hm_cob) % 2.0
                if fy > 1.0:
                    fy = 2.0 - fy
                return strip_uv(arch, 'cobble_plaza', xx, 0.08 + 0.84 * fy)
            if ir == 0:
                p0 = (rb * c0, rb * s0, 0.0)
                p1 = (rb * c1, rb * s1, 0.0)
                arch.poly([(0.0, 0.0, 0.0), p0, p1], [uv_p(0.0, 0.0), uv_p(p0[0], p0[1]), uv_p(p1[0], p1[1])], n=(0, 0, 1))
            else:
                pts_q = [(ra * c0, ra * s0, 0.0), (rb * c0, rb * s0, 0.0), (rb * c1, rb * s1, 0.0), (ra * c1, ra * s1, 0.0)]
                arch.poly(pts_q, [uv_p(p[0], p[1]) for p in pts_q], n=(0, 0, 1))

    # Heavy Iron Railway Rings & Brass/Bronze Track Plates (tp_mech_atlas)
    # Outer raised track flange & inner track flange
    annulus_ring(mech, 10.15, 10.65, 0.0, 0.09, seg=seg_o, cell='cell_rail_strip')
    annulus_ring(mech, 6.80, 7.25, 0.0, 0.09, seg=seg_i, cell='cell_rail_strip')
    # Central Turntable Pivot Brass Ring & Iron Drum
    annulus_ring(mech, 3.85, 4.35, 0.0, 0.07, seg=seg_i, cell='cell_brass_brushed')
    lathe(mech, [(1.95, 0.0), (1.95, 0.10), (1.65, 0.14)], seg_i, cell='cell_cast_iron', cap_cell='cell_brass_brushed')
    # Radiating forged iron sleepers & brass access hatches between rails
    if lod <= 1:
        n_spokes = 16 if lod == 0 else 8
        for k in range(n_spokes):
            a = 2 * math.pi * k / n_spokes
            ca, sa = math.cos(a), math.sin(a)
            beam_pts(mech, (4.3 * ca, 4.3 * sa, 0.03), (10.5 * ca, 10.5 * sa, 0.03), w=0.22, h=0.05, cell='cell_cast_iron')
            if k % 2 == 0:
                # Riveted bronze inspection plate around outer track (matches Image 1!)
                pc, ps = math.cos(a + math.pi / n_spokes), math.sin(a + math.pi / n_spokes)
                obox_cell(mech, (12.1 * pc, 12.1 * ps, 0.02), (pc, ps, 0), (-ps, pc, 0), (0, 0, 1),
                          1.1, 1.35, 0.025, 'cell_brass_brushed' if (k // 2) % 2 == 0 else 'cell_bronze_armor')

    # 3 Flush Recessed Clockwork Cog Mosaic Discs in foreground/sides (matches Image 1!)
    if lod <= 1:
        cog_spots = [(-3.0, -8.5, 2.3), (3.1, -8.4, 2.1), (-7.8, 3.6, 2.0)]
        for cx, cy, r_pad in (cog_spots if lod == 0 else cog_spots[:2]):
            with mech.xform(T(cx, cy, 0.025)):
                disc_cell(mech, r_pad, 0.035, 12 if lod == 0 else 8, 'cell_cog_inlay', rim_cell='cell_brass_brushed')

    # 4 Cardinal Walkable Terrace Steps / Ramps connecting S (-Y), W (-X), E (+X), N (+Y) roads cleanly
    # 7 wide stone terrace steps going from outer turntable z=0 down to z=-1.75m (rise=0.25m, run=0.75m)
    step_count = 7 if lod == 0 else (4 if lod == 1 else 2)
    tot_run = 5.25
    tot_drop = 1.75
    rise = tot_drop / step_count
    run = tot_run / step_count
    ramp_dirs = [0.0, math.pi / 2, math.pi, -math.pi / 2]
    # Walkable central disc collider at deck top z=0 (thickness 2.3m down into foundation skirt).
    # Ramp steps with topY >= terrain are added dynamically by layout_tp.js / tests so buried steps
    # beneath sloped South terrain never snap geo.standY below ground.
    cbox(cols, 0, 0, 29.8, 29.8, 2.30, -2.30, walkable=True, shape='cylinder')

    for ang in ramp_dirs:
        ca, sa = math.cos(ang), math.sin(ang)
        perp = (-sa, ca)
        for s_idx in range(step_count):
            r_in = 14.95 + s_idx * run
            r_out = r_in + run + 0.15
            z_top = -(s_idx + 1) * rise
            z_bot = skirt_z - 0.1
            cx = (r_in + r_out) * 0.5 * ca
            cy = (r_in + r_out) * 0.5 * sa
            w_ramp = 7.4 + s_idx * 0.30
            with arch.xform(T(0, 0, 0) @ R('Z', ang)):
                box_arch(arch, (r_in + r_out) * 0.5, 0.0, z_bot, (r_out - r_in), w_ramp, z_top - z_bot,
                         strip='stone_dark', s_top='cobble_flags')
            # Add side cheek stones on LOD0
            if lod == 0:
                for side in (-1, 1):
                    with arch.xform(R('Z', ang)):
                        box_arch(arch, (r_in + r_out) * 0.5, side * (w_ramp * 0.5 + 0.28), z_bot,
                                 (r_out - r_in) + 0.05, 0.55, (z_top + 0.16) - z_bot, strip='stone_dark', s_top='cobble_flags')

    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas')], cols


# ============================================================
#  2. TP_SPIDER_WALKER — Hero 6-Legged Steam Spider Transport
# ============================================================
def build_spider_walker(lod):
    """Iconic Steampunk Spider Transport matching Concept Art Image 1:
    - Front facing -Y Blender (+Z Three.js, facing incoming South arrival!)
    - Starboard (+X) double-flight walkable timber/iron boarding staircase (z=0 -> 3.95m)
    - Planked upper deck + iron railings + captain helm gauges + passenger bench
    - Horizontal riveted copper boiler + tall vertical furnace stack + twin exposed gears + FX steam
    - 6 articulated bronze hydraulic piston legs anchored flush onto cobblestone deck z=0."""
    mech = MB('tp_mech_atlas')
    arch = MB('tp_arch_atlas')
    glow = MB('tav_glow')  # mapped to tav_glow material via parts tuple
    cols = []

    rs = segs(lod, 12, 8, 4)
    gs = segs(lod, 16, 10, 6)

    # ---- A. Sculpted Bronze Carapace & Undercarriage Hub ----
    with mech.xform(T(0, 0.35, 0.0)):
        lathe(mech, [(1.9, 0.0), (1.75, 0.45), (2.15, 0.75), (2.25, 1.35)], rs,
              cell='cell_cast_iron', cap_top=True, cap_cell='cell_bronze_armor')
    # Smooth sculpted bronze armored ellipsoid carapace (clean single surface + brass spine ribs)
    n_rings = segs(lod, 8, 5, 3)
    prof_shell = []
    for k in range(n_rings + 1):
        a = -0.35 * math.pi + 0.85 * math.pi * k / n_rings
        prof_shell.append((2.42 * math.cos(a), 2.55 + 1.32 * math.sin(a)))
    with mech.xform(T(0.0, 0.45, 0.0) @ S(1.0, 1.28, 1.0)):
        lathe(mech, prof_shell, rs, cell='cell_bronze_armor', cap_top=True, cap_bot=True, cap_cell='cell_cast_iron')
    with mech.xform(T(0.0, -1.75, 0.0) @ S(1.0, 1.05, 1.0)):
        lathe(mech, [(1.25, 1.35), (1.58, 2.20), (1.28, 3.05), (0.65, 3.45)], rs,
              cell='cell_bronze_armor', cap_top=True, cap_bot=True, cap_cell='cell_cast_iron')
    if lod <= 1:
        # Dorsal armored overlapping spine bands & flank trim
        for y_rib, w_rib in ((-2.1, 1.8), (-1.1, 2.5), (-0.1, 2.75), (0.9, 2.75), (1.9, 2.4)):
            box_cell(mech, 0.0, y_rib, 3.05 if y_rib > -1.4 else 2.65,
                     w_rib, 0.24, 0.34, 'cell_brass_brushed')

    # ---- B. Head Prow, Glowing Amber Optical Lenses & Curved Mandibles (-Y front) ----
    limb(mech, (0.0, -2.05, 2.2), (0.0, -3.35, 1.85), 1.05, 0.72, seg=rs, cell='cell_bronze_armor')
    for side in (-1, 1):
        ox = side * 0.56
        oy = -3.15
        oz = 2.05
        limb(mech, (ox * 0.85, oy + 0.35, oz + 0.08), (ox, oy - 0.12, oz), 0.24, 0.26, seg=rs, cell='cell_brass_brushed')
        decal(glow, (ox, oy - 0.13, oz), (1, 0, 0), (0, 0, 1), 0.32, 0.32, 'glow', n=(0, -1, 0))
    if lod <= 1:
        for side in (-1, 1):
            tube(mech, [
                (side * 0.52, -2.95, 1.80),
                (side * 0.92, -3.65, 1.55),
                (side * 0.74, -4.25, 0.95),
                (side * 0.36, -4.55, 0.52),
            ], 0.14 if lod == 0 else 0.16, seg=6 if lod == 0 else 4, cell='cell_bronze_armor')
            if lod == 0:
                tube(mech, [
                    (side * 0.24, -3.05, 1.55),
                    (side * 0.40, -3.55, 1.15),
                    (side * 0.22, -3.85, 0.68),
                ], 0.09, seg=5, cell='cell_brass_brushed')

    # ---- C. Planked Upper Passenger Deck, Railing, Helm & Bench (z = 3.92m) ----
    deck_z = 3.92
    for side in (-1, 1):
        box_cell(mech, side * 1.58, -0.35, deck_z - 0.24, 0.22, 4.95, 0.24, 'cell_cast_iron')
    if lod <= 1:
        for yy in (-2.65, -1.35, -0.05, 1.25, 2.05):
            box_cell(mech, 0.0, yy, deck_z - 0.22, 3.35, 0.22, 0.22, 'cell_cast_iron')
    box_arch(arch, 0.0, -0.45, deck_z - 0.08, 3.35, 5.05, 0.12, strip='plank_dark', s_top='plank_dark')

    # Captain's Helm Console (front left-center of deck, facing -Y)
    box_cell(mech, -0.22, -2.18, deck_z + 0.04, 0.92, 0.58, 0.95, 'cell_bronze_armor')
    box_cell(mech, -0.22, -2.18, deck_z + 0.99, 0.98, 0.64, 0.08, 'cell_brass_brushed')
    if lod <= 1:
        for gx in (-0.42, 0.02):
            with mech.xform(T(gx, -1.88, deck_z + 0.85) @ R('X', -math.pi * 0.35)):
                disc_cell(mech, 0.16, 0.05, 10 if lod == 0 else 6, 'cell_gauge_dial', rim_cell='cell_brass_brushed')
        with mech.xform(T(-0.22, -1.78, deck_z + 0.95) @ R('X', math.pi * 0.5)):
            gear_wheel(mech, 0.30, 0.25, 0.08, 8 if lod == 0 else 6, 0.04, 'cell_brass_brushed', 'cell_bronze_armor', spokes=4 if lod == 0 else 0)

    # Slatted Passenger Bench placed clearly IN FRONT OF horizontal boiler (y=-0.35, zero boiler overlap!)
    bx_len = 2.05
    box_arch(arch, -0.22, -0.42, deck_z + 0.44, bx_len, 0.52, 0.10, strip='wood_warm', s_top='wood_warm')
    box_arch(arch, -0.22, -0.18, deck_z + 0.54, bx_len, 0.10, 0.62, strip='wood_warm', s_top='wood_warm')
    if lod <= 1:
        for side in (-1, 1):
            box_cell(mech, -0.22 + side * (bx_len * 0.5 + 0.04), -0.40, deck_z + 0.04, 0.08, 0.56, 0.72, 'cell_cast_iron')

    # Iron Handrails around upper deck (omitted on LOD2 so triangle budget slashes >45%)
    rail_h = 0.98
    def add_railing_seg(p0, p1):
        if lod >= 2:
            return
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        L = math.hypot(dx, dy)
        n_post = max(2, int(round(L / 1.1)) + 1) if lod == 0 else 2
        for i in range(n_post):
            t = i / max(1, n_post - 1)
            box_cell(mech, p0[0] + dx * t, p0[1] + dy * t, deck_z + 0.04, 0.08, 0.08, rail_h, 'cell_cast_iron')
        beam_pts(mech, (p0[0], p0[1], deck_z + rail_h), (p1[0], p1[1], deck_z + rail_h), w=0.07, cell='cell_cast_iron')
        if lod == 0:
            beam_pts(mech, (p0[0], p0[1], deck_z + rail_h * 0.52), (p1[0], p1[1], deck_z + rail_h * 0.52), w=0.05, cell='cell_cast_iron')

    add_railing_seg((-1.62, -2.85), (1.62, -2.85))
    add_railing_seg((-1.62, -2.85), (-1.62, 1.05))
    add_railing_seg((1.62, -2.85), (1.62, -1.42))
    add_railing_seg((1.62, 0.25), (1.62, 1.05))

    # ---- D. Horizontal Boiler Drum (shifted cleanly aft to y=1.35!), Chimney (y=2.95), Exposed Gears ----
    with mech.xform(T(0.0, 1.35, 5.05) @ R('X', math.pi / 2)):
        lathe(mech, [(1.02, -0.92), (1.06, -0.80), (1.06, 0.80), (1.02, 0.92), (0.0, 1.02)], rs,
              cell='cell_copper_boiler', cap_bot=True, cap_cell='cell_cast_iron')
        if lod <= 1:
            for z_ring in (-0.62, 0.0, 0.62):
                lathe(mech, [(1.08, z_ring - 0.06), (1.08, z_ring + 0.06)], rs, cell='cell_brass_brushed', cap_top=False)
    box_cell(mech, 0.0, 1.35, deck_z + 0.04, 1.85, 1.75, 0.65, 'cell_cast_iron')
    with mech.xform(T(0.0, 1.05, 6.02)):
        lathe(mech, [(0.34, 0.0), (0.34, 0.55), (0.28, 0.72), (0.20, 1.15), (0.28, 1.25)], max(4, rs - 2),
              cell='cell_brass_brushed', cap_cell='cell_copper_boiler')
    fx('steam', (0.0, 1.05, 7.28), 3.4)

    with mech.xform(T(0.0, 2.95, 3.25)):
        lathe(mech, [
            (1.18, 0.0), (1.18, 1.25), (1.28, 1.32), (1.12, 1.45),
            (1.06, 2.45), (0.95, 2.65), (0.68, 2.85), (0.58, 4.35),
            (0.76, 4.65), (0.66, 4.78), (0.52, 4.60),
        ], rs, cell='cell_copper_boiler', cap_top=True, cap_cell='pal_soot')
        if lod <= 1:
            for bz, br in [(0.45, 1.21), (1.95, 1.10), (3.45, 0.64)]:
                lathe(mech, [(br, bz), (br, bz + 0.14)], rs, cell='cell_cast_iron', cap_top=False)
    fx('steam', (0.0, 2.95, 8.05), 5.2)

    if lod <= 1:
        with mech.xform(T(1.38, 2.75, 4.05)):
            lathe(mech, [(0.38, 0.0), (0.38, 1.45), (0.22, 1.65)], max(5, rs - 2), cell='cell_cast_iron', cap_cell='cell_brass_brushed')
        tube(mech, [(0.85, 2.95, 5.85), (1.38, 2.80, 5.75), (1.38, 2.75, 5.20)], 0.15, seg=6 if lod == 0 else 4, cell='cell_copper_strip')
        tube(mech, [(1.38, 2.75, 4.15), (1.10, 2.35, 3.55), (0.55, 2.05, 3.30)], 0.14, seg=6 if lod == 0 else 4, cell='cell_copper_strip')

    # Twin Huge Exposed Drive Cogwheels on Left & Right Boiler Sides (disc_cell on LOD2!)
    for side in (-1, 1):
        with mech.xform(T(side * 1.15, 1.35, 4.45) @ R('Y', side * math.pi / 2)):
            if lod <= 1:
                gear_wheel(mech, 1.05, 0.90, 0.28, gs, 0.16, 'cell_brass_brushed', 'cell_bronze_armor',
                           spokes=6 if lod == 0 else 0)
            else:
                disc_cell(mech, 1.00, 0.14, 6, 'cell_brass_brushed')
        if lod <= 1:
            with mech.xform(T(side * 1.12, 2.65, 4.05) @ R('Y', side * math.pi / 2)):
                gear_wheel(mech, 0.68, 0.56, 0.20, max(6, gs - 4), 0.14, 'cell_bronze_armor', 'cell_cast_iron',
                           spokes=4 if lod == 0 else 0)

    # ---- E. Double-Flight Walkable Starboard Boarding Staircase (100% Climbable!) ----
    # Flight 1 (Upper): descends East (+X) from starboard deck edge x=1.65..4.15, centered y=-0.58, z=3.92 -> 2.04m (8 steps)
    # Landing: x=4.15..5.45, y=-1.35..+0.20, z=2.04m
    # Flight 2 (Lower): turns South (-Y, toward approaching player!) x=4.15..5.45, y=-1.35..-4.55, z=2.04 -> 0.0m (8 steps)
    # Collider guarantees: step rise <= 0.26m (well below geo.js 0.55m limit!), run = 0.36..0.40m, walkable=True!
    def build_stair_flight(p_start, p_end, n_steps, width, step_mat_mb, str_mat_mb, axis):
        """Constructs steps + side iron stringers + handrails + walkable geo colliders."""
        x0, y0, z0 = p_start
        x1, y1, z1 = p_end
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        rise = dz / n_steps
        # Stringer beams
        for side in (-1, 1):
            if axis == 'x':
                oy = side * (width * 0.5 + 0.06)
                beam_pts(str_mat_mb, (x0, y0 + oy, z0 - 0.02), (x1, y1 + oy, max(0.06, z1 - 0.02)), w=0.11, h=0.22, cell='cell_cast_iron')
                beam_pts(str_mat_mb, (x0, y0 + oy, z0 + 0.92), (x1, y1 + oy, z1 + 0.92), w=0.06, cell='cell_cast_iron')
                if lod == 0:
                    for k in (0, n_steps // 2, n_steps):
                        t = k / n_steps
                        beam_pts(str_mat_mb, (x0 + dx * t, y0 + oy, max(0.02, z0 + dz * t - 0.04)),
                                 (x0 + dx * t, y0 + oy, z0 + dz * t + 0.92), w=0.06, cell='cell_cast_iron')
            else:
                ox = side * (width * 0.5 + 0.06)
                beam_pts(str_mat_mb, (x0 + ox, y0, max(0.06, z0 - 0.02)), (x1 + ox, y1, max(0.08, z1 + 0.06)), w=0.11, h=0.22, cell='cell_cast_iron')
                beam_pts(str_mat_mb, (x0 + ox, y0, z0 + 0.92), (x1 + ox, y1, z1 + 0.92), w=0.06, cell='cell_cast_iron')
                if lod == 0:
                    for k in (0, n_steps // 2, n_steps):
                        t = k / n_steps
                        beam_pts(str_mat_mb, (x0 + ox, y0 + dy * t, max(0.02, z0 + dz * t - 0.04)),
                                 (x0 + ox, y0 + dy * t, z0 + dz * t + 0.92), w=0.06, cell='cell_cast_iron')

        # Visual steps & exact walkable step colliders (only record colliders on LOD0 build!)
        vis_steps = n_steps if lod <= 1 else max(2, n_steps // 2)
        for i in range(vis_steps):
            t0 = i / vis_steps
            t1 = (i + 1) / vis_steps
            tm = (t0 + t1) * 0.5
            zt = z0 + dz * t1
            run_l = abs(dx if axis == 'x' else dy) / vis_steps
            if axis == 'x':
                box_arch(step_mat_mb, x0 + dx * tm, y0, zt - 0.08, run_l + 0.04, width, 0.09, strip='wood_warm', s_top='wood_warm')
            else:
                box_arch(step_mat_mb, x0, y0 + dy * tm, zt - 0.08, width, run_l + 0.04, 0.09, strip='wood_warm', s_top='wood_warm')

        if lod == 0:
            for i in range(n_steps):
                t0 = i / n_steps
                t1 = (i + 1) / n_steps
                tm = (t0 + t1) * 0.5
                zt = z0 + dz * t1
                run_l = abs(dx if axis == 'x' else dy) / n_steps
                # Flush edge-to-edge steps (no overlap between consecutive treads!) so standYAt steps both up & down cleanly
                if axis == 'x':
                    cbox(cols, x0 + dx * tm, y0, run_l, width, 0.45, zt - 0.45, walkable=True)
                else:
                    cbox(cols, x0, y0 + dy * tm, width, run_l, 0.45, zt - 0.45, walkable=True)

    # Upper flight (+X): x = 1.675..4.15, y = -0.58, z = 3.92 -> 2.04 (flush with deck x=1.675!)
    build_stair_flight((1.675, -0.58, deck_z), (4.15, -0.58, 2.04), 8, 1.32, arch, mech, 'x')
    # Mid-landing platform: x = 4.15..5.55, y = -1.35..+0.20, z = 2.04
    box_arch(arch, 4.85, -0.58, 1.88, 1.44, 1.56, 0.16, strip='plank_dark', s_top='plank_dark')
    box_cell(mech, 4.85, -0.58, 1.74, 1.50, 1.62, 0.14, 'cell_cast_iron')
    # Landing iron guard rail along outer +X and +Y sides + heavy vertical support posts to ground
    add_l_rail = [(5.52, -1.30), (5.52, 0.16), (4.22, 0.16)]
    for k in range(len(add_l_rail) - 1):
        beam_pts(mech, (add_l_rail[k][0], add_l_rail[k][1], 2.04 + 0.92),
                 (add_l_rail[k + 1][0], add_l_rail[k + 1][1], 2.04 + 0.92), w=0.06, cell='cell_cast_iron')
    for px, py in ((4.22, 0.16), (5.50, 0.16), (5.50, -1.30), (4.22, -1.30)):
        beam_pts(mech, (px, py, 0.0), (px, py, 2.02), w=0.14, cell='cell_cast_iron')
        if lod == 0:
            beam_pts(mech, (px, py, 2.04), (px, py, 2.96), w=0.06, cell='cell_cast_iron')

    # Walkable upper deck (x: -1.675..+1.675) & mid landing (x: 4.15..5.55, y: -1.35..+0.20) colliders — ZERO overlap with steps!
    cbox(cols, 0.0, -0.40, 3.35, 5.05, 0.48, deck_z - 0.48, walkable=True)
    cbox(cols, 4.85, -0.575, 1.40, 1.55, 0.48, 2.04 - 0.48, walkable=True)

    # Lower flight (-Y, facing south arrival!): x = 4.85, y = -1.35 -> -4.55, z = 2.04 -> 0.0
    build_stair_flight((4.85, -1.35, 2.04), (4.85, -4.55, 0.02), 8, 1.32, arch, mech, 'y')

    # Solid perimeter safety colliders for upper deck rails (so players don't fall off non-stair edges)
    cbox(cols, 0.0, -2.55, 3.30, 0.25, 1.2, deck_z)
    cbox(cols, -1.62, -0.40, 0.25, 4.30, 1.2, deck_z)
    cbox(cols, 0.0, 1.45, 2.95, 2.30, 3.8, deck_z)  # boiler obstruction on deck
    # Under-carapace solid hub collider (stops safely below step #0 top so players board smoothly)
    cbox(cols, 0.0, -0.25, 3.8, 5.0, 2.65, 0.0, shape='cylinder')

    # ---- F. 6 Articulated Hydraulic Piston Spider Legs ----
    # Angles arranged carefully so starboard stair landing & entrance remain 100% clear!
    leg_specs = [
        # (hip_angle_deg, foot_r, hip_r, hip_z, knee_r, knee_z, foot_angle_deg)
        (-138, 6.2, 2.05, 2.15, 4.55, 3.35, -135),  # Front-Left
        (175,  6.4, 2.15, 2.25, 4.75, 3.48,  176),  # Mid-Left
        (125,  6.2, 2.05, 2.18, 4.55, 3.30,  125),  # Rear-Left
        (-64,  5.5, 2.05, 2.15, 4.05, 3.22,  -66),  # Front-Right (clears lower stair entry cleanly!)
        (38,   6.4, 2.05, 2.22, 4.65, 3.35,   42),  # Rear-Right (clears landing at (4.85, -0.58)!)
        (82,   5.9, 1.85, 2.15, 4.15, 3.15,   84),  # Aft-Right stabilizer leg
    ]
    for idx, (ha_deg, fr, hr, hz, kr, kz, fa_deg) in enumerate(leg_specs):
        ha = math.radians(ha_deg)
        fa = math.radians(fa_deg)
        hip = Vector((hr * math.cos(ha), hr * math.sin(ha), hz))
        knee = Vector((kr * math.cos(fa), kr * math.sin(fa), kz))
        foot = Vector((fr * math.cos(fa), fr * math.sin(fa), 0.08))
        # Hip rotary drum (only LOD0/1; LOD2 connects directly!)
        if lod <= 1:
            with mech.xform(T(*hip) @ R('Z', fa) @ R('X', math.pi / 2) @ T(0, 0, -0.26)):
                lathe(mech, [(0.42, 0.0), (0.42, 0.52)], max(5, rs - 2), cell='cell_brass_brushed')
        # Upper femur armor segment
        limb(mech, hip, knee, 0.34, 0.40, seg=rs, cell='cell_bronze_armor', cap_cell='cell_cast_iron')
        # Hydraulic brass piston strut parallel to femur
        if lod == 0:
            p_off = Vector((0, 0, -0.34))
            limb(mech, hip + p_off * 0.7, knee + p_off, 0.14, 0.11, seg=6, cell='cell_brass_brushed')
            tube(mech, [hip + Vector((0, 0, 0.28)), (hip + knee) * 0.5 + Vector((0, 0, 0.48)), knee + Vector((0, 0, 0.25))],
                 0.06, seg=5, cell='cell_copper_strip')
        # Knee gear joint
        if lod <= 1:
            with mech.xform(T(*knee) @ R('Z', fa) @ R('X', math.pi / 2) @ T(0, 0, -0.24)):
                lathe(mech, [(0.40, 0.0), (0.40, 0.48)], max(5, rs - 2), cell='cell_brass_brushed', cap_cell='cell_bronze_armor')
        # Lower tibia tapered shin + pointed armored claw foot resting at z=0.0
        if lod <= 1:
            mid_shin = knee.lerp(foot, 0.52) + Vector((0.18 * math.cos(fa), 0.18 * math.sin(fa), 0.25))
            limb(mech, knee, mid_shin, 0.36, 0.29, seg=rs, cell='cell_bronze_armor')
            limb(mech, mid_shin, (foot.x, foot.y, 0.18), 0.29, 0.15, seg=rs, cell='cell_bronze_armor')
            limb(mech, (foot.x, foot.y, 0.22), (foot.x, foot.y, 0.0), 0.22, 0.10, seg=5, cell='cell_cast_iron')
        else:
            limb(mech, knee, (foot.x, foot.y, 0.0), 0.34, 0.14, seg=rs, cell='cell_bronze_armor')
        # Solid foot collider so players don't clip through spider legs
        cbox(cols, foot.x, foot.y, 0.95, 0.95, 2.2, 0.0, shape='cylinder')

    return [('', mech, 'tp_mech_atlas'), ('_arch', arch, 'tp_arch_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  3. TP_STATION_HOUSE — Half-Timber Steampunk Transit Hall
# ============================================================
def build_station_house(lod):
    """2-story Medieval Half-Timber & Stone Steampunk Station Hall (matching Image 1 left):
    - Dark stone ground story with -0.9m foundation skirt, oak arched doors, glowing windows
    - Jettying upper half-timbered story with beveled oak beams & braces
    - Pitched slate roof + dormer peak + gable brass clockwork gear train
    - Exterior riveted copper pipes + ground boiler condenser + roof chimney steam FX."""
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    W, D = 10.8, 8.2
    Z1 = 3.2
    Z2 = 6.2
    RIDGE = 9.4
    skirt = -0.95

    # Ground masonry story
    box_arch(arch, 0.0, 0.0, skirt, W, D, Z1 - skirt, strip='stone_dark', s_top='stone_dark')
    if lod == 0:
        # Stone plinth base course & corner quoins
        box_arch(arch, 0.0, 0.0, skirt, W + 0.25, D + 0.25, 0.55 - skirt, strip='cobble_flags', s_top='cobble_flags')
        for sx in (-1, 1):
            for sy in (-1, 1):
                for qz in (0.45, 1.35, 2.25):
                    box_cell(arch, sx * (W * 0.5 + 0.04), sy * (D * 0.5 + 0.04), qz, 0.62, 0.62, 0.42, 'cell_stone_trim')

    # Front arched double entrance doors (-Y front) + step + flanking windows
    decal(arch, (0.0, -D * 0.5 - 0.04, 1.35), (1, 0, 0), (0, 0, 1), 2.1, 2.7, 'cell_door', n=(0, -1, 0))
    box_arch(arch, 0.0, -D * 0.5 - 0.25, 0.0, 2.6, 0.55, 0.14, strip='cobble_flags', s_top='cobble_flags')
    for xw in (-3.3, 3.3):
        decal(glow, (xw, -D * 0.5 - 0.03, 1.65), (1, 0, 0), (0, 0, 1), 1.35, 1.35, 'glow', n=(0, -1, 0))
        if lod <= 1:
            box_cell(arch, xw, -D * 0.5 - 0.05, 0.90, 1.55, 0.12, 0.14, 'pal_timber_dark')
            box_cell(arch, xw, -D * 0.5 - 0.05, 2.30, 1.55, 0.12, 0.14, 'pal_timber_dark')
        if lod == 0:
            box_cell(mech, xw, -D * 0.5 - 0.06, 0.98, 0.06, 0.08, 1.36, 'pal_dark_iron')
            box_cell(mech, xw, -D * 0.5 - 0.06, 1.62, 1.38, 0.08, 0.06, 'pal_dark_iron')
            for xs in (-0.82, 0.82):
                box_cell(arch, xw + xs, -D * 0.5 - 0.06, 0.98, 0.14, 0.10, 1.35, 'pal_timber_dark')

    # Side awning over loading bay (+X)
    box_cell(arch, W * 0.5 + 0.85, -1.2, 2.35, 1.65, 3.4, 0.14, 'cell_awning')
    if lod <= 1:
        for py in (-2.7, 0.3):
            beam_pts(arch, (W * 0.5 + 0.05, py, 2.30), (W * 0.5 + 1.55, py, 2.30), w=0.14, strip='plank_dark')

    # Upper jettied half-timbered story (+0.28m overhang front/back)
    W2, D2 = W + 0.45, D + 0.56
    box_arch(arch, 0.0, 0.0, Z1, W2, D2, Z2 - Z1, strip='plaster', s_top='plank_dark')

    # Timber framing posts & braces around upper floor (simplified on LOD1/LOD2)
    for sy in (-1, 1):
        yf = sy * (D2 * 0.5 + 0.05)
        box_arch(arch, 0.0, yf, Z1 - 0.02, W2 + 0.12, 0.22, 0.24, strip='plank_dark', s_top='plank_dark')
        if lod <= 1:
            box_arch(arch, 0.0, yf, Z2 - 0.22, W2 + 0.12, 0.22, 0.24, strip='plank_dark', s_top='plank_dark')
            n_bays = 4 if lod == 0 else 2
            for bi in range(n_bays + 1):
                bx = -W2 * 0.5 + 0.11 + (W2 - 0.22) * bi / n_bays
                beam_pts(arch, (bx, yf, Z1 + 0.15), (bx, yf, Z2 - 0.15), w=0.20, strip='plank_dark')
        if lod == 0:
            for cx_b, dir_b in [(-W2 * 0.5 + 0.15, 1), (W2 * 0.5 - 0.15, -1), (-1.4, -1), (1.4, 1)]:
                beam_pts(arch, (cx_b, yf, Z1 + 0.2), (cx_b + dir_b * 2.1, yf, Z2 - 0.2), w=0.15, strip='plank_dark')
            for xc in (-4.4, -1.6, 1.6, 4.4):
                beam_pts(arch, (xc, D * 0.5 * sy, Z1 - 0.55), (xc, yf, Z1 + 0.05), w=0.18, strip='plank_dark')
    # Upper floor windows
    for xw in ((-2.7, 0.0, 2.7) if lod <= 1 else (-2.5, 2.5)):
        decal(glow, (xw, -D2 * 0.5 - 0.03, Z1 + 1.5), (1, 0, 0), (0, 0, 1), 1.15, 1.35, 'glow', n=(0, -1, 0))
        if lod == 0:
            box_cell(arch, xw, -D2 * 0.5 - 0.06, Z1 + 0.80, 1.30, 0.12, 0.12, 'pal_timber_dark')
            box_cell(arch, xw, -D2 * 0.5 - 0.06, Z1 + 2.16, 1.30, 0.12, 0.12, 'pal_timber_dark')

    # Pitched Slate Roof + Front Gable & Prominent Gable Clockwork Gear Train
    ov = 0.55
    for sy_side, nrm_y in ((-1, (0, -0.78, 0.62)), (1, (0, 0.78, 0.62))):
        y_eave = sy_side * (D2 * 0.5 + ov)
        pts = [(-W2 * 0.5 - ov, y_eave, Z2 - 0.18), (W2 * 0.5 + ov, y_eave, Z2 - 0.18),
               (W2 * 0.5 + ov, 0.0, RIDGE), (-W2 * 0.5 - ov, 0.0, RIDGE)]
        if sy_side > 0:
            pts = list(reversed(pts))
        arch.poly(pts, [
            strip_uv(arch, 'roof_slate', 0, 0.04), strip_uv(arch, 'roof_slate', W2 + 1.1, 0.04),
            strip_uv(arch, 'roof_slate', W2 + 1.1, 0.96), strip_uv(arch, 'roof_slate', 0, 0.96),
        ], n=nrm_y)
    # Side gable triangles
    for sx in (-1, 1):
        xf = sx * (W2 * 0.5)
        tpts = [(xf, -D2 * 0.5, Z2), (xf, D2 * 0.5, Z2), (xf, 0.0, RIDGE)]
        if sx < 0:
            tpts = list(reversed(tpts))
        arch.poly(tpts, [
            strip_uv(arch, 'plaster', 0, 0.05), strip_uv(arch, 'plaster', D2, 0.05), strip_uv(arch, 'plaster', D2 * 0.5, 0.95),
        ], n=(sx, 0, 0))
    # Front Cross-Gable over Entrance
    gw = 4.6
    arch.poly([(-gw * 0.5, -D2 * 0.5, Z2), (gw * 0.5, -D2 * 0.5, Z2), (0.0, -D2 * 0.5, RIDGE - 0.35)], [
        strip_uv(arch, 'plaster', 0, 0.05), strip_uv(arch, 'plaster', gw, 0.05), strip_uv(arch, 'plaster', gw * 0.5, 0.95),
    ], n=(0, -1, 0))
    if lod <= 1:
        for sgx in (-1, 1):
            beam_pts(arch, (sgx * (gw * 0.5 + 0.25), -D2 * 0.5 - 0.35, Z2 - 0.1),
                     (0.0, -D2 * 0.5 - 0.35, RIDGE - 0.25), w=0.22, strip='plank_dark')

    # Facade Clockwork Gears mounted prominently on Front Gable (just like Image 1!)
    if lod <= 1:
        with mech.xform(T(-0.35, -D2 * 0.5 - 0.14, Z2 + 1.25) @ R('X', math.pi / 2)):
            gear_wheel(mech, 0.85, 0.72, 0.22, segs(lod, 16, 8, 6), 0.14, 'cell_brass_brushed', 'cell_bronze_armor',
                       spokes=6 if lod == 0 else 0)
    else:
        with mech.xform(T(-0.35, -D2 * 0.5 - 0.14, Z2 + 1.25) @ R('X', math.pi / 2)):
            disc_cell(mech, 0.82, 0.12, 8, 'cell_brass_brushed')
    if lod == 0:
        with mech.xform(T(0.65, -D2 * 0.5 - 0.12, Z2 + 0.72) @ R('X', math.pi / 2)):
            gear_wheel(mech, 0.52, 0.43, 0.15, 12, 0.12, 'cell_bronze_armor', 'cell_cast_iron', spokes=4)
        with mech.xform(T(0.95, -D2 * 0.5 - 0.10, Z2 + 1.42) @ R('X', math.pi / 2)):
            gear_wheel(mech, 0.34, 0.27, 0.10, 10, 0.10, 'cell_brass_brushed', 'cell_cast_iron')

    # Heavy Exterior Copper Pipework, Ground Condenser Unit & Roof Chimney (matching Image 1 left wall!)
    tube(mech, [(-W * 0.5 - 0.25, -2.1, 0.2), (-W * 0.5 - 0.25, -2.1, 4.4), (-W * 0.5 + 0.35, -2.1, 4.8)],
         0.24, seg=segs(lod, 8, 6, 4), cell='cell_copper_strip')
    if lod <= 1:
        tube(mech, [(-W * 0.5 - 0.32, 0.8, 1.4), (-W * 0.5 - 0.32, 0.8, 5.2), (-W * 0.5 + 0.3, 0.8, 5.6)],
             0.20, seg=segs(lod, 8, 6, 4), cell='cell_copper_strip')
    with mech.xform(T(-W * 0.5 - 0.85, -1.35, 0.0) @ R('X', math.pi / 2) @ T(0, 0, -0.8)):
        lathe(mech, [(0.55, 0.0), (0.55, 1.65)], segs(lod, 10, 6, 4), cell='cell_copper_boiler')
    # Stone Chimney + Copper Exhaust Stack
    box_arch(arch, -W * 0.32, 1.9, Z2 - 0.5, 1.35, 1.35, 4.2, strip='stone_dark', s_top='cobble_flags')
    with mech.xform(T(-W * 0.32, 1.9, Z2 + 3.65)):
        lathe(mech, [(0.34, 0.0), (0.30, 1.05), (0.42, 1.25)], segs(lod, 8, 6, 4), cell='cell_copper_boiler')
    fx('smoke', (-W * 0.32, 1.9, Z2 + 4.95), 4.2)

    cbox(cols, 0.0, 0.0, W + 0.4, D + 0.5, Z2 + 2.5, skirt)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  4. TP_DISPATCHER_BOOTH — Chrono-Dispatch Ticket Kiosk
# ============================================================
def build_dispatcher_booth(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    rs = segs(lod, 10, 6, 4)
    # Stone base plinth (with -0.8m foundation skirt)
    box_arch(arch, 0.0, 0.0, -0.8, 4.2, 3.6, 1.9, strip='stone_dark', s_top='cobble_flags')
    # Upper timber cabin
    box_arch(arch, 0.0, 0.0, 1.1, 3.9, 3.3, 2.2, strip='plaster', s_top='plank_dark')
    if lod <= 1:
        for sx in (-1, 1):
            for sy in (-1, 1):
                beam_pts(arch, (sx * 1.92, sy * 1.62, 1.1), (sx * 1.92, sy * 1.62, 3.35), w=0.22, strip='plank_dark')
    if lod == 0:
        for sy in (-1, 1):
            box_arch(arch, 0.0, sy * 1.64, 3.16, 3.98, 0.18, 0.18, strip='plank_dark', s_top='plank_dark')
            for xs in (-1.92, 1.92):
                beam_pts(arch, (xs, sy * 1.64, 1.15), (xs * 0.55, sy * 1.64, 3.20), w=0.14, strip='plank_dark')
    # Glowing Front Ticket Counter Window (-Y facing approaching players!) + iron grille on LOD0
    decal(glow, (0.0, -1.68, 2.05), (1, 0, 0), (0, 0, 1), 2.2, 1.25, 'glow', n=(0, -1, 0))
    box_arch(arch, 0.0, -1.92, 1.15, 2.5, 0.55, 0.14, strip='wood_warm', s_top='wood_warm')
    if lod == 0:
        for mx in (-0.55, 0.0, 0.55):
            box_cell(mech, mx, -1.70, 1.42, 0.05, 0.06, 1.26, 'pal_dark_iron')
        box_cell(mech, 0.0, -1.70, 2.05, 2.22, 0.06, 0.05, 'pal_dark_iron')
    # Striped Awning over front window
    box_cell(arch, 0.0, -2.05, 2.85, 3.4, 0.95, 0.14, 'cell_awning')
    # Projecting Front Dormer Housing for Chrono-Compass Dial (clears slate roof slope cleanly!)
    if lod <= 1:
        box_arch(arch, 0.0, -1.45, 3.28, 1.25, 0.95, 1.05, strip='plank_dark', s_top='roof_slate')
        with mech.xform(T(0.0, -1.98, 3.78) @ R('X', math.pi / 2)):
            disc_cell(mech, 0.52, 0.14, 12 if lod == 0 else 7, 'cell_gauge_dial', rim_cell='cell_brass_brushed')
    if lod == 0:
        decal(arch, (2.00, 0.0, 2.15), (0, 1, 0), (0, 0, 1), 1.35, 1.15, 'cell_schedule', n=(1, 0, 0))
        decal(arch, (-2.00, 0.0, 2.15), (0, -1, 0), (0, 0, 1), 1.35, 1.15, 'cell_banner_tp', n=(-1, 0, 0))
    # Roof Pyramid + Copper Cupola Turret & Brass Spire
    lathe(arch, [(2.85, 3.30), (1.35, 4.45), (1.15, 4.55)], 4, strip='roof_slate', phase=math.pi / 4)
    if lod <= 1:
        with mech.xform(T(0.0, 0.0, 4.55)):
            lathe(mech, [(0.92, 0.0), (0.85, 0.72), (0.28, 1.25), (0.14, 1.85)], rs, cell='cell_copper_boiler', cap_cell='cell_brass_brushed')
        with mech.xform(T(-2.18, 0.0, 0.3)):
            lathe(mech, [(0.42, 0.0), (0.42, 1.55), (0.22, 1.85)], rs, cell='cell_copper_boiler', cap_cell='cell_brass_brushed')
        if lod == 0:
            tube(mech, [(-2.18, 0.0, 2.1), (-2.18, 0.0, 3.1), (-1.75, 0.0, 3.2)], 0.10, seg=6, cell='cell_copper_strip')
            with mech.xform(T(0.0, 0.0, 5.25) @ R('X', math.pi / 2)):
                gear_wheel(mech, 0.45, 0.36, 0.14, 10, 0.10, 'cell_brass_brushed', 'cell_bronze_armor')
    else:
        box_cell(mech, 0.0, 0.0, 4.55, 1.1, 1.1, 1.2, 'cell_copper_boiler')
    fx('steam', (0.0, 0.0, 6.45), 2.5)

    cbox(cols, 0.0, 0.0, 4.4, 3.9, 5.2, -0.8)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  5. TP_BEACON_PYLON — Ether Resonance Pylon (9.2m)
# ============================================================
def build_beacon_pylon(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    # Bolted piers, overhead truss & beacons
    rs = segs(lod, 10, 8, 6)
    # Stone octagonal pedestal (-0.8..1.6m)
    lathe(arch, [(1.35, -0.85), (1.25, 0.2), (1.08, 1.6)], 8 if lod == 0 else (6 if lod == 1 else 4), strip='stone_dark', cap_cell='cobble_flags')
    # Central riveted copper resonance core column (1.6..6.8m)
    lathe(mech, [(0.38, 1.55), (0.46, 3.8), (0.34, 6.9)], rs, cell='cell_copper_boiler')
    # 4 inclined cast-iron lattice legs hugging column
    for k in range(4):
        a = k * math.pi / 2 + math.pi / 4
        beam_pts(mech, (0.92 * math.cos(a), 0.92 * math.sin(a), 1.55),
                 (0.42 * math.cos(a), 0.42 * math.sin(a), 6.25), w=0.16, cell='cell_cast_iron')
        if lod == 0:
            a2 = a + math.pi / 2
            beam_pts(mech, (0.72 * math.cos(a), 0.72 * math.sin(a), 3.1),
                     (0.72 * math.cos(a2), 0.72 * math.sin(a2), 3.1), w=0.10, cell='cell_cast_iron')
    # Glowing Ether Lantern Crystal Core & Gyro Brass Gear Halo at z=7.1m
    box_cell(glow, 0.0, 0.0, 6.65, 0.65, 0.65, 0.95, 'glow')
    if lod <= 1:
        with mech.xform(T(0.0, 0.0, 7.12) @ R('X', math.pi / 2)):
            gear_wheel(mech, 0.96, 0.82, 0.48, 14 if lod == 0 else 8, 0.14, 'cell_brass_brushed', 'cell_bronze_armor')
    else:
        with mech.xform(T(0.0, 0.0, 7.12) @ R('X', math.pi / 2)):
            disc_cell(mech, 0.88, 0.10, 6, 'cell_brass_brushed')
    if lod == 0:
        with mech.xform(T(0.0, 0.0, 7.12) @ R('Y', math.pi / 2)):
            gear_wheel(mech, 0.78, 0.66, 0.42, 10, 0.12, 'cell_bronze_armor', 'cell_cast_iron')
    # Top Lightning Finial & Porcelain Insulator Arm
    lathe(mech, [(0.52, 7.65), (0.14, 8.2), (0.04, 9.25)], rs if lod <= 1 else 4, cell='cell_copper_boiler', cap_cell='cell_brass_brushed')
    if lod == 0:
        box_cell(mech, 0.0, 0.0, 8.05, 1.55, 0.12, 0.12, 'cell_cast_iron')
        for sx in (-0.65, 0.65):
            box_cell(mech, sx, 0.0, 8.15, 0.14, 0.14, 0.24, 'pal_porcelain')

    cbox(cols, 0.0, 0.0, 2.3, 2.3, 9.0, -0.8, shape='cylinder')
    return [('_arch', arch, 'tp_arch_atlas'), ('', mech, 'tp_mech_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  6. TP_GATE_ARCH — Riveted Iron & Stone Entry Gateway (10.2m span)
# ============================================================
def build_gate_arch(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    span_h = 4.65  # Half-span center-to-pier -> clear inner opening ~7.5m!
    # Twin Stone Masonry Bridge Piers (x = -4.65 & +4.65)
    for sx in (-1, 1):
        px = sx * span_h
        box_arch(arch, px, 0.0, -0.8, 1.75, 2.2, 5.2, strip='stone_dark', s_top='cobble_flags')
        if lod <= 1:
            box_arch(arch, px, 0.0, 4.4, 2.0, 2.45, 0.35, strip='stone_dark', s_top='cobble_flags')
            with mech.xform(T(px, 0.0, 4.75)):
                lathe(mech, [(0.55, 0.0), (0.28, 0.95), (0.06, 1.75)], 8 if lod == 0 else 5, cell='cell_brass_brushed')
            lantern_head(mech, glow, px - sx * 1.15, -0.85, 3.65, scale=1.25, lod=lod)
            beam_pts(mech, (px - sx * 0.8, -0.85, 3.98), (px - sx * 1.15, -0.85, 3.98), w=0.09, cell='cell_cast_iron')
        else:
            box_cell(glow, px - sx * 1.15, -0.85, 3.45, 0.28, 0.28, 0.38, 'glow')
        # Pier solid colliders (middle roadway stays 100% open!)
        cbox(cols, px, 0.0, 1.95, 2.35, 6.2, -0.8)

    # Overhead Arched Cast-Iron Lattice Girder Bridge (z = 4.55..5.95m)
    if lod <= 1:
        box_cell(mech, 0.0, 0.0, 4.55, span_h * 2 + 1.1, 1.35, 0.32, 'cell_cast_iron')
        box_cell(mech, 0.0, 0.0, 5.65, span_h * 2 + 1.1, 1.35, 0.28, 'cell_cast_iron')
        n_web = 10 if lod == 0 else 6
        for i in range(n_web):
            x0 = -span_h + 2 * span_h * i / n_web
            x1 = -span_h + 2 * span_h * (i + 1) / n_web
            for yf in (-0.58, 0.58):
                beam_pts(mech, (x0, yf, 4.72), (x1, yf, 5.72), w=0.14, cell='cell_cast_iron')
                if lod == 0:
                    beam_pts(mech, (x0, yf, 5.72), (x1, yf, 4.72), w=0.12, cell='cell_cast_iron')
    else:
        box_cell(mech, 0.0, 0.0, 4.55, span_h * 2 + 1.0, 1.30, 1.32, 'cell_cast_iron')

    # Central Chrono-Compass Emblem & Flanking Teleport Guild Banners
    for sy in (-0.72, 0.72):
        with mech.xform(T(0.0, sy, 5.25) @ R('X', math.pi / 2 if sy < 0 else -math.pi / 2)):
            disc_cell(mech, 0.72, 0.12, segs(lod, 14, 8, 6), 'cell_gauge_dial', rim_cell='cell_brass_brushed')
    if lod == 0:
        for sx in (-2.2, 2.2):
            decal(arch, (sx, -0.68, 4.25), (1, 0, 0), (0, 0, 1), 0.95, 1.55, 'cell_banner_tp', n=(0, -1, 0))
            decal(arch, (sx, 0.68, 4.25), (-1, 0, 0), (0, 0, 1), 0.95, 1.55, 'cell_banner_tp', n=(0, 1, 0))
    elif lod == 1:
        decal(arch, (-2.2, -0.68, 4.25), (1, 0, 0), (0, 0, 1), 0.95, 1.55, 'cell_banner_tp', n=(0, -1, 0))

    return [('', mech, 'tp_mech_atlas'), ('_arch', arch, 'tp_arch_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  7. TP_BOLLARD_CHAIN — Turntable Perimeter Stone Bollard & Chain (3.6m chord)
# ============================================================
def build_bollard_chain(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    cols = []

    span = 3.6
    if lod <= 1:
        with mech.xform(T(0.0, 0.0, 0.80) if False else T(0, 0, 0)):
            pass
    for sx in (-1, 1):
        bx = sx * (span * 0.5)
        if lod <= 1:
            box_arch(arch, bx, 0.0, -0.45, 0.58, 0.58, 1.25, strip='stone_dark', s_top='cobble_flags')
            with mech.xform(T(bx, 0.0, 0.80)):
                lathe(mech, [(0.26, 0.0), (0.28, 0.14), (0.14, 0.24)], 8 if lod == 0 else 5, cell='cell_bronze_armor')
        else:
            box_arch(arch, bx, 0.0, -0.45, 0.58, 0.58, 1.42, strip='stone_dark', s_top='cobble_flags')
    # Catenary Iron Chain connecting the two bollards (drops cleanly on LOD1/2)
    if lod == 0:
        n_seg = 12
        pts = [(-span * 0.5 + span * i / n_seg, 0.0, 0.68 - 0.24 * math.sin(math.pi * i / n_seg)) for i in range(n_seg + 1)]
        tube(mech, pts, 0.048, seg=6, cell='cell_cast_iron')
    elif lod == 1:
        n_seg = 5
        pts = [(-span * 0.5 + span * i / n_seg, 0.0, 0.68 - 0.22 * math.sin(math.pi * i / n_seg)) for i in range(n_seg + 1)]
        tube(mech, pts, 0.055, seg=4, cell='cell_cast_iron')
    else:
        beam_pts(mech, (-span * 0.5, 0.0, 0.56), (span * 0.5, 0.0, 0.56), w=0.09, cell='cell_cast_iron')

    cbox(cols, 0.0, 0.0, span + 0.4, 0.65, 1.05, -0.45)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas')], cols


# ============================================================
#  8. TP_LANTERN — Steampunk Cast-Iron Plaza Streetlamp (4.1m)
# ============================================================
def build_lantern(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    rs = segs(lod, 10, 6, 4)
    box_arch(arch, 0.0, 0.0, -0.45, 0.72, 0.72, 1.15, strip='stone_dark', s_top='cobble_flags')
    with mech.xform(T(0.0, 0.0, 0.70)):
        lathe(mech, [(0.24, 0.0), (0.14, 0.45), (0.11, 2.75), (0.18, 2.85), (0.09, 3.25)], rs, cell='cell_cast_iron', cap_cell='cell_brass_brushed')
    # Scroll bracket arm holding glowing hanging lantern toward -Y
    if lod <= 1:
        tube(mech, [(0.0, 0.0, 3.55), (0.0, -0.35, 3.92), (0.0, -0.78, 3.72)], 0.065, seg=6 if lod == 0 else 4, cell='cell_cast_iron')
        lantern_head(mech, glow, 0.0, -0.78, 3.38, scale=1.22, lod=lod)
    else:
        beam_pts(mech, (0.0, 0.0, 3.72), (0.0, -0.78, 3.72), w=0.08, cell='cell_cast_iron')
        box_cell(glow, 0.0, -0.78, 3.24, 0.24, 0.24, 0.34, 'glow')

    cbox(cols, 0.0, 0.0, 0.85, 0.85, 3.8, -0.45, shape='cylinder')
    return [('', mech, 'tp_mech_atlas'), ('_arch', arch, 'tp_arch_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  9. TP_CARGO_CRANE — Loading Bay Timber & Iron Winch Crane
# ============================================================
def build_cargo_crane(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    cols = []

    box_arch(arch, 0.0, 0.0, -0.5, 2.2, 2.2, 1.2, strip='stone_dark', s_top='cobble_flags')
    # Vertical mast & angled timber jib arm
    beam_pts(arch, (0.0, 0.0, 0.65), (0.0, 0.0, 4.65), w=0.38, strip='plank_dark')
    beam_pts(arch, (0.0, 0.0, 2.45), (0.0, -3.45, 5.45), w=0.32, strip='plank_dark')
    beam_pts(mech, (0.0, 0.0, 4.45), (0.0, -3.15, 5.20), w=0.07, cell='cell_cast_iron')
    if lod == 0:
        for sx in (-0.38, 0.38):
            beam_pts(arch, (sx, 0.65, 0.65), (0.0, 0.0, 3.65), w=0.22, strip='plank_dark')
    # Iron winch gear drum + copper steam cylinder
    if lod <= 1:
        with mech.xform(T(0.32, 0.15, 1.75) @ R('Y', math.pi / 2)):
            gear_wheel(mech, 0.56, 0.46, 0.18, 12 if lod == 0 else 7, 0.20, 'cell_brass_brushed', 'cell_bronze_armor',
                       spokes=4 if lod == 0 else 0)
        with mech.xform(T(0.0, 0.65, 0.70)):
            lathe(mech, [(0.32, 0.0), (0.32, 1.15)], 8 if lod == 0 else 5, cell='cell_copper_boiler')
        beam_pts(mech, (0.0, -3.35, 5.35), (0.0, -3.35, 2.15), w=0.04, cell='cell_cast_iron')
        box_arch(arch, 0.0, -3.35, 1.15, 1.05, 1.05, 1.02, strip='wood_warm', s_top='wood_warm')
    else:
        with mech.xform(T(0.32, 0.15, 1.75) @ R('Y', math.pi / 2)):
            disc_cell(mech, 0.50, 0.16, 6, 'cell_brass_brushed')
        box_cell(mech, 0.0, 0.65, 0.70, 0.55, 0.55, 1.15, 'cell_copper_boiler')

    cbox(cols, 0.0, -0.4, 2.3, 3.2, 5.4, -0.5)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas')], cols


# ============================================================
#  10. TP_NOTICE_BOARD — Roofed Departure Schedule & Clock Board
# ============================================================
def build_notice_board(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    glow = MB('tav_glow')
    cols = []

    for sx in (-1.15, 1.15):
        if lod == 0:
            box_arch(arch, sx, 0.0, -0.35, 0.34, 0.34, 0.55, strip='stone_dark', s_top='cobble_flags')
        beam_pts(arch, (sx, 0.0, -0.35 if lod > 0 else 0.2), (sx, 0.0, 2.45), w=0.18, strip='plank_dark')
    box_arch(arch, 0.0, 0.0, 0.85, 2.15, 0.14, 1.38, strip='plank_dark', s_top='plank_dark')
    if lod == 0:
        for bx in (-0.52, 0.52):
            decal(arch, (bx, -0.09, 1.54), (1, 0, 0), (0, 0, 1), 0.92, 1.16, 'cell_schedule', n=(0, -1, 0))
            decal(arch, (bx, 0.09, 1.54), (-1, 0, 0), (0, 0, 1), 0.92, 1.16, 'cell_schedule', n=(0, 1, 0))
    elif lod == 1:
        decal(arch, (0.0, -0.09, 1.54), (1, 0, 0), (0, 0, 1), 1.8, 1.16, 'cell_schedule', n=(0, -1, 0))
    # Sloped slate roof overhang & top brass dial + hanging lantern
    box_arch(arch, 0.0, 0.0, 2.38, 2.75, 0.85, 0.16, strip='roof_slate', s_top='roof_slate')
    if lod <= 1:
        with mech.xform(T(0.0, -0.15, 2.72) @ R('X', math.pi / 2)):
            disc_cell(mech, 0.26, 0.10, 12 if lod == 0 else 6, 'cell_gauge_dial', rim_cell='cell_brass_brushed')
        lantern_head(mech, glow, 0.0, -0.45, 2.15, scale=0.72, lod=lod)

    cbox(cols, 0.0, 0.0, 2.6, 0.9, 2.7, -0.35)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas'), ('_glow', glow, 'tav_glow')], cols


# ============================================================
#  11. TP_LUGGAGE_CART — Iron-Wheeled Expedition Trunk Trolley
# ============================================================
def build_luggage_cart(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    cols = []

    box_arch(arch, 0.0, 0.0, 0.42, 2.1, 1.15, 0.14, strip='wood_warm', s_top='wood_warm')
    for sx in (-0.75, 0.75):
        for sy in (-0.64, 0.64):
            if lod <= 1:
                with mech.xform(T(sx, sy, 0.34) @ R('X', math.pi / 2) @ T(0, 0, -0.05)):
                    disc_cell(mech, 0.34, 0.10, 12 if lod == 0 else 7, 'cell_cast_iron', rim_cell='cell_bronze_armor')
            else:
                box_cell(mech, sx, sy, 0.0, 0.56, 0.10, 0.62, 'cell_cast_iron')
    # Handlebar
    if lod <= 1:
        beam_pts(mech, (-0.98, -0.45, 0.52), (-1.22, -0.45, 1.18), w=0.07, cell='cell_brass_brushed')
        beam_pts(mech, (-0.98, 0.45, 0.52), (-1.22, 0.45, 1.18), w=0.07, cell='cell_brass_brushed')
    beam_pts(mech, (-1.22, -0.48, 1.18), (-1.22, 0.48, 1.18), w=0.07, cell='cell_brass_brushed')
    # Expedition Trunks stacked cleanly
    box_arch(arch, 0.25, -0.08, 0.56, 1.15, 0.72, 0.55, strip='plank_dark', s_top='wood_warm')
    if lod == 0:
        box_cell(mech, 0.25, -0.08, 0.78, 1.18, 0.76, 0.08, 'cell_brass_brushed')
        box_arch(arch, -0.45, 0.10, 0.56, 0.65, 0.62, 0.44, strip='wood_warm', s_top='wood_warm')
    elif lod == 1:
        box_arch(arch, -0.45, 0.10, 0.56, 0.65, 0.62, 0.44, strip='wood_warm', s_top='wood_warm')

    cbox(cols, 0.0, 0.0, 2.3, 1.4, 1.3, 0.0)
    return [('', arch, 'tp_arch_atlas'), ('_mech', mech, 'tp_mech_atlas')], cols


# ============================================================
#  12. TP_STEAM_CONDUIT — 8m Modular Dual Steam Pipeline & Piers
# ============================================================
def build_steam_conduit(lod):
    arch = MB('tp_arch_atlas')
    mech = MB('tp_mech_atlas')
    cols = []

    L = 8.0
    if lod <= 1:
        for px in (-2.7, 2.7):
            box_arch(arch, px, 0.0, -0.5, 0.95, 1.15, 1.05, strip='stone_dark', s_top='cobble_flags')
        for sy, rad, cell_p in ((-0.26, 0.22, 'cell_copper_strip'), (0.26, 0.16, 'cell_rail_strip')):
            tube(mech, [(-L * 0.5, sy, 0.76), (0.0, sy, 0.76), (L * 0.5, sy, 0.76)], rad, seg=14 if lod == 0 else 8, cell=cell_p)
            collars = (-2.7, 0.0, 2.7) if lod == 0 else (0.0,)
            for jx in collars:
                with mech.xform(T(jx, sy, 0.76) @ R('Y', math.pi / 2) @ T(0, 0, -0.10)):
                    lathe(mech, [(rad + 0.07, 0.0), (rad + 0.07, 0.20)], 12 if lod == 0 else 6, cell='cell_brass_brushed')
        if lod == 0:
            for jx in (-1.35, 1.35):
                with mech.xform(T(jx, -0.48, 1.15) @ R('X', math.pi / 2)):
                    disc_cell(mech, 0.18, 0.06, 12, 'cell_gauge_dial', rim_cell='cell_brass_brushed')
                beam_pts(mech, (jx, -0.26, 0.96), (jx, -0.26, 1.30), w=0.05, cell='cell_brass_brushed')
    else:
        for px in (-2.7, 2.7):
            box_cell(arch, px, 0.0, -0.5, 0.95, 1.15, 1.05, 'pal_stone', bottom=False)
        box_cell(mech, 0.0, 0.0, 0.55, L, 0.85, 0.42, 'cell_copper_strip', bottom=False)

    cbox(cols, 0.0, 0.0, L, 1.25, 1.3, -0.5)
    return [('', mech, 'tp_mech_atlas'), ('_arch', arch, 'tp_arch_atlas')], cols


# ============================================================
#  Catalog Registry & Build Entry Point
# ============================================================
PIECES = [
    ('tp_plaza', build_plaza, {
        'shadow': False, 'drawDist': 320, 'lodDist': [65, 150],
        'ramps': {'dirs': [0.0, math.pi / 2, math.pi, -math.pi / 2], 'steps': 7, 'run': 5.25 / 7.0, 'drop': 1.75 / 7.0, 'r0': 14.95, 'w0': 7.2, 'dw': 0.30},
    }),
    ('tp_spider_walker', build_spider_walker, {'drawDist': 280, 'lodDist': [48, 115]}),
    ('tp_station_house', build_station_house, {'drawDist': 280, 'lodDist': [52, 125]}),
    ('tp_dispatcher_booth', build_dispatcher_booth, {'drawDist': 240, 'lodDist': [40, 100]}),
    ('tp_beacon_pylon', build_beacon_pylon, {'drawDist': 260, 'lodDist': [45, 110]}),
    ('tp_gate_arch', build_gate_arch, {'drawDist': 260, 'lodDist': [45, 110]}),
    ('tp_bollard_chain', build_bollard_chain, {'drawDist': 180, 'lodDist': [28, 70]}),
    ('tp_lantern', build_lantern, {'drawDist': 200, 'lodDist': [30, 80]}),
    ('tp_cargo_crane', build_cargo_crane, {'drawDist': 220, 'lodDist': [35, 90]}),
    ('tp_notice_board', build_notice_board, {'drawDist': 180, 'lodDist': [28, 75]}),
    ('tp_luggage_cart', build_luggage_cart, {'drawDist': 160, 'lodDist': [25, 65]}),
    ('tp_steam_conduit', build_steam_conduit, {'drawDist': 200, 'lodDist': [32, 85]}),
]


def main():
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    manifest = {'version': 1, 'pieces': {}}
    tot_bytes = 0
    for name, fn, meta in PIECES:
        export_piece(name, fn, meta, manifest, FX_POINTS)
        tot_bytes += manifest['pieces'][name]['bytes']

    with open(MANIFEST_PATH, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f'[tp_kit] ALL {len(PIECES)} pieces built cleanly -> total GLB size = {tot_bytes // 1024} KB')

    if '--preview' in args:
        idx = args.index('--preview')
        pdir = args[idx + 1]
        os.makedirs(pdir, exist_ok=True)
        for name, angle in [
            ('tp_spider_walker', (0.85, -1.15, 0.55)),
            ('tp_plaza', (0.65, -0.95, 0.72)),
            ('tp_station_house', (0.78, -1.15, 0.45)),
            ('tp_dispatcher_booth', (0.75, -1.15, 0.42)),
            ('tp_beacon_pylon', (0.75, -1.15, 0.35)),
            ('tp_gate_arch', (0.45, -1.25, 0.35)),
        ]:
            fn = dict((n, f) for n, f, _ in PIECES)[name]
            render_preview(name, fn, os.path.join(pdir, name + '_preview.png'), cam_angle=angle)
        print('[tp_kit] Workbench previews rendered ->', pdir)


if __name__ == '__main__':
    main()
