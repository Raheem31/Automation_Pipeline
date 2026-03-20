import asyncio
import os
import json
from pxr import Usd, UsdGeom, UsdPhysics, UsdShade, Sdf
import omni
from isaacsim.core.utils.extensions import enable_extension

enable_extension("omni.kit.asset_converter")

# =============================================
# SETTINGS - EDIT THESE
# =============================================

FOLDERS_TO_PROCESS = [
    {
        "input":    r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models",
        "output":   r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted",
        "material": "wood",   # options: "wood", "steel", "plastic"
    },
    # Add more folder pairs here if needed:
    # {
    #     "input":    r"C:\path\to\another\input",
    #     "output":   r"C:\path\to\another\output",
    #     "material": "steel",
    # },
]

MATERIAL_CONFIG_PATH = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Scripts\material_config.json"

# =============================================


# --- Load material config from JSON ---
def load_material_config(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- FBX/OBJ/STL to USD Conversion ---
async def convert(in_file, out_file):
    import omni.kit.asset_converter

    def progress_callback(progress, total_steps):
        pass

    ctx = omni.kit.asset_converter.AssetConverterContext()
    ctx.ignore_materials = False
    ctx.use_meter_as_world_unit = True
    instance = omni.kit.asset_converter.get_instance()
    task = instance.create_converter_task(in_file, out_file, progress_callback, ctx)

    while True:
        success = await task.wait_until_finished()
        if success:
            break
        await asyncio.sleep(0.1)
    return success


# --- Clean USD: Remove LODs above LOD0 and collision meshes ---
def clean_usd_keep_lod0(usd_path):
    stage = Usd.Stage.Open(usd_path)
    if not stage:
        print(f"Could not open for cleaning: {usd_path}")
        return False

    prims_to_delete = []

    for prim in stage.Traverse():
        name       = prim.GetName()
        name_upper = name.upper()

        is_collision = (
            name_upper.startswith("UCX_") or
            name_upper.startswith("UBX_") or
            name_upper.startswith("USP_")
        )

        is_unwanted_lod = (
            "LOD" in name_upper and
            "LOD0" not in name_upper
        )

        if is_collision or is_unwanted_lod:
            prims_to_delete.append(prim.GetPath())

    if not prims_to_delete:
        return True

    for path in prims_to_delete:
        stage.RemovePrim(path)
        print(f"  Removed: {path}")

    stage.GetRootLayer().Save()
    return True


# --- Add Physics Properties to a USD file ---
def add_physics_to_usd(usd_path, material_name, material_props, config):
    stage = Usd.Stage.Open(usd_path)
    if not stage:
        print(f"Could not open for physics: {usd_path}")
        return False

    filename   = os.path.basename(usd_path)
    asset_name = os.path.splitext(filename)[0]

    # Get material values
    density          = material_props["density"]
    static_friction  = material_props["static_friction"]
    dynamic_friction = material_props["dynamic_friction"]
    restitution      = material_props["restitution"]

    # Check for density override or mass override in mesh_overrides
    mass_override    = None
    mesh_overrides   = config.get("mesh_overrides", {})
    if asset_name in mesh_overrides:
        override = mesh_overrides[asset_name]
        if "density_override" in override:
            density = override["density_override"]
            print(f"  Density override: {density} kg/m3")
        if "mass_override" in override:
            mass_override = override["mass_override"]
            print(f"  Mass override: {mass_override} kg")

    # Find all mesh prims
    mesh_prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Mesh)]
    if not mesh_prims:
        print(f"  No meshes found in: {filename}")
        return False

    # Create physics material directly under /World
    material_prim_path = Sdf.Path(f"/World/{material_name}_material")
    material_prim      = stage.DefinePrim(material_prim_path, "Material")
    physics_mat_api    = UsdPhysics.MaterialAPI.Apply(material_prim)
    physics_mat_api.CreateStaticFrictionAttr(float(static_friction))
    physics_mat_api.CreateDynamicFrictionAttr(float(dynamic_friction))
    physics_mat_api.CreateRestitutionAttr(float(restitution))
    physics_mat_api.CreateDensityAttr(float(density))

    for mesh_prim in mesh_prims:
        mesh_path = mesh_prim.GetPath()
        print(f"  Processing mesh: {mesh_path}")

        # 1. Collision
        collision_api = UsdPhysics.CollisionAPI.Apply(mesh_prim)
        collision_api.CreateCollisionEnabledAttr(True)

        mesh_collision_api = UsdPhysics.MeshCollisionAPI.Apply(mesh_prim)
        mesh_collision_api.CreateApproximationAttr("sdf")

        try:
            from pxr import PhysxSchema
            physx_collision_api = PhysxSchema.PhysxCollisionAPI.Apply(mesh_prim)
            physx_collision_api.CreateRestOffsetAttr(0.0)
            physx_collision_api.CreateContactOffsetAttr(0.02)
            physx_sdf_api = PhysxSchema.PhysxSDFMeshCollisionAPI.Apply(mesh_prim)
            physx_sdf_api.CreateSdfResolutionAttr(256)
            print(f"    Collision (SDF) added")
        except Exception as e:
            print(f"    SDF failed: {e} -- falling back to convexDecomposition")
            mesh_collision_api.CreateApproximationAttr("convexDecomposition")

        # 2. Rigid Body
        rigid_body_api = UsdPhysics.RigidBodyAPI.Apply(mesh_prim)
        rigid_body_api.CreateRigidBodyEnabledAttr(True)
        print(f"    Rigid body added")

        # 4. Bind physics material
        binding_api = UsdShade.MaterialBindingAPI.Apply(mesh_prim)
        binding_api.Bind(
            UsdShade.Material(material_prim),
            UsdShade.Tokens.weakerThanDescendants,
            "physics"
        )
        print(f"    Physics material bound")

    stage.GetRootLayer().Save()
    print(f"  Physics saved: {filename}")
    return True


# --- Write Physics Report after all processing is done ---
def write_physics_report(usd_folder, output_txt_path):
    with open(output_txt_path, "w") as out_file:
        out_file.write("PHYSICS PROPERTIES REPORT\n")
        out_file.write("=" * 60 + "\n\n")

        for filename in sorted(os.listdir(usd_folder)):
            if not filename.endswith(".usd"):
                continue

            usd_path = os.path.join(usd_folder, filename)
            stage    = Usd.Stage.Open(usd_path)
            if not stage:
                out_file.write(f"{filename}: Could not open\n\n")
                continue

            out_file.write(f"{filename}\n")
            out_file.write("-" * 40 + "\n")

            for prim in stage.Traverse():
                if not prim.IsA(UsdGeom.Mesh):
                    continue

                mesh_path = prim.GetPath().pathString
                out_file.write(f"  Mesh: {mesh_path}\n")

                # Collision
                if prim.HasAPI(UsdPhysics.CollisionAPI):
                    mesh_col = UsdPhysics.MeshCollisionAPI(prim)
                    approx   = mesh_col.GetApproximationAttr().Get() if mesh_col else "unknown"
                    out_file.write(f"    Collision:        enabled\n")
                    out_file.write(f"    Approximation:    {approx}\n")
                else:
                    out_file.write(f"    Collision:        not set\n")

                # Rigid Body
                if prim.HasAPI(UsdPhysics.RigidBodyAPI):
                    out_file.write(f"    Rigid Body:       enabled\n")
                else:
                    out_file.write(f"    Rigid Body:       not set\n")

                # Mass - calculate from bounding box volume x density for display
                if prim.HasAPI(UsdPhysics.MassAPI):
                    mass_api = UsdPhysics.MassAPI(prim)
                    mass     = mass_api.GetMassAttr().Get()
                    out_file.write(f"    Mass:             {mass:.4f} kg (manual override)\n")
                else:
                    # Read density from physics material and calculate mass from mesh volume
                    binding_api = UsdShade.MaterialBindingAPI(prim)
                    binding     = binding_api.GetDirectBinding("physics")
                    mat_path    = binding.GetMaterialPath() if binding else None
                    if mat_path and str(mat_path) != "":
                        mat_prim  = stage.GetPrimAtPath(mat_path)
                        phys_mat  = UsdPhysics.MaterialAPI(mat_prim)
                        density   = phys_mat.GetDensityAttr().Get() or 1.0
                        mesh_geom = UsdGeom.Mesh(prim)
                        points    = mesh_geom.GetPointsAttr().Get()
                        if points and len(points) > 0:
                            min_x  = min(p[0] for p in points)
                            max_x  = max(p[0] for p in points)
                            min_y  = min(p[1] for p in points)
                            max_y  = max(p[1] for p in points)
                            min_z  = min(p[2] for p in points)
                            max_z  = max(p[2] for p in points)
                            volume = max(abs((max_x - min_x) * (max_y - min_y) * (max_z - min_z)), 0.001)
                            mass   = volume * density
                            out_file.write(f"    Mass:             {mass:.4f} kg (from density {density} kg/m3)\n")
                        else:
                            out_file.write(f"    Mass:             could not calculate\n")
                    else:
                        out_file.write(f"    Mass:             could not calculate (no material bound)\n")

                # Physics material via binding
                binding_api = UsdShade.MaterialBindingAPI(prim)
                binding     = binding_api.GetDirectBinding("physics")
                mat_path    = binding.GetMaterialPath() if binding else None

                if mat_path and str(mat_path) != "":
                    mat_prim = stage.GetPrimAtPath(mat_path)
                    if mat_prim:
                        phys_mat = UsdPhysics.MaterialAPI(mat_prim)
                        density  = phys_mat.GetDensityAttr().Get()
                        s_fric   = phys_mat.GetStaticFrictionAttr().Get()
                        d_fric   = phys_mat.GetDynamicFrictionAttr().Get()
                        restit   = phys_mat.GetRestitutionAttr().Get()
                        out_file.write(f"    Physics Material: {mat_path}\n")
                        out_file.write(f"    Density:          {density} kg/m3\n")
                        out_file.write(f"    Static Friction:  {s_fric}\n")
                        out_file.write(f"    Dynamic Friction: {d_fric}\n")
                        out_file.write(f"    Restitution:      {restit}\n")
                else:
                    out_file.write(f"    Physics Material: not bound\n")

                out_file.write("\n")

            out_file.write("\n")

    print(f"Physics report written to: {output_txt_path}")


# --- Process a Single Folder Pair ---
async def process_folder(input_folder, output_folder, material_name, material_props, config):
    supported_exts = ["fbx", "obj", "stl"]
    input_folder   = os.path.abspath(input_folder)
    output_folder  = os.path.abspath(output_folder)

    os.makedirs(output_folder, exist_ok=True)

    print(f"\nProcessing input folder: {input_folder}")
    print(f"Output folder:           {output_folder}")
    print(f"Material:                {material_name}")
    print()

    for model in os.listdir(input_folder):
        ext = os.path.splitext(model)[1][1:].lower()
        if ext not in supported_exts:
            continue

        in_file  = os.path.join(input_folder, model)
        out_file = os.path.join(output_folder, os.path.splitext(model)[0] + ".usd")

        # Step 1 - Convert
        if os.path.exists(out_file):
            print(f"Skipping conversion (already exists): {model}")
        else:
            print(f"Converting: {model} ...")
            success = await convert(in_file, out_file)
            if not success:
                print(f"Failed to convert: {model}")
                continue
            print(f"Converted: {model}")

        # Step 2 - Clean LODs and collision meshes
        print(f"Cleaning LODs: {model} ...")
        clean_usd_keep_lod0(out_file)

        # Step 3 - Add physics
        print(f"Adding physics: {model} ...")
        add_physics_to_usd(out_file, material_name, material_props, config)

        print()

    # Step 4 - Write physics report
    txt_path = os.path.join(output_folder, "physics_report.txt")
    write_physics_report(output_folder, txt_path)
    print(f"Done with folder: {input_folder}")


# --- Main ---
async def main():
    # Load config
    if not os.path.exists(MATERIAL_CONFIG_PATH):
        print(f"material_config.json not found at: {MATERIAL_CONFIG_PATH}")
        return

    config = load_material_config(MATERIAL_CONFIG_PATH)

    for pair in FOLDERS_TO_PROCESS:
        input_folder  = pair["input"]
        output_folder = pair["output"]
        material_name = pair.get("material", config.get("default_material", "wood"))

        if not os.path.exists(input_folder):
            print(f"Input folder not found: {input_folder}")
            continue

        if material_name not in config["materials"]:
            print(f"Material '{material_name}' not found in config.")
            print(f"Available materials: {list(config['materials'].keys())}")
            continue

        material_props = config["materials"][material_name]
        await process_folder(input_folder, output_folder, material_name, material_props, config)

    print("\nAll folders processed!")


asyncio.ensure_future(main())