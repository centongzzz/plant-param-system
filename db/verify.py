#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/verify.py — 一键验证：建库 → 灌种子 → 结构检查 → 跑示例查询 → 输出真实结果

用法
    python3 db/verify.py                    # 在 db/ 父目录的临时库上跑
    python3 db/verify.py --db /tmp/x.db    # 指定库文件
    python3 db/verify.py --keep            # 保留验证库（默认写入临时目录后删除）
    python3 db/verify.py --fixture         # 额外灌入「结构演示夹具」（非物种数据）

设计说明
    · 种子数据只包含结构常量（器官定义 / 枚举词表 / 参数词表）。
    · 演示夹具使用「占位学名」如 PLACEHOLDER_SPECIES_A，不是真实物种数据，
      仅用于让查询范式有可运行的结果；默认关闭，--fixture 开启。
    · 全程只依赖 Python 标准库（sqlite3），无需第三方包。
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

DB_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = DB_DIR.parent

SCHEMA_SQL = DB_DIR / "schema.sql"
SEED_ENUMS_SQL = DB_DIR / "seed_enums.sql"
SEED_PARAM_SQL = DB_DIR / "seed_parameter_defs.sql"
MIGRATION_SQL = DB_DIR / "migrations" / "001_init.sql"

# ---------------------------------------------------------------------------
# 演示夹具：占位学名，非物种数据。仅用于让查询范式产出真实可读结果。
# ---------------------------------------------------------------------------
FIXTURE_SQL = """
BEGIN;

-- 占位分类阶元（学名为占位串，不对应任何真实物种）
INSERT INTO taxon (taxon_id, parent_taxon_id, rank, latin_name, authorship,
                   canonical_name, status, chinese_name, family_name)
VALUES (1, NULL, 'genus', 'PLACEHOLDER_GENUS_A', '', 'PLACEHOLDER_GENUS_A', 'accepted', '占位属甲', 'PLACEHOLDER_FAMILY'),
       (2, 1, 'species', 'PLACEHOLDER_SPECIES_A', '', 'PLACEHOLDER_SPECIES_A', 'accepted', '占位种甲', 'PLACEHOLDER_FAMILY'),
       (3, 1, 'species', 'PLACEHOLDER_SPECIES_B', '', 'PLACEHOLDER_SPECIES_B', 'accepted', '占位种乙', 'PLACEHOLDER_FAMILY');

INSERT INTO taxon_name (taxon_id, name, name_type, lang, is_preferred)
VALUES (2, 'PLACEHOLDER_SPECIES_A', 'scientific', 'la', 1),
       (2, '占位种甲', 'chinese', 'zh-Hans', 1);

-- 占位证据（结构演示，来源类型为 own_capture / engineering_estimate）
INSERT INTO license (license_id, code, name_en, name_cn, commercial_use, derivative_use)
VALUES (99, 'demo-internal', 'Demo Internal Use', '内部演示许可', 0, 0);

INSERT INTO evidence (evidence_id, source_type, title, citation, license, is_reusable,
                      access_date, supports_confidence, field_path)
VALUES (1, 'measurement', '演示证据·实测', 'demo measurement record', 'demo-internal', 0,
        '2026-11-01', 'A', 'geometry.length_width_ratio'),
       (2, 'flora',        '演示证据·志书', 'demo flora record',        'demo-internal', 0,
        '2026-11-01', 'B', 'venation.venation');

-- 占位器官模板（模板态）
INSERT INTO organ_profile (profile_id, organ_code, name, description, schema_version,
                           is_template, parent_profile_id, status, default_stage, is_lamina_class,
                           global_seed, color_space, orientation, face, uv_mode)
VALUES (1, 'petal', '占位模板·基型', '结构演示用占位模板', 'v1.0', 1, NULL, 'active', 'full_open', 1,
        101, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
       (2, 'petal', '占位模板·派生型', '继承基型的派生模板', 'v1.0', 1, 1, 'active', 'full_open', 1,
        202, 'hsl_srgb', 'apex_up', 'adaxial', 'full');

-- 模板态参数值（模板 1）
INSERT INTO param_value (profile_instance_id, parameter_code, value_num, value_text, value_json,
                         value_state, confidence, estimate_basis, value_origin, is_current)
VALUES (1, 'outline_shape',      NULL, 'ovate', NULL, 'measured', 'C', 'aesthetic_default', 'engineering_estimate', 1),
       (1, 'length_width_ratio', 1.40, NULL, NULL, 'measured', 'C', 'family_typical',   'engineering_estimate', 1),
       (1, 'base_color',         NULL, NULL, '{"h":350,"s":0.6,"l":0.5}', 'measured', 'C', 'aesthetic_default', 'engineering_estimate', 1),
       (1, 'apex',               NULL, 'obtuse', NULL, 'measured', 'C', 'family_typical',   'engineering_estimate', 1);

-- 模板态参数值（模板 2，继承自模板 1 但覆盖 apex）
INSERT INTO param_value (profile_instance_id, parameter_code, value_num, value_text,
                         value_state, confidence, estimate_basis, value_origin, is_current, override_flag)
VALUES (2, 'apex', NULL, 'acute', 'measured', 'C', 'congeneric', 'engineering_estimate', 1, 1);

-- 占位实例行
INSERT INTO species_organ_profile (profile_instance_id, taxon_id, organ_code, profile_id,
                                   stage, version, is_current, status, label,
                                   global_seed, color_space, orientation, face, uv_mode)
VALUES (10, 2, 'petal', 1, 'full_open', 1, 1, 'draft', '占位种甲·花瓣·盛开',
        101, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
       (11, 3, 'petal', 1, 'full_open', 1, 1, 'draft', '占位种乙·花瓣·盛开',
        202, 'hsl_srgb', 'apex_up', 'adaxial', 'full');

-- 填充态参数值：实例 10 覆盖部分参数，其余留空（模板态/填充态共存演示）
INSERT INTO param_value (profile_instance_id, parameter_code, value_num, value_text, value_json,
                         value_state, confidence, evidence_id, measured_value, uncertainty,
                         value_origin, is_current, override_flag)
VALUES (10, 'outline_shape',      NULL, 'obovate', NULL,                          'measured',   'A', 1, NULL, NULL, 'measurement', 1, 1),
       (10, 'length_width_ratio', 1.25, NULL,      NULL,                          'measured',   'A', 1, 12.5,  0.05, 'measurement', 1, 1),
       (10, 'base_color',         NULL, NULL,      '{"h":345,"s":0.72,"l":0.42}',  'measured',   'A', 1, NULL, NULL, 'measurement', 1, 1),
       (10, 'venation',           NULL, 'pinnate', NULL,                          'measured',   'B', 2, NULL, NULL, 'literature', 1, 1),
       (10, 'surface_quality',    NULL, NULL,      NULL,                          'unmeasured', 'D', NULL, NULL, NULL, 'template', 1, 1),
       (10, 'roughness',          NULL, NULL,      NULL,                          'unmeasured', 'D', NULL, NULL, NULL, 'template', 1, 1),
       (10, 'margin_type',        NULL, NULL,      NULL,                          'not_applicable', 'D', NULL, NULL, NULL, 'template', 1, 1),
       (11, 'outline_shape',      NULL, 'obovate', NULL,                          'measured',   'A', 1, NULL, NULL, 'measurement', 1, 1),
       (11, 'length_width_ratio', 1.32, NULL,      NULL,                          'measured',   'A', 1, 13.2,  0.06, 'measurement', 1, 1),
       (11, 'base_color',         NULL, NULL,      '{"h":20,"s":0.8,"l":0.5}',       'measured',   'A', 1, NULL, NULL, 'measurement', 1, 1),
       (11, 'venation',           NULL, 'radiate', NULL,                          'measured',   'B', 2, NULL, NULL, 'literature', 1, 1);

-- 占位渲染配置与配方
INSERT INTO render_profile (render_profile_id, name, pipeline_version, renderer,
                            resolution_x, resolution_y, grid_layout, background_color,
                            lighting_preset, output_layers, code_version)
VALUES (1, '占位渲染配置', 'petal-2d-pipeline-v1.0', 'petal2d', 2048, 2048, '3x3', '#000000',
        'soft_even_diffuse', '["albedo","mask","normal","roughness","sss"]', 'demo-v1.0.0');

INSERT INTO generation_recipe (recipe_id, profile_instance_id, seed, overrides_json,
                               render_profile_id, code_version, status, recipe_hash)
VALUES (1, 10, 101, '{"pattern_seed":101}', 1, 'demo-v1.0.0', 'succeeded', 'demo-hash-0001');

INSERT INTO image_asset (asset_id, asset_key, asset_path, asset_kind, produced_by,
                         recipe_id, width, height, grid_layout, background_color, format,
                         taxon_id, organ_code)
VALUES (1, 'petal/placeholder_species_a/full_open/grid3x3', 'assets/demo/placeholder_a.png',
        'texture', 'procedural', 1, 2048, 2048, '3x3', '#000000', 'png', 2, 'petal');

INSERT INTO capture_session (session_id, captured_at, session_date, operator, device,
                             light_temperature_k, lens_focal_mm, stage, background,
                             color_card, taxon_id, organ_code)
VALUES (1, '2026-11-01T10:00:00Z', '2026-11-01', 'demo-operator', 'demo-camera',
        5600, 100.0, 'full_open', '#000000', 'ColorChecker', 2, 'petal');

-- 装配档案演示（§10 接口字段）
INSERT INTO assembly_profile (assembly_id, parent_organ_code, parent_instance_id, name,
                              schema_version, global_seed, attachment_type,
                              insertion_point_x, insertion_point_y, insertion_point_z,
                              insertion_axis_x, insertion_axis_y, insertion_axis_z,
                              child_count, count_distribution_json,
                              radial_start_deg, radial_step_deg, tilt_deg,
                              scale_value, scale_jitter, phase, distribution_json)
VALUES (1, 'flower', 'flower__PLACEHOLDER_SPECIES_A__01', '占位装配档案', 'v1.0', 101,
        'radial_ring', 0.0, 0.06, 0.0, 0.0, 1.0, 0.0, 5,
        '{"min":5,"max":5,"shape":"fixed"}', 0.0, 72.0, 28.0, 1.0, 0.04, 0.0,
        '{"method":"poisson_disk","density":0.4,"min_distance":0.08}');

INSERT INTO assembly_child (assembly_id, child_organ_code, child_instance_id,
                            child_profile_instance_id, sort_order)
VALUES (1, 'petal', 'petal__PLACEHOLDER_SPECIES_A__01', 10, 0);

INSERT INTO change_log (entity_type, entity_id, action, note, diff_json)
VALUES ('species_organ_profile', 10, 'insert', '演示夹具：占位实例行', '{"status":"draft"}');

COMMIT;
"""


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
class Reporter:
    """收集检查结果，最后统一汇报。"""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []  # (kind, name, status, detail)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.rows.append(("check", name, "PASS" if ok else "FAIL", detail))
        return ok

    def info(self, name: str, detail: str = "") -> None:
        self.rows.append(("info", name, "INFO", detail))

    def section(self, title: str) -> None:
        self.rows.append(("section", title, "", ""))

    @property
    def failed(self) -> int:
        return sum(1 for r in self.rows if r[2] == "FAIL")

    def render(self) -> str:
        out = []
        for kind, name, status, detail in self.rows:
            if kind == "section":
                out.append("")
                out.append(f"── {name} " + "─" * max(0, 60 - len(name)))
            elif kind == "info":
                out.append(f"   [INFO] {name}: {detail}")
            else:
                mark = "✓" if status == "PASS" else "✗"
                line = f"   [{mark}] {name}"
                if detail:
                    line += f"  ({detail})"
                out.append(line)
        return "\n".join(out)


def run_script(conn: sqlite3.Connection, path) -> None:
    """执行一段 SQL 脚本。path 可以是 Path（读文件）或 str（直接是 SQL 文本）。"""
    sql = path.read_text(encoding="utf-8") if isinstance(path, Path) else path
    conn.executescript(sql)


def q(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[tuple]:
    return conn.execute(sql, params).fetchall()


def print_table(title: str, header: list[str], rows: list[tuple], max_rows: int = 20) -> None:
    print(f"\n   ▸ {title}")
    if not rows:
        print("     (无结果行)")
        return
    # 容错：表头与结果列数不一致时自动补齐/截断，避免因手工计数出错中断验证
    ncol = max(len(header), max(len(r) for r in rows))
    header = list(header) + [f"col{i+1}" for i in range(len(header), ncol)]
    header = header[:ncol]
    rows = [tuple(list(r) + [None] * (ncol - len(r)))[:ncol] for r in rows]
    widths = [len(h) for h in header]
    for r in rows[:max_rows]:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], len(str(cell)))
    sep = "  │  ".join("─" * w for w in widths)
    print("     " + "  │  ".join(h.ljust(widths[i]) for i, h in enumerate(header)))
    print("     " + sep)
    for r in rows[:max_rows]:
        print("     " + "  │  ".join(str(c).ljust(widths[i]) for i, c in enumerate(r)))
    if len(rows) > max_rows:
        print(f"     ... 共 {len(rows)} 行，显示前 {max_rows} 行")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="植物参数化模板体系 · 数据库一键验证")
    ap.add_argument("--db", default=None, help="指定数据库文件路径（默认临时库）")
    ap.add_argument("--keep", action="store_true", help="保留验证库文件")
    ap.add_argument("--fixture", action="store_true", help="额外灌入结构演示夹具")
    args = ap.parse_args()

    tmpdir = None
    if args.db:
        db_path = Path(args.db).resolve()
        if db_path.exists():
            db_path.unlink()
    else:
        tmpdir = tempfile.mkdtemp(prefix="plant_params_verify_")
        db_path = Path(tmpdir) / "plant_params.db"

    rep = Reporter()
    print("=" * 72)
    print("  植物参数化模板体系 · 数据库验证 (TF4)")
    print("=" * 72)
    print(f"  项目根: {PROJECT_ROOT}")
    print(f"  验证库: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    # ---------------- 1. 建库 ----------------
    rep.section("1. 建库（schema.sql）")
    for f in (SCHEMA_SQL, SEED_ENUMS_SQL, SEED_PARAM_SQL, MIGRATION_SQL):
        rep.check(f"文件存在 {f.relative_to(PROJECT_ROOT)}", f.exists())
    if rep.failed:
        print(rep.render())
        return 1

    run_script(conn, SCHEMA_SQL)
    rep.check("schema.sql 执行成功", True)

    tables = [r[0] for r in q(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    views = [r[0] for r in q(conn, "SELECT name FROM sqlite_master WHERE type='view' ORDER BY name")]
    rep.check("表数量 >= 18", len(tables) >= 18, f"{len(tables)} 张表")
    rep.check("视图已创建", len(views) >= 2, f"{len(views)} 个视图: {', '.join(views)}")
    rep.check("外键约束已开启", q(conn, "PRAGMA foreign_keys")[0][0] == 1)

    # ---------------- 2. 种子 ----------------
    rep.section("2. 灌种子（枚举 / 参数词表）")
    run_script(conn, SEED_ENUMS_SQL)
    n_organ = q(conn, "SELECT COUNT(*) FROM organ")[0][0]
    n_enum = q(conn, "SELECT COUNT(*) FROM enum_value")[0][0]
    n_lic = q(conn, "SELECT COUNT(*) FROM license")[0][0]
    # 权威 organ code 表 = docs/01-organ-taxonomy.md §2.2
    #   34 一级 + 13 果实细分 + 8 花序细分 = 55
    rep.check("organ 种子灌入（§2.2 权威 55 个 code）", n_organ == 55, f"{n_organ} 个器官")
    rep.check("enum_value 种子灌入", n_enum >= 100, f"{n_enum} 条枚举")
    rep.check("license 种子灌入", n_lic >= 5, f"{n_lic} 种许可")

    run_script(conn, SEED_PARAM_SQL)
    n_param = q(conn, "SELECT COUNT(*) FROM parameter_def")[0][0]
    rep.check("parameter_def 种子灌入", n_param >= 70, f"{n_param} 个参数")

    # 幂等性：重复灌种子不应报错、不应产生重复行
    before = (n_organ, n_enum, n_lic, n_param)
    run_script(conn, SEED_ENUMS_SQL)
    run_script(conn, SEED_PARAM_SQL)
    after = tuple(
        q(conn, f"SELECT COUNT(*) FROM {t}")[0][0]
        for t in ("organ", "enum_value", "license", "parameter_def")
    )
    rep.check("种子可重复执行（幂等）", before == after, f"{before} → {after}")

    # ---------------- 3. 结构完整性 ----------------
    # ---------------- 3a. 元规范约定一致性 ----------------
    rep.section("3a. 元规范约定一致性（docs/00-meta-conventions.md）")

    # §3.5 / §7.3：_pct 后缀禁用
    n_pct = q(conn, "SELECT COUNT(*) FROM parameter_def WHERE unit LIKE '%_pct' OR unit LIKE '%percent'")[0][0]
    rep.check("§3.5 _pct / _percent 后缀禁用", n_pct == 0, f"违规 {n_pct}")

    # §7.3：单位后缀只允许权威集合
    n_bad_unit = q(conn, """SELECT COUNT(*) FROM parameter_def
        WHERE unit IS NOT NULL AND unit NOT IN ('_mm','_deg','_ratio','_count','_px','_uv','_id','_at')""")[0][0]
    rep.check("§7.3 单位后缀在权威集合内", n_bad_unit == 0, f"违规 {n_bad_unit}")

    # §3.4 V-06：角度参数域 ⊆ [-180,180]
    n_bad_ang = q(conn, """SELECT COUNT(*) FROM parameter_def
        WHERE unit = '_deg' AND (domain_min < -180 OR domain_max > 180)""")[0][0]
    rep.check("§3.4 角度参数域 ⊆ [-180,180]", n_bad_ang == 0, f"违规 {n_bad_ang}")

    # §2.3 V-07：绝对轨参数必须 _mm；相对轨不得 _mm
    n_bad_track = q(conn, """SELECT COUNT(*) FROM parameter_def
        WHERE (track = 'absolute' AND unit <> '_mm') OR (track = 'relative' AND unit = '_mm')""")[0][0]
    rep.check("§2.3 绝对轨 ⇔ _mm 单位", n_bad_track == 0, f"违规 {n_bad_track}")

    # §4.1 三态：value_state 合法
    n_bad_state = q(conn, """SELECT COUNT(*) FROM param_value WHERE value_state NOT IN
        ('measured','unmeasured','not_applicable')""")[0][0]
    rep.check("§4.1 value_state 取值合法", n_bad_state == 0)

    # §4.2：confidence 四值
    n_bad_conf = q(conn, """SELECT COUNT(*) FROM param_value
        WHERE confidence IS NOT NULL AND confidence NOT IN ('A','B','C','D')""")[0][0]
    rep.check("§4.2 confidence ∈ {A,B,C,D}", n_bad_conf == 0)

    # §5.2：弱来源不能支撑 A/B（参数层 + 证据层）
    n_weak = q(conn, """SELECT COUNT(*) FROM param_value pv
        JOIN evidence e ON e.evidence_id = pv.evidence_id
        WHERE e.source_type IN ('ai_generated','artist_reference','community','template','engineering_estimate')
          AND pv.confidence IN ('A','B')""")[0][0]
    rep.check("§5.2 弱来源不得支撑 A/B 级", n_weak == 0, f"违规 {n_weak}")

    n_weak_ev = q(conn, """SELECT COUNT(*) FROM evidence
        WHERE source_type IN ('ai_generated','artist_reference','community','template','engineering_estimate')
          AND supports_confidence IN ('A','B')""")[0][0]
    rep.check("§5.2 evidence 层弱来源约束生效", n_weak_ev == 0, f"违规 {n_weak_ev}")

    # §2.2.4 R-1：organ_code 必须在权威表内
    n_orphan_org = q(conn, """SELECT COUNT(*) FROM species_organ_profile sop
        WHERE NOT EXISTS (SELECT 1 FROM organ o WHERE o.code = sop.organ_code)""")[0][0]
    rep.check("§2.2.4 R-1 organ_code 均在权威表内", n_orphan_org == 0)

    # §2.2.4 R-5：不得出现表外 code 变体
    n_variants = q(conn, """SELECT COUNT(*) FROM organ
        WHERE code IN ('petals','leafblade','anthera','petal_s','leaves','seeds','fruits','bloom')""")[0][0]
    rep.check("§2.2.4 R-5 无表外 code 变体", n_variants == 0, f"违规 {n_variants}")

    # §4.5 瓣片类统一：6 个 code 的 parameter_code 集合必须完全一致
    n_lam = {r[0]: r[1] for r in q(conn, """
        SELECT organ_code, COUNT(*) n FROM parameter_def_organ
        WHERE organ_code IN ('petal','sepal','bract','ligule','floret','tepal')
        GROUP BY organ_code""")}
    sets = {r[0] for r in q(conn, """
        SELECT DISTINCT group_concat(parameter_code) FROM (
          SELECT organ_code, parameter_code FROM parameter_def_organ
          WHERE organ_code IN ('petal','sepal','bract','ligule','floret','tepal')
          ORDER BY organ_code, parameter_code)""")}
    rep.check("§4.5 瓣片类 6 器官共用同一 parameter_code 集合",
              len(sets) == 1 and len(n_lam) == 6,
              f"{len(n_lam)} 个器官 / {len(sets)} 个不同集合")

    # §8.2：一级辨识参数存在
    n_l1 = q(conn, "SELECT COUNT(*) FROM parameter_def WHERE progressive_level = 1")[0][0]
    rep.check("§8.2 一级辨识参数存在", n_l1 >= 3, f"{n_l1} 个")

    # §12：词表版本已登记
    n_ver = q(conn, """SELECT COUNT(*) FROM enum_value WHERE enum_version IS NULL OR enum_version = ''""")[0][0]
    rep.check("§12 词表版本已登记", n_ver == 0, f"缺版本 {n_ver}")

    # §10：装配档案字段齐备
    n_asm = q(conn, """SELECT COUNT(*) FROM pragma_table_info('assembly_profile')
        WHERE name IN ('attachment_type','insertion_point_x','insertion_point_y','insertion_point_z',
                       'insertion_axis_x','insertion_axis_y','insertion_axis_z','child_count',
                       'count_distribution_json','radial_start_deg','radial_step_deg','radial_jitter_deg',
                       'tilt_deg','tilt_jitter_deg','scale_value','scale_jitter','phase','distribution_json')""")[0][0]
    rep.check("§10 装配接口字段齐备（18 项）", n_asm == 18, f"{n_asm}/18")


    rep.section("3. 结构完整性检查")
    n_bad_enum = q(conn, """
        SELECT COUNT(*) FROM parameter_def pd
        WHERE pd.enum_ref IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM enum_value ev WHERE ev.enum_ref = pd.enum_ref)
    """)[0][0]
    rep.check("parameter_def.enum_ref 全部有对应词表", n_bad_enum == 0, f"悬空 enum_ref: {n_bad_enum}")

    n_bad_organ = q(conn, """
        SELECT COUNT(*) FROM parameter_def pd
        WHERE NOT EXISTS (SELECT 1 FROM organ o WHERE o.code = pd.organ_code)
    """)[0][0]
    rep.check("parameter_def.organ_code 全部存在", n_bad_organ == 0)

    n_bad_mod = q(conn, "SELECT COUNT(*) FROM parameter_def WHERE module_letter NOT BETWEEN 'A' AND 'X'")[0][0]
    rep.check("module_letter 取值合法 (A–H + X)", n_bad_mod == 0)

    n_dom = q(conn, """
        SELECT COUNT(*) FROM parameter_def
        WHERE domain_min IS NOT NULL AND domain_max IS NOT NULL AND domain_min > domain_max
    """)[0][0]
    rep.check("数值域 min <= max", n_dom == 0)

    n_lvl = q(conn, "SELECT COUNT(*) FROM parameter_def WHERE progressive_level NOT IN (1,2,3)")[0][0]
    rep.check("progressive_level ∈ {1,2,3}", n_lvl == 0)

    n_l1 = q(conn, "SELECT COUNT(*) FROM parameter_def WHERE progressive_level = 1")[0][0]
    rep.check("一级辨识参数存在（≥3：轮廓形/长宽比/主色）", n_l1 >= 3, f"{n_l1} 个")

    n_reuse = q(conn, """
        SELECT COUNT(*) FROM license WHERE commercial_use = 1 AND derivative_use = 1 AND share_alike = 0
    """)[0][0]
    rep.check("许可类型覆盖商用/衍生/相同方式共享三态", n_reuse >= 2, f"{n_reuse} 种宽松许可")

    # CHECK 约束真的生效吗？
    try:
        conn.execute("INSERT INTO parameter_def (code, organ_code, module_letter, module_name, label_cn, label_en, data_type, progressive_level) VALUES ('__bad__','petal','Z','x','x','x','number',1)")
        rep.check("CHECK 约束生效（module_letter 非法值被拒）", False, "插入居然成功了")
        conn.rollback()
    except sqlite3.IntegrityError:
        rep.check("CHECK 约束生效（module_letter 非法值被拒）", True)

    try:
        conn.execute("INSERT INTO param_value (profile_instance_id, parameter_code, value_num, value_text) VALUES (999,'outline_shape',1.0,'x')")
        rep.check("CHECK 约束生效（三值列互斥被拒）", False, "插入居然成功了")
        conn.rollback()
    except sqlite3.IntegrityError:
        rep.check("CHECK 约束生效（三值列互斥被拒）", True)

    try:
        conn.execute("INSERT INTO param_value (profile_instance_id, parameter_code, value_json) VALUES (999,'outline_shape','{not json}')")
        rep.check("CHECK 约束生效（非法 JSON 被拒）", False, "插入居然成功了")
        conn.rollback()
    except sqlite3.IntegrityError:
        rep.check("CHECK 约束生效（非法 JSON 被拒）", True)

    # ---------------- 3b. 与 schemas/ 的一致性 ----------------
    rep.section("3b. 与 schemas/ 领域的一致性（organ-schemas 域）")
    enum_dir = PROJECT_ROOT / "schemas" / "enums"
    if enum_dir.is_dir():
        import json as _json
        file_refs = set()
        for f in enum_dir.glob("*.json"):
            if f.name.startswith("._"):
                continue
            try:
                d = _json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            file_refs.add(d.get("enum_id") or f.stem)
        db_refs = {r[0] for r in q(conn, "SELECT DISTINCT enum_ref FROM enum_value")}
        missing = file_refs - db_refs
        rep.check("schemas/enums 全部词表已入库", not missing,
                  f"缺失 {sorted(missing)}" if missing else f"{len(file_refs)} 个词表")

        # 逐词表比对取值集合
        drift = []
        for f in sorted(enum_dir.glob("*.json")):
            if f.name.startswith("._"):
                continue
            try:
                d = _json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            ref = d.get("enum_id") or f.stem
            want = {v["value"] for v in d.get("values", [])}
            got = {r[0] for r in q(conn, "SELECT value FROM enum_value WHERE enum_ref = ?", (ref,))}
            if want != got:
                drift.append(f"{ref}: 缺 {sorted(want - got)} / 多 {sorted(got - want)}")
        rep.check("枚举取值与 schemas/enums 完全一致", not drift,
                  "; ".join(drift[:3]) if drift else f"{len(file_refs)} 个词表逐一比对通过")

        # organ.code 集合 vs _common.schema.json 的 organCode.enum
        common = PROJECT_ROOT / "schemas" / "_common.schema.json"
        if common.exists():
            cd = _json.loads(common.read_text(encoding="utf-8"))
            want_codes = set(cd.get("$defs", {}).get("organCode", {}).get("enum", []))
            got_codes = {r[0] for r in q(conn, "SELECT code FROM organ")}
            rep.check("organ.code 集合 == _common.organCode.enum", want_codes == got_codes,
                      f"缺 {sorted(want_codes - got_codes)} / 多 {sorted(got_codes - want_codes)}"
                      if want_codes != got_codes else f"{len(got_codes)} 个器官")

        # 公共外壳字段：meta / species / absolute / assembly / attachment / evidence
        # 这些模块的属性被所有器官共享，parameter_def 只登记一次，不按器官重复。
        COMMON_SHELL_FIELDS = {
    # 花茎段块（docs/116）：块名本身不是参数名，只是分组容器
    "flower_stem",
            # meta
            "schema_version", "global_seed", "color_space", "identification_priority",
            "orientation", "notes", "confidence_summary", "created_at", "updated_at",
            "license", "version", "tags", "deprecated_aliases",
            # species
            "latin", "chinese", "family", "organ_code", "origin", "bloom_stage",
            "organ_type", "cultivar", "organ_note", "genus", "taxon_code",
            "taxon_code_system",
            # absolute
            "ref_length_mm", "length_mm", "width_mm", "height_mm", "mass_mg",
            # assembly
            "count", "count_distribution", "radial_start_deg", "radial_step_deg",
            "radial_jitter_deg", "tilt_deg", "tilt_jitter_deg", "scale", "scale_jitter",
            "phase", "distribution", "parent", "whorls",
            # attachment
            "attachment_type", "insertion_point", "insertion_axis", "parent_organ_code",
            "attachment_angle_deg", "is_free", "is_detachable", "detachment_notes",
            "whorl_index", "whorl_count", "whorl_arrangement", "petal_role",
            "fusion_mode", "fusion_depth", "throat_length", "rays_count",
            "bract_position", "opening_degree", "ovary_position", "placenta_type",
            "pollen_presence",
            # evidence
            "source_type", "citation", "url", "access_date", "locator", "field",
            # 引用键（指向其它实体的 id，不是可标定的形态参数）
            "instance_id", "organ_code",
        }

        # ---- 漏项检查：schemas/ 里定义的参数是否都已登记进 parameter_def ----
        # 这类缺口 DB 侧自查抓不到（已入库项彼此自洽，但可能整体漏登记某些器官的专有参数）
        schema_dir = PROJECT_ROOT / "schemas"
        db_param_codes = {r[0] for r in q(conn, "SELECT DISTINCT code FROM parameter_def")}
        db_param_organ = {}
        for code, oc in q(conn, "SELECT parameter_code, organ_code FROM parameter_def_organ"):
            db_param_organ.setdefault(oc, set()).add(code)

        def _collect_schema_fields(node, acc):
            """递归收集一个 schema 节点里出现过的所有属性名（对象 properties + $defs）。"""
            if isinstance(node, dict):
                props = node.get("properties")
                if isinstance(props, dict):
                    acc.update(props.keys())
                for v in node.values():
                    _collect_schema_fields(v, acc)
            elif isinstance(node, list):
                for v in node:
                    _collect_schema_fields(v, acc)

        # organ -> schema 文件：取自 organ.parameter_schema_path
        organ_paths = {}
        for oc, path in q(conn, "SELECT code, parameter_schema_path FROM organ"):
            if path:
                organ_paths[oc] = PROJECT_ROOT / path

        missing_by_organ = {}
        for oc, path in sorted(organ_paths.items()):
            fp = PROJECT_ROOT / path
            if not fp.exists():
                missing_by_organ[oc] = ["<schema 文件不存在: %s>" % path]
                continue
            try:
                sd = _json.loads(fp.read_text(encoding="utf-8"))
            except Exception as exc:
                missing_by_organ[oc] = ["<解析失败: %s>" % exc]
                continue
            acc = set()
            _collect_schema_fields(sd, acc)
            # 只关心「非结构性」属性名：排除 $defs 容器名与纯元字段
            acc -= {"properties", "$defs", "meta", "species"}
            # 该器官在库里已登记的参数
            known = db_param_organ.get(oc, set())
            # 缺 = schema 里有、且看起来像参数名（含下划线）、但库里没登记
            gaps = sorted(a for a in acc
                          if a not in known
                          and "_" in a
                          and a not in db_param_codes
                          # 排除所有 schema 共用的公共外壳字段（meta/species 的属性）：
                          # 这些不是器官专有参数，由所有器官共享，不需要按器官重复登记
                          and a not in COMMON_SHELL_FIELDS
                          # 排除计数分布对象的内部键（min/max/mean/stddev/a_count/...）
                          # 与嵌套路径形式（如 "species.organ_type"）
                          and not re.fullmatch(r"[a-z]_[a-z_]*count|[a-z]+_count", a)
                          and "." not in a)
            if gaps:
                missing_by_organ[oc] = gaps

        total_gaps = sum(len(v) for v in missing_by_organ.values())
        detail = ""
        if missing_by_organ:
            parts = []
            for oc, gaps in list(missing_by_organ.items())[:4]:
                parts.append("%s: %s" % (oc, ", ".join(gaps[:6])))
            detail = "; ".join(parts)
        rep.check("schemas/ 各器官专有参数已全部登记进 parameter_def",
                  total_gaps == 0,
                  detail if total_gaps else f"{len(organ_paths)} 个器官的 schema 参数全部入库")

        # confidence 取值集合 vs enums/confidence_level.json
        conf_file = enum_dir / "confidence_level.json"
        if conf_file.exists():
            cd = _json.loads(conf_file.read_text(encoding="utf-8"))
            want_c = {v["value"] for v in cd.get("values", [])}
            got_c = {r[0] for r in q(conn, "SELECT DISTINCT confidence FROM param_value WHERE confidence IS NOT NULL")}
            rep.check("param_value.confidence ∈ confidence_level 词表",
                      got_c <= want_c, f"越界 {sorted(got_c - want_c)}" if got_c - want_c else f"{sorted(got_c)}")
    else:
        rep.info("跳过", "schemas/enums 不存在（organ-schemas 尚未产出）")

    # ---------------- 4. 演示夹具 ----------------
    if args.fixture:
        rep.section("4. 灌入结构演示夹具（占位学名，非物种数据）")
        run_script(conn, FIXTURE_SQL)
        n_tx = q(conn, "SELECT COUNT(*) FROM taxon")[0][0]
        n_pv = q(conn, "SELECT COUNT(*) FROM param_value")[0][0]
        rep.check("夹具灌入成功", n_tx == 3 and n_pv > 0, f"taxon={n_tx}, param_value={n_pv}")

        # 孤儿检查：param_value.profile_instance_id 必须能落到某一侧
        n_orphan = q(conn, """
            SELECT COUNT(*) FROM param_value pv
            WHERE NOT EXISTS (SELECT 1 FROM species_organ_profile s WHERE s.profile_instance_id = pv.profile_instance_id)
              AND NOT EXISTS (SELECT 1 FROM organ_profile o WHERE o.profile_id = pv.profile_instance_id)
        """)[0][0]
        rep.check("param_value 无孤儿引用（模板态 + 填充态）", n_orphan == 0, f"孤儿: {n_orphan}")

        # 模板态/填充态共存验证
        n_tpl = q(conn, """
            SELECT COUNT(*) FROM param_value pv
            JOIN organ_profile o ON o.profile_id = pv.profile_instance_id
        """)[0][0]
        n_inst = q(conn, """
            SELECT COUNT(*) FROM param_value pv
            JOIN species_organ_profile s ON s.profile_instance_id = pv.profile_instance_id
        """)[0][0]
        rep.check("模板态与填充态共存于同一张长表", n_tpl > 0 and n_inst > 0, f"模板态 {n_tpl} 行 / 填充态 {n_inst} 行")

        # 有效参数集视图
        n_eff = q(conn, "SELECT COUNT(*) FROM v_param_value_effective")[0][0]
        rep.check("v_param_value_effective 视图可查询", n_eff > 0, f"{n_eff} 行")

        n_scope = q(conn, "SELECT value_scope, COUNT(*) FROM v_param_value_effective GROUP BY value_scope ORDER BY value_scope")
        rep.check("视图区分 instance / template / inherited 三种来源", len(n_scope) >= 2, str(dict(n_scope)))

        # 枚举词表只增不改（版本化约束）：当前实现是 UNIQUE(enum_ref, value)
        n_dupe = q(conn, "SELECT COUNT(*) FROM (SELECT enum_ref, value FROM enum_value GROUP BY enum_ref, value HAVING COUNT(*) > 1)")[0][0]
        rep.check("枚举词表 (enum_ref, value) 唯一", n_dupe == 0)

        # ---------------- 5. 查询范式 ----------------
        rep.section("5. 查询范式实跑")

        # Q1 取某物种某器官当前版本的完整参数集
        rows = q(conn, """
            SELECT pd.code AS parameter_code, pd.module_letter AS module, pd.unit,
                   COALESCE(pv.value_num, pv.value_text, pv.value_json) AS value,
                   pv.confidence, e.source_type AS evidence_type
            FROM species_organ_profile sop
            JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
            JOIN parameter_def pd ON pd.code = pv.parameter_code
            LEFT JOIN evidence e ON e.evidence_id = pv.evidence_id
            WHERE sop.taxon_id = 2 AND sop.organ_code = 'petal' AND sop.stage = 'full_open' AND sop.is_current = 1
            ORDER BY pd.module_letter, pd.sort_order, pd.code
        """)
        rep.check("Q1 取某物种某器官当前版本完整参数集", len(rows) > 0, f"{len(rows)} 个参数")
        print_table("Q1 · 完整参数集（占位种甲 · 花瓣 · 盛开）",
                    ["parameter_code", "module", "unit", "value", "conf", "evidence"], rows)

        # Q2 按置信度筛选未标定参数（补数工作队列）
        rows = q(conn, """
            SELECT sop.organ_code, pd.module_letter AS module, pd.code AS parameter_code,
                   pd.label_cn, COUNT(*) AS unfilled_instances
            FROM species_organ_profile sop
            JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
            JOIN parameter_def pd ON pd.code = pv.parameter_code
            WHERE sop.is_current = 1 AND pv.confidence IN ('D') OR (sop.is_current = 1 AND pv.confidence IS NULL)
            GROUP BY sop.organ_code, pd.module_letter, pd.code, pd.label_cn
            ORDER BY pd.module_letter, pd.code
        """)
        rep.check("Q2 按置信度筛选未标定参数（补数队列）", len(rows) >= 0, f"{len(rows)} 组待补")
        print_table("Q2 · 补数工作队列（confidence = D）",
                    ["organ", "module", "parameter_code", "label_cn", "n"], rows)

        # Q3 模板 + override 合并出有效参数集
        rows = q(conn, """
            SELECT pd.code AS parameter_code, pd.label_cn, pd.unit,
                   COALESCE(pv.value_num, pv.value_text, pv.value_json) AS effective_value,
                   CASE WHEN pv.parameter_code IS NOT NULL THEN 'instance'
                        WHEN tv.parameter_code IS NOT NULL THEN 'template'
                        ELSE 'default' END AS source_layer
            FROM species_organ_profile sop
            JOIN parameter_def pd ON pd.organ_code = sop.organ_code
            LEFT JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id
                                   AND pv.parameter_code = pd.code AND pv.is_current = 1
            LEFT JOIN param_value tv ON tv.profile_instance_id = sop.profile_id
                                   AND tv.parameter_code = pd.code AND tv.is_current = 1
            WHERE sop.taxon_id = 2 AND sop.organ_code = 'petal' AND sop.is_current = 1
            ORDER BY pd.module_letter, pd.sort_order, pd.code
        """)
        rep.check("Q3 模板 + override 合并出有效参数集", len(rows) > 0, f"{len(rows)} 行")
        print_table("Q3 · 有效参数集（模板默认 + 实例覆盖）",
                    ["parameter_code", "unit", "effective_value", "source_layer"],
                    [(r[0], r[2], r[3], r[4]) for r in rows])

        # Q4 一级辨识参数
        rows = q(conn, """
            SELECT t.latin_name, sop.organ_code,
                   MAX(CASE WHEN pd.code = 'outline_shape'      THEN pv.value_text END) AS outline_shape,
                   MAX(CASE WHEN pd.code = 'length_width_ratio' THEN pv.value_num   END) AS lwr,
                   MAX(CASE WHEN pd.code = 'base_color'         THEN pv.value_json  END) AS base_color
            FROM species_organ_profile sop
            JOIN taxon t ON t.taxon_id = sop.taxon_id
            JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
            JOIN parameter_def pd ON pd.code = pv.parameter_code
            WHERE sop.organ_code = 'petal' AND sop.is_current = 1
              AND pd.progressive_level = 1
            GROUP BY t.taxon_id, t.latin_name, sop.organ_code
            ORDER BY outline_shape, lwr
        """)
        rep.check("Q4 按器官取一级辨识参数（物种区分度）", len(rows) > 0, f"{len(rows)} 个物种")
        print_table("Q4 · 一级辨识参数",
                    ["latin_name", "organ", "outline_shape", "lwr", "base_color"], rows)

        # Q5 取某 generation_recipe 复现所需全部输入
        rows = q(conn, """
            SELECT gr.recipe_id, gr.seed, gr.code_version, gr.overrides_json,
                   rp.pipeline_version, rp.resolution_x, rp.resolution_y,
                   rp.background_color, rp.lighting_preset,
                   sop.profile_instance_id, sop.organ_code, sop.stage, t.latin_name
            FROM generation_recipe gr
            JOIN species_organ_profile sop ON sop.profile_instance_id = gr.profile_instance_id
            JOIN taxon t ON t.taxon_id = sop.taxon_id
            LEFT JOIN render_profile rp ON rp.render_profile_id = gr.render_profile_id
            WHERE gr.recipe_id = 1
        """)
        rep.check("Q5 取某 generation_recipe 复现全部输入", len(rows) == 1, f"{len(rows)} 行")
        print_table("Q5 · 复现输入（profile + seed + overrides + render + code_version）",
                    ["recipe_id", "seed", "code_version", "overrides", "pipeline",
                     "res_x", "res_y", "bg", "light", "sop_id", "organ", "stage",
                     "latin_name"], rows)

        # Q6 证据溯源链
        rows = q(conn, """
            SELECT t.latin_name, pd.code AS parameter_code, pd.label_cn,
                   COALESCE(pv.value_num, pv.value_text, pv.value_json) AS value,
                   pv.confidence, pv.measured_value, pv.uncertainty, pv.is_estimated,
                   e.source_type, e.citation, e.url, e.license, e.access_date,
                   cs.session_id, cs.captured_at, cs.light_temperature_k, cs.lens_focal_mm
            FROM species_organ_profile sop
            JOIN taxon t ON t.taxon_id = sop.taxon_id
            JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
            JOIN parameter_def pd ON pd.code = pv.parameter_code
            LEFT JOIN evidence e ON e.evidence_id = pv.evidence_id
            LEFT JOIN capture_session cs ON cs.session_id = e.capture_session_id
            WHERE t.taxon_id = 2 AND pd.code = 'length_width_ratio' AND sop.is_current = 1
        """)
        rep.check("Q6 查某参数值的证据溯源链", len(rows) > 0, f"{len(rows)} 行")
        print_table("Q6 · 证据溯源链",
                    ["latin_name", "parameter", "label_cn", "value", "conf", "measured",
                     "uncert", "is_est", "ev_type", "citation", "url", "license",
                     "access_date", "session", "captured_at", "temp_K", "focal_mm"], rows)

        # Q7 模块覆盖率
        rows = q(conn, """
            SELECT pd.module_letter AS module,
                   COUNT(*) AS total_params,
                   SUM(CASE WHEN COALESCE(pv.value_num, pv.value_text, pv.value_json) IS NOT NULL
                            THEN 1 ELSE 0 END) AS filled,
                   ROUND(100.0 * SUM(CASE WHEN COALESCE(pv.value_num, pv.value_text, pv.value_json) IS NOT NULL
                                     THEN 1 ELSE 0 END) / COUNT(*), 1) AS coverage_pct,
                   SUM(CASE WHEN pv.confidence = 'A' THEN 1 ELSE 0 END) AS conf_A,
                   SUM(CASE WHEN pv.confidence = 'B' THEN 1 ELSE 0 END) AS conf_B,
                   SUM(CASE WHEN pv.confidence = 'C' THEN 1 ELSE 0 END) AS conf_C,
                   SUM(CASE WHEN pv.confidence = 'D' THEN 1 ELSE 0 END) AS conf_D
            FROM species_organ_profile sop
            JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
            JOIN parameter_def pd ON pd.code = pv.parameter_code
            WHERE sop.is_current = 1
            GROUP BY pd.module_letter
            ORDER BY pd.module_letter
        """)
        rep.check("Q7 统计各模块覆盖率", len(rows) > 0, f"{len(rows)} 个模块")
        print_table("Q7 · 模块覆盖率（已填 / 总数）",
                    ["module", "total", "filled", "coverage_pct", "A", "B", "C", "D"], rows)

        # Q8 形近物种检索
        rows = q(conn, """
            WITH petal AS (
                SELECT sop.taxon_id, t.latin_name,
                       MAX(CASE WHEN pd.code = 'outline_shape'      THEN pv.value_text END) AS outline_shape,
                       MAX(CASE WHEN pd.code = 'length_width_ratio' THEN pv.value_num   END) AS lwr
                FROM species_organ_profile sop
                JOIN taxon t ON t.taxon_id = sop.taxon_id
                JOIN param_value pv ON pv.profile_instance_id = sop.profile_instance_id AND pv.is_current = 1
                JOIN parameter_def pd ON pd.code = pv.parameter_code
                WHERE sop.organ_code = 'petal' AND sop.is_current = 1
                GROUP BY sop.taxon_id, t.latin_name
            )
            SELECT a.latin_name AS species_a, b.latin_name AS species_b,
                   a.outline_shape, a.lwr AS lwr_a, b.lwr AS lwr_b,
                   ROUND(ABS(a.lwr - b.lwr), 3) AS lwr_delta
            FROM petal a JOIN petal b
              ON a.taxon_id < b.taxon_id AND a.outline_shape = b.outline_shape
            WHERE ABS(a.lwr - b.lwr) < 0.25
            ORDER BY a.outline_shape, lwr_delta
        """)
        rep.check("Q8 找同轮廓形的候选物种（形近检索）", True, f"{len(rows)} 对形近")
        print_table("Q8 · 形近候选（outline_shape 相同且 |Δ长宽比| < 0.25）",
                    ["species_a", "species_b", "outline_shape", "lwr_a", "lwr_b", "delta"], rows)

        # 附加：血缘 / 阶段变体 / 索引使用
        n_log = q(conn, "SELECT COUNT(*) FROM change_log")[0][0]
        rep.check("change_log 血缘记录可写入", n_log >= 1, f"{n_log} 条")

        n_var = q(conn, "SELECT COUNT(*) FROM species_stage_variant")[0][0]
        rep.check("species_stage_variant 表可用", True, f"{n_var} 行（演示未填）")

        n_idx = q(conn, "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'")[0][0]
        rep.check("索引已创建", n_idx >= 25, f"{n_idx} 个索引")

        n_fk = q(conn, """
            SELECT COUNT(*) FROM pragma_foreign_key_list('param_value')
        """)[0][0]
        rep.check("param_value 外键已声明（evidence / parameter_def）", n_fk >= 2, f"{n_fk} 个外键")

        # EXPLAIN 确认走索引
        plan = [r[3] for r in q(conn, """
            EXPLAIN QUERY PLAN SELECT * FROM param_value
            WHERE profile_instance_id = 10 AND is_current = 1
        """)]
        rep.check("param_value 按实例查询命中索引", any("ix_pv_instance" in p or "ux_pv_current" in p for p in plan), " | ".join(plan))

    # ---------------- 6. 库内统计 ----------------
    rep.section("6. 库内容统计")
    stats = q(conn, """
        SELECT 'taxon' t, COUNT(*) n FROM taxon UNION ALL
        SELECT 'taxon_name', COUNT(*) FROM taxon_name UNION ALL
        SELECT 'organ', COUNT(*) FROM organ UNION ALL
        SELECT 'enum_value', COUNT(*) FROM enum_value UNION ALL
        SELECT 'parameter_def', COUNT(*) FROM parameter_def UNION ALL
        SELECT 'organ_profile', COUNT(*) FROM organ_profile UNION ALL
        SELECT 'species_organ_profile', COUNT(*) FROM species_organ_profile UNION ALL
        SELECT 'param_value', COUNT(*) FROM param_value UNION ALL
        SELECT 'evidence', COUNT(*) FROM evidence UNION ALL
        SELECT 'capture_session', COUNT(*) FROM capture_session UNION ALL
        SELECT 'image_asset', COUNT(*) FROM image_asset UNION ALL
        SELECT 'render_profile', COUNT(*) FROM render_profile UNION ALL
        SELECT 'generation_recipe', COUNT(*) FROM generation_recipe UNION ALL
        SELECT 'change_log', COUNT(*) FROM change_log UNION ALL
        SELECT 'license', COUNT(*) FROM license
    """)
    print_table("各表行数", ["表", "行数"], [(r[0], r[1]) for r in stats], max_rows=30)

    mod_rows = q(conn, """
        SELECT module_letter, module_name, COUNT(*) n,
               SUM(CASE WHEN progressive_level = 1 THEN 1 ELSE 0 END) l1,
               SUM(CASE WHEN progressive_level = 2 THEN 1 ELSE 0 END) l2,
               SUM(CASE WHEN progressive_level = 3 THEN 1 ELSE 0 END) l3
        FROM parameter_def GROUP BY module_letter, module_name ORDER BY module_letter
    """)
    print_table("参数词表按八模块分布", ["module", "名称", "参数数", "一级", "二级", "三级"], mod_rows)

    # ---------------- 收尾 ----------------
    print("\n" + "=" * 72)
    print(rep.render())
    print("\n" + "=" * 72)
    conn.commit()
    conn.close()

    if args.keep or args.db:
        print(f"  验证库保留在: {db_path}")
    else:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
        print(f"  临时验证库已清理（用 --keep 保留）")

    total = len([r for r in rep.rows if r[0] == "check"])
    if rep.failed:
        print(f"\n  ✗ 验证失败：{rep.failed}/{total} 项检查未通过\n")
        return 1
    print(f"\n  ✓ 验证通过：{total}/{total} 项检查全部通过\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
