#!/usr/bin/env python3
"""Infer marked gaps in a horizontal row of equally spaced facade landmarks."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean

from measure import number, require, unique


def fit(measured, row):
    require(isinstance(row, dict), "Expected an object in the row file")
    require(not set(row) - {"plane", "axes", "tolerance_m", "allow_extrapolation"},
            "Unknown row setting. See references/bays.md")
    plane = measured["planes"][row["plane"]]
    width, height = plane["width"], plane["height"]
    require(all(number(d) and d > 0 for d in (width, height)), "Invalid plane dimensions")
    labels, tol = row["axes"], row["tolerance_m"]
    extrapolate = row.get("allow_extrapolation", False)
    require(type(extrapolate) is bool, "Expected a boolean allow_extrapolation")
    require(number(tol) and tol > 0, "Expected positive tolerance_m")
    require(isinstance(labels, list) and all(isinstance(k, str) and k.strip() for k in labels)
            and len(set(labels)) == len(labels), "Expected unique landmark names in axes")

    anchors, points = [], {}
    for i, label in enumerate(labels):
        require(label in plane["points"], f"{label}: mark even hidden points by name in measure.py")
        p = plane["points"][label]
        if p["xz_m"] is None:
            require(p["hidden"] and not p["by_photo_m"], f"{label}: expected a marked gap")
            continue
        x, z = p["xz_m"]
        require(number(x) and number(z) and 0 <= x <= width and 0 <= z <= height
                and not p["outside"], f"{label}: outside calibration rectangle")
        require(p["by_photo_m"], f"{label}: missing photo observation")
        spread = p["spread_m"]
        if len(p["by_photo_m"]) > 1:
            require(number(spread) and 0 <= spread <= tol, f"{label}: check cross-view spread")
        anchors.append((i, x, z))
        points[label] = {"status": "observed", "xz_m": [x, z],
                         "photos": list(p["by_photo_m"]), "spread_m": spread}

    require(len(anchors) >= 3, "Need at least three visible landmarks in the row")
    indices, xs, zs = zip(*anchors)
    i0, x0, z0 = mean(indices), mean(xs), mean(zs)
    pitch = sum((i-i0)*(x-x0) for i, x, _ in anchors) / sum((i-i0)**2 for i in indices)
    require(pitch > 0, "List the row from left to right")
    limit = min(tol, .08*pitch)
    for (i, x, _), (j, u, _) in zip(anchors, anchors[1:]):
        require(abs((u-x)/(j-i) - pitch) <= limit,
                f"{labels[i]} to {labels[j]}: uneven spacing. Check bay count or split the row")
    require(max(zs) - min(zs) <= limit, "Height varies. Use one level at a time")
    residuals = {}
    for i, x, z in anchors:
        label = labels[i]
        error = math.hypot(x0 + (i-i0)*pitch - x, z0-z)
        require(error <= limit, f"{label}: inconsistent with row fit")
        require((points[label]["spread_m"] or 0) <= limit, f"{label}: excessive cross-view spread")
        residuals[label] = round(error, 6)

    for i, label in enumerate(labels):
        if label in points:
            continue
        beyond = max(indices[0]-i, i-indices[-1], 0)
        require(not beyond or (extrapolate and beyond == 1),
                f"{label}: extrapolation needs explicit permission and is limited to one bay")
        x = x0 + (i-i0)*pitch
        require(0 <= x <= width, f"{label}: estimate falls beyond this plane")
        points[label] = {"status": "inferred", "xz_m": [round(x, 6), round(z0, 6)],
                         "method": "extrapolation" if beyond else "interpolation",
                         "confidence": "low" if beyond else "medium"}
    return {"plane": row["plane"], "scale": plane["scale"], "pitch_m": round(pitch, 6),
            "used_tolerance_m": round(limit, 6), "anchor_residuals_m": residuals,
            "points": {k: points[k] for k in labels}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("measured", type=Path)
    cli.add_argument("row", type=Path)
    cli.add_argument("-o", "--output", type=Path)
    args = cli.parse_args()
    try:
        inputs = (args.measured, args.row)
        result = fit(*(json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
                       for p in inputs))
        data = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            require(not args.output.exists() or not any(args.output.samefile(p) for p in inputs),
                    "Choose an output file different from both inputs")
            args.output.write_text(data + "\n", encoding="utf-8")
        else:
            print(data)
    except (OSError, TypeError, KeyError, ValueError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
