# -*- coding: utf-8 -*-
"""把「预设名」或「已有模型文件」导出成 PLY（供 plant_env.py 在 Blender 里装配）。

用法:
    python3 tools/plant_export.py lavender            # → exports/lavender.ply
    python3 tools/plant_export.py lavender /tmp/x.ply # 指定输出
    python3 tools/plant_export.py --from exports/lavender.ply   # 已存在则直接用

约定（AGENTS 交付口径）：
  * 单位 **米**（项目内部 mm，导出时 ×0.001）
  * 基部在原点，长轴沿 **+Y**
  * 顶点色写在 PLY 的 red/green/blue（uchar），**按 sRGB 编码**
    （PLY 惯例；引擎内部是线性 RGB ⇒ 写出前做 线性→sRGB，
     否则 Blender 等按 sRGB 解码的消费者会把颜色二次转换 → 偏暗发灰）
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np   # noqa: E402


def ply_bytes(positions_mm, faces, colors, flex=None) -> bytes:
    """二进制 PLY 的**字节**（web 端「导出 PLY」直接下发，不必落盘）。

    与 `write_ply` 完全同格式（米 / 顶点色 uchar / +Y 长轴）。
    flex：摆幅权重 0→1，标量逐顶点；缺省全 0（锚定）。
    """
    import io
    V = np.asarray(positions_mm, np.float64) * 0.001
    C = np.clip(np.asarray(colors, np.float64)[:, :3], 0.0, 1.0)
    if C.max() > 1.5:
        C = C / 255.0
    # ⚠ **PLY 的 uchar 颜色约定是 sRGB**（Blender / MeshLab / Blender 导入器都按
    #   sRGB→线性 解码）。引擎的 albedo 是**线性 RGB** ⇒ 直接写会偏暗偏灰
    #   （实测 Blender 导入后颜色被二次转换，紫色发灰）。
    #   ⇒ 这里做 线性→sRGB 编码，让 Blender 拿到的就是原始线性值。
    C = np.where(C <= 0.0031308, C * 12.92, 1.055 * np.power(C, 1.0 / 2.4) - 0.055)
    C = np.clip(C, 0.0, 1.0)
    FL = (np.zeros(len(V), np.float32) if flex is None
          else np.asarray(flex, np.float32).reshape(-1))
    F = np.asarray(faces, np.int64)
    buf = io.BytesIO()
    f = buf
    f.write(b"ply\nformat binary_little_endian 1.0\n")
    f.write(("comment plant-param-system / unit=meter / +Y long axis / colors=sRGB\n").encode())
    f.write(("element vertex %d\n" % len(V)).encode())
    f.write(b"property float x\nproperty float y\nproperty float z\n")
    f.write(b"property uchar red\nproperty uchar green\nproperty uchar blue\n")
    f.write(b"property float flex\n")
    f.write(("element face %d\n" % len(F)).encode())
    f.write(b"property list uchar int vertex_indices\nend_header\n")
    vv = np.empty(len(V), dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
                                 ("r", "u1"), ("g", "u1"), ("b", "u1"), ("flex", "<f4")])
    vv["x"], vv["y"], vv["z"] = V[:, 0], V[:, 1], V[:, 2]
    vv["r"] = (C[:, 0] * 255).astype(np.uint8)
    vv["g"] = (C[:, 1] * 255).astype(np.uint8)
    vv["b"] = (C[:, 2] * 255).astype(np.uint8)
    vv["flex"] = FL
    f.write(vv.tobytes())
    ff = np.empty(len(F), dtype=[("n", "u1"), ("a", "<i4"), ("b", "<i4"), ("c", "<i4")])
    ff["n"] = 3
    ff["a"], ff["b"], ff["c"] = F[:, 0], F[:, 1], F[:, 2]
    f.write(ff.tobytes())
    return buf.getvalue()


def write_ply(path: Path, positions_mm, faces, colors, flex=None) -> Path:
    """写二进制 PLY（顶点色 uchar）。positions_mm 是 mm，写盘时转米。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ply_bytes(positions_mm, faces, colors, flex))
    return path


def from_preset(name: str, out: Path | None = None, leaf_lod: int = 18,
                autotune: str | None = None, debug_parts: bool = False,
                decimate: float | None = None) -> Path:
    """按预设生成整株并写 PLY。"""
    # **方片叶工作流**（docs/159）：PLY 不携带 UV/贴图 ⇒ 明确拒绝，指向专用导出器
    _pp = ROOT / "presets" / (name + ".json")      # 本文件没有 import os（用 Path）
    try:
        with open(_pp, encoding="utf-8") as _fh:
            _pr = json.load(_fh)
    except FileNotFoundError:
        _pr = {}
    _pr_lm = str(((_pr.get("leaf") or {}).get("leaf_mode") or "mesh")).lower()
    if _pr_lm in ("quad", "blade"):
        raise SystemExit(
            "✗ preset %s 用的是方片/片状叶工作流（leaf_mode=%s）：PLY 不支持 UV/贴图。\n"
            "  请改用：python3 tools/plant_export_quad.py %s --leaf-mode %s\n"
            "  （要 PLY 就先把 leaf.leaf_mode 改回 mesh）" % (name, _pr_lm, name, _pr_lm))
    from tools.web_preview_server import generate_plant, generate_plant_debug
    _qs = {"preset": [name], "leaf_lod": [str(leaf_lod)]}
    if decimate is not None:
        _qs["decimate"] = [str(decimate)]     # QEM 智能减面（保持形态）
    if autotune is not None:
        _qs["autotune"] = [str(autotune)]
    r = (generate_plant_debug(_qs) if debug_parts else generate_plant(_qs))
    if debug_parts and r.get("debug_legend"):
        _base = out if out is not None else Path(__file__).resolve().parent.parent / "exports" / (name + ".ply")
        lp = Path(_base).with_suffix(".parts.json")
        lp.write_text(json.dumps(r["debug_legend"], ensure_ascii=False, indent=2),
                      encoding="utf-8")
        print("部位清单 →", lp)
    def _decode_channel(x, ncomp):
        # RLE 结构 {"n","k","runs":[[count,v0..vk-1],...]}（docs/207 §4.13）；dict 直接
        # asarray 会抛 float() ... not 'dict'（T-18），与 param_exec_check._decode_channel 同口径。
        if isinstance(x, dict):
            rows = []
            for run in (x.get("runs") or []):
                rows.extend([run[1:]] * int(run[0]))
            return np.asarray(rows, float) if rows else np.zeros((0, ncomp))
        a = np.asarray(x, float)
        return a.reshape(-1, ncomp) if a.size else a

    P = np.asarray(r["positions"], np.float64).reshape(-1, 3)
    F = np.asarray(r["indices"], np.int64).reshape(-1, 3)
    # COLOR_0 = RGBA：RGB 顶点色，A = flex；从第 4 分量拆出 flex 写 PLY 独立列。
    C4 = _decode_channel(r["colors"], 4)
    if C4.ndim == 2 and C4.shape[1] >= 4:
        C = C4[:, :3]
        FL = C4[:, 3].reshape(-1)
    else:
        C = C4[:, :3] if C4.ndim == 2 else C4
        FL = None
    st = r.get("stats", {})
    out = out or (ROOT / "exports" / (name + ".ply"))
    write_ply(Path(out), P, F, C, FL)
    print("[plant_export] %s → %s  顶点 %d  高 %.0fmm  花序 %d  花 %d"
          % (name, out, st.get("verts", 0), st.get("height_mm", 0),
             st.get("n_inflorescences", 0), st.get("n_flowers", 0)))
    # **最后一行只输出路径**：供 plant_view.sh 用 $(... | tail -1) 捕获
    print(str(out))
    return Path(out)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "--from":
        print(argv[1])
        return 0
    args = list(argv)
    autotune = None
    debug_parts = False
    if "--debug-parts" in args:
        args.remove("--debug-parts"); debug_parts = True
    while "--autotune" in args:
        i = args.index("--autotune")
        autotune = args[i + 1]
        del args[i:i + 2]
    decimate = None
    if "--decimate" in args:
        i = args.index("--decimate")
        decimate = float(args[i + 1])
        del args[i:i + 2]
    name = args[0]
    out = Path(args[1]) if len(args) > 1 else None
    from_preset(name, out, autotune=autotune, debug_parts=debug_parts,
                decimate=decimate)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
