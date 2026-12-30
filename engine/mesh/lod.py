#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**减面级别在链上的继承**（花瓣 → 花朵 → 花序 → 整株）。

振东 2026-11-07：「花瓣减面之后，不会自动继承到花朵以及整株装配流程……这是没有把减面继承。」

问题：旧实现只在 **payload 输出**时对"已经拼好的网格"减面 ⇒
花瓣 tab / 花朵 / 整株各自减各自的，四级的网格**不是同一份**（破坏了链上"一次生成、多处复用"）。
修法：把 `ratio` 变成**器官网格生成时的一等属性**——所有器官网格在构建时就按当前 ratio 减面，
花朵/整株直接用这些器官网格拼 ⇒ 天然继承（和花瓣缓存的复用机制一致）。

用法（引擎/工具层）：
    from engine.mesh.lod import set_ratio, apply_to
    set_ratio(float(qs.get("decimate", [1])[0]))   # 每次请求开始时设一次
    m = apply_to(m)                                # 器官网格生成后立刻调用

`apply_to` 会给网格打 `_lod_applied=True`，上层 payload 看到它就不再二次减面（避免 ratio²）。
"""
from __future__ import annotations

_RATIO = 1.0


def set_ratio(r) -> float:
    global _RATIO
    try:
        _RATIO = float(r)
    except Exception:
        _RATIO = 1.0
    _RATIO = max(0.0, min(1.0, _RATIO))
    return _RATIO


def get_ratio() -> float:
    return _RATIO


_CARD_ATTRS = ("organ_quad", "leaf_quad", "flower_quad", "petal_quad")


def apply_to(mesh):
    """按当前 ratio 对**器官网格**减面（1.0 时原样返回）。

    **卡/盒网格一律豁免**（docs/217 §9.2 N1）：α 卡与 SDF 盒的顶点靠 UV 缝重复，
    `weld_and_clean` 会把缝焊死 —— 实测 ratio 0.25 下 12 三角盒只剩 10 三角、
    UV 顶点 12→7，贴图直接错位。卡不是"可减面的高模"，它是 6/12 三角的
    最终形态，减面只会毁掉它。
    """
    r = _RATIO
    if mesh is None or r >= 0.999 or getattr(mesh, "_lod_applied", False):
        return mesh
    if any(getattr(mesh, a, None) is not None for a in _CARD_ATTRS):
        return mesh
    try:
        from engine.mesh.clean import weld_and_clean
        from engine.mesh.decimate import decimate_mesh
        m = weld_and_clean(mesh)
        m = decimate_mesh(m, ratio=r)
        # 搬**附加元数据**（fields / petal_fields / 统计用的 state 等）：
        # 花/花序的 stats 要读 petal_mesh.fields，丢了会 AttributeError
        for k, v in vars(mesh).items():
            if k not in {"positions", "faces", "normals", "albedo", "rough", "trans",
                         "sheen", "spec", "tint", "thickness", "n_verts", "n_faces",
                         "kind", "uvs", "_lod_applied"} and not hasattr(m, k):
                setattr(m, k, v)
        if getattr(mesh, "fields", None) is not None:
            m.fields = mesh.fields
        m._lod_applied = True
        try:
            print("[decimate] organ %s: tris %d → %d (ratio %.2f)" %
                  (getattr(mesh, "kind", "organ"), int(getattr(mesh, "n_faces", 0) or 0),
                   int(getattr(m, "n_faces", 0) or 0), r), flush=True)
        except Exception:
            pass
        return m
    except Exception:
        return mesh
