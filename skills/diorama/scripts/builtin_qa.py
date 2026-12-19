"""Per-mesh checks and headless review sheets for use inside Blender."""
import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector


def topology(mesh):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.normal_update()
        return {
            "verts": len(bm.verts),
            "faces": len(bm.faces),
            "tris": len(mesh.loop_triangles),
            "ngons": sum(len(f.verts) > 4 for f in bm.faces),
            "boundary_edges": sum(e.is_boundary for e in bm.edges),
            "nonmanifold_edges": sum(not e.is_manifold for e in bm.edges),
            "wire_edges": sum(e.is_wire for e in bm.edges),
            "loose_verts": sum(not v.link_edges for v in bm.verts),
            "degenerate_faces": sum(f.calc_area() <= 1e-14 for f in bm.faces),
            "zero_length_edges": sum(e.calc_length() <= 1e-8 for e in bm.edges),
            "inconsistent_normals_edges": sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            "duplicate_verts": len(bm.verts) - len({tuple(v.co) for v in bm.verts}),
            "islands": None,
            "inside_out_islands": None,
            "invalid_coords": sum(not all(map(math.isfinite, v.co)) for v in bm.verts),
        }
    finally:
        bm.free()


def inspect(meshes):
    """Check the evaluated meshes, including any bevels added in the studio."""
    skipped = ["zfighting", "floating", "back_to_back", "enclosed", "islands", "inside_out_islands", "uv"]
    warnings = ["Built-in per-mesh QA skipped " + ", ".join(skipped)]
    errors, objects = [], {}
    graph = bpy.context.evaluated_depsgraph_get()
    lowest = None
    for ob in meshes:
        evaluated = ob.evaluated_get(graph)
        mesh = evaluated.data
        mesh.calc_loop_triangles()
        stats = topology(mesh)
        stats["scale"] = list(ob.scale)
        stats["materials"] = sum(slot.material is not None for slot in ob.material_slots)
        objects[ob.name] = stats
        if not stats["tris"]:
            errors.append(f"{ob.name} has no triangles")
        if not stats["materials"]:
            warnings.append(f"{ob.name} lacks a material")
        for key in ("nonmanifold_edges", "loose_verts", "degenerate_faces", "zero_length_edges",
                    "inconsistent_normals_edges", "invalid_coords"):
            if stats[key]:
                errors.append(f"{ob.name} {key} = {stats[key]}")
        if stats["duplicate_verts"]:
            warnings.append(f"{ob.name} has coincident vertices")
        if stats["verts"] and not stats["invalid_coords"]:
            z = min((evaluated.matrix_world @ v.co).z for v in mesh.vertices)
            lowest = z if lowest is None else min(lowest, z)
    if not objects:
        errors.append("No model meshes")
    if lowest is not None and abs(lowest) > .0001:
        warnings.append(f"Model lowest point z={lowest:.6g} differs from ground z=0")
    return {"scope": "builtin", "skipped": skipped, "ok": True, "pass": not errors,
            "errors": errors, "warnings": warnings, "ground_z": lowest,
            "objects": objects, "zfighting": [], "floating": [], "back_to_back": [], "enclosed": []}


def review_material(mat, wire):
    """Use opaque, unlit previews and pixel-width triangle edges on the evaluated mesh."""
    tree = mat.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    emission = tree.nodes.new("ShaderNodeEmission")
    color = tree.nodes.new("ShaderNodeMixRGB")
    if wire:
        edge = tree.nodes.new("ShaderNodeWireframe")
        edge.use_pixel_size = True
        edge.inputs["Size"].default_value = 1.05
        tree.links.new(edge.outputs[0], color.inputs[0])
        color.inputs[1].default_value = (.79, .82, .84, 1)
        color.inputs[2].default_value = (.018, .027, .035, 1)
    else:
        geometry = tree.nodes.new("ShaderNodeNewGeometry")
        light = tree.nodes.new("ShaderNodeVectorMath")
        light.operation = "DOT_PRODUCT"
        light.inputs[1].default_value = (-.33, -.49, .8)
        tree.links.new(geometry.outputs["Normal"], light.inputs[0])
        tree.links.new(light.outputs["Value"], color.inputs[0])
        color.inputs[1].default_value = tuple(v*.64 for v in mat.diffuse_color[:3]) + (1,)
        color.inputs[2].default_value = mat.diffuse_color
    tree.links.new(color.outputs[0], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])


def review(scene, meshes, views, folder, res):
    """Generate six square views after saving the original scene and rendering the hero."""
    folder.mkdir(exist_ok=True)
    model = set(meshes)
    for ob in scene.objects:
        if ob not in model and ob != scene.camera:
            ob.hide_render = True
    scene.render.resolution_x = scene.render.resolution_y = res
    scene.render.use_persistent_data = True
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    background = next(n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (.085, .1, .12, 1)
    background.inputs["Strength"].default_value = 1
    camera = scene.camera
    camera.data.type = "ORTHO"
    camera.data.shift_x = camera.data.shift_y = 0
    directions = {"front": (0, -1, 0), "right": (1, 0, 0), "back": (0, 1, 0),
                  "left": (-1, 0, 0), "top": (0, 0, 1), "three_quarter": (1, -1.5, .94)}
    corners = [ob.matrix_world @ Vector(p) for ob in meshes for p in ob.bound_box]
    minimum = Vector(min(v) for v in zip(*corners))
    maximum = Vector(max(v) for v in zip(*corners))
    center = (minimum + maximum) * .5
    extent = (maximum - minimum).length
    camera.data.clip_start, camera.data.clip_end = extent*.01, extent*5
    neutral = bpy.data.materials.new("Review fallback")
    for ob in meshes:
        if not ob.material_slots:
            ob.data.materials.append(neutral)
        for slot in ob.material_slots:
            if slot.material is None:
                slot.material = neutral
    materials = {slot.material for ob in meshes for slot in ob.material_slots}
    for mode in ("material", "wire"):
        for mat in materials:
            review_material(mat, mode == "wire")
        panel = np.empty((res*2, res*3, 4), dtype=np.float32)
        for i, name in enumerate(views):
            axis = Vector(directions[name]).normalized()
            camera.location = center + axis * extent * 2
            rotation = (-axis).to_track_quat("-Z", "Y")
            if name == "top":
                rotation.identity()
            camera.rotation_euler = rotation.to_euler()
            inv = rotation.inverted()
            projected = (inv @ (p-center) for p in corners)
            camera.data.ortho_scale = 2.25 * max(max(abs(v.x), abs(v.y)) for v in projected)
            path = folder / f"{mode}_{name}.png"
            scene.render.filepath = str(path)
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise RuntimeError(f"Failed to render {path.name}")
            tile = bpy.data.images.load(str(path), check_existing=False)
            pixels = np.empty(res*res*4, dtype=np.float32)
            tile.pixels.foreach_get(pixels)
            bpy.data.images.remove(tile)
            x, y = (i % 3)*res, (1-i//3)*res
            panel[y:y+res, x:x+res] = pixels.reshape(res, res, 4)
        sheet = bpy.data.images.new(mode, res*3, res*2, alpha=False)
        sheet.pixels.foreach_set(panel.ravel())
        sheet.filepath_raw = str(folder / f"{mode}.png")
        sheet.file_format = "PNG"
        sheet.save()
        bpy.data.images.remove(sheet)
