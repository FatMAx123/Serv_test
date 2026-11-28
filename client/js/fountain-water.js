// ============================================================
//  FOUNTAIN-WATER.JS — вода фонтанов и колодцев (материал mkt_water в моделях рынка).
//  Один общий ShaderMaterial на все чаши, корыта и струи (InstancedMesh-совместимый):
//   - чаша: кольцевая рябь от центра и мелкая зыбь, каустика на дне, отражение неба
//     по Френелю, блик и искры солнца, лёгкая прозрачность (сквозь воду видно дно);
//   - струя (вертикальные грани): бегущие вниз пенные потоки, блеск, полупрозрачность.
//  Режим выбирается по нормали грани. UV воды — 0..1: у чаш центр (0.5, 0.5), у струй
//  u — вокруг, v — вниз по течению (scripts/market-square/build_market.py, узлы *_water).
//  Солнце, небо, ночь и туман — те же, что у океана и рек (WaterSystem.uniforms).
// ============================================================
(function () {
  'use strict';

  var mat = null;

  var VS = [
    'varying vec3 vW; varying vec2 vUv; varying float vVert; varying vec3 vNW;',
    'void main(){',
    '  vec4 p = vec4(position, 1.0);',
    '  vec3 n = normal;',
    '#ifdef USE_INSTANCING',
    '  p = instanceMatrix * p;',
    '  n = mat3(instanceMatrix) * n;',
    '#endif',
    '  vec4 wp = modelMatrix * p;',
    '  vW = wp.xyz; vUv = uv;',
    '  vNW = normalize(mat3(modelMatrix) * n);',
    '  vVert = 1.0 - smoothstep(0.45, 0.75, abs(vNW.y));',
    '  gl_Position = projectionMatrix * viewMatrix * wp;',
    '}'
  ].join('\n');

  var FS = [
    'precision highp float;',
    'uniform float time, uNight, uFogNear, uFogFar;',
    'uniform vec3 uSun, uSunCol, uSkyT, uSkyH, uCam, uFogColor;',
    'varying vec3 vW; varying vec2 vUv; varying float vVert; varying vec3 vNW;',
    'vec3 srgbE(vec3 c){return mix(pow(c*1.055,vec3(1.0/2.4))-vec3(0.055),c*12.92,lessThan(c,vec3(0.0031308)));}',
    'float hsh(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}',
    'float vn(vec2 p){vec2 i=floor(p),f=fract(p);float a=hsh(i),b=hsh(i+vec2(1,0)),c=hsh(i+vec2(0,1)),d=hsh(i+vec2(1,1));vec2 u=f*f*(3.0-2.0*f);return mix(mix(a,b,u.x),mix(c,d,u.x),u.y);}',
    // высота поверхности чаши в UV (0..1, центр 0.5): кольца от падающей в центре воды + зыбь
    'float poolH(vec2 uv){',
    '  float r = length(uv - 0.5) * 2.0;',
    '  float rings = sin(r * 36.0 - time * 4.6) * 0.6 + sin(r * 22.0 - time * 2.9 + 1.3) * 0.4;',
    '  rings *= exp(-r * 0.7);',
    '  float chop = vn(uv * 24.0 + vec2(time * 0.8, -time * 0.55)) * 0.6 + vn(uv * 51.0 - vec2(time * 1.1, time * 0.7)) * 0.4;',
    '  return rings * 0.020 + chop * 0.030;',
    '}',
    // каустика на дне: тонкие светлые жилки, которые плывут
    'float caustic(vec2 p){',
    '  float a = vn(p + vec2(time * 0.35, time * 0.21));',
    '  float b = vn(p * 1.37 + vec2(-time * 0.29, time * 0.33) + 7.3);',
    '  float c = 1.0 - abs(a - b) * 3.2;',
    '  return pow(clamp(c, 0.0, 1.0), 7.0);',
    '}',
    'vec3 sky(vec3 d){',
    '  float t = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);',
    '  vec3 s = mix(uSkyH, uSkyT, pow(t, 0.55));',
    '  return mix(s, vec3(0.004, 0.006, 0.012), uNight * 0.95);',
    '}',
    'void main(){',
    '  vec3 V = normalize(uCam - vW);',
    '  vec3 H = normalize(uSun + V);',
    // --- чаша ---
    '  float e = 0.004;',
    '  float h0 = poolH(vUv);',
    '  float hx = poolH(vUv + vec2(e, 0.0)), hz = poolH(vUv + vec2(0.0, e));',
    '  vec3 Np = normalize(vec3(-(hx - h0) / e * 0.11, 1.0, -(hz - h0) / e * 0.11));',
    '  float r = length(vUv - 0.5) * 2.0;',
    '  vec3 bodyDay = mix(vec3(0.09, 0.27, 0.29), vec3(0.035, 0.14, 0.18), smoothstep(0.1, 0.95, r) * 0.6);',
    '  bodyDay += vec3(0.50, 0.70, 0.62) * caustic(vW.xz * 2.4) * 0.30;',
    '  vec3 body = mix(bodyDay, vec3(0.006, 0.012, 0.018), uNight);',
    '  float Fp = 0.03 + 0.97 * pow(1.0 - max(dot(Np, V), 0.0), 5.0);',
    '  Fp *= mix(1.0, 0.25, uNight);',
    '  vec3 pool = mix(body, sky(reflect(-V, Np)), Fp);',
    '  float sp = pow(max(dot(Np, H), 0.0), 220.0) * 2.2 + pow(max(dot(Np, H), 0.0), 36.0) * 0.18;',
    '  pool += uSunCol * sp * mix(1.0, 0.12, uNight);',
    '  float aPool = mix(0.74, 0.96, Fp);',
    // --- струя ---
    '  vec2 s = vec2(vUv.x * 9.0, vUv.y * 2.4 - time * 2.9);',
    '  float n1 = vn(s), n2 = vn(s * 2.3 + 5.0), n3 = vn(vec2(vUv.x * 23.0, vUv.y * 5.0 - time * 4.1));',
    '  float streak = smoothstep(0.30, 0.95, n1 * 0.55 + n2 * 0.30 + n3 * 0.15);',
    '  vec3 Ns = normalize(vNW);',
    '  float lam = 0.55 + 0.45 * max(dot(Ns, uSun), 0.0);',
    '  vec3 stream = mix(vec3(0.42, 0.62, 0.70), vec3(0.93, 0.97, 1.0), streak) * lam;',
    '  stream = mix(stream, sky(reflect(-V, Ns)), 0.25);',
    '  stream += uSunCol * pow(max(dot(Ns, H), 0.0), 60.0) * 0.6;',
    '  stream *= mix(1.0, 0.18, uNight);',
    '  float aStream = 0.42 + 0.48 * streak;',
    // --- общее ---
    '  vec3 lin = mix(pool, stream, vVert);',
    '  float alpha = mix(aPool, aStream, vVert);',
    '  float fogF = smoothstep(uFogNear, uFogFar, length(uCam - vW));',
    '  vec3 fogCol = mix(uFogColor, vec3(0.004, 0.006, 0.01), uNight * 0.95);',
    '  lin = mix(lin, fogCol, fogF * mix(0.75, 0.97, uNight));',
    '  gl_FragColor = vec4(srgbE(lin), alpha);',
    '}'
  ].join('\n');

  function makeUniforms() {
    return {
      time: { value: 0 },
      uNight: { value: 0 },
      uSun: { value: new THREE.Vector3(0.4, 0.5, 0.3).normalize() },
      uSunCol: { value: new THREE.Color(0xfff0d0) },
      uSkyT: { value: new THREE.Color(0x5a9ec8) },
      uSkyH: { value: new THREE.Color(0xd4b896) },
      uCam: { value: new THREE.Vector3() },
      uFogColor: { value: new THREE.Color(0xc0c8cc) },
      uFogNear: { value: 140 },
      uFogFar: { value: 2400 }
    };
  }

  /** Общий материал воды (создаётся при первом обращении). */
  function material() {
    if (mat) return mat;
    if (typeof THREE === 'undefined') return null;
    mat = new THREE.ShaderMaterial({
      uniforms: makeUniforms(),
      vertexShader: VS,
      fragmentShader: FS,
      transparent: true,
      depthWrite: true,
      side: THREE.DoubleSide
    });
    mat.name = 'mkt_water';
    mat.userData.isFountainWater = true;
    return mat;
  }

  var SHARED = ['uNight', 'uSun', 'uSunCol', 'uSkyT', 'uSkyH', 'uFogColor', 'uFogNear', 'uFogFar'];

  /** Каждый кадр: время, камера и атмосфера (как у океана: WaterSystem.uniforms). */
  function update(t, camera) {
    if (!mat) return;
    var u = mat.uniforms;
    u.time.value = t;
    if (camera) camera.getWorldPosition(u.uCam.value);
    var ws = window.WaterSystem && window.WaterSystem.uniforms;
    if (ws) {
      for (var i = 0; i < SHARED.length; i++) {
        var k = SHARED[i], src = ws[k];
        if (!src) continue;
        var v = src.value;
        if (v && typeof v.copy === 'function') u[k].value.copy(v);
        else if (typeof v === 'number') u[k].value = v;
      }
    }
  }

  window.FountainWater = { material: material, update: update, MATERIAL_NAME: 'mkt_water' };
  if (typeof module !== 'undefined' && module.exports) module.exports = window.FountainWater;
})();
