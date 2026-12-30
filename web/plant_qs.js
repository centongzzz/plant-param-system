/* web/plant_qs.js —— 两个前端（调试台 index.html / 全流程工作台 plant-studio.html）
 * 共用的 query 构造规则（docs/220 §4-4）。
 *
 * 规则只有三条，但两页原先各写一遍、各漏过一处：
 *   1) 空值不下发：undefined / null / "" 一律跳过（否则引擎把 "" 当显式零/非法值）
 *   2) 键自身已含 "."（`flower_stem.bend_deg`、`organ_card_tex` 这类 schema 原生带前缀键）
 *      **不再拼分区前缀**，否则变成 `inflorescence.flower_stem.bend_deg`，后端不认
 *   3) 其余键按分区加前缀：`stem.count` / `leaf.ref_length_mm`，避免同名键互相覆盖
 *
 * 同时提供 CommonJS 导出，供 `tools/qa/plant_qs_test.mjs` 做纯函数测试。
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.PlantQS = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  // 分区 → query 前缀（空串 = 平铺，服务端按平铺键读）
  const SEC_PREFIX = {
    petal: "",            // 花瓣层：平铺（与花朵层同名键的唯一事实源）
    flower: "flower.",
    organ: "organ.",
    infl: "inflorescence.",
    inflorescence: "inflorescence.",
    stem: "stem.",
    leaf: "leaf.",
    plant: "",            // 植株层：平铺
  };

  const isEmpty = (v) =>
    v === undefined || v === null || v === "" || (typeof v === "number" && !Number.isFinite(v));
  const hasDot = (k) => String(k).includes(".");

  /** 写一个键：prefix 为空或键自带前缀时不拼前缀。 */
  function put(q, prefix, key, val) {
    if (isEmpty(val)) return q;
    const k = String(key);
    q.set(prefix && !hasDot(k) ? prefix + k : k, String(val));
    return q;
  }

  /** 写一整个分区：{params, enums, toggles}，布尔转 1/0。 */
  function section(q, name, sec) {
    const prefix = SEC_PREFIX[name] !== undefined ? SEC_PREFIX[name] : (name ? name + "." : "");
    if (!sec) return q;
    for (const [k, v] of Object.entries(sec.params || {})) put(q, prefix, k, v);
    for (const [k, v] of Object.entries(sec.enums || {})) put(q, prefix, k, v);
    for (const [k, v] of Object.entries(sec.toggles || {})) put(q, prefix, k, v ? 1 : 0);
    return q;
  }

  return { SEC_PREFIX, put, section, hasDot, isEmpty };
});
