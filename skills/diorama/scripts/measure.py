#!/usr/bin/env python3
"""Map manually marked pixels to local facade coordinates. See references/measure.md."""
import argparse
import json
import math
from itertools import combinations
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key.strip() and key not in result, f"Empty or repeated key {key!r}")
        result[key] = value
    return result


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def pixel(p):
    require(isinstance(p, list) and len(p) == 2 and all(map(number, p)),
            f"Expected a finite [x,y] pixel pair, got {p!r}")
    return p


def solve(a, b, c, d, e, f):
    # Solve [a b / c d] * [u v] = [e f].
    det = a*d - b*c
    require(abs(det) > 1e-10 * max(abs(a), abs(b), abs(c), abs(d))**2,
            "Unstable perspective. Check the corners and point or choose another view.")
    return (e*d - b*f)/det, (a*f - e*c)/det


def rectifier(quad):
    require(isinstance(quad, list) and len(quad) == 4, "Expected four corners in quad")
    q = list(map(pixel, quad))
    x0, y0 = q[0]
    size = max(math.hypot(x-x0, y-y0) for x, y in q)
    for i, (x, y) in enumerate(q):
        ax, ay = q[i-1]
        bx, by = q[(i+1) % 4]
        require((x-ax)*(by-y) - (y-ay)*(bx-x) > 1e-7*size**2,
                "Need a convex, clockwise quad, top left first, in image coordinates")
    # Fit unit square -> image, then solve the inverse at each observed pixel.
    (_, _), (a, b), (c, d), (e, f) = [((x-x0)/size, (y-y0)/size) for x, y in q]
    g, h = solve(a-c, e-c, b-d, f-d, c-a-e, d-b-f)

    def project(p):
        x, y = pixel(p)
        x, y = (x-x0)/size, (y-y0)/size
        u, v = solve(a + g*(a-x), e + h*(e-x), b + g*(b-y), f + h*(f-y), x, y)
        require(1 + g*u + h*v > 0, "Point crosses the vanishing line")
        return u, 1-v
    return project


def measure(plane):
    w, h, scale = plane["width"], plane["height"], plane["scale"]
    require(number(w) and w > 0 and number(h) and h > 0, "Expected positive width and height")
    require(scale in ("estimated", "measured"), "Use estimated or measured for scale")
    require(isinstance(plane["views"], list) and plane["views"], "Expected a nonempty views list")
    points, photos = {}, set()
    for view in plane["views"]:
        photo = view["photo"]
        require(isinstance(photo, str) and photo.strip() and photo not in photos,
                f"Missing or repeated photo ID {photo!r}")
        photos.add(photo)
        try:
            project = rectifier(view["quad"])
            require(isinstance(view["points"], dict), "Expected a points object")
            for label, p in view["points"].items():
                info = points.setdefault(label, {"by_photo_m": {}, "hidden": [], "outside": []})
                if p is None:
                    info["hidden"].append(photo)
                    continue
                x, z = project(p)
                if not (-1e-8 <= x <= 1+1e-8 and -1e-8 <= z <= 1+1e-8):
                    info["outside"].append(photo)
                info["by_photo_m"][photo] = [round(x*w, 6), round(z*h, 6)]
        except ValueError as error:
            raise ValueError(f"{photo}: {error}") from error
    for info in points.values():
        samples = list(info["by_photo_m"].values())
        info["xz_m"] = [round(sum(axis)/len(samples), 6) for axis in zip(*samples)] or None
        info["spread_m"] = max((round(math.hypot(x-u, z-v), 6)
                                for (x, z), (u, v) in combinations(samples, 2)), default=None)
    return {"width": w, "height": h, "scale": scale, "points": points}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("marks", type=Path)
    cli.add_argument("-o", "--output", type=Path)
    args = cli.parse_args()
    try:
        planes = json.loads(args.marks.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)["planes"]
        require(isinstance(planes, dict) and planes, "Expected a nonempty planes object")
        result = {}
        for name, plane in planes.items():
            try:
                result[name] = measure(plane)
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError(f"{name}: {error}") from error
        data = json.dumps({"planes": result}, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            require(not args.output.exists() or not args.output.samefile(args.marks),
                    "Choose an output file different from the input")
            args.output.write_text(data + "\n", encoding="utf-8")
        else:
            print(data)
    except (OSError, TypeError, KeyError, ValueError, OverflowError) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
