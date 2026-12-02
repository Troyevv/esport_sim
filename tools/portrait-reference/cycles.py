# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless Cycles scene. Blender 4.3; FLAME metres, Y up -> Blender Z up."""

import sys, json, math, time
from pathlib import Path
import bpy
import numpy as np
from mathutils import Vector

root = Path(__file__).resolve().parent
work, dest, variants, width, samples = sys.argv[sys.argv.index("--") + 1 :]
work = Path(work)
dst = Path(dest)
dst.mkdir(exist_ok=True, parents=True)
info = json.loads((work / "meta.json").read_text())
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = int(samples)
scene.cycles.seed = 18
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = False
scene.cycles.max_bounces = 4
scene.cycles.transparent_max_bounces = 12
scene.render.resolution_x = int(width)
scene.render.resolution_y = int(width) * 5 // 4
scene.render.resolution_percentage = 100
if info.get("reuse_upper"):
    scene.render.use_border = True
    scene.render.border_max_y = 0.55
    scene.render.use_crop_to_border = False
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.world = bpy.data.worlds.new("Ambient fill")
scene.world.use_nodes = True
world = scene.world.node_tree.nodes.get("Background")
world.inputs[0].default_value = (0.53, 0.65, 0.73, 1)


def obj(name, data):
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    return ob


def aim(ob, point):
    ob.rotation_euler = (
        (Vector(point) - ob.location).to_track_quat("-Z", "Y").to_euler()
    )


camera = obj("Portrait · 85 mm", bpy.data.cameras.new("Portrait"))
camera.location = (
    info.get("camera_x", 0.018 + 0.135 * math.sin(int(info["head"][:4], 16))),
    -0.95,
    -0.016,
)
aim(camera, (0, 0.034, -0.048))
camera.data.type = "ORTHO"
camera.data.ortho_scale = 0.448
scene.camera = camera


def area(name, at, color):
    data = bpy.data.lights.new(name, "AREA")
    light = obj(name, data)
    light.location = at
    aim(light, (0, 0, -0.02))
    data.color = color
    return data


lights = [
    area("Key", (-0.42, -0.52, 0.50), (1, 0.88, 0.74)),
    area("Fill", (0.41, -0.44, 0.13), (0.69, 0.83, 1)),
    area("Edge", (0.21, 0.29, 0.36), (1, 0.80, 0.66)),
    area("Eye light", (-0.09, -0.42, 0.14), (1, 0.98, 0.95)),
]


def srgb(v):
    v = np.asarray(v) / 255.0
    return (*np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4), 1.0)


def geometry(name, p, f):
    m = bpy.data.meshes.new(name)
    xyz = np.column_stack((p[:, 0], -p[:, 2], p[:, 1]))
    m.from_pydata(xyz.tolist(), [], f.tolist())
    m.update()
    m.polygons.foreach_set("use_smooth", np.ones(len(f), dtype=bool))
    return obj(name, m)


def uvmap(mesh, tri, uv):
    layer = mesh.uv_layers.new(name="Studio UV")
    layer.data.foreach_set(
        "uv", np.ascontiguousarray(uv[tri.ravel()], dtype="f").ravel()
    )


def attribute(mesh, name, values):
    a = mesh.color_attributes.new(name=name, type="FLOAT_COLOR", domain="POINT")
    colors = np.column_stack((values, values, values, np.ones(len(values))))
    a.data.foreach_set("color", np.ascontiguousarray(colors, dtype="f").ravel())


g = np.load(work / "scene.npz")
p, f, m, r = (g[k] for k in ("v", "f", "mat", "rest"))
body = geometry("FLAME and wardrobe", p, f)
uv = np.column_stack(((r[:, 0] + 0.096) / 0.192, 1 - (0.138 - r[:, 1]) / 0.256))
for mat in [1, 2, 3, 4, 7, 8]:
    i = np.unique(f[m == mat])
    if mat >= 3:
        uv[i] = np.column_stack((p[i, 0] / 0.60 + 0.5, 1 + (p[i, 1] + 0.062) / 0.45))
    else:
        uv[i] = np.column_stack(
            (
                (r[i, 0] - np.sign(r[i, 0]) * 0.0316) / 0.033 + 0.5,
                (r[i, 1] - 0.022) / 0.033 + 0.5,
            )
        )
uvmap(body.data, f, uv)
attribute(body.data, "paint_planes", g["planes"])
attribute(body.data, "frontal", np.clip((r[:, 2] + 0.028) / 0.05, 0, 1))
attribute(body.data, "Scalp roots", g["scalp"])
attribute(body.data, "Whisker roots", g["beard"])
hair = None
if info["mesh_groom"]:
    gr = np.load(work / "hair.npz")
    hair = geometry("Authored hair cards", gr["v"], gr["f"])
    guv = gr["uv"].copy()
    guv[:, 1] = 1 - guv[:, 1]
    uvmap(hair.data, gr["f"], guv)
    if info["hair_coverage"]:
        # A second UV scalar avoids the reserved Cycles volume attribute 'density'.
        field = hair.data.uv_layers.new(name="Scalp coverage")
        weight = gr["density"][gr["f"].ravel()]
        field.data.foreach_set(
            "uv",
            np.ascontiguousarray(np.column_stack((weight, weight)), dtype="f").ravel(),
        )
        hair.data.uv_layers["Studio UV"].active_render = True
    else:
        attribute(hair.data, "density", gr["density"])


def val(shader, key, value):
    shader.inputs[key].default_value = value


class Graph:
    def __init__(self, name):
        self.mat = bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.t = self.mat.node_tree
        self.t.nodes.clear()
        self.out = self.node("ShaderNodeOutputMaterial")
        self.bs = self.node("ShaderNodeBsdfPrincipled")
        self.link(self.bs.outputs[0], self.out.inputs[0])

    def node(self, t):
        return self.t.nodes.new(t)

    def link(self, a, b):
        self.t.links.new(a, b)

    def feed(self, v, i):
        if isinstance(v, bpy.types.NodeSocket):
            self.link(v, i)
        else:
            i.default_value = v

    def mix(self, fac, a, b, kind="MIX"):
        n = self.node("ShaderNodeMixRGB")
        n.blend_type = kind
        for v, i in zip((fac, a, b), n.inputs):
            self.feed(v, i)
        return n.outputs[0]

    def tex(self, path):
        n = self.node("ShaderNodeTexImage")
        n.image = bpy.data.images.load(str(path), check_existing=True)
        n.extension = "EXTEND"
        return n.outputs

    def attr(self, name):
        n = self.node("ShaderNodeVertexColor")
        n.layer_name = name
        return n.outputs["Color"]

    def ramp(self, s, stops):
        n = self.node("ShaderNodeValToRGB")
        rr = n.color_ramp
        for j, (x, c) in enumerate(stops):
            e = rr.elements[j] if j < 2 else rr.elements.new(x)
            e.position = x
            e.color = c
        self.link(s, n.inputs[0])
        return n.outputs[0]

    def normal_factor(self, fac):
        n = self.node("ShaderNodeNewGeometry")
        normal = n.outputs["Normal"]
        if fac:

            def scale(vec, w):
                v = self.node("ShaderNodeVectorMath")
                v.operation = "SCALE"
                self.link(vec, v.inputs[0])
                val(v, "Scale", w)
                return v.outputs[0]

            a = self.node("ShaderNodeVectorMath")
            a.operation = "ADD"
            self.link(scale(normal, 1 - fac), a.inputs[0])
            self.link(scale(n.outputs["True Normal"], fac), a.inputs[1])
            normal = a.outputs[0]
        dot = self.node("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        self.link(normal, dot.inputs[0])
        val(dot, 1, (-0.56, -0.63, 0.53))
        rem = self.node("ShaderNodeMapRange")
        val(rem, "From Min", -0.65)
        val(rem, "From Max", 1.0)
        self.link(dot.outputs["Value"], rem.inputs[0])
        return rem.outputs[0]

    def surface(self, color, style, fac, ink=False):
        if style == "planes":
            factor = self.normal_factor(fac)
            steps = [
                (0.0, (0.33, 0.32, 0.40, 1)),
                (0.34, (0.47, 0.43, 0.49, 1)),
                (0.37, (0.58, 0.49, 0.49, 1)),
                (0.51, (0.63, 0.51, 0.48, 1)),
                (0.54, (0.82, 0.68, 0.60, 1)),
                (0.69, (0.84, 0.74, 0.68, 1)),
                (0.72, (1, 0.94, 0.84, 1)),
                (0.95, (1, 1, 0.96, 1)),
            ]
            color = self.mix(0.36, color, self.ramp(factor, steps), "MULTIPLY")
        elif style == "ink":
            warmth = self.ramp(
                self.normal_factor(0),
                [
                    (0, (0.26, 0.45, 0.60, 1)),
                    (0.52, (0.62, 0.69, 0.67, 1)),
                    (0.68, (0.94, 0.82, 0.64, 1)),
                    (1, (1, 0.98, 0.81, 1)),
                ],
            )
            color = self.mix(1, color, warmth, "MULTIPLY")
            if ink:
                n = self.node("ShaderNodeLayerWeight")
                line = self.ramp(
                    n.outputs["Facing"],
                    [
                        (0, (1, 1, 1, 1)),
                        (0.68, (0.98, 0.98, 0.98, 1)),
                        (0.91, (0.53, 0.56, 0.59, 1)),
                        (1, (0.38, 0.43, 0.47, 1)),
                    ],
                )
                color = self.mix(0.85, color, line, "MULTIPLY")
        self.feed(color, self.bs.inputs["Base Color"])
        if style == "planes":
            paint = self.node("ShaderNodeEmission")
            # Direct pigment under a chosen key: large tonal families group
            # the small triangles, especially at the cheek and supraorbital arch.
            stops = [
                (0.02, (0.20, 0.23, 0.32, 1)),
                (0.36, (0.28, 0.26, 0.33, 1)),
                (0.375, (0.49, 0.36, 0.38, 1)),
                (0.52, (0.56, 0.39, 0.38, 1)),
                (0.535, (0.79, 0.57, 0.48, 1)),
                (0.70, (0.85, 0.63, 0.51, 1)),
                (0.715, (1, 0.83, 0.66, 1)),
                (0.84, (1, 0.86, 0.72, 1)),
                (0.851, (1, 0.98, 0.91, 1)),
            ]
            incidence = self.normal_factor(0.08 if fac else 0.015)
            if fac:
                incidence = self.mix(0.39, incidence, self.attr("paint_planes"))
            pigment = self.mix(1, color, self.ramp(incidence, stops), "MULTIPLY")
            self.feed(pigment, paint.inputs[0])
            val(paint, 1, 1.35)
            mix = self.node("ShaderNodeMixShader")
            val(mix, 0, 0.21)
            self.link(self.bs.outputs[0], mix.inputs[1])
            self.link(paint.outputs[0], mix.inputs[2])
            self.link(mix.outputs[0], self.out.inputs[0])
        if style == "ink":
            toon = self.node("ShaderNodeBsdfToon")
            self.feed(color, toon.inputs["Color"])
            val(toon, "Size", 0.55)
            val(toon, "Smooth", 0.16)
            mix = self.node("ShaderNodeMixShader")
            val(mix, 0, 0.55)
            self.link(self.bs.outputs[0], mix.inputs[1])
            self.link(toon.outputs[0], mix.inputs[2])
            self.link(mix.outputs[0], self.out.inputs[0])

    def bump(self, scale, strength, distance):
        noise = self.node("ShaderNodeTexNoise")
        val(noise, "Scale", scale)
        val(noise, "Detail", 2.0)
        b = self.node("ShaderNodeBump")
        val(b, "Strength", strength)
        val(b, "Distance", distance)
        self.link(noise.outputs[0], b.inputs["Height"])
        self.link(b.outputs[0], self.bs.inputs["Normal"])


def material(idx, style):
    name = [
        "skin",
        "left eye",
        "right eye",
        "technical knit",
        "ribbed collar",
        "curls",
        "curl tips",
        "underlay",
        "piping",
        "mouth",
        "frames",
        "lashes",
        "waterline",
        "brows",
        "strand umber",
        "strand shade",
        "strand gold",
        "strand light",
        "groom",
        "beard shadow",
        "beard mids",
        "beard silver",
    ][idx]
    h = Graph(name + " " + style)
    bs = h.bs
    colors = {
        4: np.array(info["club"][0]) * 0.74,
        5: np.array(info["hair"]) * 0.95,
        6: np.array(info["hair"]) * 1.1,
        7: info["club"][1],
        8: info["club"][1],
        9: (44, 24, 27),
        10: (68, 66, 61),
        11: np.array(info["brow"]) * 0.58,
        12: np.array(info["skin"]) * [0.84, 0.62, 0.61],
        13: np.array(info["brow"]) * 0.78,
    }
    val(bs, "Roughness", 0.63)
    val(bs, "Specular IOR Level", 0.21)
    if idx == 0:
        color = h.mix(
            h.attr("frontal"), srgb(info["skin"]), h.tex(work / "skin.png")[0]
        )
        lip = h.tex(work / "lips.png")[0]
        roots = h.mix(info["scalp_tint"], color, srgb(np.array(info["hair"]) * 0.74))
        color = h.mix(h.attr("Scalp roots"), color, roots)
        whiskers = h.mix(
            info["beard_tint"], color, srgb(np.array(info["beard_rgb"]) * 0.68)
        )
        color = h.mix(h.attr("Whisker roots"), color, h.mix(lip, whiskers, color))
        roughtex = h.tex(work / "roughness.png")
        roughtex[0].node.image.colorspace_settings.name = "Non-Color"
        rough = roughtex[0]
        h.link(rough, bs.inputs["Roughness"])
        val(bs, "Subsurface Weight", 0.10 if style == "softbox" else 0.008)
        val(bs, "Subsurface Scale", 0.0028)
        h.bump(265, 0.16, 0.00023)
        fine = bs.inputs["Normal"].links[0].from_socket
        relief = h.node("ShaderNodeBump")
        val(relief, "Strength", 0.48)
        val(relief, "Distance", 0.00035)
        h.link(h.tex(work / "relief.png")[0], relief.inputs["Height"])
        h.link(fine, relief.inputs["Normal"])
        h.link(relief.outputs[0], bs.inputs["Normal"])
        h.surface(color, style, 0.06, True)
    elif idx in (1, 2):
        h.link(h.tex(work / "eyes.png")[0], bs.inputs["Base Color"])
        val(bs, "Roughness", 0.21)
        val(bs, "Specular IOR Level", 0.27)
        val(bs, "Coat Weight", 0.13)
        val(bs, "Coat Roughness", 0.16)
    elif idx in (3, 4, 8):
        color = h.tex(work / "cloth.png")[0] if idx == 3 else srgb(colors[idx])
        h.surface(color, style, 0, True)
        val(bs, "Sheen Weight", 0.14)
        val(bs, "Roughness", 0.77)
        h.bump(340, 0.21, 0.00038)
        if idx == 3:
            fine = bs.inputs["Normal"].links[0].from_socket
            fold = h.node("ShaderNodeBump")
            val(fold, "Strength", 0.80)
            val(fold, "Distance", 0.0032)
            h.link(h.tex(work / "drape.png")[0], fold.inputs["Height"])
            h.link(fine, fold.inputs["Normal"])
            h.link(fold.outputs[0], bs.inputs["Normal"])
    elif 14 <= idx < 18:
        strength = 0.63 if np.mean(info["hair"]) > 90 else 0.9
        tone = 1 + strength * ([0.56, 0.70, 0.87, 1.02][idx - 14] - 1)
        h.feed(
            srgb(np.array(info["hair"]) * tone + (2 if idx > 15 else 0)),
            bs.inputs["Base Color"],
        )
        val(bs, "Roughness", 0.58)
        val(bs, "Specular IOR Level", 0.09)
    elif idx in (19, 20, 21):
        tint = np.array(info["beard_rgb"])
        colors = (tint * 0.73, tint * 1.03, tint * 0.74 + np.array([49, 45, 40]))
        h.feed(srgb(colors[idx - 19]), bs.inputs["Base Color"])
        val(bs, "Roughness", 0.74)
        val(bs, "Specular IOR Level", 0.13)
    elif idx == 18:
        tex = h.tex(work / "groom.png")
        lum = h.node("ShaderNodeRGBToBW")
        h.link(tex["Color"], lum.inputs[0])
        tint = np.asarray(info["hair"])
        color = h.ramp(
            lum.outputs[0],
            [
                (0, srgb(tint * 0.34)),
                (0.43, srgb(tint * 0.71 + 2)),
                (0.78, srgb(tint * 1.08 + 6)),
                (1, srgb(tint * 1.13 + 13)),
            ],
        )
        h.feed(color, bs.inputs["Base Color"])
        val(bs, "Roughness", 0.72)
        val(bs, "Specular IOR Level", 0.075)
        val(bs, "Anisotropic", 0.31)
        val(bs, "Sheen Weight", 0.045)
        relief = h.node("ShaderNodeBump")
        val(relief, "Strength", 0.18)
        val(relief, "Distance", 0.00048)
        h.link(lum.outputs[0], relief.inputs["Height"])
        h.link(relief.outputs[0], bs.inputs["Normal"])
        mul = h.node("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        h.link(tex["Alpha"], mul.inputs[0])
        h.link(h.attr("density"), mul.inputs[1])
        if info["hair_coverage"]:
            uvnode = h.node("ShaderNodeUVMap")
            uvnode.uv_map = "Scalp coverage"
            split = h.node("ShaderNodeSeparateXYZ")
            h.link(uvnode.outputs[0], split.inputs[0])
            h.link(split.outputs[0], mul.inputs[1])
            h.link(mul.outputs[0], bs.inputs["Alpha"])
        else:
            h.link(tex["Alpha"], bs.inputs["Alpha"])
    else:
        h.feed(srgb(colors[idx]), bs.inputs["Base Color"])
        if idx in (5, 6):
            val(bs, "Roughness", 0.44)
            val(bs, "Sheen Weight", 0.085)
        if idx == 10:
            val(bs, "Metallic", 0.55)
    return h.mat


# A linear, antialiased garment coordinate pass shares the beauty camera,
# visibility and hair transparency. No separate fitting or head render on transfer.
layer = scene.view_layers[0]
wardrobe = layer.aovs.add()
wardrobe.name = "GarmentUV"
scene.use_nodes = True
nodes = scene.node_tree.nodes
nodes.clear()
passes = nodes.new("CompositorNodeRLayers")
output = nodes.new("CompositorNodeComposite")
scene.node_tree.links.new(passes.outputs["Image"], output.inputs["Image"])
uv_file = nodes.new("CompositorNodeOutputFile")
uv_file.base_path = str(dst)
uv_file.file_slots[0].path = "fabric-"
uv_file.format.file_format = "OPEN_EXR"
uv_file.format.color_mode = "RGB"
uv_file.format.color_depth = "16"
scene.node_tree.links.new(passes.outputs["GarmentUV"], uv_file.inputs[0])

for style in variants.split(","):
    start = time.monotonic()
    body.data.materials.clear()
    for idx in range(22):
        body.data.materials.append(material(14 if idx == 18 else idx, style))
    body.data.polygons.foreach_set("material_index", m)
    for idx in (3, 4, 7, 8):
        tree = body.data.materials[idx].node_tree
        coords = tree.nodes.new("ShaderNodeTexCoord")
        vector = tree.nodes.new("ShaderNodeVectorMath")
        vector.operation = "ADD"
        vector.inputs[1].default_value = (0, 0, 1)
        tree.links.new(coords.outputs["UV"], vector.inputs[0])
        target = tree.nodes.new("ShaderNodeOutputAOV")
        target.aov_name = "GarmentUV"
        tree.links.new(vector.outputs[0], target.inputs["Color"])
    if hair:
        hair.data.materials.clear()
        hair.data.materials.append(material(18, style))
    config = {
        "planes": ([10.5, 3.4, 3.6, 0.33], [0.42, 0.61, 0.35, 0.055], 0.30),
        "softbox": ([12, 2.4, 6, 0.26], [0.42, 0.67, 0.31, 0.044], 0.16),
        "ink": ([8, 2.8, 4.7, 0.20], [0.35, 0.65, 0.25, 0.05], 0.28),
    }
    powers, sizes, ambient = config[style]
    for src, power, size in zip(lights, powers, sizes):
        src.energy = power
        src.shape = "DISK"
        src.size = size
    world.inputs[1].default_value = ambient
    scene.view_settings.view_transform = (
        "AgX" if style in ("planes", "softbox") else "Standard"
    )
    scene.view_settings.look = (
        "AgX - Medium High Contrast" if style == "softbox" else "None"
    )
    scene.render.filepath = str(dst / (style + ".png"))
    bpy.ops.render.render(write_still=True)
    print("STUDIO-TIMING", style, round(time.monotonic() - start, 3), flush=True)

atlas = bpy.data.images.load(str(dst / "fabric-0001.exr"))
pixels = np.empty(len(atlas.pixels), dtype=np.float32)
atlas.pixels.foreach_get(pixels)
rgb = pixels.reshape(atlas.size[1], atlas.size[0], 4)[::-1, :, :3]
np.save(dst / "uv.npy", np.uint16(65535 * rgb.clip(0, 1)))
