#!/usr/bin/env node
// ============================================================
//  SCRIPTS / TELEPORT-ZONE / REGISTER_TP.JS
//  Registers all tp_* models from tp-manifest.json into:
//    - client/js/props-library-data.js  (between TP_BEGIN..TP_END markers)
//    - client/js/prop-textures-data.js  (tp_arch_atlas, tp_mech_atlas)
//
//  Run: node scripts/teleport-zone/register_tp.js
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');
const { meta } = require('./tp-meta');

const ROOT = path.join(__dirname, '..', '..');
const MAN = JSON.parse(fs.readFileSync(path.join(__dirname, 'tp-manifest.json'), 'utf8'));
const LIB_PATH = path.join(ROOT, 'client', 'js', 'props-library-data.js');
const TEX_PATH = path.join(ROOT, 'client', 'js', 'prop-textures-data.js');

const TP_BEGIN = '    // Зона Мастера Телепорта (scripts/teleport-zone/): шагоход «Паук», поворотная площадь, вокзал, пилоны, декор.';
const TP_END = '    // /Зона Мастера Телепорта';
const OPT_MARKER = '    // Территория операторов: кит руин';

function makeEntry(id, m) {
  const md = meta(id);
  const cols = m.colliders || [];
  const c0 = cols[0] || {};
  const e = {
    id,
    nameRu: md.nameRu,
    nameEn: md.nameEn,
    category: md.category,
    file: m.file,
    format: 'glb',
    defaultScale: 1,
    estimatedHeight: m.size ? m.size[1] : 2.0,
    instanced: m.instanced !== false,
    distClass: md.distClass || 'prop',
    drawDist: m.drawDist || 220,
    lodDist: m.lodDist || [35, 90],
  };
  if (m.shadow === false) e.castShadow = false;
  if (Array.isArray(m.fx) && m.fx.length) e.fx = m.fx;
  if (cols.length === 1 && !md.multiCollider) {
    e.collision = true;
    e.collisionShape = c0.shape || md.shape || 'box';
    e.collisionSize = { x: c0.w, y: c0.h, z: c0.d };
    e.collisionOffset = { x: c0.x || 0, y: c0.y0 || 0, z: c0.z || 0 };
  } else {
    e.collision = false;
  }
  e.madeBy = 'claude';
  e.tags = ['мастер тп', 'телепорт', 'teleport hub', 'стимпанк', 'steampunk', 'glb', 'instanced', id,
    String(e.nameRu).toLowerCase(), String(e.nameEn).toLowerCase(), 'claude', 'blender']
    .concat(md.tags || []);
  return e;
}

const ids = Object.keys(MAN.pieces);
const entries = ids.map((id) => makeEntry(id, MAN.pieces[id]));
const body = entries.map((e) => '    ' + JSON.stringify(e, null, 2).split('\n').join('\n    ')).join(',\n');
const block = TP_BEGIN + '\n' + body + ',\n' + TP_END + '\n';

let src = fs.readFileSync(LIB_PATH, 'utf8');
const EOL = src.includes('\r\n') ? '\r\n' : '\n';
const blockEol = block.split('\n').join(EOL);
const b = src.indexOf(TP_BEGIN);
if (b >= 0) {
  const e = src.indexOf(TP_END, b);
  if (e < 0) throw new Error('Missing TP_END marker in props-library-data.js');
  const eEnd = src.indexOf('\n', e) + 1;
  src = src.slice(0, b) + blockEol + src.slice(eEnd);
} else {
  const o = src.indexOf(OPT_MARKER);
  if (o < 0) throw new Error('Missing OPT_MARKER in props-library-data.js');
  src = src.slice(0, o) + blockEol + src.slice(o);
}
fs.writeFileSync(LIB_PATH, src, 'utf8');
console.log('[teleport-zone] Registered ' + entries.length + ' GLB models -> client/js/props-library-data.js');

let tex = fs.readFileSync(TEX_PATH, 'utf8');
if (!tex.includes('["tp_arch_atlas", "tp_arch_atlas.webp"]')) {
  const at = tex.indexOf('["mkt_atlas.webp", "mkt_atlas.webp"],');
  if (at < 0) throw new Error('Cannot find mkt_atlas anchor in prop-textures-data.js');
  const eol = tex.includes('\r\n') ? '\r\n' : '\n';
  const lineEnd = tex.indexOf('\n', at) + 1;
  tex = tex.slice(0, lineEnd) +
    '    // Зона Мастера Телепорта: PBR-атласы (scripts/teleport-zone/atlas_tp.py)' + eol +
    '    ["tp_arch_atlas", "tp_arch_atlas.webp"],' + eol +
    '    ["tp_arch_atlas.webp", "tp_arch_atlas.webp"],' + eol +
    '    ["tp_mech_atlas", "tp_mech_atlas.webp"],' + eol +
    '    ["tp_mech_atlas.webp", "tp_mech_atlas.webp"],' + eol +
    tex.slice(lineEnd);
  fs.writeFileSync(TEX_PATH, tex, 'utf8');
  console.log('[teleport-zone] Registered tp_arch_atlas & tp_mech_atlas -> client/js/prop-textures-data.js');
} else {
  console.log('[teleport-zone] prop-textures-data.js already contains tp_arch_atlas & tp_mech_atlas');
}

