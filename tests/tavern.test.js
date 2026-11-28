// ============================================================
//  TESTS / TAVERN.TEST.JS — таверна «Шестерня и кружка» на рыночной площади.
//   - модели и обстановка в манифесте (только фото-материалы, без атласа-«синтетики»), эффекты огня;
//   - NPC: трактирщица с ежедневными заказами и бармен с расходниками стоят за стойкой в зале;
//   - ежедневные квесты таверны валидны и выдаются трактирщицей;
//   - серверная физика шага (shared/geo.js): с площади через дверь можно дойти до стойки,
//     стена без двери не пускает, пол зала — проходимая поверхность.
//  Коллизии собираются из закоммиченных данных (манифест моделей + market-roads.json),
//  как их ставит scripts/market-square/layout_market.js — без опоры на файл сцены.
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const MAN = require(path.join(ROOT, 'scripts', 'market-square', 'market-manifest.json')).pieces;
const ROADS = require(path.join(ROOT, 'scripts', 'market-square', 'market-roads.json'));

function rotXZ(lx, lz, th) {
  const c = Math.cos(th), s = Math.sin(th);
  return { x: lx * c + lz * s, z: -lx * s + lz * c };
}

/** Пропсы коллизий таверны — как put() в layout_market.js. */
function tavernProps(T) {
  const ry = T.ry;
  const tavW = (bx, by) => { const r = rotXZ(bx, -by, ry); return { x: T.c[0] + r.x, z: T.c[1] + r.z }; };
  const out = [];
  function place(piece, bx, by, bz, rz) {
    const m = MAN[piece];
    const ox = m.anchorShift[0], oy = -m.anchorShift[2];
    const c = Math.cos(rz), s = Math.sin(rz);
    const w = tavW(bx + ox * c - oy * s, by + ox * s + oy * c);
    const y = T.floorY + (bz || 0) + m.anchorShift[1];
    const r = ry + rz;
    const cols = m.colliders || [];
    cols.forEach((col, i) => {
      const o = rotXZ(col.x, col.z, r);
      const p = {
        id: piece + '_' + i, modelId: piece, type: 'prop', meshType: 'collision_box',
        position: { x: w.x + o.x, y: y + col.y0, z: w.z + o.z }, rotation: { x: 0, y: r, z: 0 }, scale: { x: 1, y: 1, z: 1 },
        collision: true, collisionShape: col.shape || 'box', collisionSize: { x: col.w, y: col.h, z: col.d },
        collisionOffset: { x: 0, y: 0, z: 0 }
      };
      if (col.walkable) p.walkable = true;
      out.push(p);
    });
  }
  place('tav_building', 0, 0, 0, 0);
  for (const it of MAN.tav_building.interior || []) if (it.p[2] != null) place(it.m, it.p[0], it.p[1], it.p[2], it.rz || 0);
  return { props: out, tavW };
}

module.exports = function (t) {
  t.suite('таверна: модели, материалы, эффекты');
  const B = MAN.tav_building;
  t.ok(!!B, 'tav_building в манифесте');
  for (const id of ['tav_bar', 'tav_spiral', 'tav_table', 'tav_bench', 'tav_stool', 'tav_chandelier', 'tav_barrel', 'tav_firewood', 'tav_crate', 'tav_waterwheel']) {
    t.ok(!!MAN[id], id + ' в манифесте');
  }
  t.ok(B.tris[0] < 30000 && B.lods.length === 3, 'здание: LOD0 < 30 тыс. треугольников, три яруса', B.tris.join('/'));
  t.ok(B.interior.some(i => i.m === 'tav_bar') && B.interior.filter(i => i.m === 'tav_spiral').length === 2, 'обстановка: стойка и две лестницы');
  t.ok(B.fx.some(f => f.t === 'fire') && B.fx.some(f => f.t === 'smoke'), 'огонь в камине и дым из трубы');
  t.ok((MAN.tav_chandelier.fx || []).filter(f => f.t === 'candle').length === 8, 'восемь свечей на люстре');
  t.eq(MAN.tav_waterwheel.instanced, false, 'водяное колесо — отдельная группа (вращается)');
  const L = require(path.join(ROOT, 'client', 'js', 'props-library-data.js'));
  t.eq(L.getById('tav_waterwheel').instanced, false, 'в библиотеке колесо не instanced');
  const texData = fs.readFileSync(path.join(ROOT, 'client', 'js', 'prop-textures-data.js'), 'utf8');
  t.ok(['tav_stone_dark', 'tav_plaster', 'tav_beam', 'tav_roof', 'tav_floor', 'tav_glow'].every(n => texData.includes('["' + n + '", "' + n + '.webp"]')),
    'фото-материалы таверны в словаре текстур');
  const src = fs.readFileSync(path.join(ROOT, 'scripts', 'market-square', 'build_tavern.py'), 'utf8');
  const matBlock = src.slice(src.indexOf('MAT = {'), src.indexOf('}', src.indexOf('MAT = {')));
  t.ok(matBlock.length > 20 && !/mkt_atlas/.test(matBlock), 'таверна не использует атлас-«синтетику» рынка (только фото-материалы)');
  const fxSrc = fs.readFileSync(path.join(ROOT, 'client', 'js', 'fire-fx.js'), 'utf8');
  t.ok(/fire: 0, candle: 1, glow: 2/.test(fxSrc), 'fire-fx: огонь, свеча, ореол');
  const wc = fs.readFileSync(path.join(ROOT, 'client', 'js', 'world-content.js'), 'utf8');
  t.ok(/matName === 'tav_glow'/.test(wc) && /FireFX\.setProp\(p, lib\.fx\)/.test(wc), 'world-content: свет окон и огонь подключены');
  t.ok(/a\.type === 'spin'/.test(wc), 'world-content: вращение колеса (anim spin)');

  t.suite('таверна: NPC и ежедневные квесты');
  const NPCS = require(path.join(ROOT, 'shared', 'npc-services.js'));
  const QD = require(path.join(ROOT, 'shared', 'quest-db.js'));
  const greta = NPCS.getNpc('innkeeper_greta'), hop = NPCS.getNpc('barman_hopper');
  t.ok(greta && greta.type === 'quest', 'трактирщица Грета — квестовый NPC');
  t.ok(hop && hop.type === 'shop', 'бармен Хоппер — торговец');
  const daily = QD.forNpc('innkeeper_greta');
  t.eq(daily.length, 3, 'у Греты три ежедневных заказа');
  t.ok(daily.every(q => q.daily && q.repeatable), 'все — ежедневные');
  t.eq(daily.map(q => q.levelReq).sort((a, b) => a - b), [5, 10, 15], 'уровни 5, 10, 15');
  t.eq(QD.validate(), [], 'quest-db без ошибок');
  const cat = NPCS.shopCatalog('barman_hopper').map(e => e.itemId);
  t.ok(['soulshot_no_grade', 'soulshot_d', 'emergency_repair_kit', 'bandage', 'scroll_escape'].every(id => cat.includes(id)), 'у бармена заряды, ремкомплекты, бинты, маяк');
  const qsrc = fs.readFileSync(path.join(ROOT, 'client', 'js', 'quest.js'), 'utf8');
  t.ok(['daily_tavern_cellar', 'daily_tavern_boombox', 'daily_tavern_meter'].every(id => new RegExp(id + ':\\s*\\{\\s*start').test(qsrc)), 'у заказов есть реплики');
  const T = ROADS.tavern;
  t.ok(T && Array.isArray(T.c), 'положение таверны в market-roads.json');
  if (!T) return;
  for (const [k, id] of [['innkeeper', 'innkeeper_greta'], ['barman', 'barman_hopper']]) {
    const n = NPCS.getNpc(id), want = T.npc[k];
    t.ok(n && Math.hypot(n.position.x - want.x, n.position.z - want.z) < 0.6, id + ' стоит на своём месте за стойкой',
      n && (n.position.x.toFixed(1) + ',' + n.position.z.toFixed(1) + ' ≠ ' + want.x + ',' + want.z));
  }

  t.suite('таверна: вход и зал (серверная физика шага)');
  const g = globalThis;
  if (!g.window) g.window = g;
  if (!g.TerrainData) {
    new Function('window', fs.readFileSync(path.join(ROOT, 'client', 'js', 'terrain-data.js'), 'utf8'))(g.window);
    g.TerrainData = g.window.TerrainData;
  }
  const TH = require(path.join(ROOT, 'client', 'js', 'terrain-height.js'));
  const PC = require(path.join(ROOT, 'client', 'js', 'props-collision.js'));
  const { props, tavW } = tavernProps(T);
  const prevWM = g.WorldMetrics;
  g.WorldMetrics = { CUSTOM_PROPS: props };
  PC.invalidate && PC.invalidate();
  delete require.cache[require.resolve(path.join(ROOT, 'shared', 'geo.js'))];
  const GEO = require(path.join(ROOT, 'shared', 'geo.js'));
  GEO.bind({ TerrainData: g.TerrainData, TerrainHeight: TH, PropsCollision: PC });
  function walk(route, startB) {
    const s0 = tavW(startB[0], startB[1]);
    let cur = { x: s0.x, z: s0.z, y: GEO.standY(s0.x, s0.z) };
    for (const [bx, by] of route) {
      const wp = tavW(bx, by);
      for (let sub = 0; sub < 40; sub++) {
        const dx = wp.x - cur.x, dz = wp.z - cur.z, d = Math.hypot(dx, dz);
        if (d < 0.05) break;
        const step = Math.min(d, 0.6);
        const r = GEO.moveAlong(cur.x, cur.z, cur.x + dx / d * step, cur.z + dz / d * step, cur.y);
        cur = { x: r.x, z: r.z, y: r.y };
        if (r.blocked) return { blocked: true, cur };
      }
    }
    return { blocked: false, cur };
  }
  const inn = walk([[-1.6, -9.5], [-1.6, -7.0], [-1.6, -4.5], [0.5, -2.0], [4.8, 0.3]], [-1.6, -13.0]);
  t.eq(inn.blocked, false, 'с площади через дверь по ступеням — к стойке', 'финал y=' + inn.cur.y.toFixed(2));
  t.ok(Math.abs(inn.cur.y - T.floorY) < 0.15, 'у стойки — на полу зала', inn.cur.y.toFixed(2) + ' / ' + T.floorY.toFixed(2));
  const kx = T.npc.innkeeper;
  t.ok(Math.hypot(inn.cur.x - kx.x, inn.cur.z - kx.z) < NPCS.INTERACT_RANGE, 'от стойки трактирщица в радиусе разговора');
  const wallHit = walk([[5.0, -4.0]], [5.0, -13.0]);
  t.eq(wallHit.blocked, true, 'сквозь стену без двери не пройти');
  const behind = walk([[7.6, 0.3]], [4.8, 0.3]);
  t.eq(behind.blocked, true, 'за стойку к NPC через прилавок не пройти');
  g.WorldMetrics = prevWM;
  PC.invalidate && PC.invalidate();
};
