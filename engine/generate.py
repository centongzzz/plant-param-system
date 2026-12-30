# -*- coding: utf-8 -*-
"""程序化生成引擎 · 统一入口。

**这是整个项目的唯一对外入口。**

用法（命令行）：
    python3 -m engine.generate petal                     # 模板 → out/petal/
    python3 -m engine.generate petal --size 2048
    python3 -m engine.generate petal --archive data/x.json --outdir out/
    python3 -m engine.generate --list                    # 列出支持的器官

用法（代码）：
    from engine.generate import generate
    result = generate("petal", size=1024, outdir="/tmp/out")
    print(result.summary())

工作流（docs/70 §4.1）：
    ① 加载档案 → ② Schema 校验 → ③ 解析（模板合并+回退）→ ④ 选生成器
    → ⑤ 七阶段生成 → ⑥ 写产物 + sidecar → ⑦ 数字验收
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from .loader import load_archive, load_template
from .resolve import ResolvedProfile, resolve
from .geom.registry import get_generator, list_supported

__all__ = ["generate", "generate_from_file", "main"]


def generate(organ_code: str, archive: dict[str, Any] | None = None,
             size: int = 1024, outdir: str | Path | None = None,
             basename: str | None = None,
             stages: set[str] | None = None,
             template: dict[str, Any] | None = None) -> Any:
    """生成一个器官。

    Args:
        organ_code: 器官 code（petal / sepal / ...）
        archive: 档案 dict；None 则用模板态
        size: 贴图边长
        outdir: 输出目录；None 则不落盘
        basename: 文件名前缀
        stages: 只跑指定阶段（调试）
        template: 自定义模板；None 则按 organ_code 加载

    Returns:
        生成器的结果对象（LaminaResult 等）
    """
    # ① 加载
    if archive is None:
        archive = load_template(organ_code)
        source_kind = "template"
    else:
        source_kind = "instance"

    # ③ 解析
    rp: ResolvedProfile = resolve(archive, organ_code,
                                  template=template, source_kind=source_kind)

    # ④ 选生成器
    gen = get_generator(organ_code)

    # ⑤–⑦ 生成 + 输出 + 验收
    return gen.generate(rp, size=size, outdir=outdir,
                        basename=basename, stages=stages)


def generate_from_file(path: str | Path, size: int = 1024,
                       outdir: str | Path | None = None) -> Any:
    """从 JSON 档案文件生成。器官 code 从档案的 species.organ_code 读取。"""
    archive = load_archive(path)
    sp = archive.get("species") or {}
    organ = sp.get("organ_code") or sp.get("organ_type")
    if not organ:
        raise ValueError("档案缺少 species.organ_code，无法确定器官类型")
    return generate(organ, archive, size=size, outdir=outdir)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m engine.generate",
        description="程序化生成植物器官贴图")
    ap.add_argument("organ", nargs="?", help="器官 code，如 petal")
    ap.add_argument("--archive", help="档案 JSON 路径（默认用模板）")
    ap.add_argument("--size", type=int, default=1024, help="贴图边长（默认 1024）")
    ap.add_argument("--outdir", default="out", help="输出目录（默认 out/）")
    ap.add_argument("--name", help="文件名前缀")
    ap.add_argument("--stages", help="只跑指定阶段，逗号分隔")
    ap.add_argument("--list", action="store_true", help="列出支持的器官")
    args = ap.parse_args(argv)

    if args.list:
        print("支持的器官:", ", ".join(list_supported()))
        return 0

    if not args.organ and not args.archive:
        ap.print_help()
        return 2

    stages = set(s.strip() for s in args.stages.split(",")) if args.stages else None

    if args.archive:
        result = generate_from_file(args.archive, size=args.size, outdir=args.outdir)
    else:
        result = generate(args.organ, size=args.size, outdir=args.outdir,
                          basename=args.name, stages=stages)

    print(result.summary())
    if result.paths:
        print("\n产物:")
        for k, p in result.paths.items():
            print("  %-10s %s" % (k, p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
