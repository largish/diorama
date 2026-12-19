"""Fit a perspective check camera to manually paired XYZ and pixel landmarks in Blender."""
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Matrix
import numpy as np


def basis(yaw, pitch, roll):
    # Camera faces +Y at zero yaw. Rows are right, up and backward in world space.
    c, s = math.cos(yaw), math.sin(yaw)
    u, v = math.cos(pitch), math.sin(pitch)
    r, t = math.cos(roll), math.sin(roll)
    return np.array([[r,t,0],[-t,r,0],[0,0,1]]) @ np.array([[c,-s,0],[-s*v,-c*v,u],[-s*u,-c*u,-v]])


def triangulate(paths):
    # Estimate the common point nearest to the viewing rays. Skip ill-conditioned pairs.
    rays = {}
    for path in dict.fromkeys(p.resolve() for p in paths):
        info = json.loads((path / "projection.json").read_text(encoding="utf-8-sig"))
        w, h = info["size"]
        eye = np.array(info["eye_m"])
        R = np.array(info["camera_to_world"])
        f = info["horizontal_lens_mm"] * w / 36
        for name, xy in info.get("locate", {}).items():
            if xy is None:
                continue
            i, j = xy
            ray = R @ np.array([(i-w/2)/f, -(j-h/2)/f, -1])
            ray /= np.linalg.norm(ray)
            rays.setdefault(name, []).append((eye, ray))
    estimates = {}
    for name, obs in rays.items():
        sine = max(float(np.linalg.norm(np.cross(d,e))) for _,d in obs for _,e in obs)
        if sine < math.sin(math.radians(5)):
            estimates[name] = {"xyz_m": None, "reason": "Need better separated viewpoints"}
            continue
        A = np.vstack([np.eye(3)-np.outer(d,d) for _,d in obs])
        b = np.hstack([a @ eye for a,(eye,_) in zip(A.reshape(-1,3,3),obs)])
        xyz = np.linalg.lstsq(A,b,rcond=None)[0]
        if any(np.dot(xyz-eye, ray) <= 0 for eye,ray in obs):
            estimates[name] = {"xyz_m": None, "reason": "Behind a camera. Recheck correspondences"}
            continue
        gap = np.linalg.norm((A@xyz-b).reshape(-1,3),axis=1)
        estimates[name] = dict(xyz_m=xyz.round(4).tolist(), views=len(obs),
                               max_ray_distance_m=round(float(max(gap)),4))
    if not estimates:
        raise ValueError("Add matching pixel pairs under locate in the photo files")
    return estimates


def main():
    args = sys.argv[sys.argv.index("--")+1:]
    if args[0] == "--triangulate":
        result = triangulate([Path(p) for p in args[2:]])
        with Path(args[1]).open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, ensure_ascii=False, allow_nan=False)
        return
    if not bpy.app.background:
        raise RuntimeError("Run with Blender -b on a saved model")
    source, destination = map(Path, sys.argv[sys.argv.index("--")+1:])
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    w, h = data["size"]
    if not all(isinstance(v,int) and 64 <= v <= 16384 for v in (w,h)):
        raise ValueError("Invalid pixel dimensions")
    anchors, checks = data["fit"], data.get("check", {})
    if len(anchors) < 6 or set(anchors) & set(checks):
        raise ValueError("Provide six or more named landmarks and keep check points separate")
    names = list(anchors) + list(checks)
    rows = np.asarray([*anchors.values(),*checks.values()], dtype=float)
    if rows.shape != (len(names), 5) or not np.all(np.isfinite(rows)):
        raise ValueError("Each landmark needs X, Y, Z, pixel x, pixel y")
    xyz, uv = rows[:,:3], rows[:,3:]
    cloud = xyz[:len(anchors)]
    if np.linalg.matrix_rank(cloud-cloud.mean(axis=0)) < 3:
        raise ValueError("Use landmarks at several depths. A single plane cannot constrain this fit.")
    if np.linalg.matrix_rank(uv[:len(anchors)]-uv[:len(anchors)].mean(axis=0)) < 2:
        raise ValueError("Image landmarks are collinear")
    start = np.asarray(data["eye"], dtype=float)
    if start.shape != (3,) or not np.isfinite(start).all():
        raise ValueError("Supply an initial eye position [x, y, z]")
    dx,dy,dz = cloud.mean(axis=0)-start
    p = np.array([*start, math.atan2(dx,dy), math.atan2(dz, math.hypot(dx,dy)), 0,
                  math.log(data.get("lens_mm", 45))])
    def project(a):
        local = (xyz-a[:3]) @ basis(*a[3:6]).T
        depth = -local[:,2]
        if np.min(depth) <= .01 or not math.log(8) < a[6] < math.log(350):
            return None
        f = w*math.exp(a[6])/36
        return local[:,:2] * np.array([f,-f])/depth[:,None] + np.array([w/2,h/2])
    def errors(a):
        view = project(a)
        if view is None:
            return None
        return (view-uv)[:len(anchors)].reshape(-1)
    # Damped least squares with a pixel residual for each coordinate.
    damping = .001
    for _ in range(90):
        e = errors(p)
        if e is None:
            raise ValueError("Check the initial eye position and lens")
        shifted = [errors(p+d) for d in np.eye(7)*1.e-6]
        if any(v is None for v in shifted):
            raise ValueError("Fit hit camera limits. Check landmark pairs and initial camera")
        J = (np.column_stack(shifted)-e[:,None])/1.e-6
        step = np.linalg.solve(J.T@J+damping*np.diag((J*J).sum(axis=0)+1.e-8), -J.T@e)
        candidate = errors(p+step)
        if candidate is not None and np.linalg.norm(candidate) < np.linalg.norm(e):
            p += step
            damping = max(1.e-10, damping*.4)
            if np.linalg.norm(step) < 1.e-8:
                break
        else:
            damping *= 5
            if damping > 1.e10:
                break
    predicted = project(p)
    distance = np.linalg.norm(predicted-uv,axis=1)
    report = dict(size=[w,h], locate=data.get("locate", {}), eye_m=p[:3].tolist(), horizontal_lens_mm=math.exp(p[6]),
                  camera_to_world=basis(*p[3:6]).T.tolist(),
                  fit_rms_px=round(float(np.mean(distance[:len(anchors)]**2)**.5),3),
                  points={k:dict(role="fit" if k in anchors else "check",
                                 estimated_px=predicted[i].round(2).tolist(),
                                 error_px=round(float(distance[i]),3)) for i,k in enumerate(names)})
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "projection.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    sc = bpy.context.scene
    camera = bpy.data.objects.new("Check view", bpy.data.cameras.new("Check view"))
    sc.collection.objects.link(camera)
    camera.data.sensor_fit = "HORIZONTAL"
    camera.data.sensor_width = 36
    camera.data.lens = report["horizontal_lens_mm"]
    camera.data.clip_end = max(500.0, float(np.max(np.linalg.norm(xyz-p[:3],axis=1)))*3)
    pose = Matrix(report["camera_to_world"]).to_4x4()
    pose.translation = p[:3].tolist()
    camera.matrix_world = pose
    sc.camera = camera
    sc.render.resolution_x, sc.render.resolution_y = w,h
    sc.render.resolution_percentage = 100
    sc.render.pixel_aspect_x = sc.render.pixel_aspect_y = 1
    sc.render.filepath = str(destination.resolve() / "view.png")
    sc.render.image_settings.file_format = "PNG"
    sc.cycles.samples = 16
    bpy.context.view_layer.update()
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    for point, pixel in zip(xyz,predicted):
        q = world_to_camera_view(sc, camera, Vector(point))
        if math.hypot(w*q.x-pixel[0],h*(1-q.y)-pixel[1]) > .1:
            raise ValueError("Camera projection does not match Blender")
    if "FINISHED" not in bpy.ops.render.render(write_still=True):
        raise RuntimeError("Failed to render check view")
    print("Camera fit RMS in pixels", report["fit_rms_px"])


if __name__ == "__main__":
    main()
