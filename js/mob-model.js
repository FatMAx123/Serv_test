// ============================================================
//  MobModel3D — GPU-инстансинг, 2x1 WebP-атлас и 3-уровневый LOD
//  для анимированных 3D-мобов (начиная с loose_bolt).
//
//  Архитектура (1 draw call на каждый видимый LOD-тир):
//   - Запекает скелетные клипы из LOD0 GLB один раз в общую
//     RGBAFloat DataTexture (переиспользуется всеми LOD0/LOD1/LOD2).
//   - Объединяет геометрию тела + встроенного оружия (Kluch)
//     в один BufferGeometry с единым 2x1 атласом на LOD.
//   - Передаёт на GPU per-instance матрицы (instanceMatrix),
//     состояние кадра/кроссфейда (aAnimState) и вспышку урона /
//     растворение смерти (aMobFx).
//   - Поддерживает анимированные тени (customDepthMaterial для LOD0)
//     и облегчённую инстансную тень-пятно на земле.
// ============================================================

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

const BAKE_FPS = 30;
const SHADOW_OFF_SCALE = 1.0;

// Зафиксированный хват правой кисти loose_bolt в glTF node space (совпадает с showroom.js)
const LOCKED_FIST_QUATERNIONS_LOOSE_BOLT = {
  RightHandIndex1: new THREE.Quaternion(-0.57026, 0.02256, -0.03260, 0.82050),
  RightHandIndex2: new THREE.Quaternion(-0.66798, -0.00664, 0.00519, 0.74413),
  RightHandIndex3: new THREE.Quaternion(-0.57359, 0.00002, 0.00001, 0.81914),
  RightHandMiddle1: new THREE.Quaternion(-0.55370, 0.04731, -0.06814, 0.82857),
  RightHandMiddle2: new THREE.Quaternion(-0.73620, 0.0, 0.0, 0.67676),
  RightHandMiddle3: new THREE.Quaternion(-0.57358, 0.00001, 0.0, 0.81915),
  RightHandRing1: new THREE.Quaternion(-0.58390, 0.02910, -0.03833, 0.81040),
  RightHandRing2: new THREE.Quaternion(-0.73686, 0.0, 0.0, 0.67605),
  RightHandRing3: new THREE.Quaternion(-0.57358, 0.0, 0.0, 0.81915),
  RightHandPinky1: new THREE.Quaternion(-0.59456, 0.00708, -0.01127, 0.80394),
  RightHandPinky2: new THREE.Quaternion(-0.70711, 0.0, 0.0, 0.70711),
  RightHandPinky3: new THREE.Quaternion(-0.57358, 0.0, 0.0, 0.81915),
  RightHandThumb1: new THREE.Quaternion(-0.23308, -0.08805, 0.44489, 0.86023),
  RightHandThumb2: new THREE.Quaternion(-0.14613, -0.03924, 0.16641, 0.97438),
  RightHandThumb3: new THREE.Quaternion(-0.12892, -0.02042, 0.15510, 0.97924)
};

const IN_PLACE_CLIPS = new Set(['idle', 'walk', 'run']);
const LOOPING_CLIPS = new Set(['idle', 'walk', 'run']);

const LOD_CONFIG = {
  lod0MaxDist: 18,
  lod0ExitDist: 20.5,
  lod1MaxDist: 42,
  lod1ExitDist: 39.5,
  targetLod0BoostDist: 34,
  lod1StepInterval: 1 / 15, // 15 Гц на средних дистанциях
  lod2StepInterval: 1 / 8   // 8 Гц на дальних дистанциях
};

let _sharedDraco = null;
let _sharedGltfLoader = null;

function getGltfLoader() {
  if (!_sharedDraco) {
    _sharedDraco = new DRACOLoader();
    _sharedDraco.setDecoderPath('js/libs/draco/');
  }
  if (!_sharedGltfLoader) {
    _sharedGltfLoader = new GLTFLoader();
    _sharedGltfLoader.setDRACOLoader(_sharedDraco);
  }
  return _sharedGltfLoader;
}

function loadGltf(url) {
  return new Promise((resolve, reject) => {
    getGltfLoader().load(url, resolve, undefined, reject);
  });
}

function getMobMap() {
  const db = typeof window !== 'undefined' && window.MOB_DB;
  if (!db) return null;
  if (db.MOBS && typeof db.MOBS === 'object') return db.MOBS;
  return db;
}

function getMobModelDesc(mobId) {
  if (!mobId || typeof window === 'undefined') return null;
  const db = window.MOB_DB;
  let def = null;
  if (db && typeof db.get === 'function') def = db.get(mobId);
  if (!def && db && db.MOBS) def = db.MOBS[mobId];
  if (!def && db) def = db[mobId];
  if (!def && window.MOB_DATABASE) def = window.MOB_DATABASE[mobId];
  return (def && (def.model3d || (def.visual && def.visual.model3d))) || null;
}

function stripBonePrefix(name) {
  return String(name || '').replace(/^mixamorig:?/, '');
}

/**
 * Запекает все AnimationClip из LOD0 в единую RGBAFloat DataTexture.
 * Строка Y = кадр, X = boneIdx * 3 + [0..2] (3 строки affine-матрицы в local mesh space).
 */
function bakeClipsToDataTexture(gltf, primaryMesh, fistQuats) {
  const root = gltf.scene;
  root.position.set(0, 0, 0);
  root.rotation.set(0, 0, 0);
  root.scale.set(1, 1, 1);
  root.updateMatrixWorld(true);

  const skeleton = primaryMesh.skeleton;
  const bones = skeleton.bones;
  const numBones = bones.length;

  // Забираем bindMatrix относительно root на случай неидентичного узла меша
  primaryMesh.updateMatrixWorld(true);
  const bindMat = primaryMesh.bindMatrix.clone();
  const bindMatInv = primaryMesh.bindMatrixInverse.clone();
  const rootInv = new THREE.Matrix4().copy(root.matrixWorld).invert();

  // Сопоставляем кости кисти и Hips
  const lockedFistEntries = [];
  let hipsBone = null;
  for (let i = 0; i < numBones; i++) {
    const b = bones[i];
    const clean = stripBonePrefix(b.name);
    if (clean === 'Hips') hipsBone = b;
    if (fistQuats && fistQuats[clean]) {
      lockedFistEntries.push([b, fistQuats[clean]]);
    }
  }

  const mixer = new THREE.AnimationMixer(root);
  const clipsMeta = {};
  const clipList = [];
  let totalFrames = 0;

  for (const clip of (gltf.animations || [])) {
    const key = String(clip.name || '').toLowerCase();
    if (!key) continue;
    const isLoop = LOOPING_CLIPS.has(key);
    const frameCount = Math.max(2, Math.round(clip.duration * BAKE_FPS));
    clipsMeta[key] = {
      name: key,
      startFrame: totalFrames,
      frameCount,
      duration: clip.duration,
      fps: BAKE_FPS,
      loop: isLoop,
      inPlace: IN_PLACE_CLIPS.has(key)
    };
    clipList.push({ key, clip, meta: clipsMeta[key] });
    totalFrames += frameCount;
  }

  const texWidth = numBones * 3;
  const texHeight = Math.max(1, totalFrames);
  const data = new Float32Array(texWidth * texHeight * 4);

  const boneMatTmp = new THREE.Matrix4();
  const fullMatTmp = new THREE.Matrix4();

  for (const entry of clipList) {
    const { key, clip, meta } = entry;
    const action = mixer.clipAction(clip);
    action.reset();
    action.setLoop(THREE.LoopRepeat, Infinity);
    action.enabled = true;
    action.weight = 1.0;
    action.play();

    // Базовая XZ-позиция таза для in-place клипов (исключает скольжение вперед/назад внутри кадра)
    let hipsRefX = 0;
    let hipsRefZ = 0;
    if (meta.inPlace && hipsBone) {
      mixer.setTime(0);
      hipsRefX = hipsBone.position.x;
      hipsRefZ = hipsBone.position.z;
    }

    const denom = meta.loop ? meta.frameCount : Math.max(1, meta.frameCount - 1);
    for (let f = 0; f < meta.frameCount; f++) {
      const sampleTime = (f / denom) * clip.duration;
      mixer.setTime(sampleTime);
      if (meta.inPlace && hipsBone) {
        hipsBone.position.x = hipsRefX;
        hipsBone.position.z = hipsRefZ;
      }
      for (let i = 0; i < lockedFistEntries.length; i++) {
        lockedFistEntries[i][0].quaternion.copy(lockedFistEntries[i][1]);
      }
      root.updateMatrixWorld(true);

      const rowY = meta.startFrame + f;
      const rowOffset = rowY * texWidth * 4;
      for (let bi = 0; bi < numBones; bi++) {
        // boneMatrix = rootInv * bindMatInv * (bone.matrixWorld * boneInverse) * bindMat
        boneMatTmp.multiplyMatrices(bones[bi].matrixWorld, skeleton.boneInverses[bi]);
        fullMatTmp.multiplyMatrices(bindMatInv, boneMatTmp);
        fullMatTmp.multiply(bindMat);
        fullMatTmp.premultiply(rootInv);
        const e = fullMatTmp.elements;
        const base = rowOffset + bi * 12; // 3 texels * 4 floats
        // Строка 0: X + tx
        data[base]     = e[0]; data[base + 1] = e[4]; data[base + 2] = e[8];  data[base + 3] = e[12];
        // Строка 1: Y + ty
        data[base + 4] = e[1]; data[base + 5] = e[5]; data[base + 6] = e[9];  data[base + 7] = e[13];
        // Строка 2: Z + tz
        data[base + 8] = e[2]; data[base + 9] = e[6]; data[base + 10] = e[10]; data[base + 11] = e[14];
      }
    }

    action.stop();
    action.enabled = false;
  }
  mixer.uncacheRoot(root);

  const animTex = new THREE.DataTexture(data, texWidth, texHeight, THREE.RGBAFormat, THREE.FloatType);
  animTex.minFilter = THREE.NearestFilter;
  animTex.magFilter = THREE.NearestFilter;
  animTex.generateMipmaps = false;
  animTex.flipY = false;
  animTex.needsUpdate = true;

  return { animTex, clipsMeta, bones, numBones, totalFrames };
}

/**
 * Приводит геометрию SkinnedMesh (LooseBolt / Kluch) к единому набору атрибутов
 * и переиндексирует номера костей в общий скелет для объединения в 1 BufferGeometry.
 */
function prepareSkinnedGeometry(mesh, targetBones) {
  const srcGeo = mesh.geometry;
  const posAttr = srcGeo.getAttribute('position');
  const normAttr = srcGeo.getAttribute('normal');
  const uvAttr = srcGeo.getAttribute('uv');
  const idxAttr = srcGeo.getAttribute('skinIndex');
  const wgtAttr = srcGeo.getAttribute('skinWeight');
  if (!posAttr || !idxAttr || !wgtAttr) return null;

  const vertCount = posAttr.count;
  const outGeo = new THREE.BufferGeometry();
  outGeo.setAttribute('position', posAttr.clone());
  if (normAttr) {
    outGeo.setAttribute('normal', normAttr.clone());
  }
  if (uvAttr) {
    outGeo.setAttribute('uv', uvAttr.clone());
  } else {
    outGeo.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array(vertCount * 2), 2));
  }

  // Маппинг локальных индексов костей меша -> индексы канонического скелета LOD0
  const targetMap = new Map();
  for (let i = 0; i < targetBones.length; i++) {
    targetMap.set(stripBonePrefix(targetBones[i].name), i);
  }
  const meshBones = (mesh.skeleton && mesh.skeleton.bones) || targetBones;
  const boneRemap = new Int32Array(meshBones.length);
  for (let i = 0; i < meshBones.length; i++) {
    const clean = stripBonePrefix(meshBones[i].name);
    const mapped = targetMap.get(clean);
    boneRemap[i] = mapped !== undefined ? mapped : 0;
  }

  const skinIdxOut = new Float32Array(vertCount * 4);
  const skinWgtOut = new Float32Array(vertCount * 4);
  for (let v = 0; v < vertCount; v++) {
    const i0 = boneRemap[Math.round(idxAttr.getX(v))] || 0;
    const i1 = boneRemap[Math.round(idxAttr.getY(v))] || 0;
    const i2 = boneRemap[Math.round(idxAttr.getZ(v))] || 0;
    const i3 = boneRemap[Math.round(idxAttr.getW(v))] || 0;
    let w0 = wgtAttr.getX(v);
    let w1 = wgtAttr.getY(v);
    let w2 = wgtAttr.getZ(v);
    let w3 = wgtAttr.getW(v);
    const sum = w0 + w1 + w2 + w3;
    const o = v * 4;
    if (sum > 1e-5) {
      const inv = 1 / sum;
      skinIdxOut[o] = i0; skinIdxOut[o + 1] = i1; skinIdxOut[o + 2] = i2; skinIdxOut[o + 3] = i3;
      skinWgtOut[o] = w0 * inv; skinWgtOut[o + 1] = w1 * inv; skinWgtOut[o + 2] = w2 * inv; skinWgtOut[o + 3] = w3 * inv;
    } else {
      skinIdxOut[o] = i0; skinIdxOut[o + 1] = 0; skinIdxOut[o + 2] = 0; skinIdxOut[o + 3] = 0;
      skinWgtOut[o] = 1; skinWgtOut[o + 1] = 0; skinWgtOut[o + 2] = 0; skinWgtOut[o + 3] = 0;
    }
  }
  outGeo.setAttribute('skinIndex', new THREE.Float32BufferAttribute(skinIdxOut, 4));
  outGeo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(skinWgtOut, 4));

  if (!normAttr) {
    outGeo.computeVertexNormals();
  }

  // Выравниваем формат index (Uint32) для mergeGeometries
  if (srcGeo.index) {
    const arr = srcGeo.index.array;
    const u32 = new Uint32Array(arr.length);
    for (let i = 0; i < arr.length; i++) u32[i] = arr[i];
    outGeo.setIndex(new THREE.BufferAttribute(u32, 1));
  } else {
    const u32 = new Uint32Array(vertCount);
    for (let i = 0; i < vertCount; i++) u32[i] = i;
    outGeo.setIndex(new THREE.BufferAttribute(u32, 1));
  }
  return outGeo;
}

function mergeSkinnedPartsFromGltf(gltf, canonicalBones) {
  const skinnedMeshes = [];
  gltf.scene.traverse((obj) => {
    if (obj.isSkinnedMesh && obj.geometry) {
      skinnedMeshes.push(obj);
    }
  });
  if (skinnedMeshes.length === 0) {
    throw new Error('MobModel3D: no SkinnedMesh found in GLTF');
  }

  const parts = [];
  let sourceMat = null;
  for (const sm of skinnedMeshes) {
    if (!sourceMat && sm.material) sourceMat = sm.material;
    const g = prepareSkinnedGeometry(sm, canonicalBones);
    if (g) parts.push(g);
  }

  let merged;
  if (parts.length === 1) {
    merged = parts[0];
  } else {
    merged = mergeGeometries(parts, false);
    for (const p of parts) p.dispose();
  }
  if (!merged) {
    throw new Error('MobModel3D: mergeGeometries returned null');
  }
  merged.computeBoundingBox();
  merged.computeBoundingSphere();

  return { geometry: merged, sourceMaterial: sourceMat };
}

const GLSL_BAYER_AND_SKIN_PARS = `
uniform highp sampler2D uBoneAnimTex;
attribute vec4 skinIndex;
attribute vec4 skinWeight;
attribute vec4 aAnimState;
attribute vec2 aMobFx;
varying vec2 vMobFx;

void evalMobSkinRow(int bIdx, float w, inout vec4 accR0, inout vec4 accR1, inout vec4 accR2) {
  int bx = bIdx * 3;
  int y0 = int(aAnimState.x + 0.5);
  vec4 r0 = texelFetch(uBoneAnimTex, ivec2(bx,     y0), 0);
  vec4 r1 = texelFetch(uBoneAnimTex, ivec2(bx + 1, y0), 0);
  vec4 r2 = texelFetch(uBoneAnimTex, ivec2(bx + 2, y0), 0);
  if (aAnimState.z > 0.001) {
    int y1 = int(aAnimState.y + 0.5);
    float t = aAnimState.z;
    r0 = mix(r0, texelFetch(uBoneAnimTex, ivec2(bx,     y1), 0), t);
    r1 = mix(r1, texelFetch(uBoneAnimTex, ivec2(bx + 1, y1), 0), t);
    r2 = mix(r2, texelFetch(uBoneAnimTex, ivec2(bx + 2, y1), 0), t);
  }
  accR0 += r0 * w;
  accR1 += r1 * w;
  accR2 += r2 * w;
}
`;

const GLSL_BAYER_FN = `
varying vec2 vMobFx;
float mobBayer4x4(vec2 p) {
  vec2 f = mod(floor(p), 4.0);
  float x = f.x;
  float y = f.y;
  float lowIdx = mod(x, 2.0) + 2.0 * mod(y, 2.0);
  float highIdx = floor(x * 0.5) + 2.0 * floor(y * 0.5);
  float m0 = (lowIdx < 0.5) ? 0.0 : ((lowIdx < 1.5) ? 8.0 : ((lowIdx < 2.5) ? 12.0 : 4.0));
  float m1 = (highIdx < 0.5) ? 0.0 : ((highIdx < 1.5) ? 2.0 : ((highIdx < 2.5) ? 3.0 : 1.0));
  return (m0 + m1 + 0.5) / 16.0;
}
`;

const GLSL_SKINBASE_INJECT = `
#include <skinbase_vertex>
vMobFx = aMobFx;
vec4 br0 = vec4(0.0);
vec4 br1 = vec4(0.0);
vec4 br2 = vec4(0.0);
if (skinWeight.x > 0.0001) evalMobSkinRow(int(skinIndex.x + 0.5), skinWeight.x, br0, br1, br2);
if (skinWeight.y > 0.0001) evalMobSkinRow(int(skinIndex.y + 0.5), skinWeight.y, br0, br1, br2);
if (skinWeight.z > 0.0001) evalMobSkinRow(int(skinIndex.z + 0.5), skinWeight.z, br0, br1, br2);
if (skinWeight.w > 0.0001) evalMobSkinRow(int(skinIndex.w + 0.5), skinWeight.w, br0, br1, br2);
`;

const GLSL_SKINNORMAL_INJECT = `
#include <skinnormal_vertex>
vec3 skN = vec3(
  dot(br0.xyz, objectNormal),
  dot(br1.xyz, objectNormal),
  dot(br2.xyz, objectNormal)
);
float skNLen = length(skN);
if (skNLen > 1e-5) objectNormal = skN / skNLen;
`;

const GLSL_SKINVERTEX_INJECT = `
#include <skinning_vertex>
vec4 mobVLocal = vec4(transformed, 1.0);
transformed = vec3(
  dot(br0, mobVLocal),
  dot(br1, mobVLocal),
  dot(br2, mobVLocal)
);
transformed.y -= aMobFx.y * 0.16;
`;

function createInstancedStandardMaterial(sourceMaterial, boneAnimTex) {
  const texMap = sourceMaterial && sourceMaterial.map ? sourceMaterial.map : null;
  if (texMap) {
    texMap.anisotropy = 4;
  }
  const mat = new THREE.MeshStandardMaterial({
    map: texMap,
    roughness: sourceMaterial && sourceMaterial.roughness != null ? sourceMaterial.roughness : 0.62,
    metalness: sourceMaterial && sourceMaterial.metalness != null ? sourceMaterial.metalness : 0.25,
    side: THREE.FrontSide,
    transparent: false
  });
  mat.customProgramCacheKey = () => 'mob-inst-skin-std-v1';
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uBoneAnimTex = { value: boneAnimTex };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\n${GLSL_BAYER_AND_SKIN_PARS}`)
      .replace('#include <skinbase_vertex>', GLSL_SKINBASE_INJECT)
      .replace('#include <skinnormal_vertex>', GLSL_SKINNORMAL_INJECT)
      .replace('#include <skinning_vertex>', GLSL_SKINVERTEX_INJECT);

    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${GLSL_BAYER_FN}`)
      .replace(
        '#include <clipping_planes_fragment>',
        `#include <clipping_planes_fragment>\nif (vMobFx.y > 0.004 && vMobFx.y >= mobBayer4x4(gl_FragCoord.xy)) discard;`
      )
      .replace(
        '#include <emissivemap_fragment>',
        `#include <emissivemap_fragment>\ntotalEmissiveRadiance += vec3(0.95, 0.28, 0.12) * vMobFx.x;`
      );
  };
  return mat;
}

function createInstancedDepthMaterial(boneAnimTex) {
  const mat = new THREE.MeshDepthMaterial({
    depthPacking: THREE.RGBADepthPacking,
    side: THREE.FrontSide
  });
  mat.customProgramCacheKey = () => 'mob-inst-skin-depth-v1';
  mat.onBeforeCompile = (shader) => {
    shader.uniforms.uBoneAnimTex = { value: boneAnimTex };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\n${GLSL_BAYER_AND_SKIN_PARS}`)
      .replace('#include <skinbase_vertex>', GLSL_SKINBASE_INJECT)
      .replace('#include <skinning_vertex>', GLSL_SKINVERTEX_INJECT);

    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', `#include <common>\n${GLSL_BAYER_FN}`)
      .replace(
        '#include <clipping_planes_fragment>',
        `#include <clipping_planes_fragment>\nif (vMobFx.y > 0.004 && vMobFx.y >= mobBayer4x4(gl_FragCoord.xy)) discard;`
      );
  };
  return mat;
}

function createSharedGroundShadowMaterial() {
  const sz = 64;
  const cv = document.createElement('canvas');
  cv.width = sz;
  cv.height = sz;
  const ctx = cv.getContext('2d');
  const g = ctx.createRadialGradient(sz * 0.5, sz * 0.5, 2, sz * 0.5, sz * 0.5, sz * 0.5);
  g.addColorStop(0.0, 'rgba(0,0,0,0.44)');
  g.addColorStop(0.55, 'rgba(0,0,0,0.18)');
  g.addColorStop(1.0, 'rgba(0,0,0,0.0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, sz, sz);
  const tex = new THREE.CanvasTexture(cv);
  tex.generateMipmaps = false;
  tex.minFilter = THREE.LinearFilter;
  return new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -1
  });
}

function attachInstanceBuffers(geo, capacity) {
  const animArr = new Float32Array(capacity * 4);
  const fxArr = new Float32Array(capacity * 2);
  const animAttr = new THREE.InstancedBufferAttribute(animArr, 4);
  animAttr.setUsage(THREE.DynamicDrawUsage);
  const fxAttr = new THREE.InstancedBufferAttribute(fxArr, 2);
  fxAttr.setUsage(THREE.DynamicDrawUsage);
  geo.setAttribute('aAnimState', animAttr);
  geo.setAttribute('aMobFx', fxAttr);
  return { animAttr, fxAttr };
}

class MobInstancedHandle {
  constructor(archetype, key, opts) {
    this.archetype = archetype;
    this.mobId = archetype.mobId;
    this.key = key;
    this.anchor = opts.anchor;
    this.baseScale = opts.baseScale || 1.35;
    this.nativeHeight = archetype.nativeHeight || 1.35;
    this.deathHoldSec = opts.deathHoldSec != null ? opts.deathHoldSec : 0.9;
    this.deathFadeSec = opts.deathFadeSec != null ? opts.deathFadeSec : 0.95;

    this.lodTier = 0;
    this.moving = false;
    this.moveSpeed = 0;
    this.selected = false;
    this.dying = false;
    this.attackRem = 0;
    this.attackClip = 'attack';
    this.deathClip = 'die';
    this.deathElapsed = 0;
    this.hitFlash = 0;
    this.deathFade = 0;
    this._attackToggle = 0;
    this._stepAccum = Math.random() * 0.1;

    this.curClip = 'idle';
    this.curTime = Math.random() * 2.5;
    this.prevClip = 'idle';
    this.prevTime = this.curTime;
    this.blendT = 1.0;
    this.blendDur = 0.15;

    this.lastSlot = -1;
    this.disposed = false;
  }

  _switchClip(nextName, restart, blendDur) {
    const target = this.archetype.resolveClip(nextName);
    if (!target) return;
    if (this.curClip === target.name && !restart) return;
    this.prevClip = this.curClip;
    this.prevTime = this.curTime;
    this.curClip = target.name;
    this.curTime = restart ? 0 : this.curTime;
    this.blendT = 0.0;
    this.blendDur = blendDur > 0 ? blendDur : 0.14;
  }

  setMoving(moving, speed) {
    if (this.dying || this.disposed) return;
    this.moving = !!moving;
    this.moveSpeed = Number.isFinite(speed) ? speed : (this.moving ? 2.5 : 0);
  }

  playAttack(isSkill) {
    if (this.dying || this.disposed) return;
    this._attackToggle = (this._attackToggle + 1) & 1;
    const pref = isSkill ? 'attack' : (this._attackToggle ? 'attack' : 'punch');
    const clipMeta = this.archetype.resolveClip(pref);
    if (!clipMeta) return;
    this.attackClip = clipMeta.name;
    this.attackRem = Math.min(1.15, Math.max(0.6, clipMeta.duration * 0.72));
    this._switchClip(this.attackClip, true, 0.08);
  }

  playDeath(knockback) {
    if (this.disposed || this.dying) return;
    this.dying = true;
    this.moving = false;
    this.attackRem = 0;
    this.deathElapsed = 0;
    this.deathFade = 0;
    const preferBack = knockback || Math.random() < 0.35;
    const clipMeta = this.archetype.resolveClip(preferBack ? 'death_back' : 'die');
    this.deathClip = clipMeta ? clipMeta.name : 'idle';
    if (clipMeta) {
      // Начинаем растворение после большей части падения тела на землю
      this.deathHoldSec = Math.max(this.deathHoldSec, clipMeta.duration * 0.78);
    }
    this._switchClip(this.deathClip, true, 0.08);
  }

  resetAlive() {
    this.dying = false;
    this.deathElapsed = 0;
    this.deathFade = 0;
    this.hitFlash = 0;
    this.attackRem = 0;
    this._switchClip('idle', true, 0.1);
  }

  playHitFlash(amount) {
    if (this.disposed) return;
    this.hitFlash = Math.max(this.hitFlash, amount != null ? amount : 1.0);
  }

  setSelected(val) {
    this.selected = !!val;
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.archetype.removeInstance(this.key);
  }
}

class MobArchetype {
  constructor(mobId, desc) {
    this.mobId = mobId;
    this.desc = desc;
    this.nativeHeight = desc.nativeHeight || 1.35;
    this.ready = false;
    this.loadPromise = null;

    this.boneAnimTex = null;
    this.clipsMeta = {};
    this.depthMat = null;
    this.shadowDiskGeo = null;
    this.shadowDiskMat = null;
    this.shadowDiskMesh = null;
    this.shadowQuality = 'medium';

    // 3 LOD-тира [LOD0, LOD1, LOD2]
    this.tiers = [];
    this.instances = new Map();
    this.scene = null;
  }

  resolveClip(name) {
    const key = String(name || '').toLowerCase();
    return this.clipsMeta[key] || this.clipsMeta.idle || Object.values(this.clipsMeta)[0] || null;
  }

  async ensureLoaded() {
    if (this.ready) return this;
    if (this.loadPromise) return this.loadPromise;

    this.loadPromise = (async () => {
      const base = this.desc.basePath;
      const fistQuats = this.mobId === 'loose_bolt' ? LOCKED_FIST_QUATERNIONS_LOOSE_BOLT : null;

      // Грузим все 3 LOD GLB параллельно (LOD0 — 649KB с клипами, LOD1 — 65KB, LOD2 — 40KB)
      const [gltf0, gltf1, gltf2] = await Promise.all([
        loadGltf(base + '/' + this.desc.lod0),
        this.desc.lod1 ? loadGltf(base + '/' + this.desc.lod1) : Promise.resolve(null),
        this.desc.lod2 ? loadGltf(base + '/' + this.desc.lod2) : Promise.resolve(null)
      ]);

      let primaryMesh0 = null;
      gltf0.scene.traverse((o) => {
        if (!primaryMesh0 && o.isSkinnedMesh && /loosebolt/i.test(o.name)) {
          primaryMesh0 = o;
        }
      });
      if (!primaryMesh0) {
        gltf0.scene.traverse((o) => {
          if (!primaryMesh0 && o.isSkinnedMesh) primaryMesh0 = o;
        });
      }
      if (!primaryMesh0) {
        throw new Error('MobModel3D: primary SkinnedMesh missing in ' + this.desc.lod0);
      }

      const baked = bakeClipsToDataTexture(gltf0, primaryMesh0, fistQuats);
      this.boneAnimTex = baked.animTex;
      this.clipsMeta = baked.clipsMeta;
      this.depthMat = createInstancedDepthMaterial(this.boneAnimTex);

      const gltfList = [gltf0, gltf1 || gltf0, gltf2 || gltf1 || gltf0];
      const initCaps = [24, 32, 48];
      for (let tierIdx = 0; tierIdx < 3; tierIdx++) {
        const { geometry, sourceMaterial } = mergeSkinnedPartsFromGltf(gltfList[tierIdx], baked.bones);
        const material = createInstancedStandardMaterial(sourceMaterial, this.boneAnimTex);
        const cap = initCaps[tierIdx];
        const tierGeo = geometry.clone();
        const bufs = attachInstanceBuffers(tierGeo, cap);
        geometry.dispose();

        const mesh = new THREE.InstancedMesh(tierGeo, material, cap);
        mesh.name = `MobInstanced_${this.mobId}_LOD${tierIdx}`;
        mesh.count = 0;
        mesh.visible = false;
        mesh.frustumCulled = false; // управление видимостью через L2VisibilityManager и count
        mesh.castShadow = (tierIdx === 0 && this.shadowQuality !== 'off');
        mesh.receiveShadow = (tierIdx <= 1);
        if (tierIdx === 0) {
          mesh.customDepthMaterial = this.depthMat;
        }
        mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1);
        mesh.userData.mobInstancerId = this.mobId;
        mesh.userData.mobInstancerTier = tierIdx;

        this.tiers.push({
          tierIdx,
          mesh,
          baseGeometry: tierGeo,
          material,
          capacity: cap,
          animAttr: bufs.animAttr,
          fxAttr: bufs.fxAttr,
          slotToKey: new Array(cap),
          count: 0
        });
      }

      // Общий инстансный диск тени на земле (для LOD1/LOD2 и для LOD0 при выключенных тенях)
      const sGeo = new THREE.CircleGeometry(0.52, 14);
      sGeo.rotateX(-Math.PI / 2);
      this.shadowDiskGeo = sGeo;
      this.shadowDiskMat = createSharedGroundShadowMaterial();
      const sCap = 64;
      const sMesh = new THREE.InstancedMesh(sGeo, this.shadowDiskMat, sCap);
      sMesh.name = `MobShadowDisk_${this.mobId}`;
      sMesh.count = 0;
      sMesh.visible = false;
      sMesh.frustumCulled = false;
      sMesh.renderOrder = -1;
      this.shadowDiskMesh = { mesh: sMesh, capacity: sCap };

      if (this.scene) {
        this._attachToScene(this.scene);
      }

      this.ready = true;
      return this;
    })();

    return this.loadPromise;
  }

  _attachToScene(scene) {
    this.scene = scene;
    for (const t of this.tiers) {
      if (t.mesh.parent !== scene) scene.add(t.mesh);
    }
    if (this.shadowDiskMesh && this.shadowDiskMesh.mesh.parent !== scene) {
      scene.add(this.shadowDiskMesh.mesh);
    }
  }

  _ensureTierCapacity(tier, needed) {
    if (needed <= tier.capacity) return;
    let nextCap = tier.capacity;
    while (nextCap < needed) nextCap *= 2;

    const newGeo = tier.baseGeometry.clone();
    const newBufs = attachInstanceBuffers(newGeo, nextCap);
    newBufs.animAttr.array.set(tier.animAttr.array);
    newBufs.fxAttr.array.set(tier.fxAttr.array);

    const newMesh = new THREE.InstancedMesh(newGeo, tier.material, nextCap);
    newMesh.name = tier.mesh.name;
    newMesh.frustumCulled = false;
    newMesh.castShadow = tier.mesh.castShadow;
    newMesh.receiveShadow = tier.mesh.receiveShadow;
    if (tier.tierIdx === 0) newMesh.customDepthMaterial = this.depthMat;
    newMesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1);
    newMesh.userData = { ...tier.mesh.userData };
    for (let i = 0; i < tier.capacity; i++) {
      const m4 = new THREE.Matrix4();
      tier.mesh.getMatrixAt(i, m4);
      newMesh.setMatrixAt(i, m4);
    }

    const parent = tier.mesh.parent || this.scene;
    if (parent) {
      parent.remove(tier.mesh);
      parent.add(newMesh);
    }
    tier.mesh.geometry.dispose();
    tier.mesh.dispose();
    tier.mesh = newMesh;
    tier.baseGeometry = newGeo;
    tier.animAttr = newBufs.animAttr;
    tier.fxAttr = newBufs.fxAttr;
    tier.capacity = nextCap;
    tier.slotToKey.length = nextCap;
  }

  _ensureShadowCapacity(needed) {
    const sd = this.shadowDiskMesh;
    if (!sd || needed <= sd.capacity) return;
    let nextCap = sd.capacity;
    while (nextCap < needed) nextCap *= 2;
    const newMesh = new THREE.InstancedMesh(this.shadowDiskGeo, this.shadowDiskMat, nextCap);
    newMesh.name = sd.mesh.name;
    newMesh.frustumCulled = false;
    newMesh.renderOrder = -1;
    const parent = sd.mesh.parent || this.scene;
    if (parent) {
      parent.remove(sd.mesh);
      parent.add(newMesh);
    }
    sd.mesh.dispose();
    sd.mesh = newMesh;
    sd.capacity = nextCap;
  }

  setShadowQuality(mode) {
    this.shadowQuality = mode || 'medium';
    if (this.tiers[0]) {
      this.tiers[0].mesh.castShadow = (this.shadowQuality !== 'off');
    }
  }

  createInstance(key, opts) {
    const existing = this.instances.get(key);
    if (existing && !existing.disposed) return existing;
    const h = new MobInstancedHandle(this, key, opts);
    this.instances.set(key, h);
    if (opts && opts.anchor && opts.anchor.parent) {
      // Находим корень Scene
      let p = opts.anchor.parent;
      while (p.parent) p = p.parent;
      if (p.isScene) {
        this.scene = p;
        if (this.ready) this._attachToScene(p);
      }
    }
    this.ensureLoaded().catch((e) => console.warn('[MobModel3D] load error:', e));
    return h;
  }

  removeInstance(key) {
    this.instances.delete(key);
  }

  resolveHitKey(instancedMesh, instanceId) {
    const tIdx = instancedMesh && instancedMesh.userData && instancedMesh.userData.mobInstancerTier;
    if (tIdx == null || instanceId == null || instanceId < 0) return null;
    const tier = this.tiers[tIdx];
    if (!tier || instanceId >= tier.count) return null;
    return tier.slotToKey[instanceId] || null;
  }

  _stepHandleAnimation(h, dt, animStepDt, tierIdx) {
    // 1. Логика смерти и затухания
    if (h.dying) {
      h.deathElapsed += dt;
      if (h.deathElapsed > h.deathHoldSec) {
        h.deathFade = Math.min(1.0, (h.deathElapsed - h.deathHoldSec) / Math.max(0.1, h.deathFadeSec));
      }
      if (h.hitFlash > 0) h.hitFlash = Math.max(0, h.hitFlash - dt * 5.5);
      h._switchClip(h.deathClip, false, 0.08);
    } else {
      if (h.hitFlash > 0) h.hitFlash = Math.max(0, h.hitFlash - dt * 5.5);
      if (h.attackRem > 0) {
        h.attackRem = Math.max(0, h.attackRem - dt);
        if (h.attackRem <= 0) {
          const nextState = h.moving ? (h.moveSpeed >= 3.0 ? 'run' : 'walk') : 'idle';
          h._switchClip(nextState, false, 0.14);
        }
      } else {
        const want = h.moving ? (h.moveSpeed >= 3.0 ? 'run' : 'walk') : 'idle';
        h._switchClip(want, false, 0.16);
      }
    }

    // На LOD1/LOD2 (кроме выделенной цели или смерти) пропускаем мелкие тики между шагами
    if (tierIdx > 0 && !h.selected && !h.dying && h.attackRem <= 0) {
      const interval = tierIdx === 1 ? LOD_CONFIG.lod1StepInterval : LOD_CONFIG.lod2StepInterval;
      h._stepAccum += dt;
      if (h._stepAccum < interval) return;
      animStepDt = h._stepAccum;
      h._stepAccum = 0;
    } else {
      h._stepAccum = 0;
      animStepDt = dt;
    }

    const curMeta = this.resolveClip(h.curClip);
    if (!curMeta) return;
    const speedMult = (h.attackRem > 0) ? 1.25 : 1.0;
    if (curMeta.loop) {
      h.curTime = (h.curTime + animStepDt * speedMult) % Math.max(0.01, curMeta.duration);
    } else {
      h.curTime = Math.min(curMeta.duration, h.curTime + animStepDt * speedMult);
    }
    if (h.blendT < 1.0) {
      h.blendT = Math.min(1.0, h.blendT + animStepDt / Math.max(0.01, h.blendDur));
      const prevMeta = this.resolveClip(h.prevClip);
      if (prevMeta) {
        if (prevMeta.loop) {
          h.prevTime = (h.prevTime + animStepDt) % Math.max(0.01, prevMeta.duration);
        } else {
          h.prevTime = Math.min(prevMeta.duration, h.prevTime + animStepDt);
        }
      }
    }
  }

  _evalClipFrameSample(clipMeta, timeSec, allowSubframe) {
    const fc = clipMeta.frameCount;
    const dur = Math.max(0.001, clipMeta.duration);
    const fFloat = (timeSec / dur) * (clipMeta.loop ? fc : Math.max(1, fc - 1));
    const f0 = Math.floor(fFloat);
    let idx0;
    let idx1;
    let frac;
    if (clipMeta.loop) {
      idx0 = ((f0 % fc) + fc) % fc;
      idx1 = (idx0 + 1) % fc;
      frac = allowSubframe ? (fFloat - f0) : 0.0;
    } else {
      idx0 = Math.min(fc - 1, Math.max(0, f0));
      idx1 = Math.min(fc - 1, idx0 + 1);
      frac = allowSubframe ? Math.min(1.0, Math.max(0.0, fFloat - f0)) : 0.0;
    }
    return [clipMeta.startFrame + idx0, clipMeta.startFrame + idx1, frac];
  }

  syncAll(delta, camPos, activeScene) {
    if (activeScene && !this.scene) this.scene = activeScene;
    if (!this.ready || this.instances.size === 0) {
      for (const t of this.tiers) {
        t.count = 0;
        t.mesh.count = 0;
        t.mesh.visible = false;
      }
      if (this.shadowDiskMesh) {
        this.shadowDiskMesh.mesh.count = 0;
        this.shadowDiskMesh.mesh.visible = false;
      }
      return;
    }
    if (this.scene) this._attachToScene(this.scene);

    const dt = Math.min(0.1, Math.max(0, delta || 0));
    const bucket = [[], [], []];
    const tmpPos = new THREE.Vector3();
    const tmpQuat = new THREE.Quaternion();
    const tmpScale = new THREE.Vector3();
    const tmpMat = new THREE.Matrix4();

    // 1. Классификация по LOD с гистерезисом
    for (const [, h] of this.instances) {
      const a = h.anchor;
      if (!a || !a.visible || !a.parent) continue;

      let dist = 10;
      if (camPos) {
        const dx = a.position.x - camPos.x;
        const dy = a.position.y - camPos.y;
        const dz = a.position.z - camPos.z;
        dist = Math.sqrt(dx * dx + dy * dy + dz * dz);
      }

      if (h.selected && dist <= LOD_CONFIG.targetLod0BoostDist) {
        h.lodTier = 0;
      } else if (h.lodTier === 0) {
        if (dist > LOD_CONFIG.lod0ExitDist) h.lodTier = dist > LOD_CONFIG.lod1MaxDist ? 2 : 1;
      } else if (h.lodTier === 1) {
        if (dist < LOD_CONFIG.lod0MaxDist) h.lodTier = 0;
        else if (dist > LOD_CONFIG.lod1MaxDist) h.lodTier = 2;
      } else {
        if (dist < LOD_CONFIG.lod0MaxDist) h.lodTier = 0;
        else if (dist < LOD_CONFIG.lod1ExitDist) h.lodTier = 1;
      }
      bucket[h.lodTier].push(h);
    }

    // 2. Обновляем каждый LOD-тир одним батчем
    const useShadowDisks = [];
    const allowDirectionalShadow = (this.shadowQuality !== 'off');

    for (let tIdx = 0; tIdx < 3; tIdx++) {
      const tier = this.tiers[tIdx];
      const list = bucket[tIdx];
      const count = list.length;
      tier.count = count;

      if (count === 0) {
        tier.mesh.count = 0;
        tier.mesh.visible = false;
        continue;
      }

      this._ensureTierCapacity(tier, count);
      const im = tier.mesh;
      const animArr = tier.animAttr.array;
      const fxArr = tier.fxAttr.array;

      let minX = Infinity, minY = Infinity, minZ = Infinity;
      let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;

      for (let i = 0; i < count; i++) {
        const h = list[i];
        h.lastSlot = i;
        tier.slotToKey[i] = h.key;

        this._stepHandleAnimation(h, dt, dt, tIdx);

        // Обновляем матрицу инстанса из anchor (позиция = ноги, масштаб baseScale/nativeHeight + VFX squash)
        const a = h.anchor;
        const sFactor = h.baseScale / h.nativeHeight;
        tmpPos.copy(a.position);
        tmpQuat.copy(a.quaternion);
        tmpScale.set(a.scale.x * sFactor, a.scale.y * sFactor, a.scale.z * sFactor);
        tmpMat.compose(tmpPos, tmpQuat, tmpScale);
        im.setMatrixAt(i, tmpMat);

        if (tmpPos.x < minX) minX = tmpPos.x;
        if (tmpPos.y < minY) minY = tmpPos.y;
        if (tmpPos.z < minZ) minZ = tmpPos.z;
        if (tmpPos.x > maxX) maxX = tmpPos.x;
        if (tmpPos.y > maxY) maxY = tmpPos.y;
        if (tmpPos.z > maxZ) maxZ = tmpPos.z;

        // Вторые кадры/кроссфейд
        const curMeta = this.resolveClip(h.curClip);
        const allowSubframe = (tIdx < 2);
        let fA = 0, fB = 0, blend = 0;
        if (curMeta) {
          if (h.blendT < 0.999) {
            const prevMeta = this.resolveClip(h.prevClip);
            if (prevMeta && prevMeta !== curMeta) {
              const sPrev = this._evalClipFrameSample(prevMeta, h.prevTime, false);
              const sCur = this._evalClipFrameSample(curMeta, h.curTime, false);
              fA = sPrev[0];
              fB = sCur[0];
              blend = h.blendT;
            } else {
              const s = this._evalClipFrameSample(curMeta, h.curTime, allowSubframe);
              fA = s[0]; fB = s[1]; blend = s[2];
            }
          } else {
            const s = this._evalClipFrameSample(curMeta, h.curTime, allowSubframe);
            fA = s[0]; fB = s[1]; blend = s[2];
          }
        }

        const ao = i * 4;
        animArr[ao] = fA;
        animArr[ao + 1] = fB;
        animArr[ao + 2] = blend;
        animArr[ao + 3] = 0;

        const fo = i * 2;
        fxArr[fo] = h.hitFlash;
        fxArr[fo + 1] = h.deathFade;

        if (tIdx > 0 || !allowDirectionalShadow) {
          useShadowDisks.push(h);
        }
      }

      im.count = count;
      im.visible = true;
      im.instanceMatrix.needsUpdate = true;
      tier.animAttr.needsUpdate = true;
      tier.fxAttr.needsUpdate = true;

      // КРИТИЧНО для THREE.InstancedMesh.raycast(): ограничивающая сфера охватывает все активные инстансы!
      const cx = (minX + maxX) * 0.5;
      const cy = (minY + maxY) * 0.5 + 0.7;
      const cz = (minZ + maxZ) * 0.5;
      const dx = maxX - minX;
      const dy = maxY - minY;
      const dz = maxZ - minZ;
      im.boundingSphere.center.set(cx, cy, cz);
      im.boundingSphere.radius = Math.sqrt(dx * dx + dy * dy + dz * dz) * 0.5 + 2.5;
    }

    // 3. Общие тени-пятна на земле для дальних мобов / режима shadows: off
    if (this.shadowDiskMesh) {
      const sCount = useShadowDisks.length;
      if (sCount === 0) {
        this.shadowDiskMesh.mesh.count = 0;
        this.shadowDiskMesh.mesh.visible = false;
      } else {
        this._ensureShadowCapacity(sCount);
        const sm = this.shadowDiskMesh.mesh;
        for (let i = 0; i < sCount; i++) {
          const h = useShadowDisks[i];
          const a = h.anchor;
          const fade = (1.0 - h.deathFade) * SHADOW_OFF_SCALE;
          tmpPos.set(a.position.x, a.position.y + 0.025, a.position.z);
          tmpQuat.identity();
          tmpScale.set(h.baseScale * 0.78 * fade, 1, h.baseScale * 0.78 * fade);
          tmpMat.compose(tmpPos, tmpQuat, tmpScale);
          sm.setMatrixAt(i, tmpMat);
        }
        sm.count = sCount;
        sm.visible = true;
        sm.instanceMatrix.needsUpdate = true;
      }
    }
  }

  getRaycastMeshes() {
    const out = [];
    for (const t of this.tiers) {
      if (t.mesh && t.count > 0 && t.mesh.visible) {
        out.push(t.mesh);
      }
    }
    return out;
  }

  getStats() {
    const counts = this.tiers.map(t => t.count);
    return {
      mobId: this.mobId,
      ready: this.ready,
      totalActive: counts[0] + counts[1] + counts[2],
      lod0: counts[0] || 0,
      lod1: counts[1] || 0,
      lod2: counts[2] || 0,
      drawCalls: (counts[0] > 0 ? 1 : 0) + (counts[1] > 0 ? 1 : 0) + (counts[2] > 0 ? 1 : 0)
    };
  }
}

const _archetypes = new Map();

function ensureArchetype(mobId) {
  let arch = _archetypes.get(mobId);
  if (arch) return arch;
  const desc = getMobModelDesc(mobId);
  if (!desc) return null;
  arch = new MobArchetype(mobId, desc);
  _archetypes.set(mobId, arch);
  return arch;
}

export function has3DModel(mobId) {
  return !!getMobModelDesc(mobId);
}

export async function preloadAssets() {
  const map = getMobMap();
  if (!map) return [];
  const tasks = [];
  for (const mobId of Object.keys(map)) {
    const desc = getMobModelDesc(mobId);
    if (!desc) continue;
    const arch = ensureArchetype(mobId);
    if (arch) tasks.push(arch.ensureLoaded());
  }
  return Promise.all(tasks);
}

/**
 * Прогрев шейдерных пайплайнов (MeshStandard + customDepthMaterial) в скрытом 1x1 проходе
 * при загрузке мира, чтобы первое появление 3D-мобов не вызывало фриз компиляции GLSL.
 */
export async function warmupPipeline(renderer, camera, scene) {
  if (!renderer || !camera || !scene) return;
  try {
    await preloadAssets();
    const dummyMat = new THREE.Matrix4().makeScale(0.0001, 0.0001, 0.0001);
    const dir = new THREE.Vector3();
    camera.getWorldDirection(dir);
    dummyMat.setPosition(
      camera.position.x + dir.x * 2,
      camera.position.y + dir.y * 2,
      camera.position.z + dir.z * 2
    );

    const touched = [];
    for (const [, arch] of _archetypes) {
      if (!arch.ready) continue;
      arch._attachToScene(scene);
      for (const tier of arch.tiers) {
        if (tier.count === 0) {
          tier.mesh.setMatrixAt(0, dummyMat);
          tier.mesh.count = 1;
          tier.mesh.visible = true;
          tier.mesh.instanceMatrix.needsUpdate = true;
          touched.push(tier.mesh);
        }
      }
      if (arch.shadowDiskMesh && arch.shadowDiskMesh.mesh.count === 0) {
        const sm = arch.shadowDiskMesh.mesh;
        sm.setMatrixAt(0, dummyMat);
        sm.count = 1;
        sm.visible = true;
        sm.instanceMatrix.needsUpdate = true;
        touched.push(sm);
      }
    }

    if (touched.length > 0) {
      const rt = new THREE.WebGLRenderTarget(1, 1);
      const prevTarget = renderer.getRenderTarget();
      const prevAutoClear = renderer.autoClear;
      renderer.autoClear = true;
      renderer.setRenderTarget(rt);
      renderer.render(scene, camera);
      renderer.setRenderTarget(prevTarget);
      renderer.autoClear = prevAutoClear;
      rt.dispose();

      for (const m of touched) {
        m.count = 0;
        m.visible = false;
      }
    }
  } catch (e) {
    console.warn('[MobModel3D] warmupPipeline warning:', e);
  }
}

export function createMobInstance(mobId, key, opts) {
  const arch = ensureArchetype(mobId);
  if (!arch) return null;
  return arch.createInstance(key, opts);
}

export function syncAll(delta, camera, scene) {
  const camPos = camera ? camera.position : null;
  for (const [, arch] of _archetypes) {
    arch.syncAll(delta, camPos, scene);
  }
}

export function getEnemyMeshes() {
  const out = [];
  for (const [, arch] of _archetypes) {
    const list = arch.getRaycastMeshes();
    for (let i = 0; i < list.length; i++) out.push(list[i]);
  }
  return out;
}

export function resolveEnemyHitKey(hit) {
  if (!hit || !hit.object) return null;
  const ud = hit.object.userData;
  if (!ud || !ud.mobInstancerId) return null;
  const arch = _archetypes.get(ud.mobInstancerId);
  if (!arch) return null;
  return arch.resolveHitKey(hit.object, hit.instanceId);
}

export function updateShadowQuality(mode) {
  for (const [, arch] of _archetypes) {
    arch.setShadowQuality(mode);
  }
}

export function getStats() {
  const res = {};
  for (const [id, arch] of _archetypes) {
    res[id] = arch.getStats();
  }
  return res;
}
