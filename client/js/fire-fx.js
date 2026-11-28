// ============================================================
//  FIRE-FX.JS — огонь, свечи и свет для таверны и других пропсов.
//   - 'fire'   — пламя камина: спрайтовая анимация (flipbook, как огонь в L2) из листа
//                data/textures/fx_fire.webp — 32 кадра симуляции горения, отснятой в Blender
//                (scripts/market-square/render_fire_fx.py + fire_textures.py), петля без шва;
//                у каждого эмиттера своя фаза и зеркальность, кадры плавно перетекают;
//   - 'candle' — свеча: узкое ровное пламя с лёгким дрожанием (шейдер);
//   - 'glow'   — мягкий ореол света (камин, фонари, люстры), ночью сильнее.
//  Эмиттеры — поле fx у записи библиотеки модели (как у fountain-fx.js: брызги, пыль, дым, пар):
//  world-content.js вызывает setProp/removeProp при расстановке пропсов. Все спрайты — один
//  InstancedBufferGeometry, один draw call, аддитивное смешивание, дальше ~110 м гаснут.
//  glowMaterial() — материал окон и фонарей (узлы с материалом tav_glow): тёплый свет без
//  освещения сцены, ночью ярче (как у воды — по WaterSystem.uniforms.uNight).
// ============================================================
(function () {
  'use strict';

  var MAX = 512;
  var KINDS = { fire: 0, candle: 1, glow: 2 };
  var FIRE_URL = 'data/textures/fx_fire.webp?v=1';   // лист 8×4 кадров 128×256; после fire_textures.py поднять
  var FIRE_FPS = 20;
  var props = new Map();
  var mesh = null, geo = null, mat = null, dirty = false, glowMat = null;

  var VS = [
    'attribute vec3 iPos; attribute vec3 iParam;',   // размер, сид, вид (0 огонь, 1 свеча, 2 ореол)
    'uniform vec3 uCam; uniform float time;',
    'varying vec2 vUv; varying float vSeed; varying float vKind; varying float vFade; varying vec3 vW;',
    'varying vec2 vUvA; varying vec2 vUvB; varying float vMix;',
    // кадр i листа 8×4: столбец i % 8, ряд i / 8 сверху (текстура с flipY — верх листа при v = 1)
    'vec2 cell(float i, vec2 t){ return vec2((mod(i, 8.0) + t.x) / 8.0, 1.0 - (floor(i / 8.0) + 1.0 - t.y) / 4.0); }',
    'void main(){',
    '  float s = iParam.x;',
    '  vKind = iParam.z; vSeed = iParam.y; vUv = uv;',
    '  vUvA = vec2(0.0); vUvB = vec2(0.0); vMix = 0.0;',
    '  if (vKind < 0.5) {',                                 // огонь: два соседних кадра и доля перехода
    '    float fr = time * ' + FIRE_FPS.toFixed(1) + ' + vSeed * 32.0;',
    '    float f0 = floor(fr); vMix = fr - f0;',
    '    vec2 t = vec2(vSeed > 0.5 ? 1.0 - uv.x : uv.x, uv.y);',   // половина эмиттеров — зеркально
    '    vUvA = cell(mod(f0, 32.0), t); vUvB = cell(mod(f0 + 1.0, 32.0), t);',
    '  }',
    '  vec3 toCam = uCam - iPos;',
    '  vec3 wp;',
    '  if (vKind > 1.5) {',                                 // ореол — сферический билборд по центру
    '    vec3 f = normalize(toCam);',
    '    vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), f));',
    '    vec3 up = cross(f, right);',
    '    wp = iPos + (right * position.x + up * position.y) * s + f * 0.3;',
    '  } else {',                                          // пламя — стоит на основании, повёрнуто к камере вокруг вертикали
    '    vec3 h = vec3(toCam.x, 0.0, toCam.z);',
    '    float L = length(h);',
    '    vec3 f = L > 1e-4 ? h / L : vec3(0.0, 0.0, 1.0);',
    '    vec3 right = vec3(f.z, 0.0, -f.x);',
    '    wp = iPos + right * (position.x * s * (vKind < 0.5 ? 0.5 : 0.62)) + vec3(0.0, (position.y + 0.5) * s, 0.0) + f * 0.02;',
    '  }',
    '  vFade = 1.0 - smoothstep(80.0, 110.0, length(toCam));',
    '  vW = wp;',
    '  gl_Position = projectionMatrix * viewMatrix * vec4(wp, 1.0);',
    '}'
  ].join('\n');

  var FS = [
    'precision highp float;',
    'uniform float time, uNight; uniform sampler2D uFire;',
    'varying vec2 vUv; varying float vSeed; varying float vKind; varying float vFade; varying vec3 vW;',
    'varying vec2 vUvA; varying vec2 vUvB; varying float vMix;',
    'vec3 srgbE(vec3 c){return mix(pow(c*1.055,vec3(1.0/2.4))-vec3(0.055),c*12.92,lessThan(c,vec3(0.0031308)));}',
    'float hsh(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}',
    'float vn(vec2 p){vec2 i=floor(p),f=fract(p);float a=hsh(i),b=hsh(i+vec2(1,0)),c=hsh(i+vec2(0,1)),d=hsh(i+vec2(1,1));vec2 u=f*f*(3.0-2.0*f);return mix(mix(a,b,u.x),mix(c,d,u.x),u.y);}',
    'float fbm(vec2 p){return vn(p)*0.55+vn(p*2.1+3.1)*0.3+vn(p*4.3+7.7)*0.15;}',
    'void main(){',
    '  vec3 col; float a;',
    '  if (vKind > 1.5) {',
    '    float d = length(vUv - 0.5) * 2.0;',
    '    float fl = 0.85 + 0.15 * sin(time * 9.0 + vSeed * 30.0) * sin(time * 5.3 + vSeed * 11.0);',
    '    a = pow(max(0.0, 1.0 - d), 2.2) * 0.24 * fl * mix(0.45, 1.0, uNight);',
    '    col = vec3(1.0, 0.62, 0.28);',
    '  } else if (vKind < 0.5) {',                           // огонь камина — кадры симуляции, свечение на чёрном
    '    vec3 c = mix(texture2D(uFire, vUvA).rgb, texture2D(uFire, vUvB).rgb, vMix);',
    '    float fl = 0.92 + 0.08 * sin(time * 11.0 + vSeed * 40.0) * sin(time * 6.7 + vSeed * 9.0);',
    '    col = c * 1.1 * fl;',
    '    a = vFade;',
    '    if (max(col.r, max(col.g, col.b)) < 0.004) discard;',
    '    gl_FragColor = vec4(srgbE(min(col, vec3(1.0))), a);',
    '    return;',
    '  } else {',
    '    bool candle = vKind > 0.5;',
    '    float t = time * (candle ? 1.1 : 1.7) + vSeed * 17.0;',
    '    float x = vUv.x - 0.5, y = vUv.y;',
    '    float n = fbm(vec2(x * (candle ? 2.0 : 3.4) + vSeed * 5.0, y * (candle ? 1.6 : 2.6) - t * 2.3));',
    '    float sway = (n - 0.5) * (candle ? 0.08 : 0.32) * y + (candle ? sin(t * 3.1) * 0.03 * y : 0.0);',
    '    float w = mix(candle ? 0.2 : 0.46, 0.02, pow(y, candle ? 0.9 : 0.75));',
    '    float edge = abs(x + sway) / max(w, 0.001);',
    '    float body = 1.0 - smoothstep(0.45, 1.0, edge);',
    '    body *= smoothstep(0.0, 0.07, y) * (1.0 - smoothstep(candle ? 0.6 : 0.4 + 0.4 * n, 1.0, y));',
    '    float heat = body * (candle ? 0.95 : 0.7 + 0.55 * n);',
    '    col = mix(vec3(0.85, 0.18, 0.02), vec3(1.0, 0.55, 0.1), smoothstep(0.15, 0.55, heat));',
    '    col = mix(col, vec3(1.0, 0.92, 0.66), smoothstep(0.62, 0.95, heat));',
    '    a = clamp(heat * 1.35, 0.0, 1.0);',
    '  }',
    '  a *= vFade;',
    '  if (a < 0.004) discard;',
    '  gl_FragColor = vec4(srgbE(col), a);',
    '}'
  ].join('\n');

  function ensure(scene) {
    if (mesh || !scene || typeof THREE === 'undefined') return;
    geo = new THREE.InstancedBufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute([-0.5, -0.5, 0, 0.5, -0.5, 0, 0.5, 0.5, 0, -0.5, 0.5, 0], 3));
    geo.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 1], 2));
    geo.setIndex([0, 1, 2, 0, 2, 3]);
    geo.setAttribute('iPos', new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3));
    geo.setAttribute('iParam', new THREE.InstancedBufferAttribute(new Float32Array(MAX * 3), 3));
    geo.instanceCount = 0;
    var tex = new THREE.TextureLoader().load(FIRE_URL);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.generateMipmaps = true;
    tex.minFilter = THREE.LinearMipmapLinearFilter;
    tex.magFilter = THREE.LinearFilter;
    tex.wrapS = tex.wrapT = THREE.ClampToEdgeWrapping;
    mat = new THREE.ShaderMaterial({
      uniforms: { time: { value: 0 }, uCam: { value: new THREE.Vector3() }, uNight: { value: 0 }, uFire: { value: tex } },
      vertexShader: VS,
      fragmentShader: FS,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide
    });
    mesh = new THREE.Mesh(geo, mat);
    mesh.name = 'FireFX';
    mesh.frustumCulled = false;
    mesh.renderOrder = 11;
    mesh.matrixAutoUpdate = false;
    scene.add(mesh);
    dirty = true;
  }

  function hash(str, k) {
    var h = 2166136261 ^ k;
    for (var i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619);
    return ((h >>> 0) % 10000) / 10000;
  }

  /** Эмиттеры огня пропса: локальные точки модели → мир (поворот вокруг Y, масштаб, позиция). */
  function setProp(p, fx) {
    if (!p || !p.id || !p.position || !Array.isArray(fx)) return;
    var ry = (p.rotation && p.rotation.y) || 0;
    var c = Math.cos(ry), s = Math.sin(ry);
    var sx = (p.scale && p.scale.x) || 1, sy = (p.scale && p.scale.y) || 1, sz = (p.scale && p.scale.z) || 1;
    var list = [];
    for (var i = 0; i < fx.length; i++) {
      var e = fx[i];
      if (!e || !(e.t in KINDS) || !Array.isArray(e.p)) continue;
      var lx = e.p[0] * sx, ly = e.p[1] * sy, lz = e.p[2] * sz;
      list.push({
        x: p.position.x + lx * c + lz * s,
        y: (p.position.y || 0) + ly,
        z: p.position.z - lx * s + lz * c,
        s: (e.s || 1) * sx,
        seed: hash(p.id, i),
        k: KINDS[e.t]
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
    var pos = geo.attributes.iPos.array, par = geo.attributes.iParam.array;
    var n = 0;
    props.forEach(function (list) {
      for (var i = 0; i < list.length && n < MAX; i++, n++) {
        var e = list[i];
        pos[n * 3] = e.x; pos[n * 3 + 1] = e.y; pos[n * 3 + 2] = e.z;
        par[n * 3] = e.s; par[n * 3 + 1] = e.seed; par[n * 3 + 2] = e.k;
      }
    });
    geo.attributes.iPos.needsUpdate = true;
    geo.attributes.iParam.needsUpdate = true;
    geo.instanceCount = n;
  }

  // ---- свет окон и фонарей ----
  var GLOW_VS = [
    'varying vec3 vW;',
    'void main(){',
    '  vec4 p = vec4(position, 1.0);',
    '#ifdef USE_INSTANCING',
    '  p = instanceMatrix * p;',
    '#endif',
    '  vec4 wp = modelMatrix * p;',
    '  vW = wp.xyz;',
    '  gl_Position = projectionMatrix * viewMatrix * wp;',
    '}'
  ].join('\n');
  var GLOW_FS = [
    'precision highp float;',
    'uniform float uNight, uFogNear, uFogFar, time; uniform vec3 uCam, uFogColor, uColor;',
    'varying vec3 vW;',
    'vec3 srgbE(vec3 c){return mix(pow(c*1.055,vec3(1.0/2.4))-vec3(0.055),c*12.92,lessThan(c,vec3(0.0031308)));}',
    'void main(){',
    // днём — тёплое стекло, ночью — горящие окна; лёгкое мерцание огня изнутри
    '  float fl = 0.94 + 0.06 * sin(time * 7.0 + vW.x * 1.7) * sin(time * 4.3 + vW.z * 2.3);',
    '  vec3 c = uColor * mix(0.58, 1.25, uNight) * fl;',
    '  float fogF = smoothstep(uFogNear, uFogFar, length(uCam - vW));',
    '  c = mix(c, mix(uFogColor, vec3(0.004, 0.006, 0.01), uNight * 0.95), fogF * mix(0.6, 0.35, uNight));',
    '  gl_FragColor = vec4(srgbE(min(c, vec3(1.0))), 1.0);',
    '}'
  ].join('\n');

  function glowMaterial() {
    if (glowMat) return glowMat;
    if (typeof THREE === 'undefined') return null;
    glowMat = new THREE.ShaderMaterial({
      uniforms: {
        time: { value: 0 }, uNight: { value: 0 }, uCam: { value: new THREE.Vector3() },
        uColor: { value: new THREE.Vector3(1.0, 0.5, 0.15) },
        uFogColor: { value: new THREE.Color(0xc0c8cc) }, uFogNear: { value: 140 }, uFogFar: { value: 2400 }
      },
      vertexShader: GLOW_VS,
      fragmentShader: GLOW_FS,
      side: THREE.DoubleSide
    });
    glowMat.name = 'tav_glow';
    glowMat.userData.isGlow = true;
    return glowMat;
  }

  var SHARED = ['uNight', 'uFogColor', 'uFogNear', 'uFogFar'];

  function copyShared(u, ws) {
    for (var i = 0; i < SHARED.length; i++) {
      var k = SHARED[i], src = ws[k];
      if (!src || !u[k]) continue;
      if (src.value && typeof src.value.copy === 'function') u[k].value.copy(src.value);
      else if (typeof src.value === 'number') u[k].value = src.value;
    }
  }

  /** Каждый кадр: время, камера, ночь и туман; пересборка буфера после setProp/removeProp. */
  function update(t, camera, scene) {
    var ws = window.WaterSystem && window.WaterSystem.uniforms;
    if (glowMat) {
      var g = glowMat.uniforms;
      g.time.value = t;
      if (camera) camera.getWorldPosition(g.uCam.value);
      if (ws) copyShared(g, ws);
    }
    if (!mesh) {
      if (!props.size) return;
      ensure(scene);
      if (!mesh) return;
    }
    if (dirty) rebuild();
    var u = mat.uniforms;
    u.time.value = t;
    if (camera) camera.getWorldPosition(u.uCam.value);
    if (ws && ws.uNight) u.uNight.value = ws.uNight.value;
  }

  window.FireFX = {
    setProp: setProp,
    removeProp: removeProp,
    update: update,
    glowMaterial: glowMaterial,
    KINDS: Object.keys(KINDS),
    get count() { var n = 0; props.forEach(function (l) { n += l.length; }); return n; },
    get mesh() { return mesh; }
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = window.FireFX;
})();
