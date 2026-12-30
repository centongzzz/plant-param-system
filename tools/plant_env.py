# -*- coding: utf-8 -*-
"""整株预览环境装配（Blender 侧）—— 一条命令看到带材质/灯光/相机的模型。

**解决的问题**：PLY 只带顶点色、不带材质；直接拖进 Blender 是**白模**，
每次都要手搭 `Color Attribute → Principled Base Color`、三点灯、取景相机。

本脚本把这一整套固定下来，作为**唯一入口**：

    # ① 无界面渲染（出图）
    tools/blender/blender.sh -b --factory-startup -P tools/plant_env.py -- \
        --file exports/lavender.ply --render /tmp/out.png

    # ② 开 GUI 直接看（推荐）
    tools/plant_view.sh imports/lavender          # 或 plant_view.sh exports/xxx.ply

装配内容
--------
* **材质**：Color Attribute → Principled Base Color，并按叶片/花冠做合理参数
  （roughness / sheen / subsurface；Blender 5.x 的 socket 名用别名表兜底）
* **灯光**：三点 SUN（key / fill / rim）+ 世界环境光
* **相机**：按包围盒自动取景，支持 side / front / top / hero 视角
* **朝向**：PLY 长轴沿 +Y → 绕 X 轴 +90° 立起来（+Y→+Z），这是之前渲染上下颠倒的根因
* **确定性**：无随机；同输入同输出

CLI
---
--file PATH        模型（.ply 或 .glb/.gltf）
--render PATH      渲染到文件（不给则不起渲染，可用于 GUI 查看）
--view NAME        side(默认) / front / top / hero
--res WxH          分辨率，默认 1200x1500
--engine NAME      EEVEE(默认) / CYCLES
--samples N        Cycles 采样数，默认 96
--roughness F      基础粗糙度，默认 0.55
--sheen F          sheen 权重（蜡质叶面），默认 0.25
--subsurface F     次表面权重（薄叶透光），默认 0.05
--exposure F       曝光，默认 1.15
--save-blend PATH  把装配好的场景存成 .blend（可再打开复用）
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import contextlib
import bpy
import numpy as np
from mathutils import Vector

# ---------------------------------------------------------------- 工具

_PRINCIPLED_ALIASES = {
    "base_color": ("Base Color",),
    "roughness": ("Roughness",),
    "metallic": ("Metallic",),
    "ior": ("IOR",),
    "sheen": ("Sheen Weight", "Sheen"),
    "sheen_rough": ("Sheen Roughness",),
    "subsurface": ("Subsurface Weight", "Subsurface"),
    "specular": ("Specular IOR Level", "Specular"),
    "alpha": ("Alpha",),
}


def _set_input(node, key, value):
    """按别名表设置 Principled 输入（Blender 5.x 改过 socket 名）。"""
    for name in _PRINCIPLED_ALIASES.get(key, (key,)):
        if name in node.inputs:
            try:
                node.inputs[name].default_value = value
                return True
            except Exception:
                pass
    return False


# 默认值只写数据层（AGENTS §0-3）：树干材质的数值从 schemas/_param_defaults.json 读，
# 代码里不留魔法数字。
_DEF_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "schemas", "_param_defaults.json")
try:
    with open(_DEF_PATH, encoding="utf-8") as _f:
        _DEFAULTS = json.load(_f)
except Exception:
    _DEFAULTS = {}


def _dv(key, fallback=None):
    return _DEFAULTS.get(key, fallback)


def _wipe_objects():
    """手动清空场景（不用 read_factory_settings —— 它在 GUI 模式会重建上下文）。"""
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in list(bpy.data.collections):
        bpy.data.collections.remove(coll)


def _ctx_override():
    """operator 需要的**窗口上下文**覆盖（GUI 模式必需）。

    GUI 模式下 `bpy.ops.wm.ply_import` 的 poll() 要求 context 里有 window，
    而 `-P` 启动脚本运行时拿不到 ⇒ "context is incorrect"。
    headless 模式没有窗口 ⇒ 用空上下文（正常调用即可）。
    """
    try:
        wm = bpy.context.window_manager
        wins = list(wm.windows) if wm else []
    except Exception:
        wins = []
    if not wins:
        return contextlib.nullcontext()
    win = wins[0]
    kw = {"window": win}
    try:
        area = next((a for a in win.screen.areas
                     if a.type in ("VIEW_3D", "OUTLINER", "PROPERTIES")), None)
        if area is not None:
            kw["area"] = area
            reg = next((r for r in area.regions if r.type == "WINDOW"), None)
            if reg is not None:
                kw["region"] = reg
    except Exception:
        pass
    try:
        return bpy.context.temp_override(**kw)
    except Exception:
        return contextlib.nullcontext()


def _clear_scene():
    # ⚠ GUI 模式**不要**用 read_factory_settings：它会重建窗口上下文，
    #   之后 operator 一律 "context is incorrect" ⇒ 改为手动清场。
    if not bpy.app.background:
        _wipe_objects()
        return
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    except Exception as e:
        print("[plant_env] read_factory_settings 失败，改用手动清场:", e)
        _wipe_objects()


def _import_model(path: str):
    """导入 .ply / .glb / .gltf / .obj，返回 mesh 对象。"""
    low = path.lower()
    if low.endswith(".ply"):
        # ⚠ GUI 模式与 headless 的行为不同：GUI 里 `read_factory_settings`
        #   会重建窗口上下文，随后 operator 可能直接失败。
        #   ⇒ 失败后回退到「手动清场」再导一次，并且**把真实异常带出来**
        #     （原先 except: continue 把原因全吞了，只剩一句"导入失败"）。
        errs = []
        for op in ("wm.ply_import", "import_mesh.ply"):
            try:
                mod, fn = op.split(".")
                with _ctx_override():
                    r = getattr(getattr(bpy.ops, mod), fn)(filepath=path)
                if any(o.type == "MESH" for o in bpy.context.selected_objects):
                    break
                errs.append("%s 返回 %s（未产生网格）" % (op, r))
            except Exception as e:
                errs.append("%s → %s: %s" % (op, type(e).__name__, e))
        else:
            # 回退：手动清空场景再导（绕开被重建的上下文）
            _wipe_objects()
            for op in ("wm.ply_import", "import_mesh.ply"):
                try:
                    mod, fn = op.split(".")
                    with _ctx_override():
                        getattr(getattr(bpy.ops, mod), fn)(filepath=path)
                    if any(o.type == "MESH" for o in bpy.context.selected_objects):
                        errs.append("回退方案 %s 成功" % op)
                        break
                except Exception as e:
                    errs.append("回退 %s → %s: %s" % (op, type(e).__name__, e))
            else:
                raise RuntimeError("PLY 导入失败：%s\n  %s" % (path, "\n  ".join(errs)))
    elif low.endswith((".glb", ".gltf")):
        bpy.ops.import_scene.gltf(filepath=path)
    elif low.endswith(".obj"):
        bpy.ops.wm.obj_import(filepath=path)
    else:
        raise RuntimeError("不支持的格式：%s" % path)
    meshes = [o for o in bpy.context.selected_objects if o.type == "MESH"]
    if not meshes:
        meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("没导入到网格：%s" % path)
    return meshes[0]


def _vertex_color_name(me):
    """找顶点色属性名（Blender 4.x 用 color_attributes）。"""
    try:
        if len(me.color_attributes):
            return me.color_attributes[0].name
    except Exception:
        pass
    return "Col"


def _make_material(me, name, roughness, sheen, subsurface):
    """Color Attribute → Principled。这是「白模」问题的正面解法。"""
    vc_name = _vertex_color_name(me)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = vc_name
    nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    _set_input(bsdf, "roughness", float(roughness))
    _set_input(bsdf, "sheen", float(sheen))
    _set_input(bsdf, "sheen_rough", 0.35)
    _set_input(bsdf, "subsurface", float(subsurface))
    # 薄叶透光：次表面半径偏红（叶绿素透射）
    for nm in ("Subsurface Radius",):
        if nm in bsdf.inputs:
            try:
                bsdf.inputs[nm].default_value = (0.35, 0.55, 0.20)
            except Exception:
                pass
    _set_input(bsdf, "specular", 0.22)   # 避免塑料感（花瓣不应有强镜面）
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    me.materials.append(mat)
    return mat


def _make_bark_material(me, name, append=True, tex_path=None,
                        repeat_u=1.0, repeat_v=1.0):
    """树干/枝条专用材质：Base Color 取固定树皮色，不接顶点色。

    为什么单独一套：树干是**木栓层**，反射行为与叶（蜡质高 sheen）和花瓣
    （薄透光）完全不同。三者共用一套材质时，树干会带上叶片那套 sheen 与
    次表面，读起来像塑料。
    顶点色仍保留在网格上（导出与其它管线要用），这里只决定 Blender 里的着色。

    数值全部来自 schemas/_param_defaults.json 的 `blender.bark.*`。
    `tex_path`：可选树皮 albedo 贴图（四方连续）；给出时 Image Texture 连
    Base Color，纯色作为贴图缺失时的兜底。
    `repeat_u/repeat_v`：贴图在周向/轴向的重复倍率，由 Blender Mapping 节点
    的 Scale 控制；默认 1.0（不缩放），可在 Blender 材质面板直接拖动调节，
    引擎顶点 UV 本身不做重复烘入。
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    base = _dv("blender.bark.base_color", [0.153, 0.081, 0.067])
    _set_input(bsdf, "base_color", (float(base[0]), float(base[1]), float(base[2]), 1.0))
    _set_input(bsdf, "metallic", float(_dv("blender.bark.metallic", 1.0)))
    _set_input(bsdf, "roughness", float(_dv("blender.bark.roughness", 0.882)))
    if tex_path and os.path.exists(tex_path):
        try:
            img = bpy.data.images.load(tex_path, check_existing=False)
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.interpolation = "Linear"
            tex.extension = 'REPEAT'
            # 重复倍率在 Blender 侧控制：UV 坐标经 Mapping 缩放后再采样贴图
            coord = nt.nodes.new("ShaderNodeTexCoord")
            mapping = nt.nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (
                float(repeat_u), float(repeat_v), 1.0)
            nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
            nt.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        except Exception as exc:      # noqa: BLE001
            print("[plant_env] 树皮贴图加载失败，回落纯色：%s" % exc)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    if append:
        me.materials.append(mat)
    return mat


def _apply_stem_bark(obj, tex_path=None):
    """OBJ/MTL 产线：把 stem 材质组换成树皮 Principled 节点。

    MTL 是交换格式，带不动 metallic/roughness 节点通道；导入后枝干若沿用 MTL
    纯色会偏色。这里按材质名 `stem` 定位槽位，原位替换成 `_make_bark_material`
    （数值取自 blender.bark.*，可选挂树皮 albedo 贴图），叶/花贴图材质原样保留。
    返回替换到的面数；没找到 stem 组返回 0。
    """
    me = obj.data
    stem_idx = next((i for i, m in enumerate(me.materials)
                     if m is not None and m.name.split(".")[0].lower() == "stem"), None)
    if stem_idx is None:
        return 0
    me.materials[stem_idx] = _make_bark_material(me, "plant_bark", append=False,
                                                  tex_path=tex_path)
    return sum(1 for p in me.polygons if p.material_index == stem_idx)


def _find_bark_tex(file):
    """在导入模型同目录找树皮 albedo 贴图（导出器命名 `<base>_bark.png`）。"""
    try:
        d = os.path.dirname(os.path.abspath(str(file)))
        for fn in os.listdir(d):
            if fn.lower().endswith("_bark.png"):
                return os.path.join(d, fn)
    except Exception:      # noqa: BLE001
        return None
    return None


def _orient_upright(obj):
    """PLY 长轴沿 +Y → 绕 X **+90°** 立起（+Y→+Z）。

    ⚠ 之前用 −90° 会让整株**上下颠倒**（+Y→−Z），
    这也是"藤类拱垂方向反了/竹子分枝从底部开始"的错觉来源。
    """
    obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    bpy.context.view_layer.update()
    return obj


def _bbox(obj):
    bb = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
    mx = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
    return mn, mx


def _setup_world(strength=4.2, color=(0.10, 0.115, 0.14)):
    """世界环境光。

    ⚠ 强度要够：向日葵这类**大而平**的叶有一半背向 key light，
    只靠三点 SUN 的 fill（从下方来）时背面会全黑（2026-11-03 实测）。
    环境光负责把背光面托起来。"""
    w = bpy.data.worlds.new("plant_env_world")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (*color, 1.0)
        bg.inputs[1].default_value = float(strength)
    bpy.context.scene.world = w
    return w


def _setup_lights(center, size):
    """三点 SUN：key / fill / rim。SUN 与距离无关，只给角度和强度。"""
    # ⚠ fill 要够强：大而平的叶（如向日葵叶）有一半背向 key，
    #   fill 太弱时背面全黑（2026-11-03 向日葵渲染实测）。
    rig = (
        ("key",  (52, 0, 118), 4.4, (1.0, 0.97, 0.93)),
        ("fill", (66, 0, -70), 3.0, (0.90, 0.94, 1.0)),
        ("rim",  (16, 0, 22),  1.6, (1.0, 0.90, 0.96)),
    )
    out = []
    for name, (rx, ry, rz), energy, color in rig:
        ld = bpy.data.lights.new("sun_" + name, "SUN")
        ld.energy = energy
        ld.angle = math.radians(15.0)
        try:
            ld.color = color
        except Exception:
            pass
        lo = bpy.data.objects.new("sun_" + name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.rotation_euler = (math.radians(rx), math.radians(ry), math.radians(rz))
        out.append(lo)
    return out


_VIEWS = {
    # name: 相机相对中心的方向（会被归一化）
    "side":  (0.52, -0.68, 0.15),
    "front": (0.00, -1.00, 0.10),
    "top":   (0.10, -0.45, 0.90),
    "hero":  (0.60, -0.62, 0.42),
}


def _fit_camera(cam, center, corners, res, margin=1.06):
    """把相机沿视线方向推到「8 个包围盒角点全部落在视锥内」的距离。

    ⚠ 之前用「固定倍数 × span」会切掉模型：偏移向量模长 ≠ 1 时实际距离偏小；
      而且透视下包围盒的**投影**往往大于任一轴向尺寸。这里做精确拟合：
      先放一个初值，再用相机空间的角点投影迭代 3 次收敛。
    """
    cam_d = cam.data
    sensor = 36.0                                    # 结构常数：Blender 默认传感器宽 36mm
    w, h = int(res[0]), int(res[1])
    # 竖图时 sensor_fit=AUTO 把 36mm 映射到**长边**
    if h >= w:
        half_v = math.atan(0.5 * sensor / cam_d.lens)
        half_h = math.atan(0.5 * sensor * w / h / cam_d.lens)
    else:
        half_h = math.atan(0.5 * sensor / cam_d.lens)
        half_v = math.atan(0.5 * sensor * h / w / cam_d.lens)
    d = (center - cam.location)
    dist = d.length if d.length > 1e-9 else 1.0
    d = d / dist
    for _ in range(3):
        cam.location = center - d * dist
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
        bpy.context.view_layer.update()
        inv = cam.matrix_world.inverted()
        need = 0.0
        for c in corners:
            p = inv @ c
            z = -p.z
            if z <= 1e-6:
                continue
            need = max(need, abs(p.x) / (z * math.tan(half_h)),
                       abs(p.y) / (z * math.tan(half_v)))
        if need <= 1e-9:
            break
        dist *= need * margin
    cam.location = center - d * dist
    cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.view_layer.update()
    return cam


def _setup_camera(center, size, view="side", lens=50.0, corners=None, res=(1200, 1500)):
    cam_d = bpy.data.cameras.new("plant_env_cam")
    cam = bpy.data.objects.new("plant_env_cam", cam_d)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    cam_d.lens = lens
    # ⚠ 近裁剪必须够小：Blender 默认 clip_start=0.1m，而**花只有 3cm**，
    #   自动取景的相机距离 ≈ 4.5cm ⇒ 模型整个落在近裁剪面之内 → 渲染全空。
    cam_d.clip_start = max(1e-4, min(0.02, dist_guess := 0.0) or 0.001)
    cam_d.clip_end = 1000.0
    ox, oy, oz = _VIEWS.get(view, _VIEWS["side"])
    d = Vector((ox, oy, oz))
    if d.length < 1e-9:
        d = Vector((0.0, -1.0, 0.0))
    d.normalize()
    span = max(size.z, size.x, size.y, 1e-6)
    cam.location = center + d * (span * 3.0)          # 初值，随后精确拟合
    if corners:
        _fit_camera(cam, center, corners, res)
    else:
        cam.rotation_euler = (center - cam.location).to_track_quat("-Z", "Y").to_euler()
    return cam


def _setup_render(res=(1200, 1500), engine="EEVEE", samples=96, exposure=1.15):
    sc = bpy.context.scene
    want = "CYCLES" if str(engine).upper().startswith("CY") else "BLENDER_EEVEE"
    try:
        sc.render.engine = want
    except Exception:
        pass
    sc.render.resolution_x, sc.render.resolution_y = int(res[0]), int(res[1])
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = False
    try:
        sc.view_settings.exposure = float(exposure)
        sc.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    if sc.render.engine == "CYCLES":
        # ⚠ 旧实现只设 compute_device_type 不 refresh_devices ⇒ devices==[]
        #   ⇒ 循环开不到设备 ⇒ 静默 CPU（实测 1280² /128spp 要 11m28s）
        setup_cycles_device(_CUDA_PREF)
        sc.cycles.samples = int(samples)
        sc.cycles.use_denoising = True
    return sc



# ---------------------------------------------------------------- GPU 设备（Metal / CUDA / OptiX）

_GPU_INFO = {"device": "cpu", "backend": None, "devices": []}
_CUDA_PREF = "auto"   # CLI --device 覆盖


def setup_cycles_device(prefer="auto"):
    """把 Cycles 切到 GPU（macOS = Metal）。**必须 refresh_devices()** ——
    否则 `prefs.devices` 是空列表 ⇒ 循环一个都开不了 ⇒ 静默落回 CPU（慢 25 倍）。
    返回实际使用的设备名（'CPU' 表示回退）。
    """
    import bpy
    sc = bpy.context.scene
    pref = str(prefer or "auto").lower()
    order = (["METAL", "CUDA", "OPTIX", "HIP", "ONEAPI"]
             if pref == "auto" else
             [{"metal": "METAL", "cuda": "CUDA", "optix": "OPTIX", "cpu": "CPU"}.get(pref, "METAL")])
    for backend in order:
        if backend == "CPU":
            break
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = backend
            prefs.refresh_devices()            # ← 关键：不刷新就 devices==[]
            try:
                prefs.get_devices()
            except Exception:
                pass
            devs = [d for d in prefs.devices if d.type == backend]
            if not devs:
                continue
            for d in prefs.devices:
                d.use = (d.type == backend)
            sc.cycles.device = "GPU"
            _GPU_INFO.update(device=devs[0].name, backend=backend,
                             devices=[(d.name, d.type, bool(d.use)) for d in prefs.devices])
            print("[plant_env] GPU 加速：%s (%s)  设备=%s"
                  % (devs[0].name, backend, _GPU_INFO["devices"]))
            return devs[0].name
        except Exception as e:
            print("[plant_env] %s 设备设置失败：%s" % (backend, e))
    sc.cycles.device = "CPU"
    _GPU_INFO.update(device="CPU", backend=None, devices=[])
    print("[plant_env] ⚠ 未找到可用 GPU ⇒ 回退 CPU（同样的图会慢 ~25 倍）")
    return "CPU"


# ---------------------------------------------------------------- 电影级写实

def _split_materials_by_color(obj):
    """按**顶点色**把网格分成「树干」「叶/茎」「花冠/其他」三套材质。

    为什么要分：树干是**木栓层**（高 metallic、近哑光的高粗糙），
    叶面是**蜡质粗糙**（roughness + 强 sheen），花瓣是**薄而透光**
    （subsurface + translucency + 低粗糙度）。
    共用一套 ⇒ 树干像塑料、叶像塑料片、花瓣像纸，都不写实。

    判据（确定性，不用随机）：褐/红褐（R>G>B 且 R−B>0.05）⇒ 树干；
    绿色主导 ⇒ 叶/茎；中性灰白 ⇒ 叶茎（花托高光）；其余 ⇒ 花冠。
    分界线取自引擎输出的实际调色板。
    """
    me = obj.data
    vc_name = _vertex_color_name(me)
    attr = me.color_attributes.get(vc_name)
    if attr is None:
        return False
    bark, foliage = [], []
    for d in attr.data:
        r, g, b = d.color[0], d.color[1], d.color[2]
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn)                      # 饱和度（0=中性灰白）
        green = (g >= r and g >= b)
        # 树皮 = 褐/红褐：R>G>B 且红棕差距明显。实测引擎输出：主枝 welded
        # (0.126, 0.070, 0.036) 命中；短枝 spur (0.062, 0.143, 0.029) 因 G>R 归叶；
        # 苞片中性白因 R≈G 归叶。三类互斥，判据取自真实调色板而非凭想。
        is_bark = bool(r > g > b and (r - b) > 0.05)
        bark.append(is_bark)
        # 叶/茎 = 绿色系 **或中性灰白**（短枝是绿的；近白色是花托的高光，
        # 若归到花瓣会让"花冠包围盒"把整株包进去 ⇒ 取景框错位）。
        # 花冠 = 明确有彩色相且非绿（紫/粉/黄…）。
        foliage.append(bool((not is_bark) and (green or sat < 0.10)))
    if not any(bark) and not any(foliage):
        return False
    me.materials.clear()
    m_bark = _make_bark_material(me, "plant_bark")
    m_fol = _make_material(me, "plant_foliage", 0.52, 0.18, 0.10)
    m_pet = _make_material(me, "plant_petal", 0.30, 0.22, 0.38)
    # 花瓣材质再加**透射混合**（背光时花瓣透出光，像真花瓣）
    nt = m_pet.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
    tr.inputs["Color"].default_value = (1.0, 0.92, 0.92, 1.0)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 0.22
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = vc_name
    nt.links.new(vc.outputs["Color"], tr.inputs["Color"])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    n_bark = n_fol = 0
    for poly in me.polygons:
        v0 = me.loops[poly.loop_start].vertex_index
        if bark[v0]:
            poly.material_index = 0          # plant_bark
            n_bark += 1
        elif foliage[v0]:
            poly.material_index = 1          # plant_foliage
            n_fol += 1
        else:
            poly.material_index = 2          # plant_petal
    n_pet = len(me.polygons) - n_bark - n_fol
    print("[plant_env] 材质分区：树干面 %d / 叶茎面 %d / 花冠面 %d" % (n_bark, n_fol, n_pet))
    # ⚠ **不要把几十万顶点索引塞进自定义属性**（Blender IDProperty 数组放不下），
    #   直接返回花冠/叶的**包围盒**（构图与对焦只要包围盒）。
    def _bb(idxs):
        if not idxs:
            return None
        co = [me.vertices[i].co for i in idxs]
        mn = Vector((min(c.x for c in co), min(c.y for c in co), min(c.z for c in co)))
        mx = Vector((max(c.x for c in co), max(c.y for c in co), max(c.z for c in co)))
        return mn, mx
    # foliage 包围盒含树干：构图时枝干必须进画，不能只框叶子。
    return {"petal": _bb([i for i in range(len(foliage)) if not foliage[i] and not bark[i]]),
            "foliage": _bb([i for i in range(len(foliage)) if foliage[i] or bark[i]])}


def _studio_floor(center, size):
    """地面：近黑的哑光面，接住影子（电影感的关键：主体不能飘着）。

    尺寸取整株高度的 4 倍 ⇒ 相机视野里看不到边缘 ⇒ 读作「无限背景」。
    反照率压到 0.02（近黑）⇒ 只留一点柔和的接触阴影，不抢主体。
    """
    me = bpy.data.meshes.new("studio_floor")
    ob = bpy.data.objects.new("studio_floor", me)
    bpy.context.scene.collection.objects.link(ob)
    h = max(size.z * 4.0, 1.0)
    me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    me.update()
    ob.location = (center.x, center.y, -2e-4)
    mat = bpy.data.materials.new("studio_floor_mat")
    mat.use_nodes = True
    b = mat.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.013, 0.013, 0.016, 1.0)
    b.inputs["Roughness"].default_value = 0.58
    try:
        b.inputs["Specular IOR Level"].default_value = 0.22
    except Exception:
        pass
    me.materials.append(mat)
    return ob


def _cinematic_lights(center, size):
    """影棚三点 **面光**（不是 SUN）：面光有面积 ⇒ 阴影柔、质感真。"""
    for ob in list(bpy.data.objects):
        if ob.name.startswith(("area_", "sun_")):
            bpy.data.objects.remove(ob, do_unlink=True)
    S = max(size.z, 1e-3)
    rig = (
        # name,  位置(相对中心的倍数), 能量, 尺寸(倍), 颜色
        ("area_key",  (-1.05, -1.15, 1.20), 58.0, 0.80, (1.0, 0.93, 0.83)),
        ("area_fill", (1.35, -0.80, 0.45), 9.0, 1.40, (0.72, 0.83, 1.0)),
        ("area_rim",  (0.25, 1.35, 1.00), 78.0, 0.45, (1.0, 0.83, 0.68)),
        ("area_top",  (0.0, -0.10, 1.75), 16.0, 0.70, (0.96, 0.98, 1.0)),
    )
    out = []
    for name, rel, energy, sz, col in rig:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy * (S ** 2)      # 功率随尺寸平方 ⇒ 换植株也一致
        ld.shape = "DISK"
        ld.size = sz * S
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(ob)
        loc = Vector((center.x + rel[0] * S, center.y + rel[1] * S, center.z + rel[2] * S))
        ob.location = loc
        ob.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()
        out.append(ob)
    return out


def _cinematic_world(strength=0.80):
    """暗调影棚环境：上冷下暖的渐变（电影感），强度压低让面光主导。"""
    w = bpy.data.worlds.new("plant_cinema_world")
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.010, 0.011, 0.016, 1.0)
    ramp.color_ramp.elements[1].position = 1.0
    ramp.color_ramp.elements[1].color = (0.085, 0.095, 0.120, 1.0)
    tex = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tex.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = float(strength)
    nt.links.new(bg.outputs[0], out.inputs["Surface"])
    bpy.context.scene.world = w
    return w


def _world_bbox(obj, local_bb):
    """局部包围盒 → **世界**包围盒（对象已绕 X 旋转 +90°：PLY +Y ⇒ 世界 +Z）。

    ⚠ 不转的话会框错位置（局部 y 是"上"，世界 z 才是"上"）。
    """
    if not local_bb:
        return None
    mn, mx = local_bb
    pts = [obj.matrix_world @ Vector((x, y, z))
           for x in (mn.x, mx.x) for y in (mn.y, mx.y) for z in (mn.z, mx.z)]
    wmn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    wmx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return wmn, wmx


def _verts_bbox(obj, idxs):
    """按顶点索引子集求包围盒（世界坐标）。"""
    me = obj.data
    pts = [obj.matrix_world @ me.vertices[i].co for i in idxs]
    mn = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    mx = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return mn, mx


def build_cinematic(file, *, view="hero", res=(2048, 1152), samples=768,
                    exposure=0.45, focus="auto", fstop=3.2, framing="hero",
                    device=None, bounces=None, adaptive=None,
                    bg="studio", world=None, light_scale=None,
                    view_transform=None, keep_floor=False):
    """**电影级写实**装配：分区材质 + 影棚面光 + 地面 + 景深 + AgX。"""
    _clear_scene()
    obj = _import_model(file)
    print("[plant_env] 导入 %s  顶点 %d  面 %d" % (file, len(obj.data.vertices), len(obj.data.polygons)))
    for poly in obj.data.polygons:
        poly.use_smooth = True
    zones = _split_materials_by_color(obj)
    if not zones:
        # OBJ 线（quad 导出）没有顶点色 ⇒ 只能沿用自带 MTL。stem 组换树皮
        # Principled 节点（补 MTL 交换格式缺的 metallic/roughness 通道），
        # 贴图材质原样保留；与默认预览路径共用同一 helper。
        n_bark = _apply_stem_bark(obj, tex_path=_find_bark_tex(file))
        if n_bark:
            print("[plant_env] MTL stem → 树干材质（%d 面，数值取自 blender.bark.*）" % n_bark)
        else:
            _make_material(obj.data, "plant_vcol_" + obj.name, 0.40, 0.26, 0.30)
        zones = {"petal": None, "foliage": None}
    _orient_upright(obj)
    mn, mx = _bbox(obj)
    center = (mn + mx) * 0.5
    size = mx - mn
    print("[plant_env] bbox  X %.3f  Y %.3f  Z %.3f  m" % (size.x, size.y, size.z))
    _cinematic_world()
    _cinematic_lights(center, size)
    _studio_floor(center, size)

    # ---------- 白底棚拍 / 亮度覆盖（产品级渲染）----------
    if world is not None:
        wd = bpy.data.worlds.new("OverrideBG")
        bpy.context.scene.world = wd
        wd.use_nodes = True
        nt = wd.node_tree
        nt.nodes.clear()
        bgn = nt.nodes.new("ShaderNodeBackground")
        own = nt.nodes.new("ShaderNodeOutputWorld")
        bgn.inputs[0].default_value = (1.0, 1.0, 1.0, 1.0)
        bgn.inputs[1].default_value = float(world)
        nt.links.new(bgn.outputs[0], own.inputs[0])
        print("[plant_env] 世界=白 strength=%.2f" % float(world))
    if light_scale is not None:
        for ob in bpy.data.objects:
            if ob.type == "LIGHT":
                ob.data.energy *= float(light_scale)
        print("[plant_env] 灯光 ×%.2f" % float(light_scale))
    # ---------- 取景 ----------
    # full : 整株入画（看形态）
    # hero : 竖长主体 ⇒ 16:9 里**上移构图 + 轻微裁掉根部**（电影感的紧凑取景）
    # head : **只拍花冠**（产品的"英雄镜头"）
    pbb = _world_bbox(obj, zones.get("petal"))
    fbb = _world_bbox(obj, zones.get("foliage"))
    _pbb_s = "None"
    if pbb:
        _pbb_s = "x[%.3f,%.3f] y[%.3f,%.3f] z[%.3f,%.3f]" % (
            pbb[0].x, pbb[1].x, pbb[0].y, pbb[1].y, pbb[0].z, pbb[1].z)
    print("[plant_env] 取景=%s  花冠bbox=%s" % (framing, _pbb_s))
    if framing == "head" and pbb:
        hmn, hmx = pbb
        hcenter = (hmn + hmx) * 0.5
        hsize = hmx - hmn
        corners = [Vector((x, y, z)) for x in (hmn.x, hmx.x)
                   for y in (hmn.y, hmx.y) for z in (hmn.z, hmx.z)]
        cam = _setup_camera(hcenter, hsize, view=view, corners=corners,
                            res=res, lens=110.0)
        center = hcenter
    else:
        corners = [Vector((x, y, z)) for x in (mn.x, mx.x)
                   for y in (mn.y, mx.y) for z in (mn.z, mx.z)]
        cam = _setup_camera(center, size, view=view, corners=corners, res=res, lens=85.0)
        if framing == "hero":
            # 目标点上移 ⇒ 画面偏上；再把距离收 12% ⇒ 根部轻微出画
            _up = Vector((0, 0, size.z * 0.16))
            cam.location = cam.location + _up
            cam.rotation_euler = (center + _up - cam.location).to_track_quat("-Z", "Y").to_euler()
            bpy.context.view_layer.update()
            cam.location = center + _up + (cam.location - (center + _up)) * 0.88
            cam.rotation_euler = (center + _up - cam.location).to_track_quat("-Z", "Y").to_euler()
            bpy.context.view_layer.update()
    sc = _setup_render(res=res, engine="CYCLES", samples=samples, exposure=exposure)
    # **GPU 加速**（macOS=Metal）。CPU 上 1280²/128spp 要 11m28s，GPU 27.9s ⇒ 约 25×。
    setup_cycles_device(device or _CUDA_PREF)
    try:
        sc.cycles.max_bounces = int(bounces) if bounces else 12
        sc.cycles.diffuse_bounces = min(4, int(bounces) if bounces else 4)
        sc.cycles.glossy_bounces = min(4, int(bounces) if bounces else 4)
        sc.cycles.transmission_bounces = min(8, int(bounces) if bounces else 8)
        sc.cycles.adaptive_threshold = float(adaptive) if adaptive else 0.008
        sc.cycles.use_adaptive_sampling = True
        sc.cycles.use_denoising = True
        try:
            sc.cycles.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
    except Exception:
        pass
    print("[plant_env] 渲染后端 cycles.device=%s" % sc.cycles.device)
    # ⚠ 必须放在 _setup_render 之后：它会把 film_transparent 设回 False
    if view_transform:
        try:
            sc.view_settings.view_transform = str(view_transform)
            print("[plant_env] 视图变换=%s" % sc.view_settings.view_transform)
        except Exception as e:
            print("[plant_env] 视图变换设置失败：%s" % e)
    if str(bg).lower() == "white":
        if keep_floor:
            # 白地面 + 白世界 ⇒ 背景近似纯白且**保留接触阴影**（产品图更立体）
            for ob in bpy.data.objects:
                if ob.name.startswith("studio_floor"):
                    m = ob.data.materials[0] if ob.data.materials else None
                    if m and m.use_nodes:
                        b = m.node_tree.nodes.get("Principled BSDF")
                        if b:
                            b.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
                            b.inputs["Roughness"].default_value = 0.95
            sc.render.film_transparent = False
            sc.render.image_settings.color_mode = "RGB"
            print("[plant_env] 背景=白底+阴影（白地面，保留接触阴影）")
        else:
            for ob in list(bpy.data.objects):
                if ob.name.startswith("studio_floor"):
                    bpy.data.objects.remove(ob, do_unlink=True)
            sc.render.film_transparent = True
            sc.render.image_settings.color_mode = "RGBA"
            print("[plant_env] 背景=纯白（透明渲染 → 事后合成 #FFFFFF）")
    # 景深：对焦在**花冠**（画面主体），背景自然虚化
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = float(fstop)
    if focus is None or focus == "auto":
        if pbb and framing == "head":
            cam.data.dof.focus_distance = (center - cam.location).length
        elif pbb:
            hc = (pbb[0] + pbb[1]) * 0.5
            cam.data.dof.focus_distance = (hc - cam.location).length
        else:
            cam.data.dof.focus_distance = (center - cam.location).length
    else:
        cam.data.dof.focus_distance = float(focus)
    print("[plant_env] 对焦距离 %.3f m  光圈 f/%.1f" % (cam.data.dof.focus_distance, fstop))
    return obj, cam


def _composite_white(path):
    """把 RGBA 渲染结果按 alpha 合成到纯白背景（Blender 自带 numpy，无需 PIL）。"""
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
    a = px[:, 3:4]
    rgb = px[:, :3] * a + (1.0 - a)
    px[:, :3] = rgb
    px[:, 3] = 1.0
    img.pixels = px.ravel().tolist()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)


# ---------------------------------------------------------------- 主流程

def build(file, *, view="side", res=(1200, 1500), engine="EEVEE", samples=96,
          roughness=0.55, sheen=0.25, subsurface=0.05, exposure=1.15):
    """导入 + 材质 + 灯光 + 相机。返回 (obj, cam)。"""
    _clear_scene()
    obj = _import_model(file)
    name = obj.name
    print("[plant_env] 导入 %s  顶点 %d  面 %d" % (file, len(obj.data.vertices), len(obj.data.polygons)))
    # ⚠ PLY 不带法线时 Blender 按**面法线**平着色 ⇒ 三角面片全部可见
    #   （花瓣网格不密时尤其明显）⇒ 统一改**平滑着色**。
    try:
        for poly in obj.data.polygons:
            poly.use_smooth = True
    except Exception as e:
        print("[plant_env] 平滑着色失败:", e)
    # OBJ 无顶点色：叶/花贴图 MTL 保留，stem 组换树皮 Principled 节点；
    # 仅 PLY 等带顶点色的模型才用顶点色材质（否则无顶点色 ⇒ 全白）。
    if str(file).lower().endswith(".obj"):
        n_bark = _apply_stem_bark(obj, tex_path=_find_bark_tex(file))
        print("[plant_env] OBJ stem → 树干材质（%d 面，数值取自 blender.bark.*）" % n_bark)
    else:
        _make_material(obj.data, "plant_vcol_" + name, roughness, sheen, subsurface)
    _orient_upright(obj)
    mn, mx = _bbox(obj)
    center = (mn + mx) * 0.5
    size = mx - mn
    print("[plant_env] bbox  X %.2f  Y %.2f  Z %.2f  m" % (size.x, size.y, size.z))
    _setup_world()
    _setup_lights(center, size)
    corners = [Vector((x, y, z)) for x in (mn.x, mx.x)
               for y in (mn.y, mx.y) for z in (mn.z, mx.z)]
    cam = _setup_camera(center, size, view=view, corners=corners,
                        res=res)
    _setup_render(res=res, engine=engine, samples=samples, exposure=exposure)
    return obj, cam


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="整株预览环境装配（Blender）")
    ap.add_argument("--file", required=True)
    ap.add_argument("--render", default=None)
    ap.add_argument("--view", default="side", choices=sorted(_VIEWS))
    ap.add_argument("--res", default="1200x1500")
    ap.add_argument("--engine", default="EEVEE")
    ap.add_argument("--samples", type=int, default=96)
    ap.add_argument("--roughness", type=float, default=0.55)
    ap.add_argument("--sheen", type=float, default=0.25)
    ap.add_argument("--subsurface", type=float, default=0.05)
    ap.add_argument("--exposure", type=float, default=1.15)
    ap.add_argument("--save-blend", default=None)
    ap.add_argument("--cinematic", action="store_true",
                    help="电影级写实（分区材质+影棚面光+地面+景深）")
    ap.add_argument("--fstop", type=float, default=3.2)
    ap.add_argument("--focus", type=float, default=None,
                    help="景深对焦距离（米）；不给则对焦花冠")
    ap.add_argument("--framing", default="hero", choices=["full", "hero", "head"],
                    help="取景：整株 / 竖长紧凑 / 只拍花冠")
    ap.add_argument("--device", default="auto",
                    choices=["auto", "metal", "cuda", "optix", "cpu"],
                    help="Cycles 设备（默认 auto：Metal→CUDA→OptiX→CPU 回退）")
    ap.add_argument("--bounces", type=int, default=None,
                    help="最大反弹次数（默认 12；GPU 快速预览可 4-6）")
    ap.add_argument("--adaptive", type=float, default=None,
                    help="自适应采样阈值（默认 0.008；预览可 0.02）")
    ap.add_argument("--bg", default="studio", choices=["studio", "white"],
                    help="背景：studio=深色影棚（电影感）/ white=纯白棚拍（产品图）")
    ap.add_argument("--world", type=float, default=None,
                    help="世界光强度覆盖（白底建议 2.5-4.0）")
    ap.add_argument("--light-scale", type=float, default=None,
                    help="三点灯能量倍率（白底建议 1.2-2.5）")
    ap.add_argument("--view-transform", default=None,
                    help="颜色变换：AgX / Standard / Filmic（产品图常用 Standard）")
    ap.add_argument("--keep-floor", action="store_true",
                    help="白底时保留白地面（保留接触阴影，背景不再严格 #FFFFFF）")
    a = ap.parse_args(argv)
    global _CUDA_PREF
    _CUDA_PREF = a.device
    w, h = (int(x) for x in a.res.lower().split("x"))
    if a.cinematic:
        build_cinematic(a.file, view=a.view, res=(w, h), samples=a.samples,
                        exposure=a.exposure, focus=a.focus, fstop=a.fstop,
                        framing=a.framing, device=a.device, bounces=a.bounces,
                        adaptive=a.adaptive, bg=a.bg, world=a.world,
                        light_scale=a.light_scale,
                        view_transform=a.view_transform, keep_floor=a.keep_floor)
    else:
        build(a.file, view=a.view, res=(w, h), engine=a.engine, samples=a.samples,
              roughness=a.roughness, sheen=a.sheen, subsurface=a.subsurface,
              exposure=a.exposure)
    if a.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=a.save_blend)
        print("[plant_env] 场景已存 → %s" % a.save_blend)
    if a.render:
        bpy.context.scene.render.filepath = a.render
        bpy.ops.render.render(write_still=True)
        print("[plant_env] 渲染 → %s" % a.render)
        if a.cinematic and str(a.bg).lower() == "white":
            _composite_white(a.render)
            print("[plant_env] 白底合成完成 → %s" % a.render)


if __name__ == "__main__":
    main()
