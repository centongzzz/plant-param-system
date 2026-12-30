-- =============================================================================
-- db/seed_profiles.sql
-- 器官级参数预设模板 organ_profile 的种子数据
--
-- ★ 这是「模板结构常量」，不是物种数据。
--   本文件预置 §4.5 瓣片类（petal / sepal / bract / ligule / floret / tepal）
--   六个器官的参数模板：它们引用**同一批 parameter_code**（瓣片类统一方案），
--   只是默认值不同。模板态 = 结构骨架，尚未绑定任何物种。
--
--   模板态 / 填充态的生命周期见 db/README.md「模板态 vs 填充态」。
-- =============================================================================

BEGIN;

-- ----------------------------------------------------------------------------
-- 瓣片类 6 个预置模板（§4.5「统一瓣片类 + 分类保留」双层方案）
--   schema_version 统一为 v1.0；parent_profile_id 均为 NULL（各自为基型）。
-- ----------------------------------------------------------------------------
INSERT OR REPLACE INTO organ_profile
  (profile_id, organ_code, name, description, schema_version, is_template,
   parent_profile_id, status, default_stage, is_lamina_class,
   global_seed, color_space, orientation, face, uv_mode)
VALUES
 (1, 'petal',  '瓣片类·花瓣标准型', '瓣片类基型模板；6 个瓣片类 code 共用同一批 parameter_code',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 101, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
 (2, 'sepal',  '瓣片类·萼片标准型', '与花瓣同构；专有 attachment.whorl / fusion_depth',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 102, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
 (3, 'bract',  '瓣片类·苞片标准型', '与花瓣同构；专有 attachment.bract_position',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 103, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
 (4, 'ligule', '瓣片类·舌片标准型', '与花瓣同构；专有 attachment.throat_length',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 104, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
 (5, 'floret', '瓣片类·小花标准型', '与花瓣同构；专有 attachment.rays_count',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 105, 'hsl_srgb', 'apex_up', 'adaxial', 'full'),
 (6, 'tepal',  '瓣片类·被片标准型', '与花瓣同构；无专有字段',
  'v1.0', 1, NULL, 'active', 'full_open', 1, 106, 'hsl_srgb', 'apex_up', 'adaxial', 'full');

-- ----------------------------------------------------------------------------
-- 模板态参数值：只给「结构性默认值骨架」，不填任何物种形态取值。
--   confidence = 'D'（占位未填）—— 模板只是骨架，正式档案须覆盖为 A/B/C。
--   value_state = 'measured' 表示此处已放入结构占位值；
--   真正的"未测量"应写 value_state='unmeasured' 且三值列全空。
-- ----------------------------------------------------------------------------
INSERT OR REPLACE INTO param_value
  (profile_instance_id, parameter_code, value_num, value_text, value_json,
   value_state, confidence, estimate_basis, is_current, value_origin)
VALUES
 (1, 'outline_shape',      NULL, 'obovate',   NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'length_width_ratio', 1.00, NULL,        NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'widest_point',       0.50, NULL,        NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'apex',               NULL, 'obtuse',    NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'base',               NULL, 'cuneate',   NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'symmetry',           NULL, 'symmetric', NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'margin_type',        NULL, 'entire',    NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'venation',           NULL, 'pinnate',   NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'epidermal_cell',     NULL, 'smooth',    NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'surface_quality',    NULL, 'glossy',    NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'cup_shape',          NULL, 'flat',      NULL, 'measured', 'D', NULL, 1, 'template'),
 (1, 'roughness',          0.50, NULL,        NULL, 'measured', 'D', NULL, 1, 'template');

COMMIT;
