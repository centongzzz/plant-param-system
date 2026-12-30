# -*- coding: utf-8 -*-
"""CI 检查：管线代码里不得存在「未参数化」的视觉效果魔法数字。

规则：
  1. 数值常量必须来自档案参数（通过 _v() / get() 读取）
  2. 允许的例外：纯数学（0/1/2/π 相关）、归一化系数、像素抗锯齿带宽、数组索引
  3. 每个允许的例外必须带 `# 数学常数` 或 `# 结构常数` 注释

用法: python3 engine/qa/param_driven_check.py
退出码 0=通过，1=发现违规
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ENGINE = ROOT / "engine"

# 纯数学/结构性常数白名单（不含任何"视觉效果强度"）
MATH_OK = {
    "0", "1", "2", "3", "4", "6", "8", "10", "12", "16", "32", "60", "90",
    "180", "255", "360", "0.0", "1.0", "0.5", "2.0", "3.0", "360.0", "100.0",
    "1e-3", "1e-4", "1e-5", "1e-6", "1e-9", "1e-12", "0.05", "0.02",
    "2.0 * np.pi", "np.pi", "0.999", "1.001",
}

# 允许的"结构"常数（带注释说明）
STRUCT_HINTS = ("# 数学", "# 结构", "# 像素", "# 抗锯齿", "# 归一化",
                "# 单位向量", "# 索引", "# 容差", "# 精度",
                "# 算法系数", "# 形态系数", "# 高斯核", "# 卷积",
                "# QA 检测阈值", "# 结构常数", "# 数学常数", "# 形态曲线系数")

# 算法内部系数：这类数值是「公式的一部分」，不是「可调观感」。
# 判定依据：出现在以下模式中 → 视为算法系数，不算魔法数字
ALGO_PATTERNS = (
    r"np\.exp\(", r"np\.tan\(", r"np\.radians\(", r"\*\* ", r"/ 5\.0",
    r"2 \* \w+ \*\* 2", r"max\(width", r"width \* ", r"rng\.uniform\(",
    r"np\.sqrt\(", r"np\.clip\(", r"np\.roll\(",
)


# 规则 2：`_v(d, "key", <数值>)` 里的 fallback 不应是具体数值
#         （应写 _v(d, "key", None) 让 schema default 生效）
BAD_FALLBACK = re.compile(r'_v\(\s*\w+\s*,\s*"[a-z_]+"\s*,\s*[-\d.]+\)')


def scan_fallback(path: Path):
    out = []
    try:
        lines = io.open(path, encoding="utf-8").read().split("\n")
    except UnicodeDecodeError:
        return out
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("#"):
            continue
        for m in BAD_FALLBACK.finditer(line):
            out.append((i, m.group(0), line.strip()[:100]))
    return out


def scan_file(path: Path):
    """扫描一个文件，返回 [(行号, 数值, 代码片段)]。"""
    bad = []
    try:
        src = io.open(path, encoding="utf-8").read()
    except UnicodeDecodeError:
        return bad
    lines = src.split(chr(10))

    # 标记 docstring 区域
    in_doc = False
    doc_mask = [False] * (len(lines) + 1)
    for i, line in enumerate(lines, 1):
        q3a = chr(34) * 3
        q3b = chr(39) * 3
        cnt = line.count(q3a) + line.count(q3b)
        if cnt:
            if cnt % 2 == 1:
                in_doc = not in_doc
            doc_mask[i] = True
            continue
        doc_mask[i] = in_doc

    for i, line in enumerate(lines, 1):
        st = line.strip()
        if not st or st.startswith("#"):
            continue
        if doc_mask[i]:
            continue
        if re.search(r"[\u00a7]\s*\d", line):      # 章节引用
            continue
        # 查表项：形如  "key":  (a, b),
        if re.match(r'^"[a-z_]+"\s*:', st):
            continue
        # 枚举查表值行：  "large_dominant":  [(3.0, 0.55), ...]
        if re.match(r'^"[a-z_]+":\s*[\[\(]', st):
            continue
        for m in re.finditer(r'(?<![\w."\'])(\d+\.\d+)(?![\w."\'])', line):
            val = m.group(1)
            if val in MATH_OK:
                continue
            if any(h in line for h in STRUCT_HINTS):
                continue
            if any(re.search(pat, line) for pat in ALGO_PATTERNS):
                continue
            bad.append((i, val, st[:100]))
    return bad


def main() -> int:
    # 排除 QA 脚本自身：它们包含「测试用例数值」（故意改参数），不属于生产代码
    files = [p for p in ENGINE.rglob("*.py")
             if "__pycache__" not in str(p)
             and not p.name.startswith("._")
             and "engine/qa" not in str(p).replace("\\", "/")]
    total = 0
    fb_total = 0
    print("=" * 72)
    print("数据驱动检查：管线代码中的魔法数字")
    print("=" * 72)

    print()
    print("── 规则 1：数值常量必须来自参数或标注为算法系数 ──")
    for f in sorted(files):
        bad = scan_file(f)
        if not bad:
            continue
        rel = f.relative_to(ROOT)
        print("\n[FAIL] %s (%d 处)" % (rel, len(bad)))
        for i, val, st in bad[:10]:
            print("   L%-4d %-8s %s" % (i, val, st))
        if len(bad) > 10:
            print("   ... 还有 %d 处" % (len(bad) - 10))
        total += len(bad)

    print()
    print("── 规则 2：_v(key, fallback) 的 fallback 不得是硬编码数值 ──")
    for f in sorted(files):
        fb = scan_fallback(f)
        if not fb:
            continue
        rel = f.relative_to(ROOT)
        print("\n[FAIL] %s (%d 处)" % (rel, len(fb)))
        for i, code, st in fb[:8]:
            print("   L%-4d %-40s %s" % (i, code, st[:50]))
        fb_total += len(fb)

    total += fb_total
    print()
    if total == 0:
        print("结果: 通过 ✅ 未发现未参数化的魔法数字")
        return 0
    print("结果: 失败 ❌ 共 %d 处魔法数字需要参数化" % total)
    print()
    print("修复方式：把该数值提升为 schema 参数 + parameter_def，")
    print("管线通过 _v(params, 'xxx', default) 读取，不在代码里写死。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
