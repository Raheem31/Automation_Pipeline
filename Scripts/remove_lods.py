import os
from pxr import Usd

# =============================================
# SET YOUR USD FOLDER HERE
USD_FOLDER = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted"
# =============================================


def clean_usd(usd_path):
    stage = Usd.Stage.Open(usd_path)
    if not stage:
        print(f"Could not open: {usd_path}")
        return False

    prims_to_delete = []

    for prim in stage.Traverse():
        name = prim.GetName()
        name_upper = name.upper()

        # Mark collision meshes for deletion
        is_collision = (
            name_upper.startswith("UCX_") or
            name_upper.startswith("UBX_") or
            name_upper.startswith("USP_")
        )

        # Mark LOD1 and above for deletion, keep LOD0
        is_unwanted_lod = (
            "LOD" in name_upper and
            "LOD0" not in name_upper
        )

        if is_collision or is_unwanted_lod:
            prims_to_delete.append(prim.GetPath())

    if not prims_to_delete:
        print(f"Nothing to remove in: {os.path.basename(usd_path)}")
        return True

    for path in prims_to_delete:
        stage.RemovePrim(path)
        print(f"  Removed: {path}")

    stage.GetRootLayer().Save()
    print(f"Cleaned and saved: {os.path.basename(usd_path)}")
    return True


def clean_folder(folder):
    usd_files = [f for f in os.listdir(folder) if f.endswith(".usd")]

    if not usd_files:
        print(f"No USD files found in: {folder}")
        return

    print(f"Found {len(usd_files)} USD files to process\n")

    success_count = 0
    fail_count = 0

    for filename in sorted(usd_files):
        usd_path = os.path.join(folder, filename)
        print(f"Processing: {filename}")
        result = clean_usd(usd_path)
        if result:
            success_count += 1
        else:
            fail_count += 1
        print()

    print(f"Finished. {success_count} cleaned successfully, {fail_count} failed.")


# Run
clean_folder(USD_FOLDER)