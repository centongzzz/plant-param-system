# -*- coding: utf-8 -*-
"""QA 依赖路径的**唯一出处**（2026-11-03 起因）。

**为什么不再用 `/tmp/plant-venv`**：
`/tmp` 会被系统清理（本次实测：venv 与几何基线一起被清掉），
于是门禁里 `… | grep 结果` 这类命令**什么都没跑却看起来通过** ——
最危险的失败模式。⇒

* venv 放在**工作区之外**（`Game Dev/tools/plant-venv`），
  不占工作区体积（634MB，工作区有 100MB 上限规矩）
* 几何基线快照放在**仓库内**（`engine/qa/geo_baseline.json`）
* 解释器路径集中在本文件，其它脚本一律引用，**不再散落硬编码**

优先级：
    1. 环境变量 `PLANT_SCHEMA_PYTHON`
    2. 仓库内 `.venv/`
    3. 工作区外 `../tools/plant-venv/`  ← **当前实际使用**
    4. `sys.executable`
    5. 系统 `python3`
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTER_TOOLS = os.path.join(os.path.dirname(ROOT), "tools")


def candidates():
    """按优先级列出候选解释器。"""
    env = os.environ.get("PLANT_SCHEMA_PYTHON")
    cands = []
    if env:
        cands.append(env)
    cands.append(os.path.join(ROOT, ".venv", "bin", "python3"))
    cands.append(os.path.join(ROOT, ".venv", "bin", "python"))
    cands.append(os.path.join(OUTER_TOOLS, "plant-venv", "bin", "python"))
    cands.append(sys.executable)
    cands.append("python3")
    seen, out = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def resolve():
    """返回**可用**的解释器路径（带 jsonschema 的）；找不到返回 None。

    判定方式：真的跑一次 `import jsonschema`（不看文件是否存在）——
    venv 可能存在但没装包。
    """
    import subprocess
    for c in candidates():
        try:
            r = subprocess.run([c, "-c", "import jsonschema"],
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                return c
        except Exception:
            continue
    return None


def require():
    """取解释器；找不到就**报错退出**（绝不能静默跳过门禁）。"""
    c = resolve()
    if c is None:
        print("[FAIL] 找不到带 jsonschema 的解释器 —— 门禁无法运行。", file=sys.stderr)
        print("       修复： python3 -m venv \"%s\" && \"%s/bin/pip\" install jsonschema"
              % (os.path.join(OUTER_TOOLS, "plant-venv"),
                 os.path.join(OUTER_TOOLS, "plant-venv")), file=sys.stderr)
        print("       或指定： PLANT_SCHEMA_PYTHON=/path/to/python3", file=sys.stderr)
        raise SystemExit(2)
    return c


if __name__ == "__main__":
    print(require())
