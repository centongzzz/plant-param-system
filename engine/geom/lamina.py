# -*- coding: utf-8 -*-
"""瓣片类生成器（petal / sepal / bract / ligule / floret / tepal）。

**这是花瓣生成的唯一入口类。**

依据：
  docs/01 §4「瓣片类统一」——6 个器官共用同一套 8 模块参数结构与同一个生成器
  docs/10 §4.1 七阶段生成流程
  docs/70 §3.2 OrganGenerator 接口契约

用法：
    from engine.generate import generate
    result = generate("petal")                  # 用模板
    result = generate("petal", archive_dict)    # 用档案

或直接用本类：
    from engine.geom.lamina import LaminaGenerator
    g = LaminaGenerator()
    result = g.generate(profile, size=2048, outdir="/tmp/out")
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .base import MaterialSpec, MeshData, OrganGenerator
from ..resolve import ResolvedProfile
from ..tex.compose import render_texture, texture_stats
from ..io.writer import write_texture_set

__all__ = ["LaminaGenerator", "LaminaResult"]


@dataclass
class LaminaResult:
    """一次瓣片生成的完整结果。"""
    organ_code: str
    profile: ResolvedProfile
    images: dict[str, np.ndarray]
    material: MaterialSpec
    stats: dict[str, float]
    paths: dict[str, Path] = field(default_factory=dict)
    mesh: MeshData | None = None

    def summary(self) -> str:
        lines = [
            "瓣片生成结果 [%s]" % self.organ_code,
            "  种子:      %s" % (self.profile.get("meta") or {}).get("global_seed"),
            "  轮廓:      %s / apex=%s / base=%s" % (
                self.profile.getv("geometry.outline_shape"),
                self.profile.getv("geometry.apex"),
                self.profile.getv("geometry.base")),
            "  分辨率:    %d" % int(self.stats.get("resolution", 0)),
            "  覆盖率:    %.1f%%" % (100 * self.stats.get("mask_coverage", 0)),
            "  平均色 std: %.4f" % self.stats.get("albedo_std", 0),
            "  脉纹覆盖:  %.1f%%" % (100 * self.stats.get("vein_coverage", 0)),
            "  粗糙度:    %.2f" % self.material.roughness,
        ]
        if self.paths:
            lines.append("  产物:      %d 个文件" % len(self.paths))
        return "\n".join(lines)


class LaminaGenerator(OrganGenerator):
    """瓣片类器官生成器。

    覆盖 6 个共用同一套参数结构的器官：
      petal 花瓣 / sepal 萼片 / bract 苞片 / ligule 舌片 / floret 小花 / tepal 被片

    工作流（docs/10 §4.1 七阶段）：
      ① 轮廓骨架 → tex/mask.py
      ② 边缘形态 → tex/mask.py（margin）
      ③ 脉纹场   → tex/vein.py
      ④ 色彩层   → tex/color.py + tex/pattern.py
      ⑤ 微观     → tex/micro.py
      ⑥ 3D 形变  → 2D 降级（待补，见 docs/80 DP-03）
      ⑦ 材质     → build_material()
    """

    ORGAN_CODES = ("petal", "sepal", "bract", "ligule", "floret", "tepal")

    @property
    def organ_codes(self) -> tuple[str, ...]:
        return self.ORGAN_CODES

    @property
    def primitive(self) -> str:
        return "sheet"

    # ---------------- 贴图 ----------------

    def build_texture(self, rp: ResolvedProfile, size: int = 1024,
                      stages: set[str] | None = None) -> dict[str, np.ndarray]:
        """①–⑤ 阶段：生成全部 2D 贴图图层。

        Args:
            rp: 解析后的档案
            size: 贴图边长
            stages: 可选，只跑指定阶段（调试用），如 {"mask","color"}
        """
        return render_texture(rp, size, stages=stages)

    # ---------------- 材质 ----------------

    def build_material(self, rp: ResolvedProfile) -> MaterialSpec:
        """⑦ 阶段：从档案的 material 模块构造 PBR 参数。"""
        m = rp.get("material") or {}
        from .defaults import fv, canon

        def g(key, default=0.0):
            v = m.get(key)
            return float(default if v is None else v)

        r = m.get("roughness")
        roughness = float(r) if r is not None else canon("material", "roughness", 0.5)

        return MaterialSpec(
            base_color=(0.8, 0.8, 0.8),   # 结构常数：占位，真实色由贴图提供
            roughness=roughness,
            metallic=0.0,
            clearcoat=g("clearcoat"),
            sss_strength=g("sss_strength"),
            sss_tint=(1.0, 1.0, 1.0),   # 结构常数：中性散射色占位
            sheen=g("velvet_sheen"),
            anisotropy=g("anisotropy"),
            translucency=g("translucency"),
        )

    # ---------------- 网格（P2 待实现）----------------

    def build_mesh(self, rp: ResolvedProfile, nu: int = 16, nv: int = 32) -> MeshData | None:
        """⑥ 阶段：3D 参数化网格。当前未实现（docs/80 DP-07）。"""
        return None

    # ---------------- 完整工作流 ----------------

    def generate(self, rp: ResolvedProfile, size: int = 1024,
                 outdir: str | Path | None = None,
                 basename: str | None = None,
                 stages: set[str] | None = None) -> LaminaResult:
        """跑完整七阶段工作流。

        Args:
            rp: 已解析的档案
            size: 贴图边长
            outdir: 输出目录（None 则不落盘）
            basename: 文件前缀（默认用 organ_code）
            stages: 只跑指定阶段（调试）

        Returns:
            LaminaResult
        """
        organ = rp.get("_organ_code") or "petal"

        # ①–⑤ 贴图
        images = self.build_texture(rp, size, stages=stages)

        # ⑦ 材质
        material = self.build_material(rp)

        # ⑥ 网格（未实现，返回 None）
        mesh = self.build_mesh(rp)

        # 统计
        stats = texture_stats(images)

        # 输出
        paths: dict[str, Path] = {}
        if outdir is not None:
            base = basename or organ
            sidecar = self._sidecar(rp, size, stats)
            # DP-05：「每张输出自动跑断言，失败即报错」✓
            paths = write_texture_set(images, outdir, base, sidecar=sidecar,
                                      validate=True, rp=rp)

        return LaminaResult(organ_code=organ, profile=rp, images=images,
                            material=material, stats=stats, paths=paths, mesh=mesh)

    # ---------------- sidecar（docs/00 §9.5）----------------

    def _sidecar(self, rp: ResolvedProfile, size: int,
                 stats: dict[str, float]) -> dict[str, Any]:
        meta = rp.get("meta") or {}
        sp = rp.get("species") or {}
        g = rp.get("geometry") or {}

        raw_latin = sp.get("latin")
        if not raw_latin or raw_latin == "__FILL__":
            latin = "template"
        else:
            latin = str(raw_latin).replace(" ", "_").lower()
        organ = rp.get("_organ_code") or "petal"
        stage = sp.get("bloom_stage")
        if not stage or stage == "__FILL__":
            stage = "full_open"
        face = g.get("face") or "adaxial"
        seed = meta.get("global_seed")
        if seed is None:
            seed = 0        # 结构常数：模板态无种子时为 0（确定性）

        # 置信度汇总（docs/00 §9.5：D 级必须为 0）
        conf_summary = {"A": 0, "B": 0, "C": 0, "D": 0}
        for m in rp.resolved.values():
            c = str(m.get("confidence", "D"))
            if c in conf_summary:
                conf_summary[c] += 1

        # docs/00 §9.5：D 级计数必须为 0 才可发布
        publishable = conf_summary.get("D", 0) == 0

        return {
            "_publishable": publishable,
            "asset_id": "%s__%s__%s__%s__%02d" % (organ, latin, stage, face, 1),
            "organ_code": organ,
            "species_key": latin,
            "schema_version": meta.get("schema_version") or "v1.0",
            "global_seed": seed,
            "orientation": meta.get("orientation") or "apex_up",
            "face": face,
            "uv_mode": g.get("uv_mode") or "full",
            "texture_size_px": size,
            "color_space": meta.get("color_space") or "hsl_srgb",
            "confidence_summary": conf_summary,
            "_stats": {k: round(float(v), 4) for k, v in stats.items()},
        }
