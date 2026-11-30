# ============================================================
#  SCRIPTS / TELEPORT-ZONE / ATLAS_TP.PY
#  Builds two 1024x1024 WebP q84 PBR texture atlases + UV layout JSON
#  from Poly Haven CC0 photo textures (client/assets/textures/*) and
#  the generated steampunk-medieval detail sheets.
#
#  Outputs:
#    client/assets/props/textures/tp_arch_atlas.webp  (masonry, cobble, timber, slate, signage)
#    client/assets/props/textures/tp_mech_atlas.webp  (bronze, brass, copper, cast iron, gears, dials)
#    scripts/teleport-zone/atlas-layout.json          (normalized Blender V-up UVs for both atlases)
#
#  Run: python scripts/teleport-zone/atlas_tp.py [--preview out.png]
# ============================================================
import json
import os
import sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
TEX_DIR = os.path.join(ROOT, 'client', 'assets', 'textures')
OUT_DIR = os.path.join(ROOT, 'client', 'assets', 'props', 'textures')
OUT_LAYOUT = os.path.join(HERE, 'atlas-layout.json')

BRAIN_DIR = r'C:\Users\Kulibyaka\.gemini\antigravity\brain\42423428-98db-4589-8e1c-ecf2194741ab'
SHEET_METAL = os.path.join(BRAIN_DIR, 'tp_mech_metal_gen_1795900286448.jpg')
SHEET_DETAIL = os.path.join(BRAIN_DIR, 'steampunk_medieval_albedo_sheet_v2_1795900346161.jpg')

SIZE = 1024
GUTTER = 6


def load_rgb(path):
    if not os.path.exists(path):
        raise FileNotFoundError('Missing texture source: ' + path)
    return Image.open(path).convert('RGB')


def crop_quad(img, qx, qy, margin=0.025):
    w, h = img.size
    hx, hy = w // 2, h // 2
    x0 = qx * hx + int(hx * margin)
    y0 = qy * hy + int(hy * margin)
    x1 = (qx + 1) * hx - int(hx * margin)
    y1 = (qy + 1) * hy - int(hy * margin)
    return img.crop((x0, y0, x1, y1))


def resize_np(im, w, h):
    return np.asarray(im.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255.0


def grade_tone(arr, mul=(1.0, 1.0, 1.0), gamma=1.0, sat=1.0):
    out = np.power(np.clip(arr, 0.0, 1.0), gamma)
    if sat != 1.0:
        lum = out.mean(axis=-1, keepdims=True)
        out = np.clip(lum + (out - lum) * sat, 0.0, 1.0)
    out = out * np.array(mul, dtype=np.float32)
    return np.clip(out, 0.0, 1.0)


def make_seamless_h(arr, blend_px=40):
    """Cross-fade horizontal edges so strip U wraps seamlessly."""
    h, w, c = arr.shape
    b = min(blend_px, w // 4)
    if b <= 1:
        return arr
    out = arr.copy()
    t = np.linspace(0.0, 1.0, b, dtype=np.float32)[None, :, None]
    left = arr[:, :b]
    right = arr[:, -b:]
    seam = right * (1.0 - t) + left * t
    out[:, :b] = seam
    out[:, -b:] = right * (1.0 - t) + left * t
    return out


def make_aspect_strip(im, out_w, out_h, repeats_x=4):
    """Preserve real-world square stone/tile aspect by scaling to tile_w and tiling horizontally,
    cropping a clean horizontal band of height out_h with vertical periodic cross-fade."""
    tw = max(32, out_w // repeats_x)
    sq = np.asarray(im.resize((tw, tw), Image.LANCZOS)).astype(np.float32) / 255.0
    ch = min(out_h, tw - 12)
    band = sq[:ch, :].copy()
    # Gentle vertical blend across top/bottom 10px so UV wrapping in V never shows a seam
    bv = min(10, ch // 5)
    if bv > 1:
        t = np.linspace(0.0, 1.0, bv, dtype=np.float32)[:, None, None]
        top_part = sq[tw - bv:tw, :]
        bot_part = sq[:ch, :][:bv, :]
        seam = top_part * (1.0 - t) + bot_part * t
        band[:bv, :] = seam
    tiled = np.tile(band, (1, repeats_x, 1))
    if tiled.shape[1] != out_w or tiled.shape[0] != out_h:
        res = Image.fromarray((np.clip(tiled, 0, 1) * 255).astype(np.uint8)).resize((out_w, out_h), Image.LANCZOS)
        tiled = np.asarray(res).astype(np.float32) / 255.0
    return make_seamless_h(tiled, blend_px=12)


def make_banner_cell(w, h):
    """Burgundy/gold steampunk teleport banner with compass-gear medallion."""
    im = Image.new('RGB', (w, h), (108, 28, 28))
    d = ImageDraw.Draw(im)
    # Gold vertical side trim & chevron bottom band
    d.rectangle([0, 0, w - 1, h - 1], outline=(188, 148, 66), width=8)
    d.rectangle([14, 14, w - 15, h - 15], outline=(214, 174, 88), width=3)
    cx, cy = w // 2, int(h * 0.44)
    r_out = int(min(w, h) * 0.28)
    # Gear teeth silhouette
    import math
    for i in range(12):
        a = 2 * math.pi * i / 12
        tx = cx + math.cos(a) * (r_out + 8)
        ty = cy + math.sin(a) * (r_out + 8)
        d.ellipse([tx - 7, ty - 7, tx + 7, ty + 7], fill=(212, 168, 76))
    d.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=(184, 140, 56), outline=(58, 32, 18), width=3)
    d.ellipse([cx - r_out + 10, cy - r_out + 10, cx + r_out - 10, cy + r_out - 10], fill=(34, 68, 82))
    # Four compass star points in bright ether teal/gold
    for ang, rlen, col in [(0, r_out - 12, (112, 232, 240)), (math.pi / 2, r_out - 12, (112, 232, 240)),
                           (math.pi, r_out - 12, (112, 232, 240)), (-math.pi / 2, r_out - 12, (112, 232, 240))]:
        px = cx + math.cos(ang) * rlen
        py = cy + math.sin(ang) * rlen
        ox = cx + math.cos(ang + math.pi / 2) * 8
        oy = cy + math.sin(ang + math.pi / 2) * 8
        qx = cx + math.cos(ang - math.pi / 2) * 8
        qy = cy + math.sin(ang - math.pi / 2) * 8
        d.polygon([(px, py), (ox, oy), (cx, cy), (qx, qy)], fill=col)
    d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=(238, 206, 118))
    # Subtle woven fabric grain
    arr = np.asarray(im).astype(np.float32) / 255.0
    yy, xx = np.mgrid[0:h, 0:w]
    weave = 0.94 + 0.06 * np.sin(xx * 1.4) * np.sin(yy * 1.4)
    return np.clip(arr * weave[..., None], 0.0, 1.0)


def make_schedule_cell(w, h):
    """Aged parchment route manifest and mechanical schematic on dark slate back."""
    im = Image.new('RGB', (w, h), (42, 34, 28))
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, w - 11, h - 11], fill=(214, 198, 164), outline=(146, 120, 82), width=3)
    d.rectangle([18, 18, w - 19, h - 19], outline=(132, 92, 52), width=2)
    # Header divider & wax stamp
    d.line([(26, 48), (w - 26, 48)], fill=(96, 52, 36), width=3)
    for row in range(62, h - 46, 18):
        len_x = w - 34 if (row % 36) else int(w * 0.72)
        d.line([(28, row), (len_x, row)], fill=(72, 58, 44), width=2)
    # Red/gold wax seal bottom-right & route schematic circle bottom-left
    d.ellipse([w - 58, h - 58, w - 24, h - 24], fill=(152, 36, 30), outline=(92, 20, 18), width=2)
    d.ellipse([28, h - 62, 68, h - 22], outline=(38, 86, 98), width=2)
    d.line([(36, h - 42), (60, h - 42)], fill=(38, 86, 98), width=2)
    d.line([(48, h - 54), (48, h - 30)], fill=(38, 86, 98), width=2)
    arr = np.asarray(im).astype(np.float32) / 255.0
    rng = np.random.default_rng(77)
    grain = 0.95 + 0.08 * rng.uniform(-0.5, 0.5, size=(h, w, 1)).astype(np.float32)
    return np.clip(arr * grain, 0.0, 1.0)


class AtlasPacker:
    def __init__(self, size=SIZE):
        self.size = size
        self.buf = np.zeros((size, size, 3), dtype=np.float32)
        self.meta = {'size': size, 'gutter': GUTTER, 'strips': {}, 'cells': {}}

    def put_strip(self, name, y0, box_h, arr, height_m, wrap_v=True):
        """Place horizontal full-width tiling strip at y0..y0+box_h with gutter."""
        ch = box_h - 2 * GUTTER
        if arr.shape[:2] != (ch, self.size):
            im = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)).resize((self.size, ch), Image.LANCZOS)
            arr = np.asarray(im).astype(np.float32) / 255.0
        if wrap_v:
            top_g = arr[-GUTTER:]
            bot_g = arr[:GUTTER]
        else:
            top_g = np.repeat(arr[:1], GUTTER, axis=0)
            bot_g = np.repeat(arr[-1:], GUTTER, axis=0)
        self.buf[y0:y0 + box_h] = np.concatenate([top_g, arr, bot_g], axis=0)
        self.meta['strips'][name] = {
            'v0': 1.0 - (y0 + box_h - GUTTER) / self.size,
            'v1': 1.0 - (y0 + GUTTER) / self.size,
            'heightM': float(height_m),
            'px': [y0, y0 + box_h],
        }

    def put_cell(self, name, x, y0, wpx, hpx, arr, edge_wrap=False):
        cw, ch = wpx - 2 * GUTTER, hpx - 2 * GUTTER
        if arr.shape[:2] != (ch, cw):
            im = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)).resize((cw, ch), Image.LANCZOS)
            arr = np.asarray(im).astype(np.float32) / 255.0
        mode = 'wrap' if edge_wrap else 'edge'
        full = np.pad(arr, ((GUTTER, GUTTER), (GUTTER, GUTTER), (0, 0)), mode=mode)
        self.buf[y0:y0 + hpx, x:x + wpx] = full
        self.meta['cells'][name] = {
            'u0': (x + GUTTER) / self.size,
            'u1': (x + wpx - GUTTER) / self.size,
            'v0': 1.0 - (y0 + hpx - GUTTER) / self.size,
            'v1': 1.0 - (y0 + GUTTER) / self.size,
            'px': [x, y0, wpx, hpx],
        }

    def save_webp(self, path):
        img = Image.fromarray(np.clip(self.buf * 255.0 + 0.5, 0, 255).astype(np.uint8), 'RGB')
        img.save(path, 'WEBP', quality=84, method=6)
        return img, os.path.getsize(path)


def hex_arr(h, w, hex_col, jitter=0.025, seed=1):
    r = int(hex_col[1:3], 16) / 255.0
    g = int(hex_col[3:5], 16) / 255.0
    b = int(hex_col[5:7], 16) / 255.0
    base = np.full((h, w, 3), [r, g, b], dtype=np.float32)
    rng = np.random.default_rng(seed)
    return np.clip(base + rng.uniform(-jitter, jitter, size=(h, w, 3)).astype(np.float32), 0.0, 1.0)


def build_arch_atlas():
    p = AtlasPacker(SIZE)
    detail_img = load_rgb(SHEET_DETAIL)

    # Load Poly Haven 2K/1K textures (100% CC0 photo sources) with aspect-preserved tiling strips
    cobble1 = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'cobblestone_floor_001_diffuse_2k.jpg')), SIZE, 116, repeats_x=5)
    cobble2 = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'cobblestone_large_01_diff_1k.jpg')), SIZE, 116, repeats_x=4)
    stone_dk = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'castle_wall_slates_diff_2k.jpg')), SIZE, 116, repeats_x=4)
    plaster = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'medieval_wall_01_diffuse_2k.jpg')), SIZE, 116, repeats_x=4)
    roof = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'roof_slates_02_diffuse_2k.jpg')), SIZE, 116, repeats_x=5)
    plank_dk = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'dark_wooden_planks_diffuse_2k.jpg')), SIZE, 84, repeats_x=4)
    wood_wm = make_aspect_strip(load_rgb(os.path.join(TEX_DIR, 'wood_table_worn_diff_1k.jpg')), SIZE, 84, repeats_x=4)

    p.put_strip('cobble_plaza', 0, 128, grade_tone(cobble1, (1.02, 0.99, 0.94), 0.96, 0.92), 2.2)
    p.put_strip('cobble_flags', 128, 128, grade_tone(cobble2, (1.00, 0.97, 0.92), 0.96, 0.88), 2.2)
    p.put_strip('stone_dark', 256, 128, grade_tone(stone_dk, (0.94, 0.93, 0.91), 0.98, 0.85), 1.8)
    p.put_strip('plaster', 384, 128, grade_tone(plaster, (0.96, 0.93, 0.86), 0.97, 0.72), 2.6)
    p.put_strip('roof_slate', 512, 128, grade_tone(roof, (0.95, 0.97, 1.02), 0.94, 0.85), 1.8)
    p.put_strip('plank_dark', 640, 96, grade_tone(plank_dk, (1.05, 0.98, 0.92), 0.92, 0.92), 1.2)
    p.put_strip('wood_warm', 736, 96, grade_tone(wood_wm, (1.04, 0.98, 0.90), 0.95, 0.92), 1.0)

    # Bottom row y: 832..1024 (h=192)
    door_arr = resize_np(crop_quad(detail_img, 0, 1, 0.02), 180 - 2 * GUTTER, 192 - 2 * GUTTER)
    awning_arr = make_seamless_h(resize_np(crop_quad(detail_img, 1, 1, 0.02), 180 - 2 * GUTTER, 192 - 2 * GUTTER), 16)
    stone_trim = resize_np(load_rgb(os.path.join(TEX_DIR, 'stone_wall_diff_2k.jpg')), 152 - 2 * GUTTER, 192 - 2 * GUTTER)

    p.put_cell('cell_door', 0, 832, 180, 192, door_arr)
    p.put_cell('cell_awning', 180, 832, 180, 192, awning_arr, edge_wrap=True)
    p.put_cell('cell_banner_tp', 360, 832, 180, 192, make_banner_cell(180 - 2 * GUTTER, 192 - 2 * GUTTER))
    p.put_cell('cell_schedule', 540, 832, 180, 192, make_schedule_cell(180 - 2 * GUTTER, 192 - 2 * GUTTER))
    p.put_cell('cell_stone_trim', 720, 832, 152, 192, grade_tone(stone_trim, (1.04, 1.00, 0.94), 0.96, 0.85), edge_wrap=True)

    # 16 compact material swatches in remaining x: 872..1024 (152x192 -> 4x4 of 38x48)
    arch_pal = [
        ('pal_timber_dark', '#3b281a'), ('pal_oak', '#7b5535'),
        ('pal_stone', '#7d776c'), ('pal_charcoal', '#2c2c2e'),
        ('pal_burgundy', '#7a2220'), ('pal_cream', '#dfd4b8'),
        ('pal_slate', '#464d56'), ('pal_rope', '#a68757'),
        ('pal_leather', '#59331d'), ('pal_moss', '#465e2e'),
        ('pal_amber', '#e8a234'), ('pal_ether_teal', '#48d6de'),
        ('pal_soot', '#1b1918'), ('pal_brass', '#b99344'),
        ('pal_copper', '#a95c36'), ('pal_iron', '#3f4246'),
    ]
    for i, (name, hx) in enumerate(arch_pal):
        col = i % 4
        row = i // 4
        x0 = 872 + col * 38
        y0 = 832 + row * 48
        p.put_cell(name, x0, y0, 38, 48, hex_arr(48 - 2 * GUTTER, 38 - 2 * GUTTER, hx, seed=200 + i))

    return p


def build_mech_atlas():
    p = AtlasPacker(SIZE)
    metal_img = load_rgb(SHEET_METAL)
    detail_img = load_rgb(SHEET_DETAIL)

    # Top row y: 0..512 (2 crisp 512x512 photo-metal cells)
    bronze_arr = resize_np(crop_quad(metal_img, 0, 0, 0.02), 512 - 2 * GUTTER, 512 - 2 * GUTTER)
    brass_arr = resize_np(crop_quad(metal_img, 1, 0, 0.02), 512 - 2 * GUTTER, 512 - 2 * GUTTER)
    p.put_cell('cell_bronze_armor', 0, 0, 512, 512, bronze_arr, edge_wrap=True)
    p.put_cell('cell_brass_brushed', 512, 0, 512, 512, brass_arr)

    # Mid row y: 512..800 (h=288)
    copper_arr = resize_np(crop_quad(metal_img, 0, 1, 0.02), 384 - 2 * GUTTER, 288 - 2 * GUTTER)
    iron_arr = resize_np(crop_quad(metal_img, 1, 1, 0.02), 384 - 2 * GUTTER, 288 - 2 * GUTTER)
    cog_arr = resize_np(crop_quad(detail_img, 1, 0, 0.02), 256 - 2 * GUTTER, 288 - 2 * GUTTER)
    p.put_cell('cell_copper_boiler', 0, 512, 384, 288, copper_arr, edge_wrap=True)
    p.put_cell('cell_cast_iron', 384, 512, 384, 288, iron_arr, edge_wrap=True)
    p.put_cell('cell_cog_inlay', 768, 512, 256, 288, cog_arr)

    # Bottom row y: 800..1024 (h=224)
    gauge_arr = resize_np(crop_quad(detail_img, 0, 0, 0.02), 224 - 2 * GUTTER, 224 - 2 * GUTTER)
    p.put_cell('cell_gauge_dial', 0, 800, 224, 224, gauge_arr)

    # Two horizontal tiling metal strips inside x: 224..768 (w=544) for long rails & pipes
    rail_tile = make_seamless_h(resize_np(crop_quad(metal_img, 1, 1, 0.02), 544 - 2 * GUTTER, 112 - 2 * GUTTER), 36)
    pipe_tile = make_seamless_h(resize_np(crop_quad(metal_img, 0, 1, 0.02), 544 - 2 * GUTTER, 112 - 2 * GUTTER), 36)
    p.put_cell('cell_rail_strip', 224, 800, 544, 112, rail_tile, edge_wrap=True)
    p.put_cell('cell_copper_strip', 224, 912, 544, 112, pipe_tile, edge_wrap=True)

    # Metal swatches in x: 768..1024, y: 800..1024 (256x224 -> 4x4 of 64x56)
    mech_pal = [
        ('pal_bronze', '#8d6a42'), ('pal_brass', '#c49d46'),
        ('pal_copper', '#ad5e34'), ('pal_iron', '#35373a'),
        ('pal_dark_iron', '#202225'), ('pal_steel', '#697078'),
        ('pal_soot', '#171616'), ('pal_rust', '#6e3922'),
        ('pal_porcelain', '#d9d4c6'), ('pal_ether_teal', '#50e0eb'),
        ('pal_amber', '#f2aa36'), ('pal_patina', '#466f5f'),
        ('pal_rivet_gold', '#d8b460'), ('pal_oil_black', '#14171a'),
        ('pal_wood_dark', '#3e2919'), ('pal_leather_dark', '#4a2b18'),
    ]
    for i, (name, hx) in enumerate(mech_pal):
        col = i % 4
        row = i // 4
        x0 = 768 + col * 64
        y0 = 800 + row * 56
        p.put_cell(name, x0, y0, 64, 56, hex_arr(56 - 2 * GUTTER, 64 - 2 * GUTTER, hx, seed=500 + i))

    return p


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    arch = build_arch_atlas()
    mech = build_mech_atlas()

    arch_path = os.path.join(OUT_DIR, 'tp_arch_atlas.webp')
    mech_path = os.path.join(OUT_DIR, 'tp_mech_atlas.webp')
    arch_img, arch_sz = arch.save_webp(arch_path)
    mech_img, mech_sz = mech.save_webp(mech_path)

    # Ensure tav_glow.webp exists (also built by tavern_textures.py)
    glow_path = os.path.join(OUT_DIR, 'tav_glow.webp')
    if not os.path.exists(glow_path):
        Image.new('RGB', (16, 16), (255, 186, 92)).save(glow_path, 'WEBP', quality=90)

    with open(OUT_LAYOUT, 'w', encoding='utf-8') as f:
        json.dump({
            'tp_arch_atlas': arch.meta,
            'tp_mech_atlas': mech.meta,
        }, f, ensure_ascii=False, indent=1)

    print(f'[tp_atlas] tp_arch_atlas.webp: {arch_sz // 1024} KB')
    print(f'[tp_atlas] tp_mech_atlas.webp: {mech_sz // 1024} KB')
    print(f'[tp_atlas] layout -> {os.path.relpath(OUT_LAYOUT, ROOT)}')

    if '--preview' in sys.argv:
        idx = sys.argv.index('--preview')
        out_dir = sys.argv[idx + 1]
        os.makedirs(out_dir, exist_ok=True)
        arch_img.save(os.path.join(out_dir, 'tp_arch_atlas_preview.png'))
        mech_img.save(os.path.join(out_dir, 'tp_mech_atlas_preview.png'))
        print('[tp_atlas] PNG previews saved in', out_dir)


if __name__ == '__main__':
    main()
