#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**整株 GLB 直写**（docs/216 §14）：花器官三档 + 花朵 GPU 实例化。

与 Blender 那条 GLB 的差别（不是替代，而是并行产物）：
  · 花朵只存一份几何，N 朵用 `EXT_mesh_gpu_instancing` 的矩阵复制
  · 花器官档（mesh / pom_card / sdf）直接决定 GLB 里的几何与材质 extras
  · 材质 `organ_quad` 带 α 卡 + 高度图（occlusion 槽承载，viewer 拿它做视差）
  · 材质回退：卡档材质 baseColor 挂 organ.png 彩色卡（原 organ_sdf 档已下线）

用法:
    python3 tools/plant_glb_export.py magnolia_denudata_blade \
        --organ-render pom_card --out exports/magnolia_denudata_blade
"""
from __future__ import annotations

import argparse
import colorsys
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
DEF = json.load(open(os.path.join(ROOT, "schemas", "_param_defaults.json"), encoding="utf-8"))


def _d(k, fb=None):
    return DEF.get(k, fb)


def _srgb(a):
    a = np.clip(np.asarray(a, np.float64), 0, 1)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(a, 1 / 2.4) - 0.055)


def _kabsch(X, Y):
    """X→Y 的刚体+均匀缩放（同序对应顶点）。"""
    cx, cy = X.mean(0), Y.mean(0)
    Xc, Yc = X - cx, Y - cy
    H = Xc.T @ Yc
    U, S, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1] *= -1
        R = Vt.T @ U.T
    s = float(np.sum(Yc * (Xc @ R.T)) / max(1e-12, np.sum(Xc * Xc)))
    t = cy - s * (R @ cx)
    M = np.eye(4)
    M[:3, :3] = s * R
    M[:3, 3] = t
    res = float(np.abs((s * (X @ R.T) + t) - Y).max())
    return M, res


def _split_prims(mesh, ranges, uv_all):
    """按材质段切 primitives，并压掉未引用顶点。

    COLOR_0 写 VEC4：RGB = 顶点色，A = flex 摆幅权重（0 锚定 → 1 最大摆动）。
    """
    P = np.asarray(mesh.positions, np.float64) / 1000.0
    N = np.asarray(mesh.normals, np.float32)
    C = _srgb(np.asarray(mesh.albedo, np.float32).reshape(len(P), -1)[:, :3])
    FL = (np.zeros(len(P), np.float32) if getattr(mesh, "flex", None) is None
          else np.asarray(mesh.flex, np.float32).reshape(-1))
    F = np.asarray(mesh.faces, np.int32)
    prims = []
    for (a, b, mn) in ranges:
        tri = F[a:b]
        if len(tri) == 0:
            continue
        used = np.unique(tri.reshape(-1))
        remap = -np.ones(len(P), np.int64)
        remap[used] = np.arange(len(used))
        rgb = (np.ones((len(used), 3)) if mn in ("petal_quad", "organ_quad", "leaf_quad", "flower_quad")
               else C[used])
        alpha = FL[used].reshape(-1, 1)
        _cc = np.concatenate([rgb, alpha], axis=1).astype(np.float32)
        attrs = {"POSITION": P[used], "NORMAL": N[used], "COLOR_0": _cc}
        attrs["TEXCOORD_0"] = np.asarray(uv_all, np.float64)[used]
        prims.append({"attrs": attrs, "indices": remap[tri].reshape(-1),
                      "material": mn})
    return prims



def _to_m(M):
    """Kabsch 在 mm 空间解出的 4×4 → 米制（GLB 顶点按 m 写）。"""
    M = np.asarray(M, np.float64).copy()
    M[0, 3] /= 1000.0
    M[1, 3] /= 1000.0
    M[2, 3] /= 1000.0
    return M


def _components(mesh):
    """按连通分量切网格（叶片/花朵这类互不相连的部件），返回 [(verts, faces), ...]。"""
    P = np.asarray(mesh.faces, np.int32)
    par = np.arange(mesh.n_verts)

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    for f in P:
        r0 = find(int(f[0]))
        for v in f[1:]:
            r = find(int(v))
            if r != r0:
                par[r] = r0
    roots = np.array([find(v) for v in range(mesh.n_verts)])
    comps = {}
    for v, rt in enumerate(roots):
        comps.setdefault(int(rt), []).append(v)
    groups = list(comps.values())
    # 面归属：按首顶点 root 分组。
    # ⚠ 旧实现每个分量都扫一遍全部面（O(分量×面)）：整株 2578 片实体叶 × 数百万面
    # ⇒ GLB 装配要 7+ 分钟（实测 98% CPU 卡死）。改成一次性按 root 排序切段。
    if len(P) == 0:
        return []
    face_root = roots[P[:, 0]]
    order = np.argsort(face_root, kind="stable")
    sorted_root = face_root[order]
    uniq, starts, counts = np.unique(sorted_root, return_index=True, return_counts=True)
    gm = -np.ones(mesh.n_verts, np.int64)
    out = []
    for rt, st, cnt in zip(uniq, starts, counts):
        vs = np.array(sorted(comps[int(rt)]), np.int64)
        gm[:] = -1
        gm[vs] = np.arange(len(vs))
        faces = P[order[st:st + cnt]]
        remap = gm[faces].reshape(-1, 3).astype(np.int32)
        out.append((vs, remap))
    out.sort(key=lambda t: -len(t[0]))
    return out


def _inst_trs(M):
    """4×4（**已是米制**）→ glTF 语义的 p / q(xyzw) / s + 矩阵。

    调用方必须先把 Kabsch 的 mm 平移 /1000（见 _to_m）。这里不再换算 ——
    早先这里又除了一次 1000，JSON 里整丛花挤在原点附近（误差 13 m）。
    """
    from engine.io.glb import _decompose
    M = np.asarray(M, np.float64).copy()
    t, q, s = _decompose(M)
    return {"p": [round(float(x), 6) for x in t],
            "q": [round(float(x), 8) for x in q],
            "s": [round(float(x), 6) for x in s],
            "matrix": [round(float(x), 8) for x in M.reshape(-1)]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--out", default=None)
    ap.add_argument("--name", default=None)
    ap.add_argument("--organ-render", default=None, choices=("mesh", "pom_card"))
    ap.add_argument("--flower-workflow", default="blade", choices=("blade", "lowpoly", "quad"))
    ap.add_argument("--leaf-mode", default=None)
    ap.add_argument("--seed", default=None,
                    help="覆盖 preset 顶层 seed（与 plant_export_quad --seed 同口径）")
    ap.add_argument("--preset-json", default=None,
                    help="工作台导出：带 __query__（页面滑杆覆盖键）的临时 preset；"
                         "给了就按它生成，而不是磁盘上的 presets/<名字>.json")
    a = ap.parse_args(argv)

    _preset_path = a.preset_json or os.path.join(ROOT, "presets", a.preset + ".json")
    raw = json.load(open(_preset_path, encoding="utf-8"))
    out_dir = a.out or os.path.join("exports", a.preset)
    out_dir = out_dir if os.path.isabs(out_dir) else os.path.join(ROOT, out_dir)
    os.makedirs(out_dir, exist_ok=True)
    base = a.name or a.preset

    qs = {"preset": [_preset_path], "flower_workflow": [a.flower_workflow]}
    if a.seed:
        qs["seed"] = [str(a.seed)]   # seed 变异轮换（GLB 必须与 OBJ 同源）
    # **与 plant_export_quad.py 同口径**（2026-11-24 修复）：工作台导出时页面参数写在临时
    # preset 的 `__query__` 里。此前这里固定读磁盘预设 ⇒ 页面怎么调，导出的 GLB 都是旧的。
    # 顺序与导出器一致：先铺页面参数，再用显式 CLI（organ-render / leaf-mode）覆盖。
    if a.preset_json:
        try:
            _raw_q = raw.get("__query__") or {}
            for _k, _v in _raw_q.items():
                qs[_k] = _v if isinstance(_v, list) else [_v]
        except Exception:
            pass
    if a.organ_render:
        qs["organ_render"] = [a.organ_render]
    if a.leaf_mode:
        qs["leaf_mode"] = [a.leaf_mode]
    elif str((raw.get("leaf") or {}).get("leaf_mode") or ""):
        qs["leaf_mode"] = [str((raw.get("leaf") or {}).get("leaf_mode"))]
    import tools.web_preview_server as W
    r = W.generate_plant(qs)
    parts = list(W._LAST_PARTS)
    fparts = list(W._LAST_FLOWER_PARTS)
    fl = next((p for p in parts if str(getattr(p, "kind", "")) == "flower"), None)
    stem = next((p for p in parts if str(getattr(p, "kind", "")) == "stem"), None)
    leaf = next((p for p in parts if str(getattr(p, "kind", "")) == "leaf"), None)
    fcards = next((p for p in parts if str(getattr(p, "kind", "")) == "flower_quad"), None)

    _tris_total = (int(r["stats"]["tris"]) if isinstance(r, dict) else
                  int(sum(getattr(p, "n_faces", 0) for p in parts)))
    images, meshes, nodes = {}, [], []
    tex_leaf = str((raw.get("leaf") or {}).get("quad_tex") or "")
    tex_petal = str((raw.get("flower") or {}).get("petal_quad_tex") or
                    (raw.get("geometry") or {}).get("petal_quad_tex") or "")
    tex_flower = str(raw.get("flower_quad_tex") or "")
    tex_organ = str((raw.get("flower") or {}).get("organ_card_tex") or "")
    tex_organ_h = str((raw.get("flower") or {}).get("organ_card_height_tex") or "")
    for key, rel in (("leaf", tex_leaf), ("petal", tex_petal),
                     ("flower", tex_flower),
                     ("organ", tex_organ), ("organ_h", tex_organ_h)):
        if rel:
            p = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
            if os.path.exists(p):
                images[key] = {"data": open(p, "rb").read()}
    materials = {
        "stem": {"name": "stem", "doubleSided": False,
                 "pbrMetallicRoughness": {
                     "baseColorFactor": [float(x) for x in _d("blender.bark.base_color",
                                                              [0.153, 0.081, 0.067])] + [1.0],
                     "metallicFactor": float(_d("blender.bark.metallic", 0.1)),
                     "roughnessFactor": float(_d("blender.bark.roughness", 0.9))}},
        "flower": {"name": "flower", "doubleSided": True,
                   "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1],
                                             "metallicFactor": 0.0, "roughnessFactor": 0.55}},
    }
    if "petal" in images:
        materials["petal_quad"] = {"name": "petal_quad", "doubleSided": True,
                                   "alphaMode": "MASK", "alphaCutoff": 0.5,
                                   "_baseColorImage": "petal",
                                   "pbrMetallicRoughness": {"metallicFactor": 0.0,
                                                             "roughnessFactor": 0.6},
                                   "extras": {"render": "dithered"}}
    if "flower" in images:
        materials["flower_quad"] = {"name": "flower_quad", "doubleSided": True,
                                   "alphaMode": "MASK", "alphaCutoff": 0.5,
                                   "_baseColorImage": "flower",
                                   "pbrMetallicRoughness": {"metallicFactor": 0.0,
                                                             "roughnessFactor": 0.6},
                                   "extras": {"render": "dithered"}}
    materials["organ_quad"] = {"name": "organ_quad", "doubleSided": True,
                               "alphaMode": "MASK", "alphaCutoff": 0.5,
                               "pbrMetallicRoughness": {"baseColorFactor": [0.95, 0.9, 0.72, 1],
                                                         "metallicFactor": 0.0,
                                                         "roughnessFactor": 0.5},
                               "extras": {"render": "dithered",
                                          "pom": {"height_tex": "organ_h",
                                                  "scale": float(_d(
                                                      "flower.coef.organ_card_pom_scale", 0.12)),
                                                  "steps": int(_d(
                                                      "flower.coef.organ_card_pom_steps", 8))}}}
    if "organ" in images:
        materials["organ_quad"]["_baseColorImage"] = "organ"
    if "organ_h" in images:
        materials["organ_quad"]["_occlusionImage"] = "organ_h"
    # ---- 茎 ----
    if stem is not None and stem.n_faces:
        m_ranges = [(0, stem.n_faces, "stem")]
        uv = getattr(stem, "uvs", None)
        uv = np.zeros((stem.n_verts, 2)) if uv is None else uv
        meshes.append({"name": "stem", "prims": _split_prims(stem, m_ranges, uv)})
        nodes.append({"name": "stem", "mesh": len(meshes) - 1})
    # ---- 叶（有 UV 的卡才带贴图材质；同形叶片自动实例化） ----
    leaf_json = None
    if leaf is not None and leaf.n_faces:
        uv = getattr(leaf, "uvs", None)
        use_card = uv is not None and "leaf" in images
        mat_name = "leaf_quad" if use_card else "leaf"
        if use_card:
            materials.setdefault("leaf_quad", {"name": "leaf_quad", "doubleSided": True,
                                               "alphaMode": "MASK", "alphaCutoff": 0.5,
                                               "_baseColorImage": "leaf",
                                               "pbrMetallicRoughness": {"metallicFactor": 0.0,
                                                                        "roughnessFactor": 0.6},
                                               "extras": {"render": "dithered"}})
        else:
            materials.setdefault("leaf", {"name": "leaf", "doubleSided": True,
                                          "pbrMetallicRoughness": {
                                              "baseColorFactor": [1, 1, 1, 1],
                                              "metallicFactor": 0.0,
                                              "roughnessFactor": 0.6}})
        comps = _components(leaf)
        same = len(comps) > 1 and all(len(c[0]) == len(comps[0][0]) for c in comps)
        leaf_mats = None
        if same:
            # **叶片实例化**：只写第一片做基线，N 片用矩阵复制（Kabsch 残差校验一致性）
            base_vs, base_f = comps[0]
            P0 = np.asarray(leaf.positions, np.float64)[base_vs]
            _uv0 = np.zeros((len(base_vs), 2)) if uv is None else np.asarray(uv)[base_vs]
            _lrgb = (np.ones((len(base_vs), 3)) if use_card else
                     _srgb(np.asarray(leaf.albedo, np.float32)[base_vs][:, :3]))
            _lfl = (np.zeros(len(base_vs), np.float32) if getattr(leaf, "flex", None) is None
                    else np.asarray(leaf.flex, np.float32).reshape(-1)[base_vs])
            _lcc = np.concatenate([_lrgb, _lfl.reshape(-1, 1)], axis=1).astype(np.float32)
            prim = {"attrs": {"POSITION": P0 / 1000.0,
                              "NORMAL": np.asarray(leaf.normals, np.float32)[base_vs],
                              "COLOR_0": _lcc,
                              "TEXCOORD_0": _uv0},
                    "indices": base_f.reshape(-1), "material": mat_name}
            leaf_mats = [np.eye(4)]
            lres = 0.0
            for vs, ff in comps[1:]:
                Y = np.asarray(leaf.positions, np.float64)[vs]
                M, r = _kabsch(P0, Y)
                lres = max(lres, r)
                leaf_mats.append(_to_m(M))
            meshes.append({"name": "leaf", "prims": [prim]})
            nodes.append({"name": "leaf", "mesh": len(meshes) - 1, "instances": leaf_mats})
            leaf_json = {"mesh": "leaf", "count": len(leaf_mats),
                         "base_verts": int(len(base_vs)),
                         "instances": [_inst_trs(M) for M in leaf_mats],
                         "residual_mm": round(lres, 6)}
            print("· 叶片实例化：%d 片（每片 %d 顶点，Kabsch 残差 %.4f mm）"
                  % (len(leaf_mats), len(base_vs), lres))
        else:
            uv0 = np.zeros((leaf.n_verts, 2)) if uv is None else uv
            meshes.append({"name": "leaf", "prims": _split_prims(leaf, [(0, leaf.n_faces, mat_name)], uv0)})
            nodes.append({"name": "leaf", "mesh": len(meshes) - 1})
    # ---- 花 ----
    n_inst = 0
    inst_err = 0.0
    flower_mats = []
    if fl is not None and fl.n_faces and fparts:
        # **只写一朵**（实例化基线）：合并后的 fl 含全部朵，直接写就白写实例
        base_fl = fparts[0]
        ranges = getattr(base_fl, "mat_ranges", None) or [(0, base_fl.n_faces, "flower")]
        uv = getattr(base_fl, "uvs", None)
        uv = np.zeros((base_fl.n_verts, 2)) if uv is None else uv
        meshes.append({"name": "flower", "prims": _split_prims(base_fl, ranges, uv)})
        base_p = np.asarray(base_fl.positions, np.float64)
        mats = [np.eye(4)]
        for q in fparts[1:]:
            Y = np.asarray(q.positions, np.float64)
            if Y.shape == base_p.shape:
                M, res = _kabsch(base_p, Y)
                inst_err = max(inst_err, res)
                # Kabsch 在 **mm 空间** 解（positions 原样），但 GLB 几何按 m 写
                # （_split_prims 里 /1000）⇒ 平移必须同步 /1000，否则整丛花飞到 13 m 高
                mats.append(_to_m(M))
        n_inst = len(mats)
        flower_mats = list(mats)
        nodes.append({"name": "flower", "mesh": len(meshes) - 1, "instances": mats})
    # ---- 方片花卡 ----
    if fcards is not None and fcards.n_faces:
        uv = getattr(fcards, "uvs", None)
        if uv is not None and "flower" in images:
            meshes.append({"name": "flower_card",
                           "prims": _split_prims(fcards, [(0, fcards.n_faces, "flower_quad")], uv)})
            nodes.append({"name": "flower_card", "mesh": len(meshes) - 1})

    # ---- 实例侧车 JSON：生长点（位置 / 朝向 / 缩放）以数据导出，加载端按数据摆放 ----
    inst_payload = {
        "version": 1,
        "asset": base,
        "units": "m",
        "convention": "row-major 4x4, column vectors: p' = M @ [x,y,z,1]",
        "organ_render": (a.organ_render or "mesh"),
        "tris": _tris_total,
        "nodes": {},
    }
    if flower_mats:
        inst_payload["nodes"]["flower"] = {
            "mesh": "flower", "count": n_inst,
            "instances": [_inst_trs(M) for M in flower_mats],
            "residual_mm": round(inst_err, 6),
        }
    if leaf_json:
        inst_payload["nodes"]["leaf"] = leaf_json
    if fcards is not None and fcards.n_faces:
        inst_payload["nodes"]["flower_card"] = {
            "mesh": "flower_card", "count": int(fcards.n_faces // 2),
            "instances": [], "residual_mm": 0.0,
        }
    inst_path = os.path.join(out_dir, base + "_instances.json")
    with open(inst_path, "w", encoding="utf-8") as f:
        json.dump(inst_payload, f, ensure_ascii=False, indent=1)
    print("✓ 实例侧车 %s  节点 %s" % (os.path.relpath(inst_path, ROOT),
                                     ", ".join("%s×%d" % (k, v["count"]) for k, v in
                                               inst_payload["nodes"].items())))

    glb_path = os.path.join(out_dir, base + ".glb")
    info = write_glb(glb_path, meshes=meshes, materials=materials, images=images,
                     nodes=nodes,
                     extras={"organ_render": (a.organ_render or "mesh"),
                             "flower_instances": n_inst,
                             "flower_instances_residual_mm": round(inst_err, 4),
                             "tris": _tris_total})
    print("✓ GLB %s  %.2f MB  节点 %d  网格 %d  材质 %d  图像 %d  花实例 %d（残差 %.4f mm）"
          % (os.path.relpath(glb_path, ROOT), info["bytes"] / 1048576.0,
             info["nodes"], info["meshes"], info["materials"], info["images"],
             n_inst, inst_err))
    return 0


if __name__ == "__main__":
    from engine.io.glb import write_glb
    sys.exit(main())
