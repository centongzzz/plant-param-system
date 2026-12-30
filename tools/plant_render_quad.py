# -*- coding: utf-8 -*-
"""**方片叶 OBJ 渲染器**（Cycles 电影级 / 近距离特写；docs/159）。

用法（仓库根目录）：
    tools/blender/blender.sh -b --factory-startup -P tools/plant_render_quad.py -- \
        --obj exports/<p>_quad/<p>.obj --out exports/<p>_quad/cinematic.png \
        --shot full --res 2048 --samples 128 --engine cycles --device metal

    # 冠层特写（叶脉/透明边缘）：三机位一次出三张
    tools/blender/blender.sh -b --factory-startup -P tools/plant_render_quad.py -- \
        --obj exports/<p>_quad/<p>.obj --out-dir exports/<p>_quad \
        --shots leaf_top,leaf_mid,leaf_backlit --res 1600 --samples 96 --engine cycles

参数:
    --shot full|leaf_top|leaf_mid|leaf_backlit   （--out 单张；--shots 多张用 --out-dir）
    --res 2048 | 2048x2048   --samples N   --engine cycles|eevee
    --device metal|cpu|auto  --fstop N  --exposure N  --light-scale N

光影与 3D 网格叶的 plant_env 电影级装配**同规格**：4 盏 DISK 面光（能量随尺寸平方）、
AgX + Medium High Contrast、景深、Cycles GPU。
方片叶材质：贴图 color + alpha cutout；额外混 25% Translucent ⇒ 逆光时叶脉透光、边缘更真。
成功打印 `RENDERED <path>`。
"""
import bpy, sys, math, os, time, json
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]


def arg(name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


# 树皮材质数值只写数据层（与 plant_export_quad.py 同口径）：
# schemas/_param_defaults.json: blender.bark.*
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    with open(os.path.join(ROOT, "schemas", "_param_defaults.json"), encoding="utf-8") as _fh:
        _DEFAULTS = json.load(_fh)
except Exception:
    _DEFAULTS = {}


def _bark(key, fallback):
    return _DEFAULTS.get("blender.bark." + key, fallback)


_BARK_BASE = [float(x) for x in _bark("base_color", [0.153, 0.081, 0.067])]
_BARK_METALLIC = float(_bark("metallic", 0.1))
_BARK_ROUGH = float(_bark("roughness", 0.9))


# 参数既支持位置参数（-- 之后第一个），也支持 --obj <path>（供 plant_chain 调用）
obj_path = arg("--obj") or (argv[0] if argv and not str(argv[0]).startswith("--") else None)
if not obj_path:
    raise SystemExit("用法：-- --obj <x.obj> [--shots ...] 或 位置参数 <x.obj>")
res_s = str(arg("--res", "1024"))
RES = (int(res_s.split("x")[0]), int(res_s.split("x")[1])) if "x" in res_s else (int(res_s), int(res_s))
SAMPLES = int(arg("--samples", "32"))
ENGINE = str(arg("--engine", "eevee")).lower()
DEVICE = str(arg("--device", "metal")).lower()
FSTOP = float(arg("--fstop", "3.2"))
EXPOSURE = float(arg("--exposure", "0.45"))
LIGHT_SCALE = float(arg("--light-scale", "1.0"))
SHOT = str(arg("--shot", "full"))
SHOTS = str(arg("--shots", "")).strip()
TURNTABLE = int(arg("--turntable", "0"))   # N>0：按方位角等分环绕渲染整株，输出 view_000.png…
# 背景：studio（默认暗调影棚）/ white / gray(#ececec) / black(#000000) / 6 位十六进制
# 依据 docs/00 §9.2：Class-A 单器官纯黑、Class-B 组合体中性灰 #ececec
BG_ARG = str(arg("--bg", "studio")).strip().lower()
OUT = arg("--out")
OUT_DIR = arg("--out-dir")
SAVE_BLEND = "--save-blend" in argv
HERB_STEM = "--herb-stem" in argv   # 草本茎走顶点色（绿），不套全局深褐树皮（docs/197 上限#2 引擎修复）
GLB_ONLY = "--glb-only" in argv   # 只导 GLB：跳过渲染/存 blend，场景装配后直接出 GLB
# 花器官档（docs/216 §14）产物带 organ_quad 材质：Blender 导出器写不出
# POM 视差/SDF raymarch，且会**覆盖**导出器的实例化 GLB（体积 3.6 MB → 9 MB）⇒ 自动跳过。
_HAS_ORGAN = False
_mtl = os.path.splitext(obj_path)[0] + ".mtl"
if os.path.exists(_mtl):
    with open(_mtl, encoding="utf-8", errors="ignore") as _fh:
        _txt = _fh.read()
    _HAS_ORGAN = "newmtl organ_quad" in _txt

def _glb_has_instancing(path):
    """GLB 是否带 EXT_mesh_gpu_instancing（判断导出器是否已写了实例化 GLB）。"""
    import struct
    try:
        with open(path, "rb") as fh:
            head = fh.read(20)
            if len(head) < 20:
                return False
            magic, _ver, _len = struct.unpack("<III", head[:12])
            if magic != 0x46546C67:
                return False
            clen, ctype = struct.unpack("<II", head[12:20])
            if ctype != 0x4E4F534A:
                return False
            js = json.loads(fh.read(clen).decode("utf-8", "ignore"))
        return "EXT_mesh_gpu_instancing" in (js.get("extensionsUsed") or [])
    except Exception:
        return False


# 目标 GLB 已存在且是**实例化**版本 ⇒ 一律不写（docs/217 §9.2 M2）。
# 旧守卫只看 organ 材质，于是 mesh 档与叶片实例化 preset 都会被 Blender 覆盖成
# 每朵/每片各存一份几何的大文件（实测 3.6 MB → 9 MB）。
_TARGET_GLB = arg("--glb") or os.path.splitext(obj_path)[0] + ".glb"
_HAS_INST = os.path.exists(_TARGET_GLB) and _glb_has_instancing(_TARGET_GLB)
if "--no-glb" in argv or _HAS_ORGAN or _HAS_INST:
    GLB_PATH = None
    if _HAS_INST:
        print("[quad_render] 目标 GLB 已是实例化版本，保留（不写 Blender GLB）")
    elif _HAS_ORGAN:
        print("[quad_render] 检出花器官档材质，保留导出器的实例化 GLB（不写 Blender GLB）")
else:
    GLB_PATH = _TARGET_GLB
T0 = time.time()

# ---------------------------------------------------------------- 场景 / 导入
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.obj_import(filepath=obj_path)
objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
print("[quad_render] 导入 %d 对象：%s" % (len(objs), [o.name for o in objs][:3]))

# ---------------------------------------------------------------- OBJ 顶点色（低模 3D 花朵）
# 导出线把引擎 albedo（线性→sRGB，与 PLY 顶点色同口径）写进 OBJ 顶点行扩展
# 「v x y z r g b」；Blender 导入器不读该扩展 ⇒ 这里直接解析 OBJ 文本，
# 按 v 行顺序挂 Color Attribute。颜色随 OBJ 单文件自带，无需 sidecar。
import numpy as _np


def _read_obj_vcolors(path):
    cols = []
    with open(path, encoding="utf-8") as _fh:
        for _line in _fh:
            if _line.startswith("v "):
                _p = _line.split()
                if len(_p) >= 7:
                    cols.append((float(_p[4]), float(_p[5]), float(_p[6]), 1.0))
                else:
                    cols.append((0.0, 0.0, 0.0, 1.0))
    return cols


_vc = _read_obj_vcolors(obj_path)
_n_colored = sum(1 for c in _vc if c[:3] != (0.0, 0.0, 0.0))
if _n_colored:
    for _o in objs:
        _me = _o.data
        if len(_me.vertices) != len(_vc):
            print("[quad_render] 顶点数不匹配，跳过顶点色：%s (%d vs %d)"
                  % (_o.name, len(_me.vertices), len(_vc)))
            continue
        _me.color_attributes.new(name="flower_col", type="FLOAT_COLOR", domain="POINT")
        _me.attributes["flower_col"].data.foreach_set("color", _np.asarray(_vc, _np.float32).reshape(-1))
    print("[quad_render] OBJ 顶点色已挂载：%d/%d 顶点带色" % (_n_colored, len(_vc)))
else:
    _vc = None
    print("[quad_render] OBJ 无顶点色行")

# ---------------------------------------------------------------- 茎法线
# 2026-12-12：导出 OBJ 的茎面法线朝内 ⇒ Cycles 从外看全是背面，茎发黑（无论给什么色）。
# 只在含 stem 材质的对象上做一次外向重算，叶/花卡不动。
import bmesh as _bmesh
for _o in bpy.data.objects:
    if _o.type != "MESH":
        continue
    _mats = [(_m.name if _m else "").lower() for _m in (_o.data.materials or [])]
    if not any("stem" == _x for _x in _mats):
        continue
    _bm = _bmesh.new(); _bm.from_mesh(_o.data)
    _bmesh.ops.recalc_face_normals(_bm, faces=_bm.faces)
    _bm.to_mesh(_o.data); _bm.free()
    print("[quad_render] 茎法线已外向重算: %s" % _o.name)

# ---------------------------------------------------------------- 材质（α cutout + 透光）
for m in bpy.data.materials:
    m.use_backface_culling = False
    t = getattr(m, "node_tree", None)
    if not t:
        continue
    bsdf = next((n for n in t.nodes if n.type == "BSDF_PRINCIPLED"), None)
    tex = next((n for n in t.nodes if n.type == "TEX_IMAGE"), None)
    _mname = m.name.lower()
    # 方片材质（叶/花）：alpha cutout + 薄片透光；其余（茎）走深褐高粗糙
    _is_leaf_mat = any(k in _mname for k in ("leaf", "flower", "quad"))
    if _is_leaf_mat:
        # quad α 卡：抖动离散透明（5.2 surface_render_method=DITHERED，旧名 HASHED）。
        # 不写旧 blend_method=CLIP（硬切锯齿）/BLENDED（画家排序穿帮）/OPAQUE（ghost card）；
        # 设新属性即自动联动旧属性，不再手设 CLIP。
        try:
            m.surface_render_method = "DITHERED"
            m.alpha_threshold = 0.5
        except Exception:
            pass
    if bsdf and not _is_leaf_mat:
        # 草本茎（--herb-stem）：OBJ 顶点色本身是绿，套全局树皮会近黑（docs/197 上限#2）。
        # 有顶点色时接 flower_col，与 PLY 线同口径；木本不传该旗标，行为不变。
        if HERB_STEM:
            # 2026-12-12：草本茎直接上绿色（线性 RGB），不再依赖 OBJ 顶点色——
            # 顶点色走 FLOAT_COLOR 时 sRGB 编码被当线性读，出来近黑（实测 RGB 0.26/0.41/0.21 → 黑茎）。
            bsdf.inputs["Base Color"].default_value = (0.082, 0.155, 0.043, 1.0)
            bsdf.inputs["Roughness"].default_value = 0.62
            bsdf.inputs["Metallic"].default_value = 0.0
            # 细茎在影棚光下背面会压成纯黑（实测像素 0,0,0）⇒ 给一点自发光托底，
            # 保持草本绿可读，不做"发光效果"，只是不让它断成一条黑线。
            try:
                bsdf.inputs["Emission Color"].default_value = (0.075, 0.145, 0.040, 1.0)
                bsdf.inputs["Emission Strength"].default_value = 0.55
            except Exception:
                pass
            print("[quad_render] 草本茎绿色已设: %s" % m.name)
            continue
        # 茎干：若 MTL 已带 bark albedo 贴图（map_Kd 导入的 TEX_IMAGE），保留贴图连接；
        # 无贴图才回落深褐纯色（与 plant_env._make_bark_material 口径一致）。
        _stem_tex = next((n for n in t.nodes if n.type == "TEX_IMAGE" and n.image), None)
        if _stem_tex is None:
            bsdf.inputs["Base Color"].default_value = (*_BARK_BASE, 1.0)
        try:
            bsdf.inputs["Metallic"].default_value = _BARK_METALLIC
        except Exception:
            pass
        try:
            bsdf.inputs["Roughness"].default_value = _BARK_ROUGH
        except Exception:
            pass
        try:
            bsdf.inputs["Specular IOR Level"].default_value = 0.25
        except Exception:
            pass
        continue
    if bsdf and tex:
        if not bsdf.inputs["Alpha"].links:
            t.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        # 薄叶透光：Principled 与 Translucent 混 25%（逆光看得到叶脉/边缘）
        # **alpha 必须管住整个着色器**：Translucent 分支不读 Alpha ⇒ 只把 alpha 接给
        # Principled 时，透光盘会把方片的整块矩形画成灰色半透明「ghost card」
        # （实测：叶子周围一圈灰底子，来自这里，不是贴图）。
        # ⇒ 结构：mix1(Principled, Translucent, 0.25) → mix2(Transparent, mix1, alpha)
        if not any(n.type == "BSDF_TRANSLUCENT" for n in t.nodes):
            out = next((n for n in t.nodes if n.type == "OUTPUT_MATERIAL"), None)
            tr = t.nodes.new("ShaderNodeBsdfTranslucent")
            mx = t.nodes.new("ShaderNodeMixShader")
            mx.inputs[0].default_value = 0.25
            t.links.new(tex.outputs["Color"], tr.inputs["Color"])
            t.links.new(bsdf.outputs["BSDF"], mx.inputs[1])
            t.links.new(tr.outputs["BSDF"], mx.inputs[2])
            # 整块的 alpha 门（alpha=0 ⇒ 全透明，方片矩形不外露）
            tg = t.nodes.new("ShaderNodeBsdfTransparent")
            mx2 = t.nodes.new("ShaderNodeMixShader")
            t.links.new(tex.outputs["Alpha"], mx2.inputs[0])
            t.links.new(tg.outputs["BSDF"], mx2.inputs[1])
            t.links.new(mx.outputs["Shader"], mx2.inputs[2])
            if out and out.inputs["Surface"].links:
                t.links.remove(out.inputs["Surface"].links[0])
            if out:
                t.links.new(mx2.outputs["Shader"], out.inputs["Surface"])
        try:
            bsdf.inputs["Roughness"].default_value = 0.55
        except Exception:
            pass
    elif bsdf and ("flower" in _mname or "leaf" in _mname):
        # 无贴图部件：低模 3D 花朵 / 实体叶，走顶点色（挂载的 flower_col），
        # 与 PLY 线 plant_env 顶点色同口径；没有属性时保留 MTL Kd 兜底。
        try:
            ca = t.nodes.new("ShaderNodeVertexColor")
            ca.layer_name = "flower_col"
            t.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
            bsdf.inputs["Roughness"].default_value = 0.6
            print("[quad_render] 顶点色材质已接: %s" % m.name)
        except Exception as _e:
            print("[quad_render] 顶点色接线失败（保留 Kd）: %s" % _e)

# ---------------------------------------------------------------- 包围盒 / 叶顶点
P = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
lo = Vector((min(p.x for p in P), min(p.y for p in P), min(p.z for p in P)))
hi = Vector((max(p.x for p in P), max(p.y for p in P), max(p.z for p in P)))
ctr = (lo + hi) / 2
SIZE = (hi - lo)
S = max(SIZE.z, 1e-3)   # Blender 里 Z 才是高度（OBJ 的 +Y 已被导入器转到 +Z）
print("[quad_render] bbox size = %.2f x %.2f x %.2f m" % (SIZE.x, SIZE.y, SIZE.z))

leaf_mat_idx = set()
for o in objs:
    for i, ms in enumerate(o.material_slots):
        if ms.material and "leaf" in ms.material.name.lower():
            leaf_mat_idx.add(i)
leaf_pts = []
for o in objs:
    me = o.data
    for poly in me.polygons:
        if poly.material_index in leaf_mat_idx:
            for vi in poly.vertices:
                leaf_pts.append(o.matrix_world @ me.vertices[vi].co)
# 花方片顶点（用于单花特写机位）
flower_mat_idx = set()
for o in objs:
    for i, ms in enumerate(o.material_slots):
        if ms.material and "flower" in ms.material.name.lower():
            flower_mat_idx.add(i)
flower_pts = []
for o in objs:
    me = o.data
    for poly in me.polygons:
        if poly.material_index in flower_mat_idx:
            for vi in poly.vertices:
                flower_pts.append(o.matrix_world @ me.vertices[vi].co)
print("[quad_render] 花顶点 %d" % len(flower_pts))

if leaf_pts:
    zs = sorted(p.z for p in leaf_pts)
    y_lo, y_hi = zs[int(0.02 * len(zs))], zs[int(0.98 * len(zs))]
    print("[quad_render] 叶顶点 %d，叶层高度 %.2f–%.2f m" % (len(leaf_pts), y_lo, y_hi))
else:
    y_lo, y_hi = lo.z, hi.z

# ---------------------------------------------------------------- 渲染设置
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y = RES
sc.render.resolution_percentage = 100
sc.render.film_transparent = False
sc.render.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "AgX"
try:
    sc.view_settings.look = "AgX - Medium High Contrast"
except Exception:
    pass
sc.view_settings.exposure = EXPOSURE

if ENGINE == "cycles":
    sc.render.engine = "CYCLES"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        if DEVICE == "metal":
            prefs.compute_device_type = "METAL"
        elif DEVICE == "cpu":
            prefs.compute_device_type = "NONE"
        prefs.refresh_devices()
        gpu = [d for d in prefs.devices if d.type != "CPU"]
        if DEVICE != "cpu" and gpu:
            for d in prefs.devices:
                d.use = (d.type != "CPU")
            sc.cycles.device = "GPU"
            print("[quad_render] GPU 加速：%s" % ", ".join("%s(%s)" % (d.name, d.type) for d in gpu))
        else:
            sc.cycles.device = "CPU"
            print("[quad_render] 渲染设备：CPU")
    except Exception as exc:                                  # noqa: BLE001
        sc.cycles.device = "CPU"
        print("[quad_render] 设备设置失败，回落 CPU：%s" % exc)
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    try:
        sc.cycles.max_bounces = 8
        sc.cycles.transparent_max_bounces = 16
    except Exception:
        pass
else:
    sc.render.engine = ("BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in
                        [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
                        else "BLENDER_EEVEE")
    try:
        sc.eevee.taa_render_samples = SAMPLES
    except Exception:
        pass
print("[quad_render] engine=%s samples=%d res=%dx%d device=%s"
      % (sc.render.engine, SAMPLES, RES[0], RES[1], DEVICE))

# ---------------------------------------------------------------- 世界（暗调影棚）
w = bpy.data.worlds.new("W")
sc.world = w
w.use_nodes = True
bg = w.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.030, 0.035, 0.045, 1.0)
bg.inputs[1].default_value = 0.35

# ---------------------------------------------------------------- 面光三点（同 plant_env 规格）
for ob in list(bpy.data.objects):
    if ob.name.startswith("area_"):
        bpy.data.objects.remove(ob, do_unlink=True)

def add_lights(center, S):
    rig = (
        ("area_key", (-1.05, -1.15, 1.20), 58.0, 0.80, (1.0, 0.93, 0.83)),
        ("area_fill", (1.35, -0.80, 0.45), 9.0, 1.40, (0.72, 0.83, 1.0)),
        ("area_rim", (0.25, 1.35, 1.00), 78.0, 0.45, (1.0, 0.83, 0.68)),
        ("area_top", (0.0, -0.10, 1.75), 16.0, 0.70, (0.96, 0.98, 1.0)),
    )
    out = []
    for name, rel, energy, sz, col in rig:
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy * (S ** 2) * LIGHT_SCALE
        ld.shape = "DISK"
        ld.size = sz * S
        ld.color = col
        ob = bpy.data.objects.new(name, ld)
        sc.collection.objects.link(ob)
        loc = Vector((center.x + rel[0] * S, center.y + rel[1] * S, center.z + rel[2] * S))
        ob.location = loc
        ob.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()
        out.append(ob)
    return out

add_lights(ctr, S)

# 影棚地面：给接触阴影与前景过渡（同 plant_env 电影级做法）
if str(arg("--floor", "1")).lower() not in ("0", "false", "no"):
    bpy.ops.mesh.primitive_plane_add(size=max(SIZE.z * 8.0, 4.0),
                                     location=(ctr.x, ctr.y, lo.z - 0.001))
    floor = bpy.context.object
    fmat = bpy.data.materials.new("floor")
    fmat.use_nodes = True
    fb = fmat.node_tree.nodes.get("Principled BSDF")
    if fb:
        fb.inputs["Base Color"].default_value = (0.055, 0.058, 0.065, 1.0)
        fb.inputs["Roughness"].default_value = 0.55
    floor.data.materials.append(fmat)
    floor.name = "studio_floor"
    print("[quad_render] 地面已加（接触阴影）")

# ---- 平色背景（Class-A 纯黑 / Class-B 中性灰）：透明渲染 → 事后合成，保证背景像素精确
FLAT_BG = None
if BG_ARG not in ("", "studio", "dark"):
    _NAME2HEX = {"white": "ffffff", "gray": "ececec", "grey": "ececec", "black": "000000"}
    _h = _NAME2HEX.get(BG_ARG, BG_ARG.lstrip("#"))
    if len(_h) != 6 or any(c not in "0123456789abcdef" for c in _h):
        raise SystemExit("--bg 只接受 studio/white/gray/black 或 6 位十六进制，收到：%s" % BG_ARG)
    FLAT_BG = tuple(int(_h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    for _ob in list(bpy.data.objects):
        if _ob.name.startswith("studio_floor"):
            bpy.data.objects.remove(_ob, do_unlink=True)
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = "RGBA"
    print("[quad_render] 平色背景 #%s（透明渲染 → 事后合成，无地面阴影）" % _h)

cam_data = bpy.data.cameras.new("C")
cam = bpy.data.objects.new("C", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
cam_data.lens = 60
# 近摄裁剪面：默认 clip_start=0.1 m ⇒ 单器官特写（相机距 3–8 cm）会把主体整个裁掉
cam_data.clip_start = 0.001
cam_data.clip_end = 1000.0
cam_data.dof.use_dof = True
cam_data.dof.aperture_fstop = FSTOP


def look_at(loc, target):
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()


def cluster(frac_lo, frac_hi):
    """按叶层高度取一簇叶中心（用于特写对准）。"""
    sel = [p for p in leaf_pts if y_lo + (y_hi - y_lo) * frac_lo <= p.z <= y_lo + (y_hi - y_lo) * frac_hi]
    if not sel:
        return ctr
    return sum(sel, Vector((0, 0, 0))) / len(sel)


def _turntable_shot(deg):
    """环绕机位：与 full 同距离/焦距，绕 Z 轴转 deg 度（0° == full 的正视方向）。"""
    cam_data.lens = 85
    half_v = (18.0 / cam_data.lens)
    d = (SIZE.z * 0.5) / max(half_v, 1e-6) * 1.06
    a = math.radians(deg)
    loc = ctr + Vector((d * 0.30 * math.cos(a) + d * 0.92 * math.sin(a),
                        d * 0.30 * math.sin(a) - d * 0.92 * math.cos(a),
                        d * 0.05))
    return loc, ctr, (3.2 if SIZE.z > 0.5 else 11.0), False


def setup_shot(name):
    """返回 (相机位置, 焦点, fstop, 是否逆光)。"""
    if name.startswith("tt:"):
        return _turntable_shot(float(name[3:]))
    if name == "full":
        # 按镜头视场算距离，保证整株（含顶端叶尖）落在画面内：
        #   d = (H/2) / tan(vfov/2)，vfov 由 36mm 传感器与镜头焦距决定；留 15% 余量
        cam_data.lens = 85
        half_v = (18.0 / cam_data.lens)          # tan(vfov/2)
        d = (SIZE.z * 0.5) / max(half_v, 1e-6) * 1.06
        loc = ctr + Vector((d * 0.30, -d * 0.92, d * 0.05))
        # 单片器官（SIZE.z < 0.5 m）时相机距仅 3–20 cm，f/3.2 的景深不足 1 mm ⇒ 收小光圈
        return loc, ctr, (3.2 if SIZE.z > 0.5 else 11.0), False
    if name == "leaf_top":
        tgt = cluster(0.80, 1.00)
        d = 0.85
        loc = tgt + Vector((d * 0.55, -d * 0.75, d * 0.10))
        cam_data.lens = 85
        return loc, tgt, 2.8, False
    if name == "leaf_close":
        # 单叶特写（Class-A 纯黑底）：取最靠镜头的一片叶，近摄填满画面
        tgt = _front_cluster(leaf_pts, 0.45, 0.75, 0.035) or cluster(0.45, 0.75)
        d = 0.16
        loc = tgt + Vector((d * 0.38, -d * 0.90, d * 0.10))
        cam_data.lens = 85
        return loc, tgt, 2.2, False
    if name == "flower_close":
        # 单花特写（Class-A 纯黑底）：取最靠镜头的一朵花（花方片 30mm 级）
        tgt = _front_cluster(flower_pts, 0.35, 0.75, 0.025) or cluster(0.35, 0.75)
        # 2026-12-12：固定 0.14 m 对 130 mm 的大花是"钻进花里"（拍出来一片糊）。
        # 按花的实际尺寸定距：直径的 3.2 倍，最小 0.14。
        try:
            _fp = flower_pts
            _ext = max(float(max(p[i] for p in _fp) - min(p[i] for p in _fp)) for i in range(3))
        except Exception:
            _ext = 0.05
        d = max(0.14, 3.2 * _ext)
        loc = tgt + Vector((d * 0.40, -d * 0.88, d * 0.14))
        cam_data.lens = 85
        return loc, tgt, 2.0, False
    if name == "leaf_mid":
        tgt = cluster(0.35, 0.65)
        d = 0.75
        loc = tgt + Vector((d * 0.80, -d * 0.55, d * 0.12))
        cam_data.lens = 85
        return loc, tgt, 2.8, False
    if name == "hero_low":
        # 仰视英雄机位（参考图构图）：站在树干旁 1.7 m 眼高，广角向上收进冠层
        tgt = Vector((ctr.x, ctr.y, lo.z + SIZE.z * 0.55))
        loc = Vector((ctr.x + SIZE.x * 0.16, ctr.y - SIZE.y * 0.30, lo.z + 1.6))
        cam_data.lens = 24
        return loc, tgt, 8.0, False
    if name == "trunk":
        # 树干特写：低机位看深纵裂/板根（古树识别特征），深景深保持纹理清晰
        tgt = Vector((ctr.x, ctr.y, lo.z + SIZE.z * 0.13))
        d = SIZE.z * 0.22
        loc = tgt + Vector((d * 0.85, -d * 1.25, -d * 0.18))
        cam_data.lens = 50
        return loc, tgt, 8.0, False
    if name == "leaf_backlit":
        tgt = cluster(0.50, 0.80)
        d = 0.80
        loc = tgt + Vector((-d * 0.45, -d * 0.80, d * 0.08))
        cam_data.lens = 100
        return loc, tgt, 3.5, True
    raise SystemExit("未知 shot：%s" % name)


def _composite_flat(path, rgb):
    """按 alpha 把渲染结果合成到平色背景（numpy，无需 PIL）。"""
    import numpy as np
    img = bpy.data.images.load(path, check_existing=False)
    try:
        img.colorspace_settings.name = "Non-Color"      # 取原始像素值，避免二次色彩转换
    except Exception:
        pass
    px = np.array(img.pixels[:], dtype=np.float32).reshape(-1, 4)
    a = px[:, 3:4]
    px[:, :3] = px[:, :3] * a + np.array(rgb, dtype=np.float32)[None, :] * (1.0 - a)
    px[:, 3] = 1.0
    img.pixels = px.ravel().tolist()
    img.file_format = "PNG"
    img.filepath_raw = path
    img.save()
    bpy.data.images.remove(img)
    print("[quad_render] 平色合成 → #%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb))


def _front_cluster(pts, frac_lo, frac_hi, radius):
    """取某高度带内最靠镜头（-Y）的一个器官，与其邻域平均 ⇒ 单花/单叶特写焦点。"""
    if not pts:
        return None
    band = [p for p in pts if y_lo + (y_hi - y_lo) * frac_lo <= p.z <= y_lo + (y_hi - y_lo) * frac_hi]
    if not band:
        band = pts
    pick = min(band, key=lambda p: p.y)
    near = [p for p in band if (p - pick).length < radius]
    return sum(near, Vector((0, 0, 0))) / len(near)


def render_one(name, path):
    loc, tgt, fstop, backlit = setup_shot(name)
    look_at(loc, tgt)
    cam_data.dof.aperture_fstop = fstop
    cam_data.dof.focus_distance = (tgt - loc).length
    # 逆光机位：把 key/rim 换到叶子后面
    if backlit:
        for o in bpy.data.objects:
            if o.name == "area_key":
                o.location = tgt + Vector((0.25, 0.95, 0.45)) * 1.2
                o.rotation_euler = (tgt - o.location).to_track_quat("-Z", "Y").to_euler()
                o.data.energy = 120.0 * (S ** 2) * LIGHT_SCALE
            if o.name == "area_rim":
                o.data.energy = 20.0 * (S ** 2) * LIGHT_SCALE
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    sc.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print("[quad_render] RENDERED %s  (%.1f s)" % (path, time.time() - t))
    if FLAT_BG is not None:
        _composite_flat(path, FLAT_BG)


if not GLB_ONLY:
    if SHOTS:
        out_dir = OUT_DIR or os.path.dirname(os.path.abspath(obj_path))
        for s in [x.strip() for x in SHOTS.split(",") if x.strip()]:
            render_one(s, os.path.join(out_dir, "%s.png" % s))
    elif TURNTABLE > 0:
        out_dir = OUT_DIR or os.path.dirname(os.path.abspath(obj_path))
        for i in range(TURNTABLE):
            deg = 360.0 * i / TURNTABLE
            render_one("tt:%g" % deg, os.path.join(out_dir, "view_%03d.png" % i))
            print("[quad_render] 机位 %d/%d  方位 %.0f°" % (i + 1, TURNTABLE, deg))
    else:
        out = OUT or os.path.join(os.path.dirname(os.path.abspath(obj_path)), "render.png")
        render_one(SHOT, out)
if SAVE_BLEND and not GLB_ONLY:
    # OBJ 导入器不带顶点色 ⇒ 属性/材质/灯光/相机必须随 .blend 保存；
    # GUI 直接开 blend 查看，OBJ/MTL 仅作引擎互换。
    blend_path = os.path.splitext(obj_path)[0] + ".blend"
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("[quad_render] 场景已保存 %s" % blend_path)
if GLB_PATH:
    # glTF GLB：原生带 COLOR_0 顶点色 + UV + 贴图（Blender/Unity/UE 直接读）。
    # 口径同 engine/blender_backend/scene_vcol.py::export_glb；OBJ 已是米制，不再缩放过轴。
    # 影棚地面只用于渲染接触阴影，交付 GLB 必须剔除（不带地面/灯/相机）。
    for _ob in list(bpy.data.objects):
        if _ob.name == "studio_floor":
            bpy.data.objects.remove(_ob, do_unlink=True)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(filepath=GLB_PATH, export_format='GLB',
                              use_selection=False, export_apply=True,
                              export_yup=True, export_materials='EXPORT',
                              export_vertex_color='MATERIAL',
                              export_cameras=False, export_lights=False)
    print("[quad_render] GLB 已保存 %s" % GLB_PATH)
print("[quad_render] 总耗时 %.1f s" % (time.time() - T0))
