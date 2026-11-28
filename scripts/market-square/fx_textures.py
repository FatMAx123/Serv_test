# ============================================================
#  SCRIPTS / MARKET-SQUARE / FX_TEXTURES.PY
#  Спрайтовый лист воды для фонтанов и колодцев (client/data/textures/fx_water.webp, 512×1024):
#   верхние 4×4 кадра — брызги (splash), нижние 4×4 — водяная пыль (mist), по 128² каждый.
#  Кадры рендерит Blender (render_water_fx.py: симуляция частиц, Cycles, размытие движения) —
#  этот скрипт запускает его и собирает лист. Читает client/js/fountain-fx.js (4×4, ряды 0–3 / 4–7).
#  Запуск: python scripts/market-square/fx_textures.py [--blender путь]
# ============================================================
import os
import subprocess
import sys
import tempfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OUT = os.path.join(ROOT, 'client', 'data', 'textures', 'fx_water.webp')
BLENDER = 'D:/3d/Blernder/blender.exe'
F = 128


def main():
    blender = sys.argv[sys.argv.index('--blender') + 1] if '--blender' in sys.argv else BLENDER
    tmp = tempfile.mkdtemp(prefix='mkt_fx_')
    r = subprocess.run([blender, '-b', '--factory-startup', '-P', os.path.join(HERE, 'render_water_fx.py'), '--', tmp],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    for line in (r.stdout or '').splitlines():
        if line.startswith('[fx]') or 'Error' in line or 'Traceback' in line:
            print(line)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        sys.exit('[fx] Blender завершился с ошибкой')
    sheet = Image.new('RGBA', (4 * F, 8 * F), (0, 0, 0, 0))
    for row0, prefix in ((0, 'splash'), (4, 'mist')):
        for i in range(16):
            im = Image.open(os.path.join(tmp, '%s_%02d.png' % (prefix, i))).convert('RGBA')
            if im.size != (F, F):
                im = im.resize((F, F), Image.LANCZOS)
            sheet.paste(im, ((i % 4) * F, (row0 + i // 4) * F))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sheet.save(OUT, 'WEBP', quality=86, method=6, alpha_quality=90)
    print('[fx] лист → %s (%d байт)' % (os.path.relpath(OUT, ROOT), os.path.getsize(OUT)))
    if '--preview' in sys.argv:
        bg = Image.new('RGBA', sheet.size, (40, 60, 80, 255))
        bg.alpha_composite(sheet)
        bg.convert('RGB').save(sys.argv[sys.argv.index('--preview') + 1])


if __name__ == '__main__':
    main()
