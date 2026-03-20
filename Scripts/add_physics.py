import os
import json
from pxr import Usd, UsdGeom, UsdPhysics, UsdShade, Sdf
from omni.physx.scripts import physicsUtils
import omni.physx

# =============================================
# SETTINGS - EDIT THESE
# =============================================

USD_FOLDER = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted"

MATERIAL_CONFIG_PATH = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Scripts\material_config.json"

# Choose which material to apply to all assets in the folder
# Options: "wood", "steel", "plastic" (must match a name in your JSON)
MATERIAL_TO_APPLY = "wood"

# =============================================


# --- Load material properties from JSON ---
def load_material_config(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Add physics properties to a single USD file ---
def add_physics_to_usd(usd_path, material_props):
    stage = Usd.Stage.Open(usd_path)
    if not stage:
        print(f"Could not open: {usd_path}")
        return False

    filename = os.path.basename(usd_path)
    print(f"Adding physics to: {filename}")

    # Get material values from JSON
    density          = material_props["density"]
    static_friction  = material_props["static_friction"]
    dynamic_friction = material_props["dynamic_friction"]
    restitution      = material_props["restitution"]

    # Find all mesh prims in the stage
    mesh_prims = [prim for prim in stage.Traverse() if prim.IsA(UsdGeom.Mesh)]

    if not mesh_prims:
        print(f"  No meshes found in: {filename}")
        return False

    for mesh_prim in mesh_prims:
        mesh_path = mesh_prim.GetPath()
        print(f"  Processing mesh: {mesh_path}")

        # --- 1. Add Collision with SDF approximation ---
        collision_api = UsdPhysics.CollisionAPI.Apply(mesh_prim)
        collision_api.CreateCollisionEnabledAttr(True)

        # UsdPhysics.MeshCollisionAPI sets the base approximation
        mesh_collision_api = UsdPhysics.MeshCollisionAPI.Apply(mesh_prim)
        mesh_collision_api.CreateApproximationAttr("sdf")

        # PhysxSchema is required to actually enable SDF for dynamic bodies
        try:
            from pxr import PhysxSchema
            physx_collision_api = PhysxSchema.PhysxCollisionAPI.Apply(mesh_prim)
            physx_collision_api.CreateRestOffsetAttr(0.0)
            physx_collision_api.CreateContactOffsetAttr(0.02)
            physx_sdf_api = PhysxSchema.PhysxSDFMeshCollisionAPI.Apply(mesh_prim)
            physx_sdf_api.CreateSdfResolutionAttr(256)
            print(f"    Collision (SDF) added")
        except Exception as e:
            print(f"    SDF via PhysxSchema failed: {e} -- falling back to convexDecomposition")
            mesh_collision_api.CreateApproximationAttr("convexDecomposition")

        # --- 2. Add Rigid Body ---
        rigid_body_api = UsdPhysics.RigidBodyAPI.Apply(mesh_prim)
        rigid_body_api.CreateRigidBodyEnabledAttr(True)
        print(f"    Rigid body added")

        # --- 4. Create Physics Material at /World/PhysicsMaterials/<name> ---
        material_prim_path = Sdf.Path(f"/World/PhysicsMaterials/{MATERIAL_TO_APPLY}_material")
        material_prim = stage.DefinePrim(material_prim_path, "Material")

        # Apply UsdPhysics.MaterialAPI to make it a physics material (not visual)
        physics_material_api = UsdPhysics.MaterialAPI.Apply(material_prim)
        physics_material_api.CreateStaticFrictionAttr(float(static_friction))
        physics_material_api.CreateDynamicFrictionAttr(float(dynamic_friction))
        physics_material_api.CreateRestitutionAttr(float(restitution))
        physics_material_api.CreateDensityAttr(float(density))

        # Bind the physics material to the mesh using UsdShade with physics purpose
        binding_api = UsdShade.MaterialBindingAPI.Apply(mesh_prim)
        binding_api.Bind(
            UsdShade.Material(material_prim),
            UsdShade.Tokens.weakerThanDescendants,
            "physics"
        )
        print(f"    Physics material applied  |  Static friction: {static_friction}  |  Dynamic friction: {dynamic_friction}  |  Restitution: {restitution}")

    stage.GetRootLayer().Save()
    print(f"  Saved: {filename}\n")
    return True


# --- Process all USDs in the folder ---
def process_folder(folder, material_props):
    usd_files = [f for f in os.listdir(folder) if f.endswith(".usd")]

    if not usd_files:
        print(f"No USD files found in: {folder}")
        return

    print(f"Found {len(usd_files)} USD files")
    print(f"Applying material: {MATERIAL_TO_APPLY}")
    print(f"  Density:          {material_props['density']} kg/m3")
    print(f"  Static friction:  {material_props['static_friction']}")
    print(f"  Dynamic friction: {material_props['dynamic_friction']}")
    print(f"  Restitution:      {material_props['restitution']}")
    print(f"  Collision:        SDF")
    print()

    success_count = 0
    fail_count    = 0

    for filename in sorted(usd_files):
        usd_path = os.path.join(folder, filename)
        result   = add_physics_to_usd(usd_path, material_props)
        if result:
            success_count += 1
        else:
            fail_count += 1

    print(f"Finished. {success_count} files processed successfully, {fail_count} failed.")


# --- Main ---
def main():
    # Load material config
    if not os.path.exists(MATERIAL_CONFIG_PATH):
        print(f"material_config.json not found at: {MATERIAL_CONFIG_PATH}")
        return

    config = load_material_config(MATERIAL_CONFIG_PATH)

    # Check if chosen material exists in JSON
    if MATERIAL_TO_APPLY not in config["materials"]:
        print(f"Material '{MATERIAL_TO_APPLY}' not found in config.")
        print(f"Available materials: {list(config['materials'].keys())}")
        return

    material_props = config["materials"][MATERIAL_TO_APPLY]

    # Check if USD folder exists
    if not os.path.exists(USD_FOLDER):
        print(f"USD folder not found: {USD_FOLDER}")
        return

    process_folder(USD_FOLDER, material_props)


main()