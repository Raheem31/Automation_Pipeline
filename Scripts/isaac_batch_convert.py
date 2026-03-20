#!/usr/bin/env python3
"""
Batch convert a folder of FBX/OBJ assets to USD (OpenUSD) using Isaac Sim tooling,
and prepare them for physics (colliders, rigid bodies, materials).

This script focuses on the batch conversion step using Isaac Sim's asset converter
and provides hooks for a post-conversion physics pass (to be implemented in a
follow-up step or inside Isaac Sim using its Python API).

Usage (example):
  python scripts/isaac_batch_convert.py \
    --input-dir /path/to/assets \
    --output-dir /path/to/outputs/usd \
    --make-instanceable \
    --collision-approximation convexDecomposition \
    --mass 1.0

Note: This script is designed to run inside the Omniverse/Isaac Sim Python
environment. If the ISAAC Lab CLI (convert_mesh.py) or the asset_converter API is
not available in your runtime, the script will emit helpful messages and exit.
"""

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

EXTS_INPUT = {".fbx", ".obj"}
DEFAULT_MASS = 1.0


def discover_assets(root_dir: Path):
    assets = []
    for p in root_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in EXTS_INPUT:
            assets.append(p)
    return assets


def ensure_parent(out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)


def convert_with_isaac_lab(input_path: Path, output_path: Path, args) -> bool:
    """Attempt to convert using Isaac Lab's convert_mesh.py, if available.
    If not found, raise RuntimeError. This function is best-effort and will log
    and return False if conversion cannot be performed via Isaac Lab.
    """
    # Require a path to Isaac Lab's conversion script
    if not args.isaac_lab_script:
        logging.error("No Isaac Lab script provided. Use --isaac-lab-script to point to convert_mesh.py or similar.")
        return False
    script = Path(args.isaac_lab_script).expanduser()
    if not script.exists():
        logging.error("Specified Isaac Lab script not found: %s", script)
        return False
    cmd = [sys.executable, str(script), "--input", str(input_path), "--output", str(output_path)]
    if args.make_instanceable:
        cmd += ["--make-instanceable"]
    if args.collision_approximation:
        cmd += ["--collision-approximation", str(args.collision_approximation)]
    if args.mass is not None:
        cmd += ["--mass", str(args.mass)]
    logging.info("Running Isaac Lab convert: %s", " ".join(cmd))
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        logging.error("Isaac Lab convert failed for %s. Output:\n%s", input_path, res.stdout)
        return False
        logging.info(res.stdout)
        return True

    # If no explicit script provided, try a best-effort CLI path (environment- or workspace-based)
    # This is a best-effort placeholder; users should set --isaac-lab-script to point to a usable script.
    logging.warning("No Isaac Lab script provided. Skipping conversion for: %s", input_path)
    return False


def post_process_usd(usd_path: Path, collision_approx: Optional[str] = None, mass: Optional[float] = None, density: Optional[float] = None):
    """Post-process the produced USD to add basic physics (colliders, mass, materials).
    This is a placeholder showing the intended flow. Implement this using UsdPhysics
    APIs inside Isaac Sim (in the script editor or a headless Python run).
    """
    logging.info("Post-processing USD physics for: %s", usd_path)
    try:
        from pxr import Usd
    except Exception:
        logging.warning("UsdPython API not available in this environment. Skipping post-processing for: %s", usd_path)
        return
    # Placeholder: actual physics setup should be implemented here using UsdPhysics APIs
    logging.debug("(Placeholder) would attach collider, rigid body, and material to: %s", usd_path)


def main():
    parser = argparse.ArgumentParser(description="Batch convert FBX/OBJ to USD for Isaac Sim (with optional post-physics setup).")
    parser.add_argument("--input-dir", required=False, help="Directory containing source assets (FBX/OBJ).")
    parser.add_argument("--output-dir", required=False, help="Directory to write converted USD files.")
    parser.add_argument("--isaac-lab-script", required=False, help="Path to convert_mesh.py or equivalent Isaac Lab script.")
    parser.add_argument("--make-instanceable", action="store_true", help="Pass --make-instanceable to the converter.")
    parser.add_argument("--collision-approximation", default="convexDecomposition", help="Collision approximation (e.g., convexDecomposition, sdf, boundingBox).")
    parser.add_argument("--mass", type=float, default=None, help="Optional per-asset mass override (kg).")
    parser.add_argument("--dry-run", action="store_true", help="Scan and report only; do not write files.")
    parser.add_argument("--verbose", action="store_true", help="Increase verbosity.")
    parser.add_argument("--log-file", default="batch_convert.log", help="Log file path.")
    parser.add_argument("--config", required=False, help="Path to JSON config with input_dir and output_dir.")
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.INFO)
    else:
        logging.getLogger().setLevel(logging.WARNING)

    # Resolve input/output dirs from CLI, config file, or environment as fallbacks
    input_root = None
    output_root = None
    # 1) CLI override
    if args.input_dir:
        input_root = Path(args.input_dir).resolve()
    # 2) Config file
    if not input_root and args.config:
        try:
            with open(args.config, "r", encoding="utf-8") as cf:
                cfg = json.load(cf)
            if "input_dir" in cfg:
                input_root = Path(cfg["input_dir"]).resolve()
            if "output_dir" in cfg:
                output_root = Path(cfg["output_dir"]).resolve()
        except Exception as e:
            logging.warning("Failed to read config file %s: %s", args.config, e)
    # 3) Environment variables as last-resort fallback
    if not input_root:
        env_in = os.environ.get("ISAAC_INPUT_DIR")
        if env_in:
            input_root = Path(env_in).resolve()
    if input_root and not input_root.exists():
        logging.error("Input directory does not exist: %s", input_root)
        sys.exit(2)
    if not output_root:
        # If not provided by CLI or config, attempt to infer from config or env
        if args.config:
            try:
                with open(args.config, "r", encoding="utf-8") as cf:
                    cfg = json.load(cf)
                if isinstance(cfg, dict) and "output_dir" in cfg:
                    output_root = Path(cfg["output_dir"]).resolve()
            except Exception:
                pass
        if not output_root:
            env_out = os.environ.get("ISAAC_OUTPUT_DIR")
            if env_out:
                output_root = Path(env_out).resolve()
    if not input_root or not output_root:
        logging.error("Input and output directories must be specified via --input-dir and --output-dir, or via --config, or via ISAAC_INPUT_DIR/ISAAC_OUTPUT_DIR env vars.")
        sys.exit(2)
    if not output_root.exists():
        output_root.mkdir(parents=True, exist_ok=True)
        logging.error("Input directory does not exist: %s", input_root)
        sys.exit(2)
    output_root.mkdir(parents=True, exist_ok=True)

    assets = discover_assets(input_root)
    if not assets:
        logging.info("No FBX/OBJ assets found under %s", input_root)
        sys.exit(0)

    # Persist a simple manifest for traceability
    manifest: dict = {"assets": []}
    for asset in assets:
        rel = asset.relative_to(input_root)
        out_usd = output_root / rel
        out_usd = out_usd.with_suffix(".usd")
        out_usd.parent.mkdir(parents=True, exist_ok=True)
        manifest["assets"].append({
            "input": str(asset),
            "output": str(out_usd),
            "mass": args.mass,
            "make_instanceable": args.make_instanceable,
            "collision_approximation": args.collision_approximation,
        })

        if not args.dry_run:
            # Step 1: Convert to USD
            try:
                converted = convert_with_isaac_lab(asset, out_usd, args)
            except Exception as e:
                logging.error("Failed to convert %s: %s", asset, e)
                converted = False
            if not converted:
                logging.warning("Skipping post-processing for %s due to conversion failure", asset)
                continue

            # Step 2: Post-process physics (colliders, mass, materials) - placeholder
            post_process_usd(out_usd, collision_approx=args.collision_approximation, mass=args.mass)

    # Write manifest for traceability
    if not args.dry_run:
        manifest_path = output_root / "assets_manifest.json"
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        logging.info("Wrote manifest: %s", manifest_path)

    logging.info("Batch conversion finished. Processed %d assets.", len(assets))


if __name__ == "__main__":
    main()
