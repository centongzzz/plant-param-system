# -*- coding: utf-8 -*-
"""叶脉贴图生成（1:1 UV 空间绘制）。

**为什么改成贴图**（振东 2026-11-02）：
    直接在网格上做几何凸脊有两个缺陷：
      ① 脉宽沿分支是常数，瓣片向上变窄 → 相对越向上越粗
      ② 小尺度上采样稀疏 → 断裂
    2048² 的 UV 贴图可以精确控制每一段脉宽，且用**线段距离场**光栅化，天然连续。

**UV 约定**（与 mesh 一致）：
    u ∈ [-1,1] → 贴图 x ∈ [0,1]
    v ∈ [0,1]  → 贴图行 y = 1-v（v=0 基部在图像下方）

**植物学要求**（全部落实）：
  - actinodromous：基部单点放射，各脉达缘终止
  - 脉宽：**基部粗 → 先端细**（沿程线性递减）
  - 分叉：子脉起点在母脉上（几何连续），宽度继承母脉局部宽度
  - 无断裂：用线段距离场而非点泼溅
"""
from __future__ import annotations

import numpy as np

from .sources import Sources, _d

__all__ = ["build_vein_tree", "rasterize_veins", "build_vein_texture"]


def _clip_uv(pts):
    """裁剪到瓣片参数域 u∈[-1,1], v∈[0,1]。"""
    p = np.array(pts, dtype=np.float64)
    p[:, 0] = np.clip(p[:, 0], -1.0, 1.0)
    p[:, 1] = np.clip(p[:, 1], 0.0, 1.0)
    return p


def _chaikin(pts, widths, iters=2):
    """Chaikin 角切法：消除折线拐角，得到光滑曲线。

    每次迭代把每个线段替换为 1/4 与 3/4 两点，
    反复迭代后折线收敛为二次 B 样条（C¹ 连续，无尖角）。
    """
    p = np.asarray(pts, dtype=np.float64)
    w = np.asarray(widths, dtype=np.float64)
    for _ in range(iters):
        newp = [p[0]]
        neww = [w[0]]
        for i in range(len(p) - 1):
            q0 = 0.75 * p[i] + 0.25 * p[i + 1]      # 结构常数：Chaikin 角切权重 3/4
            q1 = 0.25 * p[i] + 0.75 * p[i + 1]      # 结构常数：Chaikin 角切权重 1/4
            newp.extend([q0, q1])
            neww.extend([0.75 * w[i] + 0.25 * w[i + 1],   # 结构常数：宽度角切权重 3/4
                         0.25 * w[i] + 0.75 * w[i + 1]])  # 结构常数：宽度角切权重 1/4
        newp.append(p[-1]); neww.append(w[-1])
        p = np.asarray(newp); w = np.asarray(neww)
    return p, w


def _bezier2(p0, p1, p2, n):
    t = np.linspace(0.0, 1.0, n)[:, None]
    return ((1 - t) ** 2) * p0 + 2 * (1 - t) * t * p1 + (t ** 2) * p2


def build_vein_tree(s: Sources, seed: int = 20261102):
    """构建叶脉扇（(u,v) 参数空间）。

    **依据真实花瓣实测**（第二批素材表 B，9 个样本）：
      每行 73–84 条脉，平均间距 4–5 px（≈瓣宽 0.7%），
      间距在整个高度上**近似恒定** → 不是树状分叉，而是**等角度的密集放射扇**。

    因此模型为：
      ① N 条脉从基部同一点按**等角度**放射
      ② 每条沿直线（略弯）走向边缘，|u|=1 或 v=1 处终止
      ③ 宽度沿程递减（基部粗 → 先端细）
      ④ 相邻脉之间留等间距（这就是"折扇"观感的来源）

    Returns:
        list of dict(pts, widths, order)
    """
    rng = np.random.default_rng(seed)
    n = int(s.vein_primary_count)
    w_base = float(_d("morph.coef.vein_base_half_width"))   # 基部半宽（u 单位；须 < 间距 2/N）
    taper = float(_d("morph.coef.vein_width_taper"))        # 沿程衰减（基部 100% → 末端 20%）
    out = []
     # **按边缘弧长均分终点**：保证整个瓣片各处都有脉，
    # 且相邻脉在边缘上等距（这就是实测"间距近似恒定"的来源）。
    for k in range(n):
        frac = k / max(n - 1, 1)          # 0..1
        # 中线两侧对称：frac<0.5 左、>0.5 右
        side = -1.0 if frac < 0.5 else 1.0
        # 到中线的归一距离：0=最外 → 1=最内（中轴）
        outward = abs(2.0 * frac - 1.0)    # 0=最外 → 1=中轴
        inner = 1.0 - outward

        # 达缘高度：最外侧脉在偏低处达缘，中轴脉到先端
        v_end = (float(_d("morph.coef.vein_reach_base"))
                 + float(_d("morph.coef.vein_reach_gain")) * inner)
        # 外侧脉也到中上部，避免上半瓣无脉
        v_end = float(np.clip(v_end + rng.normal(0.0, 0.012), 0.10, 1.0))
        # 端点横向：中轴脉停在 u=0（不达缘），其余逐渐贴到 ±1
        u_end = side * min(1.0, float(_d("morph.coef.vein_u_start"))
                           + float(_d("morph.coef.vein_u_span")) * outward)
        if outward < 0.02:
            u_end = 0.0

        # 起点：基部窄爪内已展开
        u0 = (frac * 2.0 - 1.0) * float(_d("morph.coef.vein_base_spread"))
        start = np.array([u0, 0.0])
        target = np.array([u_end, v_end])

        # 控制点：**先向上生长，再折向边缘**（actinodromous 自然走向）
        up_bias = rng.uniform(0.60, 0.84)
        ctrl = np.array([u0 + (u_end - u0) * rng.uniform(0.08, 0.26),
                         v_end * up_bias])

        nseg = int(np.clip(30 + 44 * v_end, 30, 74))
        pts = _bezier2(start, ctrl, target, nseg)

        # 宽度：基部粗 → 末端细
        t = np.linspace(0.0, 1.0, len(pts))
        widths = w_base * (1.0 - taper * t)

        pts = _clip_uv(pts)
        out.append({"pts": pts, "widths": widths, "order": 0})

    # ---- 少量二级分叉（只在近边缘处，模拟实测中偶见的分叉）----
    if int(s.vein_branch_orders) > 0:
        nb = max(4, n // 6)
        for j in range(nb):
            par = out[rng.integers(0, len(out))]
            ppts, pw = par["pts"], par["widths"]
            if len(ppts) < 8:
                continue
            idx = int(rng.uniform(0.55, 0.85) * (len(ppts) - 1))
            start = ppts[idx].copy()
            side = 1.0 if start[0] >= 0 else -1.0
            # 短分叉：向边缘斜出
            t2 = np.linspace(0.0, rng.uniform(0.10, 0.22), 16)
            ang = rng.uniform(0.35, 0.75) * side
            u2 = (start[0] + np.sin(ang) * t2
                  + rng.normal(0, float(_d("morph.coef.vein_jitter_sigma")), 16))
            v2 = start[1] + np.cos(ang) * t2 * float(_d("morph.coef.vein_branch_v_scale"))
            bpts = _clip_uv(np.column_stack([u2, v2]))
            bwd = pw[idx] * (1.0 - float(_d("morph.coef.vein_branch_taper")) * t2 / max(t2[-1], 1e-9))
            out.append({"pts": bpts, "widths": bwd, "order": 1})

    return out


def rasterize_veins(tree, size, H=None, aa: float = 1.0) -> np.ndarray:
    """用**线段距离场**光栅化脉树 → (size,size) float ∈[0,1]。

    线段距离场保证连续（不会像点泼溅那样断裂）。
    每个片元取"到最近线段边缘"的距离，宽度沿线插值。
    """
    W = int(size)
    H = int(H) if H is not None else W
    # 画布：x = (u+1)/2*(W-1), y = (1-v)*(H-1)
    field = np.zeros((H, W), dtype=np.float32)

    for br in tree:
        pts = br["pts"]; wds = br["widths"]
        px = (pts[:, 0] + 1.0) * 0.5 * (W - 1)
        py = (1.0 - pts[:, 1]) * (H - 1)
        # 宽度换算到像素：u 单位 → 像素
        wpx = wds * 0.5 * (W - 1)

        for i in range(len(pts) - 1):
            ax, ay = px[i], py[i]
            bx, by = px[i + 1], py[i + 1]
            wa, wb = wpx[i], wpx[i + 1]
            wmax = max(wa, wb) + aa

            x0 = int(np.floor(min(ax, bx) - wmax)); x1 = int(np.ceil(max(ax, bx) + wmax))
            y0 = int(np.floor(min(ay, by) - wmax)); y1 = int(np.ceil(max(ay, by) + wmax))
            x0 = max(x0, 0); y0 = max(y0, 0)
            x1 = min(x1, W - 1); y1 = min(y1, H - 1)
            if x1 < x0 or y1 < y0:
                continue

            yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy
            if L2 < 1e-12:
                t = np.zeros_like(xx, dtype=np.float64)
            else:
                t = np.clip(((xx - ax) * vx + (yy - ay) * vy) / L2, 0.0, 1.0)
            cx = ax + t * vx
            cy = ay + t * vy
            dist = np.hypot(xx - cx, yy - cy)
            wl = wa + (wb - wa) * t              # 宽度沿线插值
            val = np.clip(1.0 - (dist - wl) / max(aa, 1e-6), 0.0, 1.0)
            sub = field[y0:y1 + 1, x0:x1 + 1]
            np.maximum(sub, val.astype(np.float32), out=sub)

    return field


def build_vein_texture(s: Sources, size: int = 1024):
    """生成叶脉贴图。

    Returns:
        dict:
          "mask"    脉强度 (size,size) ∈[0,1]
          "rgb"     可直接用作 albedo 调制的 RGB（线性）
          "height"  法线用高度（脉凸起）
    """
    tree = build_vein_tree(s)
    mask = rasterize_veins(tree, size)

    # 三级网脉：脉之间补细网（用细线段，保证连续）
    if s.vein_density > 0:
        net = _reticulum(s, size)
        gap = np.clip((1.0 - mask) * 1.5 - 0.35, 0.0, 1.0)
        mask = np.maximum(mask, net * float(s.vein_density) * float(_d("morph.coef.vein_reticulum_strength")) * gap)

    # **底部实、上方浅**：脉强度沿长轴衰减（基部饱满、先端淡化）
    Hh, Ww = mask.shape
    vv = 1.0 - np.linspace(0.0, 1.0, Hh)[:, None]      # v: 行底=0(基部) 行顶=1(先端)
    fade = np.clip(1.0 - 0.62 * np.power(vv, 1.25), 0.30, 1.0)
    mask = mask * fade
    mask = np.clip(mask, 0.0, 1.0)

    # 脉色：比瓣面深 + 略饱和（花青素在维管束周围富集）
    vd = float(np.clip(s.vein_color_delta, 0.0, 1.0))
    dark = 1.0 - vd * float(_d("morph.coef.vein_texture_darken_gain")) * mask   # 明度乘子
    rgb = np.stack([dark, dark, dark], axis=-1).astype(np.float32)

    # 凸起高度（脉隆起）
    height = (mask * float(_d("morph.coef.vein_height_gain"))).astype(np.float32)
    return {"mask": mask, "rgb": rgb, "height": height, "tree": tree}


def _reticulum(s: Sources, size: int):
    """三级网脉：细线段网（连续，不是斑点）。"""
    W = int(size)
    H = int(H) if H is not None else W
    rng = np.random.default_rng(int(seed) + 7701)   # 由入参 seed 派生（原为常量 7701）
    field = np.zeros((H, W), dtype=np.float32)
    ncell = int(8 + 26 * float(np.clip(s.vein_density, 0.0, 1.0)))
    # 在 UV 空间撒点，连成三角网
    pts = rng.uniform(0.02, 0.98, size=(ncell, 2))
    from itertools import combinations
    for i, j in combinations(range(ncell), 2):
        if np.linalg.norm(pts[i] - pts[j]) > float(_d("morph.coef.reticulum_max_dist")):
            continue
        ax, ay = pts[i, 0] * (W - 1), pts[i, 1] * (H - 1)
        bx, by = pts[j, 0] * (W - 1), pts[j, 1] * (H - 1)
        w = float(_d("morph.coef.reticulum_line_width"))
        x0 = int(max(0, min(ax, bx) - w)); x1 = int(min(W - 1, max(ax, bx) + w))
        y0 = int(max(0, min(ay, by) - w)); y1 = int(min(H - 1, max(ay, by) + w))
        if x1 < x0 or y1 < y0:
            continue
        yy, xx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        vx, vy = bx - ax, by - ay
        L2 = vx * vx + vy * vy
        t = np.clip(((xx - ax) * vx + (yy - ay) * vy) / max(L2, 1e-9), 0.0, 1.0)
        d = np.hypot(xx - (ax + t * vx), yy - (ay + t * vy))
        val = np.clip(1.0 - d / 1.2, 0.0, 1.0)
        sub = field[y0:y1 + 1, x0:x1 + 1]
        np.maximum(sub, val.astype(np.float32), out=sub)
    return field
