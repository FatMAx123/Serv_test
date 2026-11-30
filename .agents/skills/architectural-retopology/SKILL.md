---
name: architectural-retopology
description: >-
  Профессиональная ручная конструктивная ретопология, конформная UV-развёртка, Color-Only (или PBR)
  запекание, 3-LOD оптимизация и экспорт (.blend / Draco .glb / FBX / WebP) для зданий и сложных
  архитектурных ассетов под мобильно-браузерную MMORPG (Lineage 2 Classic style / Three.js / Yandex Games)
  в Blender 5.x/4.x. Активируй при запросах на ретопологию зданий/домов/пропсов из высокополигональных
  скульптов (FBX/GLB/Tripo/Meshy/ZBrush), подгонку проёмов 1:1 по оригиналу, устранение Z-fighting/дыр
  или запуск полного пайплайна retopo + bake + LOD.
---

# Architectural Retopology & Baking Pipeline

Навык и готовый воркфлоу для создания **чистой ручной конструктивной ретопологии** архитектурных объектов (от `2M–5M` трианглов к `1,500–6,000` трианглов) со **100% геометрическим попаданием в проёмы и силуэт оригинала**, без единой сквозной дыры, вырожденной грани, срыва развёртки и Z-fighting.

> [!IMPORTANT]
> **Главный принцип:** Для зданий **запрещён** слепой `Decimate` / `Voxel Remesh` поверх скульпта. Топология собирается модульной конструктивной сеткой (`ArchMesh`) по **1-мм чертежам `BVHTree`** с исходной высокополигональной модели и сваривается в водонепроницаемую оболочку.

---

## Быстрый старт (два режима запуска)

### Вариант А — Через динамический `run_workflow` (рекомендуется для новых зданий)
Передай абсолютный путь к оркестратору в инструмент `run_workflow`:
- Скрипт: `d:/games/yandex/лайнэйдж/project-steam1/.agents/skills/architectural-retopology/workflows/retopo_workflow.py`
- Аргументы `Args`:
  ```json
  {
    "src_model": "d:/games/.../model.fbx",
    "src_texture": "d:/games/.../basecolor.jpg",
    "out_dir": "d:/games/.../model_retopo",
    "asset_name": "my_building",
    "target_tris_lod0": 3500,
    "bake_mode": "color_only",
    "texture_size": 2048
  }
  ```

### Вариант Б — Прямое пошаговое исполнение через Blender CLI
Используй инженерный ранбук [PIPELINE_RUNBOOK.md](./workflows/PIPELINE_RUNBOOK.md) и готовые модули из `scripts/`:

1. **Инспекция и 1-мм чертежи оригинала:**
   ```powershell
   & "D:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python-exit-code 1 -P ".agents/skills/architectural-retopology/scripts/inspect_and_blueprint.py" -- --input "<path_to_hi.fbx>" --out "<out_dir>"
   ```
2. **Скрипт ретопологии объекта** на базе ядра [arch_retopo_core.py](./scripts/arch_retopo_core.py) (пример-эталон: [retopo_house.py](../../../Models/medieval_house_retopo/retopo_house.py)):
   - Импортирует `ArchMesh`, `make_wall_ctx`, `emit_opening`, `unwrap_and_pack_clean_uvs`, `bake_color_only`, `transfer_uv_and_finish`, `export_assets`.
3. **Жёсткий BVHTree & Manifold аудит + близкие ракурсы + WebP:**
   ```powershell
   & "D:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python-exit-code 1 -P ".agents/skills/architectural-retopology/scripts/verify_retopo.py" -- --blend "<out_dir>/<name>_retopo.blend" --hi "<path_to_hi.fbx>" --out "<out_dir>" --root-name "<MainObjectName>" --encode-webp
   ```

---

## Обязательные ворота качества (Quality Gates)

Ретопология **не считается завершённой**, пока **все** пункты ниже не подтверждены автоматически и визуально после последней правки:

1. **Манифолд и отсутствие дыр:**
   - `open_edges_above_ground == 0` (`z > 12 мм`) — стены, крыша, подшивка свесов, дормер, крыльцо и рамы сварены без 4-мм зазоров и Т-стыков.
   - `non_manifold == 0`, `zero_area_faces == 0`.
2. **UV-развёртка и запекание:**
   - `0` предупреждений `Unwrap failed to solve`, `degen_uv == 0` на `LOD0`.
   - Отсутствуют тёмные/серые непропечённые островки и пропуски лучей на дормерах и откосах.
3. **Отсутствие Z-fighting и артефактов геометрии:**
   - Нет дублирующих накладных реек/поясов, вложенных в плоскость стены; подоконники опущены минимум на `2.8 мм` ниже низа откоса (`sz1 = z_sill - 0.0028`).
   - Выносные балки/подпорки заканчиваются внутри ската или стены без торчащих концов.
4. **Визуальная сверка:**
   - Визуально проверены `retopo_4views.png` vs `orig_4views.png`, `retopo_orthos.png` vs `orig_orthos.png`, `retopo_top.png`, `retopo_wireframe.png`, `retopo_uv_layout.png` и близкие кропы проёмов и свесов (`retopo_closeups.png`).
5. **Оптимизация под WebGL / Yandex Games:**
   - 3 LOD (`LOD0`, `LOD1 ~75–80%`, `LOD2 ~40–60%`), сжатый Draco `.glb` + текстура `.webp` (`q=85`), итоговый бюджет соответствует [yandex_mmorpg_budgets.md](./references/yandex_mmorpg_budgets.md).

---

## Навигация по пакетам навыка

| Компонент | Путь | Назначение |
| :--- | :--- | :--- |
| **Интерактивный кодекс (HTML)** | [workflows/architectural_retopology_workflow.html](./workflows/architectural_retopology_workflow.html) | Визуальный средневековый кодекс воркфлоу, чертежи и эталон |
| **Оркестратор `run_workflow`** | [workflows/retopo_workflow.py](./workflows/retopo_workflow.py) | Автоматический многофазный воркфлоу с циклом самопроверки |
| **Инженерный ранбук** | [workflows/PIPELINE_RUNBOOK.md](./workflows/PIPELINE_RUNBOOK.md) | Подробный пошаговый процесс (Фазы 0–6) |
| **Ядро ретопологии** | [scripts/arch_retopo_core.py](./scripts/arch_retopo_core.py) | `ArchMesh`, конструкторы проёмов/стен, UV, Color Bake, экспорт LOD/GLB/FBX |
| **Сканер чертежей** | [scripts/inspect_and_blueprint.py](./scripts/inspect_and_blueprint.py) | Рендеры `orig_*` + 1-мм разрезы стен, проёмов и крыш через `BVHTree` |
| **Аудитор и верификатор** | [scripts/verify_retopo.py](./scripts/verify_retopo.py) | Проверка открытых рёбер, отклонений, Z-fighting, близкие ракурсы и WebP |
| **Реестр инвариантов и багов** | [references/defects_and_invariants.md](./references/defects_and_invariants.md) | Разбор типовых граблей (дверь, свесы, дормер, подоконники, `Wireframe`) |
| **Бюджеты MMORPG** | [references/yandex_mmorpg_budgets.md](./references/yandex_mmorpg_budgets.md) | Лимиты треугольников, текстур и памяти для Lineage-подобной WebGL игры |

