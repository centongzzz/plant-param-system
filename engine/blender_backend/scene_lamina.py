# -*- coding: utf-8 -*-
"""Blender 场景构建 + 渲染（瓣片类）。

**这是唯一依赖 Blender 的位置。**

调用（headless）：
    tools/blender/blender.sh -b --factory-startup -P engine/blender_backend/scene_lamina.py -- \
        --input /tmp/lamina.json --out /tmp/render.png --samples 256 --res 1024

输入 JSON：{mesh:{positions,faces,uvs,colors}, material:{...}, render:{...}}
"""
import argparse
import json
import math
import sys

import bpy
import bmesh
from mathutils import Vector
from pathlib import Path


# ============================================================
# 参数解析
# ============================================================

def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--res", type=int, default=1024)
    p.add_argument("--engine", default="CYCLES")
    p.add_argument("--save-blend", default=None)
    p.add_argument("--glb", default=None)
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.objects,
                  bpy.data.lights, bpy.data.cameras):
        for item in list(block):
            block.remove(item)


# ============================================================
# 网格
# ============================================================

def build_mesh(data):
    me = bpy.data.meshes.new("lamina")
    verts = [tuple(v) for v in data["positions"]]
    faces = [tuple(f) for f in data["faces"]]
    me.from_pydata(verts, [], faces)
    me.update()

    # 法线重算并朝外（否则面背对相机 → 整体发黑）
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()

    # UV
    uv = me.uv_layers.new(name="UVMap")
    uvs = data["uvs"]
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            uv.data[li].uv = (uvs[vi][0], uvs[vi][1])

    # 顶点色（CORNER 域 = 顶点绘制标准域，Cycles Attribute 节点可靠读取）
    colors = data["colors"]
    col = me.color_attributes.new(name="Col", type='FLOAT_COLOR', domain='CORNER')
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            c = colors[vi]
            col.data[li].color = (c[0], c[1], c[2], 1.0)   # 算法系数

    # 光滑着色
    for poly in me.polygons:
        poly.use_smooth = True

    # 确保该色属性是活动色 + 渲染色（Cycles 只读 render color）
    try:
        me.color_attributes.active_color_index = 0
        me.color_attributes.render_color_index = 0
    except Exception:
        pass

    # 厚度属性（供着色器/导出使用）
    th = data.get("thickness")
    if th:
        tattr = me.attributes.new(name="thickness", type='FLOAT', domain='POINT')
        for i, t in enumerate(th):
            tattr.data[i].value = float(t)

    # 双面材质索引：side 0=上(adaxial) 1=下(abaxial)
    side = data.get("side")
    if side:
        for poly in me.polygons:
            vi = me.loops[poly.loop_start].vertex_index
            poly.material_index = int(side[vi]) if vi < len(side) else 0

    obj = bpy.data.objects.new("lamina", me)
    bpy.context.collection.objects.link(obj)
    return obj


# ============================================================
# 材质（关键：SSS 透光）
# ============================================================

def build_material(mat_p, face="adaxial", tex=None):
    mat = bpy.data.materials.new("lamina_" + face)
    mat.use_nodes = True
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial"); out.location = (600, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled"); bsdf.location = (280, 0)

    def set_in(name, value):
        if name in bsdf.inputs:
            bsdf.inputs[name].default_value = value
            return True
        return False

    # --- 基色：优先贴图，其次顶点色，最后兜底色 ---
    tex = tex or {}
    used_tex = False
    if tex.get("albedo") and mat_p.get("use_texture_albedo", False):
        t1 = nodes.new("ShaderNodeTexImage"); t1.location = (-420, 260)
        t1.image = bpy.data.images.load(tex["albedo"], check_existing=True)
        links.new(t1.outputs["Color"], bsdf.inputs["Base Color"])
        used_tex = True
    if not used_tex:
        attr = nodes.new("ShaderNodeAttribute"); attr.location = (-200, 200)
        attr.attribute_name = "Col"
        attr.attribute_type = 'GEOMETRY'
        bc = mat_p.get("base_color_fallback")
        if bc:
            bsdf.inputs["Base Color"].default_value = (bc[0], bc[1], bc[2], 1.0)
        links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])

    # 粗糙度贴图
    if tex.get("roughness"):
        tr = nodes.new("ShaderNodeTexImage"); tr.location = (-420, -60)
        tr.image = bpy.data.images.load(tex["roughness"], check_existing=True)
        tr.image.colorspace_settings.name = 'Non-Color'
        links.new(tr.outputs["Color"], bsdf.inputs["Roughness"])

    # 法线贴图（微观细节，几何已有大形）
    if tex.get("normal") and mat_p.get("use_texture_normal", False):
        tn = nodes.new("ShaderNodeTexImage"); tn.location = (-620, 0)
        tn.image = bpy.data.images.load(tex["normal"], check_existing=True)
        tn.image.colorspace_settings.name = 'Non-Color'
        nm = nodes.new("ShaderNodeNormalMap"); nm.location = (-330, 0)
        nm.inputs["Strength"].default_value = mat_p.get(
        "normal_strength", _dv("blender.scene_lamina.normal_strength"))
        links.new(tn.outputs["Color"], nm.inputs["Color"])
        links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    # --- 次表面散射（花瓣的核心）---
    set_in("Subsurface Weight", mat_p.get("sss_strength", 0.0))   # 算法系数
    if "Subsurface Radius" in bsdf.inputs:
        r = mat_p.get("sss_radius", (1.0, 0.6, 0.8))   # 算法系数
        bsdf.inputs["Subsurface Radius"].default_value = r
    # 散射色：与基色同族（避免被白化）
    if "Subsurface Color" in bsdf.inputs:
        bsdf.inputs["Subsurface Color"].default_value = (1.0, 0.72, 0.90, 1.0)   # 算法系数
    set_in("Subsurface Scale", mat_p.get("sss_scale", 1.5))   # 算法系数
    # 散射色：花瓣内部偏亮偏白（薄处透光）
    tint = mat_p.get("sss_tint")
    if tint and "Subsurface Radius" not in bsdf.inputs:
        pass

    # --- 粗糙度 / 高光 ---
    set_in("Roughness", mat_p.get("roughness", 0.5))   # 算法系数
    set_in("IOR", mat_p.get("ior", 1.45))   # 算法系数
    set_in("Specular IOR Level", mat_p.get("specular", 0.35) * 0.6)   # 算法系数：压低高光   # 算法系数

    # --- 清漆（蜡质层）---
    set_in("Coat Weight", mat_p.get("clearcoat", 0.0))   # 算法系数
    set_in("Coat Roughness", mat_p.get("coat_roughness", 0.25))   # 算法系数

    # --- 绒面（velvety 质感）---
    set_in("Sheen Weight", mat_p.get("velvet_sheen", 0.0))   # 算法系数
    set_in("Sheen Roughness", mat_p.get("sheen_roughness", 0.4))   # 算法系数
    if "Sheen Tint" in bsdf.inputs:
        # 绒光色随花瓣色素（白色 sheen 会把表面刷白）
        st = mat_p.get("sheen_tint")
        if st:
            bsdf.inputs["Sheen Tint"].default_value = (st[0], st[1], st[2], 1.0)   # 算法系数

    # --- 薄壁透射（半透明花瓣）---
    transl = mat_p.get("translucency", 0.0)   # 算法系数
    if transl > 0 and "Transmission Weight" in bsdf.inputs:
        set_in("Transmission Weight", min(0.35, transl * 0.35))   # 算法系数

    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ============================================================
# 灯光（三点光 + 逆光，逆光对花瓣 SSS 至关重要）
# ============================================================

def add_area(name, loc, rot, size, energy, color):
    ld = bpy.data.lights.new(name, 'AREA')
    ld.energy = energy
    ld.size = size
    ld.color = color
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = rot
    bpy.context.collection.objects.link(ob)
    return ob


def build_lights(length_mm):
    s = length_mm / 30.0       # 算法系数：以 30mm 为基准的尺度归一
    # 网格在 XY 平面（Z 向上为法线方向），灯从 +Z 侧打
    # 主光：左上前，略暖（研究级柔光）
    add_area("Key", (-55 * s, 40 * s, 85 * s),
             (math.radians(28), 0, math.radians(-32)),
             75 * s, 620 * s * s, (1.0, 0.97, 0.93))   # 算法系数
    # 补光：右前，冷
    add_area("Fill", (70 * s, 30 * s, 55 * s),
             (math.radians(42), 0, math.radians(52)),
             85 * s, 240 * s * s, (0.90, 0.94, 1.0))   # 算法系数
    # 逆光：从背后穿射（花瓣 SSS 的关键）
    add_area("Rim", (5 * s, -20 * s, -70 * s),
             (math.radians(160), 0, math.radians(6)),
             60 * s, 780 * s * s, (1.0, 0.90, 0.96))   # 算法系数

    # 世界：柔和渐变环境光
    world = bpy.data.worlds.new("W")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.72, 0.74, 0.82, 1.0)   # 算法系数
    bg.inputs[1].default_value = 0.70   # 算法系数


# ============================================================
# 相机
# ============================================================

def build_camera(length_mm, view="front"):
    cd = bpy.data.cameras.new("Cam")
    cd.lens = 85
    ob = bpy.data.objects.new("Cam", cd)
    bpy.context.collection.objects.link(ob)
    bpy.context.scene.camera = ob

    cy = length_mm * 0.5   # 算法系数
    dist = length_mm * 3.05      # 算法系数：构图留 15% 边距
    # 网格在 XY 平面（X 横、Y 长），Z 为起伏 → 正面视图相机应沿 -Z 看
    if view == "front":
        ob.location = (0.0, cy, dist)   # 算法系数
        ob.rotation_euler = (0.0, 0.0, 0.0)   # 算法系数
    elif view == "tilt":
        ob.location = (-dist * 0.30, cy - dist * 0.22, dist * 0.92)   # 算法系数
        ob.rotation_euler = (math.radians(17), 0.0, math.radians(-17))   # 算法系数
    elif view == "side":
        ob.location = (dist * 0.88, cy, dist * 0.18)   # 算法系数
        ob.rotation_euler = (math.radians(80), 0.0, math.radians(78))   # 算法系数
    elif view == "back":
        ob.location = (0.0, cy, -dist)   # 算法系数
        ob.rotation_euler = (math.radians(180), 0.0, 0.0)   # 算法系数
    return ob


# ============================================================
# 渲染
# ============================================================

def setup_render(args, res):
    sc = bpy.context.scene
    sc.render.engine = args.engine
    sc.render.resolution_x = res
    sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = 'PNG'
    sc.render.image_settings.color_mode = 'RGBA'

    if args.engine == 'CYCLES':
        prefs = bpy.context.preferences.addons.get("cycles")
        if prefs:
            cp = prefs.preferences
            try:
                cp.compute_device_type = 'METAL'
                cp.get_devices()
                for d in cp.devices:
                    d.use = (d.type != 'CPU')
            except Exception:
                pass
        sc.cycles.samples = args.samples
        sc.cycles.use_denoising = True
        sc.cycles.device = 'GPU'
        sc.cycles.max_bounces = 8
        sc.cycles.transmission_bounces = 8
        sc.cycles.caustics_reflective = False
        sc.cycles.caustics_refractive = False
    # 色调映射：Standard 保留原始色彩（AgX/Filmic 会明显去饱和，不利与照片对齐）
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'None'
    sc.view_settings.exposure = 0.55   # 算法系数


# ---- 数据层缺省值 ----
_DEF_PATH = Path(__file__).resolve().parent.parent.parent / "schemas" / "_param_defaults.json"
try:
    with open(_DEF_PATH, encoding="utf-8") as _f:
        _DEF = json.load(_f)
except Exception:
    _DEF = {}


def _dv(key, fallback=None):
    return _DEF.get(key, fallback)


def main():
    args = parse_args()
    with open(args.input, encoding="utf-8") as f:
        data = json.load(f)

    clear_scene()
    obj = build_mesh(data["mesh"])
    tex = data.get("textures") or {}
    obj.data.materials.append(build_material(data.get("material", {}), "adaxial", tex))
    obj.data.materials.append(build_material(data.get("material", {}), "abaxial", tex))
    for m in obj.data.materials:
        m.use_backface_culling = False

    length_mm = data.get("length_mm", 30.0)   # 算法系数
    build_lights(length_mm)
    build_camera(length_mm, data.get("view", "front"))
    setup_render(args, args.res)

    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)

    bpy.context.scene.render.filepath = args.out
    bpy.ops.render.render(write_still=True)
    print("RENDER_OK %s" % args.out)

    if args.glb:
        export_glb(args.glb)


def export_glb(path):
    """导出 GLB：简化材质为纯 Principled（docs/blender-playbook.md §4.3）。"""
    # 简化：把双面材质合并为一个中性 Principled，顶点色驱动 Base Color
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue
        for slot in obj.material_slots:
            m = slot.material
            if not m or not m.use_nodes:
                continue
            nt = m.node_tree
            bsdf = None
            for n in nt.nodes:
                if n.type == 'BSDF_PRINCIPLED':
                    bsdf = n
                    break
            if bsdf is None:
                continue
            vc = None
            for n in nt.nodes:
                if n.type == 'VERTEX_COLOR':
                    vc = n
                    break
            if vc is not None:
                nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
            # glTF 不认自发光/SSS 组合，保持纯 Principled
            if "Subsurface Weight" in bsdf.inputs:
                bsdf.inputs["Subsurface Weight"].default_value = 0.0
    # glTF 单位米 + Y-up + 基部在原点、先端朝 +Y
    # 网格在 Blender 里沿 +Y 展开、Z 为起伏；绕 X 转 +90° 使长度轴变成 Blender Z，
    # 经 export_yup 后即为 glTF 的 +Y（符合 H-2/H-3 基部下、先端上）。
    for obj in bpy.data.objects:
        if obj.type == 'MESH':
            obj.scale = (0.001, 0.001, 0.001)   # 数学常数：mm → m 单位换算
            obj.rotation_euler = (math.radians(_dv("blender.scene_lamina.zup_deg")), 0.0, 0.0)   # 结构常数：+Y→+Z
            obj.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format='GLB',
        use_selection=False,
        export_apply=True,
        export_yup=True,
        export_materials='EXPORT',
        export_vertex_color='MATERIAL',
        export_cameras=False,
        export_lights=False,
    )
    print("GLB_OK %s" % path)


if __name__ == "__main__":
    main()
