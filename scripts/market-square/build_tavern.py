# ============================================================
#  SCRIPTS / MARKET-SQUARE / BUILD_TAVERN.PY  (headless Blender)
#  Таверна «Шестерня и кружка» на рыночной площади — по референсам автора:
#   снаружи: каменный первый этаж с арочными дверью и окнами, фахверк с выносом второго этажа,
#   эркер, фронтоны, крутая сланцевая кровля, каменный дымоход и медные трубы, манометры,
#   шестерни, кованый кронштейн с вывеской «кружка в шестерне», пристройка-башня с балконом
#   и краном, водяное колесо (отдельная вращающаяся модель);
#   внутри: двусветный зал, каменный камин с огнём, две винтовые лестницы на галерею,
#   стропила, барная стойка с медной пивоварней (котлы, манометры, стеклянные колбы, краны),
#   люстры-колёса со свечами, столы, лавки, табуреты, бочки.
#  Только фото-текстуры (tavern_textures.py), UV в метрах мира; на каждый материал — свой узел GLB
#  (и на каждый LOD), см. build_market.export_piece. Мебель — отдельные модели (инстансинг).
#  Огонь, свечи, дым и пар — точки fx (client/js/fire-fx.js, fountain-fx.js).
#
#  Оси: Blender Z вверх, фасад смотрит в −Y → в игре фасад смотрит в +Z (на фонтан).
#  Пол зала — z = 0; цоколь уходит до z = −1.4 (рельеф участка ~0.9 м).
#  Запуск: blender -b --factory-startup -P scripts/market-square/build_tavern.py -- [детали] [--preview out.png]
# ============================================================
import json
import math
import os
import sys

from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
BM = os.path.join(HERE, 'build_market.py')
_src = open(BM, encoding='utf-8').read().replace('\r\n', '\n')
G = {'__file__': BM, '__name__': 'market_lib'}
exec(compile(_src[:_src.rfind('\nmain()')], BM, 'exec'), G)

MB, place, T, R, S = G['MB'], G['place'], G['T'], G['R'], G['S']
lathe, tube, limb, sphere, gear_flat = G['lathe'], G['tube'], G['limb'], G['sphere'], G['gear_flat']
newell, export_piece, fx, MANIFEST = G['K']['newell'], G['export_piece'], G['fx'], G['MANIFEST']

# ---- материалы: ключ → (имя материала = имя текстуры, метров на повтор) ----
MAT = {
    'stone_dark': ('tav_stone_dark', 2.6), 'stone_light': ('tav_stone_light', 2.4), 'plaster': ('tav_plaster', 3.0),
    'beam': ('tav_beam', 2.2), 'planks': ('tav_planks', 2.0), 'wood': ('tav_wood', 1.6), 'roof': ('tav_roof', 3.4),
    'floor': ('tav_floor', 4.0), 'copper': ('tav_copper', 1.2), 'brass': ('tav_brass', 1.0), 'iron': ('tav_iron', 1.6),
    'glow': ('tav_glow', 1.0), 'pal': ('tav_pal', 1.0), 'water': ('mkt_water', 1.0),
}
ORDER = ['stone_dark', 'plaster', 'beam', 'roof', 'stone_light', 'floor', 'wood', 'planks', 'copper', 'brass', 'iron',
         'glow', 'pal', 'water']
GRAIN = {'beam', 'wood', 'roof'}           # текстура вдоль длинного ребра грани (волокна, ряды черепицы)
PAL = ['candle', 'beer', 'glass', 'dial', 'rope', 'cloth_red', 'cloth_green', 'soot',
       'ember', 'leaf', 'bread', 'pewter', 'black', 'cream', 'moss', 'apple']
UV0 = [(0.0, 0.0)] * 64


def uv_proj(pts, mode, tile):
    n = newell(pts)
    n = n.normalized() if n.length > 1e-9 else Vector((0, 0, 1))
    if mode == 'grain':
        best = None
        for i in range(len(pts)):
            e = pts[(i + 1) % len(pts)] - pts[i]
            if best is None or e.length > best.length:
                best = e
        d = best.normalized() if best.length > 1e-9 else Vector((1, 0, 0))
        w = n.cross(d)
        w = w.normalized() if w.length > 1e-9 else Vector((0, 0, 1))
        return [(p.dot(d) / tile, p.dot(w) / tile) for p in pts]
    ax = max(range(3), key=lambda i: abs(n[i]))
    if ax == 2:
        return [(p.x / tile, p.y / tile) for p in pts]
    if ax == 0:
        return [(p.y / tile, p.z / tile) for p in pts]
    return [(p.x / tile, p.z / tile) for p in pts]


class Kit:
    """Геометрия по материалам: MB на каждый материал, UV — в метрах мира (или центр ячейки палитры)."""

    def __init__(self):
        self.b = {}
        self.M = Matrix.Identity(4)

    def mb(self, key):
        if key not in self.b:
            self.b[key] = MB()
        return self.b[key]

    def put(self, key, tmp, pal=None, keep_uv=False, mode=None):
        dst = self.mb(key)
        tile = MAT[key][1]
        for f, sm, uv in zip(tmp.f, tmp.sm, tmp.uv):
            pts = [self.M @ Vector(tmp.v[i]) for i in f]
            if key == 'pal':
                c = PAL.index(pal or 'black')
                uvs = [(((c % 4) + 0.5) / 4, 1 - ((c // 4) + 0.5) / 4)] * len(pts)
            elif key == 'glow':
                uvs = [(0.5, 0.5)] * len(pts)
            elif keep_uv:
                uvs = list(uv)
            else:
                uvs = uv_proj(pts, mode or ('grain' if key in GRAIN else 'box'), tile)
            dst.poly([tuple(p) for p in pts], uvs, smooth=sm, skey=key)

    def add(self, key, fn, *a, M=None, pal=None, mode=None, **kw):
        tmp = MB()
        if M is not None:
            tmp.M = M
        fn(tmp, *a, **kw)
        self.put(key, tmp, pal=pal, mode=mode)

    def poly(self, key, pts, outward=None, pal=None, uvs=None):
        tmp = MB()
        tmp.poly(pts, uvs or UV0[:len(pts)], outward)
        self.put(key, tmp, pal=pal, keep_uv=uvs is not None)

    def box(self, key, x0, x1, y0, y1, z0, z1, skip=(), pal=None):
        tmp = MB()
        F = {
            '-y': ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], (0, -1, 0)),
            '+y': ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], (0, 1, 0)),
            '-x': ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], (-1, 0, 0)),
            '+x': ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], (1, 0, 0)),
            '+z': ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], (0, 0, 1)),
            '-z': ([(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], (0, 0, -1)),
        }
        for k, (pts, n) in F.items():
            if k not in skip:
                tmp.poly(pts, UV0[:4], n)
        self.put(key, tmp, pal=pal)

    def obox(self, key, c, axes, half, pal=None, skip=()):
        """Повёрнутый ящик: центр c, оси axes (3 вектора), полуразмеры half."""
        ax, ay, az = [Vector(a).normalized() for a in axes]
        hx, hy, hz = half
        C = Vector(c)

        def P(i, j, k):
            return tuple(C + ax * (i * hx) + ay * (j * hy) + az * (k * hz))
        tmp = MB()
        quads = {
            '-y': ([P(-1, -1, -1), P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1)], -ay),
            '+y': ([P(1, 1, -1), P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1)], ay),
            '-x': ([P(-1, 1, -1), P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1)], -ax),
            '+x': ([P(1, -1, -1), P(1, 1, -1), P(1, 1, 1), P(1, -1, 1)], ax),
            '+z': ([P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1)], az),
            '-z': ([P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1), P(-1, -1, -1)], -az),
        }
        for k, (pts, n) in quads.items():
            if k not in skip:
                tmp.poly(pts, UV0[:4], tuple(n))
        self.put(key, tmp, pal=pal)

    def beam(self, key, a, b, w, h=None, up=(0, 0, 1), pal=None):
        """Брус между точками a и b, сечение w×h; верх сечения смотрит по up."""
        A, B = Vector(a), Vector(b)
        d = B - A
        L = d.length
        if L < 1e-6:
            return
        x = d / L
        u = Vector(up)
        y = u.cross(x)
        if y.length < 1e-6:
            y = Vector((0, 1, 0)).cross(x)
        y.normalize()
        z = x.cross(y).normalized()
        self.obox(key, (A + B) / 2, (x, y, z), (L / 2, w / 2, (h or w) / 2), pal=pal)

    def parts(self):
        out = []
        for k in ORDER:
            if k in self.b and self.b[k].f:
                out.append(('' if not out else '_' + k, self.b[k], MAT[k][0]))
        return out


# ============================================================
#  Стена с проёмами (дверь, окна, арки) — клетки вокруг проёмов + откосы
# ============================================================
def wall(kit, axis, c, s0, s1, z0, z1, t, out_sign, outer, inner, openings=(), cap=True, seg=8):
    """axis 'x' — стена вдоль X в плоскости y = c (наружная грань), 'y' — вдоль Y в x = c.
    out_sign: наружная нормаль +1/−1 по оси, перпендикулярной стене. Проёмы: dict(a, b, za, zb, arch)."""
    def P(s, z, d):
        if axis == 'x':
            return (s, c - out_sign * t * d, z)
        return (c - out_sign * t * d, s, z)
    n_out = (0, out_sign, 0) if axis == 'x' else (out_sign, 0, 0)
    n_in = tuple(-v for v in n_out)
    S = sorted({s0, s1} | {o['a'] for o in openings} | {o['b'] for o in openings})
    Z = sorted({z0, z1} | {o['za'] for o in openings} | {o['zb'] for o in openings})
    S = [s for s in S if s0 <= s <= s1]
    Z = [z for z in Z if z0 <= z <= z1]
    for i in range(len(S) - 1):
        for j in range(len(Z) - 1):
            sa, sb, za, zb = S[i], S[i + 1], Z[j], Z[j + 1]
            sm, zm = (sa + sb) / 2, (za + zb) / 2
            if any(o['a'] < sm < o['b'] and o['za'] < zm < o['zb'] for o in openings):
                continue
            kit.poly(outer, [P(sa, za, 0), P(sb, za, 0), P(sb, zb, 0), P(sa, zb, 0)], n_out)
            if inner:
                kit.poly(inner, [P(sb, za, 1), P(sa, za, 1), P(sa, zb, 1), P(sb, zb, 1)], n_in)
    for o in openings:
        a, b, za, zb = o['a'], o['b'], o['za'], o['zb']
        r = (b - a) / 2
        zs = zb - r if o.get('arch') else zb
        sc = (a + b) / 2
        # откосы
        jamb = outer if o.get('reveal') is None else o['reveal']
        kit.poly(jamb, [P(a, za, 0), P(a, za, 1), P(a, zs, 1), P(a, zs, 0)])
        kit.poly(jamb, [P(b, za, 1), P(b, za, 0), P(b, zs, 0), P(b, zs, 1)])
        if za > z0 + 1e-6:
            kit.poly(jamb, [P(a, za, 0), P(b, za, 0), P(b, za, 1), P(a, za, 1)])
        if o.get('arch'):
            arc = [(sc + r * math.cos(math.pi * k / seg), zs + r * math.sin(math.pi * k / seg)) for k in range(seg + 1)]
            for k in range(seg):
                (s1a, z1a), (s2a, z2a) = arc[k], arc[k + 1]
                kit.poly(jamb, [P(s1a, z1a, 1), P(s1a, z1a, 0), P(s2a, z2a, 0), P(s2a, z2a, 1)])
            # пазухи арки: углы прямоугольника над полукругом
            right = [(b, zb)] + [arc[k] for k in range(0, seg // 2 + 1)]
            left = [(a, zb)] + [arc[k] for k in range(seg, seg // 2 - 1, -1)]
            for poly_ in (right, left):
                kit.poly(outer, [P(s, z, 0) for s, z in poly_], n_out)
                if inner:
                    kit.poly(inner, [P(s, z, 1) for s, z in poly_], n_in)
        else:
            kit.poly(jamb, [P(a, zb, 1), P(b, zb, 1), P(b, zb, 0), P(a, zb, 0)])
    if cap:
        kit.poly(outer, [P(s0, z1, 0), P(s1, z1, 0), P(s1, z1, 1), P(s0, z1, 1)], (0, 0, 1))


def glazing(kit, axis, c, o, depth, out_sign, lattice=True, both=True, frame=None, lod=0):
    """Стекло окна (тёплый свет), ромбовидный свинцовый переплёт с обеих сторон."""
    def P(s, z, d):
        if axis == 'x':
            return (s, c - out_sign * d, z)
        return (c - out_sign * d, s, z)
    n_out = (0, out_sign, 0) if axis == 'x' else (out_sign, 0, 0)
    a, b, za, zb = o['a'], o['b'], o['za'], o['zb']
    r = (b - a) / 2
    zs = zb - r if o.get('arch') else zb
    sc = (a + b) / 2
    pts = [(a, za), (b, za), (b, zs)]
    if o.get('arch'):
        pts += [(sc + r * math.cos(math.pi * k / 8), zs + r * math.sin(math.pi * k / 8)) for k in range(1, 8)]
    pts += [(a, zs)]
    kit.poly('glow', [P(s, z, depth) for s, z in pts], n_out)
    if both:
        kit.poly('glow', [P(s, z, depth + 0.01) for s, z in pts[::-1]], tuple(-v for v in n_out))
    if not lattice or lod > 0:
        return
    # ромбы: два семейства диагоналей, обрезанные прямоугольником до пяты арки
    step = 0.26
    w = 0.022
    for sgn in (1, -1):
        k0 = int(math.floor(((a - sc) - (zs - za)) / step)) - 2
        k1 = int(math.ceil(((b - sc) + (zs - za)) / step)) + 2
        for k in range(k0, k1 + 1):
            # линия s = sc + k*step + sgn*(z - za)
            seg_pts = []
            for z_ in (za, zs):
                s_ = sc + k * step + sgn * (z_ - za)
                seg_pts.append((s_, z_))
            (sA, zA), (sB, zB) = seg_pts
            # обрезка по s ∈ [a, b]
            if sB == sA:
                continue
            ts = []
            for lim in (a, b):
                t_ = (lim - sA) / (sB - sA)
                if 0 < t_ < 1:
                    ts.append(t_)
            ts = sorted([0.0, 1.0] + ts)
            for i in range(len(ts) - 1):
                tm = (ts[i] + ts[i + 1]) / 2
                sm = sA + (sB - sA) * tm
                if not (a - 1e-6 <= sm <= b + 1e-6):
                    continue
                s1_, z1_ = sA + (sB - sA) * ts[i], zA + (zB - zA) * ts[i]
                s2_, z2_ = sA + (sB - sA) * ts[i + 1], zA + (zB - zA) * ts[i + 1]
                for dd, nn in ((depth - 0.015, n_out), (depth + 0.025, tuple(-v for v in n_out))):
                    A_, B_ = Vector(P(s1_, z1_, dd)), Vector(P(s2_, z2_, dd))
                    d_ = (B_ - A_)
                    if d_.length < 1e-4:
                        continue
                    perp = Vector(nn).cross(d_.normalized()) * w
                    kit.poly('iron', [tuple(A_ - perp), tuple(B_ - perp), tuple(B_ + perp), tuple(A_ + perp)], nn)
    # средник и импост
    for dd, nn in ((depth - 0.02, n_out), (depth + 0.03, tuple(-v for v in n_out))):
        for s_ in (sc,):
            A_, B_ = Vector(P(s_, za, dd)), Vector(P(s_, zb if not o.get('arch') else zs + r, dd))
            perp = Vector(nn).cross((B_ - A_).normalized()) * 0.035
            kit.poly('iron', [tuple(A_ - perp), tuple(B_ - perp), tuple(B_ + perp), tuple(A_ + perp)], nn)


def arch_stones(kit, axis, c, o, out_sign, key='stone_light', n=9, depth=0.22, proud=0.06):
    """Клинчатые камни вокруг арки (выступают из стены)."""
    a, b, zb = o['a'], o['b'], o['zb']
    r = (b - a) / 2
    zs = zb - r
    sc = (a + b) / 2
    for k in range(n):
        t0, t1 = math.pi * k / n, math.pi * (k + 1) / n
        tm = (t0 + t1) / 2
        rr0, rr1 = r, r + depth + (0.06 if k % 2 else 0.0)
        quad = [(sc + rr0 * math.cos(t0), zs + rr0 * math.sin(t0)), (sc + rr1 * math.cos(t0), zs + rr1 * math.sin(t0)),
                (sc + rr1 * math.cos(t1), zs + rr1 * math.sin(t1)), (sc + rr0 * math.cos(t1), zs + rr0 * math.sin(t1))]
        def P(s, z, d):
            if axis == 'x':
                return (s, c + out_sign * d, z)
            return (c + out_sign * d, s, z)
        n_out = (0, out_sign, 0) if axis == 'x' else (out_sign, 0, 0)
        kit.poly(key, [P(s, z, proud) for s, z in (quad[1], quad[0], quad[3], quad[2])][::-1], n_out)
        for i in range(4):
            s1_, z1_ = quad[i]
            s2_, z2_ = quad[(i + 1) % 4]
            kit.poly(key, [P(s1_, z1_, 0), P(s2_, z2_, 0), P(s2_, z2_, proud), P(s1_, z1_, proud)])


def timber_wall(kit, axis, c, s0, s1, z0, z1, out_sign, windows=(), braces=True, lod=0, t=0.25, inner='plaster',
                inner_beams=True):
    """Фахверк: штукатурка + брусья (стойки, ригели, раскосы в крайних пролётах), окна в рамах."""
    ops = [dict(a=w['a'], b=w['b'], za=w['za'], zb=w['zb'], reveal='beam') for w in windows]
    wall(kit, axis, c, s0, s1, z0, z1, t, out_sign, 'plaster', inner, ops, cap=False)

    def P(s, z, d):
        if axis == 'x':
            return (s, c + out_sign * d, z)
        return (c + out_sign * d, s, z)
    up = (0, 0, 1)
    bw = 0.2
    pr = 0.05
    for d, side in ((pr, 1), (-(t + pr), -1)):
        if side < 0 and (not inner_beams or lod > 0):
            continue
        # подоконный брус и верхняя обвязка, порог
        for z_ in (z0 + bw / 2, z1 - bw / 2):
            kit.beam('beam', P(s0, z_, d), P(s1, z_, d), bw, bw, up)
        sill = None
        if windows:
            sill = min(w['za'] for w in windows) - 0.1
            kit.beam('beam', P(s0, sill, d), P(s1, sill, d), 0.16, 0.16, up)
        # стойки
        xs = sorted({s0 + bw / 2, s1 - bw / 2} | {w['a'] - 0.1 for w in windows} | {w['b'] + 0.1 for w in windows})
        span = s1 - s0
        n_mid = int(span / 1.7)
        for k in range(1, n_mid):
            s_ = s0 + span * k / n_mid
            if all(abs(s_ - x_) > 0.55 for x_ in xs) and not any(w['a'] - 0.2 < s_ < w['b'] + 0.2 for w in windows):
                xs.append(s_)
        for s_ in xs:
            kit.beam('beam', P(s_, z0 + bw, d), P(s_, z1 - bw, d), bw * 0.9, bw * 0.9, (0, 1, 0) if axis == 'x' else (1, 0, 0))
        xs = sorted(xs)
        # раскосы в крайних пролётах (как на референсе — к углам)
        if braces and len(xs) >= 2:
            for (sa, sb, rev) in ((xs[0], xs[1], False), (xs[-2], xs[-1], True)):
                if any(w['a'] - 0.2 < (sa + sb) / 2 < w['b'] + 0.2 for w in windows):
                    continue
                zt = sill if sill else (z0 + z1) / 2
                A_, B_ = (P(sa, z0 + bw, d), P(sb, zt, d)) if not rev else (P(sb, z0 + bw, d), P(sa, zt, d))
                kit.beam('beam', A_, B_, bw * 0.8, bw * 0.8, (0, 1, 0) if axis == 'x' else (1, 0, 0))
                A_, B_ = (P(sa, z1 - bw, d), P(sb, zt + 0.1, d)) if rev else (P(sb, z1 - bw, d), P(sa, zt + 0.1, d))
                kit.beam('beam', A_, B_, bw * 0.8, bw * 0.8, (0, 1, 0) if axis == 'x' else (1, 0, 0))
        # рамы окон
        for w in windows:
            kit.beam('beam', P(w['a'] - 0.05, w['zb'] + 0.06, d), P(w['b'] + 0.05, w['zb'] + 0.06, d), 0.14, 0.14, up)
            kit.beam('beam', P(w['a'] - 0.05, w['za'] - 0.05, d), P(w['b'] + 0.05, w['za'] - 0.05, d), 0.16, 0.12, up)
    for w in windows:
        glazing(kit, axis, c, w, 0.12, out_sign, lod=lod)


def gable(kit, axis, c, s0, s1, z0, zr, out_sign, window=None, lod=0, t=0.25):
    """Треугольный фронтон (штукатурка + брусья), окно по центру."""
    sc = (s0 + s1) / 2

    def P(s, z, d):
        if axis == 'x':
            return (s, c + out_sign * d, z)
        return (c + out_sign * d, s, z)
    n_out = (0, out_sign, 0) if axis == 'x' else (out_sign, 0, 0)
    n_in = tuple(-v for v in n_out)
    if window:
        a, b, za, zb = window
        outer = [(s0, z0), (s1, z0), (sc, zr)]
        # стену с окном режем на куски: низ, бока, верх
        pieces = [[(s0, z0), (s1, z0), (s1 - (s1 - sc) * (za - z0) / (zr - z0), za), (s0 + (sc - s0) * (za - z0) / (zr - z0), za)]]
        sl = lambda z: s0 + (sc - s0) * (z - z0) / (zr - z0)
        sr = lambda z: s1 - (s1 - sc) * (z - z0) / (zr - z0)
        pieces.append([(sl(za), za), (a, za), (a, zb), (sl(zb), zb)])
        pieces.append([(b, za), (sr(za), za), (sr(zb), zb), (b, zb)])
        pieces.append([(sl(zb), zb), (sr(zb), zb), (sc, zr)])
        for pc in pieces:
            kit.poly('plaster', [P(s, z, 0) for s, z in pc], n_out)
            kit.poly('plaster', [P(s, z, -t) for s, z in pc[::-1]], n_in)
        for (sa, sb, za_, zb_) in ((a, a, za, zb), (b, b, za, zb)):
            kit.poly('beam', [P(sa, za_, 0), P(sa, za_, -t), P(sa, zb_, -t), P(sa, zb_, 0)])
        kit.poly('beam', [P(a, zb, 0), P(b, zb, 0), P(b, zb, -t), P(a, zb, -t)])
        kit.poly('beam', [P(a, za, -t), P(b, za, -t), P(b, za, 0), P(a, za, 0)])
        glazing(kit, axis, c, dict(a=a, b=b, za=za, zb=zb), 0.12, out_sign, lod=lod)
    else:
        kit.poly('plaster', [P(s0, z0, 0), P(s1, z0, 0), P(sc, zr, 0)], n_out)
        kit.poly('plaster', [P(sc, zr, -t), P(s1, z0, -t), P(s0, z0, -t)], n_in)
    up = (0, 0, 1)
    d = 0.05
    kit.beam('beam', P(s0, z0 + 0.1, d), P(s1, z0 + 0.1, d), 0.2, 0.2, up)
    kit.beam('beam', P(sc, z0 + 0.2, d), P(sc, zr - 0.3, d), 0.18, 0.18, (0, 1, 0) if axis == 'x' else (1, 0, 0))
    if lod == 0:
        for k in (-1, 1):
            s_ = sc + k * (s1 - s0) * 0.25
            zt = z0 + (zr - z0) * 0.5
            kit.beam('beam', P(sc + k * (s1 - s0) * 0.42, z0 + 0.2, d), P(s_ if not window else sc + k * 0.9, zt, d), 0.16, 0.16,
                     (0, 1, 0) if axis == 'x' else (1, 0, 0))


def roof_slab(kit, eave_a, eave_b, ridge_b, ridge_a, t=0.22, under='beam'):
    """Скат кровли: четырёхугольник (по часовой сверху наружу), толщина t вниз по нормали."""
    pts = [Vector(p) for p in (eave_a, eave_b, ridge_b, ridge_a)]
    n = newell(pts).normalized()
    if n.z < 0:
        pts = pts[::-1]
        n = -n
    bot = [p - n * t for p in pts]
    kit.poly('roof', [tuple(p) for p in pts], tuple(n))
    kit.poly(under, [tuple(p) for p in bot[::-1]], tuple(-n))
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        kit.poly('beam', [tuple(a), tuple(bot[i]), tuple(bot[(i + 1) % 4]), tuple(b)])


def lathe_k(kit, key, prof, seg, M=None, pal=None, cap_top=True, cap_bot=False):
    kit.add(key, lathe, prof, seg, cell='pal_steel', cap_top=cap_top, cap_bot=cap_bot, M=M, pal=pal)


def tube_k(kit, key, pts, r, seg=8, pal=None):
    kit.add(key, tube, pts, r, seg, 'copper', pal=pal)


def gauge(kit, c, normal, r=0.22):
    """Манометр: латунный корпус, циферблат, стрелка."""
    n = Vector(normal).normalized()
    ref = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))
    x = ref.cross(n).normalized()
    y = n.cross(x).normalized()
    M = Matrix(((x.x, y.x, n.x, c[0]), (x.y, y.y, n.y, c[1]), (x.z, y.z, n.z, c[2]), (0, 0, 0, 1)))
    lathe_k(kit, 'brass', [(r, 0.0), (r, 0.08), (r * 0.86, 0.1)], 14, M=M, cap_top=False)
    lathe_k(kit, 'pal', [(r * 0.86, 0.085), (0.0, 0.085)], 14, M=M, pal='dial', cap_top=False)
    kit.beam('iron', tuple(Vector(c) + n * 0.1), tuple(Vector(c) + n * 0.1 + (x * 0.6 + y * 0.8) * r * 0.75), 0.02, 0.01,
             tuple(n))


def gear(kit, key, c, normal, r, teeth=12, thick=0.1):
    n = Vector(normal).normalized()
    ref = Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))
    x = ref.cross(n).normalized()
    y = n.cross(x).normalized()
    M = Matrix(((x.x, y.x, n.x, c[0]), (x.y, y.y, n.y, c[1]), (x.z, y.z, n.z, c[2]), (0, 0, 0, 1)))
    kit.add(key, gear_flat, r, r * 0.86, r * 0.28, teeth, thick, 'pal_dark_steel', M=M)
    # спицы-окна передаются силуэтом: ступица и обод
    lathe_k(kit, key, [(r * 0.3, thick), (r * 0.3, thick + 0.05), (0.0, thick + 0.05)], 10, M=M, cap_top=False)


# ============================================================
#  ЗДАНИЕ
# ============================================================
W2, D2 = 14.0, 7.2       # полуширина/полуглубина первого этажа (наружная грань): зал 26.8 × 13.2 м
TW = 0.6                  # толщина каменных стен
H1 = 4.6                  # верх каменного этажа
H2 = 8.4                  # верх фахверка = потолок зала
JET = 0.45                # вынос второго этажа по фасаду
RIDGE = 15.6              # конёк
BASE = -1.4               # низ цоколя
DOOR = dict(a=-2.6, b=-0.6, za=0.0, zb=3.15, arch=True)
SILL = 0.35               # каменный порог выступает перед дверью (по нему выходят на ступени)
GAL_Z = 4.0               # галерея
GAL_Y = D2 - TW - 2.5     # её край: галерея 2.5 м вдоль задней стены
WHEEL = (W2 + 4.4 + 0.95, 0.0, 2.9)    # ось водяного колеса (модель tav_waterwheel, ставит раскладка)
BAR_X = W2 - TW - 3.3                   # стойка бара (модель tav_bar): её передняя грань
BAR_Y = -2.15                           # центр стойки по Y: стойка в передней половине зала, за ней — котлы
# винтовые лестницы — в задних углах, у концов галереи: левая у стены, правая за концом стойки
SPIRALS = [(-(W2 - TW) + 1.75, GAL_Y - 1.2), (W2 - TW - 1.75, GAL_Y - 1.2)]
# ступени перед порогом ставит раскладка по рельефу (модель tav_step): сколько нужно, чтобы шаг ≤ 0.3 м
STEPS = dict(x=(DOOR['a'] + DOOR['b']) / 2, y0=-D2 - SILL, w=3.4, run=0.4, maxRise=0.3)


def front_ground_openings():
    wins = [dict(a=a, b=a + 1.1, za=1.15, zb=3.1, arch=True) for a in (-12.2, -9.4, -6.6, 1.2, 4.0, 6.8, 9.6, 12.0)]
    return [DOOR] + wins


def build_tavern(lod):
    k = Kit()
    cols = []
    det = lod == 0
    # ---------------- каменный первый этаж и цоколь ----------------
    fo = front_ground_openings()
    inner = 'stone_light' if det else None
    wall(k, 'x', -D2, -W2, W2, BASE, H1, TW, -1, 'stone_dark', inner, fo if lod < 2 else [])
    left_w = [dict(a=a, b=a + 1.1, za=1.15, zb=3.1, arch=True) for a in (-4.8, -0.6, 3.6)]
    wall(k, 'y', -W2, -D2, D2, BASE, H1, TW, -1, 'stone_dark', inner, left_w if lod < 2 else [])
    wall(k, 'x', D2, -W2, W2, BASE, H1, TW, 1, 'stone_dark', inner, [])
    wall(k, 'y', W2, -D2, D2, BASE, H1, TW, 1, 'stone_dark', inner, [])
    if lod < 2:
        for o in fo:
            arch_stones(k, 'x', -D2, o, -1, n=11 if o is DOOR else 9)
        for o in left_w:
            arch_stones(k, 'y', -W2, o, -1)
        for o in fo[1:]:
            glazing(k, 'x', -D2, o, 0.42, -1, lod=lod)
        for o in left_w:
            glazing(k, 'y', -W2, o, 0.42, -1, lod=lod)
        # угловые камни (рустовка) и цокольный пояс
        for (x_, y_) in ((-W2, -D2), (W2, -D2), (-W2, D2)):
            for j in range(6):
                z_ = BASE + 0.9 + j * 0.62
                if z_ > H1 - 0.3:
                    break
                lx = 0.55 if j % 2 else 0.35
                sx = 1 if x_ > 0 else -1
                sy = 1 if y_ > 0 else -1
                k.box('stone_light', min(x_, x_ - sx * lx), max(x_, x_ - sx * lx) + (0.04 if sx > 0 else 0) - (0.04 if sx < 0 else 0) * 0,
                      min(y_ + sy * 0.04, y_ - sy * 0.35), max(y_ + sy * 0.04, y_ - sy * 0.35), z_, z_ + 0.5)
        k.box('stone_light', -W2 - 0.08, W2 + 0.08, -D2 - 0.08, -D2 + 0.02, BASE, 0.05, skip=('+y', '-z'))
    # дверь: две створки, распахнуты внутрь
    if lod < 2:
        for sgn, hx in ((-1, DOOR['a'] + 0.05), (1, DOOR['b'] - 0.05)):
            leaf = 0.95
            hinge = Vector((hx, -D2 + TW - 0.08, 0.0))
            dirv = Vector(((1 if sgn < 0 else -1) * 0.17, 0.985, 0)).normalized()   # распахнута внутрь, к стене
            c_ = hinge + dirv * (leaf / 2)
            k.obox('planks', tuple(c_ + Vector((0, 0, 1.45))), (dirv, Vector((0, 0, 1)).cross(dirv), (0, 0, 1)), (leaf / 2, 0.05, 1.45))
            if det:
                for zz in (0.5, 1.5, 2.4):
                    k.obox('iron', tuple(c_ + Vector((0, 0, zz)) + Vector((0, 0, 1)).cross(dirv) * 0.06),
                           (dirv, Vector((0, 0, 1)).cross(dirv), (0, 0, 1)), (leaf / 2 * 0.9, 0.012, 0.05))
    # ---------------- пол, порог, ступени ----------------
    k.box('floor', -W2 + TW, W2 - TW, -D2 + TW, D2 - TW, -0.2, 0.0, skip=('-z', '-x', '+x', '-y', '+y'))
    # порог: каменная плита в проёме двери и перед ним (ступени ниже ставит раскладка по рельефу — tav_step)
    k.box('stone_light', DOOR['a'] - 0.5, DOOR['b'] + 0.5, -D2 - SILL, -D2 + TW, BASE, 0.0, skip=('-z',))
    cols.append(((DOOR['a'] + DOOR['b']) / 2, -D2 + (TW - SILL) / 2, DOOR['b'] - DOOR['a'] + 1.0, TW + SILL, -BASE, BASE, True, None))
    # ---------------- фахверк второго этажа (вынос по фасаду) ----------------
    fy = -D2 - JET
    wins2 = [dict(a=a, b=a + 1.15, za=5.55, zb=7.35) for a in (-8.4, -5.4, -2.4, 0.6, 3.6, 6.6, 9.6, 12.0)]
    timber_wall(k, 'x', fy, -W2 - 0.2, W2 + 0.2, H1, H2, -1, wins2 if lod < 2 else [], lod=lod, inner='plaster' if det else None)
    timber_wall(k, 'y', -W2 - 0.2, fy, D2, H1, H2, -1, [dict(a=a, b=a + 1.1, za=5.55, zb=7.35) for a in (-2.0, 2.0)] if lod < 2 else [],
                lod=lod, inner='plaster' if det else None)
    timber_wall(k, 'x', D2, -W2 - 0.2, W2 + 0.2, H1, H2, 1, [], lod=lod, braces=True, inner='plaster' if det else None)
    timber_wall(k, 'y', W2 + 0.2, fy, D2, H1, H2, 1, [dict(a=-1.5, b=-0.4, za=5.55, zb=7.35)] if lod < 2 else [], lod=lod,
                inner='plaster' if det else None)
    # балка выноса и кронштейны под ним
    k.box('beam', -W2 - 0.25, W2 + 0.25, fy - 0.05, -D2 + 0.05, H1 - 0.25, H1, skip=())
    if lod < 2:
        for i in range(15):
            x_ = -W2 + 0.4 + i * (2 * W2 - 0.8) / 14
            k.beam('beam', (x_, -D2, H1 - 1.2), (x_, fy + 0.05, H1 - 0.25), 0.22, 0.22, (1, 0, 0))
    # эркер слева на втором этаже
    if lod < 2:
        ex0, ex1, ey = -13.2, -10.1, fy - 0.9
        k.box('beam', ex0, ex1, ey, fy, H1 + 0.2, H1 + 0.45)
        for (a_, b_, n_) in (((ex0, ey), (ex1, ey), (0, -1, 0)), ((ex0, fy), (ex0, ey), (-1, 0, 0)), ((ex1, ey), (ex1, fy), (1, 0, 0))):
            A_, B_ = Vector((a_[0], a_[1], H1 + 0.45)), Vector((b_[0], b_[1], H1 + 0.45))
            k.poly('plaster', [tuple(A_), tuple(B_), tuple(B_ + Vector((0, 0, 0.9))), tuple(A_ + Vector((0, 0, 0.9)))], n_)
            k.poly('beam', [tuple(A_ + Vector((0, 0, 2.85))), tuple(B_ + Vector((0, 0, 2.85))), tuple(B_ + Vector((0, 0, 3.15))),
                            tuple(A_ + Vector((0, 0, 3.15)))], n_)
            gw = dict(a=0.0, b=(B_ - A_).length, za=H1 + 1.35, zb=H1 + 2.85)
            # стекло эркера — по всей ширине грани
            dirv = (B_ - A_).normalized()
            q = [A_ + Vector((0, 0, 0.9)), B_ + Vector((0, 0, 0.9)), B_ + Vector((0, 0, 2.85)), A_ + Vector((0, 0, 2.85))]
            k.poly('glow', [tuple(p) for p in q], n_)
            k.poly('glow', [tuple(p - Vector(n_) * 0.02) for p in q[::-1]], tuple(-v for v in n_))
            nmul = max(2, int((B_ - A_).length / 0.6))
            for j in range(nmul + 1):
                p_ = A_ + dirv * ((B_ - A_).length * j / nmul)
                k.beam('beam', tuple(p_ + Vector((0, 0, 0.9))), tuple(p_ + Vector((0, 0, 2.85))), 0.09, 0.09, n_)
            k.beam('beam', tuple(A_ + Vector((0, 0, 1.9)) + Vector(n_) * 0.02), tuple(B_ + Vector((0, 0, 1.9)) + Vector(n_) * 0.02),
                   0.06, 0.06, (0, 0, 1))
        # кровелька эркера
        roof_slab(k, (ex0 - 0.2, ey - 0.25, H1 + 3.15), (ex1 + 0.2, ey - 0.25, H1 + 3.15), (ex1 + 0.2, fy, H1 + 4.0),
                  (ex0 - 0.2, fy, H1 + 4.0))
        for i in range(4):
            x_ = ex0 + 0.15 + i * (ex1 - ex0 - 0.3) / 3
            k.beam('beam', (x_, fy, H1 - 0.3), (x_, ey + 0.1, H1 + 0.2), 0.2, 0.2, (1, 0, 0))
    # ---------------- кровля ----------------
    ov = 0.7
    k_e = fy - ov
    ry_ = (fy + D2) / 2           # конёк — над серединой глубины (там вершины фронтонов)
    roof_slab(k, (-W2 - 0.9, k_e, H2 - 0.35), (W2 + 0.9, k_e, H2 - 0.35), (W2 + 0.9, ry_, RIDGE), (-W2 - 0.9, ry_, RIDGE))
    roof_slab(k, (W2 + 0.9, D2 + ov, H2 - 0.35), (-W2 - 0.9, D2 + ov, H2 - 0.35), (-W2 - 0.9, ry_, RIDGE), (W2 + 0.9, ry_, RIDGE))
    k.beam('beam', (-W2 - 0.9, ry_, RIDGE + 0.05), (W2 + 0.9, ry_, RIDGE + 0.05), 0.24, 0.2)
    # фронтоны торцов
    gable(k, 'y', -W2 - 0.2, fy, D2, H2, RIDGE - 0.2, -1, window=(-0.9, 0.9, 9.6, 11.2) if lod < 2 else None, lod=lod)
    gable(k, 'y', W2 + 0.2, fy, D2, H2, RIDGE - 0.2, 1, window=None, lod=lod)
    # два фронтона-слуховых окна на фасаде
    if lod < 2:
        for (gx, gw, gz) in ((-3.2, 5.0, 12.4), (4.6, 4.2, 11.9), (10.6, 3.6, 11.4)):
            s0_, s1_ = gx - gw / 2, gx + gw / 2
            gable(k, 'x', fy, s0_, s1_, H2, gz, -1, window=(gx - 0.6, gx + 0.6, H2 + 0.6, H2 + 2.1), lod=lod)
            k.box('plaster', s0_, s1_, fy, fy + 0.25, H2 - 0.1, H2, skip=('-z',))
            # скаты фронтона (конёк по Y), заходят в основную кровлю
            depth = 4.2
            roof_slab(k, (s0_ - 0.4, fy - 0.5, H2 - 0.25), (s0_ - 0.4, fy + depth, H2 - 0.25), (gx, fy + depth, gz + 0.25),
                      (gx, fy - 0.5, gz + 0.25))
            roof_slab(k, (s1_ + 0.4, fy + depth, H2 - 0.25), (s1_ + 0.4, fy - 0.5, H2 - 0.25), (gx, fy - 0.5, gz + 0.25),
                      (gx, fy + depth, gz + 0.25))
        # медные заплаты на кровле
        for (x_, y_, w_, h_) in ((-7.6, 2.4, 1.6, 1.2), (6.8, -2.6, 1.3, 1.5), (1.4, 3.6, 1.1, 0.9)):
            yy0, yy1 = y_ - h_ / 2, y_ + h_ / 2
            zf = lambda yv: (H2 - 0.35 + (RIDGE - H2 + 0.35) * ((yv - k_e) / (ry_ - k_e) if yv < ry_ else (D2 + ov - yv) / (D2 + ov - ry_))
                             + 0.03)
            k.poly('copper', [(x_ - w_ / 2, yy0, zf(yy0)), (x_ + w_ / 2, yy0, zf(yy0)), (x_ + w_ / 2, yy1, zf(yy1)), (x_ - w_ / 2, yy1, zf(yy1))],
                   (0, -1 if y_ < 0 else 1, 1))
    # ---------------- дымоход камина и медные трубы ----------------
    k.box('stone_light', -1.4, 1.4, D2 - 1.4, D2 + 0.3, H2 - 0.5, 17.4, skip=('-z',))
    k.box('stone_light', -1.6, 1.6, D2 - 1.6, D2 + 0.5, 17.4, 17.7)
    lathe_k(k, 'copper', [(0.32, 17.7), (0.3, 18.6), (0.45, 18.9), (0.5, 19.1)], 12, M=T(0, D2 - 0.55, 0), cap_top=False)
    k.box('stone_light', 6.0, 7.4, 1.5, 2.6, 11.0, 15.8, skip=('-z',))
    k.box('stone_light', 5.85, 7.55, 1.35, 2.75, 15.8, 16.05)
    for (x_, y_, h_, r_) in ((2.6, -1.8, 17.2, 0.22), (3.3, -1.5, 16.6, 0.18), (2.9, -0.9, 18.0, 0.2)):
        lathe_k(k, 'copper', [(r_, 12.0), (r_, h_ - 0.4), (r_ * 1.7, h_), (r_ * 1.8, h_ + 0.12)], 12, M=T(x_, y_, 0), cap_top=False)
        if det:
            for zb_ in (13.5, h_ - 1.2):
                lathe_k(k, 'brass', [(r_ + 0.03, zb_), (r_ + 0.03, zb_ + 0.1)], 12, M=T(x_, y_, 0), cap_top=False)
    if det:
        tube_k(k, 'copper', [(2.6, -1.8, 13.0), (2.6, -2.6, 13.0), (1.0, -3.4, 12.0)], 0.12)
    # ---------------- пристройка-башня справа, балкон, кран ----------------
    ax0, ax1, ay0, ay1, atop = W2, W2 + 4.4, -4.6, 4.2, 8.0
    wall(k, 'x', ay0, ax0, ax1, BASE, atop, 0.5, -1, 'stone_dark', None, [dict(a=ax0 + 1.6, b=ax0 + 2.6, za=4.4, zb=6.2, arch=True)]
         if lod < 2 else [])
    wall(k, 'y', ax1, ay0, ay1, BASE, atop, 0.5, 1, 'stone_dark', None, [])
    wall(k, 'x', ay1, ax0, ax1, BASE, atop, 0.5, 1, 'stone_dark', None, [])
    if lod < 2:
        o_ = dict(a=ax0 + 1.6, b=ax0 + 2.6, za=4.4, zb=6.2, arch=True)
        arch_stones(k, 'x', ay0, o_, -1, n=7)
        glazing(k, 'x', ay0, o_, 0.3, -1, lod=lod)
    k.box('wood', ax0 - 0.3, ax1 + 0.4, ay0 - 0.4, ay1 + 0.3, atop, atop + 0.22)
    if lod < 2:
        for i in range(int((ax1 - ax0 + 0.7) / 0.32) + 1):
            x_ = ax0 - 0.25 + i * 0.32
            k.box('wood', x_ - 0.03, x_ + 0.03, ay0 - 0.37, ay0 - 0.31, atop + 0.22, atop + 1.1)
        k.box('wood', ax0 - 0.3, ax1 + 0.4, ay0 - 0.4, ay0 - 0.28, atop + 1.1, atop + 1.2)
        for i in range(int((ay1 - ay0 + 0.7) / 0.32) + 1):
            y_ = ay0 - 0.35 + i * 0.32
            k.box('wood', ax1 + 0.31, ax1 + 0.37, y_ - 0.03, y_ + 0.03, atop + 0.22, atop + 1.1)
        k.box('wood', ax1 + 0.28, ax1 + 0.4, ay0 - 0.4, ay1 + 0.3, atop + 1.1, atop + 1.2)
        # кран: стойка, стрела, раскос, канат, крюк
        k.beam('beam', (ax1 - 0.3, ay0 + 0.3, atop), (ax1 - 0.3, ay0 + 0.3, atop + 3.2), 0.24)
        k.beam('beam', (ax1 - 0.3, ay0 + 0.3, atop + 3.0), (ax1 + 2.4, ay0 - 0.6, atop + 3.0), 0.2)
        k.beam('beam', (ax1 - 0.3, ay0 + 0.3, atop + 1.0), (ax1 + 1.6, ay0 - 0.33, atop + 2.95), 0.14)
        k.beam('pal', (ax1 + 2.3, ay0 - 0.57, atop + 2.95), (ax1 + 2.3, ay0 - 0.57, atop - 1.0), 0.025, pal='rope')
        k.add('iron', gear_flat, 0.22, 0.19, 0.06, 10, 0.05, 'pal_dark_steel',
              M=T(ax1 + 2.3, ay0 - 0.6, atop + 3.0) @ R('X', math.pi / 2))
        tube_k(k, 'iron', [(ax1 + 2.3, ay0 - 0.57, atop - 1.0), (ax1 + 2.3, ay0 - 0.57, atop - 1.25),
                           (ax1 + 2.15, ay0 - 0.57, atop - 1.38)], 0.04, 6)
    # водяное колесо — отдельная модель; здесь его ось, подшипник и канал с водой под ним
    wx = WHEEL[0]
    # канал: дно, стенки у пристройки и снаружи, торцы; вода — шейдер воды фонтанов (UV 0..1)
    k.box('stone_dark', ax1, ax1 + 2.0, -4.2, 4.2, BASE, -1.0, skip=('-z',))
    k.box('stone_dark', ax1, ax1 + 0.25, -4.2, 4.2, -1.0, -0.1, skip=('-z',))
    k.box('stone_dark', ax1 + 1.75, ax1 + 2.0, -4.2, 4.2, -1.0, -0.1, skip=('-z',))
    for y0_, y1_ in ((-4.2, -3.95), (3.95, 4.2)):
        k.box('stone_dark', ax1 + 0.25, ax1 + 1.75, y0_, y1_, -1.0, -0.1, skip=('-z',))
    if lod < 2:
        k.poly('water', [(ax1 + 0.25, -3.95, -0.32), (ax1 + 1.75, -3.95, -0.32), (ax1 + 1.75, 3.95, -0.32), (ax1 + 0.25, 3.95, -0.32)],
               (0, 0, 1), uvs=[(0, 0), (1, 0), (1, 1), (0, 1)])
        # выносная опора с подшипником и втулка в стене
        k.box('stone_dark', ax1 + 1.75, ax1 + 2.35, -0.55, 0.55, -1.0, WHEEL[2] - 0.25)
        k.box('iron', ax1 + 1.7, ax1 + 2.4, -0.4, 0.4, WHEEL[2] - 0.25, WHEEL[2] - 0.05)
        lathe_k(k, 'iron', [(0.32, 0.0), (0.32, 0.3)], 12, M=T(ax1, 0, WHEEL[2]) @ R('Y', math.pi / 2))
    if det:
        fx('splash', (wx, -0.4, -0.3), 1.6)
        fx('splash', (wx, 0.6, -0.3), 1.3)
    # ---------------- стимпанк на фасаде: трубы, манометры, шестерни, ремень ----------------
    if lod < 2:
        fz_ = -D2 - 0.12
        tube_k(k, 'copper', [(-9.0, fz_, 4.35), (2.4, fz_, 4.35), (2.6, fz_, 4.2), (2.6, fz_, 0.4)], 0.11, 10)
        tube_k(k, 'copper', [(5.0, fy - 0.15, H2 - 0.3), (5.0, fy - 0.15, 5.4), (5.2, fy - 0.15, 5.0), (5.6, -D2 - 0.15, 4.5),
                             (5.6, -D2 - 0.15, 2.8), (5.3, -D2 - 0.15, 2.5)], 0.09, 10)
        tube_k(k, 'copper', [(W2 - 1.1, -D2 - 0.12, 0.2), (W2 - 1.1, -D2 - 0.12, 3.9), (W2 - 0.6, -D2 - 0.12, 4.2),
                             (W2 + 0.05, -D2 + 0.6, 4.2)], 0.1, 10)
        for (x_, z_) in ((-4.3, 3.65), (2.6, 2.9), (5.6, 3.6)):
            gauge(k, (x_, -D2 - 0.25, z_), (0, -1, 0), 0.24 if x_ != 2.6 else 0.3)
        for z_ in (1.0, 2.0, 3.0):
            lathe_k(k, 'brass', [(0.13, 0.0), (0.13, 0.08)], 10, M=T(2.6, fz_, z_), cap_top=False)
        # шестерни и ремень на фасаде пристройки (как на референсе)
        gy = ay0 - 0.18
        for (x_, z_, r_) in ((ax0 + 1.0, 5.9, 1.05), (ax0 + 2.7, 6.9, 0.7), (ax0 + 3.3, 5.3, 0.55)):
            gear(k, 'iron', (x_, gy, z_), (0, -1, 0), r_, teeth=int(r_ * 14))
        for (x_, z_) in ((ax0 + 1.0, 5.9), (ax0 + 2.7, 6.9)):
            pass
        k.beam('pal', (ax0 + 1.0, gy - 0.1, 5.15), (ax0 + 2.0, gy - 0.1, 1.4), 0.09, 0.03, (0, -1, 0), pal='black')
        k.beam('pal', (ax0 + 1.85, gy - 0.1, 6.5), (ax0 + 2.6, gy - 0.1, 1.3), 0.09, 0.03, (0, -1, 0), pal='black')
        lathe_k(k, 'iron', [(0.35, 0.0), (0.35, 0.4)], 12, M=T(ax0 + 2.3, gy - 0.2, 1.35) @ R('X', math.pi / 2))
        # фонари у двери
        for x_ in (DOOR['a'] - 0.55, DOOR['b'] + 0.55):
            k.beam('iron', (x_, -D2, 2.9), (x_, -D2 - 0.45, 2.9), 0.05)
            k.box('iron', x_ - 0.16, x_ + 0.16, -D2 - 0.62, -D2 - 0.3, 2.55, 2.6)
            k.box('glow', x_ - 0.13, x_ + 0.13, -D2 - 0.59, -D2 - 0.33, 2.6, 2.95)
            lathe_k(k, 'iron', [(0.2, 2.95), (0.05, 3.2)], 8, M=T(x_, -D2 - 0.46, 0), cap_top=False)
            if det:
                fx('glow', (x_, -D2 - 0.46, 2.6), 1.6)
        # кованый кронштейн и вывеска «кружка в шестерне» на левом углу
        bx_, by_, bz_ = -W2 - 0.2, -D2 - 0.3, 6.4
        k.beam('iron', (bx_, by_, bz_), (bx_ - 2.6, by_, bz_), 0.07)
        k.beam('iron', (bx_, by_, bz_ - 1.5), (bx_ - 1.7, by_, bz_ - 0.05), 0.05)
        if det:
            tube_k(k, 'iron', [(bx_ - 0.3, by_, bz_ - 0.2), (bx_ - 0.7, by_, bz_ - 0.65), (bx_ - 1.1, by_, bz_ - 0.45),
                               (bx_ - 1.0, by_, bz_ - 0.15), (bx_ - 0.75, by_, bz_ - 0.3)], 0.025, 6)
            tube_k(k, 'iron', [(bx_ - 1.3, by_, bz_ - 0.05), (bx_ - 1.6, by_, bz_ - 0.35), (bx_ - 1.95, by_, bz_ - 0.2),
                               (bx_ - 1.85, by_, bz_ - 0.02)], 0.022, 6)
        sx_ = bx_ - 2.1
        for dx in (-0.55, 0.55):
            k.beam('iron', (sx_ + dx, by_, bz_), (sx_ + dx, by_, bz_ - 0.35), 0.03)
        k.box('wood', sx_ - 0.75, sx_ + 0.75, by_ - 0.06, by_ + 0.06, bz_ - 1.85, bz_ - 0.35)
        k.box('iron', sx_ - 0.82, sx_ + 0.82, by_ - 0.08, by_ + 0.08, bz_ - 0.42, bz_ - 0.35)
        for side in (-1, 1):
            yy = by_ + side * 0.075
            gear(k, 'brass', (sx_, yy, bz_ - 1.1), (0, side, 0), 0.58, teeth=12, thick=0.03)
            # кружка: корпус и ручка, пена
            M_ = T(sx_ - 0.05, yy + side * 0.08, bz_ - 1.34) @ (R('X', -math.pi / 2) if side < 0 else R('X', math.pi / 2))
            k.box('pal', sx_ - 0.24, sx_ + 0.14, yy + side * 0.02 - 0.012, yy + side * 0.02 + 0.012, bz_ - 1.38, bz_ - 0.86, pal='beer')
            k.box('pal', sx_ - 0.27, sx_ + 0.17, yy + side * 0.035 - 0.012, yy + side * 0.035 + 0.012, bz_ - 0.9, bz_ - 0.78, pal='cream')
            k.box('brass', sx_ + 0.14, sx_ + 0.27, yy + side * 0.02 - 0.012, yy + side * 0.02 + 0.012, bz_ - 1.27, bz_ - 0.97)
    # ---------------- ИНТЕРЬЕР ----------------
    if det:
        build_interior(k, cols)
    # ---------------- огонь, дым, пар ----------------
    if det:
        # пламя камина: три спрайта отснятой в Blender симуляции огня (fire-fx.js), разные фазы и размеры
        fy_ = D2 - TW - 1.0 + 0.36
        fx('fire', (0.0, fy_, 0.08), 1.9)
        fx('fire', (-0.42, fy_ + 0.06, 0.08), 1.3)
        fx('fire', (0.45, fy_ - 0.03, 0.08), 1.4)
        fx('glow', (0.0, D2 - TW - 1.45, 0.75), 2.6)
        fx('smoke', (0.0, D2 - 0.55, 19.2), 4.0)
        fx('steam', (2.9, -0.9, 18.2), 2.4)
        fx('steam', (2.6, -1.8, 17.35), 2.0)
        fx('smoke', (6.7, 2.05, 16.1), 3.2)
    # ---------------- коллизии: стены с проёмом двери, пол — проходимый ----------------
    if lod == 0:
        t2 = TW
        da, db = DOOR['a'], DOOR['b']
        cols += [
            ((-W2 + da) / 2, -D2 + t2 / 2, (da + W2), t2, 9.0, BASE, False, None),
            ((db + W2) / 2, -D2 + t2 / 2, (W2 - db), t2, 9.0, BASE, False, None),
            (0.0, D2 - t2 / 2, 2 * W2, t2, 9.0, BASE, False, None),
            (-W2 + t2 / 2, 0.0, t2, 2 * D2, 9.0, BASE, False, None),
            (W2 - t2 / 2, 0.0, t2, 2 * D2, 9.0, BASE, False, None),
            ((ax0 + ax1) / 2 + 0.2, (ay0 + ay1) / 2, ax1 - ax0 + 1.0, ay1 - ay0, 9.5, BASE, False, None),
            (0.0, 0.0, 2 * (W2 - t2), 2 * (D2 - t2), -BASE, BASE, True, None),              # пол зала
            (0.0, D2 - t2 - 0.5, 3.8, 1.0, 9.0, 0.0, False, None),                       # камин
            (ax1 + 1.0, 0.0, 2.0, 8.4, 7.0, BASE, False, None),                            # колесо и канал
        ]
    return k.parts(), cols


def build_interior(k, cols):
    iy0, iy1, ix = -D2 + TW, D2 - TW, W2 - TW
    # внутренние стены второго света — штукатурка с брусьями (их ставит timber_wall), потолок и стропила
    k.box('planks', -ix, ix, iy0, iy1, H2 - 0.05, H2, skip=('+z', '-x', '+x', '-y', '+y'))
    for i in range(9):
        x_ = -ix + 0.4 + i * (2 * ix - 0.8) / 8
        k.box('beam', x_ - 0.2, x_ + 0.2, iy0, iy1, H2 - 0.55, H2 - 0.05)
        # стойки по стенам и подкосы-арки к балке (как на референсе)
        for sy, yw in ((-1, iy0), (1, iy1)):
            if abs(x_) < 1.7 and sy > 0:
                continue
            k.box('beam', x_ - 0.18, x_ + 0.18, min(yw, yw - sy * 0.3), max(yw, yw - sy * 0.3), H1 - 0.2, H2 - 0.55)
            pts = []
            for j in range(6):
                t_ = j / 5
                ang = math.pi / 2 * t_
                pts.append((x_, yw - sy * (0.3 + 1.6 * (1 - math.cos(ang))), H2 - 0.55 - 1.6 * (1 - math.sin(ang))))
            for j in range(5):
                k.beam('beam', pts[j], pts[j + 1], 0.16, 0.16, (1, 0, 0))
    for y_ in (-2.9, 2.9):
        k.box('beam', -ix, ix, y_ - 0.15, y_ + 0.15, H2 - 0.85, H2 - 0.55)
    # пояс между камнем и штукатуркой внутри
    for (x0, x1, y0, y1) in ((-ix, ix, iy0, iy0 + 0.12), (-ix, ix, iy1 - 0.12, iy1), (-ix, -ix + 0.12, iy0, iy1), (ix - 0.12, ix, iy0, iy1)):
        k.box('beam', x0, x1, y0, y1, H1 - 0.25, H1)
    # ---- галерея вдоль задней стены ----
    gz = GAL_Z
    for (x0, x1) in ((-ix, -1.9), (1.9, ix)):
        k.box('wood', x0, x1, GAL_Y, iy1, gz - 0.22, gz, skip=())
        for x_ in (x0 + 0.25, (x0 + x1) / 2, x1 - 0.25):
            k.box('beam', x_ - 0.14, x_ + 0.14, GAL_Y + 0.05, GAL_Y + 0.33, 0.0, gz - 0.22)
        # перила: балясины и поручень
        n = int((x1 - x0) / 0.24)
        for i in range(n + 1):
            x_ = x0 + 0.12 + i * (x1 - x0 - 0.24) / n
            k.box('wood', x_ - 0.035, x_ + 0.035, GAL_Y + 0.05, GAL_Y + 0.12, gz, gz + 0.95)
        k.box('wood', x0, x1, GAL_Y + 0.02, GAL_Y + 0.16, gz + 0.95, gz + 1.05)
        k.box('beam', x0, x1, GAL_Y, GAL_Y + 0.2, gz - 0.42, gz - 0.22)
        # двери комнат на галерее
        for x_ in ((x0 + x1) / 2 - 1.5, (x0 + x1) / 2 + 1.6):
            k.box('planks', x_ - 0.5, x_ + 0.5, iy1 - 0.06, iy1, gz, gz + 2.1)
            k.box('beam', x_ - 0.6, x_ + 0.6, iy1 - 0.1, iy1 - 0.04, gz + 2.1, gz + 2.25)
    # ---- камин: светлый камень, топка с сажей, полка, решётка, поленья ----
    cx0, cx1, cy0 = -1.9, 1.9, iy1 - 1.0
    k.box('stone_light', cx0, cx1, cy0, iy1, 0.0, 1.85, skip=('+y', '-z', '-y'))   # перед — три куска вокруг топки
    k.box('stone_light', cx0 + 0.2, cx1 - 0.2, cy0 + 0.15, iy1, 1.85, H2 - 0.5, skip=('+y',))
    # топка (вырез: внутренние грани — сажа)
    fx0, fx1, fz1 = -0.95, 0.95, 1.45
    # стенки топки смотрят внутрь (их видно из зала сквозь проём): закопчённая задняя стенка, бока, свод, под
    fb0, fb1, fz0 = cy0 - 0.001, cy0 + 0.75, 0.12
    for q, n_ in (([(fx0, fb1, fz0), (fx1, fb1, fz0), (fx1, fb1, fz1), (fx0, fb1, fz1)], (0, -1, 0)),
                  ([(fx0, fb0, fz0), (fx0, fb1, fz0), (fx0, fb1, fz1), (fx0, fb0, fz1)], (1, 0, 0)),
                  ([(fx1, fb1, fz0), (fx1, fb0, fz0), (fx1, fb0, fz1), (fx1, fb1, fz1)], (-1, 0, 0)),
                  ([(fx0, fb0, fz1), (fx1, fb0, fz1), (fx1, fb1, fz1), (fx0, fb1, fz1)], (0, 0, -1)),
                  ([(fx0, fb0, fz0), (fx1, fb0, fz0), (fx1, fb1, fz0), (fx0, fb1, fz0)], (0, 0, 1))):
        k.poly('pal', q, n_, pal='soot')
    k.poly('stone_light', [(cx0, cy0 - 0.002, 0.0), (fx0, cy0 - 0.002, 0.0), (fx0, cy0 - 0.002, 1.85), (cx0, cy0 - 0.002, 1.85)], (0, -1, 0))
    k.poly('stone_light', [(fx1, cy0 - 0.002, 0.0), (cx1, cy0 - 0.002, 0.0), (cx1, cy0 - 0.002, 1.85), (fx1, cy0 - 0.002, 1.85)], (0, -1, 0))
    k.poly('stone_light', [(fx0, cy0 - 0.002, fz1), (fx1, cy0 - 0.002, fz1), (fx1, cy0 - 0.002, 1.85), (fx0, cy0 - 0.002, 1.85)], (0, -1, 0))
    k.box('stone_light', -2.3, 2.3, cy0 - 0.55, cy0, 0.0, 0.1, skip=('-z',))
    k.box('beam', cx0 - 0.15, cx1 + 0.15, cy0 - 0.25, cy0 + 0.05, 1.85, 2.08)
    for i in range(5):
        x_ = fx0 + 0.18 + i * (fx1 - fx0 - 0.36) / 4
        k.box('iron', x_ - 0.02, x_ + 0.02, cy0 + 0.08, cy0 + 0.12, 0.12, 0.6)
    for (a_, b_) in (((-0.6, cy0 + 0.35, 0.22), (0.55, cy0 + 0.45, 0.25)), ((-0.45, cy0 + 0.25, 0.4), (0.6, cy0 + 0.38, 0.32)),
                     ((-0.2, cy0 + 0.5, 0.48), (0.4, cy0 + 0.3, 0.45))):
        k.add('wood', limb, a_, b_, 0.09, 0.08, 7, M=None)
    # зола и угли под поленьями (свечение даёт спрайт огня, сама зола — тёмная)
    lathe_k(k, 'pal', [(0.55, 0.12), (0.0, 0.15)], 10, M=T(0, cy0 + 0.4, 0), pal='soot', cap_top=False)
    gear(k, 'brass', (0.0, cy0 + 0.13, 3.1), (0, -1, 0), 0.75, teeth=16)
    # кружки и подсвечники на каминной полке
    for x_ in (-1.5, -0.9, 1.1, 1.6):
        lathe_k(k, 'pal', [(0.07, 2.08), (0.07, 2.24), (0.0, 2.24)], 8, M=T(x_, cy0 - 0.1, 0), pal='pewter')
    # ---- настенные фонари ----
    for (x_, y_, nx, ny) in ((-ix, -2.2, 1, 0), (-ix, 1.6, 1, 0), (-8.0, iy0, 0, 1), (-4.2, iy0, 0, 1), (3.2, iy0, 0, 1),
                             (8.7, iy0, 0, 1)):
        px, py = x_ + nx * 0.35, y_ + ny * 0.35
        k.beam('iron', (x_, y_, 2.75), (px, py, 2.75), 0.04)
        k.box('iron', px - 0.13, px + 0.13, py - 0.13, py + 0.13, 2.5, 2.54)
        k.box('glow', px - 0.1, px + 0.1, py - 0.1, py + 0.1, 2.54, 2.86)
        lathe_k(k, 'iron', [(0.16, 2.86), (0.03, 3.06)], 8, M=T(px, py, 0), cap_top=False)
        fx('candle', (px, py, 2.6), 0.32)
        fx('glow', (px, py, 2.2), 2.4)


# ============================================================
#  МЕБЕЛЬ И БАР (отдельные модели — инстансинг)
# ============================================================
def build_bar(lod):
    """Барная стойка вдоль правой стены и пивоварня за ней (медные котлы, манометры, колбы, краны)."""
    k = Kit()
    det = lod == 0
    L = 7.2            # длина стойки по Y (локальный Y модели)
    x_front = 0.0      # передняя грань стойки (к залу смотрит −X)
    # стойка: корпус из досок, столешница с выносом, латунная подножка
    k.box('planks', x_front, x_front + 0.7, -L / 2, L / 2, 0.0, 1.02, skip=('-z',))
    k.box('wood', x_front - 0.12, x_front + 0.85, -L / 2 - 0.1, L / 2 + 0.1, 1.02, 1.12)
    k.box('beam', x_front - 0.04, x_front + 0.02, -L / 2, L / 2, 0.0, 0.16)
    for j in range(int(L / 1.2) + 1):
        y_ = -L / 2 + 0.1 + j * (L - 0.2) / int(L / 1.2)
        k.box('beam', x_front - 0.05, x_front + 0.02, y_ - 0.07, y_ + 0.07, 0.16, 1.02)
    lathe_k(k, 'brass', [(0.035, 0.0), (0.035, L)], 8, M=T(x_front - 0.25, -L / 2, 0.22) @ R('X', -math.pi / 2), cap_top=True,
            cap_bot=True)
    for y_ in (-L / 2 + 0.3, 0.0, L / 2 - 0.3):
        k.beam('brass', (x_front - 0.25, y_, 0.22), (x_front, y_, 0.32), 0.03)
    # краны на стойке: медные стояки с латунными рукоятками
    for j in range(5):
        y_ = -1.6 + j * 0.8
        tube_k(k, 'copper', [(x_front + 0.65, y_, 1.12), (x_front + 0.65, y_, 1.55), (x_front + 0.45, y_, 1.62),
                             (x_front + 0.35, y_, 1.5)], 0.045, 8)
        k.beam('brass', (x_front + 0.45, y_, 1.62), (x_front + 0.45, y_, 1.9), 0.035)
        if det:
            lathe_k(k, 'pal', [(0.06, 1.12), (0.065, 1.3), (0.0, 1.3)], 8, M=T(x_front + 0.2, y_ + 0.25, 0), pal='pewter')
    # пивоварня у стены (стена — локальный x ≈ 3.3)
    wx = 3.2
    for y_ in (-2.3, 2.3):
        M_ = T(wx - 0.95, y_, 0.0)
        lathe_k(k, 'copper', [(0.0, 0.25), (0.8, 0.35), (0.92, 0.6), (0.92, 2.9), (0.78, 3.25), (0.42, 3.45), (0.2, 3.6)], 18 if det else 10, M=M_)
        for z_ in (0.75, 1.6, 2.45):
            lathe_k(k, 'brass', [(0.94, z_), (0.94, z_ + 0.09)], 18 if det else 10, M=M_, cap_top=False)
        for a_ in (0.6, 2.2, 3.8, 5.4):
            k.beam('iron', (wx - 0.95 + 0.82 * math.cos(a_), y_ + 0.82 * math.sin(a_), 0.0),
                   (wx - 0.95 + 0.86 * math.cos(a_), y_ + 0.86 * math.sin(a_), 0.4), 0.08)
        gauge(k, (wx - 0.95 - 0.93, y_, 2.2), (-1, 0, 0), 0.26)
        if det:
            gauge(k, (wx - 0.95 - 0.88, y_ + (0.45 if y_ < 0 else -0.45), 1.3), (-0.9, 0.45 if y_ < 0 else -0.45, 0), 0.17)
    # центральная панель: три стеклянные колбы с пивом и пеной, латунные кольца, манометры
    for j, y_ in enumerate((-0.55, 0.0, 0.55)):
        M_ = T(wx - 0.6, y_, 0.0)
        level = (1.6, 2.3, 1.9)[j]
        lathe_k(k, 'pal', [(0.2, 1.2), (0.2, level)], 12, M=M_, pal='beer', cap_top=True)
        lathe_k(k, 'pal', [(0.2, level), (0.2, level + 0.12)], 12, M=M_, pal='cream', cap_top=True)
        lathe_k(k, 'pal', [(0.215, level + 0.12), (0.215, 2.9)], 12, M=M_, pal='glass', cap_top=False)
        for z_ in (1.12, 2.92):
            lathe_k(k, 'brass', [(0.26, z_), (0.26, z_ + 0.12)], 12, M=M_)
    for j, y_ in enumerate((-0.9, -0.3, 0.3, 0.9)):
        gauge(k, (wx - 0.5, y_, 0.85), (-1, 0, 0), 0.13)
    # трубопровод над котлами и к кранам
    tube_k(k, 'copper', [(wx - 0.95, -2.3, 3.6), (wx - 0.95, -2.3, 4.0), (wx - 0.6, -1.4, 4.1), (wx - 0.6, 1.4, 4.1),
                         (wx - 0.95, 2.3, 4.0), (wx - 0.95, 2.3, 3.6)], 0.12, 10)
    tube_k(k, 'copper', [(wx - 0.6, 0.0, 4.1), (wx - 0.6, 0.0, 2.92)], 0.1, 10)
    tube_k(k, 'copper', [(wx - 1.8, -2.3, 1.2), (wx - 2.2, -1.7, 1.2), (x_front + 0.75, -1.6, 1.0), (x_front + 0.75, 1.6, 1.0),
                         (wx - 2.2, 1.7, 1.2), (wx - 1.8, 2.3, 1.2)], 0.06, 8)
    tube_k(k, 'copper', [(wx - 0.3, -3.2, 0.2), (wx - 0.3, -3.2, 4.6), (wx - 0.6, -2.6, 5.0), (wx - 0.3, 3.2, 5.0)], 0.09, 8)
    # шестерни на стене над пивоварней
    for (y_, z_, r_) in ((-1.4, 5.4, 1.05), (0.4, 6.1, 0.75), (1.75, 5.2, 0.6), (-3.0, 6.4, 0.5)):
        gear(k, 'iron', (wx - 0.05, y_, z_), (-1, 0, 0), r_, teeth=int(r_ * 15))
    # полки с кружками и бутылями
    for z_ in (1.55, 2.25):
        k.box('wood', wx - 0.35, wx, -3.4, -2.95, z_, z_ + 0.05)
        k.box('wood', wx - 0.35, wx, 2.95, 3.4, z_, z_ + 0.05)
        if det:
            for y_ in (-3.3, -3.1, 3.05, 3.25):
                lathe_k(k, 'pal', [(0.06, z_ + 0.05), (0.06, z_ + 0.22), (0.0, z_ + 0.22)], 8, M=T(wx - 0.18, y_, 0), pal='pewter')
    if det:
        fx('steam', (wx - 0.6, -1.4, 4.25), 1.1)
        fx('steam', (wx - 0.95, 2.3, 3.75), 1.0)
        fx('glow', (wx - 0.6, 0.0, 2.0), 2.2)
    cols = [(x_front + 0.35, 0.0, 0.95, L + 0.2, 1.12, 0.0, False, None),
            (wx - 0.95, -2.3, 1.9, 1.9, 3.6, 0.0, False, 'cylinder'), (wx - 0.95, 2.3, 1.9, 1.9, 3.6, 0.0, False, 'cylinder')]
    return k.parts(), cols


def build_spiral(lod):
    """Винтовая лестница на галерею: кованая стойка, 16 ступеней, винтовой поручень."""
    k = Kit()
    n = 16
    h = GAL_Z
    r = 1.2
    lathe_k(k, 'iron', [(0.09, 0.0), (0.09, h + 1.1)], 10)
    for i in range(n):
        a0 = 2 * math.pi * 0.85 * i / n
        a1 = a0 + 2 * math.pi * 0.85 / n * 1.05
        z_ = h * (i + 1) / n
        pts = [(0.08 * math.cos(a0), 0.08 * math.sin(a0)), (r * math.cos(a0), r * math.sin(a0)),
               (r * math.cos(a1), r * math.sin(a1)), (0.08 * math.cos(a1), 0.08 * math.sin(a1))]
        top = [(x, y, z_) for x, y in pts]
        bot = [(x, y, z_ - 0.07) for x, y in pts]
        k.poly('wood', top, (0, 0, 1))
        k.poly('wood', bot[::-1], (0, 0, -1))
        for j in range(4):
            a, b = j, (j + 1) % 4
            k.poly('wood', [bot[a], bot[b], top[b], top[a]])
        if lod == 0 and i % 2 == 0:
            am = (a0 + a1) / 2
            k.box('iron', r * math.cos(am) - 0.02, r * math.cos(am) + 0.02, r * math.sin(am) - 0.02, r * math.sin(am) + 0.02,
                  z_, z_ + 0.95)
    rail = [((r - 0.02) * math.cos(2 * math.pi * 0.85 * t / 24), (r - 0.02) * math.sin(2 * math.pi * 0.85 * t / 24),
             h * t / 24 + 0.95) for t in range(1, 25)]
    tube_k(k, 'iron', rail, 0.03, 6)
    k.add('brass', sphere, (0, 0, h + 1.15), 0.1, 8, 5, 'pal_gold')
    return k.parts(), [(0.0, 0.0, 2.5, 2.5, h + 0.2, 0.0, False, 'cylinder')]


def build_step(lod):
    """Ступень крыльца: каменный блок, верх — в 0, уходит в землю; раскладка ставит столько, сколько велит рельеф."""
    k = Kit()
    w, d = STEPS['w'], STEPS['run']
    k.box('stone_light', -w / 2, w / 2, -d / 2, d / 2, -1.4, 0.0, skip=('-z',))
    if lod == 0:
        k.box('stone_dark', -w / 2 - 0.02, w / 2 + 0.02, -d / 2 - 0.02, -d / 2 + 0.05, -0.08, 0.0, skip=('-z', '+y'))
    return k.parts(), [(0.0, 0.0, w, d, 1.4, -1.4, True, None)]


def build_table(lod):
    """Длинный стол на козлах; на столе кружки, кувшин, хлеб, тарелки."""
    k = Kit()
    k.box('wood', -1.35, 1.35, -0.48, 0.48, 0.74, 0.82)
    for sx in (-1, 1):
        x_ = sx * 1.0
        k.beam('beam', (x_, -0.4, 0.0), (x_, 0.0, 0.74), 0.1)
        k.beam('beam', (x_, 0.4, 0.0), (x_, 0.0, 0.74), 0.1)
    k.box('beam', -1.0, 1.0, -0.04, 0.04, 0.3, 0.38)
    if lod == 0:
        for (x_, y_) in ((-0.9, -0.22), (-0.3, 0.2), (0.6, -0.18), (1.0, 0.24)):
            lathe_k(k, 'pal', [(0.06, 0.82), (0.065, 0.98), (0.0, 0.98)], 8, M=T(x_, y_, 0), pal='pewter')
            k.box('pal', x_ + 0.06, x_ + 0.1, y_ - 0.015, y_ + 0.015, 0.85, 0.95, pal='pewter')
        lathe_k(k, 'pal', [(0.08, 0.82), (0.11, 0.9), (0.06, 1.05), (0.07, 1.08)], 10, M=T(0.2, 0.05, 0), pal='bread')
        lathe_k(k, 'pal', [(0.13, 0.82), (0.13, 0.84), (0.0, 0.84)], 10, M=T(-0.5, -0.05, 0), pal='pewter')
        k.add('pal', sphere, (-0.5, -0.05, 0.89), 0.07, 8, 5, 'pal_gold', pal='bread')
    return k.parts(), [(0.0, 0.0, 2.7, 0.96, 0.82, 0.0, False, None)]


def build_bench(lod):
    k = Kit()
    k.box('wood', -1.2, 1.2, -0.17, 0.17, 0.42, 0.48)
    for sx in (-1, 1):
        k.box('beam', sx * 0.95 - 0.05, sx * 0.95 + 0.05, -0.15, 0.15, 0.0, 0.42)
    k.box('beam', -0.95, 0.95, -0.03, 0.03, 0.16, 0.22)
    return k.parts(), [(0.0, 0.0, 2.4, 0.34, 0.48, 0.0, False, None)]


def build_stool(lod):
    k = Kit()
    lathe_k(k, 'wood', [(0.2, 0.72), (0.21, 0.78), (0.0, 0.78)], 12)
    for a_ in (0.3, 2.4, 4.5):
        k.beam('beam', (0.12 * math.cos(a_), 0.12 * math.sin(a_), 0.72), (0.2 * math.cos(a_), 0.2 * math.sin(a_), 0.0), 0.05)
    lathe_k(k, 'brass', [(0.16, 0.28), (0.16, 0.31)], 10, cap_top=False)
    return k.parts(), [(0.0, 0.0, 0.42, 0.42, 0.78, 0.0, False, 'cylinder')]


def build_chandelier(lod):
    """Люстра-колесо: кованый обод, спицы, цепи, восемь свечей (огонь свечей — fx)."""
    k = Kit()
    r = 0.85
    lathe_k(k, 'iron', [(r, 0.0), (r + 0.06, 0.0), (r + 0.06, 0.1), (r, 0.1)], 24, cap_top=False)
    for i in range(6):
        a_ = 2 * math.pi * i / 6
        k.beam('iron', (0, 0, 0.05), (r * math.cos(a_), r * math.sin(a_), 0.05), 0.04)
    lathe_k(k, 'iron', [(0.12, 0.0), (0.12, 0.14), (0.0, 0.16)], 10)
    for i in range(8):
        a_ = 2 * math.pi * (i + 0.5) / 8
        x_, y_ = (r + 0.03) * math.cos(a_), (r + 0.03) * math.sin(a_)
        lathe_k(k, 'iron', [(0.06, 0.1), (0.06, 0.13)], 8, M=T(x_, y_, 0), cap_top=False)
        lathe_k(k, 'pal', [(0.03, 0.13), (0.03, 0.3), (0.0, 0.3)], 8, M=T(x_, y_, 0), pal='candle')
        if lod == 0:
            fx('candle', (x_, y_, 0.3), 0.22)
    for i in range(3):
        a_ = 2 * math.pi * i / 3
        k.beam('iron', (r * 0.9 * math.cos(a_), r * 0.9 * math.sin(a_), 0.1), (0, 0, 1.3), 0.025)
    k.beam('iron', (0, 0, 1.3), (0, 0, 3.2), 0.035)
    if lod == 0:
        fx('glow', (0, 0, 0.1), 3.0)
    return k.parts(), []


def build_barrel(lod):
    k = Kit()
    lathe_k(k, 'wood', [(0.0, 0.0), (0.33, 0.0), (0.4, 0.45), (0.33, 0.9), (0.0, 0.9)], 14 if lod == 0 else 8, cap_top=False)
    for z_ in (0.12, 0.78):
        lathe_k(k, 'iron', [(0.355, z_), (0.36, z_ + 0.06)], 14 if lod == 0 else 8, cap_top=False)
    for z_ in (0.33, 0.57):
        lathe_k(k, 'iron', [(0.395, z_), (0.398, z_ + 0.05)], 14 if lod == 0 else 8, cap_top=False)
    return k.parts(), [(0.0, 0.0, 0.8, 0.8, 0.9, 0.0, False, 'cylinder')]


def build_firewood(lod):
    """Поленница у стены: штабель поленьев под навесом."""
    k = Kit()
    for row in range(5):
        for i in range(7 - (row % 2)):
            y_ = -0.95 + i * 0.3 + (0.15 if row % 2 else 0)
            z_ = 0.14 + row * 0.25
            k.add('wood', limb, (-0.45, y_, z_), (0.45, y_ + 0.03, z_), 0.13, 0.12, 7 if lod == 0 else 5)
    k.box('beam', -0.55, 0.55, -1.15, -1.05, 0.0, 1.5)
    k.box('beam', -0.55, 0.55, 1.05, 1.15, 0.0, 1.5)
    k.box('planks', -0.7, 0.7, -1.25, 1.25, 1.5, 1.58)
    return k.parts(), [(0.0, 0.0, 1.4, 2.5, 1.6, 0.0, False, None)]


def build_crate(lod):
    k = Kit()
    k.box('planks', -0.4, 0.4, -0.4, 0.4, 0.0, 0.8)
    for z_ in (0.04, 0.76):
        k.box('beam', -0.42, 0.42, -0.42, 0.42, z_ - 0.04, z_ + 0.04, skip=('+z', '-z'))
    return k.parts(), [(0.0, 0.0, 0.84, 0.84, 0.8, 0.0, False, None)]


def build_waterwheel(lod):
    """Водяное колесо (ось — X): два обода, спицы, лопатки, ступица; вращает клиент (anim spin)."""
    k = Kit()
    R_ = 3.4
    w = 1.1
    seg = 32 if lod == 0 else 16
    for x_ in (-w / 2, w / 2):
        M_ = T(x_, 0, 0) @ R('Y', math.pi / 2)
        lathe_k(k, 'beam', [(R_ - 0.25, -0.06), (R_, -0.06), (R_, 0.06), (R_ - 0.25, 0.06), (R_ - 0.25, -0.06)], seg, M=M_, cap_top=False)
        lathe_k(k, 'iron', [(R_ + 0.01, -0.07), (R_ + 0.04, -0.07), (R_ + 0.04, 0.07), (R_ + 0.01, 0.07)], seg, M=M_, cap_top=False)
        for i in range(8):
            a_ = 2 * math.pi * i / 8
            k.beam('beam', (x_, 0.0, 0.0), (x_, (R_ - 0.2) * math.cos(a_), (R_ - 0.2) * math.sin(a_)), 0.14, 0.14, (1, 0, 0))
    for i in range(16):
        a_ = 2 * math.pi * (i + 0.5) / 16
        c_ = Vector((0, (R_ - 0.1) * math.cos(a_), (R_ - 0.1) * math.sin(a_)))
        radial = Vector((0, math.cos(a_), math.sin(a_)))
        tang = Vector((0, -math.sin(a_), math.cos(a_)))
        k.obox('planks', tuple(c_ + radial * 0.15), (Vector((1, 0, 0)), radial, tang), (w / 2 + 0.05, 0.35, 0.04))
    lathe_k(k, 'iron', [(0.45, -w / 2 - 0.15), (0.45, w / 2 + 0.15)], 14, M=R('Y', math.pi / 2), cap_top=True, cap_bot=True)
    lathe_k(k, 'iron', [(0.14, -w / 2 - 0.6), (0.14, w / 2 + 0.6)], 10, M=R('Y', math.pi / 2), cap_top=True, cap_bot=True)
    gear(k, 'brass', (-w / 2 - 0.4, 0, 0), (-1, 0, 0), 0.9, teeth=14, thick=0.08)
    return k.parts(), []


# ============================================================
#  Обстановка: что и где стоит относительно здания (координаты Blender модели здания,
#  rz — поворот вокруг вертикали). Пишется в манифест (tav_building.interior / npc / wheel),
#  layout_market.js ставит всё это вместе со зданием.
# ============================================================
def interior_layout():
    """Зал 26.8 × 13.2 м. Проход от двери к стойке (передняя правая часть) свободен; столы — слева и у камина,
    винтовые лестницы — в задних углах у концов галереи, ни одна не стоит на пути к стойке и столам."""
    out = [dict(m='tav_bar', p=[BAR_X, BAR_Y, 0.0], rz=0.0)]
    # винтовые лестницы: верхняя ступень смотрит на галерею (+Y)
    end = 2 * math.pi * 0.85 * (15.5 / 16)
    for (x_, y_) in SPIRALS:
        out.append(dict(m='tav_spiral', p=[x_, y_, 0.0], rz=math.pi / 2 - end))
    # столы с лавками (вдоль Y): четыре в левой части, один у камина, два справа у конца стойки
    for (x_, y_) in ((-9.6, -4.0), (-6.2, -4.0), (-9.6, -0.2), (-6.2, -0.2), (-4.4, 2.7), (3.4, 1.9), (6.8, 1.9)):
        out.append(dict(m='tav_table', p=[x_, y_, 0.0], rz=math.pi / 2))
        for dx in (-0.72, 0.72):
            out.append(dict(m='tav_bench', p=[x_ + dx, y_, 0.0], rz=math.pi / 2))
    for i in range(6):
        out.append(dict(m='tav_stool', p=[BAR_X - 0.75, BAR_Y - 2.9 + i * 1.16, 0.0], rz=0.0))
    for (x_, y_) in ((-7.9, -2.1), (-1.2, -1.4), (5.1, -0.6)):
        out.append(dict(m='tav_chandelier', p=[x_, y_, H2 - 0.55 - 3.25], rz=0.0))
    ix, iy0, iy1 = W2 - TW, -D2 + TW, D2 - TW
    for (x_, y_, m_) in (
            # под галереей и у камина
            (-8.6, iy1 - 0.6, 'tav_barrel'), (-7.8, iy1 - 0.5, 'tav_barrel'), (-8.2, iy1 - 1.35, 'tav_barrel'),
            (2.9, iy1 - 0.55, 'tav_barrel'), (-2.9, iy1 - 0.55, 'tav_barrel'), (6.2, iy1 - 0.55, 'tav_crate'),
            (7.0, iy1 - 0.5, 'tav_crate'),
            # передний левый угол
            (-ix + 0.55, iy0 + 0.6, 'tav_barrel'), (-ix + 1.35, iy0 + 0.5, 'tav_barrel'), (-ix + 0.6, iy0 + 1.4, 'tav_crate'),
            # снаружи: у двери, справа у фасада
            (-4.3, -D2 - 0.7, 'tav_barrel'), (-3.6, -D2 - 0.95, 'tav_barrel'), (0.9, -D2 - 0.75, 'tav_barrel'),
            (11.6, -D2 - 0.65, 'tav_crate'), (12.4, -D2 - 0.75, 'tav_crate'), (12.0, -D2 - 1.55, 'tav_barrel')):
        out.append(dict(m=m_, p=[x_, y_, 0.0 if abs(y_) < D2 else None], rz=(x_ * 7.3) % 6.28))
    out.append(dict(m='tav_firewood', p=[-W2 - 0.75, 2.6, None], rz=0.0))
    return out


TAV_META = {
    'interior': interior_layout(),
    # NPC стоят за стойкой (на полу зала): трактирщица — у пивоварни по центру, бармен — у края стойки
    'npc': {'innkeeper': [BAR_X + 1.5, BAR_Y + 0.3, 0.0], 'barman': [BAR_X + 1.5, BAR_Y - 3.3, 0.0]},
    'wheel': {'m': 'tav_waterwheel', 'p': list(WHEEL), 'axis': 'x'},
    # крыльцо: ступени tav_step по рельефу перед порогом (layout_market.js)
    'steps': dict(STEPS),
    # участок: здание, пристройка с колесом, вывеска, поленница, крыльцо и проход вокруг (координаты модели)
    'lot': [-W2 - 4.2, -D2 - 2.9, W2 + 8.4, D2 + 2.4],
    # зал (внутренний контур стен): по нему раскладка ищет высоту пола над рельефом
    'hall': [-W2 + TW + 0.2, -D2 + TW + 0.2, W2 - TW - 0.2, D2 - TW - 0.2],
}


TAV_PIECES = [
    ('tav_building', build_tavern, dict({'drawDist': 1100, 'lodDist': [70, 230]}, **TAV_META)),
    ('tav_bar', build_bar, {'drawDist': 140, 'lodDist': [45, 100]}),
    ('tav_spiral', build_spiral, {'drawDist': 140, 'lodDist': [45, 100]}),
    ('tav_step', build_step, {'drawDist': 260, 'lodDist': [50, 120], 'shadow': False}),
    ('tav_table', build_table, {'drawDist': 110, 'lodDist': [30, 70], 'shadow': False}),
    ('tav_bench', build_bench, {'drawDist': 100, 'lodDist': [30, 70], 'shadow': False}),
    ('tav_stool', build_stool, {'drawDist': 90, 'lodDist': [25, 60], 'shadow': False}),
    ('tav_chandelier', build_chandelier, {'drawDist': 130, 'lodDist': [40, 90], 'shadow': False}),
    ('tav_barrel', build_barrel, {'drawDist': 160, 'lodDist': [35, 80], 'shadow': False}),
    ('tav_firewood', build_firewood, {'drawDist': 180, 'lodDist': [40, 90], 'shadow': False}),
    ('tav_crate', build_crate, {'drawDist': 150, 'lodDist': [35, 80], 'shadow': False}),
    ('tav_waterwheel', build_waterwheel, {'drawDist': 600, 'lodDist': [80, 200], 'instanced': False}),
]


def main():
    import bpy  # noqa: F401
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    prev = None
    if '--preview' in args:
        i = args.index('--preview')
        prev = args[i + 1]
        args = args[:i] + args[i + 2:]
    only = set(args) if args else None
    if prev:
        if '--scene' in args:
            args.remove('--scene')
            scene_preview(prev, args)
            return
        preview([n for n, _, _ in TAV_PIECES if not only or n in only], prev)
        return
    manifest = json.load(open(MANIFEST, encoding='utf-8')) if os.path.exists(MANIFEST) else {'atlas': 'mkt_atlas.webp', 'dir': 'market', 'pieces': {}}
    for name, fn, meta in TAV_PIECES:
        if only and name not in only:
            continue
        export_piece(name, fn, meta, manifest)
    with open(MANIFEST, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print('[tavern] manifest ->', MANIFEST)


def scene_preview(out_png, views):
    """Здание с обстановкой (как поставит раскладка) и перспективные виды: 'in' — из зала, 'out' — снаружи."""
    import bpy
    import mathutils
    G['clear_scene']()
    tex_dir = os.path.join(G['ROOT'], 'client', 'assets', 'props', 'textures')
    mats = {}

    def mat_for(name):
        if name in mats:
            return mats[name]
        m = bpy.data.materials.new('pv_' + name)
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes.get('Principled BSDF')
        p_ = os.path.join(tex_dir, name + '.webp')
        if name == 'mkt_water':
            bsdf.inputs['Base Color'].default_value = (0.1, 0.3, 0.35, 1)
        elif os.path.exists(p_):
            tn = nt.nodes.new('ShaderNodeTexImage')
            tn.image = bpy.data.images.load(p_)
            nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
            nt.nodes.active = tn
        mats[name] = m
        return m
    fns = {n: f for n, f, _ in TAV_PIECES}

    def add(n, pos, rz=0.0):
        parts, _ = fns[n](0)
        Mx = T(*pos) @ R('Z', rz)
        for suffix, mb, mname in parts:
            mb.v = [tuple(Mx @ Vector(v)) for v in mb.v]
            mb.to_object(n + suffix, mat_for(mname))
    add('tav_building', (0, 0, 0))
    for it in interior_layout():
        p_ = list(it['p'])
        if p_[2] is None:
            p_[2] = -0.6
        add(it['m'], tuple(p_), it['rz'])
    add('tav_waterwheel', WHEEL)
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'STUDIO'
    sc.display.shading.color_type = 'TEXTURE'
    sc.display.shading.show_shadows = False
    sc.display.shading.show_cavity = True
    sc.display.shading.show_backface_culling = True
    cam_d = bpy.data.cameras.new('cam')
    cam_d.lens = 18
    cam = bpy.data.objects.new('cam', cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 1000
    shots = {'in': ((-1.6, -6.0, 1.7), (1.5, 5.5, 2.4)), 'in2': ((9.0, 5.4, 4.8), (-4.0, -3.0, 1.2)),
             'in3': ((-12.0, -5.6, 2.2), (10.5, -1.0, 1.6)), 'fire': ((0.0, 2.2, 1.6), (0.0, 6.6, 1.6)),
             'out': ((-30, -38, 9), (2, 0, 6)), 'out2': ((34, -28, 7), (8, 0, 5))}
    for v in (views or ['in']):
        eye, at = shots[v]
        cam.location = eye
        cam.rotation_euler = (mathutils.Vector(at) - mathutils.Vector(eye)).to_track_quat('-Z', 'Y').to_euler()
        sc.render.filepath = out_png.replace('.png', '_' + v + '.png')
        bpy.ops.render.render(write_still=True)
        print('[tavern] scene preview ->', sc.render.filepath)


def preview(names, out_png):
    """Превью LOD0 с настоящими фото-текстурами (Workbench), вид три четверти."""
    import bpy
    G['clear_scene']()
    tex_dir = os.path.join(G['ROOT'], 'client', 'assets', 'props', 'textures')
    mats = {}

    def mat_for(name):
        if name in mats:
            return mats[name]
        m = bpy.data.materials.new('pv_' + name)
        m.use_nodes = True
        nt = m.node_tree
        p = os.path.join(tex_dir, name + '.webp')
        bsdf = nt.nodes.get('Principled BSDF')
        if os.path.exists(p):
            tn = nt.nodes.new('ShaderNodeTexImage')
            tn.image = bpy.data.images.load(p)
            nt.links.new(tn.outputs['Color'], bsdf.inputs['Base Color'])
            nt.nodes.active = tn
        else:
            bsdf.inputs['Base Color'].default_value = (0.3, 0.6, 0.8, 1)
        mats[name] = m
        return m
    fns = {n: f for n, f, _ in TAV_PIECES}
    x = 0.0
    for n in names:
        parts, _ = fns[n](0)
        allx = [v[0] for _, mb, _ in parts for v in mb.v]
        w = (max(allx) - min(allx)) if allx else 1
        for suffix, mb, mname in parts:
            mb.v = [(v[0] + x - min(allx), v[1], v[2]) for v in mb.v]
            mb.to_object(n + suffix, mat_for(mname))
        x += w + 2.0
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'STUDIO'
    sc.display.shading.color_type = 'TEXTURE'
    sc.display.shading.show_shadows = True
    sc.display.shading.show_cavity = True
    sc.display.shading.show_backface_culling = True
    cam_d = bpy.data.cameras.new('cam')
    cam_d.type = 'ORTHO'
    cam_d.ortho_scale = max(x, 12) * 1.05
    cam = bpy.data.objects.new('cam', cam_d)
    sc.collection.objects.link(cam)
    cam.location = (x / 2 - 1, -60, 30)
    cam.rotation_euler = (math.radians(66), 0, 0)
    import mathutils
    d = mathutils.Vector((x / 2 - 1, 0, 6)) - cam.location
    cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    sc.camera = cam
    sc.render.resolution_x = 1600
    sc.render.resolution_y = 1100
    sc.render.filepath = out_png
    bpy.ops.render.render(write_still=True)
    print('[tavern] preview ->', out_png)


main()
