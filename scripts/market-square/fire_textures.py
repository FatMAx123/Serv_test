# ============================================================
#  SCRIPTS / MARKET-SQUARE / FIRE_TEXTURES.PY
#  Спрайтовый лист огня камина (client/data/textures/fx_fire.webp, 1024×1024):
#  32 кадра 128×256 сеткой 8×4 (кадр i: столбец i % 8, ряд i // 8, ряд 0 — верх листа).
#  Кадры рендерит Blender (render_fire_fx.py: симуляция горения Mantaflow, объём пламени в Cycles) —
#  этот скрипт запускает его и собирает лист с бесшовной петлёй: последние 8 отснятых кадров
#  плавно вплетены в первые, поэтому 31-й кадр переходит в 0-й без скачка.
#  Цвет — свечение на чёрном (спрайт аддитивный, client/js/fire-fx.js).
#  Запуск: python scripts/market-square/fire_textures.py [--blender путь] [--frames папка] [--preview out.png]
# ============================================================
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OUT = os.path.join(ROOT, 'client', 'data', 'textures', 'fx_fire.webp')
BLENDER = 'D:/3d/Blernder/blender.exe'
FW, FH = 128, 256
N, K = 32, 8          # кадров в петле; кадров перекрёстного затухания


def main():
    a = sys.argv
    frames = a[a.index('--frames') + 1] if '--frames' in a else None
    if not frames:
        blender = a[a.index('--blender') + 1] if '--blender' in a else BLENDER
        frames = tempfile.mkdtemp(prefix='mkt_fire_')
        r = subprocess.run([blender, '-b', '--factory-startup', '-P', os.path.join(HERE, 'render_fire_fx.py'), '--', frames],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        for line in (r.stdout or '').splitlines():
            if 'Error' in line or 'Traceback' in line:
                print(line)
        if r.returncode != 0:
            print(r.stderr[-2000:])
            sys.exit('[fire] Blender завершился с ошибкой')
    raw = []
    for i in range(N + K):
        im = Image.open(os.path.join(frames, 'fire_%02d.png' % i)).convert('RGB')
        if im.size != (FW, FH):
            im = im.resize((FW, FH), Image.LANCZOS)
        raw.append(np.asarray(im, np.float32))
    sheet = np.zeros((4 * FH, 8 * FW, 3), np.float32)
    for i in range(N):
        f = raw[i]
        if i < K:                       # начало петли = продолжение её конца
            t = i / K
            f = raw[N + i] * (1 - t) + raw[i] * t
        r_, c_ = i // 8, i % 8
        sheet[r_ * FH:(r_ + 1) * FH, c_ * FW:(c_ + 1) * FW] = f
    img = Image.fromarray(np.clip(sheet, 0, 255).astype(np.uint8), 'RGB')
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT, 'WEBP', quality=88, method=6)
    print('[fire] лист → %s (%d байт)' % (os.path.relpath(OUT, ROOT), os.path.getsize(OUT)))
    if '--preview' in a:
        img.save(a[a.index('--preview') + 1])


if __name__ == '__main__':
    main()
