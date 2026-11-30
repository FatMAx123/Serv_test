// ============================================================
//  TESTS / FOLIAGE-LOD.TEST.JS
//  Регрессия травы и цветов (field_poppy_*_LOD2, matted_pratia_*_LOD1):
//   - одиночный меш _LOD1/_LOD2 без базового LOD0 не должен оставлять
//     batch.subMeshes пустым или скрываться в _cloneFbxModel;
//   - многоуровневый кит (база + _LOD1/_LOD2) по-прежнему делит ярусы;
//   - addInstance помечает _foliageDirty = true;
//   - SceneEditor.update() не затеняется дублем и обновляет видимость зелени.
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');

function makeMockThree() {
  class Box3 {
    constructor() {
      this.min = { x: 0, y: 0, z: 0 };
      this.max = { x: 1, y: 1, z: 1 };
    }
    setFromObject() { return this; }
    getCenter(v) { return v.set(0, 0.5, 0); }
    getSize(v) { return v.set(1, 1, 1); }
    isEmpty() { return false; }
    union() { return this; }
  }
  class Vec3 {
    constructor(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; }
    set(x, y, z) { this.x = x; this.y = y; this.z = z; return this; }
    copy(v) { this.x = v.x; this.y = v.y; this.z = v.z; return this; }
    multiplyScalar(s) { this.x *= s; this.y *= s; this.z *= s; return this; }
  }
  class Quat {
    constructor() { this.x = 0; this.y = 0; this.z = 0; this.w = 1; }
    copy(q) { this.x = q.x; this.y = q.y; this.z = q.z; this.w = q.w; return this; }
  }
  class Color { constructor(c) { this.c = c; } }
  class Mat {
    constructor(opts = {}) { Object.assign(this, opts); }
    clone() { return new Mat({ ...this, userData: this.userData ? { ...this.userData } : undefined }); }
  }
  class Geo {
    constructor(vertCount = 24) {
      this.attributes = { position: { count: vertCount }, normal: { count: vertCount }, uv: { count: vertCount } };
      this.boundingBox = new Box3();
    }
    clone() { return new Geo(this.attributes.position.count); }
    applyMatrix4() { return this; }
    computeVertexNormals() {}
    computeBoundingBox() { this.boundingBox = new Box3(); }
  }
  class InstancedMesh {
    constructor(geo, mat, count) {
      this.geometry = geo;
      this.material = mat;
      this.count = count;
      this.visible = true;
      this.instanceMatrix = { count, needsUpdate: false };
    }
    setMatrixAt() {}
  }
  class Mesh {
    constructor(name, vertCount = 24) {
      this.name = name;
      this.isMesh = true;
      this.visible = true;
      this.geometry = new Geo(vertCount);
      this.material = new Mat({ alphaTest: 0.15, side: 2 });
      this.matrixWorld = {};
    }
    updateMatrixWorld() {}
    traverse(fn) { fn(this); }
    clone() {
      const m = new Mesh(this.name, this.geometry.attributes.position.count);
      m.visible = this.visible;
      m.material = this.material.clone();
      return m;
    }
  }
  class Group {
    constructor() { this.children = []; this.position = new Vec3(); this.scale = new Vec3(1, 1, 1); }
    add(c) { this.children.push(c); return this; }
    updateMatrixWorld() {}
    traverse(fn) {
      fn(this);
      for (const c of this.children) {
        if (c.traverse) c.traverse(fn);
        else fn(c);
      }
    }
    clone(deep) {
      const g = new Group();
      if (deep) for (const c of this.children) g.add(c.clone(deep));
      return g;
    }
  }
  return {
    THREE: {
      Group, Mesh, InstancedMesh, Box3, Vector3: Vec3, Quaternion: Quat, Color,
      Object3D: function () { this.position = new Vec3(); this.rotation = new Vec3(); this.scale = new Vec3(1, 1, 1); this.matrix = {}; this.updateMatrix = () => {}; },
      MeshBasicMaterial: Mat, MeshLambertMaterial: Mat, DoubleSide: 2, FrontSide: 0,
      BufferGeometry: Geo, Matrix4: function () {}, Euler: function () {},
    },
    Group, Mesh,
  };
}

function loadWorldContentWithMock() {
  const code = fs.readFileSync(path.join(ROOT, 'client', 'js', 'world-content.js'), 'utf8');
  const { THREE, Group, Mesh } = makeMockThree();
  const win = { THREE, PropsLibrary: { getById: () => null, items: [] } };
  const sandbox = {
    window: win, console, Math, Map, Set, Array, Object, String, Number, Boolean, JSON, Date, RegExp, Error, Promise,
    setTimeout, clearTimeout, THREE, document: { createElement: () => ({}) }, performance: { now: () => 0 },
    PropsLibrary: win.PropsLibrary,
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(code, sandbox, { filename: 'client/js/world-content.js' });
  const wc = new win.WorldContent({ THREE, scene: { add: () => {}, remove: () => {} } });
  return { wc, Group, Mesh };
}

module.exports = function (t) {
  t.suite('foliage-lod: _LOD1/_LOD2 без базового меша попадают в LOD0');
  const { wc, Group, Mesh } = loadWorldContentWithMock();
  const fi = wc.foliageInstancer;

  const poppyRoot = new Group();
  poppyRoot.add(new Mesh('_200u_VarA_LOD2', 738));
  const poppyBatch = { fileName: 'field_poppy_a.fbx', subMeshes: [], lod1SubMeshes: [], lod2SubMeshes: [], isTree: false, isGroundcover: true };
  fi._buildSubMeshesFromTemplate(poppyBatch, poppyRoot);
  t.ok(poppyBatch.subMeshes.length === 1, 'field_poppy_a.fbx (*_LOD2) создаёт subMeshes для LOD0');
  t.ok(poppyBatch.lod1SubMeshes.length === 1 && poppyBatch.lod2SubMeshes.length === 1, 'сохраняет геометрию и на LOD1/LOD2');

  const pratiaRoot = new Group();
  pratiaRoot.add(new Mesh('_d19c_VarA_LOD1', 1044));
  const pratiaBatch = { fileName: 'matted_pratia_a.fbx', subMeshes: [], lod1SubMeshes: [], lod2SubMeshes: [], isTree: false, isGroundcover: true };
  fi._buildSubMeshesFromTemplate(pratiaBatch, pratiaRoot);
  t.ok(pratiaBatch.subMeshes.length === 1, 'matted_pratia_a.fbx (*_LOD1) создаёт subMeshes для LOD0');

  const poppyClone = wc._cloneFbxModel(poppyRoot);
  const poppyMesh = poppyClone.children[0];
  t.eq(poppyMesh.visible, true, '_cloneFbxModel оставляет видимым одиночный _LOD2 без базового меша');

  t.suite('foliage-lod: многоуровневый кит с базой по-прежнему делит LOD-ярусы');
  const kitRoot = new Group();
  kitRoot.add(new Mesh('column_base', 600));
  kitRoot.add(new Mesh('column_base_LOD1', 250));
  kitRoot.add(new Mesh('column_base_LOD2', 80));
  const kitBatch = { fileName: 'operators/opt_column.glb', subMeshes: [], lod1SubMeshes: [], lod2SubMeshes: [], isSolidKit: true };
  fi._buildSubMeshesFromTemplate(kitBatch, kitRoot);
  t.eq(kitBatch.subMeshes.length, 1, 'базовый меш попадает в subMeshes');
  t.eq(kitBatch.lod1SubMeshes.length, 1, '_LOD1 попадает в lod1SubMeshes');
  t.eq(kitBatch.lod2SubMeshes.length, 1, '_LOD2 попадает в lod2SubMeshes');

  const kitClone = wc._cloneFbxModel(kitRoot);
  t.eq(kitClone.children[0].visible, true, 'в неинстансированном клоне кита виден базовый меш');
  t.eq(kitClone.children[1].visible, false, 'в неинстансированном клоне кита _LOD1 скрыт');
  t.eq(kitClone.children[2].visible, false, 'в неинстансированном клоне кита _LOD2 скрыт');

  t.suite('foliage-lod: addInstance и редакторская кисть');
  wc._fbxPropCache.set('matted_pratia_a.fbx', pratiaRoot);
  fi.addInstance({
    id: 'foliage_matted_pratia_a_test',
    modelId: 'matted_pratia_a',
    modelFile: 'matted_pratia_a.fbx',
    position: { x: 1, y: 2, z: 3 },
    isFoliage: true,
  });
  t.eq(fi._foliageDirty, true, 'addInstance помечает _foliageDirty = true');

  const editorSrc = fs.readFileSync(path.join(ROOT, 'client', 'js', 'editor.js'), 'utf8');
  const updateMatches = editorSrc.match(/^\s{4}update\(\)\s*\{/gm) || [];
  t.eq(updateMatches.length, 1, 'SceneEditor имеет ровно один метод update() (не затеняется дублем)');
  t.ok(/id="btn-foliage-all-flowers"/.test(editorSrc), 'в панели кисти есть кнопка «Все цветы»');
  t.ok(/id="btn-foliage-all-grass"/.test(editorSrc), 'в панели кисти есть кнопка «Вся трава»');
  t.ok(/fInst\.updateVisibility\(this\.camera/.test(editorSrc), 'SceneEditor.update() обновляет видимость FoliageInstancer при полёте');
};
