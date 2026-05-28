# -*- coding: utf-8 -*-
"""重排 分享.pptx → 分享_v2.pptx，按建议 storyline 调整页序与案例标题。"""
from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "分享.pptx"
OUT = ROOT / "分享_v2.pptx"

# 0-based slide indices from original deck
ORDER = [
    8,   # P1 封面（原 slide 9）
    0,   # P2 痛点（原 slide 1）
    3,   # P3 为什么做（原 slide 4）
    9,   # P4 核心定位（原 slide 10）
    5,   # P5 怎么做（原 slide 6）
    2,   # P6 古诗案例（原 slide 3）
    4,   # P7 相似题案例（原 slide 5）
    6,   # P8 作图题案例（原 slide 7）
    10,  # P9 落地进展（原 slide 11）
    7,   # P10 价值（原 slide 8）
    11,  # P11 结论（原 slide 12）
]

CASE_TITLES = {
    2: "案例 · 直接落地｜古诗校验：召回 99.81%，错误率 1.20%",
    4: "案例 · 部分落地｜相似题标注：人机一致率 95.5%，减少 40% 人工",
    6: "案例 · 及时止损｜数学作图题：三视图 95%，其他未达业务标准",
}

CASE_SUBTITLES = {
    2: "业务门槛 ≥95% ｜ 实际 99.81% ｜ 结论：标准客观，可直接上线",
    4: "业务门槛 ≥90% ｜ 实际 95.5% ｜ 结论：可辅助标注，需人工复核",
    6: "业务门槛 ≥90% ｜ 实际部分达标 ｜ 结论：暂不上线，避免无效投入",
}

TITLE_FIXES = {
    0: ("模型日新月异，但「能不能用」没有客观答案", None),
    3: ("判断框架：任务清不清 × 水位够不够 × 是否稳定", "批改场景不是问模型「能不能做」，而是问「做到什么程度可用」。"),
    5: ("配置化流程：样本 → 模型 → 评分 → 跑批 → 报告", "把样本、模型、评分方式、报告输出做成配置化流程。"),
    7: ("价值：提速 · 摸边界 · 支撑决策", "价值不止是提效，更是摸清能力边界，支撑产品决策。"),
    8: ("大模型自动评测平台", "让各场景的大模型能力从「可尝试」走向「可验证、可迭代」"),
}


def _set_title(slide, text: str) -> None:
    for shp in slide.shapes:
        if not shp.has_text_frame:
            continue
        if shp.name == "title" or (shp.top and shp.top.inches < 1.0):
            tf = shp.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            p.text = text
            for run in p.runs:
                run.font.size = Pt(28)
            return


def _set_subtitle(slide, text: str) -> None:
    for shp in slide.shapes:
        if not shp.has_text_frame or shp.name != "subtitle":
            continue
        tf = shp.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = text
        return


def _clone_slide(prs: Presentation, src_slide, layout) -> object:
    blank = layout
    new_slide = prs.slides.add_slide(blank)
    for shp in src_slide.shapes:
        el = shp.element
        new_el = copy.deepcopy(el)
        new_slide.shapes._spTree.insert_element_before(new_el, "p:extLst")
    return new_slide


def main() -> None:
    if not SRC.is_file():
        raise SystemExit(f"源文件不存在: {SRC}")
    src = Presentation(str(SRC))
    dst = Presentation(str(SRC))
    # 清空默认页，按 ORDER 重建
    while len(dst.slides) > 0:
        r_id = dst.slides._sldIdLst[0].rId
        dst.part.drop_rel(r_id)
        del dst.slides._sldIdLst[0]

    blank_layout = dst.slide_layouts[6] if len(dst.slide_layouts) > 6 else dst.slide_layouts[0]

    for orig_idx in ORDER:
        src_slide = src.slides[orig_idx]
        new_slide = _clone_slide(dst, src_slide, blank_layout)
        if orig_idx in CASE_TITLES:
            _set_title(new_slide, CASE_TITLES[orig_idx])
            sub = CASE_SUBTITLES.get(orig_idx)
            if sub:
                _set_subtitle(new_slide, sub)
        elif orig_idx in TITLE_FIXES:
            title, sub = TITLE_FIXES[orig_idx]
            _set_title(new_slide, title)
            if sub:
                _set_subtitle(new_slide, sub)

    dst.save(str(OUT))
    print(f"已生成: {OUT} ({len(dst.slides)} 页)")


if __name__ == "__main__":
    main()
