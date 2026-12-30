#!/usr/bin/env bash
# ============================================================================
# 一条命令看整株模型 —— 材质 / 灯光 / 相机 已全部自动装配
#
#   ./tools/plant_view.sh lavender                 # 预设名 → 生成 → 开 Blender GUI 看
#   ./tools/plant_view.sh exports/lavender.ply     # 已有模型 → 开 Blender GUI 看
#   ./tools/plant_view.sh --render lavender        # 无界面出图 → exports/lavender.png
#   ./tools/plant_view.sh --render --view hero lavender --res 1600x2000
#   ./tools/plant_view.sh --blend exports/lavender_env.blend lavender   # 存 .blend 可双击打开
#
# 为什么需要这一步：
#   PLY 只存**顶点色**，不存材质。直接拖进 Blender 是白模 —— 因为 Blender
#   不会"看到顶点色就自动建材质"。手动要连三个节点
#   （Color Attribute → Principled Base Color → Output）、配三点灯、摆相机。
#   本脚本把这些固定下来，作为**唯一入口**。
#
# 装配内容（见 tools/plant_env.py）：
#   · 材质：Color Attribute(层名 Col) → Principled，含 roughness/sheen/subsurface
#   · 灯光：三点 SUN（key/fill/rim）+ 世界环境光
#   · 相机：把 8 个包围盒角点精确拟合进视锥（不是"固定倍数"，避免切掉模型）
#   · 朝向：PLY 长轴 +Y → 绕 X +90° 立起（+Z 朝上）
#
# 可选环境变量：BLENDER_BIN 覆盖 Blender 路径
# ============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
BLENDER_SH="/Volumes/flash/Game Dev/tools/blender/blender.sh"
PY=/opt/homebrew/bin/python3

RENDER=0; VIEW="side"; RES="1200x1500"; ENGINE="EEVEE"; SAMPLES=96; TARGET=""; BLEND=""
CINE=0; FRAMING="hero"; FSTOP="3.2"; DEVICE="auto"; BOUNCES=""; BG="studio"; OUT_ARG=""; WORLD=""; LIGHTX=""; EXP=""; VT=""; FLOOR=0
while [ $# -gt 0 ]; do
  case "$1" in
    --render)   RENDER=1; shift ;;
    --view)     VIEW="$2"; shift 2 ;;
    --res)      RES="$2"; shift 2 ;;
    --engine)   ENGINE="$2"; shift 2 ;;
    --samples)  SAMPLES="$2"; shift 2 ;;
    --blend)    BLEND="$2"; shift 2 ;;
    --cinematic) CINE=1; shift ;;
    --framing)  FRAMING="$2"; shift 2 ;;
    --fstop)    FSTOP="$2"; shift 2 ;;
    --device)   DEVICE="$2"; shift 2 ;;      # auto|metal|cuda|optix|cpu
    --bounces)  BOUNCES="$2"; shift 2 ;;
    --bg)       BG="$2"; shift 2 ;;           # studio|white
    --out)      OUT_ARG="$2"; shift 2 ;;      # 渲染输出路径（默认 exports/<模型名>.png）
    --world)    WORLD="$2"; shift 2 ;;
    --light-scale) LIGHTX="$2"; shift 2 ;;
    --exposure) EXP="$2"; shift 2 ;;
    --view-transform) VT="$2"; shift 2 ;;
    --keep-floor) FLOOR=1; shift ;;
    -h|--help)  sed -n '2,25p' "$0"; exit 0 ;;
    *)          TARGET="$1"; shift ;;
  esac
done
[ -z "$TARGET" ] && { echo "用法: $0 [--render] [--view side|front|top|hero] <预设名 | 模型文件>" >&2; exit 2; }

# ---- ① 解析目标：预设名 or 已有文件 ----
if [ -f "$TARGET" ]; then
  MODEL="$TARGET"
else
  if [ ! -f "$ROOT/presets/$TARGET.json" ]; then
    echo "找不到预设或文件: $TARGET" >&2
    echo "可用预设:" >&2; ls "$ROOT/presets" | sed 's/\.json$//' | sed 's/^/  /' >&2
    exit 2
  fi
  echo "▶ 生成: $TARGET"
  MODEL="$("$PY" "$ROOT/tools/plant_export.py" "$TARGET" | tail -1)"
fi

# ---- ② 跑 Blender ----
ARGS=(--factory-startup -P "$ROOT/tools/plant_env.py" --
      --file "$MODEL" --view "$VIEW" --res "$RES" --engine "$ENGINE" --samples "$SAMPLES"
      --device "$DEVICE")
[ -n "$BLEND" ] && ARGS+=(--save-blend "$BLEND")
if [ "$CINE" = "1" ]; then
  ARGS+=(--cinematic --framing "$FRAMING" --fstop "$FSTOP" --bg "$BG")
  [ -n "$BOUNCES" ] && ARGS+=(--bounces "$BOUNCES")
  [ -n "$WORLD" ] && ARGS+=(--world "$WORLD")
  [ -n "$LIGHTX" ] && ARGS+=(--light-scale "$LIGHTX")
  [ -n "$EXP" ] && ARGS+=(--exposure "$EXP")
  [ -n "$VT" ] && ARGS+=(--view-transform "$VT")
  [ "$FLOOR" = "1" ] && ARGS+=(--keep-floor)
fi

if [ "$RENDER" = "1" ]; then
  OUT="${OUT_ARG:-$ROOT/exports/$(basename "${MODEL%.*}").png}"
  echo "▶ 渲染 → $OUT"
  "$BLENDER_SH" -b "${ARGS[@]}" --render "$OUT"
  echo "✓ $OUT"
else
  echo "▶ 打开 Blender GUI（关掉窗口即退出）"
  "$BLENDER_SH" "${ARGS[@]}"
fi
