"""
Dynamic Antigravity Workflow (run_workflow) for Architectural Retopology.

Orchestrates the complete multi-stage architectural retopology pipeline:
  1. Phase "Inspect & Blueprint": Render high-poly reference views & run 1mm BVHTree scan.
  2. Phase "Design & Build": Author parametric manual retopology script using arch_retopo_core.py.
  3. Phase "Verify & Self-Heal Loop": Run Blender build -> verify_retopo.py -> inspect renders;
     automatically patch geometry/seams/UVs up to max_fix_rounds until 0 holes, 0 unwrap fails,
     and clean closeups.
  4. Phase "Finalize & Package": Clean temp artifacts, confirm budgets & WebP/GLB/FBX exports.

Usage via run_workflow tool:
  ScriptPath = "<repo>/.agents/skills/architectural-retopology/workflows/retopo_workflow.py"
  Args = {
    "src_model": "d:/games/.../model.fbx",
    "src_texture": "",
    "out_dir": "d:/games/.../model_retopo",
    "asset_name": "my_house",
    "target_tris_lod0": 3500,
    "bake_mode": "color_only",
    "texture_size": 2048,
    "max_fix_rounds": 3
  }
"""
import json
import os

cfg = dict(globals().get("args") or {})
src_model = cfg.get("src_model")
if not src_model:
    raise ValueError("Missing required workflow arg: 'src_model' (path to high-poly FBX/GLB)")

asset_name = cfg.get("asset_name") or os.path.splitext(os.path.basename(src_model))[0].replace(" ", "_").lower()
out_dir = cfg.get("out_dir") or os.path.join(os.path.dirname(src_model), f"{asset_name}_retopo")
src_texture = cfg.get("src_texture", "")
target_tris_lod0 = int(cfg.get("target_tris_lod0", 3500))
bake_mode = cfg.get("bake_mode", "color_only")
texture_size = int(cfg.get("texture_size", 2048))
max_fix_rounds = int(cfg.get("max_fix_rounds", 3))

skill_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if "__file__" in globals() else os.path.join(
    WORKSPACES[0], ".agents", "skills", "architectural-retopology"
)
inspect_py = os.path.join(skill_dir, "scripts", "inspect_and_blueprint.py")
verify_py = os.path.join(skill_dir, "scripts", "verify_retopo.py")
core_py = os.path.join(skill_dir, "scripts", "arch_retopo_core.py")
defects_md = os.path.join(skill_dir, "references", "defects_and_invariants.md")
budgets_md = os.path.join(skill_dir, "references", "yandex_mmorpg_budgets.md")
retopo_script = os.path.join(out_dir, f"retopo_{asset_name}.py")
blend_path = os.path.join(out_dir, f"{asset_name}_retopo.blend")
root_name = "".join(w.capitalize() for w in asset_name.split("_")) + "_Retopo"


async def run_pipeline():
    phase("1. Inspect & 1mm BVHTree Blueprint")
    log(f"Source: {src_model} -> Out: {out_dir} (LOD0 budget: ~{target_tris_lod0} tris, bake={bake_mode})")

    tex_arg = f' --tex "{src_texture}"' if src_texture else ""
    inspect_cmd = (
        f'$bl = if (Test-Path "D:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe") '
        f'{{ "D:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe" }} else {{ "blender" }}; '
        f'& $bl -b --factory-startup --python-exit-code 1 -P "{inspect_py}" -- '
        f'--input "{src_model}" --out "{out_dir}"{tex_arg}'
    )
    inspect_out = await call_tool(
        "run_command",
        CommandLine=inspect_cmd,
        WaitMsBeforeAsync=10000,
        NotificationTimeoutSeconds=180,
        toolSummary="Run high-poly inspection & 1mm BVHTree probe",
    )
    log("Inspection & blueprint finished.")

    blueprint_path = os.path.join(out_dir, "_blueprints.txt")
    metrics_path = os.path.join(out_dir, "orig_metrics.json")

    survey = await agent(
        prompt=(
            f"Analyze the original high-poly model for `{asset_name}`.\n"
            f"Read `{metrics_path}`, `{blueprint_path}`, and visually inspect "
            f"`{os.path.join(out_dir, 'orig_4views.png')}`, `{os.path.join(out_dir, 'orig_orthos.png')}`, "
            f"and `{os.path.join(out_dir, 'orig_top.png')}`.\n"
            f"Also check `{budgets_md}`.\n"
            f"Extract exact 1mm coordinates for: walls/plinth/belt planes, corner pilasters, every door/window opening "
            f"(u_out, u_in, z_out, z_sill, z_spring, z_apex, mullion_u, sill_u, sill_z0), roof ridges/eaves/dormers/porch/extras, "
            f"and recommend exact LOD0/LOD1/LOD2 targets around {target_tris_lod0} tris for LOD0."
        ),
        schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "openings_count": {"type": "integer"},
                "facades_json": {"type": "string"},
                "roof_and_extras": {"type": "string"},
                "lod_targets": {"type": "object"},
            },
            "required": ["summary", "openings_count", "facades_json", "roof_and_extras", "lod_targets"],
        },
        role="Blueprint Surveyor",
        model="inherit",
    )
    log(f"Survey complete: {survey['openings_count']} openings mapped. {survey['summary']}")

    phase("2. Author Constructive Manual Retopology Script")
    build_plan = await agent(
        prompt=(
            f"Write `{retopo_script}` importing helpers from `{core_py}` (add `os.path.dirname('{core_py}')` to `sys.path`).\n"
            f"Strictly follow ALL invariants in `{defects_md}`:\n"
            f"- Build watertight `ArchMesh` using `shell_vc` and `make_wall_ctx` matching shared corner plinth/belt Z-stops.\n"
            f"- Weld roof soffits directly to exact wall perimeter verts using `bridge_strip` (0 open edges above ground).\n"
            f"- Match `sz1 = z_sill - 0.0028` and `fw_zb = 0.003` when `has_sill` to eliminate zero-area faces and sill Z-fighting.\n"
            f"- Analytical/filtered roof curves (`min_z` filter near overhangs; analytic intersection for dormers).\n"
            f"- Close all dormers/porch pediments/pilasters as 2-manifold solids.\n"
            f"- Put `corners_xy` + sharp crease `>1.15 rad` seams in `unwrap_and_pack_clean_uvs`, `deselect_all` before Edit mode.\n"
            f"- Bake `{bake_mode}` at {texture_size}px BEFORE adding `WeightedNormal(keep_sharp=True)` and transfer UVs to LOD1/LOD2.\n"
            f"- Save `{blend_path}`, `{asset_name}_retopo_lod0.fbx`, `{asset_name}_retopo.glb` (Draco), `{asset_name}_albedo.png/.webp`, "
            f"and render `retopo_4views.png`, `retopo_orthos.png`, `retopo_top.png`, `retopo_wireframe.png`, `retopo_uv_layout.png`.\n\n"
            f"Survey specs:\n{json.dumps(survey, ensure_ascii=False, indent=2)}\n"
            f"Source FBX/GLB: {src_model}\nOut dir: {out_dir}\nRoot mesh name: {root_name}"
        ),
        schema={
            "type": "object",
            "properties": {
                "script_path": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["script_path", "notes"],
        },
        role="Retopo Architect",
        model="pro",
    )
    log(f"Generated retopo script: {build_plan['script_path']}")

    phase("3. Build, Audit & Visual Verification Loop")
    passed = False
    for round_idx in range(1, max_fix_rounds + 1):
        log(f"--- Verification Round {round_idx}/{max_fix_rounds} ---")
        build_and_audit_cmd = (
            f'$ErrorActionPreference = "Stop"; '
            f'$bl = if (Test-Path "D:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe") '
            f'{{ "D:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe" }} else {{ "blender" }}; '
            f'& $bl -b --factory-startup --python-exit-code 1 -P "{retopo_script}"; if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}; '
            f'& $bl -b --factory-startup --python-exit-code 1 -P "{verify_py}" -- '
            f'--blend "{blend_path}" --hi "{src_model}" --out "{out_dir}" --root-name "{root_name}" --render-closeups --encode-webp'
        )
        run_res = await call_tool(
            "run_command",
            CommandLine=build_and_audit_cmd,
            WaitMsBeforeAsync=10000,
            NotificationTimeoutSeconds=300,
            toolSummary=f"Build & verify retopo (round {round_idx})",
        )

        audit_json = os.path.join(out_dir, "_audit_report.json")
        review = await agent(
            prompt=(
                f"Perform strict QA inspection of Round {round_idx} in `{out_dir}`.\n"
                f"Read `{audit_json}`, `{os.path.join(out_dir, 'retopo_summary.json')}`, and visually inspect ALL rendered PNGs:\n"
                f"- `{os.path.join(out_dir, 'retopo_4views.png')}` vs `{os.path.join(out_dir, 'orig_4views.png')}`\n"
                f"- `{os.path.join(out_dir, 'retopo_orthos.png')}` vs `{os.path.join(out_dir, 'orig_orthos.png')}`\n"
                f"- `{os.path.join(out_dir, 'retopo_wireframe.png')}`\n"
                f"- `{os.path.join(out_dir, 'retopo_uv_layout.png')}`\n"
                f"- `{os.path.join(out_dir, 'retopo_closeups.png')}`\n"
                f"Criteria to PASS: open_edges_above_ground == 0, non_manifold == 0, zero_area_faces == 0, LOD0 degen_uv == 0, "
                f"0 Unwrap failed, no Z-fighting/protruding spikes, all doors/windows/dormers/eaves match original proportions.\n"
                f"If anything fails and round < {max_fix_rounds}, diagnose exact coordinates/causes clearly."
            ),
            schema={
                "type": "object",
                "properties": {
                    "passed": {"type": "boolean"},
                    "defects": {"type": "array", "items": {"type": "string"}},
                    "fix_instructions": {"type": "string"},
                },
                "required": ["passed", "defects", "fix_instructions"],
            },
            role=f"Visual & Manifold Critic R{round_idx}",
            model="inherit",
        )
        if review["passed"]:
            log(f"Round {round_idx} PASSED all geometry, UV, bake, and visual gates!")
            passed = True
            break

        log(f"Round {round_idx} found {len(review['defects'])} defect(s): {review['defects']}")
        if round_idx == max_fix_rounds:
            break

        await agent(
            prompt=(
                f"Fix ALL reported defects in `{retopo_script}` according to `{defects_md}`.\n"
                f"Defects:\n" + "\n".join(f"- {d}" for d in review["defects"]) + "\n\n"
                f"Guidance:\n{review['fix_instructions']}\n"
                f"Edit `{retopo_script}` directly without rolling back working sections."
            ),
            schema={"type": "string"},
            role=f"Retopo Fixer R{round_idx}",
            model="pro",
        )

    phase("4. Finalize & Cleanup Temp Files")
    cleanup_cmd = (
        f'Remove-Item -Force -ErrorAction SilentlyContinue '
        f'"{out_dir}\\_ret_*.png", "{out_dir}\\_rortho_*.png", "{out_dir}\\_orig_*.png", "{out_dir}\\_ortho_*.png", '
        f'"{out_dir}\\_cu_*.png", "{out_dir}\\*.blend1", "{out_dir}\\_uv_polys.json"; '
        f'Get-ChildItem "{out_dir}" | Select-Object Name, Length'
    )
    await call_tool(
        "run_command",
        CommandLine=cleanup_cmd,
        WaitMsBeforeAsync=5000,
        toolSummary="Clean temp files and list final deliverables",
    )
    log(f"Workflow finished. Passed={passed}. Artifacts directory: {out_dir}")


await run_pipeline()

