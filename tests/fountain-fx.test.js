// ============================================================
//  TESTS / FOUNTAIN-FX.TEST.JS — вода фонтанов и колодцев и спрайтовые брызги.
//   - fountain-water.js: общий ShaderMaterial mkt_water (с поддержкой InstancedMesh), берёт
//     солнце/небо/ночь/туман у WaterSystem;
//   - fountain-fx.js: эмиттеры модели переводятся в мир (поворот вокруг Y, масштаб, позиция),
//     снимаются при удалении пропса;
//   - подключение: world-content.js подменяет материал mkt_water и регистрирует эмиттеры,
//     main.js обновляет оба модуля каждый кадр, загрузчик грузит их до world-content.js;
//   - у фонтанов и колодца рынка в библиотеке есть эмиттеры, лист кадров на месте.
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');

function mockThree() {
  function V3(x, y, z) { this.x = x || 0; this.y = y || 0; this.z = z || 0; }
  V3.prototype.set = function (x, y, z) { this.x = x; this.y = y; this.z = z; return this; };
  V3.prototype.copy = function (v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; };
  V3.prototype.normalize = function () { const l = Math.hypot(this.x, this.y, this.z) || 1; this.x /= l; this.y /= l; this.z /= l; return this; };
  function Color(c) { this.c = c; }
  Color.prototype.copy = function (o) { this.c = o.c; return this; };
  function ShaderMaterial(o) { Object.assign(this, o); this.userData = {}; }
  return { Vector3: V3, Color, ShaderMaterial, DoubleSide: 2 };
}

function load(rel, THREE) {
  const win = {};
  const sb = { window: win, THREE, console, Math, Map, Set, Array, Object, String, Number, Boolean, JSON };
  sb.globalThis = sb;
  vm.runInNewContext(read(rel), sb, { filename: rel });
  return win;
}

module.exports = function (t) {
  t.suite('fountain-water: общий материал воды');
  const THREE = mockThree();
  const w1 = load('client/js/fountain-water.js', THREE);
  const FW = w1.FountainWater;
  const m = FW.material();
  t.ok(m && m.name === 'mkt_water' && m.userData.isFountainWater, 'материал mkt_water');
  t.ok(FW.material() === m, 'один материал на все чаши и струи');
  t.ok(m.transparent === true && m.depthWrite === true, 'полупрозрачная вода пишет глубину (брызги рисуются поверх)');
  t.ok(/#ifdef USE_INSTANCING[\s\S]*instanceMatrix/.test(m.vertexShader), 'вершинный шейдер учитывает instanceMatrix (InstancedMesh кита)');
  t.ok(/poolH|caustic/.test(m.fragmentShader) && /streak/.test(m.fragmentShader), 'чаша (рябь, каустика) и струя (потоки) в одном шейдере');
  w1.WaterSystem = { uniforms: { uNight: { value: 0.7 }, uFogNear: { value: 33 }, uSun: { value: new THREE.Vector3(0, 1, 0) } } };
  FW.update(12.5, { getWorldPosition: (v) => v.set(1, 2, 3) });
  t.eq(m.uniforms.time.value, 12.5, 'время');
  t.eq(m.uniforms.uNight.value, 0.7, 'ночь — как у океана');
  t.eq(m.uniforms.uFogNear.value, 33, 'туман — как у океана');
  t.eq(m.uniforms.uSun.value.y, 1, 'солнце — как у океана');
  t.eq(m.uniforms.uCam.value.z, 3, 'позиция камеры');

  t.suite('fountain-fx: эмиттеры пропса → мир');
  const w2 = load('client/js/fountain-fx.js', THREE);
  const FX = w2.FountainFX;
  const p = { id: 'f1', position: { x: 10, y: 5, z: -2 }, rotation: { y: Math.PI / 2 }, scale: { x: 2, y: 2, z: 2 } };
  FX.setProp(p, [{ t: 'splash', p: [1, 0.5, 0], s: 1.5 }, { t: 'mist', p: [0, 0.5, 1], s: 4 }, { t: 'bogus', p: [0, 0, 0], s: 1 }]);
  t.eq(FX.count, 2, 'неизвестный тип пропущен');
  FX.setProp(p, [{ t: 'splash', p: [1, 0.5, 0], s: 1.5 }]);
  t.eq(FX.count, 1, 'повторная регистрация заменяет эмиттеры пропса');
  FX.removeProp('f1');
  t.eq(FX.count, 0, 'удаление пропса снимает его брызги');
  const fxSrc = read('client/js/fountain-fx.js');
  t.ok(/x: p\.position\.x \+ lx \* c \+ lz \* s/.test(fxSrc) && /z: p\.position\.z - lx \* s \+ lz \* c/.test(fxSrc), 'поворот вокруг Y как у three.js (rotation.y)');
  t.ok(/fx_water\.webp\?v=\d+/.test(fxSrc), 'лист кадров с версией (кэш браузера)');
  t.ok(/renderOrder = 10/.test(fxSrc) && /depthWrite: false/.test(fxSrc), 'брызги после воды, без записи глубины');

  t.suite('fountain-fx: подключение в игре');
  const wc = read('client/js/world-content.js');
  t.ok(/matName === 'mkt_water'[\s\S]{0,200}FountainWater\.material\(\)/.test(wc), 'world-content подменяет материал mkt_water');
  t.ok(/FountainFX\.setProp\(p, lib\.fx\)/.test(wc) && /FountainFX\.removeProp\(propId\)/.test(wc), 'world-content регистрирует и снимает эмиттеры');
  const main = read('client/js/main.js');
  t.ok(/FountainWater\.update\(elapsed, this\.camera\)/.test(main) && /FountainFX\.update\(elapsed, this\.camera, this\.scene\)/.test(main), 'main.js обновляет воду и брызги каждый кадр');
  const boot = read('client/js/boot.module.js');
  const iW = boot.indexOf('js/fountain-water.js'), iF = boot.indexOf('js/fountain-fx.js'), iC = boot.indexOf('js/world-content.js');
  t.ok(iW > 0 && iF > 0 && iW < iC && iF < iC, 'загрузчик грузит воду и брызги до world-content.js');
  t.ok(/get uniforms\(\)/.test(read('client/js/water.js')), 'WaterSystem отдаёт общие uniform');

  t.suite('fountain-fx: данные рынка');
  const L = require(path.join(ROOT, 'client', 'js', 'props-library-data.js'));
  for (const id of ['mkt_fountain', 'mkt_park_fountain', 'mkt_steam_pump']) {
    const e = L.getById(id);
    t.ok(e && Array.isArray(e.fx) && e.fx.some(f => f.t === 'splash'), id + ': есть эмиттеры брызг');
  }
  const sheet = path.join(ROOT, 'client', 'data', 'textures', 'fx_water.webp');
  t.ok(fs.existsSync(sheet) && fs.statSync(sheet).size > 30000, 'лист кадров fx_water.webp на месте');
};
