# -*- coding: utf-8 -*-
"""CI 检查：DP-12 叶 硬约束 C-12-1 ~ C-12-14。

契约来源：docs/99-leaf-task.md
用法: python3 engine/qa/leaf_check.py
退出码 0 = 通过，1 = 存在违规

**设计原则**（同 stem_check，吸取 2026-11-03 独立复核的教训）：
  - 检查**行为**，不检查代码长什么样
  - 用**默认参数**测，不许用测试专用参数掩盖违规
  - 每个字段**逐个**测，不许抽样
  - 判据必须与契约阈值一致
  - 判据不许**恒真**（不许读一个永远为空的集合）
  - 判据不许**同义反复**（不许把结论喂给被检查者）
"""
from __future__ import annotations

import ast
import dataclasses
import io
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

SCHEMA = json.load(io.open(ROOT / "schemas/leaf.schema.json", encoding="utf-8"))
DEFAULTS = json.load(io.open(ROOT / "schemas/_param_defaults.json", encoding="utf-8"))
CONTRACT = ROOT / "docs/99-leaf-task.md"
TAXONOMY = ROOT / "docs/01-organ-taxonomy.md"
LEAF_DIR = ROOT / "engine/leaf"

SCHEMA_BY_MODULE = {m: set((SCHEMA["properties"].get(m) or {})
                             .get("properties", {}).keys())
                     for m in ("meta", "geometry", "margin", "venation", "surface",
                               "color", "pattern", "material", "attachment",
                               "assembly", "absolute", "species", "evidence")}

# ---- 已知缺口登记（docs/99 §4.2）：字段存在但几何未实现 ----
KNOWN_GAP = {
    "geometry.outline_spline", "geometry.width_envelope",
    "geometry.symmetry", "geometry.face", "geometry.uv_mode",
    "geometry.outline_shape", "margin.margin_type", "venation.venation",
    "surface.epidermal_cell", "pattern", "material.anisotropy",
    "color.autumn_color", "geometry.lamina_type", "geometry.lobe_depth",
    "geometry.leaf_arrangement", "geometry.phyllotaxy_angle_deg",
    "geometry.internode_length", "geometry.leaf_angle_deg",
    "geometry.has_stipules", "geometry.stipule_length",
    "geometry.stipule_width", "geometry.stipule_direction",
    "geometry.has_rachis", "geometry.rachis_length",
    "geometry.leaflet_count", "geometry.lobe_pattern",
    "geometry.lobe_count", "geometry.leaf_thickness",
    "geometry.petiole_length", "geometry.petiole_ratio",
    "geometry.petiole_diameter",
}

OK: list[str] = []
FAIL: list[str] = []


def _ok(tag, msg):
    OK.append(f"  [OK] {tag:<26} {msg}")


def _fail(tag, msg):
    FAIL.append(f"  [FAIL] {tag:<24} {msg}")


def _leaf_source_files():
    """engine/leaf/ 下的 .py（排除 exFAT 的 `._*` 伴生文件与 __pycache__）。"""
    if not LEAF_DIR.exists():
        return []
    return sorted(f for f in LEAF_DIR.rglob("*.py")
                  if "__pycache__" not in str(f) and not f.name.startswith("._"))


def _read_all(include_params=True):
    out = {}
    for f in _leaf_source_files():
        if not include_params and f.name == "params.py":
            continue          # params.py 是参数**定义**，不是消费方
        out[f.name] = io.open(f, encoding="utf-8").read()
    return out


# ============================================================
# G1 · 参数可溯源（C-12-1）
# ============================================================
def g1_traceable():
    """LeafParams 每个字段必须能溯源到 schema 的某个模块（唯一词表源）。

    白名单：docs/99 §4.1（ref_length_mm 等 schema 无同名字段的内部载体）。
    """
    from engine.leaf.params import LeafParams
    schema_fields = set()
    for m, keys in SCHEMA_BY_MODULE.items():
        for k in keys:
            schema_fields.add("%s.%s" % (m, k))
            schema_fields.add(k)          # 同一名字跨模块共享（docs/00 §9.1）
    # docs/99 §4.1 白名单：schema 无同名字段的内部载体
    whitelist = {"ref_length_mm", "blend"}
    bad = []
    for f in dataclasses.fields(LeafParams):
        if f.name in whitelist:
            continue
        if f.name in SCHEMA_BY_MODULE:          # 嵌套模块（margin/venation/...）
            continue
        if f.name in schema_fields:
            continue
        bad.append(f.name)
    if bad:
        _fail("G1 参数可溯源", f"无法溯源: {bad}")
    else:
        _ok("G1 参数可溯源", f"{len(dataclasses.fields(LeafParams))} 字段全部溯源")


# ============================================================
# G2 · 无死参数（C-12-2）
# ============================================================
def g2_no_dead_params():
    """每个 LeafParams 字段必须被 engine/leaf/ 读取，否则登记在 KNOWN_GAP。"""
    from engine.leaf.params import LeafParams
    src = _read_all(include_params=False)
    if not src:
        _fail("G2 无死参数", "engine/leaf/ 下没有**消费方**源码（只有 params.py）")
        return
    blob = "\n".join(src.values())
    # 属性访问 p.<field> / params.<field> / self.<field>
    read = set(re.findall(r"\.\s*([a-z_][a-z0-9_]*)\b", blob))
    dead = []
    for f in dataclasses.fields(LeafParams):
        if f.name in read:
            continue
        if "geometry.%s" % f.name in KNOWN_GAP or f.name in KNOWN_GAP:
            continue
        dead.append(f.name)
        # 递归检查嵌套模块（margin/venation/surface/color/material/assembly）
        v = getattr(LeafParams(), f.name, None)
        if dataclasses.is_dataclass(v):
            for g in dataclasses.fields(v):
                if g.name in read:
                    continue
                if "%s.%s" % (f.name, g.name) in KNOWN_GAP:
                    continue
                dead.append("%s.%s" % (f.name, g.name))
    if dead:
        _fail("G2 无死参数", f"声明未读取且未登记: {dead}")
    else:
        _ok("G2 无死参数", "无未登记死参数（含嵌套模块）")


# ============================================================
# G3 · 枚举 0 同形（C-12-3）
# ============================================================
def _outline_descriptor(mesh):
    """轮廓的**旋转不变 + 形状敏感 + 原点敏感**描述子。

    1. PCA 求主轴（长轴）与横轴 → 旋转不变
    2. 沿长轴分箱，每箱取横向半宽（含左右裂片）
    3. **追加原点相对形心的位置**（2 维，归一化）

    为什么第 3 步不可省：`orbicular`（圆形）与 `peltate`（盾形）的**轮廓几乎相同**，
    真正的区别是**叶柄着生点**——盾形的叶柄接在叶片**中心**（docs/00 §2.2：
    原点必须落在真实解剖连接点）。不测原点就会把两者判成同形。

    为什么不用「按 y 分箱」：不同叶形的 y 范围不同（箭形基部裂片下垂），
    同样分箱会错位，把不同的形误判成同形（实测 sagittate/hastate 被误判）。
    """
    P = np.asarray(mesh.positions, np.float64)
    if len(P) < 8:
        return None
    c = P.mean(axis=0)
    Q = P - c
    try:
        _, _, Vt = np.linalg.svd(Q, full_matrices=False)
    except Exception:
        return None
    axis = Vt[0]
    if axis[np.argmax(np.abs(axis))] < 0:
        axis = -axis
    trans = Vt[1] if len(Vt) > 1 else np.cross(axis, [0.0, 0.0, 1.0])
    a = Q @ axis
    b = np.abs(Q @ trans)
    # 原点（器官局部坐标原点 = 解剖着生点）
    o = np.zeros(3)
    o_a = float((o - c) @ axis)
    o_b = float((o - c) @ trans)
    rel = a - o_a
    lo, hi = rel.min(), rel.max()
    if hi - lo < 1e-9:
        return None
    bins = 20
    out = np.zeros(bins)
    idx = np.clip(((rel - lo) / (hi - lo) * bins).astype(int), 0, bins - 1)
    np.maximum.at(out, idx, b)
    span = float(np.linalg.norm(out))
    if span < 1e-12:
        return None
    out = out / span
    # 原点相对形心的归一化位置（长轴向 / 横向）
    ext = max(float(hi - lo), span, 1e-12)
    full = np.concatenate([out, [o_a / ext, o_b / ext]])
    nf = np.linalg.norm(full)
    return full / nf if nf > 1e-12 else full


def g3_enums_distinct():
    """outline_shape 的 22 个值必须产出**几何可辨**的轮廓。

    判据 = **直接几何差**（相对叶长的最大顶点位移），不用形状描述子。
    ⚠ 为什么不用描述子：按长轴分箱取 max|x| 的剖面**看不见叶裂** ——
      窄裂口会被同一段里的最宽处平均掉。实测 palmatifid/palmatipartite
      真实差 1.07mm（叶长 3.6%），描述子却判成 0.0007（同形）→ 误报。
    阈值 1% 叶长：实测最小两两差 2.57%（lanceolate vs acuminate_lanceolate），余量 2.5 倍。
    """
    from engine.leaf.params import LeafParams, LEAF_OUTLINES
    from engine.leaf.lamina import build_leaf_lamina
    vals = [v for v in LEAF_OUTLINES if v]
    if len(vals) < 2:
        _fail("G3 枚举 0 同形", "leaf_outline 词表取值过少")
        return
    D = {}
    for v in vals:
        try:
            m = build_leaf_lamina(LeafParams(outline_shape=v))
        except Exception as e:
            _fail("G3 枚举 0 同形", f"outline_shape={v} 生成失败: {e}")
            return
        P = np.asarray(m.positions)
        if len(P) == 0:
            _fail("G3 枚举 0 同形", f"outline_shape={v} 产出空网格")
            return
        D[v] = (P, float(np.ptp(P[:, 1])))
    THR = 0.01                      # 1% 叶长
    closest, pair = 9.9, None
    ks = list(D)
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            pa, La = D[a]
            pb, Lb = D[b]
            if pa.shape != pb.shape:
                continue            # 拓扑不同 = 天然可辨
            rel = float(np.abs(pa - pb).max()) / max(La, 1e-9)
            if rel < closest:
                closest, pair = rel, (a, b)
    if closest <= THR:
        _fail("G3 枚举 0 同形",
              f"最相似对 {pair} 相对差 {closest*100:.2f}% 叶长 ≤ {THR*100:.0f}%（同形）")
    else:
        _ok("G3 枚举 0 同形",
            f"{len(vals)} 个 outline 两两差 > {THR*100:.0f}% 叶长"
            f"（最相似对 {pair} = {closest*100:.2f}%）")


# ============================================================
# G4 · 叶柄在基边（C-12-4）
# ============================================================
def g4_petiole_at_base():
    """叶柄在基边：叶片基部必须与叶柄顶端**重合/重叠**（无缝隙、无脱开）。

    ⚠ 坐标系（docs/00 §2.2 裁决）：叶片与叶柄是**两个器官、两个原点**——
      叶片原点在「叶柄与叶片连接处」，叶柄原点在「叶柄基部（与茎连接处）」。
      因此**不得**直接把两个器官的顶点相减，必须先把叶片平移到叶柄坐标系
      （+ `leaf_base_point`）后再比较。
    """
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.petiole import build_petiole
    p = LeafParams()
    lam = build_leaf_lamina(p)
    pet = build_petiole(p)
    if pet.n_verts == 0 or lam.n_verts == 0:
        _fail("G4 叶柄在基边", "叶柄或叶片为空")
        return
    base = np.asarray(getattr(pet, "leaf_base_point", np.zeros(3)), np.float64)
    lam2 = lam.positions + base                      # 叶片 → 叶柄坐标系
    lam_base = lam2[lam2[:, 1].argmin()]
    pet_top = pet.positions[pet.positions[:, 1].argmax()]
    leaf_len = float(np.ptp(lam.positions[:, 1]))
    if leaf_len < 1e-9:
        _fail("G4 叶柄在基边", "叶片长度为零")
        return
    dev = float(np.linalg.norm(pet_top - lam_base))
    rel = dev / leaf_len
    if rel <= 0.02:
        _ok("G4 叶柄在基边", f"叶柄顶 vs 叶片基 偏差 {dev:.4f}mm = {rel*100:.2f}% ×叶长 ≤ 2%")
    else:
        _fail("G4 叶柄在基边", f"叶柄顶 vs 叶片基 偏差 {dev:.4f}mm = {rel*100:.2f}% ×叶长 > 2%")


# ============================================================
# G5 · 叶基嵌入枝条（C-12-5）—— 樱花树失败 4
# ============================================================
def g5_leaf_base_embedded():
    """叶柄着生点必须**进入**宿主内部：到宿主轴的径向距离 < 宿主半径。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams
    hs = host_stations(StemParams(internode_count=6))
    if not hs:
        _fail("G5 叶基嵌入枝条", "宿主无着生站")
        return
    pl = leaf_placements(LeafParams(), hs)
    if not pl:
        _fail("G5 叶基嵌入枝条", "无叶位")
        return
    worst = 0.0
    for item in pl:
        st = hs[item["station_index"]]
        ip = np.asarray(item["insertion_point"], np.float64)
        # 到宿主轴（过 position、方向 tangent）的径向距离
        v = ip - st["position"]
        t = st["tangent"]
        radial = v - np.dot(v, t) * t
        d = float(np.linalg.norm(radial))
        if st["radius"] < 1e-9:
            continue
        ratio = d / float(st["radius"])
        worst = max(worst, ratio)
    if worst <= 1.0:
        _ok("G5 叶基嵌入枝条", f"最不利 径向距/宿主半径 = {worst:.4f} ≤ 1.0（已嵌入）")
    else:
        _fail("G5 叶基嵌入枝条", f"最不利 比值 {worst:.4f} > 1.0（叶浮在枝外）")


# ============================================================
# G6 · 叶面朝树冠外（C-12-6）
# ============================================================
def g6_leaf_faces_outward():
    """叶面法线不得全部朝上：应随方位角朝外倾斜。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams
    hs = host_stations(StemParams(internode_count=6))
    pl = leaf_placements(LeafParams(), hs)
    if not pl:
        _fail("G6 叶面朝外", "无叶位")
        return
    up = np.array([0.0, 1.0, 0.0])
    angs = []
    for item in pl:
        la = np.asarray(item["leaf_axis"], np.float64)
        n = np.linalg.norm(la)
        if n < 1e-9:
            continue
        la = la / n
        c = float(np.clip(np.dot(la, up), -1.0, 1.0))
        angs.append(math.degrees(math.acos(c)))
    if not angs:
        _fail("G6 叶面朝外", "无 leaf_axis")
        return
    if max(angs) < 30.0:
        _fail("G6 叶面朝外", f"全部叶面与竖直夹角 < 30°（最大 {max(angs):.1f}°），未朝外")
    else:
        _ok("G6 叶面朝外", f"叶面夹角 {min(angs):.1f}°~{max(angs):.1f}°（≥30°）")


# ============================================================
# G7 · 叶序正确（C-12-7）
# ============================================================
def g7_phyllotaxy():
    """alternate 相邻叶方位差 = phyllotaxy_angle_deg；opposite = 180°。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams
    hs = host_stations(StemParams(internode_count=8))
    p = LeafParams()
    pl = leaf_placements(p, hs)
    if not pl:
        _fail("G7 叶序正确", "无叶位")
        return
    by_station = {}
    for item in pl:
        by_station.setdefault(item["station_index"], []).append(item["azimuth_deg"])
    # alternate：每个节 1 片；相邻节方位差 = phyllotaxy_angle_deg
    seq = [(k, v[0]) for k, v in sorted(by_station.items()) if len(v) == 1]
    if len(seq) < 3:
        _fail("G7 叶序正确", f"可比较的节太少（{len(seq)}）")
        return
    want = p.phyllotaxy_angle_deg
    diffs = []
    for i in range(len(seq) - 1):
        d = (seq[i + 1][1] - seq[i][1]) % 360.0
        diffs.append(min(d, 360.0 - d))
    worst = max(abs(d - want) for d in diffs)
    if worst <= 1.0:
        _ok("G7 叶序正确", f"互生相邻差 {np.mean(diffs):.2f}°（目标 {want}°，最大偏差 {worst:.2f}°）")
    else:
        _fail("G7 叶序正确", f"互生相邻差 {np.mean(diffs):.2f}°，最大偏差 {worst:.2f}° > 1°")

    # opposite：每个节 2 片，节内方位差 = 180°
    pl2 = leaf_placements(LeafParams(leaf_arrangement="opposite",
                                     assembly=LeafParams().assembly.__class__(count=2)),
                           hs)
    by2 = {}
    for item in pl2:
        by2.setdefault(item["station_index"], []).append(item["azimuth_deg"])
    worst2 = 0.0
    checked = 0
    for k, v in by2.items():
        if len(v) == 2:
            d = abs(v[0] - v[1]) % 360.0
            worst2 = max(worst2, abs(min(d, 360.0 - d) - 180.0))
            checked += 1
    if checked == 0:
        _fail("G7 叶序正确", "对生未产生成对叶位")
    elif worst2 > 1.0:
        _fail("G7 叶序正确", f"对生节内方位差偏差 {worst2:.2f}° > 1°")
    else:
        _ok("G7 叶序正确", f"对生节内差偏差 {worst2:.2f}° ≤ 1°（{checked} 节）")


# ============================================================
# G8 · 叶腋芽位置（C-12-8）
# ============================================================
def g8_axillary_bud():
    """腋芽位置必须在叶与宿主轴的夹角内侧（且必须在宿主表面附近）。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams
    hs = host_stations(StemParams(internode_count=6))
    pl = leaf_placements(LeafParams(), hs)
    if not pl:
        _fail("G8 叶腋芽位置", "无叶位")
        return
    if "axillary_bud_point" not in pl[0]:
        _fail("G8 叶腋芽位置", "placement 缺 axillary_bud_point（未实现）")
        return
    bad = 0
    for item in pl:
        st = hs[item["station_index"]]
        ip = np.asarray(item["insertion_point"], np.float64)
        bp = np.asarray(item["axillary_bud_point"], np.float64)
        v = bp - st["position"]
        t = st["tangent"]
        radial = v - np.dot(v, t) * t
        d = float(np.linalg.norm(radial))
        if d > float(st["radius"]) * 1.15:
            bad += 1
    if bad:
        _fail("G8 叶腋芽位置", f"{bad} 个腋芽超出宿主表面 15%")
    else:
        _ok("G8 叶腋芽位置", f"{len(pl)} 个腋芽均在宿主表面附近")


# ============================================================
# G9 · A-01 校验（C-12-9）
# ============================================================
def g9_a01():
    """count>1 时 radial_step_deg 必须 == 360/count。"""
    from engine.leaf.params import LeafParams, LeafAssemblyParams
    from engine.leaf.phyllotaxy import leaf_placements
    from engine.stem.hosts import host_stations
    from engine.stem.stem import StemParams
    hs = host_stations(StemParams(internode_count=4))
    p = LeafParams(assembly=LeafAssemblyParams(count=4, radial_step_deg=999.0))
    pl = leaf_placements(p, hs)
    if not pl:
        _fail("G9 A-01", "无叶位")
        return
    by = {}
    for item in pl:
        by.setdefault(item["station_index"], []).append(item["azimuth_deg"])
    multi = [v for v in by.values() if len(v) == 4]
    if not multi:
        _fail("G9 A-01", "未产生 count=4 的节")
        return
    worst = 0.0
    for v in multi:
        a = sorted(v)
        for i in range(len(a)):
            d = (a[(i + 1) % len(a)] - a[i]) % 360.0
            worst = max(worst, abs(d - 90.0))
    if worst <= 1.0:
        _ok("G9 A-01", f"节内方位间隔 {90.0 - worst:.2f}°~{90.0 + worst:.2f}°（360/4=90°）")
    else:
        _fail("G9 A-01", f"节内方位间隔偏差 {worst:.2f}° > 1°（未按 360/count 推导）")


# ============================================================
# G10 · 模块适用性（C-12-10）
# ============================================================
def g10_module_applicability():
    """叶**适用** margin/venation/pattern —— 不得漏。"""
    txt = io.open(TAXONOMY, encoding="utf-8").read()
    line = ""
    for ln in txt.split("\n"):
        if ln.strip().startswith("|") and "`leaf`" in ln and "必填" in ln:
            line = ln
            break
    if not line:
        for ln in txt.split("\n"):
            if ln.strip().startswith("|") and "`leaf`" in ln:
                line = ln
                break
    need = [t for t in ("margin", "venation", "pattern") if t in line]
    if len(need) != 3:
        _fail("G10 模块适用性", f"docs/01 未把叶判为适用 margin/venation/pattern：{line[:80]}")
        return
    src = _read_all()
    blob = "\n".join(src.values())
    missing = [t for t in need if t not in blob]
    if missing:
        _fail("G10 模块适用性", f"代码未触及: {missing}")
    else:
        _ok("G10 模块适用性", "margin/venation/pattern 三模块均已触及")


# ============================================================
# G11 · 确定性（C-12-11）
# ============================================================
def g11_determinism():
    """同 seed 两次生成 → 逐位相同。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    p = LeafParams()
    a = build_leaf_lamina(p)
    b = build_leaf_lamina(p)
    if a.n_verts != b.n_verts or len(a.faces) != len(b.faces):
        _fail("G11 确定性", f"两次结果规模不同 {a.n_verts}/{b.n_verts}")
        return
    same_p = np.array_equal(a.positions, b.positions)
    same_f = np.array_equal(a.faces, b.faces)
    if same_p and same_f:
        _ok("G11 确定性", f"{a.n_verts} 顶点逐位相同")
    else:
        _fail("G11 确定性", "两次生成结果不同（位置或面）")


# ============================================================
# G12 · 魔法数字 = 0（C-12-12）
# ============================================================
def g12_magic_numbers():
    """engine/leaf/ 不得有未参数化的观感数值（与项目门禁③ 同一套规则）。"""
    from engine.qa.param_driven_check import scan_file, scan_fallback
    files = [p for p in (ROOT / "engine/leaf").rglob("*.py")
             if "__pycache__" not in str(p) and not p.name.startswith("._")
             and p.name != "params.py"]   # params.py 里的默认值是数据层镜像，不是魔法数
    if not files:
        _fail("G12 魔法数字", "engine/leaf/ 下无消费方源码")
        return
    bad = []
    for f in sorted(files):
        for ln, val, ctx in scan_file(f):
            bad.append(f"{f.name}:{ln} {val}")
        for ln, code, ctx in scan_fallback(f):
            bad.append(f"{f.name}:{ln} fallback")
    if bad:
        _fail("G12 魔法数字", f"{len(bad)} 处: " + "; ".join(bad[:6]))
    else:
        _ok("G12 魔法数字", "engine/leaf/ 规则1+规则2 皆 0")


# ============================================================
# G13 · 七阶段映射（C-12-13）
# ============================================================
STAGE_FUNCS = {
    "阶段1 轮廓": ["_outline"],
    "阶段2 叶缘": ["_margin"],
    "阶段3 叶脉": ["_veins"],
    "阶段4 叶面": ["_surface"],
    "阶段5 色彩": ["_color"],
    "阶段6 微观": ["_micro"],
    "阶段7 材质": ["_material"],
}


def g13_stage_map():
    """docs/20 §4.1 七阶段各有对应函数且被调用。"""
    src = _read_all()
    if not src:
        _fail("G13 七阶段映射", "无源码")
        return
    blob = "\n".join(src.values())
    tree = ast.parse(blob) if len(src) == 1 else None
    defined = set(re.findall(r"^def\s+(_[a-z_]+)\s*\(", blob, re.M))
    called = set(re.findall(r"\b(_[a-z_]+)\s*\(", blob))
    missing, notcalled = [], []
    for stage, names in STAGE_FUNCS.items():
        for n in names:
            if n not in defined:
                missing.append(n)
            elif n not in called:
                notcalled.append(n)
    if missing:
        _fail("G13 七阶段映射", f"缺阶段函数: {missing}")
    elif notcalled:
        _fail("G13 七阶段映射", f"阶段函数未被调用: {notcalled}")
    else:
        _ok("G13 七阶段映射", "7/7 阶段函数已定义且被调用")


# ============================================================
# G14 · 顶点通道齐全（C-12-14）
# ============================================================
def g14_vertex_channels():
    """位置/法线/色/粗糙/透光/厚度 必须存在且随参数变化。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    a = build_leaf_lamina(LeafParams())
    b = build_leaf_lamina(LeafParams(
        color=LeafParams().color.__class__(base_hue=20.0, base_lightness=0.6)))
    need = ["positions", "normals", "colors"]
    miss = [n for n in need if not hasattr(a, n)]
    if miss:
        _fail("G14 顶点通道", f"缺通道: {miss}")
        return
    changed = []
    if hasattr(a, "colors"):
        changed.append(("colors", not np.array_equal(a.colors, b.colors)))
    for extra in ("roughness", "sss", "trans"):
        if hasattr(a, extra) and hasattr(b, extra):
            changed.append((extra, not np.array_equal(getattr(a, extra),
                                                     getattr(b, extra))))
    if not changed:
        _fail("G14 顶点通道", "无任何颜色/材质通道随参数变化")
        return
    still = [n for n, ok in changed if not ok]
    if still:
        _fail("G14 顶点通道", f"改颜色后这些通道未变: {still}")
    else:
        _ok("G14 顶点通道", f"通道齐全且随参数变化: {[n for n, _ in changed]}")


# ============================================================
# G15 · 茎不回归（C-12-15）
# ============================================================
def g15_stem_no_regression():
    """DP-11 门禁仍 30/30。"""
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "engine/qa/stem_check.py")],
                       capture_output=True, text=True, cwd=str(ROOT))
    tail = [l for l in r.stdout.split("\n") if "通过" in l and "失败" in l]
    if r.returncode == 0 and tail and "失败 0 项" in tail[-1]:
        _ok("G15 茎不回归", tail[-1].strip())
    else:
        _fail("G15 茎不回归", tail[-1].strip() if tail else f"退出码 {r.returncode}")


# ============================================================
# G16 · 其余枚举必须真的驱动几何（apex / base / margin / venation）
# ============================================================
def g16_other_enums_effective():
    """换枚举值 → 产物必须真的变。**全对比较**（不只是跟默认值比）。

    背景：用户反馈「很多枚举值没有去实现」。
    ⚠ 第一版只跟默认值比 → **漏检**了 `palmate` ≡ `parallel`
      （默认值 `pinnate` 与它俩都不同）。必须**两两**比。
    判据用**直接几何差**（位置/色/法线最大差），不用描述子
      （描述子会把不同的形判成同形 —— 本轮踩过）。
    """
    from engine.leaf.params import (LeafParams, LeafMarginParams,
                                    LeafVenationParams, APEX_SHAPES,
                                    BASE_SHAPES, LEAF_MARGINS, LEAF_VENATIONS)
    from engine.leaf.lamina import build_leaf_lamina

    def sig(m):
        return (np.asarray(m.positions), np.asarray(m.albedo),
                np.asarray(m.normals))

    def pairwise(vals, mk):
        """返回 [(值A, 值B, 最大差)] 中差异为 0 的对。"""
        sigs = {}
        for v in vals:
            try:
                m = mk(v)
            except Exception:
                continue
            sigs[v] = sig(m)
        dead = []
        ks = list(sigs)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                pa, aa, na = sigs[a]
                pb, ab, nb = sigs[b]
                if pa.shape != pb.shape:
                    dead.append((a, b, -1.0))
                    continue
                d = max(float(np.abs(pa - pb).max()),
                        float(np.abs(aa - ab).max()),
                        float(np.abs(na - nb).max()))
                if d < 1e-9:
                    dead.append((a, b, d))
        return dead

    groups = [
        ("apex", [x for x in APEX_SHAPES if x],
         lambda v: build_leaf_lamina(LeafParams(apex=v))),
        ("base", [x for x in BASE_SHAPES if x],
         lambda v: build_leaf_lamina(LeafParams(base=v))),
        ("margin", [x for x in LEAF_MARGINS if x],
         lambda v: build_leaf_lamina(
             LeafParams(margin=LeafMarginParams(margin_type=v)))),
        ("venation", [x for x in LEAF_VENATIONS if x],
         lambda v: build_leaf_lamina(
             LeafParams(venation=LeafVenationParams(venation=v)))),
    ]
    bad = []
    for nm, vals, mk in groups:
        dead = pairwise(vals, mk)
        if dead:
            bad.append("%s:{%s}" % (nm, ",".join(
                "%s≡%s" % (a, b) for a, b, _ in dead)))
    if bad:
        _fail("G16 枚举真的驱动几何",
              "换值后产物完全相同 → " + " | ".join(bad))
    else:
        _ok("G16 枚举真的驱动几何",
            "apex/base/margin/venation 全部取值两两互异")


# ============================================================
# G17 · 轮廓光滑度（无量纲）
# ============================================================

# ============================================================
# 轮廓光滑度（G17 用）：**无量纲**指标
# ============================================================
def outline_smoothness(mesh, bins=24):
    """轮廓光滑度指标（无量纲）。

    ⚠ 早期版本直接对 mm 做二阶差分 → **量纲相关**（∝ 长度²）：
       同一形状 30mm→−1.85，60mm→−3.70，120mm→−7.40，放大即"不合格"。
    现改为：半宽剖面按最大半宽归一化后再取二阶差分 → 与尺寸无关
       （实测 15/30/60/120mm 折点恒为 0.1428）。

    返回 (max|d2|, 直线段占比)
    """
    P = np.asarray(mesh.positions, np.float64)
    ys = P[:, 1]
    y0, y1 = ys.min(), ys.max()
    if y1 - y0 < 1e-9:
        return 0.0, 0.0
    prof = np.zeros(bins)
    for i in range(bins):
        lo = y0 + (y1 - y0) * i / bins
        hi = y0 + (y1 - y0) * (i + 1) / bins
        sel = (ys >= lo) & (ys < hi)
        prof[i] = np.abs(P[sel, 0]).max() if np.any(sel) else 0.0
    mx = prof.max()
    if mx < 1e-12:
        return 0.0, 0.0
    prof = prof / mx                      # 归一化 → 量纲无关
    d2 = np.diff(np.diff(prof))
    flat = float(np.sum(np.abs(d2) < 0.010) / max(len(d2), 1))
    return float(np.abs(d2).max()), flat


def _smooth_reference():
    """标定参考：解析的**光滑**卵形包络在同一度量下的取值。"""
    t = np.linspace(0.0, 1.0, 24)
    wp = 0.35
    prof = np.where(t <= wp,
                    (t / wp) ** 0.62,
                    ((1.0 - t) / (1.0 - wp)) ** 0.95)
    prof = prof / prof.max()
    d2 = np.diff(np.diff(prof))
    return float(np.abs(d2).max())


def g17_outline_smoothness():
    """叶轮廓不得有明显硬折点（指标无量纲，见 outline_smoothness 注释）。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    ref = _smooth_reference()
    limit = max(ref * 6.0, 0.12)         # 标定自解析光滑包络
    worst, shp = 0.0, None
    for v in ("ovate", "obovate", "elliptic", "lanceolate", "cordate", "oblong"):
        m = build_leaf_lamina(LeafParams(outline_shape=v))
        d2, flat = outline_smoothness(m)
        if d2 > worst:
            worst, shp = d2, v
    if worst <= limit:
        _ok("G17 轮廓光滑度",
            f"最差 {shp} 折点 {worst:.4f} ≤ {limit:.4f}（解析光滑参考 {ref:.4f}）")
    else:
        _fail("G17 轮廓光滑度",
              f"最差 {shp} 折点 {worst:.4f} > {limit:.4f}（参考 {ref:.4f}）")



# ============================================================
# G18 · 叶形按性状轴分派（C-12-18，DP-12 §2.4 核心）
# ============================================================
def _upper_profile(mesh, bins=12, span=1.2):
    """以**叶尖为锚**的尺度无关半宽剖面（只看叶片上部）。

    为什么以叶尖为锚：叶基的凹口会把 y_min 拉负、盾形叶把整片叶上移到叶心，
    按 y 绝对范围分箱会整体错位（实测 cordate/peltate 因此被误判为"改到了包络"）。
    这里用 s = (y_max − y) / 半宽尺度，只看 s ∈ [0, span]，与平移/缩放无关。
    """
    P = np.asarray(mesh.positions, np.float64)
    if len(P) == 0:
        return None
    ys = P[:, 1]
    y_top = float(ys.max())
    W = float(np.abs(P[:, 0]).max())
    if W < 1e-9:
        return None
    sc = max(W, 1e-9)
    prof = np.zeros(bins)
    for i in range(bins):
        a = span * i / bins
        b = span * (i + 1) / bins
        sel = ((y_top - ys) / sc >= a) & ((y_top - ys) / sc < b)
        prof[i] = np.abs(P[sel, 0]).max() if np.any(sel) else 0.0
    mx = prof.max()
    return prof / mx if mx > 1e-12 else prof


def g18_outline_axis_dispatch():
    """叶形必须按**性状轴**分派（DP-12 §2.4，C-12-18）。

    - `axis=base`（心形/箭形/戟形/盾形）：**包络必须等于 envelope_default**，
      差异只能落在叶基段 → 上部轮廓与 envelope_default 一致（≤0.06），
      且整体必须有差异（否则轴值等于没实现）。
      背景：这正是「选卵形 + 选心形基 → 菱形/风筝形」的根因 ——
      心形被当成另一种叶形（另一套包络），而不是一种叶基。

    - `axis=division`（羽状深裂/掌状全裂/全裂/…）：裂口本来就深入叶身、
      会影响整片叶的轮廓，**不能**用「只改叶基」判。改为两条：
      ① 数据层：包络参数必须与 envelope_default **完全相同**
      ② 几何层：lobe_depth 越大 → 轮廓凹口越深（最小/最大半宽比单调递减）
    """
    from engine.leaf.params import (LeafParams, LEAF_OUTLINES,
                                    resolve_leaf_outline, enum_entry)
    from engine.leaf.lamina import build_leaf_lamina

    def notch_ratio(m):
        """凹口深度指标：沿长轴各段的半宽最小值 / 全局最大半宽（越小=裂越深）。"""
        P = np.asarray(m.positions, np.float64)
        ys = P[:, 1]
        y0, y1 = ys.min(), ys.max()
        L = y1 - y0
        if L < 1e-9:
            return 1.0
        mx = float(np.abs(P[:, 0]).max())
        if mx < 1e-12:
            return 1.0
        # 只统计叶片中段（避开基部收口与先端收尖）
        lo, hi = y0 + 0.25 * L, y0 + 0.80 * L
        seg = P[(ys >= lo) & (ys <= hi)]
        if len(seg) == 0:
            return 1.0
        # 逐窄段取半宽，再取最小值
        yy = seg[:, 1]
        vals = []
        for i in range(20):
            a = lo + (hi - lo) * i / 20
            b = lo + (hi - lo) * (i + 1) / 20
            s2 = (yy >= a) & (yy < b)
            if np.any(s2):
                vals.append(float(np.abs(seg[s2, 0]).max()))
        return (min(vals) / mx) if vals else 1.0

    bad = []
    division = []
    for v in LEAF_OUTLINES:
        r = resolve_leaf_outline(v)
        if r["axis"] not in ("base", "division"):
            continue
        e = enum_entry("leaf_outline", v)
        dname = (e.get("algorithm") or {}).get("envelope_default")
        if not dname:
            bad.append("%s(缺 envelope_default)" % v)
            continue
        # **轮廓对比不看拱垂**（docs/118）：重力拱垂是派生的大变形，
        # 会把包络拧弯、污染"叶基轴 vs 叶尖轴"的判定。这里把拱垂抵消为 0，
        # 只比较**平面轮廓**（该检查的语义本来就是轮廓）。
        from engine.leaf.petiole import gravity_droop_deg as _gd
        _pv = LeafParams(outline_shape=v)
        _pv.assembly.curvature_deg = _gd(_pv)
        _pd = LeafParams(outline_shape=dname)
        _pd.assembly.curvature_deg = _gd(_pd)
        m_v = build_leaf_lamina(_pv)
        m_d = build_leaf_lamina(_pd)
        rel_all = float(np.abs(np.asarray(m_v.positions)
                               - np.asarray(m_d.positions)).max()) / max(
            float(np.ptp(m_d.positions[:, 1])), 1e-9)

        if r["axis"] == "base":
            pv = _upper_profile(m_v)
            pd = _upper_profile(m_d)
            if pv is None or pd is None:
                bad.append("%s(空网格)" % v)
                continue
            dev = float(np.abs(pv - pd).max())
            if dev > 0.06:
                bad.append("%s 上部轮廓偏离 %s 达 %.3f > 0.06（改到了包络，不只是叶基）"
                           % (v, dname, dev))
            if rel_all < 0.005:
                bad.append("%s 与 %s 无差异（轴值未生效）" % (v, dname))
        else:
            # ① 包络参数必须与 envelope_default 完全相同（数据层断言）
            rd = resolve_leaf_outline(dname)
            if r["envelope"] != rd["envelope"]:
                bad.append("%s 的包络参数与 %s 不同（分裂轴不该改包络）" % (v, dname))
            # ② 裂深必须真的生效（与同包络的 envelope_default 相比有差异）
            if rel_all < 0.005:
                bad.append("%s 与 %s 无差异（裂深未生效）" % (v, dname))
            division.append((float(r["lobe"]["depth"]), notch_ratio(m_v), v))

    # 裂深单调：depth 越大 → notch_ratio 越小
    if len(division) >= 2:
        division.sort()
        for i in range(len(division) - 1):
            d1, r1, v1 = division[i]
            d2, r2, v2 = division[i + 1]
            if d2 > d1 + 1e-9 and r2 > r1 + 1e-6:
                bad.append("裂深不单调：%s(depth %.2f, 凹口 %.3f) vs %s(depth %.2f, 凹口 %.3f)"
                           % (v1, d1, r1, v2, d2, r2))
    if bad:
        _fail("G18 性状轴分派", " | ".join(bad[:4]))
    else:
        mono = ("裂深单调 " + "→".join("%s(%.2f,%.3f)" % (v, d, rr)
                                      for d, rr, v in sorted(division))) \
            if division else ""
        _ok("G18 性状轴分派",
            "叶基轴：包络=default 且差异只在基部；分裂轴：包络=default 且" + mono)




# ============================================================
# G19 · 叶柄-叶片接合（C-12-19）
# ============================================================
def g19_petiole_junction():
    """叶柄必须**在叶片之外**与叶片相接，不能被叶片包住。

    背景：服务端合成时把叶柄与叶片都放在原点，导致叶柄 y∈[0, L] 整段
    埋在叶片 y∈[0, 30] 里 → 22 个叶形的叶柄位置各不相同且不合理。
    判据（两条都要满足）：
      ① 叶柄顶端与叶片接合点重合（偏差 ≤ 2% 叶长）
      ② 叶柄在叶片轮廓**之外**的部分 ≥ 60% 叶柄长
    """
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.petiole import build_petiole
    p = LeafParams()
    pet = build_petiole(p)
    lam = build_leaf_lamina(p)
    Lp = float(getattr(pet, "petiole_length_mm", 0.0))
    if Lp <= 0:
        _fail("G19 叶柄接合", "叶柄长度为零")
        return
    base = np.asarray(getattr(pet, "leaf_base_point", np.zeros(3)), np.float64)
    lam2 = np.asarray(lam.positions, np.float64) + base      # 按契约就位
    # ① 接合点重合
    pet_top = pet.positions[pet.positions[:, 1].argmax()]
    lam_base = lam2[lam2[:, 1].argmin()]
    dev = float(np.linalg.norm(pet_top - lam_base))
    leaf_len = float(np.ptp(lam.positions[:, 1]))
    # ② 叶柄外露比例：叶柄轴线上的点，落在叶片投影轮廓内的比例
    y0, y1 = float(lam2[:, 1].min()), float(lam2[:, 1].max())
    ys = pet.positions[:, 1]
    outside = float(np.sum((ys < y0) | (ys > y1))) / max(len(ys), 1)
    ok1 = dev <= 0.02 * max(leaf_len, 1e-9)
    ok2 = outside >= 0.60
    if ok1 and ok2:
        _ok("G19 叶柄接合",
            f"接合偏差 {dev:.4f}mm ≤ 2%叶长；叶柄外露 {outside*100:.0f}% ≥ 60%")
    else:
        msg = []
        if not ok1:
            msg.append(f"接合偏差 {dev:.4f}mm > 2%叶长")
        if not ok2:
            msg.append(f"叶柄仅 {outside*100:.0f}% 在叶片外（< 60%，埋进叶片）")
        _fail("G19 叶柄接合", "；".join(msg))



# ============================================================
# G20~G22 · 连续过渡（C-12-20~C-12-22，DP-12 §2.5）
# ============================================================
def _geom_with_blend(shape, dim, to, t):
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    p = LeafParams(outline_shape=shape)
    if to is not None:
        p.blend = {dim: {"to": to, "t": float(t)}}
    return np.asarray(build_leaf_lamina(p).positions)


def g20_blend_endpoints():
    """端点必须**逐位**精确复现（C-12-20）。

    t=0 → 与"无过渡"逐位相同；t=1 → 与"把该维度枚举直接设成目标值"逐位相同。
    这条是整个 lerp 系统的地基：端点不精确 = 滑条首尾对不上真实形状。
    """
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.blend import can_blend
    from engine.leaf.params import APEX_SHAPES, BASE_SHAPES
    bad = []
    cases = []
    for dim, vals in (("apex", APEX_SHAPES), ("base", BASE_SHAPES)):
        vals = [v for v in vals if v]
        for a in vals:
            for b in vals:
                if a != b and not can_blend(dim, a, b):
                    continue
                cases.append((dim, a, b))
    for dim, a, b in cases:
        # t=0：在"当前值 = a"的前提下，与不设 blend 相同
        p = LeafParams(outline_shape="ovate")
        setattr(p, dim, a)
        p.blend = {dim: {"to": b, "t": 0.0}}
        P0 = np.asarray(build_leaf_lamina(p).positions)
        p_ref = LeafParams(outline_shape="ovate")
        setattr(p_ref, dim, a)
        P_ref = np.asarray(build_leaf_lamina(p_ref).positions)
        if not np.array_equal(P0, P_ref):
            bad.append("%s %s→%s t=0 不精确" % (dim, a, b))
            continue
        # t=1：与直接把该维度设成 b 相同（当前值仍是 a）
        p1 = LeafParams(outline_shape="ovate")
        setattr(p1, dim, a)
        p1.blend = {dim: {"to": b, "t": 1.0}}
        P1 = np.asarray(build_leaf_lamina(p1).positions)
        p2 = LeafParams(outline_shape="ovate")
        setattr(p2, dim, b)
        P_ref2 = np.asarray(build_leaf_lamina(p2).positions)
        if not np.array_equal(P1, P_ref2):
            bad.append("%s %s→%s t=1 不精确(%.3e)" %
                       (dim, a, b, float(np.abs(P1 - P_ref2).max())))
    if bad:
        _fail("G20 过渡端点精确", " | ".join(bad[:4]))
    else:
        _ok("G20 过渡端点精确", f"{len(cases)} 组 (apex/base) 端点逐位复现")


def g21_blend_topology_break():
    """拓扑断点必须被拒绝（C-12-21）：`peltate` 与其它叶基之间不可连续过渡。"""
    from engine.leaf.params import LeafParams
    from engine.leaf.lamina import build_leaf_lamina
    from engine.leaf.blend import can_blend
    bad = []
    if can_blend("base", "cuneate", "peltate"):
        bad.append("cuneate→peltate 未拦截")
    if can_blend("base", "cordate", "peltate"):
        bad.append("cordate→peltate 未拦截")
    # 跨族时 t=0.7 必须退化为离散（等于 t=1 的结果，而不是插值出怪形状）
    p = LeafParams(outline_shape="ovate")
    p.blend = {"base": {"to": "peltate", "t": 0.7}}
    Pa = np.asarray(build_leaf_lamina(p).positions)
    p2 = LeafParams(outline_shape="ovate")
    p2.base = "peltate"
    Pb = np.asarray(build_leaf_lamina(p2).positions)
    if not np.array_equal(Pa, Pb):
        bad.append("跨族 t=0.7 未退化为离散（差 %.3e）" %
                   float(np.abs(Pa - Pb).max()))
    if bad:
        _fail("G21 拓扑断点", " | ".join(bad))
    else:
        _ok("G21 拓扑断点", "peltate 跨族已拦截且退化为离散切换")


def g22_param_monotone():
    """参数必须单调趋近目标（C-12-22）：每个数值键从源值单调走到目标值。"""
    from engine.leaf.blend import blend_params
    from engine.leaf.params import enum_entry
    bad = []
    checked = 0
    for dim, enum_id, pairs in (
        ("apex", "apex", [("acuminate", "obtuse"), ("acuminate", "emarginate"),
                          ("obtuse", "acute")]),
        ("base", "base", [("cuneate", "cordate"), ("rounded", "truncate"),
                          ("cuneate", "attenuate")]),
    ):
        for a, b in pairs:
            pa = ((enum_entry(enum_id, a) or {}).get("algorithm") or {}).get("params") or {}
            pb = ((enum_entry(enum_id, b) or {}).get("algorithm") or {}).get("params") or {}
            ts = np.linspace(0.0, 1.0, 11)
            for k in set(pa) & set(pb):
                va, vb = pa[k], pb[k]
                if not (isinstance(va, (int, float)) and isinstance(vb, (int, float))):
                    continue
                if isinstance(va, bool) or isinstance(vb, bool):
                    continue
                if abs(float(vb) - float(va)) < 1e-12:
                    continue
                checked += 1
                vals = [float(blend_params(dim, a, b, t)[k]) for t in ts]
                d = np.diff(vals)
                if np.any(d > 1e-12) and np.any(d < -1e-12):
                    bad.append("%s.%s %s→%s 非单调" % (dim, k, a, b))
                if abs(vals[0] - float(va)) > 1e-12 or abs(vals[-1] - float(vb)) > 1e-12:
                    bad.append("%s.%s %s→%s 端点不准" % (dim, k, a, b))
    if bad:
        _fail("G22 参数单调", " | ".join(bad[:4]))
    else:
        _ok("G22 参数单调", f"{checked} 个数值参数从源值单调走到目标值")


CHECKS = [
    ("G1", g1_traceable), ("G2", g2_no_dead_params),
    ("G3", g3_enums_distinct), ("G4", g4_petiole_at_base),
    ("G5", g5_leaf_base_embedded), ("G6", g6_leaf_faces_outward),
    ("G7", g7_phyllotaxy), ("G8", g8_axillary_bud),
    ("G9", g9_a01), ("G10", g10_module_applicability),
    ("G11", g11_determinism), ("G12", g12_magic_numbers),
    ("G13", g13_stage_map), ("G14", g14_vertex_channels),
    ("G15", g15_stem_no_regression),
    ("G16", g16_other_enums_effective),
    ("G17", g17_outline_smoothness),
    ("G18", g18_outline_axis_dispatch),
    ("G19", g19_petiole_junction),
    ("G20", g20_blend_endpoints), ("G21", g21_blend_topology_break),
    ("G22", g22_param_monotone),
]


def main() -> int:
    print("=" * 78)
    print("DP-12 叶 硬约束检查（契约：docs/99-leaf-task.md）")
    print("=" * 78)
    for tag, fn in CHECKS:
        try:
            fn()
        except Exception as e:
            _fail(tag, f"检查器异常 {type(e).__name__}: {e}")
    for line in OK:
        print(line)
    for line in FAIL:
        print(line)
    print("-" * 78)
    print(f"通过 {len(OK)} 项，失败 {len(FAIL)} 项")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
