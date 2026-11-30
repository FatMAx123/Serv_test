# ============================================================
#  SCRIPTS / TELEPORT-ZONE / PAINT_TP.PY
#  Non-destructive terrain texture painter for Teleport Master Zone.
#  Uses exact barycentric mesh UVs via scripts/market-square/terrain_uv.py,
#  preserving 100% of existing village roads & market square painting.
#
#  Run:
#    python scripts/teleport-zone/paint_tp.py               (paint + visible-cobble-tp.json)
#    python scripts/teleport-zone/paint_tp.py --check f.json
# ============================================================
import base64
import json
import os
import shutil
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
MKT_DIR = os.path.join(ROOT, 'scripts', 'market-square')
sys.path.insert(0, MKT_DIR)
import terrain_uv as tuv  # noqa: E402

_TUV = []


def TUV():
    if not _TUV:
        _TUV.append(tuv.TerrainUV())
    return _TUV[0]


ROADS_PATH = os.path.join(HERE, 'tp-roads.json')
ROADS = json.load(open(ROADS_PATH, encoding='utf-8')) if os.path.exists(ROADS_PATH) else None
MASK_BOX = (25.0, 208.0, -255.0, -115.0)
TILE = {0: 285.0, 1: 434.7, 2: 523.3, 3: 430.0}
TB = {k: int(round((v - 10.0) / 1190.0 * 255.0)) for k, v in TILE.items()}
BACKUP = os.path.join(ROOT, 'data', 'terrain-backups')
RECT_PATH = os.path.join(HERE, 'tp-paint-rect.json')
VIS_PATH = os.path.join(HERE, 'visible-cobble-tp.json')
VIS_MAX = 0.16


def smooth(a, b, x):
    t = np.clip((x - a) / max(1e-6, b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def hash2(ix, iz, seed):
    n = (ix * 374761393 + iz * 668265263 + seed * 1442695041) & 0x7fffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0x7fffffff
    return ((n ^ (n >> 16)) & 0xffff) / 65535.0


def vnoise(x, z, seed):
    ix = np.floor(x).astype(np.int64)
    iz = np.floor(z).astype(np.int64)
    fx, fz = x - ix, z - iz
    ux, uz = fx * fx * (3.0 - 2.0 * fx), fz * fz * (3.0 - 2.0 * fz)
    a = hash2(ix, iz, seed)
    b = hash2(ix + 1, iz, seed)
    c = hash2(ix, iz + 1, seed)
    d = hash2(ix + 1, iz + 1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uz) + (c * (1.0 - ux) + d * ux) * uz


def fbm(x, z, scale, seed):
    return 0.65 * vnoise(x / scale, z / scale, seed) + 0.35 * vnoise(x * 2.1 / scale, z * 2.1 / scale, seed + 17)


def road_edge(rd, x, z):
    pts = rd['pts']
    ws = rd['w']
    best = np.full(x.shape, 1e9)
    for i in range(len(pts) - 1):
        ax, az = pts[i]
        bx, bz = pts[i + 1]
        vx, vz = bx - ax, bz - az
        L2 = vx * vx + vz * vz + 1e-9
        t = np.clip(((x - ax) * vx + (z - az) * vz) / L2, 0.0, 1.0)
        d = np.hypot(x - (ax + vx * t), z - (az + vz * t))
        w = ws[i] + (ws[i + 1] - ws[i]) * t
        best = np.minimum(best, d - w * 0.5)
    return best


def in_poly(poly, x, z):
    c = np.zeros(x.shape, bool)
    n = len(poly)
    for i in range(n):
        xi, zi = poly[i]
        xj, zj = poly[i - 1]
        cond = ((zi > z) != (zj > z)) & (x < (xj - xi) * (z - zi) / ((zj - zi) or 1e-9) + xi)
        c ^= cond
    return c


def edge_dist(poly, x, z):
    best = np.full(x.shape, 1e9)
    for i in range(len(poly)):
        ax, az = poly[i - 1]
        bx, bz = poly[i]
        vx, vz = bx - ax, bz - az
        t = np.clip(((x - ax) * vx + (z - az) * vz) / (vx * vx + vz * vz + 1e-9), 0.0, 1.0)
        best = np.minimum(best, np.hypot(x - (ax + vx * t), z - (az + vz * t)))
    return best


def weights(x, z):
    zone = ROADS['zone']
    C = ROADS['C']
    inside = in_poly(zone, x, z)
    ne = fbm(x, z, 16.0, 301)
    fz = np.where(inside, smooth(0.0, 10.0, edge_dist(zone, x, z) + (ne - 0.5) * 4.0), 0.0)
    n1 = fbm(x, z, 14.0, 311)
    n2 = fbm(x, z, 12.0, 321)
    nw = fbm(x, z, 6.0, 331)

    # Distance from central 15.2m stone platform deck
    dc = np.hypot(x - C['x'], z - C['z']) - 15.2
    # Clear cobble under turntable slab so terrain texture underneath blends nicely as earth halo
    e = np.full(x.shape, 1e9)
    for rd in ROADS['roads']:
        e = np.minimum(e, road_edge(rd, x, z))
    for sq in ROADS.get('squares', []):
        e = np.minimum(e, np.hypot(x - sq['x'], z - sq['z']) - sq['r'])
    e_j = e + (nw - 0.5) * 1.1
    cob = (1.0 - smooth(-0.8, 1.2, e_j)) * smooth(-1.5, 1.0, dc)
    cob = cob * (0.90 + 0.10 * n2)

    halo = (1.0 - smooth(0.0, 4.5, np.maximum(0.0, dc) + (nw - 0.5) * 1.5))
    fill = 0.50 * (0.93 + 0.07 * n2)
    grass_mask = smooth(3.5, 11.0, e) * smooth(1.5, 9.0, dc) * smooth(0.45, 0.65, n1)
    sand_share = 0.14 + 0.28 * halo
    grass_share = 0.10 + 0.58 * grass_mask

    a0 = cob * 0.55
    rest = np.clip(fill - a0, 0.0, None)
    a1 = rest * grass_share
    a3 = rest * sand_share * (1.0 - grass_share)
    a2 = rest - a1 - a3
    w = np.stack([a0, a1, a2, a3], -1)

    # Keep avenue tips reaching all the way to market/author roads beyond polygon boundary
    st = (1.0 - smooth(-0.8, 1.0, e_j))
    fz = np.maximum(fz, st * (1.0 - smooth(12.0, 24.0, np.where(inside, 0.0, edge_dist(zone, x, z)))))
    return np.nan_to_num(w), np.nan_to_num(fz)


def load_rgba(path):
    return np.asarray(Image.open(path).convert('RGBA'))


def write_vis(p1=None):
    if p1 is None:
        p1 = load_rgba(os.path.join(ROOT, 'shared', 'terrain-paint-1.png')).astype(np.float64)
    x0, x1, z0, z1 = MASK_BOX
    nx, nz = int(x1 - x0), int(z1 - z0)
    xs = x0 + (np.arange(2 * nx) + 0.5) * 0.5
    zs = z0 + (np.arange(2 * nz) + 0.5) * 0.5
    U, V = TUV().world_grid_uv(xs, zs)
    vis = tuv.visible_layers(p1, U, V)[..., 0]
    vis = np.where(np.isfinite(U), vis, 0.0).reshape(nz, 2, nx, 2).max(axis=(1, 3))
    q = np.clip(np.round(vis * 255.0), 0, 255).astype(np.uint8)
    with open(VIS_PATH, 'w', encoding='utf-8') as fh:
        json.dump({
            'x0': x0, 'z0': z0, 'cell': 1.0, 'nx': nx, 'nz': nz,
            'data': base64.b64encode(q.tobytes()).decode('ascii'),
        }, fh)
    print(f'[tp_paint] visible cobble mask {nx}x{nz} -> {os.path.relpath(VIS_PATH, ROOT)}')


def check_items(json_path):
    data = json.load(open(json_path, encoding='utf-8'))['items']
    p1 = load_rgba(os.path.join(ROOT, 'shared', 'terrain-paint-1.png')).astype(np.float64)
    xs_list, zs_list, owner = [], [], []
    for k, it in enumerate(data):
        hx, hz = it['w'] * 0.5, it['d'] * 0.5
        c, s = np.cos(it['ry']), np.sin(it['ry'])
        nx = max(1, int(np.ceil(2.0 * hx / 0.8)))
        nz = max(1, int(np.ceil(2.0 * hz / 0.8)))
        lx = np.linspace(-hx, hx, nx + 1)
        lz = np.linspace(-hz, hz, nz + 1)
        gx, gz = np.meshgrid(lx, lz)
        wx = it['x'] + gx.ravel() * c + gz.ravel() * s
        wz = it['z'] - gx.ravel() * s + gz.ravel() * c
        xs_list.append(wx)
        zs_list.append(wz)
        owner.extend([k] * wx.size)
    if not xs_list:
        print('[tp_check] OK (0 items)')
        return 0
    X = np.concatenate(xs_list)
    Z = np.concatenate(zs_list)
    own = np.array(owner, dtype=np.int32)
    U, V = TUV().world_to_uv(X, Z)
    ok = np.isfinite(U)
    vis = np.zeros(X.size, dtype=np.float64)
    if ok.any():
        vis[ok] = tuv.visible_layers(p1, U[ok], V[ok])[..., 0]
    bad = []
    for k, it in enumerate(data):
        mx = vis[own == k].max()
        if mx > VIS_MAX:
            bad.append(f"{it['id']}({mx:.2f})")
    if bad:
        print(f'[tp_check] ! {len(bad)} items overlap cobble: {", ".join(bad[:12])}')
        return 2
    print(f'[tp_check] OK ({len(data)} props clear of painted cobble)')
    return 0


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--check':
        sys.exit(check_items(sys.argv[2]))

    zone = np.array(ROADS['zone'] + [p for rd in ROADS['roads'] for p in rd['pts']])
    x0, z0 = zone.min(0) - 18.0
    x1, z1 = zone.max(0) + 18.0
    xs = np.linspace(x0, x1, 80)
    zs = np.linspace(z0, z1, 80)
    U, V = TUV().world_grid_uv(xs, zs)
    px0, px1, py0, py1 = TUV().px_rect(U, V, pad=1)
    rect = (px0, px1, py0, py1)
    ss = 4
    X, Z = TUV().pixel_world(px0, px1, py0, py1, ss)
    ok = np.isfinite(X)
    Xs, Zs = np.where(ok, X, 0.0), np.where(ok, Z, 0.0)
    w, f = weights(Xs, Zs)
    w = np.where(ok[..., None], w, 0.0)
    f = np.where(ok, f, 0.0)
    h, wd = py1 - py0, px1 - px0
    acc = w.reshape(h, ss, wd, ss, 4).mean(axis=(1, 3))
    accf = f.reshape(h, ss, wd, ss).mean(axis=(1, 3))

    os.makedirs(BACKUP, exist_ok=True)
    for k in (1, 2):
        src = os.path.join(ROOT, 'shared', f'terrain-paint-{k}.png')
        dst = os.path.join(BACKUP, f'terrain-paint-{k}.pre-tp.png')
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)

    p1 = load_rgba(os.path.join(ROOT, 'shared', 'terrain-paint-1.png')).astype(np.float64)
    p2 = load_rgba(os.path.join(ROOT, 'shared', 'terrain-paint-2.png')).copy()
    b1 = load_rgba(os.path.join(BACKUP, 'terrain-paint-1.pre-tp.png')).astype(np.float64)
    b2 = load_rgba(os.path.join(BACKUP, 'terrain-paint-2.pre-tp.png'))

    prev = rect
    if os.path.exists(RECT_PATH):
        prev = tuple(json.load(open(RECT_PATH, encoding='utf-8'))['rect'])
    rr = (min(prev[0], rect[0]), max(prev[1], rect[1]), min(prev[2], rect[2]), max(prev[3], rect[3]))
    p1[rr[2]:rr[3], rr[0]:rr[1]] = b1[rr[2]:rr[3], rr[0]:rr[1]]
    p2[rr[2]:rr[3], rr[0]:rr[1]] = b2[rr[2]:rr[3], rr[0]:rr[1]]

    sub = p1[py0:py1, px0:px1] / 255.0
    fa = accf[..., None]
    free = np.clip(1.0 - sub.sum(-1, keepdims=True) / 0.25, 0.0, 1.0)
    new = sub + acc * fa * free
    p1[py0:py1, px0:px1] = np.clip(new * 255.0 + 0.5, 0, 255)
    s2 = p2[py0:py1, px0:px1]
    for ch in range(4):
        m = (accf > 0.001) & (acc[..., ch] * accf * free[..., 0] > 0.001) & (sub[..., ch] < 0.004)
        s2[..., ch][m] = TB[ch]
    p2[py0:py1, px0:px1] = s2

    out1 = Image.fromarray(p1.astype(np.uint8), 'RGBA')
    out2 = Image.fromarray(p2.astype(np.uint8), 'RGBA')
    for d in ('client/data', 'shared'):
        out1.save(os.path.join(ROOT, d, 'terrain-paint-1.png'), optimize=True)
        out2.save(os.path.join(ROOT, d, 'terrain-paint-2.png'), optimize=True)
    write_vis(p1.astype(np.uint8).astype(np.float64))
    with open(RECT_PATH, 'w', encoding='utf-8') as fh:
        json.dump({'rect': list(rect)}, fh)
    print(f'[tp_paint] Painted pixel rect {px0}..{px1} x {py0}..{py1}, backup saved in pre-tp.png')


if __name__ == '__main__':
    main()
