import argparse
import asyncio
import os

from isaacsim import SimulationApp
kit = SimulationApp()

# ✅ Only import pxr *after* SimulationApp is created
from pxr import Usd, UsdGeom

import omni
from isaacsim.core.utils.extensions import enable_extension
enable_extension("omni.kit.asset_converter")


# --- FBX/OBJ to USD conversion using Isaac Sim ---
async def convert(in_file, out_file):
    import omni.kit.asset_converter

    def progress_callback(progress, total_steps):
        pass

    ctx = omni.kit.asset_converter.AssetConverterContext()
    ctx.ignore_materials = False
    instance = omni.kit.asset_converter.get_instance()
    task = instance.create_converter_task(in_file, out_file, progress_callback, ctx)

    while True:
        success = await task.wait_until_finished()
        if success:
            break
        await asyncio.sleep(0.1)
    return success


# --- USD Mesh Path Extraction using pxr.usd-core ---
def extract_mesh_paths(usd_folder, output_txt_path):
    with open(output_txt_path, "w") as out_file:
        for filename in os.listdir(usd_folder):
            if not filename.endswith(".usd"):
                continue

            usd_path = os.path.join(usd_folder, filename)
            stage = Usd.Stage.Open(usd_path)
            if not stage:
                print(f"❌ Failed to open: {filename}")
                continue

            mesh_paths = []
            for prim in stage.Traverse():
                if prim.IsA(UsdGeom.Mesh):
                    mesh_paths.append(prim.GetPath().pathString)

            out_file.write(f"{filename}:\n")
            for path in mesh_paths:
                out_file.write(f"  {path}\n")
            out_file.write("\n")
    print(f"\n✅ Mesh paths exported to: {output_txt_path}")


# --- Folder conversion + scanning ---
def process_folder(folder):
    supported_exts = ["fbx", "obj", "stl"]
    folder = os.path.abspath(folder)
    out_folder = folder + "_converted"
    os.makedirs(out_folder, exist_ok=True)

    print(f"\n📁 Converting folder: {folder}")
    for model in os.listdir(folder):
        ext = os.path.splitext(model)[1][1:].lower()
        if ext not in supported_exts:
            continue

        in_file = os.path.join(folder, model)
        out_file = os.path.join(out_folder, os.path.splitext(model)[0] + ".usd")

        if os.path.exists(out_file):
            print(f"🟡 Skipping (already converted): {model}")
            continue

        status = asyncio.get_event_loop().run_until_complete(convert(in_file, out_file))
        if status:
            print(f"✅ Converted: {model}")
        else:
            print(f"❌ Failed to convert: {model}")

    # Extract mesh paths
    txt_path = os.path.join(out_folder, "mesh_paths.txt")
    extract_mesh_paths(out_folder, txt_path)


# --- Entry point ---
if __name__ == "__main__":
    parser = argparse.ArgumentParser("Convert and scan USDs")
    parser.add_argument(
        "--folders", type=str, nargs="+", required=True,
        help="Input folders containing FBX/OBJ/STL files"
    )
    args = parser.parse_args()

    for folder in args.folders:
        process_folder(folder)

    kit.close()