#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**方片叶资产导出**（可选工作流，docs/159）：preset → OBJ + MTL + RGBA 贴图 + manifest。

与 `tools/plant_export.py`（3D 网格叶 → PLY）**并行**，互不影响：
    · 叶 = α-cutout 方片（`leaf.leaf_mode="quad"`），茎/花仍是实体网格
    · 输出 OBJ/MTL 支持 UV 与贴图；PLY 不支持，所以方片叶必须走这条导出

用法:
    python3 tools/plant_export_quad.py ginkgo_biloba
    python3 tools/plant_export_quad.py ginkgo_biloba --out exports/ginkgo_quad --leaf-lod 12

产物:
    <out>/<name>.obj          顶点/uv/面（两个材质组：leaf_quad / stem）
    <out>/<name>.mtl          leaf_quad 用 map_Kd + map_d（α），stem 用纯色
    <out>/<name>_leaf.png     处理后的 RGBA 贴图（由 tools/plant_leaf_quad.py 生成）
    <out>/<name>.quad.json    manifest（数字/UV 统计/贴图元数据/约定）

退出码: 0 成功；2 生成失败。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


# 树干材质数值只写数据层（AGENTS §0-3）：从 schemas/_param_defaults.json 的
# blender.bark.* 读，导出脚本不散写颜色/金属/粗糙。MTL 无 metallic/roughness
# 标准字段，按下述映射落到 Kd/Ks/Ns；Blender 装配层 plant_env 仍按同名 stem
# 覆写 Principled 节点，两条线取同一套数值。
_DEF_PATH = os.path.join(ROOT, "schemas", "_param_defaults.json")
try:
    with open(_DEF_PATH, encoding="utf-8") as _fh:
        _DEFAULTS = json.load(_fh)
except Exception:
    _DEFAULTS = {}


def _bark(key, fallback):
    return _DEFAULTS.get("blender.bark." + key, fallback)


_BARK_BASE = [float(x) for x in _bark("base_color", [0.153, 0.081, 0.067])]
_BARK_METALLIC = float(_bark("metallic", 0.0))
_BARK_ROUGH = float(_bark("roughness", 0.882))
_BARK_NS = round((1.0 - _BARK_ROUGH) * 1000.0)
_BARK_KS = 0.0 if _BARK_METALLIC > 0.5 else 0.05


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("preset")
    ap.add_argument("--out", default=None)
    ap.add_argument("--leaf-lod", default=None,
                    help="叶预览 LOD（缺省不启用＝原样导出；显式传值才降叶面数）")
    ap.add_argument("--decimate", default=None, help="QEM 减面比例（0–1；大树导出建议 0.5–0.7）")
    ap.add_argument("--no-glb", action="store_true", help="跳过实例化 GLB 直写")
    ap.add_argument("--no-leaves", action="store_true",
                    help="只导枝干骨架（快速试形，约 1 s；叶片另行导出）")
    ap.add_argument("--tex", default=None,
                    help="RGBA 贴图（缺省取 preset 的 leaf.quad_tex）")
    ap.add_argument("--name", default=None)
    ap.add_argument("--single", default=None, choices=("leaf", "flower"),
                    help="只导**单片参考资产**（单叶 / 单花方片，局部坐标未装配；"
                         "用于 docs/00 §9.2 Class-A 纯黑底特写与贴图核对）")
    ap.add_argument("--flower-workflow", default=None, choices=("quad", "lowpoly", "blade"),
                    help="覆盖花朵工作流：quad=花方片卡；lowpoly=实体低模花。缺省读 preset")
    ap.add_argument("--leaf-mode", default=None, choices=("quad", "mesh", "blade"),
                    help="叶片工作流：quad=α 方片卡（贴图）；mesh=实体网格（顶点色）。"
                         "缺省读 preset 的 leaf.leaf_mode，再回落 mesh")
    ap.add_argument("--tier", default=None, choices=("mesh", "pom_card"),
                    help="交付档（docs/217 §9.3）：写在 manifest 与文件名，不改变几何；缺省=实际生效的花器官档")
    ap.add_argument("--organ-render", default=None, choices=("mesh", "pom_card"),
                    help="花器官档（docs/216 §14）：mesh=实体；pom_card=花心卡+视差；"
                         "sdf=包围盒+片元raymarch")
    ap.add_argument("--seed", default=None,
                    help="覆盖 preset 顶层 seed（seed 变异轮换用；不改 preset 文件）")
    ap.add_argument("--preset-json", default=None,
                    help="临时 preset JSON 路径（工作台当前场景未存盘时用；替代 presets/<name>.json）")
    a = ap.parse_args(argv)

    name = a.preset
    _suffix = "" if name.endswith("_quad") else "_quad"     # 避免 ginkgo_biloba_quad_quad
    out_dir = a.out or os.path.join("exports", name + _suffix)
    out_dir = out_dir if os.path.isabs(out_dir) else os.path.join(ROOT, out_dir)
    os.makedirs(out_dir, exist_ok=True)
    base = a.name or name

    preset_path = a.preset_json or os.path.join(ROOT, "presets", name + ".json")
    if not os.path.exists(preset_path):
        print("✗ 找不到 preset：%s" % preset_path)
        return 2

    raw_preset = {}
    try:
        with open(preset_path, encoding="utf-8") as _fh0:
            raw_preset = json.load(_fh0)
    except Exception:
        raw_preset = {}

    # 显式 CLI 优先；未指定则读 preset 的 leaf.leaf_mode；再回落 mesh（不再默认 quad 贴图卡）
    _cfg_lm = str((raw_preset.get("leaf") or {}).get("leaf_mode") or "").lower()
    _pick_lm = a.leaf_mode or _cfg_lm or "mesh"
    # blade（docs/216）：极简网格 + α 卡，材质仍走 leaf_quad
    leaf_mode = _pick_lm if _pick_lm in ("quad", "mesh", "blade") else "mesh"
    tex = ""
    tex_abs = ""
    tmeta = None
    if leaf_mode in ("quad", "blade"):
        tex = a.tex
        if not tex:
            tex = ((raw_preset.get("leaf") or {}).get("quad_tex") or "")
        if not tex:
            tex = "assets/leaf_tex/ginkgo_leaf_green.png"
        tex_abs = tex if os.path.isabs(tex) else os.path.join(ROOT, tex)
        if not os.path.exists(tex_abs):
            print("✗ 找不到贴图：%s（先用 tools/plant_leaf_quad.py 处理）" % tex)
            return 2
        from engine.leaf.quad import build_flower_quad, build_leaf_quad, load_tex_meta
        tmeta = load_tex_meta(tex_abs)
    else:
        # 单叶参考资产（--single leaf）在 mesh 模式下也会用到 build_leaf_quad
        from engine.leaf.quad import build_flower_quad, build_leaf_quad, load_tex_meta

    # ---- 单片参考资产：只导一个方片（局部坐标、未装配）----
    if a.single:
        with open(preset_path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if a.single == "leaf":
            # mesh 模式下 tmeta 没加载过：单片参考资产仍要 α 卡贴图与宽高比
            if tmeta is None:
                _t = ((raw_preset.get("leaf") or {}).get("quad_tex")
                      or "assets/leaf_tex/ginkgo_leaf_green.png")
                _ta = _t if os.path.isabs(_t) else os.path.join(ROOT, _t)
                if not os.path.exists(_ta):
                    print("✗ 找不到叶卡贴图：%s" % _t)
                    return 2
                tex_abs = _ta
                tmeta = load_tex_meta(_ta)
            lp = raw.get("leaf") or {}
            L = float(lp.get("ref_length_mm") or 0)
            lwr = float(lp.get("length_width_ratio") or 0)
            if L <= 0:
                print("✗ preset 缺 leaf.ref_length_mm，无法导出单叶参考资产")
                return 2
            part = build_leaf_quad(L, tmeta.get("aspect_h_over_w") or 1.0,
                                   width_mm=(L / lwr) if lwr > 0 else None,
                                   cross=False, planes=1,
                                   tex=os.path.relpath(tex_abs, ROOT))
            mat, suffix = "leaf_quad", "_leaf_single"
        else:
            S = float(raw.get("flower_quad_size_mm") or 0)
            frel = str(raw.get("flower_quad_tex") or "")
            fab = frel if os.path.isabs(frel) else os.path.join(ROOT, frel)
            if S <= 0 or not os.path.exists(fab):
                print("✗ preset 缺 flower_quad_size_mm / flower_quad_tex，无法导出单花参考资产")
                return 2
            ft = load_tex_meta(fab)
            _fc = str(raw.get("flower_quad_cross") or "").strip().lower() not in ("0", "false", "no", "off", "")
            part = build_flower_quad(S, ft.get("aspect_h_over_w") or 1.0,
                                     tex=os.path.relpath(fab, ROOT), cross=_fc)
            mat, suffix = "flower_quad", "_flower_single"
        P = np.asarray(part.positions, np.float64)
        F = np.asarray(part.faces, np.int64)
        UV = np.asarray(getattr(part, "uvs"), np.float64).reshape(-1, 2)
        N = np.asarray(getattr(part, "normals", np.zeros((len(P), 3))), float)
        obj_path = os.path.join(out_dir, base + suffix + ".obj")
        with open(obj_path, "w", encoding="utf-8") as fh:
            fh.write("# %s · 单片参考资产（%s，局部坐标未装配）\n" % (name, a.single))
            fh.write("# 单位: 米；+Y = 器官长轴；贴图底边 = 附着点、顶边 = 尖端\n")
            fh.write("mtllib %s.mtl\n" % base)
            fh.write("o %s%s\n" % (base, suffix))
            for (x, y, z) in P:
                fh.write("v %.6f %.6f %.6f\n" % (x / 1000.0, y / 1000.0, z / 1000.0))
            for (nx, ny, nz) in N:
                fh.write("vn %.5f %.5f %.5f\n" % (nx, ny, nz))
            for (u, w) in UV:
                fh.write("vt %.5f %.5f\n" % (float(np.clip(u, 0, 1)), float(np.clip(w, 0, 1))))
            fh.write("usemtl %s\n" % mat)
            for tri in F:
                fh.write("f %d/%d/%d %d/%d/%d %d/%d/%d\n" % (
                    tri[0] + 1, tri[0] + 1, tri[0] + 1,
                    tri[1] + 1, tri[1] + 1, tri[1] + 1,
                    tri[2] + 1, tri[2] + 1, tri[2] + 1))
        print("✓ 单片参考资产：%s（%d 顶点 / %d 面，长 %.1f mm，宽 %.1f mm）"
              % (os.path.relpath(obj_path, ROOT), len(P), len(F),
                 float(part.leaf_quad["length_mm"]) if a.single == "leaf"
                 else float(part.flower_quad["size_mm"]),
                 float(part.leaf_quad["width_mm"]) if a.single == "leaf"
                 else float(part.flower_quad["width_mm"])))
        return 0

    if a.single == "leaf" and leaf_mode not in ("quad", "blade"):
        print("✗ 单叶参考资产只支持 quad 方片；实体叶请去掉 --single")
        return 2
    # ⚠ 必须取**模块属性**：`from ... import _LAST_PARTS` 会在 import 时绑定空列表
    import tools.web_preview_server as W
    # 工作台当前场景：临时 preset JSON 里带 `__query__`（页面滑杆覆盖键，扁平 query 口径）
    _query_override = {}
    try:
        with open(preset_path, encoding="utf-8") as _fh:
            _raw_q = json.load(_fh).get("__query__") or {}
        for _k, _v in _raw_q.items():
            _query_override[_k] = _v if isinstance(_v, list) else [_v]
    except Exception:
        _raw_q = None
    qs = {"preset": [preset_path]}
    if a.seed:
        qs["seed"] = [str(a.seed)]          # 显式 query 覆盖 preset 顶层 seed
    if a.leaf_lod:                      # 缺省不启用 ⇒ 原样导出，不降叶面数
        qs["leaf_lod"] = [str(a.leaf_lod)]
    qs.update(_query_override)
    # 页面当前场景显式切了叶模式时优先（CLI > 页面 query > preset 回落）
    _q_lm = (_query_override.get("leaf_mode") or [None])[0]
    if a.leaf_mode:
        leaf_mode = a.leaf_mode
    elif _q_lm in ("quad", "mesh", "blade"):
        leaf_mode = _q_lm
    if leaf_mode == "quad":
        qs["leaf_mode"] = ["quad"]
        qs["quad_tex"] = [os.path.relpath(tex_abs, ROOT)]
    elif leaf_mode == "blade":
        qs["leaf_mode"] = ["blade"]      # 片状：几何走 blade，材质走 leaf_quad
    else:
        qs["leaf_mode"] = ["mesh"]
    if a.decimate:
        qs["decimate"] = [str(a.decimate)]
    if a.flower_workflow:
        qs["flower_workflow"] = [a.flower_workflow]
    if a.organ_render:
        qs["organ_render"] = [a.organ_render]
    if a.no_leaves:
        qs["leaves_mode"] = ["off"]
    try:
        r = W.generate_plant(qs)
    except Exception as exc:                      # noqa: BLE001
        print("✗ 生成失败：%s: %s" % (type(exc).__name__, exc))
        return 2
    parts = list(W._LAST_PARTS)
    leaf_meta = None
    for _p in parts:
        if hasattr(_p, "leaf_quad"):
            leaf_meta = _p.leaf_quad
            break

    # ---- OBJ / MTL ----
    v_lines, vt_lines, vn_lines, f_lines = [], [], [], []
    off_v = 0
    stats = {"leaf_quads": 0, "leaf_verts": 0, "other_parts": 0, "uv_leaf_min": None,
             "uv_leaf_max": None, "bottom_v_zero": 0, "top_v_one": 0,
             "flower_parts": 0, "flower_verts": 0,
             "mesh_leaves": 0, "mesh_leaf_verts": 0}
    cur_mat = [None]
    for p in parts:
        P = np.asarray(p.positions, np.float64)
        if len(P) == 0:
            continue
        is_leaf = hasattr(p, "leaf_quad")
        is_flower_card = hasattr(p, "flower_quad")
        _k = str(getattr(p, "kind", "") or "")
        if is_leaf:
            mat = "leaf_quad"          # 方片叶：贴图卡
        elif is_flower_card or _k == "flower_quad":
            mat = "flower_quad"      # quad 花卡：花贴图
        elif _k == "flower":
            mat = "flower"             # 低模 3D 花朵：无 UV，纯色 Kd
            stats["flower_parts"] += 1
            stats["flower_verts"] += len(P)
        elif _k == "leaf":
            # 装配段叶：有 UV = quad 贴图卡；无 UV = 实体网格叶（顶点色 albedo）
            mat = "leaf_quad" if getattr(p, "uvs", None) is not None else "leaf"
            if mat == "leaf":
                stats["mesh_leaves"] += 1
                stats["mesh_leaf_verts"] += len(P)
        elif _k in ("lamina", "petiole", "stipule", "stipules", "rachis"):
            mat = "leaf"               # 实体叶（含叶柄/托叶/叶轴）：无 UV，顶点色 albedo
            stats["mesh_leaves"] += 1
            stats["mesh_leaf_verts"] += len(P)
        else:
            mat = "stem"
        # **花瓣 α 卡面掩码**（docs/216 §13）：合并花朵里花瓣段走 petal_quad（贴图），
        # 花器官段继续走 flower（顶点色）。掩码长度必须与部件面数一致才启用。
        _pq = getattr(p, "petal_quad", None)
        _pqmask = None
        if _pq is None and mat != cur_mat[0]:
            f_lines.append("usemtl %s" % mat)
            cur_mat[0] = mat
        uv = getattr(p, "uvs", None)
        if uv is None:
            uv = np.zeros((len(P), 2), np.float64)
        uv = np.asarray(uv, np.float64).reshape(-1, 2)
        # 顶点色：低模 3D 花朵把引擎 albedo（线性 RGB）按 PLY 同口径编码成
        # sRGB，写进 OBJ 顶点行扩展「v x y z r g b」（Blender 导入器支持）。
        # 其余部件不写色（stem 走 MTL、leaf 走贴图），保持旧行为。
        _vcol = None
        if mat in ("flower", "leaf", "stem"):   # 2026-12-12 草本茎也写顶点色（绿），Blender --herb-stem 才能接色
            _alb = np.asarray(getattr(p, "albedo", None), np.float64)
            if not _alb.size and mat == "stem":
                # 引擎不给茎 albedo（草本茎着色在渲染层）⇒ 按草本绿常量补，避免落 0/黑
                _alb = np.tile(np.array([0.238, 0.331, 0.141], np.float64), (len(P), 1))
            if _alb.size:
                _alb = _alb.reshape(-1, _alb.shape[-1])[:, :3]
                _alb = np.clip(_alb, 0.0, 1.0)
                _vcol = np.where(_alb <= 0.0031308, _alb * 12.92,
                                 1.055 * np.power(_alb, 1.0 / 2.4) - 0.055)
        if _vcol is not None and len(_vcol) == len(P):
            for (x, y, z), (cr, cg, cb) in zip(P, _vcol):
                v_lines.append("v %.6f %.6f %.6f %.4f %.4f %.4f"
                               % (x / 1000.0, y / 1000.0, z / 1000.0, cr, cg, cb))
        else:
            for (x, y, z) in P:
                v_lines.append("v %.6f %.6f %.6f" % (x / 1000.0, y / 1000.0, z / 1000.0))  # mm → m
        _nraw = getattr(p, "normals", None)
        N = np.asarray(_nraw, float) if _nraw is not None else np.zeros((len(P), 3))
        for (nx, ny, nz) in N:
            vn_lines.append("vn %.5f %.5f %.5f" % (nx, ny, nz))
        for (u, w) in uv:
            vt_lines.append("vt %.5f %.5f" % (
                float(np.clip(u, 0, 1)), float(np.clip(w, 0, 1))))
        # 花瓣面掩码：优先用 merge 时记录的（模板口径）；装配后经过克隆/减面时
        # 面数与模板不一致 ⇒ 退化为按 UV 判定（花器官 uv 恒为 0，花瓣有真实 uv）。
        if _pq is not None:
            _fm = _pq.get("face_mask")
            if _fm is not None and len(np.asarray(_fm)) == len(np.asarray(p.faces)):
                _pqmask = np.asarray(_fm, bool)
            else:
                _uv2 = uv
                _pqmask = np.array([bool(np.abs(_uv2[_t]).max() > 1e-9)
                                    for _t in np.asarray(p.faces, np.int64)], bool)
        _faces = np.asarray(p.faces, np.int64)

        def _emit(_idxs, _mname=None):
            if len(_idxs) == 0:
                return
            nonlocal_mat = _mname
            if nonlocal_mat is not None and nonlocal_mat != cur_mat[0]:
                f_lines.append("usemtl %s" % nonlocal_mat)
                cur_mat[0] = nonlocal_mat
            for _i in _idxs:
                tri = _faces[_i]
                f_lines.append("f %d/%d/%d %d/%d/%d %d/%d/%d" % (
                    tri[0] + off_v + 1, tri[0] + off_v + 1, tri[0] + off_v + 1,
                    tri[1] + off_v + 1, tri[1] + off_v + 1, tri[1] + off_v + 1,
                    tri[2] + off_v + 1, tri[2] + off_v + 1, tri[2] + off_v + 1))

        _rgs = getattr(p, "mat_ranges", None)
        if _rgs:
            # merge 前记录的「部件 → 材质段」：花瓣 / 花心卡 / 花器官各走各的材质，
            # 不再用 UV 猜（花心卡 uv 也铺满 0..1，会被误判成花瓣）。
            # **减面/克隆后段边界会失效**（面数变了但 mat_ranges 是旧口径）⇒ 夹到
            # 当前面数，并用默认材质补齐尾巴，宁可丢组也不许 IndexError 炸导出。
            _nf = len(_faces)
            _cov = 0
            for (_a, _b, _mn) in _rgs:
                _a, _b = max(0, min(int(_a), _nf)), max(0, min(int(_b), _nf))
                if _b <= _a:
                    continue
                _emit(np.arange(_a, _b), _mn)
                _cov = max(_cov, _b)
            if _cov < _nf:
                _emit(np.arange(_cov, _nf), None)
        elif _pqmask is not None and bool(_pqmask.any()):
            _emit(np.where(~_pqmask)[0], "flower")
            _emit(np.where(_pqmask)[0], "petal_quad")
        else:
            for tri in _faces:
                f_lines.append("f %d/%d/%d %d/%d/%d %d/%d/%d" % (
                    tri[0] + off_v + 1, tri[0] + off_v + 1, tri[0] + off_v + 1,
                    tri[1] + off_v + 1, tri[1] + off_v + 1, tri[1] + off_v + 1,
                    tri[2] + off_v + 1, tri[2] + off_v + 1, tri[2] + off_v + 1))
        if is_leaf:
            stats["leaf_quads"] += 1
            stats["leaf_verts"] += len(P)
            stats["uv_leaf_min"] = float(min(uv.min(), stats["uv_leaf_min"] or uv.min()))
            stats["uv_leaf_max"] = float(max(uv.max(), stats["uv_leaf_max"] or uv.max()))
            stats["bottom_v_zero"] += int((np.abs(uv[:, 1]) < 1e-6).sum())
            stats["top_v_one"] += int((np.abs(uv[:, 1] - 1.0) < 1e-6).sum())
        else:
            stats["other_parts"] += 1
        off_v += len(P)

    obj_path = os.path.join(out_dir, base + ".obj")
    mtl_path = os.path.join(out_dir, base + ".mtl")
    png_path = ""
    if leaf_mode in ("quad", "blade"):
        png_path = os.path.join(out_dir, base + "_leaf.png")
        shutil.copyfile(tex_abs, png_path)
    # 花方片贴图（若有）：从 preset 配置读（局部 qs 不含此键）
    flower_png_name = None
    with open(preset_path, encoding="utf-8") as _fh:
        _cfg_raw = json.load(_fh)
    _fq_tex_rel = str((_cfg_raw.get("flower_quad_tex") or ""))
    if _fq_tex_rel:
        _fq_tex_abs = _fq_tex_rel if os.path.isabs(_fq_tex_rel) else os.path.join(ROOT, _fq_tex_rel)
        if os.path.exists(_fq_tex_abs):
            flower_png_name = base + "_flower.png"
            shutil.copyfile(_fq_tex_abs, os.path.join(out_dir, flower_png_name))
        else:
            print("✗ 找不到花贴图：%s（花卡只能看卡形）" % _fq_tex_rel)
    # 花瓣 α 卡（docs/216 §13）：部件带 petal_quad 时把卡拷进导出目录并挂材质
    petal_png_name = None
    _petal_tex_rel = ""
    for _pp in parts:
        _pqi = getattr(_pp, "petal_quad", None)
        if _pqi and _pqi.get("tex"):
            _petal_tex_rel = str(_pqi["tex"])
            _pqa = (_petal_tex_rel if os.path.isabs(_petal_tex_rel)
                    else os.path.join(ROOT, _petal_tex_rel))
            if os.path.exists(_pqa):
                petal_png_name = base + "_petal.png"
                shutil.copyfile(_pqa, os.path.join(out_dir, petal_png_name))
            else:
                print("✗ 找不到花瓣卡：%s（花瓣仍走顶点色）" % _petal_tex_rel)
            break

    # 花心卡（docs/216 §14）：organ_quad 部件的卡 + 高度图
    organ_png_name = None
    _organ_tex_rel = ""
    _organ_h_rel = ""
    for _pp in parts:
        _oqi = getattr(_pp, "organ_quad", None)
        if _oqi and _oqi.get("tex"):
            _organ_tex_rel = str(_oqi["tex"])
            _oq = (_organ_tex_rel if os.path.isabs(_organ_tex_rel)
                   else os.path.join(ROOT, _organ_tex_rel))
            if os.path.exists(_oq):
                organ_png_name = base + "_organ.png"
                shutil.copyfile(_oq, os.path.join(out_dir, organ_png_name))
            else:
                print("✗ 找不到花心卡：%s（花器官只剩纯色卡）" % _organ_tex_rel)
            break
    _organ_h_rel = str(((_cfg_raw.get("flower") or {}).get("organ_card_height_tex") or ""))
    organ_h_png_name = None
    if _organ_h_rel:
        _oh = _organ_h_rel if os.path.isabs(_organ_h_rel) else os.path.join(ROOT, _organ_h_rel)
        if os.path.exists(_oh):
            organ_h_png_name = base + "_organ_h.png"
            shutil.copyfile(_oh, os.path.join(out_dir, organ_h_png_name))
    # 低模 3D 花朵（flower_workflow=lowpoly）：kind="flower" 部件的 Kd 取 preset
    # flower.base_color_hsl（HSL "345,0.50,0.78"）→ RGB，不写死颜色（AGENTS §0-3）。
    import colorsys as _colorsys
    _f = _cfg_raw.get("flower") or {}
    _hsl = [float(x) for x in str(_f.get("base_color_hsl", "0,0.0,0.8")).split(",")]
    _fr, _fg, _fb = _colorsys.hls_to_rgb(_hsl[0] / 360.0, _hsl[2] if len(_hsl) > 2 else 0.8,
                                         _hsl[1] if len(_hsl) > 1 else 0.0)
    # 可选树皮 albedo 贴图（docs/30 §3.4.2）：bark_uv_map 开且贴图存在才挂；
    # 否则 stem 段维持纯数值 bark（旧行为）。UV 由引擎 sweep 生成（mesh.uvs）。
    _stem_cfg = _cfg_raw.get("stem") or {}
    _bark_on = str(_stem_cfg.get("bark_uv_map", False)).lower() in ("1", "true", "yes", "on")
    bark_png_name = None
    bark_tex_rel = str(_stem_cfg.get("bark_albedo_tex") or "")
    if _bark_on and bark_tex_rel:
        _bark_abs = bark_tex_rel if os.path.isabs(bark_tex_rel) else os.path.join(ROOT, bark_tex_rel)
        if os.path.exists(_bark_abs):
            bark_png_name = base + "_bark.png"
            shutil.copyfile(_bark_abs, os.path.join(out_dir, bark_png_name))

    with open(obj_path, "w", encoding="utf-8") as fh:
        fh.write("# %s · 方片叶工作流（docs/159）\n" % name)
        fh.write("# 单位: 米；+Y = 株高方向；贴图底边 = 叶柄附着点、顶边 = 叶尖\n")
        fh.write("mtllib %s.mtl\n" % base)
        fh.write("o %s\n" % base)
        fh.write("\n".join(v_lines) + "\n")
        fh.write("\n".join(vn_lines) + "\n")
        fh.write("\n".join(vt_lines) + "\n")
        fh.write("\n".join(f_lines) + "\n")
    # 顶点色：低模 3D 花朵的颜色直接写进上面的「v x y z r g b」扩展行（与 PLY
    # 顶点色同口径），OBJ 单文件自带；Blender 导入器不读该扩展，由
    # plant_render_quad.py 解析 OBJ 文本挂 Color Attribute。无需 sidecar 文件。

    # 实体叶 Kd 兜底：取本轮 lamina albedo 均值（线性→sRGB）；顶点色缺失时才用
    _lam = [np.asarray(p.albedo) for p in parts if str(getattr(p, "kind", "")) == "lamina"]
    _lc_srgb = None
    if _lam:
        _lc = np.vstack(_lam).mean(0)
        _lc_srgb = np.where(_lc <= 0.0031308, _lc * 12.92,
                             1.055 * np.power(_lc, 1.0 / 2.4) - 0.055)

    with open(mtl_path, "w", encoding="utf-8") as fh:
        fh.write("# 材质：方片=alpha cutout；实体叶/低模花=顶点色；茎干=bark\n")
        if leaf_mode in ("quad", "blade"):
            fh.write("newmtl leaf_quad\nKa 1.000 1.000 1.000\nKd 1.000 1.000 1.000\nKs 0.0 0.0 0.0\n"
                     "d 1.0\nillum 2\nmap_Kd %s_leaf.png\nmap_d %s_leaf.png\n"
                     "# Blender 5.x: surface_render_method='DITHERED'（旧属性 blend_method='HASHED'）,"
                     " alpha_threshold≈0.5\n"
                     % (base, base))
        if stats["mesh_leaves"]:
            _lr, _lg, _lb = (float(_lc_srgb[0]), float(_lc_srgb[1]), float(_lc_srgb[2])) \
                if _lc_srgb is not None else (0.2, 0.35, 0.15)
            fh.write("newmtl leaf\nKa 1.0 1.0 1.0\nKd %.3f %.3f %.3f\nKs 0.05 0.05 0.05\n"
                     "d 1.0\nillum 2\n# 实体叶：无贴图，渲染器接顶点色 flower_col；Kd 仅兜底\n"
                     % (_lr, _lg, _lb))
        if flower_png_name:
            fh.write("newmtl flower_quad\nKa 1.0 1.0 1.0\nKd 1.0 1.0 1.0\nKs 0.0 0.0 0.0\n"
                     "d 1.0\nillum 2\nmap_Kd %s\nmap_d %s\n"
                     "# Blender: blend_method='CLIP', alpha_threshold≈0.5\n"
                     % (flower_png_name, flower_png_name))
        if petal_png_name:
            fh.write("newmtl petal_quad\nKa 1.0 1.0 1.0\nKd 1.0 1.0 1.0\nKs 0.0 0.0 0.0\n"
                     "d 1.0\nillum 2\nmap_Kd %s\nmap_d %s\n"
                     "# Blender 5.x: surface_render_method='DITHERED'（旧属性 blend_method='HASHED'）,"
                     " alpha_threshold≈0.5\n"
                     % (petal_png_name, petal_png_name))
        if organ_png_name:
            fh.write("newmtl organ_quad\nKa 1.0 1.0 1.0\nKd 1.000 1.000 1.000\nKs 0.0 0.0 0.0\n"
                     "d 1.0\nillum 2\nmap_Kd %s\nmap_d %s\n"
                     "# Blender 5.x: surface_render_method='DITHERED'（旧属性 blend_method='HASHED'）,"
                     " alpha_threshold≈0.5；viewer 侧 POM 视差用 %s\n"
                     % (organ_png_name, organ_png_name, organ_h_png_name or "-"))
        else:
            fh.write("newmtl organ_quad\nKa 1.0 1.0 1.0\nKd 0.930 0.880 0.720\nKs 0.0 0.0 0.0\n"
                     "d 1.0\nillum 2\n# 花心卡（无卡时纯色占位）\n")
        fh.write("newmtl flower\nKa 1.0 1.0 1.0\nKd %.3f %.3f %.3f\nKs 0.05 0.05 0.05\n"
                 "d 1.0\nillum 2\n"
                 "# 低模 3D 花朵：Kd = flower.base_color_hsl（%s）转 RGB；无贴图，渲染器按材质名分支\n"
                 % (_fr, _fg, _fb, _cfg_raw.get("flower", {}).get("base_color_hsl", "")))
        _bark_map = ("map_Kd %s\n" % bark_png_name) if bark_png_name else ""
        fh.write(
            "# 树干/枝条（木栓层哑光）：数值取自 schemas/_param_defaults.json blender.bark.*\n"
            "# Principled: base_color=(%.3f, %.3f, %.3f) metallic=%.2f roughness=%.3f\n"
            "newmtl stem\nKa %.3f %.3f %.3f\nKd %.3f %.3f %.3f\nKs %.2f %.2f %.2f\n"
            "Ns %d\nillum 2\nd 1.0\n%s"
            % (_BARK_BASE[0], _BARK_BASE[1], _BARK_BASE[2], _BARK_METALLIC, _BARK_ROUGH,
               _BARK_BASE[0], _BARK_BASE[1], _BARK_BASE[2],
               _BARK_BASE[0], _BARK_BASE[1], _BARK_BASE[2],
               _BARK_KS, _BARK_KS, _BARK_KS, _BARK_NS, _bark_map))

    # **档位**（docs/217 §9.2 N2）：preset 是默认值，effective 是本次实际生效值。
    _preset_organ = str(((_cfg_raw.get("flower") or {}).get("organ_render") or "mesh")).lower()
    _eff_organ = str(((qs.get("organ_render") or [_preset_organ])[0] or _preset_organ)).lower()
    # 档位缺省链（docs/217 §9.6-2）：CLI --tier > CLI --organ-render > schemas/_tier_map.json 的 whole 槽 > preset organ_render
    _tier = str(a.tier or "")
    if not _tier:
        if a.organ_render:
            _tier = str(a.organ_render)
        else:
            try:
                _tm = json.load(io.open(os.path.join(ROOT, "schemas", "_tier_map.json"), encoding="utf-8"))
                _slots = dict(_tm.get("default") or {})
                _slots.update((_tm.get("species") or {}).get(name) or {})
                _tier = str(_slots.get("whole") or "") or _eff_organ
            except Exception:
                _tier = _eff_organ

    manifest = {
        "preset": name,
        "workflow": ("leaf-quad (docs/159)" if leaf_mode == "quad" else "leaf-mesh"),
        "leaf_mode": leaf_mode,
        "flower_workflow": (a.flower_workflow or _cfg_raw.get("flower_workflow") or "lowpoly"),
        "texture": (os.path.relpath(png_path, ROOT) if png_path else ""),
        "texture_meta": (tmeta.get("meta") and os.path.relpath(tmeta["meta"], ROOT)) if tmeta else "",
        "obj": os.path.relpath(obj_path, ROOT), "mtl": os.path.relpath(mtl_path, ROOT),
        "vertex_colors": ("v x y z r g b（实体叶/低模花 albedo，线性→sRGB 编码，随 OBJ 自带）"
                          if (stats["flower_parts"] or stats["mesh_leaves"]) else ""),
        "stats": {
            "verts": int(r["stats"]["verts"]), "tris": int(r["stats"]["tris"]),
            "n_leaves": int(r["stats"].get("n_leaves", 0)),
            "height_mm": round(float(r["stats"]["height_mm"]), 2),
            "leaf_quads": stats["leaf_quads"], "leaf_quad_verts": stats["leaf_verts"],
            "mesh_leaves": stats["mesh_leaves"], "mesh_leaf_verts": stats["mesh_leaf_verts"],
            "flower_parts": stats["flower_parts"], "flower_verts": stats["flower_verts"],
            "leaf_uv_v0_verts": stats["bottom_v_zero"], "leaf_uv_v1_verts": stats["top_v_one"],
        },
        "uv_convention": {
            "bottom_v": 0.0, "top_v": 1.0,
            "bottom_center_point": "贴图底边中点 = 叶柄附着点（叶方片局部原点 y=0）",
            "check": "leaf_uv_v0_verts == 2 × leaf_quads（每片方片底边 2 顶点）；同一数值见上",
        } if leaf_mode == "quad" else "",
        "organ_render": _eff_organ,
        "organ_render_preset": _preset_organ,
        "organ_render_effective": _eff_organ,
        "tier": _tier,
        "organ_card": {"tex": _organ_tex_rel, "height_tex": _organ_h_rel,
                       "sha1": (__import__("hashlib").sha1(
                           open(os.path.join(ROOT, _organ_tex_rel) if not os.path.isabs(_organ_tex_rel)
                                else _organ_tex_rel, "rb").read()).hexdigest()[:16]
                           if _organ_tex_rel else ""),
                       "png": organ_png_name or "", "height_png": organ_h_png_name or ""},
        "leaf_quad": leaf_meta,
        "alpha": {"mode": "cutout", "threshold_hint": 0.5,
                  "blender": "material.blend_method='CLIP'; alpha_threshold=0.5"},
        "stem_material": {
            "source": "schemas/_param_defaults.json: blender.bark.*",
            "base_color": _BARK_BASE, "metallic": _BARK_METALLIC,
            "roughness": _BARK_ROUGH,
            "mtl": {"Kd": _BARK_BASE, "Ks": _BARK_KS, "Ns": _BARK_NS},
            "bark_uv_map": _bark_on,
            "bark_albedo_tex": (os.path.relpath(os.path.join(ROOT, bark_tex_rel), ROOT)
                                if (_bark_on and bark_tex_rel) else ""),
            "bark_png": bark_png_name or "",
        },
    }

    # —— 提示词随产物落盘（docs/195 §2 强制）——
    card_prompts_rel = ""
    try:
        import plant_card_prompt as _pcp
        _payload = _pcp.build_card_prompts(name)
        _jp, _mp = _pcp.write_card_prompts(_payload, out_dir, base)
        card_prompts_rel = os.path.relpath(_jp, ROOT)
        print("  提示词    : %s / %s"
              % (card_prompts_rel, os.path.relpath(_mp, ROOT)))
    except Exception as _e:
        print("  ! 提示词落盘失败：%s（按 docs/195 §2 属产物不完整）" % _e)
    manifest["card_prompts"] = card_prompts_rel

    # **manifest 最后写**（docs/217 §9.2 N2）：实例化 GLB / 侧车在这一步之后才生成，
    # 先写会把 instancing 留成 null，档体检（O6）必挂。
    man_path = os.path.join(out_dir, base + ".quad.json")

    print("✓ 导出完成（leaf_mode=%s）" % leaf_mode)
    print("  preset    : %s（leaf_mode=%s，flower_workflow=%s）"
          % (name, leaf_mode, manifest["flower_workflow"]))
    print("  顶点/面    : %d / %d" % (manifest["stats"]["verts"], manifest["stats"]["tris"]))
    if leaf_mode == "quad":
        print("  叶        : %d 片方片（%d 顶点），高 %.1f mm"
              % (manifest["stats"]["n_leaves"], manifest["stats"]["leaf_quads"],
                 manifest["stats"]["height_mm"]))
        _planes = int((leaf_meta or {}).get("planes", 1) or 1)
        _expect = 2 * _planes * stats["leaf_quads"]
        print("  UV 校验   : 底边 v=0 顶点 %d（应 = 2 × %d 平面 × %d 片 = %d）%s；顶边 v=1 顶点 %d"
              % (stats["bottom_v_zero"], _planes, stats["leaf_quads"], _expect,
                 "✓" if stats["bottom_v_zero"] == _expect else "✗", stats["top_v_one"]))
        print("  贴图      : %s（h/w=%.4f ⇒ 叶宽=叶长/%.4f）"
              % (manifest["texture"], tmeta.get("aspect_h_over_w", 0),
                 tmeta.get("aspect_h_over_w", 0)))
    else:
        print("  叶        : %d 片实体叶（%d 顶点，顶点色），高 %.1f mm"
              % (stats["mesh_leaves"], stats["mesh_leaf_verts"], manifest["stats"]["height_mm"]))
    # **实例化 GLB 直写**（docs/216 §14）：Blender 那条 GLB 会把每朵花的几何各存一份，
    # 这条只存一朵 + EXT_mesh_gpu_instancing，并把花器官档写进材质 extras。
    if not a.no_glb:
        try:
            import subprocess as _sp
            _cmd = [sys.executable, os.path.join(ROOT, "tools", "plant_glb_export.py"),
                    name, "--out", out_dir, "--name", base]
            if a.seed:
                _cmd += ["--seed", str(a.seed)]   # GLB 与 OBJ 同 seed（否则 GLB 恒用 preset seed）
            if a.preset_json:
                # **GLB 必须与上面的 OBJ 同源**（2026-11-24 修复）：工作台导出走临时 preset
                # （带页面参数 `__query__`）。此前这里只传预设名 ⇒ 直写器固定读磁盘预设，
                # 页面怎么调，导出的 GLB 都是旧的（而 `_export_once` 优先取直写器的 GLB）。
                _cmd += ["--preset-json", preset_path]
            if a.organ_render:
                _cmd += ["--organ-render", a.organ_render]
            # 生效的花流程 / 叶模式：显式 CLI > 页面 query > preset，与上面生成 OBJ 时的 qs 一致
            _eff_fw = a.flower_workflow or str((qs.get("flower_workflow") or [""])[0] or "")
            if _eff_fw:
                _cmd += ["--flower-workflow", _eff_fw]
            if a.leaf_mode or a.preset_json:
                _cmd += ["--leaf-mode", leaf_mode]
            _r2 = _sp.run(_cmd, cwd=ROOT, capture_output=True, text=True, timeout=600)
            _line = (_r2.stdout or "").strip().splitlines()
            if _r2.returncode == 0 and _line:
                print("  " + _line[-1])
                manifest["glb_instanced"] = os.path.relpath(
                    os.path.join(out_dir, base + ".glb"), ROOT)
                _side = os.path.join(out_dir, base + "_instances.json")
                if os.path.isfile(_side):
                    try:
                        _sd = json.load(open(_side, encoding="utf-8"))
                        _nodes = _sd.get("nodes") or {}
                        _fc = _nodes.get("flower_card") or {}
                        manifest["instancing"] = {
                            "flower": int((_nodes.get("flower") or {}).get("count") or 0),
                            "flower_card": int(_fc.get("count") or 0),
                            "leaf": int((_nodes.get("leaf") or {}).get("count") or 0),
                            "residual_mm": float((_nodes.get("flower") or {}).get("residual_mm") or 0.0),
                            "sidecar": os.path.relpath(_side, ROOT),
                        }
                    except Exception as _se:
                        print("  ! 侧车读取失败：%s" % _se)
            else:
                print("  ! 实例化 GLB 未生成：%s" % ((_r2.stderr or "").strip().splitlines()[-1:] or ""))
        except Exception as _e:
            print("  ! 实例化 GLB 异常：%s" % _e)
    with open(man_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print("  OBJ/MTL   : %s / %s" % (manifest["obj"], manifest["mtl"]))
    print("  manifest  : %s" % os.path.relpath(man_path, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
