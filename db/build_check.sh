#!/usr/bin/env bash
# =============================================================================
# db/build_check.sh — 一键：建库 → 灌种子 → 跑示例查询 → 输出结果
#
# 用法
#   ./db/build_check.sh                 # 临时库跑完整验证（含演示夹具）
#   ./db/build_check.sh --no-fixture    # 只跑结构验证，不灌演示夹具
#   ./db/build_check.sh --db out.db    # 输出到指定文件
#
# 依赖：sqlite3（可选，用于额外跑一次纯 SQL 建库）、python3（标准库即可）
# =============================================================================
set -euo pipefail

DB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$DB_DIR/.." && pwd)"

FIXTURE_FLAG="--fixture"
DB_ARG=""
for a in "$@"; do
  case "$a" in
    --no-fixture) FIXTURE_FLAG="" ;;
    --db) shift; DB_ARG="--db $1" ;;
    --db=*) DB_ARG="--db ${a#--db=}" ;;
  esac
done

echo "================================================================"
echo "  植物参数化模板体系 · 数据库构建与检查"
echo "================================================================"
echo "  项目根: $PROJECT_ROOT"
echo

# --- 步骤 1: 用 sqlite3 CLI 裸跑一遍 DDL，确认纯 SQL 路径也通 --------------
TMP_SQL_DB="$(mktemp -t plant_params_sql_XXXXXX.db)"
cleanup() { rm -f "$TMP_SQL_DB"; }
trap cleanup EXIT

echo "── 步骤 1/4 · sqlite3 CLI 执行 schema.sql + 种子 ──"
if command -v sqlite3 >/dev/null 2>&1; then
  sqlite3 "$TMP_SQL_DB" < "$DB_DIR/schema.sql"
  sqlite3 "$TMP_SQL_DB" < "$DB_DIR/seed_enums.sql"
  sqlite3 "$TMP_SQL_DB" < "$DB_DIR/seed_parameter_defs.sql"
  echo "   ✓ sqlite3 CLI 路径执行成功"
  sqlite3 "$TMP_SQL_DB" "SELECT '   organ=' || COUNT(*) FROM organ;
                        SELECT '   enum_value=' || COUNT(*) FROM enum_value;
                        SELECT '   parameter_def=' || COUNT(*) FROM parameter_def;"
else
  echo "   ! 未找到 sqlite3 CLI，跳过（python 路径仍会验证）"
fi
echo

# --- 步骤 2: 迁移文件路径也验证一遍 ---------------------------------------
echo "── 步骤 2/4 · 迁移文件 db/migrations/001_init.sql ──"
TMP_MIG_DB="$(mktemp -t plant_params_mig_XXXXXX.db)"
sqlite3 "$TMP_MIG_DB" < "$DB_DIR/migrations/001_init.sql"
echo "   ✓ 迁移文件执行成功"
sqlite3 "$TMP_MIG_DB" "SELECT '   schema_migration: ' || version FROM schema_migration;"
rm -f "$TMP_MIG_DB"
echo

# --- 步骤 3: Python 完整验证（结构检查 + 查询范式实跑） --------------------
echo "── 步骤 3/4 · python 完整验证 ──"
# shellcheck disable=SC2086
python3 "$DB_DIR/verify.py" $FIXTURE_FLAG $DB_ARG
rc=$?

# --- 步骤 4: 汇总 ---------------------------------------------------------
echo
echo "================================================================"
if [ $rc -eq 0 ]; then
  echo "  ✓ BUILD CHECK 全部通过"
else
  echo "  ✗ BUILD CHECK 失败（退出码 $rc）"
fi
echo "================================================================"
exit $rc
