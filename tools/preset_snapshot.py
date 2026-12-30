#!/usr/bin/env python3
"""把当前 preset 存成一份带序号的版本快照（调试过程中每一步都留档）。

为什么需要（2026-11-29 振东要求）：调形的时候经常"第二版最好看"，但随手改下去就把它覆盖了。
所以每改一轮就 `--tag` 记一句，事后能精确回到任意一版。

用法：
    python3 tools/preset_snapshot.py twin_trunk_01 --tag sparse --note "叶子少的一版"
    python3 tools/preset_snapshot.py --list twin_trunk_01
    python3 tools/preset_snapshot.py twin_trunk_01 --restore v01

落盘：presets/_versions/<slug>/vNN__<tag>.json + manifest.json（记时间/三组统计/截图名）
统计直接从 /api/plant 拉（服务在跑就用活的，没跑就跳过）。
"""
from __future__ import annotations
import argparse, json, re, shutil, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS = ROOT / "presets"
VERS = PRESETS / "_versions"
API = "http://127.0.0.1:8770/api/plant?preset="


def stats(slug: str) -> dict:
    try:
        with urllib.request.urlopen(API + slug, timeout=120) as r:
            d = json.load(r)["stats"]
        return {k: d.get(k) for k in ("tris", "n_branches", "n_leaves", "n_flowers",
                                      "height_mm", "diameter_mm")}
    except Exception as e:
        return {"error": str(e)[:80]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", nargs="?")
    ap.add_argument("--tag", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--shot", default="", help="截图文件名（可选，只记名不拷贝）")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--restore", default="", help="恢复某一版（v01/v02…）")
    a = ap.parse_args(argv)
    if not a.slug:
        ap.error("需要 slug")

    d = VERS / a.slug
    d.mkdir(parents=True, exist_ok=True)
    man_p = d / "manifest.json"
    man = json.loads(man_p.read_text(encoding="utf-8")) if man_p.exists() else []

    if a.list:
        for m in man:
            print("%-4s %-18s %s  tri=%-8s leaves=%-5s branch=%-5s  %s"
                  % (m["ver"], m.get("tag", ""), m["at"][:19], m["stats"].get("tris"),
                     m["stats"].get("n_leaves"), m["stats"].get("n_branches"), m.get("note", "")))
        return 0

    if a.restore:
        src = d / ("%s.json" % a.restore)
        if not src.exists():
            hits = sorted(d.glob(a.restore + "*.json"))
            if not hits:
                sys.exit("没有这一版：%s" % a.restore)
            src = hits[0]
        shutil.copyfile(src, PRESETS / ("%s.json" % a.slug))
        print("已恢复 %s ← %s" % (a.slug, src.name))
        return 0

    src = PRESETS / ("%s.json" % a.slug)
    if not src.exists():
        sys.exit("preset 不存在：%s" % src)
    n = len(man) + 1
    ver = "v%02d" % n
    dst = d / ("%s%s.json" % (ver, ("__" + a.tag) if a.tag else ""))
    shutil.copyfile(src, dst)
    man.append({"ver": ver, "tag": a.tag, "note": a.note, "shot": a.shot,
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "stats": stats(a.slug)})
    man_p.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print("快照 %s → %s" % (ver, dst.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
