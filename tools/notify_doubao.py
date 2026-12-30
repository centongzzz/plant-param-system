#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**把消息发进豆包（Doubao）macOS 客户端** —— 任务完成/关键节点/报错时的通知通道。

为什么这样做（2026-11-09 实测结论）：
  · 豆包是 Electron 壳（`com.bot.pc.doubao`），URL scheme 只有 `doubaoapp:`（仅能拉起窗口，
    **不能预填消息**）；它没有 AppleScript 字典，AX 树只暴露到 group（web 内容没有 AXTextArea）
    ⇒ 不能用 `tell application "Doubao" to ...` 发消息，也不能按控件定位输入框。
  · 可行路径 = **剪贴板粘贴 + 回车**（辅助功能已授权）。实测：`activate` 之后输入框**保持焦点**，
    连按 Cmd+V + Return 即可发送，**不需要点坐标**（因此不受窗口布局/缩放影响）。
  · 兜底：个别情况下焦点不在输入框，用 `--click` 先点一次输入框（按窗口 bounds 相对位置算）。

用法:
    python3 tools/notify_doubao.py "任务完成：短枝簇已实现"          # 直接发
    echo "多行汇报" | python3 tools/notify_doubao.py -              # stdin
    python3 tools/notify_doubao.py --dry-run "看看会发什么"          # 只打印，不注入
    python3 tools/notify_doubao.py "x" --shot /tmp/after.png        # 发送后截图留证

退出码: 0 发出（注入成功）；2 环境不可用（无豆包/无 cliclick/无辅助功能）；1 其他失败。
⚠ 失败**不应该阻塞主任务**：调用方用 `|| true`（或 try/except）包住即可。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

APP = "Doubao"
CLICLICK = "/opt/homebrew/bin/cliclick"


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def activate():
    """把豆包拉到最前（已运行则 activate，未运行则 open -a）。"""
    r = sh(["osascript", "-e", 'tell application "%s" to activate' % APP])
    if r.returncode != 0:
        sh(["open", "-a", "Doubao"])
        time.sleep(1.5)
    time.sleep(0.8)


def window_bounds():
    """返回 (x, y, w, h)；失败返回 None。"""
    r = sh(["osascript", "-e",
            'tell application "System Events" to tell process "%s" '
            'to get {position, size} of window 1' % APP])
    if r.returncode != 0:
        return None
    try:
        parts = [int(float(v)) for v in r.stdout.strip().replace(" ", "").split(",")]
        return parts[0], parts[1], parts[2], parts[3]
    except Exception:
        return None


def click_input(b):
    """点击输入框：窗口底部中间偏左（输入框横跨中下部，避开右下角语音/发送按钮）。"""
    x, y, w, h = b
    px = x + int(w * 0.42)
    py = y + h - int(h * 0.083)        # 实测：距窗口底 ~8.3%H 处即输入框
    if os.path.exists(CLICLICK):
        sh([CLICLICK, "c:%d,%d" % (px, py)])
    else:                              # 兜底：osascript 点击
        sh(["osascript", "-e",
            'tell application "System Events" to click at {%d, %d}' % (px, py)])
    time.sleep(0.4)
    return px, py


def send_text(text):
    subprocess.run(["pbcopy"], input=text, text=True, check=True)
    # 粘贴（剪贴板比逐字 keystroke 稳，长中文/换行都不会丢）
    sh(["osascript", "-e", 'tell application "System Events" to keystroke "v" using command down'])
    time.sleep(0.6)
    sh(["osascript", "-e", 'tell application "System Events" to key code 36'])
    time.sleep(0.8)


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("text", nargs="?", default="-", help="消息正文；`-` 表示读 stdin")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--shot", default=None, help="发送后截图路径（留证）")
    ap.add_argument("--prefix", default="【DSH·植物引擎】")
    ap.add_argument("--click", action="store_true",
                    help="先点一次输入框（焦点丢失时的兜底；默认不点，直接粘贴）")
    a = ap.parse_args(argv)

    text = sys.stdin.read() if a.text == "-" else a.text
    text = (a.prefix + " " + text).strip() if a.prefix else text.strip()
    if not text:
        print("✗ 空消息")
        return 1
    print("[notify_doubao] 将发送 %d 字：%s" % (len(text), text.replace("\n", " ⏎ ")[:120]))

    b = window_bounds()
    if b is None:
        print("✗ 找不到豆包窗口（应用没启动 / 辅助功能未授权？）")
        return 2
    print("[notify_doubao] 窗口 bounds = %s" % (b,))
    if a.dry_run:
        print("[notify_doubao] --dry-run：不注入")
        return 0

    activate()
    if a.click:
        b = window_bounds() or b
        px, py = click_input(b)
        print("[notify_doubao] 点击输入框 (%d, %d)" % (px, py))
    send_text(text)
    print("[notify_doubao] ✓ 已粘贴并回车")
    if a.shot:
        sh(["screencapture", "-x", a.shot])
        print("[notify_doubao] 截图 → %s" % a.shot)
    return 0


if __name__ == "__main__":
    sys.exit(main())
