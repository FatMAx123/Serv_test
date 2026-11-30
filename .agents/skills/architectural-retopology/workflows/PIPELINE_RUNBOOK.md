# Architectural Retopology — Инженерный Workflow (Фазы 0–6)

Пошаговый регламент от исходного высокополигонального FBX/GLB (`1M–5M` трианглов) до готового игрового ассета с `LOD0/LOD1/LOD2`, чистой UV-развёрткой и запечённым альбедо.

---

## Фаза 0. Подготовка и определение режима
1. Определи бюджет целевого класса по [../references/yandex_mmorpg_budgets.md](../references/yandex_mmorpg_budgets.md) (например: рядовой дом `2,500–4,500` трианглов, кузница/таверна `4,500–8,000` трианглов).
2. Выясни режим запекания по требованиям задачи и наличию текстур у исходника:
   - **`color_only`** (если исходник — скульпт Tripo/Meshy со сплошной цветной текстурой и в движке используется динамический свет): запекаем чистый `Base Color` через `ShaderNodeEmission` (`Strength=1.0`, `sRGB`), без запечённых теней и без `Normal/Roughness` карт.
   - **`pbr_full`** (если требуется `Normal` + `AO` + `Color` для плоских каменных/металлических поверхностей): добавляем `Tangent Normal` и `AO` на `2048 PNG -> 1024 WebP`.
3. Не изменяй исходную папку модели (только чтение). Создавай рабочую папку `<model_name>_retopo/` рядом с исходником.

---

## Фаза 1. Рендер-референсы и 1-мм `BVHTree`-разведка (Zero Guessing!)
1. Запусти инспектор:
   ```powershell
   & "D:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python-exit-code 1 -P ".agents/skills/architectural-retopology/scripts/inspect_and_blueprint.py" -- --input "<src_model>" --out "<out_dir>"
   ```
2. Открой и визуально изучи полученные `orig_4views.png`, `orig_orthos.png`, `orig_top.png` и `_blueprints.txt` (`orig_metrics.json`).
3. Выпиши таблицу точных координат (до `1 мм`!):
   - Плоскости каждого фасада (`main`, `plinth`, `belt`) и уступы (`X_BAY_STEP`).
   - Высоты `Z_PLINTH_T0`, `Z_BELT_B/T/TOP`, `Z_EAVE_*`, `Z_RIDGE_WALL`.
   - Параметры каждого окна и двери: `u_out`, `u_in`, `z_out`, `z_sill`, `z_spring`, `z_apex`, `recess`, `frame_out`, `frame_w`, `mullion_u`, `sill_u`, `sill_z0`.
   - При наличии нестандартных профилей (асимметричный порог двери, точная толщина козырька, край свеса крыши) — допробей локальным raycast, не полагаясь на «примерно посередине».

---

## Фаза 2. Проектирование водонепроницаемого каркаса (`ArchMesh`)
Перед написанием геометрии убедись в выполнении 5 конструктивных правил из [../references/defects_and_invariants.md](../references/defects_and_invariants.md):
1. **Единый вершинный кэш оболочки стен (`shell_vc`)**:
   - Пояс и цоколь строятся прямо в `wall_z_profile(d_plinth, d_belt, d_wall)`, а не отдельными накладными брусками поверх стен.
   - На смежных фасадах угловые и уступные вертикали **обязаны** иметь одинаковый набор Z-точек (подгоняй `pier` и `corner_specs` под высоты цокольных окон).
2. **Концентрические quad-петли проёмов (`emit_opening`)**:
   - Используй `probe_arch_curve` для автоматической подгонки арки окна/двери под 38% и 72% высоты реального высокополигонального проёма.
   - Не допускай `fw_zb == 0` при коллинеарных `f_p`/`m_f`, а верх подоконника опускай на `2.8 мм` ниже `z_sill` (`sz1 = z_sill - 0.0028`).
3. **Крыши, ендовы и подшивка свесов (`bridge_strip`)**:
   - Делай привязку `snap_roof_z` к `bvh_high`, но с защитным порогом `min_z` на краях свесов, чтобы луч не провалился на пояс/крыльцо под крышей!
   - Подшивай свесы 2-указательным `bridge_strip` напрямую к точным координатам верхнего контура стен (на `X_RIGHT`, `Y_MAIN_F`, `Y_BACK`, `X_LEFT`, `Y_CROSS_F`), без 4-мм внутренних щелей.
4. **Дормеры, крыльцо и навесные элементы**:
   - Дормер и фронтон крыльца закрываются в замкнутые 2-manifold призмы с аналитическим расчётом пересечения со скатом (`dormer_roof_y`, бисекция).
   - Подпорки (флагшток, балки) обрываются строго внутри ската/стены без сквозного выхода наружу.
5. **Декор фронтонов**:
   - Накладные плоские фахверк-балки, которые в high-poly выступают всего на `±4 мм`, не моделируются отдельными рейками (во избежание Z-fighting и протыкания крыши) — они чисто запекаются в альбедо.

---

## Фаза 3. Конформная UV-развёртка, запекание и LOD
1. Вызывай `am.finalize_to_object(add_weighted_normal=False, sharp_angle_deg=38.0)`.
   **Никогда не включай `WeightedNormal` до запекания и переноса UV на LOD1/LOD2!**
2. Перед переходом в `EDIT` mode для UV делай `bpy.ops.object.select_all(action='DESELECT')` и активируй ТОЛЬКО `lod0` (защита от случайной развёртки 5M-high-poly).
3. Размечаем швы на вертикальных углах `corners_xy`, торцах коньков и **острых перегибах (`calc_face_angle(0.0) > 1.15`)**, затем:
   - `bpy.ops.uv.unwrap(method='CONFORMAL', fill_holes=True, correct_aspect=True, margin=0.005)`
   - `bpy.ops.uv.average_islands_scale()`
   - `bpy.ops.uv.pack_islands(rotate=True, rotate_method='CARDINAL', scale=True, margin=0.004, shape_method='CONCAVE')`
   - Проверяем `Unwrap failed == 0` и `degen_uv == 0`.
4. Запекаем `bake_color_only(hi_obj, lod0, ...)` -> `2048x2048 PNG` + 7-проходный `alpha`-fill -> сохраняем `WebP (q=85)`.
5. Генерируем `LOD1` (`lod=1`) и `LOD2` (`lod=2`) на тех же архитектурных сетках (убирая мелкие молдинги/фаски/водостоки) и переносим UV с `LOD0` через `DATA_TRANSFER` (`POLYINTERP_NEAREST`), затем навешиваем `WeightedNormal(keep_sharp=True)` на все три LOD.

---

## Фаза 4. Экспорт
Через `export_assets(...)` экспортируем в `<out_dir>`:
- `<name>_retopo.blend` (с упакованным PNG альбедо)
- `<name>_retopo_lod0.fbx` (`use_selection=True`, `path_mode='COPY'`, `embed_textures=True`)
- `<name>_retopo.glb` (`LOD0` + `LOD1` + `LOD2`, Draco compression level 6, WebP/embedded texture)
- `textures/<name>_albedo.png` и `textures/<name>_albedo.webp`
- `retopo_summary.json`

---

## Фаза 5. Числовой и визуальный цикл приёмки (`Self-Heal Loop`)
1. Запусти:
   ```powershell
   & "D:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -b --factory-startup --python-exit-code 1 -P ".agents/skills/architectural-retopology/scripts/verify_retopo.py" -- --blend "<blend>" --hi "<hi>" --out "<out_dir>" --root-name "<RootName>" --render-closeups --encode-webp
   ```
2. Проверь обязательные пороги:
   - `open_edges_above_ground == 0`
   - `non_manifold == 0`
   - `zero_area_faces == 0`
   - `degen_uv == 0` (на `LOD0`)
   - `Unwrap failed == 0`
   - Отсутствие не-оконного Z-fighting
3. **Обязательно просмотри глазами (`read_file`)** все выходные картинки:
   - `retopo_4views.png` vs `orig_4views.png`
   - `retopo_orthos.png` vs `orig_orthos.png`
   - `retopo_wireframe.png` (проверь, нет ли чёрных полос Z-fighting на подоконниках!)
   - `retopo_uv_layout.png` (нет ли сжатых тёмных островов!)
   - `retopo_closeups.png` (при рендере closeups в `Wireframe` оверлее **всегда** `use_even_offset = False`!)
4. При любом дефекте — правим исходник генератора и повторяем цикл с полной пересборкой до чистого нуля ошибок.

---

## Фаза 6. Очистка временных файлов
После успешного прохождения Фазы 5 удали временные частичные кадры и промежуточные дампы (`_ret_*.png`, `_rortho_*.png`, `_cu_*.png`, `*.blend1`, `_audit_*`), оставив чистые артефакты сборки и контрольные коллажи.

