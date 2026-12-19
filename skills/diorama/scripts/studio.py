"""Run from build.py using Blender 5.2+ in a separate background process."""
import json
import math
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import bmesh
import bpy
from mathutils import Matrix, Vector

if not bpy.app.background:
    raise RuntimeError("Use build.py in a fresh background process.")
out = Path(sys.argv[sys.argv.index("--") + 1])
opt = SimpleNamespace(**json.loads((out / "settings.json").read_text(encoding="utf-8")))


def qa_backend():
    """Only import optional Python extensions from trusted skill directories."""
    mode = os.environ.get("DIORAMA_QA", "auto")
    if mode == "builtin":
        return None
    if mode in ("auto", "blender-asset-qa"):
        roots = [Path(os.getenv("CODEX_HOME") or "~/.codex").expanduser() / "skills",
                 Path.home() / ".agents" / "skills"]
        candidates = [root / "blender-asset-qa" / "scripts" for root in roots if root.is_absolute()]
    else:
        path = Path(mode).expanduser()
        if not path.is_absolute():
            raise ValueError("Use auto, builtin, blender-asset-qa or an absolute path for DIORAMA_QA")
        candidates = [path / "scripts", path]
    for folder in candidates:
        if all((folder / script).is_file() for script in ("qa_check.py", "review_shots.py")):
            return folder
    if mode != "auto":
        raise RuntimeError("Requested QA extension is missing qa_check.py or review_shots.py")
    return None


qa_dir = qa_backend()
if qa_dir:
    sys.path.insert(0, str(qa_dir))
    import qa_check
    import review_shots
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import builtin_qa


def save_json(name, data):
    (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def apply_scales(objects):
    # A glTF node can reuse a mesh at a different scale. Keep metric bevels consistent.
    scaled = {}
    for ob in objects:
        scale = tuple(ob.scale)
        if scale == (1, 1, 1):
            continue
        key = (ob.data, scale)
        if key not in scaled:
            me = ob.data.copy()
            me.transform(Matrix.Diagonal((*scale, 1.0)))
            if math.prod(scale) < 0:
                me.flip_normals()
            scaled[key] = me
        ob.data = scaled[key]
        ob.scale = (1, 1, 1)
    bpy.context.view_layer.update()


def clean(mesh):
    # Sculta's glTF export splits vertices for hard normals. Weld only coincident seams.
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=0.000001)
    bm.normal_update()
    bm.to_mesh(mesh)
    bm.free()
    if mesh.has_custom_normals:
        mesh.normals_split_custom_set([(0, 0, 0)] * len(mesh.loops))
    mesh.update()


def bevel(ob):
    if opt.no_bevel or len(ob.data.vertices) != 8 or len(ob.data.polygons) != 12:
        return
    w = min(0.012, min(ob.dimensions) * 0.082)
    if w < 0.0006:
        return
    mod = ob.modifiers.new("Edge highlights", "BEVEL")
    mod.limit_method, mod.width, mod.segments = "ANGLE", w, 3
    mod.use_clamp_overlap = mod.harden_normals = True


def decorate(mat):
    tree = mat.node_tree
    bs = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bs is None:
        return
    b = bs.inputs
    color = tuple(b["Base Color"].default_value)
    mat.diffuse_color = color
    kind = mat.name.split("_", 1)[0].lower()
    if kind in ("glass", "water") or b["Transmission Weight"].default_value > 0:
        b["IOR"].default_value = 1.333 if kind == "water" else 1.5
        return
    if b["Emission Strength"].default_value > 0 and any(b["Emission Color"].default_value[:3]):
        return
    # Frequencies in cycles per metre, relief in metres, then tone and roughness ranges.
    freq, relief, tone, rough = {
        "plaster": (68, .0018, .12, .11), "stone": (14, .006, .32, .16),
        "concrete": (38, .0025, .21, .14), "soil": (18, .016, .50, .19),
        "wood": (4.2, .0016, .38, .12), "metal": (80, .00015, .06, .11),
        "paint": (96, .00028, .07, .075), "grass": (7, .0025, .45, .12),
        "tile": (27, .0008, .15, .08)
    }.get(kind, (40, .001, .1, .08))
    link = tree.links.new

    def node(code, x, y):
        n = tree.nodes.new("ShaderNode" + code)
        n.location = (bs.location.x+x, bs.location.y+y)
        return n

    vec = node("NewGeometry", -1250, 50).outputs["Position"]
    if kind == "wood":
        stretch = node("VectorMath", -1010, 50)
        stretch.operation = "MULTIPLY"
        stretch.inputs[1].default_value = (.5, 4.0, 16.0)
        link(vec, stretch.inputs[0])
        vec = stretch.outputs[0]
    noise = node("TexNoise", -760, 60)
    noise.inputs["Scale"].default_value = freq
    noise.inputs["Detail"].default_value = 4
    link(vec, noise.inputs["Vector"])
    fac = noise.outputs["Fac"]
    if not b["Base Color"].is_linked:
        mix = node("MixRGB", -340, 180)
        for i, factor in enumerate((1 - tone, 1 + tone), 1):
            mix.inputs[i].default_value = (*[min(1, v * factor) for v in color[:3]], color[3])
        link(fac, mix.inputs[0])
        link(mix.outputs[0], b["Base Color"])
    if not b["Roughness"].is_linked:
        adjustment = node("MapRange", -340, -60)
        r = b["Roughness"].default_value
        adjustment.inputs["To Min"].default_value = max(.02, r-rough)
        adjustment.inputs["To Max"].default_value = min(1, r+rough)
        link(fac, adjustment.inputs[0])
        link(adjustment.outputs[0], b["Roughness"])
    if not b["Normal"].is_linked:
        bump = node("Bump", -340, -380)
        bump.inputs["Strength"].default_value = .36
        bump.inputs["Distance"].default_value = relief
        link(fac, bump.inputs["Height"])
        link(bump.outputs[0], b["Normal"])


def direction(azimuth, elevation):
    a, e = math.radians(azimuth), math.radians(elevation)
    return Vector((math.sin(a)*math.cos(e), -math.cos(a)*math.cos(e), math.sin(e)))


def studio_object(name, data):
    ob = bpy.data.objects.new(name, data)
    studio.objects.link(ob)
    return ob


def aim(ob, target):
    ob.rotation_euler = (target - ob.location).to_track_quat("-Z", "Y").to_euler()


def softbox(name, angle, altitude, power, width, rgb, aspect):
    light = bpy.data.lights.new(name, "AREA")
    light.shape = "RECTANGLE"
    light.energy, light.color = power * span**2, rgb
    light.size, light.size_y = span * width, span * width * aspect
    ob = studio_object(name, light)
    ob.location = center + direction(angle, altitude) * span * 1.42
    aim(ob, center)


def frame():
    camera = studio_object("Miniature", bpy.data.cameras.new("Miniature"))
    sc.camera = camera
    camera.data.lens = 100
    d = direction(opt.azimuth, opt.elevation)
    camera.location = center + d * span
    aim(camera, center)
    rotation = camera.rotation_euler.to_quaternion()
    local = [rotation.inverted() @ (p - center) for p in points]
    slope = .5 * camera.data.sensor_width / camera.data.lens
    # Fit all geometry, accounting for perspective and empty corners of the bounding box.
    distance = max(p.z + max(abs(p.x), abs(p.y)) / (.88 * slope) for p in local)
    camera.location = center + d * distance
    camera.data.clip_start, camera.data.clip_end = span * .001, distance + span * 12
    for i, axis in enumerate(("shift_x", "shift_y")):
        xy = [p[i] / ((distance-p.z)*2*slope) for p in local]
        setattr(camera.data, axis, (max(xy)+min(xy)) * .5)
    camera.data.dof.focus_distance = distance
    return camera


def cycles():
    sc.render.engine = "CYCLES"
    c = sc.cycles
    c.device = "CPU"
    if opt.device == "GPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for backend in ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI"):
            try:
                prefs.compute_device_type = backend
            except TypeError:
                continue
            prefs.refresh_devices()
            if any(d.type == backend for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == backend
                c.device = "GPU"
                break
    c.samples, c.use_adaptive_sampling = opt.samples, True
    c.adaptive_threshold = .012 if opt.samples >= 64 else .05
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 12, 4, 5, 9
    c.sample_clamp_indirect = 6
    c.use_denoising = True
    c.denoiser, c.denoising_input_passes = "OPENIMAGEDENOISE", "RGB_ALBEDO_NORMAL"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = opt.exposure
    sc.render.resolution_x = sc.render.resolution_y = opt.size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"


bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.unit_settings.system = "METRIC"
if "FINISHED" not in bpy.ops.import_scene.gltf(filepath=str(out / "model.glb")):
    raise RuntimeError("glTF import failed")
bpy.context.view_layer.update()
meshes = [o for o in sc.objects if o.type == "MESH"]
if len(meshes) != opt.expected_nodes:
    raise RuntimeError(f"Expected {opt.expected_nodes} meshes, got {len(meshes)}")
apply_scales(meshes)
for data in {o.data for o in meshes}:
    clean(data)
for ob in meshes:
    bevel(ob)
materials = {slot.material for ob in meshes for slot in ob.material_slots if slot.material}
for mat in materials:
    decorate(mat)
bpy.context.view_layer.update()
names = [o.name for o in meshes]
points = [ob.matrix_world @ v.co for ob in meshes for v in ob.data.vertices]
lo = Vector(min(col) for col in zip(*points))
hi = Vector(max(col) for col in zip(*points))
span = max(hi-lo)
center = (lo + hi) * .5
studio = bpy.data.collections.new("Studio")
sc.collection.children.link(studio)
cam = frame()
sc.world = bpy.data.worlds.new("Sky")
background = next(n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND")
background.inputs["Color"].default_value = (.54, .71, 1, 1)
background.inputs["Strength"].default_value = .32
sun_angle = opt.sun if opt.sun is not None else opt.azimuth - 32
sun = studio_object("Late sun", bpy.data.lights.new("Late sun", "SUN"))
sun.data.energy, sun.data.angle, sun.data.color = 4.35, math.radians(4), (1, .82, .62)
sun.location = center + direction(sun_angle, 37) * span * 2
aim(sun, center)
softbox("Cool skylight", opt.azimuth+64, 40, 21, 1.45, (.65, .82, 1), .68)
softbox("Warm rim", opt.azimuth+150, 39, 39, .96, (1, .84, .64), .45)
softbox("Reflection strip", opt.azimuth-75, 15, 6, .30, (.92, .96, 1), 2.6)
ground = bpy.data.meshes.new("Seamless paper")
ground.from_pydata([(span*x, span*y, 0) for x, y in [(-50,-50), (50,-50), (50,50), (-50,50)]], [], [(0,1,2,3)])
floor = studio_object("Shadow surface", ground)
floor.location = (center.x, center.y, lo.z-span*.00002)
paper = bpy.data.materials.new("Paper")
bs = next(n for n in paper.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
bs.inputs["Base Color"].default_value = (.36,.405,.445,1)
bs.inputs["Roughness"].default_value = .86
ground.materials.append(paper)
cycles()
bpy.context.view_layer.update()
if qa_dir:
    qa = qa_check.run(objects=names, profile="render", uv=False)
    qa["scope"] = "blender-asset-qa"
else:
    qa = builtin_qa.inspect(meshes)
save_json("qa.json", qa)
save_json("metrics.json", dict(blender=bpy.app.version_string, device=sc.cycles.device,
         mesh_objects=len(names), materials=len(materials),
         size_m=[round(x,4) for x in (hi-lo)], triangles=sum(m["tris"] for m in qa["objects"].values()),
         qa_scope=qa["scope"], qa_pass=qa["pass"], errors=len(qa["errors"]), warnings=len(qa["warnings"])))
# Keep context props and studio lights out of the model review.
for ob in sc.objects:
    ob.select_set(False)
    if ob.type == "EMPTY":
        ob.empty_display_size = span * .008
bpy.context.view_layer.objects.active = cam
for screen in bpy.data.screens:
    for ar in screen.areas:
        if ar.type == "VIEW_3D":
            space = ar.spaces.active
            space.region_3d.view_perspective = "CAMERA"
            space.overlay.show_overlays = False
            space.shading.color_type = "MATERIAL"
            space.clip_end = cam.data.clip_end
sc.render.filepath = "//hero.png"
if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(out / "model.blend"), relative_remap=False):
    raise RuntimeError("Failed to save .blend")
if "FINISHED" not in bpy.ops.render.render(write_still=True):
    raise RuntimeError("Cycles render failed")
if opt.review:
    views = ["front", "right", "back", "left", "top", "three_quarter"]
    if not qa_dir:
        builtin_qa.review(sc, meshes, views, out / "review", res=448)
    else:
        review_shots.run(objects=names, mode="material", views=views,
                         out=str(out / "review/material.png"), res=448)
        # Use an offset without angle compensation. Narrow triangles otherwise create spikes.
        # The review copies exist only in memory after saving the editable scene.
        ink = bpy.data.materials.new("Wire")
        ink.diffuse_color = (.004, .004, .004, 1)
        for mat in materials:
            mat.diffuse_color = (.74, .74, .74, 1)
        cages, copies = [], {}
        for ob in meshes:
            copy = ob.copy()
            if ob.data not in copies:
                me = ob.data.copy()
                me.materials.clear()
                me.materials.append(ink)
                copies[ob.data] = me
            copy.data = copies[ob.data]
            wire = copy.modifiers.new("Cage", "WIREFRAME")
            wire.thickness = .00145 * span
            wire.use_even_offset = False
            wire.use_replace = True
            studio.objects.link(copy)
            cages.append(copy.name)
        review_shots.run(objects=names+cages, mode="material", views=views,
                         out=str(out / "review/wire.png"), res=448)
