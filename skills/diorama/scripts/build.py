#!/usr/bin/env python3
"""Export a photo-specific Sculta scene and stage it in a fresh Blender process."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys


def binary(name, fallback):
    for candidate in (os.getenv(name.upper()), name, fallback):
        if candidate and (path := shutil.which(os.path.expanduser(candidate))):
            return os.path.abspath(path)
    raise SystemExit(f"Cannot find {name}. Set {name.upper()} to the executable path.")


def export(model, dest):
    cmd = [binary("sculta", "~/.local/bin/sculta"), "eval", "--strict", "--scene", "--json",
           "--out", str(dest / "model.glb"), "--render", str(dest / "quad.png"),
           "--view", "quad", "--size", "1000", str(model)]
    result = subprocess.run(cmd, cwd=model.parent, stdout=subprocess.PIPE, encoding="utf-8")
    (dest / "sculta.json").write_text(result.stdout, encoding="utf-8")
    if result.returncode:
        raise SystemExit("Sculta failed. " + result.stdout[-2400:])
    report = json.loads(result.stdout)
    failed = [name for name, part in report["parts"].items()
              if not part["watertight"] or not part["consistent_winding"]
              or part["non_manifold_edges"] or part["non_manifold_verts"]
              or part["degenerate_faces"] or part["boundary_edges"]]
    if failed or not report["ok"] or report.get("boolean_approximate"):
        raise SystemExit(f"Check sculta.json. Invalid parts {failed}")
    with (dest / "model.glb").open("rb") as f:
        magic, version, length, count, kind = struct.unpack("<4s4I", f.read(20))
        if (magic, version, length, kind) != (b"glTF", 2, os.fstat(f.fileno()).st_size, 0x4E4F534A):
            raise SystemExit("Invalid GLB header")
        gltf = json.loads(f.read(count))
    nodes = sum("mesh" in n for n in gltf["nodes"])
    if not nodes or nodes < len(report["parts"]):
        raise SystemExit("Missing GLB mesh nodes")
    print(f"Strict Sculta export: {len(report['parts'])} named parts, {nodes} mesh nodes including instances.")
    for warning in report.get("warnings", []):
        print("Sculta warning:", warning)
    for line in report["text"].splitlines():
        if line.startswith("query:"):
            print(line)
    return nodes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument("destination", type=Path, help="New output folder")
    p.add_argument("--geometry-only", action="store_true", help="Stop after strict export and quad preview")
    p.add_argument("--review", action="store_true", help="Add multi-angle material and wireframe sheets")
    p.add_argument("--size", type=int, default=1800, help="Square PNG width")
    p.add_argument("--samples", type=int, default=128, help="Cycles maximum sample count")
    p.add_argument("--azimuth", type=float, default=-33, help="Camera angle in degrees from -Y toward +X")
    p.add_argument("--elevation", type=float, default=25)
    p.add_argument("--exposure", type=float, default=0, help="Exposure offset in stops")
    p.add_argument("--sun", type=float, help="Key light azimuth, defaults to 32 degrees left of camera")
    p.add_argument("--device", choices=["GPU", "CPU"], default="GPU")
    p.add_argument("--no-bevel", action="store_true", help="Omit extra edge bevels on simple boxes")
    a = p.parse_args()
    model, dest = a.model.expanduser().resolve(), a.destination.expanduser().resolve()
    if not model.is_file() or model.suffix != ".sculta":
        p.error("Supply a readable .sculta file")
    if not 64 <= a.size <= 16384 or a.samples <= 0 or not 0 < a.elevation < 90:
        p.error("Use 64..16384 pixels, positive samples and elevation between 0 and 90 degrees")
    if any(not math.isfinite(t) for t in (a.azimuth, a.exposure, a.sun or 0)):
        p.error("Use finite angles and exposure")
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        p.error("Choose a fresh destination to keep earlier revisions intact")
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(model, dest / "model.sculta")
    nodes = export(model, dest)
    if a.geometry_only:
        return
    options = {k: v for k, v in vars(a).items() if not isinstance(v, Path)}
    options["expected_nodes"] = nodes
    (dest / "settings.json").write_text(json.dumps(options, indent=2), encoding="utf-8")
    blender = binary("blender", "/Applications/Blender.app/Contents/MacOS/Blender")
    script = Path(__file__).resolve().with_name("studio.py")
    with (dest / "blender.log").open("w") as log:
        r = subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "1",
                            "-P", str(script), "--", str(dest)], stdout=log, stderr=subprocess.STDOUT)
    if r.returncode:
        raise SystemExit((dest / "blender.log").read_text(encoding="utf-8", errors="replace")[-2200:])
    files = ["model.blend", "hero.png", "quad.png", "metrics.json", "qa.json"]
    if a.review:
        files += ["review/material.png", "review/wire.png"]
    for name in files:
        if not (dest / name).stat().st_size:
            raise SystemExit(f"Empty {name}")
    print((dest / "metrics.json").read_text(encoding="utf-8"))
    qa = json.loads((dest / "qa.json").read_text(encoding="utf-8"))
    for warning in qa["warnings"][:8]:
        print("Inspect:", warning)
    if not qa["pass"]:
        raise SystemExit("Review qa.json and correct the model. " + str(qa["errors"][:8]))
    print("Inspect the images and qa.json in", dest)


if __name__ == "__main__":
    main()
