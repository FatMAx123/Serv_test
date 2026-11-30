// ============================================================
//  TESTS / TELEPORT-ZONE.TEST.JS
//  Verifies Teleport Master Zone ("Мастер ТП") production assets:
//    - 12 Blender Draco GLB models on disk with strict 3-LOD nodes (<node>, _LOD1, _LOD2)
//    - Valid PBR WebP atlases & texture dictionary registration
//    - PropsLibrary registration (instanced, madeBy: 'claude', fx steam emitters)
//    - Teleport Master NPC (tp_master_kron) + i18n keys
//    - Server step physics (shared/geo.js): walking up South & West ramps onto tp_plaza
//      and climbing BOTH flights of tp_spider_walker boarding stairs to passenger deck & back!
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const MAN = require(path.join(ROOT, 'scripts', 'teleport-zone', 'tp-manifest.json')).pieces;
const ROADS = require(path.join(ROOT, 'scripts', 'teleport-zone', 'tp-roads.json'));

function parseGlbJson(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.readUInt32LE(0) !== 0x46546C67) {
    throw new Error('Invalid GLB magic in ' + filePath);
  }
  const jsonLen = buf.readUInt32LE(12);
  return JSON.parse(buf.slice(20, 20 + jsonLen).toString('utf8'));
}

module.exports = function (t) {
  t.suite('зона мастера телепорта: модели, LOD, Draco, атласы');

  const pieceIds = Object.keys(MAN);
  t.eq(pieceIds.length, 12, '12 bespoke models in tp-manifest.json');

  let totalGlbBytes = 0;
  for (const id of pieceIds) {
    const m = MAN[id];
    const glbPath = path.join(ROOT, 'client', 'assets', 'props', m.file);
    t.ok(fs.existsSync(glbPath), id + ' GLB file exists');
    totalGlbBytes += fs.statSync(glbPath).size;

    const gltf = parseGlbJson(glbPath);
    const usedExt = gltf.extensionsUsed || [];
    t.ok(usedExt.includes('KHR_draco_mesh_compression'), id + ' uses Draco mesh compression');

    t.eq(m.lods, [0, 1, 2], id + ' preserves all 3 LOD levels [0,1,2]', JSON.stringify(m.tris));
    t.ok(m.tris[1] <= 0.70 * m.tris[0] && m.tris[2] <= 0.70 * m.tris[1],
      id + ' enforces >=30% poly reduction per LOD tier', JSON.stringify(m.tris));

    const names = new Set((gltf.nodes || []).map((n) => n && n.name).filter(Boolean));
    t.ok(names.has(id) && names.has(id + '_LOD1') && names.has(id + '_LOD2'),
      id + ' exports base + _LOD1 + _LOD2 nodes', Array.from(names).join(','));
  }

  const archTex = path.join(ROOT, 'client', 'assets', 'props', 'textures', 'tp_arch_atlas.webp');
  const mechTex = path.join(ROOT, 'client', 'assets', 'props', 'textures', 'tp_mech_atlas.webp');
  t.ok(fs.existsSync(archTex) && fs.existsSync(mechTex), 'tp_arch_atlas.webp and tp_mech_atlas.webp exist');
  const texBytes = fs.statSync(archTex).size + fs.statSync(mechTex).size;
  t.ok(totalGlbBytes + texBytes < 1024 * 1024,
    'Total Teleport Zone assets under 1 MB budget', ((totalGlbBytes + texBytes) / 1024).toFixed(0) + ' KB');

  const texDict = fs.readFileSync(path.join(ROOT, 'client', 'js', 'prop-textures-data.js'), 'utf8');
  t.ok(texDict.includes('["tp_arch_atlas", "tp_arch_atlas.webp"]') && texDict.includes('["tp_mech_atlas", "tp_mech_atlas.webp"]'),
    'tp_arch_atlas & tp_mech_atlas registered in prop-textures-data.js');

  const L = require(path.join(ROOT, 'client', 'js', 'props-library-data.js'));
  for (const id of pieceIds) {
    const e = L.getById(id);
    t.ok(!!e && e.instanced === true && e.madeBy === 'claude', id + ' registered in PropsLibrary as instanced');
  }
  t.ok((L.getById('tp_spider_walker').fx || []).filter((f) => f.t === 'steam').length === 2,
    'tp_spider_walker has 2 steam exhaust plumes');

  t.suite('зона мастера телепорта: NPC и локализация');
  const NPCS = require(path.join(ROOT, 'shared', 'npc-services.js'));
  const kron = NPCS.getNpc('tp_master_kron');
  t.ok(!!kron && kron.type === 'teleport', 'tp_master_kron registered as teleport NPC');
  t.ok(NPCS.teleportPoints('tp_master_kron').length >= 5, 'tp_master_kron offers teleport network destinations');
  const i18n = fs.readFileSync(path.join(ROOT, 'client', 'js', 'i18n.js'), 'utf8');
  t.ok(i18n.includes('npc_tp_master_kron_name:') && i18n.includes('Teleport Master Kronos'),
    'tp_master_kron localized in RU and EN');

  t.suite('зона мастера телепорта: проходимость площади и трапа шагохода (geo.js)');
  const g = globalThis;
  if (!g.window) g.window = g;
  if (!g.TerrainData) {
    new Function('window', fs.readFileSync(path.join(ROOT, 'client', 'js', 'terrain-data.js'), 'utf8'))(g.window);
    g.TerrainData = g.window.TerrainData;
  }
  const TH = require(path.join(ROOT, 'client', 'js', 'terrain-height.js'));
  const PC = require(path.join(ROOT, 'client', 'js', 'props-collision.js'));
  const prevWM = g.WorldMetrics;

  // Instantiate tp_plaza and tp_spider_walker colliders identically to layout_tp.js
  const C = ROADS.C;
  const YP = ROADS.plazaY;
  const props = [];
  function spawnPiece(id, x, z, yGround) {
    const m = MAN[id];
    const y = yGround + m.anchorShift[1];
    m.colliders.forEach((col, i) => {
      const p = {
        id: id + '_tcol_' + i,
        modelId: id,
        type: 'prop',
        meshType: 'collision_box',
        position: { x: x + col.x, y: y + col.y0, z: z + col.z },
        rotation: { x: 0, y: 0, z: 0 },
        scale: { x: 1, y: 1, z: 1 },
        collision: true,
        collisionShape: col.shape || 'box',
        collisionSize: { x: col.w, y: col.h, z: col.d },
        collisionOffset: { x: 0, y: 0, z: 0 },
      };
      if (col.walkable) p.walkable = true;
      props.push(p);
    });
  }
  // Partition tp_plaza deck identically to layout_tp.js (leaving staircase footprint cutout free!)
  {
    const h = 2.30, y0 = YP - h;
    const sp = MAN.tp_spider_walker;
    const fLow = sp.colliders[17], fMid = sp.colliders[9], deck = sp.colliders[8];
    const sx0 = fMid.x - fMid.w * 0.5, sx1 = fMid.x + fMid.w * 0.5;
    const sz0 = fMid.z - fMid.d * 0.5, sz1 = fLow.z + fLow.d * 0.5;
    const ux0 = deck.x + deck.w * 0.5, uz1 = fMid.z + fMid.d * 0.5;
    [
      [-14.8, ux0, -14.8, 14.8],
      [ux0, 14.8, -14.8, sz0],
      [ux0, sx0, uz1, 14.8],
      [sx0, 14.8, sz1, 14.8],
      [sx1, 14.8, sz0, sz1],
    ].forEach(([x0, x1, z0, z1], idx) => {
      props.push({
        id: 'tp_plaza_deck_' + idx, modelId: 'tp_plaza', type: 'prop', meshType: 'collision_box',
        position: { x: C.x + (x0 + x1) * 0.5, y: y0, z: C.z + (z0 + z1) * 0.5 },
        rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
        collision: true, collisionShape: 'box',
        collisionSize: { x: x1 - x0, y: h, z: z1 - z0 },
        collisionOffset: { x: 0, y: 0, z: 0 }, walkable: true,
      });
    });
  }
  const rampSpec = MAN.tp_plaza.ramps;
  if (rampSpec) {
    let rc = 0;
    for (const ang of rampSpec.dirs) {
      const ca = Math.cos(ang), sa = Math.sin(ang);
      for (let s = 0; s < rampSpec.steps; s++) {
        const rC = rampSpec.r0 + (s + 0.5) * rampSpec.run;
        const topY = YP - (s + 1) * rampSpec.drop;
        const wx = C.x + rC * ca, wz = C.z - rC * sa;
        const wStep = rampSpec.w0 + s * rampSpec.dw;
        const gMax = Math.max(
          TH.groundY(wx, wz, 600, 1200),
          TH.groundY(wx + (Math.abs(ca) < 0.5 ? 0.35 * wStep : 0), wz + (Math.abs(ca) >= 0.5 ? 0.35 * wStep : 0), 600, 1200),
          TH.groundY(wx - (Math.abs(ca) < 0.5 ? 0.35 * wStep : 0), wz - (Math.abs(ca) >= 0.5 ? 0.35 * wStep : 0), 600, 1200)
        );
        if (topY < gMax - 0.01) continue;
        props.push({
          id: 'tp_plaza_rstep_' + (++rc), modelId: 'tp_plaza', type: 'prop', meshType: 'collision_box',
          position: { x: wx, y: topY - 0.5, z: wz }, rotation: { x: 0, y: 0, z: 0 }, scale: { x: 1, y: 1, z: 1 },
          collision: true, collisionShape: 'box',
          collisionSize: { x: Math.abs(ca) > 0.7 ? rampSpec.run + 0.18 : wStep, y: 0.5, z: Math.abs(ca) > 0.7 ? wStep : rampSpec.run + 0.18 },
          collisionOffset: { x: 0, y: 0, z: 0 }, walkable: true,
        });
      }
    }
  }
  spawnPiece('tp_spider_walker', C.x, C.z, YP + 0.02);

  g.WorldMetrics = { CUSTOM_PROPS: props };
  PC.invalidate && PC.invalidate();
  delete require.cache[require.resolve(path.join(ROOT, 'shared', 'geo.js'))];
  const GEO = require(path.join(ROOT, 'shared', 'geo.js'));
  GEO.bind({ TerrainData: g.TerrainData, TerrainHeight: TH, PropsCollision: PC });

  function walkWaypoints(pts, startPt, stepLen, startY) {
    let cur = { x: startPt[0], z: startPt[1], y: startY != null ? startY : GEO.standY(startPt[0], startPt[1]) };
    for (const wp of pts) {
      for (let i = 0; i < 600; i++) {
        const dx = wp[0] - cur.x, dz = wp[1] - cur.z, d = Math.hypot(dx, dz);
        if (d < 0.05) break;
        const st = Math.min(d, stepLen || 0.14);
        const r = GEO.moveAlong(cur.x, cur.z, cur.x + dx / d * st, cur.z + dz / d * st, cur.y);
        cur = { x: r.x, z: r.z, y: r.y };
        if (r.blocked) return { blocked: true, cur, wp };
      }
    }
    return { blocked: false, cur };
  }

  // Test climbing from South gate -> South ramp -> Plaza deck -> Stair lower flight -> Landing -> Upper flight -> Deck
  const stC = MAN.tp_spider_walker.colliders[9]; // mid landing center
  const deckC = MAN.tp_spider_walker.colliders[8]; // upper deck center
  const footC = MAN.tp_spider_walker.colliders[17]; // lowest step center
  const southStart = [C.x, C.z + 23.0];
  const onPlazaSouth = [C.x, C.z + 12.0];
  const approachStair = [C.x + footC.x, C.z + 11.0];
  const stairFoot = [C.x + footC.x, C.z + footC.z + 0.5];
  const stairLanding = [C.x + stC.x, C.z + stC.z];
  const upperDeckEntry = [C.x + deckC.x + 0.8, C.z + stC.z];
  const atHelm = [C.x + deckC.x - 0.2, C.z + deckC.z + 0.8];

  for (const sl of [0.14, 0.42]) {
    const up = walkWaypoints([onPlazaSouth, approachStair, stairFoot, stairLanding, upperDeckEntry, atHelm], southStart, sl);
    t.eq(up.blocked, false, 'walk from South road up ramp & both spider flights to helm (step=' + sl + ')',
      up.blocked && ('blocked near ' + up.wp + ' at y=' + up.cur.y.toFixed(2) + ' xz=' + up.cur.x.toFixed(2) + ',' + up.cur.z.toFixed(2)));
    t.ok(up.cur.y > YP + 3.6, 'player standing cleanly on upper passenger deck', up.cur.y.toFixed(2) + ' > ' + (YP + 3.6).toFixed(2));

    const down = walkWaypoints([upperDeckEntry, stairLanding, stairFoot, approachStair, onPlazaSouth, southStart], [up.cur.x, up.cur.z], sl, up.cur.y);
    t.eq(down.blocked, false, 'walk back down spider stairs & South plaza ramp to street (step=' + sl + ')',
      down.blocked && ('blocked near ' + down.wp + ' at y=' + down.cur.y.toFixed(2) + ' xz=' + down.cur.x.toFixed(2) + ',' + down.cur.z.toFixed(2)));
  }

  // Also test West ramp entry from West Boulevard
  const westUp = walkWaypoints([[C.x - 12.0, C.z]], [C.x - 23.5, C.z], 0.25);
  t.eq(westUp.blocked, false, 'walk up West boulevard ramp onto turntable deck');
  t.ok(Math.abs(westUp.cur.y - YP) < 0.2, 'West ramp lands cleanly at turntable YP', westUp.cur.y.toFixed(2));

  g.WorldMetrics = prevWM;
  PC.invalidate && PC.invalidate();
};
