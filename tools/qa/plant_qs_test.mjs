/* tools/qa/plant_qs_test.mjs —— `web/plant_qs.js` 纯函数测试（docs/220 §4-4）
 * 跑法：node tools/qa/plant_qs_test.mjs   （退出码 0 = 通过）
 * 判据来自两页真实踩过的坑：
 *   A 空值不下发（""/null/undefined/NaN）
 *   B 键自带 "." 不拼前缀（flower_stem.* 曾被拼成 inflorescence.flower_stem.* → 后端不认）
 *   C 普通键按分区加前缀（stem.count / leaf.ref_length_mm）
 *   D 平铺分区（petal / plant）不加前缀
 *   E 布尔转 1/0，false 必须下发（不能被空值规则吞掉）
 */
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const Q = require("../../web/plant_qs.js");

let fails = 0;
const ok = (name, cond, extra) => {
  if (!cond) { fails++; console.log(`✗ ${name}${extra ? " — " + extra : ""}`); }
  else console.log(`✓ ${name}`);
};

// A 空值
{
  const q = new URLSearchParams();
  Q.put(q, "stem.", "count", "");
  Q.put(q, "stem.", "count", null);
  Q.put(q, "stem.", "count", undefined);
  Q.put(q, "stem.", "count", NaN);
  ok("A 空值/NaN 不下发", [...q.keys()].length === 0, JSON.stringify([...q]));
}

// B 自带前缀的键不再拼前缀
{
  const q = new URLSearchParams();
  Q.put(q, "inflorescence.", "flower_stem.bend_deg", 60);
  ok("B raw 键不拼前缀", q.get("flower_stem.bend_deg") === "60"
     && !q.has("inflorescence.flower_stem.bend_deg"), JSON.stringify([...q]));
}

// C 普通键加前缀
{
  const q = new URLSearchParams();
  Q.section(q, "stem", { params: { count: 3 }, enums: { habit: "erect" }, toggles: {} });
  Q.section(q, "leaf", { params: { ref_length_mm: 120 }, enums: {}, toggles: {} });
  ok("C 分区前缀", q.get("stem.count") === "3" && q.get("stem.habit") === "erect"
     && q.get("leaf.ref_length_mm") === "120", JSON.stringify([...q]));
}

// D 平铺分区
{
  const q = new URLSearchParams();
  Q.section(q, "petal", { params: { petal_count: 9 }, enums: {}, toggles: {} });
  Q.section(q, "plant", { params: { flower_count: 110 }, enums: {}, toggles: {} });
  ok("D 平铺分区", q.get("petal_count") === "9" && q.get("flower_count") === "110",
     JSON.stringify([...q]));
}

// E 布尔
{
  const q = new URLSearchParams();
  Q.section(q, "stem", { params: {}, enums: {}, toggles: { no_side_branches: false, culm: true } });
  ok("E 布尔 1/0（false 也下发）", q.get("stem.no_side_branches") === "0"
     && q.get("stem.culm") === "1", JSON.stringify([...q]));
}

// F 与旧实现等价性：两页真实组合（花瓣共享键平铺 + 花序 raw）
{
  const q = new URLSearchParams();
  Q.section(q, "flower", { params: {}, enums: { arrangement: "whorl" }, toggles: {} });
  Q.put(q, "flower.", "petal_count", 9);
  Q.put(q, "inflorescence.", "flower_stem.enabled", 1);
  ok("F 组合", q.get("flower.arrangement") === "whorl"
     && q.get("flower.petal_count") === "9"
     && q.get("flower_stem.enabled") === "1", JSON.stringify([...q]));
}

console.log(fails ? `\n${fails} 项失败` : "\n全部通过");
process.exit(fails ? 1 : 0);
