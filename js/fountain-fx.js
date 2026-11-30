// ============================================================
//  FOUNTAIN-FX.JS — спрайтовая анимация воды у фонтанов и колодцев (flipbook, как в L2).
//  Лист data/textures/fx_water.webp (scripts/market-square/fx_textures.py, рендер частиц
//  в Blender): верхние 4×4 кадра — брызги, нижние 4×4 — водяная пыль, по 128².
//  Эмиттеры — поле fx у записи библиотеки модели ([{ t: 'splash'|'mist', p: [x, y, z], s }],
//  координаты модели); world-content.js вызывает setProp/removeProp при расстановке пропсов.
//  Все спрайты — один InstancedBufferGeometry и один draw call: билборд, который поворачивается
//  к камере вокруг вертикали, кадры с плавным перетеканием, у каждого свой сдвиг фазы.
//  Дальше ~130 м спрайты гаснут; ночью темнеют вместе с водой (WaterSystem.uniforms).
// ============================================================
(function () {
  'use strict';

  var MAX = 512;
  var TEX_URL = 'data/textures/fx_water.webp?v=2';   // версия листа: после fx_textures.py поднять
  // Виды: брызги и водяная пыль; дым и пар — те же кадры пыли (объёмные клубы) с тонировкой
  var KINDS = {
    splash: { row: 0, rate: 22, alpha: 0.95, lift: 0.0, tint: [1, 1, 1] },
    mist: { row: 4, rate: 9, alpha: 0.42, lift: -0.18, tint: [1, 1, 1] },
    smoke: { row: 4, rate: 5, alpha: 0.55, lift: -0.1, tint: [0.34, 0.32, 0.31] },
    steam: { row: 4, rate: 8, alpha: 0.48, lift: -0.08, tint: [1.0, 1.0, 1.0] }
  };

  var props = new Map();      // propId → [{ x, y, z, s, ph, k }]
  var mesh = null, geo = null, mat = null, dirty = false;

  var VS = [
    'attribute vec3 iPos; attribute vec4 iParam; attribute vec4 iTint;',     // size, phase 0..1, rate кадров/с, ряд листа; цвет и прозрачность
    'uniform float time; uniform vec3 uCam;',
    'varying vec2 vUvA; varying vec2 vUvB; varying float vMix; varying float vFade; varying vec3 vW; varying vec4 vTint;',
    'void main(){',
    '  vTint = iTint;',
    '  vec3 toCam = uCam - iPos; toCam.y = 0.0;',
    '  float L = length(toCam);',
    '  vec3 f = L > 1e-4 ? toCam / L : vec3(0.0, 0.0, 1.0);',
    '  vec3 right = vec3(f.z, 0.0, -f.x);',
    '  float flip = iParam.y > 0.5 ? -1.0 : 1.0;',
    '  float s = iParam.x;',
    '  vec3 wp = iPos + right * (position.x * s * flip) + vec3(0.0, (position.y + 0.5) * s, 0.0);',
    '  float fr = time * iParam.z + iParam.y * 16.0;',
    '  float f0 = mod(floor(fr), 16.0), f1 = mod(f0 + 1.0, 16.0);',
    '  vMix = fract(fr);',
    '  vec2 c0 = vec2(mod(f0, 4.0), floor(f0 / 4.0) + iParam.w);',
    '  vec2 c1 = vec2(mod(f1, 4.0), floor(f1 / 4.0) + iParam.w);',
    // текстура с flipY: ряд 0 листа сверху → v = 1 − (ряд + 1 − uv.y) / 8
    '  vUvA = vec2((c0.x + uv.x) / 4.0, 1.0 - (c0.y + 1.0 - uv.y) / 8.0);',
    '  vUvB = vec2((c1.x + uv.x) / 4.0, 1.0 - (c1.y + 1.0 - uv.y) / 8.0);',
    '  vFade = 1.0 - smoothstep(90.0, 130.0, distance(uCam, iPos));',
    '  vW = wp;',
    '  gl_Position = projectionMatrix * viewMatrix * vec4(wp, 1.0);',
    '}'
  ].join('\n');

  var FS = [
    'precision highp float;',
    'uniform sampler2D uTex; uniform float uNight, uFogNear, uFogFar; uniform vec3 uCam, uFogColor;',
    'varying vec2 vUvA; varying vec2 vUvB; varying float vMix; varying float vFade; varying vec3 vW; varying vec4 vTint;',
    'vec3 srgbE(vec3 c){return mix(pow(c*1.055,vec3(1.0/2.4))-vec3(0.055),c*12.92,lessThan(c,vec3(0.0031308)));}',
    'void main(){',
    '  vec4 a = texture2D(uTex, vUvA), b = texture2D(uTex, vUvB);',
    '  vec4 c = mix(a, b, vMix);',
    '  float alpha = clamp(c.a * 1.5, 0.0, 1.0) * vTint.a * vFade;',
    '  if (alpha < 0.01) discard;',
    '  vec3 lin = min(c.rgb * 1.15, vec3(1.0)) * vTint.rgb * mix(1.0, 0.2, uNight);',
    '  float fogF = smoothstep(uFogNear, uFogFar, length(uCam - vW));',
    '  lin = mix(lin, mix(uFogColor, vec3(0.004, 0.006, 0.01), uNight * 0.95), fogF * 0.8);',
    '  gl_FragColor = vec4(srgbE(lin), alpha);',
    '}'
  ].join('\n');

  function ensure(scene) {
    if (mesh || !scene || typeof THREE === 'undefined') return;
    geo = new THREE.InstancedBufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0], 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
    geo.setIndex([0, 1, 2, 0, 2, 3]);
    geo.setAttribute('iPos', new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3));
    geo.setAttribute('iParam', new THREE.InstancedBufferAttribute(new Float32Array(MAX * 4), 4));
    geo.setAttribute('iTint', new THREE.InstancedBufferAttribute(new Float32Array(MAX * 4), 4));
    geo.instanceCount = 0;
    var tex = new THREE.TextureLoader().load(TEX_URL);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    mat = new THREE.ShaderMaterial({
      uniforms: {
        uTex: { value: tex },
        time: { value: 0 },
        uCam: { value: new THREE.Vector3() },
        uNight: { value: 0 },
        uFogColor: { value: new THREE.Color(0xc0c8cc) },
        uFogNear: { value: 140 },
        uFogFar: { value: 2400 }
      },
      vertexShader: VS,
      fragmentShader: FS,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide
    });
    mesh = new THREE.Mesh(geo, mat);
    mesh.name = 'FountainFX';
    mesh.frustumCulled = false;
    mesh.renderOrder = 10;          // после воды чаш (прозрачная, пишет глубину)
    mesh.matrixAutoUpdate = false;
    scene.add(mesh);
    dirty = true;
  }

  function hash(str, k) {
    var h = 2166136261 ^ k;
    for (var i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
    return ((h >>> 0) % 10000) / 10000;
  }

  /** Эмиттеры пропса: локальные точки модели → мир (поворот вокруг Y, масштаб, позиция). */
  function setProp(p, fx) {
    if (!p || !p.id || !p.position || !Array.isArray(fx) || !fx.length) return;
    var ry = (p.rotation && p.rotation.y) || 0;
    var c = Math.cos(ry), s = Math.sin(ry);
    var sx = (p.scale && p.scale.x) || 1, sy = (p.scale && p.scale.y) || 1, sz = (p.scale && p.scale.z) || 1;
    var list = [];
    for (var i = 0; i < fx.length; i++) {
      var e = fx[i], kind = e && KINDS[e.t];
      if (!kind || !Array.isArray(e.p)) continue;
      var lx = e.p[0] * sx, ly = e.p[1] * sy, lz = e.p[2] * sz;
      list.push({
        x: p.position.x + lx * c + lz * s,
        y: (p.position.y || 0) + ly + kind.lift * (e.s || 1),
        z: p.position.z - lx * s + lz * c,
        s: (e.s || 1) * sx,
        ph: hash(p.id, i),
        k: kind
      });
    }
    if (list.length) props.set(p.id, list);
    else props.delete(p.id);
    dirty = true;
  }

  function removeProp(id) {
    if (props.delete(id)) dirty = true;
  }

  function rebuild() {
    dirty = false;
    if (!geo) return;
    var pos = geo.attributes.iPos.array, par = geo.attributes.iParam.array, tin = geo.attributes.iTint.array;
    var n = 0;
    props.forEach(function (list) {
      for (var i = 0; i < list.length && n < MAX; i++, n++) {
        var e = list[i];
        pos[n * 3] = e.x; pos[n * 3 + 1] = e.y; pos[n * 3 + 2] = e.z;
        par[n * 4] = e.s; par[n * 4 + 1] = e.ph; par[n * 4 + 2] = e.k.rate * (0.85 + 0.3 * e.ph); par[n * 4 + 3] = e.k.row;
        tin[n * 4] = e.k.tint[0]; tin[n * 4 + 1] = e.k.tint[1]; tin[n * 4 + 2] = e.k.tint[2]; tin[n * 4 + 3] = e.k.alpha;
      }
    });
    geo.attributes.iPos.needsUpdate = true;
    geo.attributes.iParam.needsUpdate = true;
    geo.attributes.iTint.needsUpdate = true;
    geo.instanceCount = n;
  }

  var SHARED = ['uNight', 'uFogColor', 'uFogNear', 'uFogFar'];

  /** Каждый кадр: время, камера, ночь и туман; пересборка буфера после setProp/removeProp. */
  function update(t, camera, scene) {
    if (!mesh) {
      if (!props.size) return;
      ensure(scene);
      if (!mesh) return;
    }
    if (dirty) rebuild();
    var u = mat.uniforms;
    u.time.value = t;
    if (camera) camera.getWorldPosition(u.uCam.value);
    var ws = window.WaterSystem && window.WaterSystem.uniforms;
    if (ws) {
      for (var i = 0; i < SHARED.length; i++) {
        var k = SHARED[i], src = ws[k];
        if (!src) continue;
        if (src.value && typeof src.value.copy === 'function') u[k].value.copy(src.value);
        else if (typeof src.value === 'number') u[k].value = src.value;
      }
    }
  }

  window.FountainFX = {
    setProp: setProp,
    removeProp: removeProp,
    update: update,
    get count() { var n = 0; props.forEach(function (l) { n += l.length; }); return n; },
    get mesh() { return mesh; }
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = window.FountainFX;
})();
