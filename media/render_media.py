# Renders the extensions.blender.org listing images:
#   icon.png      256 x 256 PNG, transparent
#   featured.png  1920 x 1080 PNG (16:9)
#
# Uses the hand-made 3D mouse from media/ndof.blend (object "NDOF" with its materials) and the
# move/rotate graphics from its "gr" collection; everything else is built procedurally.
#
# Run from the repo root:
#   blender -b --factory-startup --python media/render_media.py -- [icon|featured|all]

import math
import os
import sys

import bpy
from mathutils import Vector

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
NDOF_BLEND = os.path.join(OUT_DIR, "ndof.blend")

ORANGE = (1.0, 0.42, 0.05, 1.0)


# ---------------------------------------------------------------- helpers

def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    engines = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 128
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.world = bpy.data.worlds.new("World")
    return scene


def set_world_color(scene, color, strength=1.0):
    world = scene.world
    try:
        world.use_nodes = True
    except Exception:
        pass
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = color
    bg.inputs["Strength"].default_value = strength


def new_material(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    return m


def material(name, color, metallic=0.0, roughness=0.45, alpha=1.0):
    m = new_material(name)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "BLENDED"
    return m


def flat(name, color, strength=1.0):
    """Unlit color (text, outlines)."""
    m = new_material(name)
    nt = m.node_tree
    nt.nodes.clear()
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    em.inputs["Strength"].default_value = strength
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def fading_grid_material(name, color, inner, outer):
    """Unlit grid lines that fade out between `inner` and `outer` distance from the origin."""
    m = new_material(name)
    nt = m.node_tree
    nt.nodes.clear()
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    length = nt.nodes.new("ShaderNodeVectorMath")
    length.operation = "LENGTH"
    fade = nt.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = inner
    fade.inputs["From Max"].default_value = outer
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = color
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(geo.outputs["Position"], length.inputs[0])
    nt.links.new(length.outputs["Value"], fade.inputs["Value"])
    nt.links.new(fade.outputs["Result"], em.inputs["Strength"])
    nt.links.new(em.outputs[0], out.inputs[0])
    return m


def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


def smooth(obj):
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def no_shadow(obj):
    if hasattr(obj, "visible_shadow"):
        obj.visible_shadow = False


def empty(name, location=(0, 0, 0), rotation=(0, 0, 0), scale=1.0):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.location = location
    e.rotation_euler = rotation
    e.scale = (scale, scale, scale)
    return e


def look_at(obj, target):
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def selected_outline(obj, thickness=0.035):
    """Blender-style orange 'selected' outline via an inverted hull."""
    outline = flat("Outline", ORANGE, 1.0)
    outline.use_backface_culling = True
    obj.data.materials.append(outline)
    sol = obj.modifiers.new("Outline", "SOLIDIFY")
    sol.thickness = thickness
    sol.offset = 1.0
    sol.use_flip_normals = True
    sol.material_offset = len(obj.data.materials) - 1


def text(par, body, size, location, color, align="LEFT"):
    curve = bpy.data.curves.new("Text", "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = align
    curve.align_y = "CENTER"
    obj = bpy.data.objects.new("Text", curve)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    assign(obj, flat("Text", color, 1.0))
    obj.parent = par
    no_shadow(obj)
    return obj


def area_light(location, target, energy, size, color=(1, 1, 1)):
    data = bpy.data.lights.new("Area", "AREA")
    data.energy = energy
    data.size = size
    data.color = color
    obj = bpy.data.objects.new("Area", data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    look_at(obj, target)
    return obj


def camera(location, target, lens=50):
    data = bpy.data.cameras.new("Camera")
    data.lens = lens
    cam = bpy.data.objects.new("Camera", data)
    bpy.context.scene.collection.objects.link(cam)
    cam.location = location
    look_at(cam, target)
    bpy.context.scene.camera = cam
    return cam


def render(scene, path, x, y):
    scene.render.resolution_x = x
    scene.render.resolution_y = y
    scene.render.resolution_percentage = 100
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print("WROTE", path)


# ---------------------------------------------------------------- assets from ndof.blend

def load_ndof(location=(0, 0, 0), scale=1.0, rotation_z=0.0, graphics=True, extra_objects=()):
    """Append the 3D mouse (and the 'gr' move/rotate graphics) under one root empty.

    In ndof.blend the mouse sits at the origin and the graphics are modelled around it, so parenting
    everything to one empty keeps them aligned. Returns (root, {name: object}).
    """
    names = ["NDOF", *extra_objects]
    with bpy.data.libraries.load(NDOF_BLEND, link=False) as (src, dst):
        dst.objects = names
        dst.collections = ["gr"] if graphics else []

    objects = {o.name: o for o in dst.objects if o is not None}
    if graphics:
        for o in dst.collections[0].objects:
            objects[o.name] = o

    root = empty("NDOFRoot", location, (0, 0, rotation_z), scale)
    scene_coll = bpy.context.scene.collection
    for name, o in objects.items():
        if o.name not in scene_coll.objects:
            scene_coll.objects.link(o)
        o.hide_render = False  # the rotation rings are render-hidden in the source file
        o.hide_viewport = False
        if o.parent is None and o.type not in {"LIGHT", "CAMERA"}:
            o.parent = root
        if name != "NDOF" and o.type in {"MESH", "CURVE"}:
            no_shadow(o)
    return root, objects


def ndof_bottom():
    """Lowest Z of the mouse model in ndof.blend (to stand it on a floor)."""
    return -1.231


# ---------------------------------------------------------------- icon

def render_icon():
    scene = reset_scene()
    scene.render.film_transparent = True
    set_world_color(scene, (0.25, 0.25, 0.28, 1), 0.5)

    # The source file's own camera and lights frame the mouse and its graphics
    _, objs = load_ndof(extra_objects=("Camera", "Light", "Point", "Area"))
    cam = objs["Camera"]
    scene.camera = cam
    cam.data.lens *= 1.7  # square frame: tighten the 16:9 framing of the source camera

    # At 256 px the 20 % arrows wash out on a transparent background: make them more opaque
    for name in ("transparent red", "transparent green", "transparent blue"):
        mat = bpy.data.materials.get(name)
        if mat:
            mat.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.6

    path = os.path.join(OUT_DIR, "icon.png")
    render(scene, path, 1024, 1024)

    img = bpy.data.images.load(path)
    img.scale(256, 256)
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    print("SCALED", path, tuple(img.size))


# ---------------------------------------------------------------- featured image

def render_featured():
    scene = reset_scene()
    set_world_color(scene, (0.0, 0.0, 0.0, 1), 1.0)  # matches the unlit far floor: no horizon edge

    # Viewport-like floor: dark plane, fading grid, red X / green Y axis lines
    bpy.ops.mesh.primitive_plane_add(size=80, location=(0, 0, -0.005))
    assign(bpy.context.object, material("Floor", (0.012, 0.012, 0.013, 1), roughness=0.85))
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=81, y_subdivisions=81, size=80, location=(0, 0, 0))
    grid = assign(bpy.context.object, fading_grid_material("Grid", (0.13, 0.13, 0.135, 1), 7.0, 15.0))
    grid.modifiers.new("Wire", "WIREFRAME").thickness = 0.018
    no_shadow(grid)
    for direction, color in (((1, 0, 0), (0.6, 0.1, 0.13, 1)), ((0, 1, 0), (0.3, 0.55, 0.08, 1))):
        rot = Vector((0, 0, 1)).rotation_difference(Vector(direction)).to_euler()
        bpy.ops.mesh.primitive_cylinder_add(vertices=8, radius=0.02, depth=80, location=(0, 0, 0.005), rotation=rot)
        no_shadow(assign(bpy.context.object, fading_grid_material("Axis", color, 7.0, 15.0)))

    # The 3D mouse on the left with its move/rotate graphics, standing on the floor
    puck_scale = 0.4
    puck_loc = (-2, 0, -ndof_bottom() * puck_scale + 0.02)
    _, objs = load_ndof(puck_loc, puck_scale, math.radians(22))
    objs["Arrow Z2"].hide_render = True  # would point down through the floor

    # Suzanne on the right, selected, with a ghost trail showing the resulting motion
    def monkey(location, rotation, mat):
        bpy.ops.mesh.primitive_monkey_add(size=1.5, location=location, rotation=rotation)
        m = bpy.context.object
        m.modifiers.new("Subsurf", "SUBSURF").levels = 2
        smooth(assign(m, mat))
        return m

    trail = [
        ((-0.55, 0.75, 1.0), (math.radians(-12), 0, math.radians(-40)), 0.06),
        ((0.45, 0.7, 1.35), (math.radians(-8), 0, math.radians(-26)), 0.11),
        ((1.45, 0.65, 1.7), (math.radians(-4), 0, math.radians(-12)), 0.20),
    ]
    for i, (loc, rot, alpha) in enumerate(trail):
        no_shadow(monkey(loc, rot, material(f"Ghost{i}", (0.7, 0.7, 0.72, 1), roughness=0.45, alpha=alpha)))
    main_loc = (2.75, 0.6, 2.0)
    hero = monkey(main_loc, (0, 0, math.radians(4)), material("Suzanne", (0.72, 0.72, 0.74, 1), roughness=0.38))
    selected_outline(hero, 0.03)

    area_light((3, -6, 7), (1.5, 0.8, 1.8), 1300, 4)
    area_light((-6, 5, 4), (0, 0, 1.2), 900, 6, (0.75, 0.82, 1.0))
    area_light((6, 4, 3), (2.75, 0.6, 2), 500, 3, (1.0, 0.85, 0.7))
    area_light((-3, -4, 5), (-2.75, 1.4, 0.6), 90, 5)

    cam = camera((0.2, -11.5, 4.3), (0.0, 0.6, 1.75), lens=46)

    # Text in camera space (camera looks down its local -Z)
    d = 5.0
    half_w = d * 36 / (2 * cam.data.lens)
    half_h = half_w * 9 / 16
    left = -half_w * 0.88
    text(cam, "NDOF Object Transformer", 0.235, (left, half_h * 0.72, -d), (0.96, 0.96, 0.96, 1))
    text(cam, "Move and rotate objects in the 3D viewport with an NDOF device",
         0.093, (left, half_h * 0.52, -d), (0.62, 0.62, 0.64, 1))
    text(cam, "NDOF Transform", 0.06, (.8, -half_h * 0.88, -d), ORANGE, align="CENTER")
    text(cam, "CTRL-SHIFT F", 0.1, (.8, -half_h * 0.77, -d), ORANGE, align="CENTER")

    render(scene, os.path.join(OUT_DIR, "featured.png"), 1920, 1080)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    which = argv[0] if argv else "all"
    if which in ("icon", "all"):
        render_icon()
    if which in ("featured", "all"):
        render_featured()
