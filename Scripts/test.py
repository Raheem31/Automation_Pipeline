import asyncio
import json
import logging
import os
from pathlib import Path
from pxr import Usd, UsdGeom, UsdPhysics, Gf

import omni
from isaacsim.core.utils.extensions import enable_extension

enable_extension("omni.kit.asset_converter")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# =============================================
# EDIT THESE SETTINGS
# =============================================

FOLDERS_TO_PROCESS = [
    {
        "input":  r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models\wood",
        "output": r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted\wood",
        "material": "wood"
    },
    {
        "input":  r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models\steel",
        "output": r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted\steel",
        "material": "steel"
    },
    {
        "input":  r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models\plastic",
        "output": r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted\plastic",
        "material": "plastic"
    },
]

# Path to your material_config.json
MATERIAL_CONFIG_PATH = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\material_config.json"

# Collision approximation method
COLLISION_APPROXIMATION = "sdf"

# Make assets instanceable (good for performance with many repeated assets)
MAKE_INSTANCEABLE = True

# =============================================


EXTS_INPUT = {".fbx", ".obj", ".stl"}


# --- Load material config from JSON ---
def load_material_config(config_path):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Convert FBX/OBJ to USD ---
async def convert(in_file, out_file):
    import omni.kit.asset_converter

    def progress_callback(progress, total_steps):
        pass

    ctx = omni.kit.asset_converter.AssetConverterContext()
    ctx.ignore_materials = False
    ctx.make_instanceable = MAKE_INSTANCEABLE

    instance = omni.kit.asset_converter.get_instance()
    task = instance.create_converter_task(str(in_file), str(out_file), progress_callback, ctx)

    while True:
        success = await task.wait_until_finished()
        if success:
            break
        await asyncio.sleep(0.1)
    return success


# --- Clean USD: Remove LODs above LOD0 and collision meshes ---
def clean_usd_keep_lod0(usd_path):
    stage = Usd.Stage.Open(str(usd_path))
    if not stage:
        logging.error("Could not open for cleaning: %s", usd_path)
        return False

    prims_to_delete = []

    for prim in stage.Traverse():
        name = prim.GetName()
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

    for path in prims_to_delete:
        stage.RemovePrim(path)
        logging.info("  Removed: %s", path)

    stage.GetRootLayer().Save()
    return True


# --- Calculate volume of mesh for mass estimation ---
def calculate_mesh_volume(mesh_prim):
    mesh = UsdGeom.Mesh(mesh_prim)
    points_attr = mesh.GetPointsAttr()
    if not points_attr:
        return 1.0

    points = points_attr.Get()
    face_counts = mesh.GetFaceVertexCountsAttr().Get()
    face_indices = mesh.GetFaceVertexIndicesAttr().Get()

    if not points or not face_counts or not face_indices:
        return 1.0

    volume = 0.0
    idx = 0
    for count in face_counts:
        if count == 3:
            v0 = points[face_indices[idx]]
            v1 = points[face_indices[idx + 1]]
            v2 = points[face_indices[idx + 2]]
            volume += Gf.Vec3d(v0).GetLength() * 0.01
        idx += count

    return max(abs(volume), 0.001)


# --- Add