# ============================================================
#  SCRIPTS / MARKET-SQUARE / TAVERN_TEXTURES.PY
#  Текстуры таверны «Шестерня и кружка» — только фото (Poly Haven, CC0; client/assets/textures/*),
#  без процедурной «синтетики». Каждая — отдельный материал 512² с повтором в метрах
#  (build_tavern.py ставит UV в метрах мира): фото не мылится, как в атласе-полосах.
#    tav_stone_dark  ← castle_wall_slates      тёмный бутовый камень первого этажа снаружи
#    tav_stone_light ← stone_wall              светлый камень: камин, стены зала, дымоходы
#    tav_plaster     ← medieval_wall_01        штукатурка фахверка (чуть приглушена)
#    tav_beam        ← dark_wooden_planks      брусья, стропила, балки
#    tav_planks      ← medieval_wood           двери, ставни, корыто
#    tav_wood        ← wood_table_worn         стойка, столы, лавки, галерея, лестницы
#    tav_roof        ← grey_roof_01            кровля
#    tav_floor       ← town_cobblestone        плиты пола (как дороги автора)
#    tav_copper / tav_brass / tav_iron ← metal_plate_02 с тонировкой: медь, латунь, кованое железо
#    tav_glow        тёплый свет окон (ровный цвет, без узора; переплёт — геометрия)
#    tav_pal         ровные цвета мелочи 4×4: свечи, стекло с пивом, циферблаты, верёвка…
#  Запуск: python scripts/market-square/tavern_textures.py
# ============================================================
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
SRC = os.path.join(ROOT, 'client', 'assets', 'textures')
OUT = os.path.join(ROOT, 'client', 'assets', 'props', 'textures')
SIZE = 512

PHOTO = {
    'tav_stone_dark': ('castle_wall_slates_diff_2k.jpg', None),
    'tav_stone_light': ('stone_wall_diff_2k.jpg', None),
    'tav_plaster': ('medieval_wall_01_diffuse_2k.jpg', ('mute', 0.78, (0.96, 0.95, 0.92))),
    'tav_beam': ('dark_wooden_planks_diffuse_2k.jpg', None),
    'tav_planks': ('medieval_wood_diffuse_2k.jpg', None),
    'tav_wood': ('wood_table_worn_diff_1k.jpg', None),
    'tav_roof': ('grey_roof_01_diffuse_2k.jpg', None),
    'tav_floor': (os.path.join('..', '..', 'data', 'textures', 'town_cobblestone.webp'), None),
    # металл: фото листа, переведённое в тон (яркость фото сохраняется — царапины, заклёпки, пятна)
    'tav_copper': ('metal_plate_02_diff_1k.jpg', ('tint', (0.86, 0.47, 0.27), 1.35)),
    'tav_brass': ('metal_plate_02_diff_1k.jpg', ('tint', (0.88, 0.70, 0.34), 1.45)),
    'tav_iron': ('metal_plate_02_diff_1k.jpg', ('tint', (0.56, 0.56, 0.6), 1.25)),   # воронёное железо: тёмное, но читается в тени зала
}

# ровные цвета мелочи: ячейки 4×4 (16 px) — UV в центр ячейки (build_tavern.py PAL)
PAL = ['candle', 'beer', 'glass', 'dial', 'rope', 'cloth_red', 'cloth_green', 'soot',
       'ember', 'leaf', 'bread', 'pewter', 'black', 'cream', 'moss', 'apple']
PAL_RGB = {
    'candle': (232, 222, 196), 'beer': (196, 120, 34), 'glass': (170, 200, 205), 'dial': (238, 230, 205),
    'rope': (150, 118, 78), 'cloth_red': (128, 34, 30), 'cloth_green': (44, 82, 48), 'soot': (26, 22, 20),
    'ember': (255, 120, 30), 'leaf': (70, 96, 44), 'bread': (190, 138, 72), 'pewter': (150, 152, 150),
    'black': (18, 16, 15), 'cream': (230, 218, 186), 'moss': (64, 84, 40), 'apple': (176, 40, 30),
}


def photo(name, src, fx):
    im = Image.open(os.path.join(SRC, src)).convert('RGB')
    if im.size != (SIZE, SIZE):
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32) / 255.0
    if fx and fx[0] == 'tint':
        lum = a @ np.array([0.299, 0.587, 0.114], np.float32)
        lum = lum / max(1e-3, float(lum.mean()))
        a = np.clip(lum[..., None] * np.array(fx[1], np.float32) * (fx[2] * 0.5), 0, 1)
    elif fx and fx[0] == 'mute':
        mean = a.mean(axis=(0, 1), keepdims=True)
        a = np.clip((a - mean) * fx[1] + mean, 0, 1) * np.array(fx[2], np.float32)
    Image.fromarray((a * 255 + 0.5).astype(np.uint8)).save(os.path.join(OUT, name + '.webp'), 'WEBP', quality=82, method=6)
    return os.path.getsize(os.path.join(OUT, name + '.webp'))


def main():
    os.makedirs(OUT, exist_ok=True)
    total = 0
    for name, (src, fx) in PHOTO.items():
        if not os.path.exists(os.path.join(SRC, src)):
            sys.exit('[tavern] нет фото-текстуры: ' + src)
        total += photo(name, src, fx)
    # свет окон: тёплый ровный цвет
    Image.new('RGB', (16, 16), (255, 186, 92)).save(os.path.join(OUT, 'tav_glow.webp'), 'WEBP', quality=90)
    pal = Image.new('RGB', (64, 64))
    for i, k in enumerate(PAL):
        pal.paste(Image.new('RGB', (16, 16), PAL_RGB[k]), ((i % 4) * 16, (i // 4) * 16))
    pal.save(os.path.join(OUT, 'tav_pal.webp'), 'WEBP', lossless=True)
    print('[tavern] %d фото-текстур 512² (%.0f КБ) + свет окон + палитра → client/assets/props/textures/' % (len(PHOTO), total / 1024))


if __name__ == '__main__':
    main()
