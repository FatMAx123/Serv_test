// ============================================================
//  SCRIPTS / BUILD-CLIENT.JS
//  Сборка ультра-чистого продакшен-клиента Project Steam для Render.com
//  Включает ИСКЛЮЧИТЕЛЬНО то, что реально используется в коде игры.
//  Удаляет весь балласт: неиспользуемые FBX, дубликаты PNG, неиспользуемый HUD.
// ============================================================
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const CLIENT_DIR = path.join(ROOT, 'client');
const SHARED_DIR = path.join(ROOT, 'shared');
const DIST_DIR = path.join(ROOT, 'dist', 'client');

console.log('============================================================');
console.log('🚀 [BUILD-CLIENT] Сборка 100% чистого клиента Project Steam');
console.log('============================================================\n');

// 1. Индексируем весь исходный код клиента и shared для поиска ссылок
console.log('🔍 Индексация исходного кода для выявления неиспользуемых ассетов...');
let allCodeText = '';
function collectText(dir) {
  if (!fs.existsSync(dir)) return;
  for (const it of fs.readdirSync(dir, { withFileTypes: true })) {
    const sp = path.join(dir, it.name);
    if (it.isDirectory()) {
      if (it.name === 'node_modules' || it.name === '.git' || it.name === 'assets') continue;
      collectText(sp);
    } else if (/\.(js|html|css|json)$/i.test(it.name)) {
      allCodeText += '\n' + fs.readFileSync(sp, 'utf8');
    }
  }
}
collectText(CLIENT_DIR);
collectText(SHARED_DIR);

// 2. Получаем список реально размещенных в мире FBX-пропсов (по запечённому миру:
//    удалённое в редакторе не тянет свои модели в релиз)
const overridesPath = path.join(SHARED_DIR, 'editor-overrides.json');
const usedPropsFbx = new Set();
if (fs.existsSync(overridesPath)) {
  try {
    const overrides = require('./bake-world.js').bakeFromFile(overridesPath).world;
    (overrides.customProps || []).forEach(x => {
      const m = x.modelFile || (x.modelId ? x.modelId : x.meshType);
      if (m && m !== 'scene_ref' && m !== 'collision_box' && m !== 'crate' && m !== 'barrel' && m !== 'watchtower') {
        usedPropsFbx.add(/\.(fbx|glb|gltf|obj)$/i.test(m) ? m : m + '.fbx');
      }
    });
  } catch (e) {
    console.warn('⚠️ Ошибка чтения editor-overrides.json:', e.message);
  }
}
console.log(`🌲 Реально размещенных FBX-пропсов в мире: ${usedPropsFbx.size}`);

// 3. Активные 3D-модели оружия
const activeWeaponFbx = new Set(['novice.fbx', 'magic_mace.fbx']);

// 4. Только боевые HTML файлы
const GAME_HTML_FILES = new Set([
  'index.html',
  'menu.html',
  'character-select.html',
  'game.html',
  '404.html',
  'favicon.ico',
  'robots.txt'
]);

let totalFiles = 0;
let totalBytes = 0;

function copyFileSafe(src, dest) {
  const dir = path.dirname(dest);
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
  fs.copyFileSync(src, dest);
  totalFiles++;
  totalBytes += fs.statSync(dest).size;
}

function copyDirFiltered(srcDir, destDir, fileFilter) {
  if (!fs.existsSync(srcDir)) return;
  for (const it of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const srcPath = path.join(srcDir, it.name);
    const destPath = path.join(destDir, it.name);
    if (it.isDirectory()) {
      if (it.name === '_raw' || it.name === 'node_modules' || it.name === '.git' || it.name.endsWith('.fbm') || it.name === 'raw') continue;
      copyDirFiltered(srcPath, destPath, fileFilter);
    } else if (it.isFile()) {
      if (/\.(ps1|bat|cmd|sh|map|pdb|tmp|bak)$/i.test(it.name)) continue;
      if (!fileFilter || fileFilter(it.name, srcPath)) {
        copyFileSafe(srcPath, destPath);
      }
    }
  }
}

// Очистка старой директории dist/client
if (fs.existsSync(DIST_DIR)) {
  console.log('🧹 Очистка предыдущего билда dist/client...');
  try {
    fs.rmSync(DIST_DIR, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  } catch (e) {
    const entries = fs.readdirSync(DIST_DIR);
    for (const ent of entries) {
      try {
        fs.rmSync(path.join(DIST_DIR, ent), { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
      } catch (_) { }
    }
  }
}
fs.mkdirSync(DIST_DIR, { recursive: true });

// 1. Корневые HTML файлы игры
console.log('📄 Копирование игровых экранов (menu, character-select, game)...');
for (const htmlFile of GAME_HTML_FILES) {
  const src = path.join(CLIENT_DIR, htmlFile);
  if (htmlFile === 'index.html') {
    const entryRedirect = `<!DOCTYPE html><html><head><meta charset="UTF-8"><meta http-equiv="refresh" content="0; url=menu.html"><title>Project Steam</title><script>location.replace('menu.html');</script></head><body></body></html>`;
    fs.writeFileSync(path.join(DIST_DIR, 'index.html'), entryRedirect, 'utf8');
    totalFiles++;
    totalBytes += fs.statSync(path.join(DIST_DIR, 'index.html')).size;
    continue;
  }
  if (fs.existsSync(src)) {
    if (htmlFile === 'menu.html') {
      let content = fs.readFileSync(src, 'utf8');
      // Исключаем dev-кнопку шоурума из релизного продакшн-билда
      content = content.replace(/<a[^>]*id="mm-btn-showroom"[^>]*>[\s\S]*?<\/a>\r?\n?/gi, '');
      content = content.replace(/\/\/ Автоматическое отображение кнопки 3D Шоурума[\s\S]*?if \(btnShowroom\) btnShowroom\.style\.display = 'flex';\r?\n?\s*}/gi, '');
      const dest = path.join(DIST_DIR, htmlFile);
      const dir = path.dirname(dest);
      if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(dest, content, 'utf8');
      totalFiles++;
      totalBytes += fs.statSync(dest).size;
    } else {
      copyFileSafe(src, path.join(DIST_DIR, htmlFile));
    }
  }
}
// Блоки <!-- dev-only --> … <!-- /dev-only --> (панель тестов F9, FPS-график выбора персонажа)
// в релиз не попадают — они только в локальной папке проекта и в GM-сборке.
const DEV_ONLY_BLOCK_RE = /[ \t]*<!--\s*dev-only\s*-->[\s\S]*?<!--\s*\/dev-only\s*-->\r?\n?/gi;
for (const f of fs.readdirSync(DIST_DIR)) {
  if (!/\.html$/i.test(f)) continue;
  const p = path.join(DIST_DIR, f);
  const html = fs.readFileSync(p, 'utf8');
  const stripped = html.replace(DEV_ONLY_BLOCK_RE, '');
  if (stripped !== html) {
    fs.writeFileSync(p, stripped, 'utf8');
    totalBytes += Buffer.byteLength(stripped) - Buffer.byteLength(html);
    console.log('  ✂️  ' + f + ': вырезаны dev-only блоки');
  }
}
const redirect404 = `<!DOCTYPE html><html><head><meta charset="UTF-8"><meta http-equiv="refresh" content="0; url=menu.html"><title>Project Steam</title><script>location.replace('menu.html');</script></head><body></body></html>`;
fs.writeFileSync(path.join(DIST_DIR, '404.html'), redirect404, 'utf8');
fs.writeFileSync(path.join(DIST_DIR, '.nojekyll'), '', 'utf8');

// 2. Стили CSS
console.log('🎨 Копирование стилей CSS...');
copyDirFiltered(path.join(CLIENT_DIR, 'css'), path.join(DIST_DIR, 'css'), name => {
  return name.endsWith('.css') && !name.startsWith('showroom') && !name.startsWith('editor') && !name.startsWith('promo');
});

// 3. Данные мира (террейн, геодата, классы) без старых черновиков карт, city JPG и неиспользуемых текстур
console.log('🗺️ Копирование данных террейна, мешей и классов...');
const unneededDataTextures = new Set([
  'Map.webp',
  'Map1.webp',
  'leaves.webp',
  'thatch.webp',
  'grass.webp',
  'bark.webp',
  'plaster.webp',
  'wood.webp',
  '{dlv_tapestry7c.webp',
  '{dlv_tapestry3d.webp',
  'dlv_stonebrk4d.webp',
  'dlv_stonebrk1b.webp',
  'volcano_rock_cliff.webp',
  'volcano_rock_slate.webp',
  'Forest_Floor_sfjmafua_1K_BaseColor.webp',
  'Ground_Roots_vliucgi_1K_BaseColor.webp'
]);

copyDirFiltered(path.join(CLIENT_DIR, 'data'), path.join(DIST_DIR, 'data'), (name, fullPath) => {
  if (name.endsWith('.fbx')) return false;
  if (name === 'terrain-mesh.json' || name === 'youtube-stats.json') return false;
  if (name.startsWith('Путеводитель')) return false;
  if (name.startsWith('local_') && name.endsWith('.json')) return false;
  if (name.startsWith('Improve_world_map_')) return false;
  // Рабочий файл редактора в релиз не идёт: игра читает запечённый мир data/world.json (ниже)
  if (name.startsWith('editor-overrides')) return false;
  const normalized = fullPath.replace(/\\/g, '/');
  if (normalized.includes('/textures/city')) return false;
  if (normalized.includes('/data/textures/') && unneededDataTextures.has(name)) return false;
  return true;
});
// Данные мира: созданное в редакторе запекается в обычный мир (scripts/bake-world.js) —
// без истории удалений, служебных полей и неиспользуемых спотов. shared/world-data.json
// (сервер) и dist/client/data/world.json (клиент) — один и тот же файл.
{
  const Bake = require('./bake-world.js');
  const distWorld = path.join(DIST_DIR, 'data', 'world.json');
  const r = Bake.bakeToDisk({ extra: [distWorld] });
  totalFiles++;
  totalBytes += r.bytes;
  console.log('🌍 Мир запечён: data/world.json ' + (r.bytes / 1024).toFixed(1) + ' КБ (рабочий файл редактора ' +
    (r.srcBytes / 1024).toFixed(1) + ' КБ, rev ' + r.rev + ')');
}

// 3b. Базовые правила и базы данных shared/ (строгий allowlist того, что реально грузит браузер)
console.log('📜 Копирование правил и баз данных shared/...');
const CLIENT_SHARED_FILES = new Set([
  'buff-rules.js',
  'char-rules.js',
  'clan-rules.js',
  'class-system.js',
  'cosmetics-db.js',
  'death-rules.js',
  'duel-rules.js',
  'enchant-rules.js',
  'event-rules.js',
  'game-rules.js',
  'grade-rules.js',
  'item-db.js',
  'l2-combat.js',
  'l2-exp-table.js',
  'l2-skill-meta.js',
  'loot-rules.js',
  'mob-db.js',
  'net-pack-binary.js',
  'npc-services.js',
  'quest-db.js',
  'skill-db.js',
  'trade-rules.js',
  'weight-rules.js',
  'world-lore.js',
  'world-metrics.js',
  'world-time.js'
]);
for (const name of CLIENT_SHARED_FILES) {
  const srcFile = path.join(SHARED_DIR, name);
  if (fs.existsSync(srcFile)) {
    copyFileSafe(srcFile, path.join(DIST_DIR, 'shared', name));
  }
}

// 4. Скрипты JS (исключая редактор, шоурум, промо и каталог редактора)
console.log('⚙️ Копирование движка Three.js и скриптов игры (без редактора)...');
copyDirFiltered(path.join(CLIENT_DIR, 'js'), path.join(DIST_DIR, 'js'), name => {
  // всё editor* (включая загрузчик рабочего файла редактора) — только локально и в GM-сборке;
  // релиз грузит запечённый мир через js/world-data.js
  if (name.startsWith('editor')) return false;
  if (name.startsWith('showroom')) return false;
  if (name === 'props-library-data.js' || name === 'promo.js') return false;
  if (name === 'crowd-stress-test.js') return false; // стресс-тест толпы — инструмент разработчика
  if (name.endsWith('.map')) return false;
  return name.endsWith('.js') || name.endsWith('.json') || name.endsWith('.wasm');
});

const unneededHudDebuffs = new Set([
  'blind.webp',
  'burn.webp',
  'dot.webp',
  'charm.webp',
  'def.webp',
  'pdef.webp',
  'oil.webp',
  'slow.webp',
  'paralyze.webp',
  'silence.webp',
  'test_immortal.webp'
]);

// 5. HUD: фильтрация неиспользуемых курсоров, raw файлов и устаревших дебаффов
console.log('🖥️ Копирование HUD (только используемые в коде элементы)...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'hud'), path.join(DIST_DIR, 'assets', 'hud'), (name, fullPath) => {
  if (name.endsWith('.txt') || name.endsWith('.json')) return false;
  if (name.includes('_raw')) return false;
  if (name.endsWith('.png')) return false; // Все элементы HUD переведены в WebP (cursor.webp)
  // Исключаем лишние размеры курсоров (в коде используется cursor.webp)
  if (/^cursor_\d+\./i.test(name) || /^cursor_attack_\d+\./i.test(name)) return false;
  const normalized = fullPath.replace(/\\/g, '/');
  if (normalized.includes('/hud/debuffs/') && unneededHudDebuffs.has(name)) return false;
  // Проверяем упоминание в коде (имя файла или имя без расширения)
  const baseName = path.parse(name).name;
  return allCodeText.includes(name) || (baseName.length > 2 && allCodeText.includes(baseName));
});

// 6. Аудио: только используемые звуки
console.log('🔊 Копирование аудио...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'audio'), path.join(DIST_DIR, 'assets', 'audio'), name => {
  const baseName = path.parse(name).name;
  return allCodeText.includes(name) || allCodeText.includes(baseName);
});

// 7. Мобы: для 3D-мобов (loose_bolt) берём только LOD GLB (встроенный атлас),
//    для 2D-мобов — используемые WebP спрайтшиты и JSON (без PNG, шоурум-текстур и raw-кадров)
console.log('👾 Копирование мобов (3D LOD GLB + используемые WebP/JSON)...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'mobs'), path.join(DIST_DIR, 'assets', 'mobs'), (name, fullPath) => {
  const norm = fullPath.replace(/\\/g, '/');
  if (norm.includes('/assets/mobs/loose_bolt/')) {
    return /^loose_bolt(_lod[12])?\.glb$/i.test(name);
  }
  if (name.endsWith('.mp4') || name.endsWith('.md') || name.endsWith('.png')) return false;
  if (/^(upscaled_|splited_)/i.test(name)) return false;
  return name.endsWith('.webp') || name.endsWith('.json');
});

// 8. NPC: только используемые WebP и JSON (без PNG-дубликатов)
console.log('🧙 Копирование NPC...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'npc'), path.join(DIST_DIR, 'assets', 'npc'), name => {
  if (name.endsWith('.png')) return false;
  return name.endsWith('.webp') || name.endsWith('.json');
});

// 9. Навыки
console.log('✨ Копирование иконок навыков...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'skills'), path.join(DIST_DIR, 'assets', 'skills'), name => {
  return name.endsWith('.webp') || name.endsWith('.json');
});

// 10. Броня, Инвентарь, Меню, Классы (только используемые в БД и коде)
console.log('🛡️ Копирование предметов, брони и интерфейса меню...');
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'armor'), path.join(DIST_DIR, 'assets', 'armor'), name => {
  const baseName = path.parse(name).name;
  return allCodeText.includes(name) || allCodeText.includes(baseName);
});
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'inventar'), path.join(DIST_DIR, 'assets', 'inventar'), name => {
  const baseName = path.parse(name).name;
  return allCodeText.includes(name) || allCodeText.includes(baseName);
});
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'menu'), path.join(DIST_DIR, 'assets', 'menu'), name => {
  const baseName = path.parse(name).name;
  return allCodeText.includes(name) || allCodeText.includes(baseName);
});
// Текстуры домов и мельницы для экрана создания персонажа (.fbm игнорируется общим copyDirFiltered)
['dom1.fbm', 'dom2.fbm', 'mel.fbm'].forEach((fbmDir) => {
  const srcFbm = path.join(CLIENT_DIR, 'assets', 'menu', 'model', fbmDir);
  if (!fs.existsSync(srcFbm)) return;
  for (const fname of fs.readdirSync(srcFbm)) {
    if (fname.endsWith('.webp')) {
      copyFileSafe(path.join(srcFbm, fname), path.join(DIST_DIR, 'assets', 'menu', 'model', fbmDir, fname));
    }
  }
});
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'classes'), path.join(DIST_DIR, 'assets', 'classes'));
// В assets/textures копируем ТОЛЬКО боевые спрайты из webp/ (без 20 тяжелых 2K JPG из палитры редактора)
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'textures', 'webp'), path.join(DIST_DIR, 'assets', 'textures', 'webp'));

// 11. Персонаж: engi/man и engi/Woman (только оптимизированные GLB и WebP атласы)
console.log('👤 Копирование боевого персонажа (без лишних FBX и дубликатов)...');
const charSrc = path.join(CLIENT_DIR, 'assets', 'Characters', 'engi', 'man');
const charDest = path.join(DIST_DIR, 'assets', 'Characters', 'engi', 'man');
// man.glb + man_lodN.glb (scripts/build_man_glb.py) и атласы WebP; исходники FBX/blend/4K JPG — нет
if (fs.existsSync(charSrc)) {
  copyDirFiltered(charSrc, charDest, (name, fullPath) => {
    const n = fullPath.replace(/\\/g, '/');
    return name.endsWith('.glb') && !name.startsWith('test_') && !n.includes('/animations/');
  });
  copyDirFiltered(path.join(charSrc, 'Textures'), path.join(charDest, 'Textures'), name => name.endsWith('.webp'));
}

const womanSrc = path.join(CLIENT_DIR, 'assets', 'Characters', 'engi', 'Woman');
const womanDest = path.join(DIST_DIR, 'assets', 'Characters', 'engi', 'Woman');
if (fs.existsSync(womanSrc)) {
  copyDirFiltered(womanSrc, womanDest, (name, fullPath) => {
    const n = fullPath.replace(/\\/g, '/');
    return name.endsWith('.glb') && !name.startsWith('test_') && !n.includes('/animations/');
  });
  copyDirFiltered(path.join(womanSrc, 'Textures'), path.join(womanDest, 'Textures'), name => name.endsWith('.webp'));
}

// 12. Оружие: только реально используемые в игре модели (без 43 МБ шоурумных .glb)
console.log('⚔️ Копирование боевого 3D-оружия (FBX + текстуры)...');
const wpModelsDir = path.join(CLIENT_DIR, 'assets', 'weapons', 'models');
if (fs.existsSync(wpModelsDir)) {
  for (const m of fs.readdirSync(wpModelsDir)) {
    if (activeWeaponFbx.has(m)) {
      copyFileSafe(path.join(wpModelsDir, m), path.join(DIST_DIR, 'assets', 'weapons', 'models', m));
      const base = path.parse(m).name;
      const texPath = path.join(CLIENT_DIR, 'assets', 'weapons', 'textures', base + '.webp');
      if (fs.existsSync(texPath)) copyFileSafe(texPath, path.join(DIST_DIR, 'assets', 'weapons', 'textures', base + '.webp'));
    }
  }
}

// 13. Пропсы: ТОЛЬКО 63 модели, реально размещенные на карте + иконки и ТОЛЬКО их текстуры
console.log('🌲 Определение и копирование ТОЛЬКО реально используемых текстур пропсов...');
const neededPropTextures = new Set([
  'matted_pratia.webp',
  'field_poppy.webp',
  'wood.webp',
  'pinebranch.webp',
  'sprucebranch.webp',
  'pine.webp',
  'spruce.webp',
  'stump_1.webp',
  'tree_bark_rt_b_1.webp',
  'tree_rt_2_1.webp',
  'plant.webp',
  'farbricroof.webp',
  'sack.webp',
  'wall.webp',
  'wickerbasket.webp',
  'house_01.webp',
  'house_engineer_01.webp',
  'house_05.webp',
  'warehouse_01.webp',
  'market_stall_01.webp',
  'tent_02.webp'
]);

try {
  const propTexturesDataCode = fs.readFileSync(path.join(CLIENT_DIR, 'js', 'prop-textures-data.js'), 'utf8');
  const dummyWindow = {};
  new Function('window', propTexturesDataCode)(dummyWindow);
  const textureMap = dummyWindow.PROP_TEXTURES_DATA || new Map();

  function resolveTex(raw) {
    if (!raw) return null;
    let clean = String(raw).replace(/^.*[\\\/]/, '').trim().split('?')[0];
    let lower = clean.toLowerCase();
    const base = lower.replace(/\.(fbx|glb|gltf|obj|png|jpe?g|webp|tga|bmp|dds)$/i, '');
    if (base.includes('pratia')) return 'matted_pratia.webp';
    if (base.includes('poppy')) return 'field_poppy.webp';
    if (textureMap.has(base + '.webp')) return textureMap.get(base + '.webp');
    if (textureMap.has(base)) {
      const b = textureMap.get(base);
      if (b && b.endsWith('.webp')) return b;
    }
    if (textureMap.has(lower)) {
      const val = textureMap.get(lower);
      if (val) {
        const vb = val.replace(/\.(png|jpe?g|tga|bmp)$/i, '');
        if (textureMap.has(vb + '.webp')) return textureMap.get(vb + '.webp');
        return val;
      }
    }
    const stripped = base.replace(/([_\.]?[a-z0-9]+)+$/i, '');
    if (stripped && stripped !== base && textureMap.has(stripped + '.webp')) return textureMap.get(stripped + '.webp');
    const strippedDigits = base.replace(/([_\.]?\d+)+$/g, '');
    if (strippedDigits && strippedDigits !== base && textureMap.has(strippedDigits + '.webp')) return textureMap.get(strippedDigits + '.webp');
    return null;
  }

  const fbxDir = path.join(CLIENT_DIR, 'assets', 'props');
  for (const model of usedPropsFbx) {
    const r = resolveTex(model);
    if (r) neededPropTextures.add(r.replace(/\.(png|jpe?g|tga|bmp)$/i, '.webp').toLowerCase());

    const fbxPath = path.join(fbxDir, model);
    if (fs.existsSync(fbxPath) && /\.fbx$/i.test(model)) {
      const content = fs.readFileSync(fbxPath).toString('latin1');
      const regex = /["']?([^"'\r\n\0\t]+\.(?:png|jpe?g|tga|bmp|dds|webp))["']?/gi;
      let m;
      while ((m = regex.exec(content)) !== null) {
        const texName = m[1].replace(/^.*[\\\/]/, '').trim();
        const r2 = resolveTex(texName);
        if (r2) neededPropTextures.add(r2.replace(/\.(png|jpe?g|tga|bmp)$/i, '.webp').toLowerCase());
        else neededPropTextures.add(texName.replace(/\.(png|jpe?g|tga|bmp|dds)$/i, '.webp').toLowerCase());
      }
    }
    // GLB без встроенных картинок (кит Территории операторов): игра берёт текстуру
    // по имени материала из словаря — значит, и в релиз она нужна по имени материала.
    if (fs.existsSync(fbxPath) && /\.glb$/i.test(model)) {
      try {
        const buf = fs.readFileSync(fbxPath);
        const jsonLen = buf.readUInt32LE(12);
        const gltf = JSON.parse(buf.slice(20, 20 + jsonLen).toString('utf8'));
        (gltf.materials || []).forEach(mt => {
          const r3 = mt && mt.name ? resolveTex(mt.name) : null;
          if (r3) neededPropTextures.add(r3.replace(/\.(png|jpe?g|tga|bmp)$/i, '.webp').toLowerCase());
        });
      } catch (eGlb) {
        console.warn('⚠️ Не прочитан GLB ' + model + ': ' + eGlb.message);
      }
    }
  }
} catch (e) {
  console.warn('⚠️ Ошибка резолвинга текстур:', e.message);
}

usedPropsFbx.forEach(f => {
  const p = path.join(CLIENT_DIR, 'assets', 'props', f);
  if (fs.existsSync(p)) copyFileSafe(p, path.join(DIST_DIR, 'assets', 'props', f));
});
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'props', 'icons_weapon'), path.join(DIST_DIR, 'assets', 'props', 'icons_weapon'));
copyDirFiltered(path.join(CLIENT_DIR, 'assets', 'props', 'textures'), path.join(DIST_DIR, 'assets', 'props', 'textures'), name => {
  return neededPropTextures.has(name.toLowerCase());
});

// 14. Редактор и шоурум — только в локальной папке проекта и в локальной GM-сборке (dist/gm).
//   a) Флаг релиза в каждой странице: boot.module.js / main.js выключают загрузчик редактора (F2),
//      не шлют /api/editor/* и не подтягивают editor*.js.
//   b) Страж: если файл редактора/шоурума всё же попал в билд — сборка падает, а не уезжает в прод.
const RELEASE_FLAG_TAG = '<script>window.__PS_RELEASE_BUILD = true;</script>';
for (const f of fs.readdirSync(DIST_DIR)) {
  if (!/\.html$/i.test(f)) continue;
  const p = path.join(DIST_DIR, f);
  let html = fs.readFileSync(p, 'utf8');
  if (html.includes('__PS_RELEASE_BUILD')) continue;
  const injected = /<head[^>]*>/i.test(html)
    ? html.replace(/<head[^>]*>/i, (m) => m + RELEASE_FLAG_TAG)
    : RELEASE_FLAG_TAG + html;
  fs.writeFileSync(p, injected, 'utf8');
  totalBytes += Buffer.byteLength(injected) - Buffer.byteLength(html);
}
const DEV_ONLY_FILE_RE = /(^|[\\/])(editor[^\\/]*|showroom[^\\/]*|promo(\.html|\.js|\.css)|crowd-stress-test\.js)$/i;
const leaked = [];
(function scanDist(dir) {
  for (const it of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, it.name);
    if (it.isDirectory()) scanDist(p);
    else if (DEV_ONLY_FILE_RE.test(it.name)) leaked.push(path.relative(DIST_DIR, p));
  }
})(DIST_DIR);
for (const f of fs.readdirSync(DIST_DIR)) {
  if (!/\.html$/i.test(f)) continue;
  if (/<!--\s*\/?dev-only\s*-->/i.test(fs.readFileSync(path.join(DIST_DIR, f), 'utf8'))) {
    leaked.push(f + ' (непарный маркер dev-only)');
  }
}
if (leaked.length) {
  console.error('\n❌ [BUILD-CLIENT_FATAL] В релизный клиент попали инструменты разработчика (редактор/шоурум/тесты):');
  for (const f of leaked) console.error('   • ' + f);
  console.error('   Они должны быть только в локальной папке проекта и в GM-сборке (npm run build:gm).');
  process.exit(1);
}
console.log('🔒 Редактор и шоурум исключены из релиза (флаг __PS_RELEASE_BUILD, страж файлов — OK)');

const sizeMb = (totalBytes / 1024 / 1024).toFixed(2);
console.log('\n============================================================');
console.log('✅ [BUILD-CLIENT_OK] 100% чистый билд успешно собран!');
console.log(`   Файлов в билде: ${totalFiles}`);
console.log(`   Размер билда:   ${sizeMb} MB (абсолютно все неиспользуемое удалено!)`);
console.log('   Точка входа:    dist/client/index.html -> menu.html');
console.log('============================================================\n');
