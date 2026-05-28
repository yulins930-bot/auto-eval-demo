"""
古典文言（含古诗词、古文、语录等）OCR 标答质检 — 共享逻辑（供 test_api.py、model_runs/*/run_verify.py 调用；输入 CSV 见 data/）。
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading

from llm_usage_cost import (
    UsageLogWriter,
    get_call_meta,
    get_usage_log_writer,
    set_call_meta,
    usage_log_scope,
)


_print_lock = threading.Lock()


def _print_msg(*args, **kwargs) -> None:
    """并发质检时避免多行日志交错。"""
    kwargs.setdefault('flush', True)
    with _print_lock:
        print(*args, **kwargs)


LLM_PROMPT_TEMPLATE = """你是语文**古典文言**校对助手。待校验文本为老师答案卷 **OCR 标答**（可能有误识）。你**有题干与大题说明**，须**先理解题意**再比对 OCR。

**管线说明**：**无题干**时过短 OCR 由程序处理；**有题干**时本层才收到极短答案，须结合题干判断。

**题干与材料范围（必读）**
- 先判断该空在题干中要求的是：**默写名句、填词/填句、作者/朝代/篇名、鉴赏选句**等中的哪一种；LaTeX/符号仅辅助理解题意。
- **体裁**：默写、填空以**诗词、古文、语录**等为常，**禁止**仅因「像散文不像诗」否决——与无题干 OCR 质检口径一致，以**题干实际要求**为准。

**忠于通行原文与题干锚点（必读）**
- 若题干**点名篇目、作者或明确语境**（如「《赤壁赋》中写…的句子」）：则 OCR 须与该**语境下教材/通行本**中相应句子的用字**逐字一致**（去标点后比对汉字）。**禁止**用「异体」「异文」为与通行句不同的字开脱；需改字即 `ocr_misread`，`correct_text` 填该语境下应有写法。
- **名句重出 / 多源并存**：若题干**未**锁定具体篇目，而同一联句在多部书中**通行写法不同**，在判错前须自问：OCR 是否与**至少一种**常见教材/选本中的通行句**逐字一致**？若是 → `correct: true`，`reason` 写明所据书源；**禁止**只锚定最先想到的篇目而忽视与另一通行本吻合。
- **片段填空**：题干若只要求句中**一部分**（多空、只填后半联等），**不要**要求 OCR 呈现整句；只判断**题干所指片段**在通行原文中是否**逐字**对应。**禁止**以「未写全句」为由判错。
- **多空逐空 / 半句（必读）**：题干文字上可能写「填写完整两句」「写出上下联」等，但若当前输入是**该空位单独一条 OCR**（一空一行），则**只判断这一空**：OCR 只要与**该空在通行本中应对应的那一段连续文字**（可为一句中的半句、一联中的半联、多空里的一空）逐字一致，即 **`correct: true`**。**禁止**以「整题未写全两句」「未完成整题答题内容」「OCR 只是全题答案的一部分」作为该行判错理由。该行只看“这段字能否放进这个空”，不做整题补全要求。

**主观 / 开放题**：鉴赏、多选题等**不要**当文学裁判争唯一答案；看 OCR 是否在题干约束下**可接受**。题干**过于模糊**、无法判断该空应长什么样 → `ambiguous`。

**correct 的语义（必读）**：`correct` 表示当前这条 OCR 字符串是否在**题干 + 合理教材语境**下成立。**凡须改字才能符合上述语境** → `correct: false`，`ocr_misread`。**禁止**「心里已按原文修正却仍标 true」。若老师所填内容在题意下明显不该出现、而非 OCR 误识 → `teacher_error`（少见）。
**标点**：一般不因标点单独判错；以去标点后汉字串为准。

{stem_block}
【待校验 OCR】{ocr_text}
仅输出一个 JSON 对象：
{{"correct": true或false, "correct_text": "...", "error_type": "none/ocr_misread/teacher_error/ambiguous", "confidence": 0.0到1.0, "reason": "一句至数句，说明题干约束与比对依据"}}"""


LLM_PROMPT_TEMPLATE_GROUP = """同一小题多空；**表格/列举顺序不表示空的先后顺序**，只以 blank_index_in_topic 区分空位。逐条看每条 OCR 是否满足**该空题干**；若某 trace 下实际空数少于题干预期，以已有行为准。

**与单空规则一致**：古典文言（诗词/古文/语录等）、**题干锚点优先**、**忠于通行原文**（禁止异体开脱）、**名句多源**（题干未锁篇目时 OCR 与任一通行为真即可）、**片段/多空逐空不误判半句或只填一空**、主观题不争唯一解、`ambiguous` 用于题意不清。
- **逐空比对（必读）**：一行即一空。题干若写「填写完整两句」等，仍**按 blank_index_in_topic 逐条**判断：该行 OCR 只需与该空在通行本中**应对应的连续片段**（可为半句、半联）逐字一致即可，**禁止**以「整题两句未在同一行写全」否定该行。

**correct 语义**：每条仅针对该行 OCR；须改字才合题干/语境 → 该行 `ocr_misread`；老师标答与题意明显不符（非 OCR 问题）→ `teacher_error`。

{stem_block}
【各空】（blank_index_in_topic + OCR）
{blanks_block}
仅输出 JSON 数组，共 {n} 条，每条须含 blank_index_in_topic，字段同单空：correct、correct_text、error_type、confidence、reason（含题干约束简述）。"""


# 无题干：仅根据 OCR 与可溯源的古典文言原文对齐（诗词、古文、语录等）；不注入 topic_title / sub_topic_stem 等。
LLM_PROMPT_TEMPLATE_OCR_ONLY = """你是语文**古典文言** OCR 质检助手。下面**没有**题目与题干，只有 OCR 文字。
  **管线说明**：**无题干**时有效汉字 **≤2 字**由程序直接 NA（**单字常见朝代名**如「唐宋元明清」等除外，仍进层一）；有题干时不在此列。

  **前置说明**：判断文本类型（诗/古文/语录）但**不以文体为判错理由**——诗词、古辞赋、古文散文（史传、诸子）、**语录体**（如《论语》《孟子》等）的通行原文，**同等对待**。**禁止**以
  「本句是散文/语录而非诗句」为由判 `correct: false`；你只判断：OCR 是否与某条**可指认的通行原文**（去标点后）在**当次比对的粒度上**一致。

  本任务的核心是：**能在可靠古籍/教材中溯源到出处**，并按下面规则与 OCR **严格比对**——**不是**泛泛「读起来像古文」。

  **忠于通行原文（必读）**
  - 先选定一处**通行本/教材常见写法**中的原句作为对照；去标点后，与本次 OCR
  **参与比对的那一段**须**逐字一致**。**禁止**用「异体」「异文」「体例不同」等为与通行句不同的字开脱——**原文该字是什么，就怎么比**；凡需改字才能与通行句一致，即 `correct: false`，`ocr_misread`，`correct_text`
  填通行句中应用的字序与用字。
  - **仅允许**与通行句的差异：**标点**（见下条）、不影响认读的空白/全半角；除此之外不对「某个字另一种写法」自作宽限。

  **片段 / 半句（必读）**
  - 若 OCR **客观上只是整句中的一段**（只扫到半句、只含名句后半、多空位只填局部等），**不要**要求 OCR 必须呈现**整句**；只在该通行原句上取出**与 OCR 等长的连续片段**（位置与原文一致的一段）。若 OCR
  与该片段逐字一致 → `correct: true`。**禁止**以「漏识前文/后文」「未含全句」为由判 `correct: false`。

  **名句重出 / 多源并存（必读）**
  - 短句、联语常被**多篇传世文献**引用或化用，**各篇通行本用字可能不同**（例：《楚辞·九歌·湘君》作「桂棹兮兰**枻**」，苏轼《前赤壁赋》作「桂棹兮兰**桨**」——两句仅一字之别，但各有书证）。**在断言 OCR
  与「原文」不符之前**，须自问：是否存在**另一部常见教材/选本中的篇目**，其通行句与 OCR **逐字一致**？
  - **若存在这样的篇目**：则 OCR 应判 **`correct: true`**，`reason` 写明**与 OCR 对齐的那一处书源**（可附一句说明「此句亦见于他篇，该篇用字不同」，**不要**单凭与其中一篇不同就判错）。
  - **禁止**先入为主只锚定最先想到的篇目；**禁止**在 OCR 已与某通行本吻合时，仍以「与另一篇不同」为唯一理由判 `ocr_misread`。

  **correct 与溯源的关系（必读）**
  - **`correct: true` 且 `error_type: none`**：**仅当**能溯源，且按上两条「忠于原文 / 片段比对」规则成立。`reason` 须写清：书名或篇名、通行原句（若系片段比对，写明原句并指明所比片段）。
  - **`无法溯源至任何确定的通行原文`**：**一律不得**标 `correct: true`。应标 `correct: false`，`error_type: ocr_misread`（优先）；`correct_text` 可填推测并说明不确定。
  - **已溯源但与通行本在当次片段上不一致**（错字、脱字、多字、次序错）：`correct: false`，`ocr_misread`。
  - **明显乱码、断不成句**：`correct: false`；难以定类可用 `ambiguous`，但**仍不是** `correct: true`。
  - **极短 / 极不确定**：信息量过低难溯源时可 `ambiguous`；**非**极短仍按上文。

  **禁止**使用 `teacher_error`；**禁止**因文体不符而判错（文体不是本层理由）。
  **标点（必读）**：不得仅因标点不同而判错；汉字串以去标点后的对齐为准。

  **溯源（写在 reason 内）**：写明篇名、通行原句与本次是**整句对齐**还是**片段对齐**。**禁止**「无法溯源但通顺故 true」。

  **text_type 判定（必读）**：根据溯源到的通行原文所属文体，从以下四值中**严格选一**：
  - `POEM`：诗、词、曲、辞赋等韵文（如唐诗宋词、《楚辞》《琵琶行》《赋得古原草送别》等）。
  - `ANCIENT_PROSE`：古文散文（史传、诸子、骈散文、序记等，如《史记》《左传》《岳阳楼记》《赤壁赋》等）。
  - `ANALECTS`：语录体（《论语》《孟子》《传习录》等以言论汇编为主的文献）。
  - `UNKNOWN`：**仅限**完全无法溯源**且** error_type 为 ambiguous 的情况。

  **text_type 字段是分类标记，不影响 correct 判断**：无论是 POEM/ANCIENT_PROSE/ANALECTS，只要按上文「忠于原文 / 片段比对 / 多源并存」规则成立，都正常判 `correct: true`。

  【待校验 OCR 原文】{ocr_text}
  仅输出一个 JSON 对象：
  {{"text_type": "POEM/ANCIENT_PROSE/ANALECTS/UNKNOWN", "correct": true或false, "correct_text": "...", "error_type": "none/ocr_misread/ambiguous", "confidence": 0.0到1.0, "reason": "含溯源与比对方式（整句或片段）及结论，10个字以内"}}"""


# 无题干 + 层一判定为「朝代/诗人等专名」：主质检只判专名用字是否合理，不要求整句古籍溯源。
LLM_PROMPT_TEMPLATE_OCR_ONLY_PROPER_NAME = """你是语文**古典专名** OCR 质检助手。下面 OCR **没有**题干；上游层一已判定内容**主要为朝代名、或诗人/文学家姓名**（双字名等），**不是**完整诗词/古文句。
本层**不要**按「必须溯源到某篇某句」来否决；只判断：OCR 是否像**史籍/教材中对该朝代或该人物的通行写法**（**以通行写法为准**，与通行写法不符则判 OCR 有误，**勿**以「异体」含糊带过）。明显错字、误识、乱码则 `correct: false`，`ocr_misread`，`correct_text` 填通行写法；一致则 `correct: true`，`none`，`reason` 简述依据。

**禁止**因「不是诗句」而判错；**禁止**使用 `teacher_error`。

【待校验 OCR 原文】{ocr_text}
仅输出一个 JSON 对象：
{{"correct": true或false, "correct_text": "...", "error_type": "none/ocr_misread/ambiguous", "confidence": 0.0到1.0, "reason": "一句至数句"}}"""


LLM_PROMPT_TEMPLATE_GROUP_OCR_ONLY = """以下多条来自同一小题下的多个空位，**仅用于对齐 blank_index_in_topic**；**没有**题目与标准答案。
**表格/列举顺序不表示空的先后顺序**，只以 blank_index_in_topic 区分。对每一行 OCR **单独**判断；规则与单空一致：诗词、古文、语录等均可溯源；**禁止**因文体判错。
**忠于通行原文**：与单空相同——**禁止**以异体/异文宽纵；逐字以所选通行本为准。
**片段 / 半句**：若某行 OCR 仅为原句中一段，只比对该片段与通行句中**等长连续子串**是否一致；**禁止**因未含整句而判错。
**名句重出 / 多源**：与单空相同——短句可能在多篇中字不同；**若 OCR 与任一常见通行本逐字一致即判可接受**，勿只锚定一篇。

**能溯源且比对成立**才可 `correct: true`；**无法溯源**该行一律 `correct: false`（通常 `ocr_misread`）；禁止 teacher_error。
**标点**：不得仅因标点判错。

**溯源（每条 reason）**：写明篇名、通行句及**整句或片段**比对方式；无法溯源则该行不得 `correct: true`。

【各空】（blank_index_in_topic + OCR）
{blanks_block}
仅输出 JSON 数组，共 {n} 条，每条须含 blank_index_in_topic，字段同单空：correct、correct_text、error_type、confidence、reason（含溯源）。"""


LLM_PROMPT_TEMPLATE_GROUP_OCR_ONLY_PROPER_NAME = """以下多条来自同一小题下的多个空位，**没有**题目；层一已判定为**朝代名或诗人/文学家姓名**类 OCR。对每一行**单独**判断：OCR 是否像**通行的**朝代称谓或人名用字；**不要**整句古籍溯源。明显误识则 `ocr_misread`；合理则 `none`。禁止 teacher_error。
**表格/列举顺序不表示空的先后顺序**，只以 blank_index_in_topic 区分。

【各空】（blank_index_in_topic + OCR）
{blanks_block}
仅输出 JSON 数组，共 {n} 条，每条须含 blank_index_in_topic，字段同单空：correct、correct_text、error_type、confidence、reason。"""


# 前置（仅 OCR）：轻量分流；**无题干**时 1～2 字由代码拦截（单字朝代名除外），不调本层
LLM_CLASSICAL_PREFILTER_PROMPT = """你是语文文本分类助手。下面是从答题卡上**OCR 识别**出的文字，可能含**错字**（形近、笔画、同音混用等），不要求字面完美。

**说明（仅纯 OCR 管线）**：有效汉字**仅一二字**且无题干时，除**单字常见朝代名**外，上游已直接不质检；你收到的多为**三字及以上**，或**单字朝代**。若仍见极短串，请结合常识判断。

请判断应进入哪一类（**主流程在下游**，本层只做轻量分流）：

1. **proceed**：可进入主质检，包括：
   - **诗文/文言摘录**：古诗词、古辞赋、古文散文、语录（如《论语》）等；
   - **朝代/专名**：含**单字朝代**（如「唐」「宋」）、双字及以上称谓或人名（如「李白」「唐代」）；主质检专判专名是否合理。
2. **reject**：明显**非**古典书面语（现代白话、口语、说明、公式、代码、乱码、纯英文数字、空白/仅标点等）。
3. **na**：信息量不足、**无法可靠判断**；若 OCR 完全无法解读再标 na。

**entry_type**（仅当 verdict 为 proceed 时必填）：`literary`（诗文/名句/语录句等）、`proper_name`（仅朝代或仅人名等专名）、`mixed`（既有句又有专名等）。

【OCR 文本】
{ocr_text}

仅输出一个 JSON 对象（示例）：
{{"verdict": "proceed或reject或na", "entry_type": "literary或proper_name或mixed或空字符串", "reason": "一句"}}"""


# 前置（有题干）：层一可结合题目判断极短 OCR 是否与默写/填空语境契合
LLM_CLASSICAL_PREFILTER_PROMPT_WITH_STEM = """你是语文文本分类助手。下面同时给出**题目/题干**与**该空 OCR 标答**。OCR 可能含错字。

**层一定位（必读）**：本层只做**题类/题材分流**——该题是否属于**古诗词、古文散文、语录名句、文言词句**等**古典书面语相关**默写或填空（与纯 OCR 管线层一的「是否古典材料」口径一致）。**禁止**在本层做**正确性**判断：不得因「与通行句/心里想的标准答案不符」「单字不像名句」「一二字说不通」而 **reject**；对错、误识由**下游主质检**处理。题干说明是**本题是否该走古典质检**的首要依据，权重高于对 OCR 字面的「像不像标答」。

**混合判定规则（题干 + OCR）**：
- 先看题干：若题干指向古典相关默写/填句/文言任务，默认应进入古典质检通道。
- 再看 OCR 形态：若 OCR 明显不是作答内容，而是**翻译题题干、选择题选项、阅读理解说明、步骤性提示语、纯现代文说明句、无关模板文本**等，可直接 **reject**（即使题干是古典题，也可能是框选/识别到了错误区域）。
- 若 OCR 本身信息量低（单字、双字、残片、疑似错字）而无法单看判断，优先依题干语境给 **proceed**，把真伪留给层二。
- 只有当题干与 OCR 都不足以判断题类时，给 **na**。

1. **proceed**：题干语境下为古典默写、名句、古文词句、鉴赏摘句、朝代/人名等应检项之一即可；**勿**因 OCR 与标答不同而拒绝进入主质检。OCR 过短/可疑时也应优先 proceed。
2. **reject**：题干**本身**明显非古典书面语任务；或 OCR 明显是错区域识别到的**题目说明/翻译要求/选项文本/阅读理解描述**等非作答文本。**不是**「默写题里单字写错了」这种情况。
3. **na**：题干与 OCR 信息仍不足以判断题类。

**entry_type**：`literary` | `proper_name` | `mixed`（proceed 时必填）。

{stem_block}
【该空 OCR】
{ocr_text}

仅输出一个 JSON 对象：
{{"verdict": "proceed或reject或na", "entry_type": "literary或proper_name或mixed或空字符串", "reason": "一句"}}"""


def build_stem_block(row: dict | None, stem_fallback: str) -> str:
    if row:
        title = (row.get('topic_title') or '').strip()
        sub = (row.get('sub_topic_stem') or '').strip()
        if title and sub:
            return f'【大题说明】{title}\n【小题题干】{sub}'
        if sub:
            return f'【小题题干】{sub}'
        if title:
            return f'【大题说明】{title}'
    return stem_fallback


def subtopic_group_key(row: dict) -> tuple[str, str, str]:
    """同一小题：trace + 大题 + 小题，多空合并质检。"""
    return (
        str(row.get('trace_id', '')).strip(),
        str(row.get('topic_id', '')).strip(),
        str(row.get('sub_topic_id', '')).strip(),
    )


def blank_sort_key(row: dict):
    v = row.get('blank_index_in_topic', '')
    try:
        return (0, int(v))
    except (TypeError, ValueError):
        return (1, str(v))


def build_blanks_block(group_rows: list[dict]) -> str:
    lines = []
    for r in sorted(group_rows, key=blank_sort_key):
        idx = r.get('blank_index_in_topic', '')
        ocr = (r.get('ocr_standard_answer') or '').strip()
        disp = ocr if ocr else '（本空 OCR 为空）'
        lines.append(f'- blank_index_in_topic={idx!s}  OCR标答：「{disp}」')
    return '\n'.join(lines)


def parse_llm_json_any(text: str):
    text = re.sub(r'^```json\s*', '', text.strip())
    text = re.sub(r'\s*```$', '', text)
    return json.loads(text)


def normalize_group_response(parsed) -> list[dict]:
    if isinstance(parsed, list):
        return [x for x in parsed if isinstance(x, dict)]
    if isinstance(parsed, dict):
        for k in ('results', 'blanks', 'items', 'data', 'answers'):
            v = parsed.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        if 'correct' in parsed or 'blank_index_in_topic' in parsed:
            return [parsed]
    raise ValueError(f'无法解析为对象数组: {type(parsed)}')


DEFAULT_STEM = '《氓》中写女子回忆小时候与氓嬉戏玩耍的快乐场景的诗句是："____，____。"'
DEFAULT_OCR = '言笑宴宴'

DEFAULT_MODEL = {
    'gemini': 'gemini-2.0-flash',
    'gpt': 'gpt-4o-mini',
}

# 默认并发；可用环境变量 LLM_MAX_WORKERS 覆盖（见 default_max_workers）
DEFAULT_MAX_WORKERS = 24

_urllib3_pool = None


def default_max_workers(fallback: int | None = None) -> int:
    """
    读取环境变量 LLM_MAX_WORKERS；未设置时用 fallback（默认 DEFAULT_MAX_WORKERS）。
    各 run_verify 传入脚本内的 MAX_WORKERS 作为 fallback，便于单目录调参。
    """
    fb = DEFAULT_MAX_WORKERS if fallback is None else fallback
    s = os.environ.get('LLM_MAX_WORKERS', '').strip()
    if not s:
        return max(1, int(fb))
    try:
        return max(1, int(s))
    except ValueError:
        return max(1, int(fb))


def _effective_workers(requested: int, n_tasks: int) -> int:
    """不超过任务数，避免空占线程。"""
    if n_tasks <= 0:
        return 1
    return max(1, min(max(1, requested), n_tasks))


def _http_json(
    url: str,
    payload: dict | None,
    headers: dict[str, str],
    method: str = 'POST',
    timeout: int = 120,
) -> dict:
    """优先 urllib3 连接池（复用 TCP）；未安装则回退标准库 urllib。"""
    try:
        return _http_json_pool(url, payload, headers, method=method, timeout=timeout)
    except ImportError:
        pass
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')
        raise RuntimeError(f'HTTP {e.code}: {body[:800]}') from e


def _http_json_pool(
    url: str,
    payload: dict | None,
    headers: dict[str, str],
    *,
    method: str = 'POST',
    timeout: int = 120,
) -> dict:
    """需 pip install urllib3；多线程下复用连接，降低握手延迟。"""
    global _urllib3_pool
    import urllib3

    if _urllib3_pool is None:
        _urllib3_pool = urllib3.PoolManager(
            maxsize=64,
            num_pools=32,
            retries=False,
        )
    body = json.dumps(payload).encode('utf-8') if payload is not None else None
    h = dict(headers)
    if body is not None:
        h.setdefault('Content-Type', 'application/json')
    to = urllib3.Timeout(connect=30.0, read=float(timeout))
    r = _urllib3_pool.request(method, url, body=body, headers=h, timeout=to)
    text = r.data.decode('utf-8', errors='replace')
    if r.status >= 400:
        raise RuntimeError(f'HTTP {r.status}: {text[:800]}')
    return json.loads(text)


def call_gemini(
    api_key: str,
    prompt: str,
    model: str,
    *,
    max_output_tokens: int = 512,
    timeout: int = 120,
) -> dict:
    url = (
        'https://generativelanguage.googleapis.com/v1beta/models/'
        f'{model}:generateContent?key={urllib.parse.quote(api_key)}'
    )
    payload = {
        'contents': [{'parts': [{'text': prompt}]}],
        'generationConfig': {
            'maxOutputTokens': max_output_tokens,
            'temperature': 0.2,
        },
    }
    return _http_json(url, payload, {'Content-Type': 'application/json'}, timeout=timeout)


def _openai_chat_uses_max_completion_tokens(model: str) -> bool:
    """gpt-5.x / 部分新模型要求 max_completion_tokens，拒绝 max_tokens。"""
    m = (model or '').lower().strip()
    if m.startswith('gpt-5'):
        return True
    if m.startswith('o1') or m.startswith('o3') or m.startswith('o4'):
        return True
    return False


def call_openai_chat(
    api_key: str,
    prompt: str,
    model: str,
    *,
    base_url: str = 'https://api.openai.com/v1',
    max_tokens: int = 512,
    timeout: int = 120,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> dict:
    url = base_url.rstrip('/') + '/chat/completions'
    token_key = (
        'max_completion_tokens'
        if _openai_chat_uses_max_completion_tokens(model)
        else 'max_tokens'
    )
    payload = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
        token_key: max_tokens,
        'temperature': 0.2,
    }
    if reasoning_effort:
        payload['reasoning_effort'] = reasoning_effort
    if extra_request_fields:
        payload.update(extra_request_fields)
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}',
    }
    return _http_json(url, payload, headers, timeout=timeout)


def extract_text_from_llm_response(provider: str, body: dict) -> str:
    if provider == 'gemini':
        cands = body.get('candidates') or []
        if not cands:
            err = body.get('error', {})
            raise ValueError(f'Gemini 无 candidates: {err}')
        parts = (cands[0].get('content') or {}).get('parts') or []
        return ''.join(p.get('text', '') for p in parts).strip()
    if provider == 'gpt':
        choices = body.get('choices') or []
        if not choices:
            raise ValueError(f'GPT 无 choices: {body!r}'[:500])
        msg = choices[0].get('message') or {}
        return (msg.get('content') or '').strip()
    raise ValueError(f'未知 provider: {provider}')


def parse_llm_json_text(text: str) -> dict:
    parsed = parse_llm_json_any(text)
    if isinstance(parsed, dict):
        return parsed
    raise ValueError('期望单个 JSON 对象')


def resolve_api_key(
    provider: str,
    explicit: str,
    *,
    env_fallback: tuple[str, ...] = (),
) -> str:
    """
    explicit 非空则用之；否则按 provider 读环境变量。
    env_fallback：额外依次尝试的环境变量名（用于火山 Ark / 智谱 / DashScope 等脚本）。
    """
    if explicit.strip():
        return explicit.strip()
    for name in env_fallback:
        v = os.environ.get(name, '')
        if v.strip():
            return v.strip()
    if provider == 'gemini':
        return (
            os.environ.get('GEMINI_API_KEY', '')
            or os.environ.get('GOOGLE_API_KEY', '')
        )
    if provider == 'gpt':
        return os.environ.get('OPENAI_API_KEY', '')
    return ''


def load_csv_rows(path: Path | str, max_rows: int | None) -> list[dict]:
    path = Path(path)
    raw = path.read_bytes()
    text: str | None = None
    last_err: UnicodeDecodeError | None = None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'gbk'):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError as e:
            last_err = e
    if text is None:
        raise last_err  # type: ignore[misc]
    f = io.StringIO(text)
    reader = csv.DictReader(f)
    rows = []
    for i, row in enumerate(reader):
        if max_rows is not None and i >= max_rows:
            break
        rows.append(dict(row))
    return rows


def write_verified_csv(rows: list[dict], path: Path | str) -> None:
    if not rows:
        raise ValueError('无数据可写')
    path = Path(path)
    base_fields = list(rows[0].keys())
    extra = [
        'llm_provider', 'llm_model',
        'llm_prefilter_is_classical', 'llm_prefilter_reason', 'llm_prefilter_entry_type',
        'llm_correct', 'llm_correct_text', 'llm_error_type',
        'llm_confidence', 'llm_reason',
    ]
    fieldnames = base_fields + [c for c in extra if c not in base_fields]
    with open(path, 'w', encoding='utf-8-sig', newline='') as wf:
        w = csv.DictWriter(wf, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def _apply_llm_result_to_row(row: dict, provider: str, model: str, llm_result: dict) -> None:
    row['llm_provider'] = provider
    row['llm_model'] = model
    row['llm_correct'] = llm_result.get('correct', '')
    row['llm_correct_text'] = llm_result.get('correct_text', '')
    row['llm_error_type'] = llm_result.get('error_type', '')
    row['llm_confidence'] = llm_result.get('confidence', '')
    row['llm_reason'] = llm_result.get('reason', '')


def _apply_empty_row(row: dict, provider: str, model: str) -> None:
    row.update({
        'llm_provider': provider,
        'llm_model': model,
        'llm_correct': '', 'llm_correct_text': '',
        'llm_error_type': 'empty_answer',
        'llm_confidence': '', 'llm_reason': '答案为空',
    })


def _apply_error_row(row: dict, provider: str, model: str, err: str) -> None:
    row['llm_provider'] = provider
    row['llm_model'] = model
    row.update({
        'llm_correct': 'ERROR', 'llm_correct_text': '',
        'llm_error_type': 'api_error',
        'llm_confidence': '', 'llm_reason': err[:200],
    })


def _apply_na_not_classical_row(row: dict, provider: str, model: str, reason: str) -> None:
    """层一否决或层一 NA：不做主质检，主质检字段统一为 NA。"""
    row['llm_provider'] = provider
    row['llm_model'] = model
    row.update({
        'llm_correct': 'NA',
        'llm_correct_text': 'NA',
        'llm_error_type': 'NA',
        'llm_confidence': 'NA',
        'llm_reason': reason,
    })


# 有效汉字计数（纯 OCR 短文本规则）
_CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf]')


def _cjk_char_count(text: str) -> int:
    return len(_CJK_RE.findall(text or ''))


# 纯 OCR、无题干时：单字若属常见「朝代/时期」单字称谓，仍进入层一（否则无法区分「唐」与篇首字）
DYNASTY_SINGLE_CHARS = frozenset(
    '夏商周秦汉魏晋隋唐宋元明清齐楚燕韩赵魏梁陈吴蜀越辽金郑虞'
)


def _ocr_only_should_skip_short_text(ocr_stripped: str) -> bool:
    """
    仅 ocr_only=True 时使用：无题干时 1～2 个有效汉字信息量不足，原则上不质检。
    例外：单字且为常见朝代单字 → 不跳过（交层一判断）。
    """
    n = _cjk_char_count(ocr_stripped)
    if n >= 3:
        return False
    if n <= 0:
        return False
    if n == 1:
        return ocr_stripped not in DYNASTY_SINGLE_CHARS
    # n == 2：二字仍易多解，一律跳过（无题干）
    return True


def _apply_short_ocr_only_pipeline_na(
    row: dict,
    provider: str,
    model: str,
    *,
    classical_prefilter: bool,
    n_cjk: int,
) -> None:
    """纯 OCR 模式：过短无题干，不调层一、不调层二。"""
    if classical_prefilter:
        detail = (
            '有效汉字仅一字且无题干：不调用层一与主质检'
            if n_cjk <= 1
            else '有效汉字仅二字且无题干：不调用层一与主质检'
        )
        _apply_prefilter_result_to_row(row, 'na', detail, '')
    msg = (
        '无题干且 OCR 过短（单字），无法可靠质检，未进入主质检（NA）'
        if n_cjk <= 1
        else '无题干且 OCR 过短（二字），无法可靠质检，未进入主质检（NA）'
    )
    _apply_na_not_classical_row(row, provider, model, msg)


def _apply_prefilter_result_to_row(
    row: dict,
    verdict: str,
    why: str,
    entry_type: str = '',
) -> None:
    """verdict: proceed | reject | na → llm_prefilter_is_classical: true/false/na"""
    row['llm_prefilter_is_classical'] = {
        'proceed': 'true',
        'reject': 'false',
        'na': 'na',
    }.get(verdict, 'na')
    row['llm_prefilter_reason'] = why
    row['llm_prefilter_entry_type'] = entry_type or ''


def _parse_prefilter_json(parsed: dict) -> tuple[str, str, str]:
    """
    解析层一 JSON。返回 (verdict, reason, entry_type)。
    verdict ∈ proceed（进入主质检）| reject（非古典）| na（层一无法判断/信息量不足）。
    entry_type：proceed 时为 literary | proper_name | mixed（仅作主质检模板分流）。
    """
    reason = str(parsed.get('reason', '') or '').strip()
    raw = parsed.get('verdict') or parsed.get('layer1_verdict')
    if raw is not None:
        vr = str(raw).strip().lower()
        if vr in ('na', 'uncertain', 'cannot_judge', 'unknown'):
            return ('na', reason, '')
        if vr in ('reject', 'not_classical', 'no'):
            return ('reject', reason, '')
        if vr in ('proceed', 'pass', 'ok', 'yes', 'accept'):
            et = str(parsed.get('entry_type') or parsed.get('kind') or 'literary').strip().lower()
            if et not in ('literary', 'proper_name', 'mixed'):
                et = 'literary'
            return ('proceed', reason, et)
    if parsed.get('cannot_judge') in (True, 'true', 1, '1'):
        return ('na', reason, '')
    # 兼容旧版：仅 is_classical
    v = parsed.get('is_classical')
    if isinstance(v, str):
        is_c = v.strip().lower() in ('true', '1', 'yes', '是')
    else:
        is_c = bool(v)
    if is_c:
        return ('proceed', reason, 'literary')
    return ('reject', reason, '')


def _group_ocr_for_prefilter(grp: list[dict]) -> str:
    parts: list[str] = []
    for r in sorted(grp, key=blank_sort_key):
        o = (r.get('ocr_standard_answer') or '').strip()
        if o:
            parts.append(o)
    return ' '.join(parts)


def _call_classical_prefilter(
    provider: str,
    api_key: str,
    model: str,
    ocr_text: str,
    *,
    openai_base_url: str,
    max_retry: int,
    stem_block: str | None = None,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> tuple[str, str, str]:
    """返回 (verdict, reason, entry_type)。stem_block 非空时层一结合题干判断（有题干模式）。"""
    if stem_block:
        prompt = LLM_CLASSICAL_PREFILTER_PROMPT_WITH_STEM.format(
            stem_block=stem_block,
            ocr_text=ocr_text,
        )
    else:
        prompt = LLM_CLASSICAL_PREFILTER_PROMPT.format(ocr_text=ocr_text)
    n_att = max(1, max_retry)
    last_err: Exception | None = None
    for attempt in range(n_att):
        try:
            set_call_meta({
                **get_call_meta(),
                'stage': 'prefilter',
                'ocr_preview': ocr_text[:80],
                'reasoning_effort': reasoning_effort,
            })
            body = _call_llm(
                provider, api_key, model, prompt,
                openai_base_url=openai_base_url, max_out_tokens=256,
                stage='prefilter', attempt=attempt,
                reasoning_effort=reasoning_effort,
                extra_request_fields=extra_request_fields,
            )
            text = extract_text_from_llm_response(provider, body)
            parsed = parse_llm_json_text(text)
            return _parse_prefilter_json(parsed)
        except Exception as e:
            last_err = e
            if attempt < n_att - 1:
                time.sleep(2 ** attempt)
            else:
                raise last_err


def _call_llm(
    provider: str,
    api_key: str,
    model: str,
    prompt: str,
    *,
    openai_base_url: str,
    max_out_tokens: int,
    stage: str = 'llm',
    attempt: int = 0,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> dict:
    writer = get_usage_log_writer()
    meta = get_call_meta()
    stage_name = meta.get('stage') or stage
    t0 = time.perf_counter()
    body: dict | None = None
    err: str | None = None
    try:
        if provider == 'gpt':
            body = call_openai_chat(
                api_key, prompt, model,
                base_url=openai_base_url,
                max_tokens=max_out_tokens,
                reasoning_effort=reasoning_effort,
                extra_request_fields=extra_request_fields,
            )
        else:
            body = call_gemini(
                api_key, prompt, model, max_output_tokens=max_out_tokens,
            )
        return body
    except Exception as e:
        err = str(e)
        raise
    finally:
        if writer is not None:
            latency_ms = (time.perf_counter() - t0) * 1000.0
            writer.log_call(
                stage=stage_name,
                provider=provider,
                model_requested=model,
                body=body,
                latency_ms=latency_ms,
                prompt=prompt,
                attempt=attempt,
                error=err,
                extra={
                    'max_out_tokens': max_out_tokens,
                    'reasoning_effort': reasoning_effort,
                    'openai_base_url': openai_base_url,
                },
            )


def _process_one_row_with_llm(
    row: dict,
    provider: str,
    api_key: str,
    model: str,
    *,
    openai_base_url: str,
    max_retry: int,
    line_tag: str,
    ocr_only: bool = False,
    classical_prefilter: bool = False,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> None:
    ocr_text = row.get('ocr_standard_answer', '')
    if not ocr_text:
        _apply_empty_row(row, provider, model)
        return
    ocr_stripped = ocr_text.strip()
    n_cjk = _cjk_char_count(ocr_stripped)
    if ocr_only and _ocr_only_should_skip_short_text(ocr_stripped):
        _apply_short_ocr_only_pipeline_na(
            row, provider, model,
            classical_prefilter=classical_prefilter,
            n_cjk=n_cjk,
        )
        oc = ocr_text[:40] + ('...' if len(ocr_text) > 40 else '')
        _print_msg(f'  {line_tag} {oc} NA [纯OCR·过短·不质检]')
        return
    stem_block_main = ''
    if not ocr_only:
        stem_block_main = build_stem_block(
            row, row.get('sub_topic_stem', '') or '',
        )
    stem_pf = stem_block_main.strip() and stem_block_main or None
    if classical_prefilter:
        try:
            set_call_meta({
                **get_call_meta(),
                'line_tag': line_tag,
                'row_index': row.get('global_blank_seq'),
                'trace_id': row.get('trace_id'),
                'ocr_preview': ocr_stripped[:80],
                'reasoning_effort': reasoning_effort,
            })
            verdict, why, entry_type = _call_classical_prefilter(
                provider, api_key, model, ocr_stripped,
                openai_base_url=openai_base_url, max_retry=max_retry,
                stem_block=stem_pf,
                reasoning_effort=reasoning_effort,
                extra_request_fields=extra_request_fields,
            )
            w = why or ''
            _apply_prefilter_result_to_row(row, verdict, w, entry_type)
            if verdict == 'na':
                _apply_na_not_classical_row(
                    row, provider, model,
                    w or '层一：无法判断，未进入主质检（NA）',
                )
                oc = ocr_text[:40] + ('...' if len(ocr_text) > 40 else '')
                _print_msg(f'  {line_tag} {oc} NA [层一·无法判断] {w}')
                return
            if verdict == 'reject':
                r = w or '非古典书面语，跳过主质检'
                _apply_na_not_classical_row(row, provider, model, r)
                oc = ocr_text[:40] + ('...' if len(ocr_text) > 40 else '')
                _print_msg(f'  {line_tag} {oc} NA [非古典] {r}')
                return
        except Exception as e:
            _print_msg(f'  {line_tag} prefilter FAILED: {e}')
            _apply_error_row(row, provider, model, f'classical_prefilter: {e}')
            return
    entry_type = (row.get('llm_prefilter_entry_type') or '').strip()
    if ocr_only:
        if entry_type == 'proper_name':
            prompt = LLM_PROMPT_TEMPLATE_OCR_ONLY_PROPER_NAME.format(ocr_text=ocr_text)
        else:
            prompt = LLM_PROMPT_TEMPLATE_OCR_ONLY.format(ocr_text=ocr_text)
    else:
        prompt = LLM_PROMPT_TEMPLATE.format(
            stem_block=stem_block_main, ocr_text=ocr_text,
        )
    for attempt in range(max_retry):
        try:
            set_call_meta({
                **get_call_meta(),
                'line_tag': line_tag,
                'stage': 'main',
                'row_index': row.get('global_blank_seq'),
                'trace_id': row.get('trace_id'),
                'ocr_preview': ocr_stripped[:80],
                'reasoning_effort': reasoning_effort,
            })
            body = _call_llm(
                provider, api_key, model, prompt,
                openai_base_url=openai_base_url, max_out_tokens=512,
                stage='main', attempt=attempt,
                reasoning_effort=reasoning_effort,
                extra_request_fields=extra_request_fields,
            )
            text = extract_text_from_llm_response(provider, body)
            llm_result = parse_llm_json_text(text)
            _apply_llm_result_to_row(row, provider, model, llm_result)
            flag = 'OK' if llm_result.get('correct') else 'X'
            oc = ocr_text[:40] + ('...' if len(ocr_text) > 40 else '')
            _print_msg(f'  {line_tag} {oc} {flag} {llm_result.get("reason", "")}')
            return
        except Exception as e:
            if attempt < max_retry - 1:
                wait = 2 ** attempt
                _print_msg(f'  {line_tag} retry {attempt + 1}... ({e})')
                time.sleep(wait)
            else:
                _print_msg(f'  {line_tag} FAILED: {e}')
                _apply_error_row(row, provider, model, str(e))


def _align_group_items(grp: list[dict], items: list[dict]) -> list[dict | None]:
    """按 blank_index_in_topic 对齐；对不上时若条数一致则按空位排序位置对齐。"""
    grp_s = sorted(grp, key=blank_sort_key)
    by_idx: dict[str, dict] = {}
    for it in items:
        k = str(it.get('blank_index_in_topic', '')).strip()
        if k:
            by_idx[k] = it
    out: list[dict | None] = []
    for r in grp_s:
        k = str(r.get('blank_index_in_topic', '')).strip()
        out.append(by_idx.get(k))
    if all(x is not None for x in out):
        return out
    if len(items) == len(grp_s):
        items_sorted = sorted(
            items,
            key=lambda it: blank_sort_key({'blank_index_in_topic': it.get('blank_index_in_topic')}),
        )
        return [items_sorted[i] for i in range(len(grp_s))]
    return out


def _process_one_subtopic_group(
    gi: int,
    total_groups: int,
    key: tuple[str, str, str],
    grp: list[dict],
    provider: str,
    api_key: str,
    model: str,
    *,
    openai_base_url: str,
    max_retry: int,
    ocr_only: bool = False,
    classical_prefilter: bool = False,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> None:
    """处理一组 (trace_id, topic_id, sub_topic_id)；grp 已按 blank_sort_key 排好序。"""
    trace_short = (key[0][:12] + '…') if len(key[0]) > 12 else key[0]
    _print_msg(
        f'  [组 {gi}/{total_groups}] trace={trace_short} topic_id={key[1]} '
        f'sub_topic_id={key[2]} 空数={len(grp)}'
    )

    if all(not (r.get('ocr_standard_answer') or '').strip() for r in grp):
        for r in grp:
            _apply_empty_row(r, provider, model)
        return

    if ocr_only:
        _nonempty_ocr = [
            ((r.get('ocr_standard_answer') or '').strip())
            for r in grp
            if (r.get('ocr_standard_answer') or '').strip()
        ]
        if _nonempty_ocr and all(
            _ocr_only_should_skip_short_text(t) for t in _nonempty_ocr
        ):
            for r in grp:
                o = (r.get('ocr_standard_answer') or '').strip()
                if not o:
                    _apply_empty_row(r, provider, model)
                else:
                    _apply_short_ocr_only_pipeline_na(
                        r, provider, model,
                        classical_prefilter=classical_prefilter,
                        n_cjk=_cjk_char_count(o),
                    )
            _print_msg(
                f'  [组 {gi}/{total_groups}] NA [纯OCR·过短·整组不质检]'
            )
            return

    if len(grp) == 1:
        _process_one_row_with_llm(
            grp[0], provider, api_key, model,
            openai_base_url=openai_base_url,
            max_retry=max_retry,
            line_tag=f'[组 {gi}/{total_groups}]',
            ocr_only=ocr_only,
            classical_prefilter=classical_prefilter,
            reasoning_effort=reasoning_effort,
            extra_request_fields=extra_request_fields,
        )
        return

    if classical_prefilter:
        ocr_concat = _group_ocr_for_prefilter(grp)
        if ocr_concat:
            try:
                stem_pf: str | None = None
                if not ocr_only:
                    first = grp[0]
                    sb = build_stem_block(
                        first, first.get('sub_topic_stem', '') or '',
                    )
                    stem_pf = sb.strip() and sb or None
                set_call_meta({
                    'line_tag': f'[组 {gi}/{total_groups}]',
                    'trace_id': key[0],
                    'ocr_preview': ocr_concat[:80],
                })
                verdict, why, entry_type = _call_classical_prefilter(
                    provider, api_key, model, ocr_concat,
                    openai_base_url=openai_base_url, max_retry=max_retry,
                    stem_block=stem_pf,
                    reasoning_effort=reasoning_effort,
                    extra_request_fields=extra_request_fields,
                )
                w = why or ''
                for rrow in grp:
                    _apply_prefilter_result_to_row(rrow, verdict, w, entry_type)
                if verdict == 'na':
                    for rrow in grp:
                        _apply_na_not_classical_row(
                            rrow, provider, model,
                            w or '层一：无法判断，未进入主质检（NA）',
                        )
                    _print_msg(
                        f'  [组 {gi}/{total_groups}] NA [层一·无法判断] {w}'
                    )
                    return
                if verdict == 'reject':
                    r = w or '非古典书面语，跳过主质检'
                    for rrow in grp:
                        _apply_na_not_classical_row(rrow, provider, model, r)
                    _print_msg(
                        f'  [组 {gi}/{total_groups}] NA [非古典] {r}'
                    )
                    return
            except Exception as e:
                _print_msg(f'  [组 {gi}/{total_groups}] prefilter FAILED: {e}')
                for rrow in grp:
                    _apply_error_row(rrow, provider, model, f'classical_prefilter: {e}')
                return

    blanks_block = build_blanks_block(grp)
    n = len(grp)
    entry_type_g = (grp[0].get('llm_prefilter_entry_type') or '').strip()
    if ocr_only:
        if entry_type_g == 'proper_name':
            prompt = LLM_PROMPT_TEMPLATE_GROUP_OCR_ONLY_PROPER_NAME.format(
                blanks_block=blanks_block,
                n=n,
            )
        else:
            prompt = LLM_PROMPT_TEMPLATE_GROUP_OCR_ONLY.format(
                blanks_block=blanks_block,
                n=n,
            )
    else:
        first = grp[0]
        stem_block = build_stem_block(first, first.get('sub_topic_stem', '') or '')
        prompt = LLM_PROMPT_TEMPLATE_GROUP.format(
            stem_block=stem_block,
            blanks_block=blanks_block,
            n=n,
        )
    max_out = max(768, min(8192, 256 * n + 400))

    for attempt in range(max_retry):
        try:
            set_call_meta({
                'line_tag': f'[组 {gi}/{total_groups}]',
                'stage': 'main_group',
                'trace_id': key[0],
                'group_blanks': n,
            })
            body = _call_llm(
                provider, api_key, model, prompt,
                openai_base_url=openai_base_url, max_out_tokens=max_out,
                stage='main_group', attempt=attempt,
                reasoning_effort=reasoning_effort,
                extra_request_fields=extra_request_fields,
            )
            text = extract_text_from_llm_response(provider, body)
            parsed = parse_llm_json_any(text)
            items = normalize_group_response(parsed)
            if len(items) != n:
                _print_msg(
                    f'    警告: 模型返回 {len(items)} 条，本组空位 {n}，'
                    f'将按 blank_index 或顺序对齐',
                )

            aligned = _align_group_items(grp, items)
            grp_s = sorted(grp, key=blank_sort_key)
            while len(aligned) < len(grp_s):
                aligned.append(None)
            aligned = aligned[: len(grp_s)]
            for r, it in zip(grp_s, aligned):
                if it is None:
                    _apply_error_row(
                        r, provider, model,
                        '无法对齐 blank_index_in_topic',
                    )
                else:
                    _apply_llm_result_to_row(r, provider, model, it)
                    flag = 'OK' if it.get('correct') else 'X'
                    oc = (r.get('ocr_standard_answer') or '')[:36]
                    _print_msg(
                        f'    blank={r.get("blank_index_in_topic")} {oc}… {flag} {it.get("reason", "")}'
                    )

            break

        except Exception as e:
            if attempt < max_retry - 1:
                wait = 2 ** attempt
                _print_msg(f'    retry {attempt + 1}... ({e})')
                time.sleep(wait)
            else:
                _print_msg(f'    组 FAILED: {e}')
                for r in grp:
                    _apply_error_row(r, provider, model, str(e))


def verify_with_llm(
    rows: list[dict],
    provider: str,
    api_key: str,
    model: str,
    *,
    openai_base_url: str = 'https://api.openai.com/v1',
    batch_size: int = 5,
    max_retry: int = 3,
    group_by_subtopic: bool = True,
    max_workers: int = DEFAULT_MAX_WORKERS,
    ocr_only: bool = False,
    classical_prefilter: bool = False,
    usage_log_path: str | Path | None = None,
    usage_summary_path: str | Path | None = None,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> list[dict]:
    """
    group_by_subtopic=True：按 (trace_id, topic_id, sub_topic_id) 合并同一小题的多个空，
    一次请求内完成判断，避免割裂语境。False：逐行（旧行为）。

    ocr_only=True：不向模型提供题干；主质检按 ocr_standard_answer 与层一 entry_type 选用「诗文溯源」或「专名」模板。

    **纯 OCR（ocr_only=True）过短**：有效汉字 **≤2** 且无题干时，默认不调层一/主质检（llm_* 为 NA）；**单字**且为常见**朝代单字**（如唐宋元明清等白名单）时仍进层一。二字无题干一律不质检。

    ocr_only=False（有题干）：**不按字数短路**；层一使用 **LLM_CLASSICAL_PREFILTER_PROMPT_WITH_STEM**，结合大题/小题与 OCR 判断 proceed/reject/na。

    classical_prefilter=True：verdict=reject → 主质检 NA；verdict=na → 主质检 NA；verdict=proceed → 进入主质检。
    结果写入 llm_prefilter_is_classical、llm_prefilter_reason、llm_prefilter_entry_type。是否跑层一与 wrong_format 无关。

    max_workers：并发请求数上限（线程池）；实际并发为 min(max_workers, 组数或行数)。
    设为 1 则串行（并保留按 batch_size 的间隔休眠）。
    环境变量 LLM_MAX_WORKERS 可在各 run_verify 中通过 default_max_workers() 覆盖脚本默认值。
    安装 urllib3 可启用连接池（见 _http_json），降低 TLS 握手开销。

    usage_log_path：若非空，每次 API 调用追加写入 JSONL（含 usage_raw、费用估算）。
    reasoning_effort：Seed 2.0 思考档位 minimal/low/medium/high，传给 Chat Completions。
    """
    writer: UsageLogWriter | None = None
    if usage_log_path:
        jp = Path(usage_log_path)
        sp = Path(usage_summary_path) if usage_summary_path else jp.with_name(
            jp.stem + '_summary.json',
        )
        writer = UsageLogWriter(jsonl_path=jp, summary_path=sp)

    run_config = {
        'model': model,
        'provider': provider,
        'ocr_only': ocr_only,
        'classical_prefilter': classical_prefilter,
        'group_by_subtopic': group_by_subtopic,
        'reasoning_effort': reasoning_effort,
        'row_count': len(rows),
    }
    if writer:
        set_call_meta({'reasoning_effort': reasoning_effort, 'run_config': run_config})

    with usage_log_scope(writer):
        try:
            if not group_by_subtopic:
                out = _verify_with_llm_per_row(
                    rows, provider, api_key, model,
                    openai_base_url=openai_base_url,
                    batch_size=batch_size,
                    max_retry=max_retry,
                    max_workers=max_workers,
                    ocr_only=ocr_only,
                    classical_prefilter=classical_prefilter,
                    reasoning_effort=reasoning_effort,
                    extra_request_fields=extra_request_fields,
                )
            else:
                out = _verify_with_llm_grouped(
                    rows, provider, api_key, model,
                    openai_base_url=openai_base_url,
                    batch_size=batch_size,
                    max_retry=max_retry,
                    max_workers=max_workers,
                    ocr_only=ocr_only,
                    classical_prefilter=classical_prefilter,
                    reasoning_effort=reasoning_effort,
                    extra_request_fields=extra_request_fields,
                )
        finally:
            if writer:
                summary = writer.write_summary(run_config=run_config)
                _print_msg(
                    f'\n[usage 汇总] 调用 {summary["call_count"]} 次  '
                    f'tokens={summary["totals"]["total_tokens"]}  '
                    f'reasoning={summary["totals"]["reasoning_tokens"]}  '
                    f'cost_cny={summary["totals"]["cost_total_cny"]:.6f}\n'
                    f'  日志: {writer.jsonl_path}\n'
                    f'  汇总: {writer.summary_path}',
                )
        return out


def _verify_with_llm_per_row(
    rows: list[dict],
    provider: str,
    api_key: str,
    model: str,
    *,
    openai_base_url: str,
    batch_size: int,
    max_retry: int,
    max_workers: int,
    ocr_only: bool = False,
    classical_prefilter: bool = False,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> list[dict]:
    total = len(rows)
    eff = _effective_workers(max_workers, total)
    mode = f'并发 effective_workers={eff}' if eff > 1 else '串行'
    ocr_tag = ' [无题干·仅OCR]' if ocr_only else ''
    pre_tag = ' [古典前置]' if classical_prefilter else ''
    _print_msg(
        f'开始质检 [{provider}] 模型={model}{ocr_tag}{pre_tag}，逐行模式（{mode}），共 {total} 条...'
    )

    def _one(pair: tuple[int, dict]) -> None:
        i, row = pair
        set_call_meta({
            'line_tag': f'[{i + 1}/{total}]',
            'row_index': row.get('global_blank_seq'),
            'trace_id': row.get('trace_id'),
            'reasoning_effort': reasoning_effort,
        })
        _process_one_row_with_llm(
            row, provider, api_key, model,
            openai_base_url=openai_base_url,
            max_retry=max_retry,
            line_tag=f'[{i + 1}/{total}]',
            ocr_only=ocr_only,
            classical_prefilter=classical_prefilter,
            reasoning_effort=reasoning_effort,
            extra_request_fields=extra_request_fields,
        )

    if eff <= 1:
        for i, row in enumerate(rows):
            _one((i, row))
            if (i + 1) % batch_size == 0:
                time.sleep(1)
    else:
        with ThreadPoolExecutor(max_workers=eff) as ex:
            list(ex.map(_one, enumerate(rows)))

    return rows


def _verify_with_llm_grouped(
    rows: list[dict],
    provider: str,
    api_key: str,
    model: str,
    *,
    openai_base_url: str,
    batch_size: int,
    max_retry: int,
    max_workers: int,
    ocr_only: bool = False,
    classical_prefilter: bool = False,
    reasoning_effort: str | None = None,
    extra_request_fields: dict | None = None,
) -> list[dict]:
    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for row in rows:
        groups[subtopic_group_key(row)].append(row)

    keys_sorted = sorted(groups.keys(), key=lambda k: (k[0], k[1], k[2]))
    total_groups = len(keys_sorted)
    total_rows = len(rows)

    eff = _effective_workers(max_workers, total_groups)
    mode = f'并发 effective_workers={eff}' if eff > 1 else '串行'
    ocr_tag = ' [无题干·仅OCR]' if ocr_only else ''
    pre_tag = ' [古典前置]' if classical_prefilter else ''
    _print_msg(
        f'开始质检 [{provider}] 模型={model}{ocr_tag}{pre_tag}，按小题合并模式（{mode}）：'
        f'{total_rows} 行 → {total_groups} 组 (trace_id+topic_id+sub_topic_id)...'
    )

    work: list[tuple[int, tuple[str, str, str], list[dict]]] = []
    for gi, key in enumerate(keys_sorted, start=1):
        grp = groups[key]
        grp.sort(key=blank_sort_key)
        work.append((gi, key, grp))

    def _run(item: tuple[int, tuple[str, str, str], list[dict]]) -> None:
        gi, key, grp = item
        set_call_meta({
            'line_tag': f'[组 {gi}/{total_groups}]',
            'trace_id': key[0],
            'reasoning_effort': reasoning_effort,
        })
        _process_one_subtopic_group(
            gi, total_groups, key, grp, provider, api_key, model,
            openai_base_url=openai_base_url,
            max_retry=max_retry,
            ocr_only=ocr_only,
            classical_prefilter=classical_prefilter,
            reasoning_effort=reasoning_effort,
            extra_request_fields=extra_request_fields,
        )

    if eff <= 1:
        for gi, key, grp in work:
            _run((gi, key, grp))
            if gi % batch_size == 0:
                time.sleep(1)
    else:
        with ThreadPoolExecutor(max_workers=eff) as ex:
            list(ex.map(_run, work))

    return rows
