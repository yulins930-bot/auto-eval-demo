from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import html


OUT = Path("大模型评测跑批平台_汇报.pptx")

SLIDE_W = 13_333_500
SLIDE_H = 7_500_000


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def emu(x: float) -> int:
    return int(x * 914_400)


def color(hex_color: str) -> str:
    return hex_color.replace("#", "").upper()


def text_body(lines: list[str], size: int = 2400, fill: str = "1F2937", bold_first: bool = False) -> str:
    paragraphs = []
    for idx, line in enumerate(lines):
        safe = esc(line)
        bold = ' b="1"' if bold_first and idx == 0 else ""
        paragraphs.append(
            f"""
            <a:p>
              <a:pPr marL="0" indent="0"/>
              <a:r>
                <a:rPr lang="zh-CN" sz="{size}"{bold}>
                  <a:solidFill><a:srgbClr val="{color(fill)}"/></a:solidFill>
                  <a:latin typeface="Microsoft YaHei"/>
                  <a:ea typeface="Microsoft YaHei"/>
                  <a:cs typeface="Microsoft YaHei"/>
                </a:rPr>
                <a:t>{safe}</a:t>
              </a:r>
            </a:p>"""
        )
    return "\n".join(paragraphs)


def shape_text(
    shape_id: int,
    name: str,
    x: float,
    y: float,
    w: float,
    h: float,
    lines: list[str],
    size: int = 2400,
    fill: str = "1F2937",
    bg: str | None = None,
    bold_first: bool = False,
    radius: bool = False,
) -> str:
    preset = "roundRect" if radius else "rect"
    fill_xml = (
        f"<a:solidFill><a:srgbClr val=\"{color(bg)}\"/></a:solidFill>"
        if bg
        else "<a:noFill/>"
    )
    return f"""
      <p:sp>
        <p:nvSpPr>
          <p:cNvPr id="{shape_id}" name="{esc(name)}"/>
          <p:cNvSpPr txBox="1"/>
          <p:nvPr/>
        </p:nvSpPr>
        <p:spPr>
          <a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>
          <a:prstGeom prst="{preset}"><a:avLst/></a:prstGeom>
          {fill_xml}
          <a:ln><a:noFill/></a:ln>
        </p:spPr>
        <p:txBody>
          <a:bodyPr wrap="square" lIns="160000" tIns="120000" rIns="160000" bIns="120000"/>
          <a:lstStyle/>
          {text_body(lines, size=size, fill=fill, bold_first=bold_first)}
        </p:txBody>
      </p:sp>"""


def line_shape(shape_id: int, x1: float, y1: float, x2: float, y2: float, fill: str = "2563EB") -> str:
    return f"""
      <p:cxnSp>
        <p:nvCxnSpPr><p:cNvPr id="{shape_id}" name="connector"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>
        <p:spPr>
          <a:xfrm><a:off x="{emu(x1)}" y="{emu(y1)}"/><a:ext cx="{emu(x2 - x1)}" cy="{emu(y2 - y1)}"/></a:xfrm>
          <a:prstGeom prst="line"><a:avLst/></a:prstGeom>
          <a:ln w="22000"><a:solidFill><a:srgbClr val="{color(fill)}"/></a:solidFill></a:ln>
        </p:spPr>
      </p:cxnSp>"""


def slide_xml(title: str, subtitle: str | None, shapes: list[str], page: int) -> str:
    title_block = shape_text(10, "title", 0.65, 0.35, 11.8, 0.7, [title], 3200, "111827", bold_first=True)
    subtitle_block = (
        shape_text(11, "subtitle", 0.72, 1.0, 11.6, 0.45, [subtitle], 1500, "6B7280")
        if subtitle
        else ""
    )
    footer = shape_text(99, "footer", 11.65, 6.95, 0.8, 0.25, [str(page)], 1000, "9CA3AF")
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:bg><p:bgPr><a:solidFill><a:srgbClr val="F8FAFC"/></a:solidFill></p:bgPr></p:bg>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
      {title_block}
      {subtitle_block}
      {''.join(shapes)}
      {footer}
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sld>"""


def content_types(n: int) -> str:
    slides = "\n".join(
        f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        for i in range(1, n + 1)
    )
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
  <Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
  <Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
  {slides}
</Types>"""


def rels_root() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>"""


def presentation_xml(n: int) -> str:
    ids = "\n".join(f'<p:sldId id="{255 + i}" r:id="rId{i}"/>' for i in range(1, n + 1))
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId{n + 1}"/></p:sldMasterIdLst>
  <p:sldIdLst>{ids}</p:sldIdLst>
  <p:sldSz cx="{SLIDE_W}" cy="{SLIDE_H}" type="wide"/>
  <p:notesSz cx="6858000" cy="9144000"/>
  <p:defaultTextStyle/>
</p:presentation>"""


def presentation_rels(n: int) -> str:
    slide_rels = "\n".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        for i in range(1, n + 1)
    )
    master = f'<Relationship Id="rId{n + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  {slide_rels}
  {master}
</Relationships>"""


def slide_rels() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
</Relationships>"""


def static_parts() -> dict[str, str]:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {
        "docProps/app.xml": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
            xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>Cursor Generated Deck</Application>
  <PresentationFormat>Widescreen</PresentationFormat>
</Properties>""",
        "docProps/core.xml": f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
                   xmlns:dc="http://purl.org/dc/elements/1.1/"
                   xmlns:dcterms="http://purl.org/dc/terms/"
                   xmlns:dcmitype="http://purl.org/dc/dcmitype/"
                   xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>大模型评测跑批平台汇报</dc:title>
  <dc:creator>Cursor</dc:creator>
  <cp:lastModifiedBy>Cursor</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>
</cp:coreProperties>""",
        "ppt/slideMasters/slideMaster1.xml": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
  <p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles>
</p:sldMaster>""",
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>""",
        "ppt/slideLayouts/slideLayout1.xml": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank">
  <p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>""",
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>""",
        "ppt/theme/theme1.xml": """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Office Theme">
  <a:themeElements>
    <a:clrScheme name="Custom"><a:dk1><a:srgbClr val="111827"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F2937"/></a:dk2><a:lt2><a:srgbClr val="F8FAFC"/></a:lt2><a:accent1><a:srgbClr val="2563EB"/></a:accent1><a:accent2><a:srgbClr val="10B981"/></a:accent2><a:accent3><a:srgbClr val="F59E0B"/></a:accent3><a:accent4><a:srgbClr val="7C3AED"/></a:accent4><a:accent5><a:srgbClr val="EF4444"/></a:accent5><a:accent6><a:srgbClr val="64748B"/></a:accent6><a:hlink><a:srgbClr val="2563EB"/></a:hlink><a:folHlink><a:srgbClr val="7C3AED"/></a:folHlink></a:clrScheme>
    <a:fontScheme name="Custom"><a:majorFont><a:latin typeface="Microsoft YaHei"/><a:ea typeface="Microsoft YaHei"/></a:majorFont><a:minorFont><a:latin typeface="Microsoft YaHei"/><a:ea typeface="Microsoft YaHei"/></a:minorFont></a:fontScheme>
    <a:fmtScheme name="Custom"><a:fillStyleLst/><a:lnStyleLst/><a:effectStyleLst/><a:bgFillStyleLst/></a:fmtScheme>
  </a:themeElements>
</a:theme>""",
    }


def make_slides() -> list[str]:
    return [
        slide_xml(
            "大模型评测跑批平台",
            "让批阅机场景的大模型能力从“可尝试”走向“可验证、可迭代”",
            [
                shape_text(20, "summary", 1.0, 2.1, 11.3, 1.25, [
                    "围绕批改、识别、纠错等场景，将分散、重复、周期较长的评测工作，",
                    "抽象为配置驱动的自动化流程。"
                ], 2200, "FFFFFF", "2563EB", True, True),
                shape_text(21, "tags", 1.0, 4.05, 3.4, 0.8, ["多模型对比"], 2100, "1D4ED8", "DBEAFE", True, True),
                shape_text(22, "tags", 4.85, 4.05, 3.4, 0.8, ["自动报告生成"], 2100, "047857", "D1FAE5", True, True),
                shape_text(23, "tags", 8.7, 4.05, 3.4, 0.8, ["周期性验证"], 2100, "92400E", "FEF3C7", True, True),
            ],
            1,
        ),
        slide_xml(
            "第一层：为什么做",
            "批改场景不是问模型“能不能做”，而是问“做到什么程度可用”。",
            [
                shape_text(20, "question1", 0.85, 1.85, 3.75, 3.6, ["哪些任务", "能交给模型？"], 2600, "1D4ED8", "DBEAFE", True, True),
                shape_text(21, "question2", 4.8, 1.85, 3.75, 3.6, ["能力水位", "到什么程度能用？"], 2600, "047857", "D1FAE5", True, True),
                shape_text(22, "question3", 8.75, 1.85, 3.75, 3.6, ["稳定性", "是否足够支撑上线？"], 2600, "92400E", "FEF3C7", True, True),
                shape_text(23, "note", 1.2, 5.85, 10.9, 0.55, ["大模型看起来什么都能做，但批阅机更需要可量化、可复现、可判断的能力验证。"], 1750, "374151"),
            ],
            2,
        ),
        slide_xml(
            "核心定位",
            "识别适合自动化改造的批改与评测任务，并用评测数据支撑判断。",
            [
                shape_text(20, "left", 0.85, 1.75, 5.5, 3.9, [
                    "任务来源",
                    "数学、语文、英语批改",
                    "OCR 识别与纠错",
                    "答案、解析、评分等批阅机链路"
                ], 2050, "111827", "FFFFFF", True, True),
                shape_text(21, "right", 6.95, 1.75, 5.5, 3.9, [
                    "筛选标准",
                    "重复性强",
                    "规则相对明确",
                    "结果可量化",
                    "适合持续评测和自动化落地"
                ], 2050, "111827", "FFFFFF", True, True),
                line_shape(22, 6.45, 3.7, 6.85, 3.7),
            ],
            3,
        ),
        slide_xml(
            "第二层：怎么做",
            "把样本、模型、评分方式、报告输出做成配置化流程。",
            [
                shape_text(20, "step1", 0.75, 2.15, 2.35, 1.25, ["样本集", "按场景沉淀测试数据"], 1700, "1D4ED8", "DBEAFE", True, True),
                shape_text(21, "step2", 3.3, 2.15, 2.35, 1.25, ["模型配置", "多模型并行对比"], 1700, "047857", "D1FAE5", True, True),
                shape_text(22, "step3", 5.85, 2.15, 2.35, 1.25, ["评分模式", "规则/模型/人工对照"], 1700, "92400E", "FEF3C7", True, True),
                shape_text(23, "step4", 8.4, 2.15, 2.35, 1.25, ["跑批执行", "断点续跑与批量验证"], 1700, "5B21B6", "EDE9FE", True, True),
                shape_text(24, "step5", 10.95, 2.15, 1.8, 1.25, ["报告", "自动生成"], 1700, "BE123C", "FFE4E6", True, True),
                line_shape(25, 3.1, 2.78, 3.28, 2.78),
                line_shape(26, 5.65, 2.78, 5.83, 2.78),
                line_shape(27, 8.2, 2.78, 8.38, 2.78),
                line_shape(28, 10.75, 2.78, 10.93, 2.78),
                shape_text(29, "bottom", 1.05, 4.75, 11.2, 0.85, ["配置驱动的好处：新模型发布后，只需调整模型与任务配置，就能快速验证能力水位。"], 1950, "FFFFFF", "111827", True, True),
            ],
            4,
        ),
        slide_xml(
            "平台能力",
            "将一次性评测沉淀为可复用的工程能力。",
            [
                shape_text(20, "cap1", 0.9, 1.7, 5.55, 1.25, ["多模型对比", "同一批样本横向比较不同模型、不同参数的效果。"], 1850, "111827", "FFFFFF", True, True),
                shape_text(21, "cap2", 6.9, 1.7, 5.55, 1.25, ["多评分模式", "支持规则评分、模型辅助评分、人工标注对照等方式。"], 1850, "111827", "FFFFFF", True, True),
                shape_text(22, "cap3", 0.9, 3.45, 5.55, 1.25, ["断点续跑", "适配长周期、大样本任务，减少失败后的重复成本。"], 1850, "111827", "FFFFFF", True, True),
                shape_text(23, "cap4", 6.9, 3.45, 5.55, 1.25, ["自动报告生成", "输出可对比、可追踪、可复盘的评测结论。"], 1850, "111827", "FFFFFF", True, True),
                shape_text(24, "cap5", 0.9, 5.2, 11.55, 0.85, ["周期性验证：让能力水位从“某次实验结果”变成持续可观察的产品指标。"], 1950, "047857", "D1FAE5", True, True),
            ],
            5,
        ),
        slide_xml(
            "当前落地进展",
            "已完成 10+ 个评测需求，覆盖多学科与 OCR 纠错场景。",
            [
                shape_text(20, "num", 0.9, 1.75, 3.25, 2.4, ["10+", "评测需求已完成"], 3200, "FFFFFF", "2563EB", True, True),
                shape_text(21, "areas", 4.55, 1.75, 7.8, 2.4, [
                    "覆盖场景",
                    "数学：解题、批改、评分一致性",
                    "语文：主观题、诗词与文本校验",
                    "英语：作文、纠错与评分",
                    "OCR：识别结果纠错与质量评估"
                ], 1900, "111827", "FFFFFF", True, True),
                shape_text(22, "mechanism", 0.9, 4.8, 11.45, 0.95, ["正在逐步形成周期性评测机制，为后续新模型发布、策略调整提供稳定验证入口。"], 1900, "047857", "D1FAE5", True, True),
            ],
            6,
        ),
        slide_xml(
            "第三层：带来什么价值",
            "价值不止是提效，更是摸清能力边界，支撑产品决策。",
            [
                shape_text(20, "value1", 0.9, 1.8, 3.55, 3.55, ["评测效率提升", "减少重复人工工作", "缩短新模型验证周期", "提升报告产出一致性"], 1900, "1D4ED8", "DBEAFE", True, True),
                shape_text(21, "value2", 4.9, 1.8, 3.55, 3.55, ["能力边界沉淀", "知道模型在哪些任务可用", "知道哪些任务不稳定", "知道需要怎么调参或回退"], 1900, "047857", "D1FAE5", True, True),
                shape_text(22, "value3", 8.9, 1.8, 3.55, 3.55, ["自动化落地依据", "判断哪些环节适合自动化", "持续优化批阅机能力", "降低产品试错成本"], 1900, "92400E", "FEF3C7", True, True),
            ],
            7,
        ),
        slide_xml(
            "结论：从 API 调用到工程闭环",
            "真正的优化，是把模型能力纳入可评测、可调参、可回退、可持续迭代的流程。",
            [
                shape_text(20, "loop1", 0.85, 2.05, 2.65, 1.05, ["能力摸底"], 2200, "1D4ED8", "DBEAFE", True, True),
                shape_text(21, "loop2", 3.8, 2.05, 2.65, 1.05, ["效果评测"], 2200, "047857", "D1FAE5", True, True),
                shape_text(22, "loop3", 6.75, 2.05, 2.65, 1.05, ["任务筛选"], 2200, "92400E", "FEF3C7", True, True),
                shape_text(23, "loop4", 9.7, 2.05, 2.65, 1.05, ["自动化落地"], 2200, "5B21B6", "EDE9FE", True, True),
                line_shape(24, 3.5, 2.58, 3.78, 2.58),
                line_shape(25, 6.45, 2.58, 6.73, 2.58),
                line_shape(26, 9.4, 2.58, 9.68, 2.58),
                shape_text(27, "closing", 1.1, 4.45, 11.0, 1.25, [
                    "这件事的核心不是简单调用大模型 API，",
                    "而是让大模型从单点尝试变成可验证、可迭代的产品能力。"
                ], 2350, "FFFFFF", "111827", True, True),
            ],
            8,
        ),
    ]


def main() -> None:
    slides = make_slides()
    with ZipFile(OUT, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types(len(slides)))
        z.writestr("_rels/.rels", rels_root())
        z.writestr("ppt/presentation.xml", presentation_xml(len(slides)))
        z.writestr("ppt/_rels/presentation.xml.rels", presentation_rels(len(slides)))
        for path, xml in static_parts().items():
            z.writestr(path, xml)
        for i, xml in enumerate(slides, start=1):
            z.writestr(f"ppt/slides/slide{i}.xml", xml)
            z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", slide_rels())
    print(OUT.resolve())


if __name__ == "__main__":
    main()
