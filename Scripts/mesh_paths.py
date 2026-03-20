import os
from pxr import Usd, UsdGeom

# Set your USD folder and output text file path
usd_folder = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted"
output_txt_path = r"C:\Users\Admin\Documents\Gamasome\IsaacSim Projects\Automation_Pipeline\Models_converted\mesh_paths.txt"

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

print(f"✅ Mesh paths exported to: {output_txt_path}")