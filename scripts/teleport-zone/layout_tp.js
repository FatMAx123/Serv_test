#!/usr/bin/env node
// ============================================================
//  SCRIPTS / TELEPORT-ZONE / LAYOUT_TP.JS
//  Builds the Teleport Master Zone ("Мастер ТП") inside site_1787235045651_29:
//    - Central leveled cobbled turntable plateau + 4 walkable approach ramps (tp_plaza)
//    - Hero Steam Spider Walker with walkable L-staircase up to deck (tp_spider_walker)
//    - Perimeter chain bollards, plaza lanterns, 4 Ether Beacon Pylons
//    - Twin monumental arrival Gateways (South tpRoad & West Roundabout link)
//    - Chrono-Dispatch Kiosk, Schedule Notice Board, Station Halls & Steam Conduits
//    - Perimeter foliage & cobblestone check + NPC world coordinates + world bake!
//
//  Run:
//    node scripts/teleport-zone/layout_tp.js --dry     (writes tp-roads.json only)
//    node scripts/teleport-zone/layout_tp.js [--force] (self-checks, updates overrides & world.json)
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { meta } = require('./tp-meta');

const ROOT = path.join(__dirname, '..', '..');
const MAN = JSON.parse(fs.readFileSync(path.join(__dirname, 'tp-manifest.json'), 'utf8'));
const MKT_MAN = JSON.parse(fs.readFileSync(path.join(ROOT, 'scripts', 'market-square', 'market-manifest.json'), 'utf8'));
const ROADS_PATH = path.join(__dirname, 'tp-roads.json');
const ARG = process.argv.slice(2);
const DRY = ARG.includes('--dry');
const FORCE = ARG.includes('--force');

// ---- Terrain Height ----
const win = {};
new Function('window', fs.readFileSync(path.join(ROOT, 'client', 'js', 'terrain-data.js'), 'utf8'))(win);
globalThis.TerrainData = win.TerrainData;
const TH = require(path.join(ROOT, 'client', 'js', 'terrain-height.js'));
function ground(x, z) {
  const y = TH.groundY(x, z, 600, 1200);
  if (y == null || !isFinite(y)) throw new Error('No ground at ' + x.toFixed(1) + ',' + z.toFixed(1));
  return y;
}

const writer = require(path.join(ROOT, 'server', 'editor-overrides-writer.js'));
const cur = JSON.parse(fs.readFileSync(writer.OVERRIDES_JSON_PATH, 'utf8'));
const WM = require(path.join(ROOT, 'shared', 'world-metrics.js'));
const WB = WM.worldBounds();
const WW = WB.maxX - WB.minX, WH = WB.maxZ - WB.minZ;
const toWorld = (p) => [WB.minX + p[0] * WW, WB.minZ + p[1] * WH];

const SITE = (cur.buildSites || []).find((s) => s && s.kind === 'poly' && (s.id === 'site_1787235045651_29' || s.name === 'Мастер ТП'));
if (!SITE) throw new Error('Cannot find Мастер ТП buildSite in editor-overrides.json');
const ZONE = SITE.poly.map(toWorld);

// Hub turntable center (carefully centered inside Мастер ТП polygon & clear of North Guild border)
const C = { x: 118.0, z: -178.0 };

// Deterministic PRNG
let _seed = 20261129;
function rnd() {
  _seed |= 0;
  _seed = (_seed + 0x6D2B79F5) | 0;
  let t = Math.imul(_seed ^ (_seed >>> 15), 1 | _seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
const rr = (a, b) => a + (b - a) * rnd();

function polyCurve(pts, wStart, wEnd, steps) {
  const res = [], ws = [];
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const x = pts.length === 2
      ? pts[0][0] + (pts[1][0] - pts[0][0]) * t
      : (1 - t) * (1 - t) * pts[0][0] + 2 * (1 - t) * t * pts[1][0] + t * t * pts[2][0];
    const z = pts.length === 2
      ? pts[0][1] + (pts[1][1] - pts[0][1]) * t
      : (1 - t) * (1 - t) * pts[0][1] + 2 * (1 - t) * t * pts[1][1] + t * t * pts[2][1];
    res.push([+x.toFixed(2), +z.toFixed(2)]);
    ws.push(+(wStart + (wEnd - wStart) * t).toFixed(2));
  }
  return { pts: res, w: ws };
}

// Connecting cobblestone avenues matching Market tpRoad (114,-150), Market exit (46,-135), & Author West Roundabout (42,-196)
const ROADS = [
  { kind: 'south', ...polyCurve([[C.x, C.z + 18.0], [116.0, -155.0], [114.0, -148.0]], 8.4, 7.6, 10) },
  { kind: 'sw_spur', ...polyCurve([[106.0, -162.0], [72.0, -150.0], [45.0, -133.0]], 7.6, 7.8, 12) },
  { kind: 'west', ...polyCurve([[C.x - 18.0, C.z], [74.0, -184.0], [40.0, -196.0]], 8.0, 8.6, 12) },
  { kind: 'east', ...polyCurve([[C.x + 18.0, C.z], [156.0, -174.0]], 8.0, 9.0, 8) },
  { kind: 'north', ...polyCurve([[C.x, C.z - 18.0], [120.0, -214.0]], 7.6, 7.2, 8) },
];
const SQUARES = [
  { x: 112.0, z: -158.0, r: 9.0 },  // South forecourt in front of Kiosk & NPC
  { x: 158.0, z: -173.0, r: 9.5 },  // East freight/boiler workyard
];

const tpRoadJson = { C, zone: ZONE, roads: ROADS, squares: SQUARES };
fs.writeFileSync(ROADS_PATH, JSON.stringify(tpRoadJson, null, 2));
if (DRY) {
  console.log('[teleport] Dry pass -> wrote ' + path.relative(ROOT, ROADS_PATH));
  process.exit(0);
}

// ---- Piece lookup (TP kit + selected Market props for rich cohesion) ----
function findPiece(id) {
  if (MAN.pieces[id]) return MAN.pieces[id];
  if (MKT_MAN.pieces[id]) return MKT_MAN.pieces[id];
  return null;
}

const props = [];
const OCC = [];
const ROAD_OK = new Set();
const counts = {};

function rotXZ(lx, lz, th) {
  const c = Math.cos(th), s = Math.sin(th);
  return { x: lx * c + lz * s, z: -lx * s + lz * c };
}
function distSeg(px, pz, ax, az, bx, bz) {
  const vx = bx - ax, vz = bz - az;
  const t = Math.max(0, Math.min(1, ((px - ax) * vx + (pz - az) * vz) / (vx * vx + vz * vz || 1)));
  return Math.hypot(px - (ax + vx * t), pz - (az + vz * t));
}
const VIS = (() => {
  const f = path.join(__dirname, 'visible-cobble-tp.json');
  if (!fs.existsSync(f)) return null;
  const j = JSON.parse(fs.readFileSync(f, 'utf8'));
  j.buf = Buffer.from(j.data, 'base64');
  return j;
})();
const VIS_LIM = 0.12 * 255;
function visCobble(x, z) {
  if (!VIS) return 0;
  const i = Math.floor((x - VIS.x0) / VIS.cell), j = Math.floor((z - VIS.z0) / VIS.cell);
  if (i < 0 || j < 0 || i >= VIS.nx || j >= VIS.nz) return 0;
  return VIS.buf[j * VIS.nx + i];
}
function onRoad(x, z, pad) {
  const rCheck = Math.ceil(pad || 1);
  for (let dx = -rCheck; dx <= rCheck; dx++) {
    for (let dz = -rCheck; dz <= rCheck; dz++) {
      if (dx * dx + dz * dz <= rCheck * rCheck && visCobble(x + dx, z + dz) > VIS_LIM) return true;
    }
  }
  if (Math.hypot(x - C.x, z - C.z) < 20.5 + (pad || 0)) return true;
  for (const sq of SQUARES) if (Math.hypot(x - sq.x, z - sq.z) < sq.r + (pad || 0)) return true;
  for (const r of ROADS) {
    for (let i = 0; i < r.pts.length - 1; i++) {
      const w = (r.w[i] + r.w[i + 1]) * 0.5;
      if (distSeg(x, z, r.pts[i][0], r.pts[i][1], r.pts[i + 1][0], r.pts[i + 1][1]) < w * 0.5 + (pad || 0)) return true;
    }
  }
  return false;
}
function inPoly(poly, x, z) {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, zi] = poly[i], [xj, zj] = poly[j];
    if (((zi > z) !== (zj > z)) && (x < (xj - xi) * (z - zi) / ((zj - zi) || 1e-9) + xi)) c = !c;
  }
  return c;
}

// Track existing non-tp props near zone so we never overlap them
for (const p of (cur.customProps || [])) {
  if (!p || !p.position || p.meshType === 'collision_box') continue;
  if (/^tp_/.test(p.id || '')) continue;
  if (p.position.x > 30 && p.position.x < 210 && p.position.z > -250 && p.position.z < -115) {
    OCC.push({ x: p.position.x, z: p.position.z, r: p.isFoliage ? 1.6 : 4.2 });
  }
}

let _seq = 1;
function nextId(piece) {
  const n = (counts[piece] = (counts[piece] || 0) + 1);
  return 'tp_' + piece.replace(/^tp_/, '').replace(/^mkt_/, 'm_') + '_' + String(n).padStart(2, '0');
}

function groundArea(size, x, z, ry) {
  const hw = size[0] * 0.5, hd = size[2] * 0.5;
  const g = [];
  for (const [a, b] of [[0, 0], [1, 1], [1, -1], [-1, 1], [-1, -1], [1, 0], [-1, 0], [0, 1], [0, -1]]) {
    const o = rotXZ(a * hw, b * hd, ry);
    g.push(ground(x + o.x, z + o.z));
  }
  return { min: Math.min(...g), max: Math.max(...g), avg: g.reduce((s, v) => s + v, 0) / g.length };
}

function put(piece, x, z, ry, opt) {
  opt = opt || {};
  const m = findPiece(piece);
  if (!m) throw new Error('Piece not in manifest: ' + piece);
  const sc = opt.scale || { x: 1, y: 1, z: 1 };
  const size = [m.size[0] * sc.x, m.size[1] * sc.y, m.size[2] * sc.z];
  const md = piece.startsWith('tp_') ? meta(piece) : require(path.join(ROOT, 'scripts', 'market-square', 'market-meta.js')).meta(piece);
  const g = groundArea(size, x, z, ry);
  const G = opt.y != null ? opt.y : ((opt.ground === 'max' ? g.max : opt.ground === 'avg' ? g.avg : g.min) - (opt.sink || 0));
  const y = G + m.anchorShift[1] * sc.y;
  const id = nextId(piece);
  const obj = {
    id,
    name: md.nameRu,
    type: 'prop',
    meshType: 'glb',
    modelId: piece,
    modelFile: m.file,
    category: md.category,
    position: { x: +x.toFixed(3), y: +y.toFixed(3), z: +z.toFixed(3) },
    rotation: { x: 0, y: +ry.toFixed(5), z: 0 },
    scale: { x: +sc.x.toFixed(4), y: +sc.y.toFixed(4), z: +sc.z.toFixed(4) },
    instanced: m.instanced !== false,
    distClass: md.distClass || 'prop',
    drawDist: m.drawDist || 220,
    lodDist: m.lodDist || [35, 90],
  };
  if (m.shadow === false) obj.castShadow = false;
  const cols = opt.noCollision ? [] : (m.colliders || []);
  if (cols.length === 1 && !md.multiCollider) {
    const c = cols[0];
    obj.collision = true;
    obj.collisionShape = c.shape || md.shape || 'box';
    obj.collisionSize = { x: +(c.w * sc.x).toFixed(3), y: +(c.h * sc.y).toFixed(3), z: +(c.d * sc.z).toFixed(3) };
    obj.collisionOffset = { x: +(c.x * sc.x).toFixed(3), y: +(c.y0 * sc.y).toFixed(3), z: +(c.z * sc.z).toFixed(3) };
    if (c.walkable) obj.walkable = true;
  } else {
    obj.collision = false;
  }
  props.push(obj);
  if (opt.roadOk) ROAD_OK.add(id);

  if (cols.length > 1 || (cols.length === 1 && md.multiCollider)) {
    cols.forEach((c, idx) => {
      const o = rotXZ(c.x * sc.x, c.z * sc.z, ry);
      const colObj = {
        id: id + '_col' + (idx + 1),
        name: 'Коллизия: ' + md.nameRu,
        type: 'prop',
        meshType: 'collision_box',
        position: { x: +(x + o.x).toFixed(3), y: +(y + c.y0 * sc.y).toFixed(3), z: +(z + o.z).toFixed(3) },
        rotation: { x: 0, y: +ry.toFixed(5), z: 0 },
        scale: { x: 1, y: 1, z: 1 },
        collision: true,
        collisionShape: c.shape || 'box',
        collisionSize: { x: +(c.w * sc.x).toFixed(3), y: +(c.h * sc.y).toFixed(3), z: +(c.d * sc.z).toFixed(3) },
        collisionOffset: { x: 0, y: 0, z: 0 },
      };
      if (c.walkable) colObj.walkable = true;
      props.push(colObj);
    });
  }
  if (!opt.noOcc) {
    OCC.push({ x, z, r: Math.max(size[0], size[2]) * 0.45 });
  }
  return obj;
}

// ============================================================
//  1. Central Turntable Plaza & Steam Spider Walker
// ============================================================
// Compute plaza deck elevation: sits cleanly above highest edge point under r=15m (~79.6m -> Y_plaza=79.72m)
let maxDeckG = -Infinity, minDeckG = Infinity;
for (let a = 0; a < 16; a++) {
  const th = (2 * Math.PI * a) / 16;
  const gx = ground(C.x + 15.0 * Math.cos(th), C.z + 15.0 * Math.sin(th));
  maxDeckG = Math.max(maxDeckG, gx);
  minDeckG = Math.min(minDeckG, gx);
}
const Y_PLAZA = +(Math.max(maxDeckG + 0.14, ground(C.x, C.z) + 0.45)).toFixed(3);
console.log('[teleport] Plaza center=(%s,%s) terrain=[%s..%s] -> deck Y_PLAZA=%s',
  C.x, C.z, minDeckG.toFixed(2), maxDeckG.toFixed(2), Y_PLAZA.toFixed(3));

const tpPlazaObj = put('tp_plaza', C.x, C.z, 0.0, { y: Y_PLAZA, roadOk: true, noOcc: true, noCollision: true });
// Partition the turntable deck collider around the Spider Walker staircase footprint so
// unmodified PropsCollision.standYAt never sees two overlapping walkable surfaces at the stairs.
{
  const h = 2.30, y0 = Y_PLAZA - h;
  const sp = MAN.pieces.tp_spider_walker;
  const fLow = sp.colliders[17]; // lowest step center
  const fMid = sp.colliders[9];  // landing
  const sx0 = fMid.x - fMid.w * 0.5;
  const sx1 = fMid.x + fMid.w * 0.5;
  const sz0 = fMid.z - fMid.d * 0.5;
  const sz1 = fLow.z + fLow.d * 0.5;
  const deck = sp.colliders[8];
  const ux0 = deck.x + deck.w * 0.5;
  const uz0 = fMid.z - fMid.d * 0.5;
  const uz1 = fMid.z + fMid.d * 0.5;
  // Build non-overlapping rectangles covering [-14.8..+14.8] x [-14.8..+14.8] minus the staircase cutout
  const slabs = [
    [-14.8, ux0, -14.8, 14.8],      // West + central main half under spider hull & legs
    [ux0, 14.8, -14.8, sz0],        // North-East sector
    [ux0, sx0, uz1, 14.8],          // Under/south of upper flight
    [sx0, 14.8, sz1, 14.8],         // South-East approach directly before Step #17
    [sx1, 14.8, sz0, sz1],          // East rim beyond staircase
  ];
  slabs.forEach(([x0, x1, z0, z1], idx) => {
    props.push({
      id: 'tp_plaza_deck_' + (idx + 1),
      name: 'Коллизия: Палуба площади телепорта',
      type: 'prop', meshType: 'collision_box',
      position: { x: +(C.x + (x0 + x1) * 0.5).toFixed(3), y: +y0.toFixed(3), z: +(C.z + (z0 + z1) * 0.5).toFixed(3) },
      rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
      collision: true, collisionShape: 'box',
      collisionSize: { x: +(x1 - x0).toFixed(3), y: h, z: +(z1 - z0).toFixed(3) },
      collisionOffset: { x: 0, y: 0, z: 0 }, walkable: true,
    });
  });
}
// Dynamically emit walkable ramp step colliders ONLY where step top sits at or above terrain,
// preventing buried ramp steps on higher South ground from trapping geo.standY below dirt.
const rampSpec = MAN.pieces.tp_plaza && MAN.pieces.tp_plaza.ramps;
if (rampSpec) {
  let rampCols = 0;
  for (const ang of rampSpec.dirs) {
    const ca = Math.cos(ang), sa = Math.sin(ang);
    for (let s = 0; s < rampSpec.steps; s++) {
      const rC = rampSpec.r0 + (s + 0.5) * rampSpec.run;
      const topY = Y_PLAZA - (s + 1) * rampSpec.drop;
      const wx = C.x + rC * ca, wz = C.z - rC * sa;
      const wStep = rampSpec.w0 + s * rampSpec.dw;
      let gMax = ground(wx, wz);
      for (const off of [-0.35, 0.35]) {
        const tx = wx + (Math.abs(ca) < 0.5 ? off * wStep : 0);
        const tz = wz + (Math.abs(ca) >= 0.5 ? off * wStep : 0);
        gMax = Math.max(gMax, ground(tx, tz));
      }
      if (topY < gMax - 0.01) continue;
      const h = 0.50;
      props.push({
        id: 'tp_plaza_rstep_' + (++rampCols),
        name: 'Коллизия: Пандус площади телепорта',
        type: 'prop',
        meshType: 'collision_box',
        position: { x: +wx.toFixed(3), y: +(topY - h).toFixed(3), z: +wz.toFixed(3) },
        rotation: { x: 0, y: 0, z: 0 },
        scale: { x: 1, y: 1, z: 1 },
        collision: true,
        collisionShape: 'box',
        collisionSize: {
          x: +(Math.abs(ca) > 0.7 ? rampSpec.run + 0.18 : wStep).toFixed(3),
          y: h,
          z: +(Math.abs(ca) > 0.7 ? wStep : rampSpec.run + 0.18).toFixed(3),
        },
        collisionOffset: { x: 0, y: 0, z: 0 },
        walkable: true,
      });
    }
  }
}
put('tp_spider_walker', C.x, C.z, 0.0, { y: Y_PLAZA + 0.02, roadOk: true, noOcc: true });

// Chain bollards along circular stone curb in the 4 quadrant arcs (between N/S/E/W ramp gaps!)
for (let q = 0; q < 4; q++) {
  const baseDeg = q * 90;
  for (const offDeg of [26, 45, 64]) {
    const a = (baseDeg + offDeg) * Math.PI / 180;
    const r = 14.55;
    const bx = C.x + r * Math.cos(a), bz = C.z + r * Math.sin(a);
    // Align chord tangent to circle: Three.js local +X runs along bollard span!
    const ry = -a + Math.PI / 2;
    put('tp_bollard_chain', bx, bz, ry, { y: Y_PLAZA, roadOk: true, noOcc: true });
  }
  // Forged plaza streetlamps flanking each quadrant entrance facing inward!
  for (const lOff of [19, 71]) {
    const a = (baseDeg + lOff) * Math.PI / 180;
    const r = 14.25;
    const lx = C.x + r * Math.cos(a), lz = C.z + r * Math.sin(a);
    const ry = Math.atan2(C.x - lx, C.z - lz);
    put('tp_lantern', lx, lz, ry, { y: Y_PLAZA, roadOk: true, noOcc: true });
  }
  // 4 towering Ether Resonance Pylons around turntable diagonals (r = 18.8m on ground!)
  const pa = (baseDeg + 45) * Math.PI / 180;
  const px = C.x + 18.8 * Math.cos(pa), pz = C.z + 18.8 * Math.sin(pa);
  put('tp_beacon_pylon', px, pz, Math.atan2(C.x - px, C.z - pz), { ground: 'min', sink: 0.05, roadOk: true });
}

// ============================================================
//  2. Arrival Gateways, Kiosk, Notice Board & Corridor Lamps
// ============================================================
put('tp_gate_arch', 115.6, -150.5, 0.14, { ground: 'min', sink: 0.05, roadOk: true });
put('tp_gate_arch', 86.0, -181.5, Math.PI * 0.5 + 0.15, { ground: 'min', sink: 0.05, roadOk: true });

// Chrono-Dispatch Ticket Booth & Notice Board on South forecourt (flanking incoming tpRoad!)
put('tp_dispatcher_booth', 105.8, -158.0, 0.78, { ground: 'avg', sink: 0.05, roadOk: true });
put('tp_notice_board', 128.2, -160.2, -0.75, { ground: 'avg', sink: 0.02, roadOk: true });

// ============================================================
//  3. Flanking Half-Timber Steampunk Station Halls, Steam Conduits & Workyard
// ============================================================
put('tp_station_house', 90.0, -201.0, Math.atan2(C.x - 90.0, C.z - (-201.0)), { ground: 'min', sink: 0.08 });   // NW Transit Hall facing SE plaza
put('tp_station_house', 148.5, -198.5, Math.atan2(C.x - 148.5, C.z - (-198.5)), { ground: 'min', sink: 0.08 }); // NE Freight & Boiler House facing SW plaza
put('tp_station_house', 152.0, -154.0, Math.atan2(C.x - 152.0, C.z - (-154.0)), { ground: 'min', sink: 0.08 }); // SE Dispatcher Barracks facing NW

// Modular market cottages along West/East outer village blocks for rich skyline
put('mkt_house_red', 86.0, -138.0, 2.35, { ground: 'min', sink: 0.08 });
put('mkt_house_blue', 173.5, -184.0, -1.55, { ground: 'min', sink: 0.08 });
put('mkt_house_green', 69.0, -170.0, 1.45, { ground: 'min', sink: 0.08 });

// Industrial freight crane, boilers & dual steam pipelines feeding turntable
put('tp_cargo_crane', 158.5, -181.5, -1.25, { ground: 'avg', sink: 0.05, roadOk: true });
put('mkt_steam_boiler', 144.5, -186.5, -1.25, { ground: 'avg', sink: 0.05, roadOk: true });
put('tp_steam_conduit', 103.5, -192.5, -0.78, { ground: 'min', sink: 0.05, roadOk: true });
put('tp_steam_conduit', 139.0, -183.5, 0.25, { ground: 'min', sink: 0.05, roadOk: true });

// Luggage trolleys, crates, barrels & benches around boarding gates (matches Image 1 activity!)
put('tp_luggage_cart', 126.8, -166.2, 0.35, { y: Y_PLAZA, roadOk: true });  // well clear of spider stair mouth (122.85, -173.45)
put('tp_luggage_cart', 109.5, -163.2, -0.85, { y: Y_PLAZA, roadOk: true });
put('tp_luggage_cart', 149.0, -173.5, 1.15, { ground: 'avg', sink: 0.02, roadOk: true });

put('mkt_bench', 104.2, -171.5, 1.10, { y: Y_PLAZA, roadOk: true });
put('mkt_bench', 104.2, -184.5, 2.05, { y: Y_PLAZA, roadOk: true });
put('mkt_bench', 131.8, -184.5, -2.05, { y: Y_PLAZA, roadOk: true });
put('mkt_bench', 112.5, -155.8, 0.32, { ground: 'avg', sink: 0.02, roadOk: true });

for (const [cx, cz, ry] of [
  [162.0, -171.5, 0.4], [164.0, -174.5, 1.2], [154.0, -189.0, -0.4],
  [97.5, -194.5, 0.8], [139.5, -196.5, -0.6], [100.5, -155.5, 0.2],
]) {
  put('mkt_crates_stack', cx, cz, ry, { ground: 'avg', sink: 0.03, roadOk: true });
  put('mkt_barrel', cx + 1.8, cz - 0.9, ry + 0.5, { ground: 'avg', sink: 0.03, roadOk: true });
  put('mkt_sacks', cx - 1.5, cz + 1.1, ry - 0.3, { ground: 'avg', sink: 0.03, roadOk: true });
}
put('mkt_handcart', 68.5, -149.5, 0.65, { ground: 'avg', sink: 0.02, roadOk: true });
put('mkt_banner', 110.2, -151.0, 0.14, { ground: 'avg', sink: 0.02, roadOk: true });
put('mkt_banner', 121.0, -150.0, 0.14, { ground: 'avg', sink: 0.02, roadOk: true });

// Streetlamps lining South, West, and North cobblestone avenues
for (const [lx, lz] of [
  [109.5, -146.0], [120.5, -145.5], [96.0, -174.5], [76.5, -188.5],
  [58.5, -188.0], [112.5, -209.5], [124.5, -209.5], [64.0, -141.0],
]) {
  put('tp_lantern', lx, lz, Math.atan2(C.x - lx, C.z - lz), { ground: 'avg', sink: 0.02, roadOk: true });
}

// ============================================================
//  4. Perimeter Foliage & Gardens (strictly off painted cobble!)
// ============================================================
const PL = require(path.join(ROOT, 'client', 'js', 'props-library-data.js'));

let foliageAdded = 0;
function putFol(modelId, x, z, multRange) {
  const lib = PL.getById(modelId);
  if (!lib) throw new Error('Missing foliage model in PropsLibrary: ' + modelId);
  const tree = /^tree/.test(modelId);
  const cls = tree ? 'tree' : (/bush/.test(modelId) ? 'bush' : 'flower');
  if (!inPoly(ZONE, x, z) || onRoad(x, z, cls === 'tree' ? 2.2 : 1.0)) return false;
  const occR = cls === 'tree' ? 2.4 : (cls === 'bush' ? 0.95 : 0.45);
  for (const o of OCC) if (Math.hypot(x - o.x, z - o.z) < o.r + occR) return false;
  const g = ground(x, z);
  const baseScale = typeof lib.defaultScale === 'number' && lib.defaultScale > 0 ? lib.defaultScale : 0.03;
  const s = +(baseScale * rr(multRange[0], multRange[1])).toFixed(5);
  const id = 'tp_fol_' + modelId + '_' + String(++foliageAdded).padStart(2, '0');
  props.push({
    id,
    name: lib.nameRu || modelId,
    type: 'prop',
    meshType: 'fbx',
    isFoliage: true,
    modelId,
    modelFile: lib.file || (modelId + '.fbx'),
    category: lib.category || (tree ? 'trees' : 'bushes'),
    position: { x: +x.toFixed(3), y: +(g - (tree ? 0.15 : 0.02)).toFixed(3), z: +z.toFixed(3) },
    rotation: { x: 0, y: +(rr(0, Math.PI * 2)).toFixed(4), z: 0 },
    scale: { x: s, y: s, z: s },
    collision: tree,
    instanced: true,
    distClass: tree ? 'tree' : 'doodad',
  });
  if (cls !== 'flower') OCC.push({ x, z, r: occR });
  return true;
}

const TREES = ['tree066', 'tree069', 'tree071', 'tree074'];
const BUSHES = ['retro_bush3_spring3', 'retro_bush4_spring1', 'retro_bush8_summer', 'bush04'];
const FLOWERS = ['matted_pratia_d', 'matted_pratia_f', 'matted_pratia_g', 'field_poppy_f', 'grass03'];

// Perimeter garden groves around NE/NW/SW/SE green fringes (proper defaultScale in cm->m!)
for (let i = 0; i < 48; i++) {
  const ang = (2 * Math.PI * i) / 48 + rr(-0.06, 0.06);
  const rad = rr(27.5, 55.0);
  const x = C.x + rad * Math.cos(ang), z = C.z + rad * Math.sin(ang);
  const tr = TREES[i % TREES.length];
  if (putFol(tr, x, z, [0.85, 1.15])) {
    for (let b = 0; b < 2; b++) {
      putFol(BUSHES[(i + b) % BUSHES.length], x + rr(-3.2, 3.2), z + rr(-3.2, 3.2), [0.8, 1.1]);
    }
    for (let fl = 0; fl < 3; fl++) {
      putFol(FLOWERS[(i + fl) % FLOWERS.length], x + rr(-3.8, 3.8), z + rr(-3.8, 3.8), [0.9, 1.25]);
    }
  }
}

// Check props vs painted cobble via paint_tp.py --check
if (!FORCE) {
  const checkItems = [];
  for (const p of props) {
    if (p.meshType === 'collision_box' || ROAD_OK.has(p.id)) continue;
    const m = findPiece(p.modelId);
    const w = m ? m.size[0] * p.scale.x * 0.90 : 1.5;
    const d = m ? m.size[2] * p.scale.z * 0.90 : 1.5;
    checkItems.push({ id: p.id, x: p.position.x, z: p.position.z, ry: p.rotation.y, w, d });
  }
  const tmp = path.join(require('os').tmpdir(), 'tp-check-' + process.pid + '.json');
  fs.writeFileSync(tmp, JSON.stringify({ items: checkItems }));
  const chk = spawnSync('python', [path.join(__dirname, 'paint_tp.py'), '--check', tmp], { encoding: 'utf8' });
  try { fs.unlinkSync(tmp); } catch (_) {}
  process.stdout.write(chk.stdout || '');
  process.stderr.write(chk.stderr || '');
  if (chk.status !== 0) {
    console.error('[teleport] ! Cobble overlap check failed; pass --force to ignore.');
    process.exit(chk.status || 2);
  }
}

// Save NPC spot & Plaza telemetry
const npcWorld = { x: 110.2, z: -160.2, y: +ground(110.2, -160.2).toFixed(3) };
npcWorld.np = [
  +((npcWorld.x - WB.minX) / WW).toFixed(6),
  +((npcWorld.z - WB.minZ) / WH).toFixed(6),
];
tpRoadJson.plazaY = Y_PLAZA;
tpRoadJson.npc = npcWorld;
fs.writeFileSync(ROADS_PATH, JSON.stringify(tpRoadJson, null, 2));

// Write editor-overrides.json + bake world.json (preserving ALL non-tp_* props cleanly!)
const isOurs = (p) => p && typeof p.id === 'string' && /^tp_/.test(p.id);
const kept = (cur.customProps || []).filter((p) => !isOurs(p));
const removedOurs = (cur.customProps || []).filter(isOurs).length;
const saved = writer.writeEditorOverridesFiles({ customProps: kept.concat(props) }, { baseRev: cur.rev | 0 });
console.log('[teleport] Wrote editor-overrides rev %d: replaced %d, added %d props (foliage=%d, NPC at [%s, %s])',
  saved.rev, removedOurs, props.length, foliageAdded, npcWorld.np[0], npcWorld.np[1]);

const Bake = require(path.join(ROOT, 'scripts', 'bake-world.js'));
const distWorld = path.join(ROOT, 'dist', 'client', 'data', 'world.json');
const baked = Bake.bakeToDisk({ extra: fs.existsSync(path.dirname(distWorld)) ? [distWorld] : [] });
console.log('[teleport] Baked world rev %d (%.1f KB) -> %s', baked.rev, baked.bytes / 1024, baked.written.join(', '));
