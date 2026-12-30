"""**参数执行检查**：每个参数"读没读" × "有没有产生变化"。

2026-11-05 振东：「对现有的参数，在执行过程中做一次检查，
看每个参数的执行是否有执行，执行过程是否有产生变化」

四象限分类（每个参数一个结论）：
    读 + 有变化  ⇒ **活参数** ✓
    读 + 无变化  ⇒ ⚠ **接了线但几何没变**（假生效）
    未读 + 有变化 ⇒ ⚠ **间接影响**（seed/派生/被别的参数带动）
    未读 + 无变化 ⇒ ❌ **死参数**

用法：
    python3 tools/param_exec_check.py tulip --section flower
    python3 tools/param_exec_check.py tulip --all --out docs/128-param-execution.md
"""
from __future__ import annotations
import argparse, hashlib, io, json, sys, time
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# 整数型参数：扰动 +1（乘比例会被截断 ⇒ 假"无变化"）
_INT_KEYS = ("petal_count", "whorls", "stamen_count", "stamen_whorls",
             "n_sepal", "carpel_count", "internode_count", "branch_order",
             "vein_count", "ovule_count", "count", "node_ring_count",
             "petal_tip_inward_exp", "relax_iters")


class RecordingDict(dict):
    """记录"被读过"的键（qs 的所有读取都走这里）。"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.reads: set[str] = set()

    def __getitem__(self, k):
        self.reads.add(k)
        return super().__getitem__(k)

    def get(self, k, d=None):
        self.reads.add(k)
        return super().get(k, d)

    def __contains__(self, k):
        self.reads.add(k)
        return super().__contains__(k)


def _build_flower(qs: dict):
    """只建一朵花（快：~0.4 s），返回顶点数组。"""
    import numpy as np
    import tools.web_preview_server as W
    from engine.flower.full import build_full_flower
    s = W._apply_petal_lwr(qs, W._apply(qs, W.Sources(**W.PRESETS["violet"])))
    fp = W._apply_flower(qs)
    op = W._apply_organ(qs)
    m = build_full_flower(s, fp, op)
    # **几何 + 颜色 + 厚度 + 粗糙度/高光** 一起比：
    #   · 颜色类参数只改色不改形 ⇒ 只比几何会误判成"无变化"
    #   · 厚度类参数（thickness_tip_ratio 等）只改厚度通道、不动中面顶点 ⇒ 同理
    #   · 蜡质类参数（cuticle_waxiness）只改 rough/spec ⇒ 同理
    return (np.asarray(m.positions, np.float64),
            np.asarray(m.albedo, np.float64),
            np.asarray(m.thickness, np.float64),
            np.asarray(m.rough, np.float64),
            np.asarray(m.spec, np.float64),
            np.asarray(m.trans, np.float64),
            np.asarray(m.tint, np.float64),
            np.asarray(m.sheen, np.float64))


def _same(ref, out) -> bool:
    """两个构建结果是否完全一致（几何+色+厚+粗糙+高光）。"""
    import hashlib
    if out[0].shape != ref[0].shape or out[1].shape != ref[1].shape:
        return False
    hr = hashlib.md5()
    ho = hashlib.md5()
    for i in range(len(ref)):
        if ref[i] is None or out[i] is None:
            continue
        if ref[i].shape != out[i].shape:
            return False
        hr.update(np.ascontiguousarray(ref[i]).tobytes())
        ho.update(np.ascontiguousarray(out[i]).tobytes())
    return hr.hexdigest() == ho.hexdigest()


def _decode_channel(x, ncomp):
    """解包整株 payload 通道：enc() 可能退回普通 list，也可能是 RLE dict。

    RLE 结构 {"n","k","runs":[[count,v0..vk-1],...]}；dict 直接 asarray 会抛
    `float() ... not 'dict'`（T-18）。这里统一解回二维 float 数组。
    """
    import numpy as np
    if x is None:
        return None
    if isinstance(x, dict):
        rows = []
        for run in (x.get("runs") or []):
            rows.extend([run[1:]] * int(run[0]))
        return np.asarray(rows, float) if rows else np.zeros((0, ncomp))
    a = np.asarray(x, float)
    return a.reshape(-1, ncomp) if a.size else a


def _build_plant(qs: dict):
    import numpy as np
    import tools.web_preview_server as W
    r = W.generate_plant(qs)
    pos = np.asarray(r["positions"], np.float64)
    col = _decode_channel(r.get("colors"), 3)
    rough = _decode_channel(r.get("rough"), 1)
    return (pos, col, None, rough, None, None, None, None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("preset")
    ap.add_argument("--section", default="flower", help="flower / leaf / stem / plant")
    ap.add_argument("--all", action="store_true", help="全部 section")
    ap.add_argument("--out", default="")
    ap.add_argument("--rel", type=float, default=0.12, help="扰动幅度（相对）")
    ap.add_argument("--required", action="store_true",
                    help="只看 schemas/_preset_required.json 的必备 68 条")
    ap.add_argument("--jobs", type=int, default=1,
                    help="--all 时按 section 并行（子进程），默认 1")
    ap.add_argument("--fast", action="store_true",
                    help="降分辨率快筛（花朵 10×8 / 叶 LOD 8）—— 只做**筛查**，最终报告用全分辨率")
    ap.add_argument("--json", default="", help="把结果写成 JSON（供并行父进程合并）")
    ap.add_argument("--internals", action="store_true",
                    help="不屏蔽闭花的花内器官（用来区分\"被规则屏蔽\"与\"真断链\"）")
    args = ap.parse_args()

    import tools.web_preview_server as W
    if args.fast:
        # **降分辨率快筛**：花朵网格 40×30 → 10×8，叶 LOD 24 → 8
        # （构建提速 10~20 倍；只用于筛查，最终报告跑全分辨率）
        W.FLOWER_NU, W.FLOWER_NV = 10, 8
        _base_qs = {"preset": [args.preset], "leaf_lod": ["8"]}
    else:
        _base_qs = {"preset": [args.preset]}
    base = W._load_preset(_base_qs)
    if args.internals:
        base["hide_internal_when_closed"] = ["0"]
    sections = ("flower", "leaf", "stem", "organ", "inflorescence", "top")
    targets = sections if args.all else (args.section,)

    # **构建器必须与被测 section 对应**（否则"叶参数"对花网格无变化 ⇒ 假死参数）
    SEC_BUILDER = {"flower": _build_flower, "organ": _build_flower,
                   "leaf": _build_plant, "stem": _build_plant,
                   "inflorescence": _build_plant, "top": _build_plant}

    # 该 section 相关的键
    pre = json.loads((ROOT / "presets" / f"{args.preset}.json").read_text(encoding="utf-8"))
    sec_keys: dict = {}
    for sec in targets:
        node = pre.get(sec, {}) if sec != "top" else {k: v for k, v in pre.items() if not isinstance(v, dict)}
        if not isinstance(node, dict):
            continue
        ks: list[str] = []
        for k, v in node.items():
            if isinstance(v, (dict, list)) and sec != "top":
                continue
            ks.append(k)
        sec_keys[sec] = ks

    # ---------- 参数**适用性**（引擎单一事实源）----------
    # 有些构型参数只在特定组合下有意义（例：螺旋角只对螺旋排列有意义）。
    # 这类参数不是"断链"，而是"本组合下不适用" ⇒ 单独归类，别混进"假生效"。
    applic = {}
    try:
        from engine.flower.assemble import applicable_params
        applic = applicable_params(W._apply_flower(base))
    except Exception:
        applic = {}
    try:
        from engine.stem.stem import applicable_stem_params
        applic.update(applicable_stem_params(W._apply_stem(base)))
    except Exception:
        pass
    try:
        from engine.leaf.params import applicable_leaf_params
        applic.update(applicable_leaf_params(W._apply_leaf(base)))
    except Exception:
        pass
    try:
        from engine.flower.inflorescence import applicable_infl_params
        _fm = base.get("flower_mode")
        _fm = _fm[0] if isinstance(_fm, (list, tuple)) and _fm else _fm
        applic.update(applicable_infl_params(W._apply_infl(base), _fm or "terminal"))
    except Exception:
        pass
    try:
        from engine.flower.placement import applicable_plant_params
        _fm0 = base.get("flower_mode")
        _fm0 = _fm0[0] if isinstance(_fm0, (list, tuple)) and _fm0 else _fm0
        applic.update(applicable_plant_params(_fm0 or "terminal"))
    except Exception:
        pass
    try:
        from engine.flower.full import applicable_organ_params
        applic.update(applicable_organ_params(W._apply_organ(base)))
    except Exception:
        pass
    try:
        # 形状曲线 vs 滑杆：曲线串非空 ⇒ 对应滑杆被**取代**（docs/10 §3.1.7）
        from engine.morph.sources import curve_mode_applicability
        _s = W._apply(base, W.Sources(**W.PRESETS["violet"]))
        applic.update(curve_mode_applicability(_s))
    except Exception:
        pass

    def _cls(k, st, note):
        if k in applic:
            ok, why = applic[k]
            if not ok:
                return "⚪ 条件参数·不适用", why
        if note.startswith("非数值") or note == "skip":
            return "跳过", note
        if st == "read" and "无变化" in note:
            return "⚠ 读了但无变化", note
        if st == "read":
            return "✓ 活参数", note
        if "Δ" in note or "结构变了" in note:
            return "⚠ 未读但有影响", note
        return "❌ 死参数", note

    # ---------- 合法区间（Sources._BOUNDS / FLOWER_PARAM_META）----------
    try:
        from engine.morph.sources import _BOUNDS as _SRC_BOUNDS
    except Exception:
        _SRC_BOUNDS = {}
    _FL_META = {m[0]: (float(m[1]), float(m[2])) for m in W.FLOWER_PARAM_META}

    def _bounds(k):
        if k in _FL_META:
            return _FL_META[k]
        if k in _SRC_BOUNDS:
            try:
                return (float(_SRC_BOUNDS[k][0]), float(_SRC_BOUNDS[k][1]))
            except Exception:
                return None
        return None

    def _perturb(k, v0, rel, int_keys=None):
        """在**合法区间内**改一个值；返回 (新值, 说明)。改不动 ⇒ (None, 原因)。"""
        if int_keys is None:
            int_keys = _INT_KEYS
        b = _bounds(k)
        lo, hi = (b if b else (None, None))
        if k in int_keys:
            cand = [v0 + 1.0, v0 - 1.0]
            for c in cand:
                if lo is not None and c < lo:
                    continue
                if hi is not None and c > hi:
                    continue
                return c, ""
            return None, "整数参数已到区间端点"
        delta = abs(float(v0)) * rel if v0 else 0.05
        if v0 < 0:
            cands = [abs(float(v0)), float(v0) - delta]
            note = "负值哨兵(改绝对值)"
        elif v0 == 0:
            cands = [delta]
            note = "零值(改绝对量)"
        else:
            cands = [float(v0) + delta, float(v0) - delta]
            note = ""
        for c in cands:
            if lo is not None and c < lo - 1e-12:
                continue
            if hi is not None and c > hi + 1e-12:
                continue
            if abs(c - float(v0)) < 1e-12:
                continue
            return c, note
        return None, "参数已到区间端点，改不动"

    # ---------- 枚举取值表（改成一个**不同的合法值**）----------
    _ENUM_CHOICES = {}
    try:
        for _nm in ("ENUM_META", "FLOWER_ENUM_META", "ORGAN_ENUM_META",
                    "STEM_ENUM_META", "LEAF_ENUM_META", "INFL_ENUM_META",
                    "BUD_ENUM_META"):
            for _e in getattr(W, _nm, []) or []:
                if len(_e) >= 3 and isinstance(_e[-1], (list, tuple)):
                    # 3 元组 = (名, 说明, 取值)；4 元组 = (模块, 名, 说明, 取值)
                    _key = _e[1] if len(_e) >= 4 else _e[0]
                    _ENUM_CHOICES[_key] = list(_e[-1])
                elif len(_e) == 2 and isinstance(_e[1], (list, tuple)):
                    _ENUM_CHOICES[_e[0]] = list(_e[1])
    except Exception:
        pass

    def _is_hsl(txt):
        """'H,S,L' 三段颜色串。"""
        parts = str(txt).split(",")
        if len(parts) != 3:
            return False
        try:
            [float(p) for p in parts]
        except Exception:
            return False
        return True

    def _hsl_perturb(k, cur):
        """颜色串：把色相 +30°（或明度 +0.1）。"""
        h, sa, li = [float(p) for p in str(cur).split(",")]
        nh = (h + 30.0) % 360.0
        return "%.6g,%.6g,%.6g" % (nh, sa, li), "颜色改色相(%g→%g)" % (h, nh)

    def _enum_perturb(k, cur):
        """枚举的**全部其它合法取值**（排除同名）。

        语义：**任一**取值能让几何变化 ⇒ 该参数就是活的
        （例：叶基 attenuate→cuneate 等价，但 →cordate 明显变）。
        """
        ch = _ENUM_CHOICES.get(k)
        if not ch:
            return None, ""
        cs = [str(c) for c in ch if c is not None
              and str(c).lower() != str(cur).lower()]
        return cs, ""

    def _curve_perturb(k, cur):
        """曲线串（'v:val[:slope],...'）⇒ 改一个节点的 val。"""
        import re as _re
        parts = [p for p in str(cur).split(",") if p.strip()]
        if not parts:
            return None, ""
        for i, pt in enumerate(parts):
            seg = pt.split(":")
            if len(seg) < 2:
                continue
            try:
                v = float(seg[1])
            except Exception:
                continue
            nv = v + 0.15 if v <= 0 else v - 0.15
            seg[1] = ("%.6g" % nv)
            new = ",".join(parts[:i] + [":".join(seg)] + parts[i + 1:])
            return new, "曲线改节点(%s)" % seg[0]
        return None, "曲线格式无法扰动"

    # ---------- 布尔参数表（按**目标类型**判定，不是按 qs 里的字符串）----------
    _BOOL_PARAMS = set()
    _INT_TARGET_PARAMS = set()
    try:
        import dataclasses as _dc
        from engine.flower.full import FlowerOrganParams
        from engine.flower.assemble import FlowerParams
        from engine.morph.sources import Sources
        for _kls in (FlowerOrganParams, FlowerParams, Sources):
            for _f in _dc.fields(_kls):
                _ty = str(_f.type)
                if _f.type is bool or _ty == "bool":
                    _BOOL_PARAMS.add(_f.name)
                elif _f.type is int or _ty == "int":
                    _INT_TARGET_PARAMS.add(_f.name)
    except Exception:
        pass
    _INT_KEYS = tuple(sorted(_INT_TARGET_PARAMS | set(globals()["_INT_KEYS"])))

    all_rows = []
    t0 = time.time()
    if args.all and args.jobs > 1 and not args.json:
        # **按 section 并行**（子进程）：每个 section 独立跑，父进程合并
        import subprocess, tempfile
        _secs = ("flower", "leaf", "stem", "organ", "inflorescence", "top")
        _td = tempfile.mkdtemp(prefix="pec_")
        _procs = []
        for _s in _secs:
            _jf = Path(_td) / ("%s.json" % _s)
            _cmd = [sys.executable, str(ROOT / "tools" / "param_exec_check.py"),
                    args.preset, "--section", _s, "--json", str(_jf)]
            if args.required:
                _cmd.append("--required")
            if args.fast:
                _cmd.append("--fast")
            if args.internals:
                _cmd.append("--internals")
            _procs.append((_s, _jf, subprocess.Popen(_cmd, cwd=str(ROOT),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)))
        merged = []
        for _s, _jf, _p in _procs:
            _p.wait()
            if _jf.exists():
                merged += json.loads(_jf.read_text(encoding="utf-8")).get("rows", [])
        dt = time.time() - t0
        print("== %s / 全部 section ==  用时 %.1fs（%d 进程并行）"
              % (args.preset, dt, len(_procs)))
        cnt = {}
        for _sec, _k, _cls, _note in merged:
            cnt[_cls] = cnt.get(_cls, 0) + 1
        for _c, _n in sorted(cnt.items(), key=lambda kv: -kv[1]):
            print("  %-22s %d" % (_c, _n))
        if args.out:
            _lines = ["# 128 · 参数执行检查（%s / 全 section）" % args.preset, "",
                      "生成：tools/param_exec_check.py %s --all --required --jobs %d"
                      % (args.preset, args.jobs), "",
                      "| section | 参数 | 分类 | 说明 |", "|---|---|---|---|"]
            for _sec, _k, _cls, _note in merged:
                _lines.append("| %s | `%s` | %s | %s |" % (_sec, _k, _cls, _note))
            (ROOT / args.out).write_text("\n".join(_lines) + "\n", encoding="utf-8")
            print("报告 →", args.out)
        return 0
    for sec in targets:
        keys = sec_keys.get(sec) or []
        if not keys:
            continue
        builder = SEC_BUILDER[sec]
        rec = RecordingDict(base)
        ref = builder(rec)
        reads = set(rec.reads)
        rows = []
        for k in keys:
          try:
            q2 = dict(base)
            val = base.get(k)
            pre_note = ""
            # 取"标量值"（preset 里多数是 ["0"] 或 "0" 形式）
            v0 = val[0] if isinstance(val, list) and len(val) else val
            if k in _BOOL_PARAMS:
                # **布尔参数**：qs 里是 '0'/'1' 字符串 ⇒ 只能按 0↔1 翻
                try:
                    fv = float(v0) if not isinstance(v0, bool) else (1.0 if v0 else 0.0)
                except Exception:
                    fv = 0.0
                # **用 '1'/'0' 字符串**：qs 里布尔就是字符串形式（"1.0" 会被当成 False）
                nv = "0" if fv >= 0.5 else "1"
                q2[k] = [nv] + list(val[1:]) if isinstance(val, list) else nv
                pre_note = "布尔翻转"
                try:
                    out = builder(q2)
                except Exception as e:
                    rows.append((k, "read" if k in reads else "unread",
                                 f"构建失败:{type(e).__name__}"))
                    continue
                if out[0].shape != ref[0].shape:
                    rows.append((k, "read" if k in reads else "unread", "结构变了"))
                elif _same(ref, out):
                    rows.append((k, "read" if k in reads else "unread", "无变化"))
                else:
                    rows.append((k, "read" if k in reads else "unread",
                                 "Δ几何%.4g Δ色%.4g" % (float(abs(out[0] - ref[0]).max()),
                                                         float(abs(out[1] - ref[1]).max()))))
                continue
            if isinstance(v0, bool):
                # **布尔参数**：只能翻转（改数值会被当成 False）
                q2[k] = [not v0] + list(val[1:]) if isinstance(val, list) else (not v0)
                pre_note = "布尔翻转"
                try:
                    out = builder(q2)
                except Exception as e:
                    rows.append((k, "read" if k in reads else "unread",
                                 f"构建失败:{type(e).__name__}"))
                    continue
                rows.append((k, "read" if k in reads else "unread",
                             "结构变了" if out[0].shape != ref[0].shape else
                             ("无变化" if _same(ref, out) else
                              "Δ几何%.4g Δ色%.4g" % (float(abs(out[0] - ref[0]).max()),
                                                      float(abs(out[1] - ref[1]).max())))))
                continue
            if isinstance(v0, str):
                try:
                    f = float(v0)
                except Exception:
                    # **枚举**：改成另一个合法取值；**曲线**：改一个节点
                    nv2, note2 = (None, "")
                    _alts = None
                    if k in _ENUM_CHOICES:
                        _alts, note2 = _enum_perturb(k, v0)
                        if _alts is not None and not _alts:
                            rows.append((k, "read" if k in reads else "unread", "枚举只有一个取值"))
                            continue
                    if _alts is None and ":" in v0:
                        nv2, note2 = _curve_perturb(k, v0)
                    if _alts is None and nv2 is None and "," in v0 and _is_hsl(v0):
                        nv2, note2 = _hsl_perturb(k, v0)
                    if _alts is None and nv2 is None:
                        rows.append((k, "read" if k in reads else "unread",
                                     note2 or "非数值(枚举/曲线)"))
                        continue
                    # **枚举**：逐个试其它取值，任一有变化即判"活"
                    if _alts is not None:
                        hit, tried = None, []
                        for _alt in _alts:
                            q2[k] = [_alt] + list(val[1:]) if isinstance(val, list) else _alt
                            tried.append(_alt)
                            try:
                                out = builder(q2)
                            except Exception:
                                continue
                            if out[0].shape != ref[0].shape:
                                hit = (_alt, "结构变了")
                                break
                            if not _same(ref, out):
                                hit = (_alt, "Δ几何%.4g Δ色%.4g"
                                       % (float(abs(out[0] - ref[0]).max()),
                                          float(abs(out[1] - ref[1]).max())))
                                break
                        if hit is None:
                            rows.append((k, "read" if k in reads else "unread",
                                         "枚举改值都无变化(%s)" % "/".join(tried[:4])))
                        else:
                            rows.append((k, "read" if k in reads else "unread",
                                         "枚举改值(%s→%s) %s" % (v0, hit[0], hit[1])))
                        continue
                    q2[k] = [nv2] + list(val[1:]) if isinstance(val, list) else nv2
                    try:
                        out = builder(q2)
                    except Exception as e:
                        rows.append((k, "read" if k in reads else "unread",
                                     f"构建失败:{type(e).__name__}"))
                        continue
                    if out[0].shape != ref[0].shape:
                        rows.append((k, "read" if k in reads else "unread", "结构变了"))
                    elif _same(ref, out):
                        rows.append((k, "read" if k in reads else "unread",
                                     note2 + " 无变化" if note2 else "无变化"))
                    else:
                        rows.append((k, "read" if k in reads else "unread",
                                     note2 + " Δ几何%.4g Δ色%.4g"
                                     % (float(abs(out[0] - ref[0]).max()),
                                        float(abs(out[1] - ref[1]).max()))))
                    continue
            elif isinstance(v0, (int, float)):
                f = float(v0)
            else:
                rows.append((k, "read" if k in reads else "unread", "非数值"))
                continue
            nv, pnote = _perturb(k, f, args.rel)
            if nv is None:
                rows.append((k, "read" if k in reads else "unread", pnote))
                continue
            pre_note = pnote
            q2[k] = [nv] + list(val[1:]) if isinstance(val, list) else nv
            try:
                out = builder(q2)
            except Exception as e:
                rows.append((k, "read" if k in reads else "unread",
                             f"构建失败:{type(e).__name__}"))
                continue
    
            def _sig(a):
                h = hashlib.md5()
                for part in a:
                    if part is None:
                        continue
                    h.update(np.ascontiguousarray(part).tobytes())
                return h.hexdigest()
    
            same = (out[0].shape == ref[0].shape and out[1].shape == ref[1].shape
                    and _sig(out) == _sig(ref))
            if out[0].shape == ref[0].shape and out[1].shape == ref[1].shape:
                names = ("几何", "色", "厚", "粗糙", "高光", "透光", "色调", "光泽")
                ds = []
                for i in range(2, len(out)):
                    if out[i] is None or ref[i] is None:
                        continue
                    if out[i].shape != ref[i].shape:
                        ds.append((names[i] if i < len(names) else str(i), float("inf")))
                    else:
                        ds.append((names[i] if i < len(names) else str(i),
                                   float(abs(out[i] - ref[i]).max())))
                d0 = float(abs(out[0] - ref[0]).max())
                d1 = float(abs(out[1] - ref[1]).max())
                parts = ["Δ几何%.4g" % d0, "Δ色%.4g" % d1] +                     ["Δ%s%.4g" % (n, d) for n, d in ds]
                if all(d < 1e-12 for d in [d0, d1] + [d for _, d in ds]):
                    delta = "无变化"
                else:
                    delta = " ".join(parts)
            else:
                delta = "结构变了"
            if pre_note:
                delta = (delta if delta == "无变化" else pre_note + " " + delta)
            rows.append((k, "read" if k in reads else "unread",
                         "无变化" if same else str(delta)))
          except Exception as e:
            rows.append((k, "read" if k in reads else "unread", "失败:%s" % type(e).__name__))
        for _r in rows:
            all_rows.append((sec,) + _r)
    rows = all_rows
    dt = time.time() - t0

    print("== %s / %s ==  用时 %.1fs" % (args.preset, ",".join(targets), dt))
    n_alive = n_fake = n_indirect = n_dead = n_skip = n_cond = 0
    out_lines = []
    for sec, k, st, note in rows:
        cls, note2 = _cls(k, st, note)
        if cls.startswith("⚪"):
            n_cond += 1
        elif cls == "跳过":
            n_skip += 1
        elif cls == "⚠ 读了但无变化":
            n_fake += 1
        elif cls == "✓ 活参数":
            n_alive += 1
        elif cls == "⚠ 未读但有影响":
            n_indirect += 1
        else:
            n_dead += 1
        out_lines.append((sec, k, cls, note2))
        if not args.required:
            print("  %-10s %-26s %-22s %s" % (sec, k, cls, note2))
    print("\n活参数 %d | ⚠读了无变化 %d | ⚠未读但有影响 %d | ❌死参数 %d | 跳过 %d | ⚪条件参数 %d"
          % (n_alive, n_fake, n_indirect, n_dead, n_skip, n_cond))

    # ---------- --required：只看**必备 68 条** ----------
    if args.required:
        req_path = ROOT / "schemas" / "_preset_required.json"
        req = json.loads(req_path.read_text(encoding="utf-8"))
        # **有效必备清单**：与 `engine/qa/preset_completeness_check.py` 同口径
        #   · applies_to 不满足 ⇒ 该参数对本 preset 不适用（跳过）
        #   · 该器官的扁平参数表里根本没有这个参数名 ⇒ 不适用（跳过）
        try:
            import engine.qa.preset_completeness_check as _PC
            _bs = _PC._builders()
            _ip = W._apply_infl(base)
        except Exception:
            _bs, _ip = {}, None
        want = []
        skipped = []
        for sec, items in (req.get("sections") or {}).items():
            for it in items:
                if not it.get("required"):
                    continue
                _ap = it.get("applies_to")
                if _ap:
                    _ok = True
                    for _k, _v in _ap.items():
                        if sec == "inflorescence" and _k == "inflorescence_type":
                            if str(getattr(_ip, "inflorescence_type", "")) != str(_v):
                                _ok = False
                    if not _ok:
                        skipped.append((sec, it["param"], "applies_to 不满足"))
                        continue
                _p = it["param"]
                if _bs:
                    try:
                        _cur = _PC._flat(_bs[sec](base))
                    except Exception:
                        _cur = {}
                    if not any(k.split(".")[-1] == _p for k in _cur):
                        skipped.append((sec, _p, "该器官无此参数"))
                        continue
                want.append((sec, _p))
        idx = {(sec, k): (cls, note) for sec, k, cls, note in out_lines}
        print("（按官方口径不适用而跳过 %d 条）" % len(skipped))
        print("\n== 必备 %d 条 ==" % len(want))
        cnt = {}
        miss = []
        for sec, param in want:
            cls, note = idx.get((sec, param), ("—未测—", ""))
            if cls == "—未测—":
                # 该参数在别的 section 节点里（如郁金香的 branch_angle_deg 在花序节点）
                for (s2, k2), (c2, n2) in idx.items():
                    if k2 == param:
                        cls, note = c2, note + "（在 %s 段测）" % s2
                        break
            cnt[cls] = cnt.get(cls, 0) + 1
            if cls in ("❌ 死参数", "⚠ 读了但无变化", "—未测—"):
                miss.append((sec, param, cls, note))
        for cls, n in sorted(cnt.items(), key=lambda kv: -kv[1]):
            print("  %-22s %d" % (cls, n))
        if miss:
            print("\n需要处理的：")
            for sec, param, cls, note in miss:
                print("  %-10s %-28s %-16s %s" % (sec, param, cls, note))
        out_lines = [(sec, k, cls, note) for sec, k, cls, note in out_lines
                     if (sec, k) in set(want)]

    if args.json:
        Path(args.json).write_text(json.dumps(
            {"rows": [[s, k, c, n] for s, k, c, n in out_lines]}, ensure_ascii=False),
            encoding="utf-8")
    if args.out:
        lines = ["# 128 · 参数执行检查（%s / %s）" % (args.preset, ",".join(targets)), "",
                 "生成：tools/param_exec_check.py %s --section %s%s"
                 % (args.preset, ",".join(targets), " --required" if args.required else ""), "",
                 "| section | 参数 | 分类 | 说明 |", "|---|---|---|---|"]
        for sec, k, cls, note in out_lines:
            lines.append("| %s | `%s` | %s | %s |" % (sec, k, cls, note))
        (ROOT / args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("报告 →", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
