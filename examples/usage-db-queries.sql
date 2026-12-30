-- ============================================================================
-- examples/usage-db-queries.sql
-- 常用查询示例。与 db/README.md §查询范式 对应。
-- 说明：表名/字段名以 db/schema.sql 为准；若 db-designer 做了微调，以 schema.sql 为准。
-- 所有示例均不含真实物种数据。
-- ============================================================================


-- ----------------------------------------------------------------------------
-- Q1. 取某物种某器官当前版本的完整参数集（含证据）
--
-- 语义：填充态实例 + 其挂载的证据链。这是渲染器读取参数的入口查询。
-- ----------------------------------------------------------------------------
SELECT
    pd.code              AS parameter_code,
    pd.label_cn          AS parameter_label,
    pd.module_letter     AS module,
    pd.unit              AS unit,
    pv.value_num         AS v_num,
    pv.value_text        AS v_text,
    pv.value_json        AS v_json,
    pv.confidence        AS confidence,      -- A=实测标定 B=志书转写 C=工程估计 D=占位
    pv.uncertainty       AS uncertainty,
    e.source_type        AS evidence_type,
    e.citation           AS evidence_citation,
    e.url                AS evidence_url,
    e.license            AS evidence_license
FROM species_organ_profile sop
JOIN param_value pv
    ON pv.profile_instance_id = sop.profile_instance_id
JOIN parameter_def pd
    ON pd.code = pv.parameter_code
LEFT JOIN evidence e
    ON e.evidence_id = pv.evidence_id
WHERE sop.taxon_id          = :taxon_id
  AND sop.organ_code        = :organ_code
  AND sop.stage             = :stage
  AND sop.is_current        = 1
ORDER BY pd.module_letter, pd.sort_order, pd.code;


-- ----------------------------------------------------------------------------
-- Q2. 按置信度筛选「待补数」参数（数据补全工作队列）
--
-- 语义：找出所有处于 D（占位）或 NULL（未填）的参数，按器官/模块聚合，
--       供后续采集台或志书转写排期使用。
-- ----------------------------------------------------------------------------
SELECT
    sop.organ_code,
    pd.module_letter,
    pd.code            AS parameter_code,
    pd.label_cn,
    COUNT(*)           AS unfilled_instances,
    COUNT(DISTINCT sop.taxon_id) AS affected_taxa
FROM species_organ_profile sop
JOIN param_value pv
    ON pv.profile_instance_id = sop.profile_instance_id
JOIN parameter_def pd
    ON pd.code = pv.parameter_code
WHERE sop.is_current = 1
  AND (pv.value_num IS NULL
       OR pv.value_text IS NULL
       OR pv.confidence IN ('D'))
GROUP BY sop.organ_code, pd.module_letter, pd.code, pd.label_cn
ORDER BY pd.module_letter, affected_taxa DESC, unfilled_instances DESC;


-- ----------------------------------------------------------------------------
-- Q3. 由 organ_profile 模板 + 覆盖项合并出「有效参数集」
--
-- 语义：模板态（无实例时）也能渲染。优先级：实例 override > profile 默认 > 缺省。
-- ----------------------------------------------------------------------------
SELECT
    pd.code                AS parameter_code,
    pd.label_cn,
    pd.unit,
    COALESCE(pv.value_num,  opv.value_num,  pd.domain_default) AS effective_value,
    CASE
        WHEN pv.value_num IS NOT NULL THEN 'instance'
        WHEN opv.value_num IS NOT NULL THEN 'profile'
        ELSE 'default'
    END                     AS source_layer
FROM organ_profile op
JOIN parameter_def pd
    ON pd.organ_code = op.organ_code
LEFT JOIN param_value opv
    ON opv.profile_instance_id = op.profile_id
   AND opv.parameter_code = pd.code
LEFT JOIN species_organ_profile sop
    ON sop.organ_code = op.organ_code
   AND sop.taxon_id = :taxon_id
LEFT JOIN param_value pv
    ON pv.profile_instance_id = sop.profile_instance_id
   AND pv.parameter_code = pd.code
WHERE op.profile_id = :profile_id
  AND sop.is_current = 1
ORDER BY pd.module_letter, pd.sort_order, pd.code;


-- ----------------------------------------------------------------------------
-- Q4. 取全部「一级辨识参数」（物种区分度检索）
--
-- 语义：一级参数错了就不是这个物种。用于按形态检索/去重/防止九宫格撞形。
-- ----------------------------------------------------------------------------
SELECT
    t.latin_name,
    sop.organ_code,
    MAX(CASE WHEN pd.code = 'outline_shape'       THEN COALESCE(pv.value_text, '') END) AS outline_shape,
    MAX(CASE WHEN pd.code = 'length_width_ratio'  THEN pv.value_num END)               AS length_width_ratio,
    MAX(CASE WHEN pd.code = 'base_color'          THEN pv.value_json END)              AS base_color
FROM species_organ_profile sop
JOIN taxon t
    ON t.taxon_id = sop.taxon_id
JOIN param_value pv
    ON pv.profile_instance_id = sop.profile_instance_id
JOIN parameter_def pd
    ON pd.code = pv.parameter_code
   AND pd.progressive_level = 1
WHERE sop.organ_code = :organ_code
  AND sop.is_current = 1
GROUP BY t.taxon_id, t.latin_name, sop.organ_code
ORDER BY outline_shape, length_width_ratio;


-- ----------------------------------------------------------------------------
-- Q5. 取某 generation_recipe 的全部复现输入
--
-- 语义：保证「同一配方 → 同一张图」。这是可复现性的验收查询。
-- ----------------------------------------------------------------------------
SELECT
    gr.recipe_id,
    gr.seed,
    gr.code_version,
    gr.overrides_json,
    rp.pipeline_version,
    rp.resolution_x,
    rp.resolution_y,
    rp.background_color,
    rp.lighting_preset,
    sop.profile_instance_id,
    sop.organ_code,
    sop.stage,
    t.latin_name
FROM generation_recipe gr
JOIN species_organ_profile sop
    ON sop.profile_instance_id = gr.profile_instance_id
JOIN taxon t
    ON t.taxon_id = sop.taxon_id
LEFT JOIN render_profile rp
    ON rp.render_profile_id = gr.render_profile_id
WHERE gr.recipe_id = :recipe_id;


-- ----------------------------------------------------------------------------
-- Q6. 查某参数值的证据溯源链（可追到原始采集/文献）
-- ----------------------------------------------------------------------------
SELECT
    t.latin_name,
    pd.code            AS parameter_code,
    pd.label_cn,
    pv.value_num,
    pv.value_text,
    pv.confidence,
    pv.measured_value,
    pv.uncertainty,
    pv.is_estimated,
    e.source_type,
    e.citation,
    e.url,
    e.license,
    e.access_date,
    cs.session_id,
    cs.captured_at,
    cs.light_temperature_k,
    cs.lens_focal_mm,
    ia.asset_path
FROM species_organ_profile sop
JOIN taxon t             ON t.taxon_id = sop.taxon_id
JOIN param_value pv      ON pv.profile_instance_id = sop.profile_instance_id
JOIN parameter_def pd    ON pd.code = pv.parameter_code
LEFT JOIN evidence e     ON e.evidence_id = pv.evidence_id
LEFT JOIN capture_session cs ON cs.session_id = e.capture_session_id
LEFT JOIN image_asset ia ON ia.asset_id = e.asset_id
WHERE t.taxon_id = :taxon_id
  AND pd.code = :parameter_code
  AND sop.is_current = 1;


-- ----------------------------------------------------------------------------
-- Q7. 模块覆盖率统计（已填 / 应填）
--
-- 语义：衡量每个器官的参数完整度，指导补数优先级。
-- ----------------------------------------------------------------------------
SELECT
    sop.organ_code,
    pd.module_letter,
    COUNT(*)                                                    AS total_params,
    SUM(CASE WHEN COALESCE(pv.value_num, pv.value_text, pv.value_json) IS NOT NULL
             THEN 1 ELSE 0 END)                                AS filled_params,
    ROUND(100.0 * SUM(CASE WHEN COALESCE(pv.value_num, pv.value_text, pv.value_json) IS NOT NULL
                           THEN 1 ELSE 0 END) / COUNT(*), 1)   AS coverage_pct,
    SUM(CASE WHEN pv.confidence = 'A' THEN 1 ELSE 0 END)        AS conf_A_measured,
    SUM(CASE WHEN pv.confidence = 'B' THEN 1 ELSE 0 END)        AS conf_B_flora,
    SUM(CASE WHEN pv.confidence = 'C' THEN 1 ELSE 0 END)        AS conf_C_engineering,
    SUM(CASE WHEN pv.confidence = 'D' THEN 1 ELSE 0 END)        AS conf_D_placeholder
FROM species_organ_profile sop
JOIN param_value pv   ON pv.profile_instance_id = sop.profile_instance_id
JOIN parameter_def pd ON pd.code = pv.parameter_code
WHERE sop.is_current = 1
GROUP BY sop.organ_code, pd.module_letter
ORDER BY sop.organ_code, pd.module_letter;


-- ----------------------------------------------------------------------------
-- Q8. 形近物种检索（同一轮廓形的候选）
--
-- 语义：找出轮廓 + 长宽比都接近的物种，用于九宫格选型去重、防止"长得一样"。
-- ----------------------------------------------------------------------------
WITH petal AS (
    SELECT
        sop.taxon_id,
        t.latin_name,
        MAX(CASE WHEN pd.code = 'outline_shape'      THEN pv.value_text END) AS outline_shape,
        MAX(CASE WHEN pd.code = 'length_width_ratio' THEN pv.value_num   END) AS lwr
    FROM species_organ_profile sop
    JOIN taxon t          ON t.taxon_id = sop.taxon_id
    JOIN param_value pv   ON pv.profile_instance_id = sop.profile_instance_id
    JOIN parameter_def pd ON pd.code = pv.parameter_code
    WHERE sop.organ_code = 'petal' AND sop.is_current = 1
    GROUP BY sop.taxon_id, t.latin_name
)
SELECT
    a.latin_name AS species_a,
    b.latin_name AS species_b,
    a.outline_shape,
    a.lwr AS lwr_a,
    b.lwr AS lwr_b,
    ROUND(ABS(a.lwr - b.lwr), 3) AS lwr_delta
FROM petal a
JOIN petal b
    ON a.taxon_id < b.taxon_id
   AND a.outline_shape = b.outline_shape
WHERE ABS(a.lwr - b.lwr) < 0.25
ORDER BY a.outline_shape, lwr_delta;
