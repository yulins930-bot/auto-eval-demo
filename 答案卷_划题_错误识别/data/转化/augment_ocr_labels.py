#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从「OCR识别.xlsx」中：在 识别结果=1 的样本里随机抽 500 条，
将 ocr_standard_answer 做扰动：仅 **替换** 字符，且替换目标与原文 **尽量**
仅差在偏旁不同或 1～2 笔（经典形近 / 同声旁异偏旁），不做删字、不插标点。
原句写入 original_ocr，识别结果改为 0。
默认写出：项目根目录 data/v4.csv（UTF-8 BOM）。

若无 xlsx，则依次尝试 data/v3.csv、data/v2.csv，仅对「有 original_ocr 且为错误」行重算。

负样本「实质性」：去标点后核心串须变化（仍排除纯标点差异）。
若字表仍缺某字：依次尝试相邻字符互换、极小笔画池替换（见 _transpose_adjacent_han / _minimal_pool_substitute）。
"""
from __future__ import annotations

import random
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent.parent
INPUT_XLSX = HERE / 'OCR识别.xlsx'
INPUT_FALLBACKS = [
    PROJECT_ROOT / 'data' / 'v3.csv',
    PROJECT_ROOT / 'data' / 'v2.csv',
]
OUTPUT_CSV = PROJECT_ROOT / 'data' / 'v4.csv'
OUTPUT_LEGACY = HERE / 'OCR识别_合成标注.csv'
SHEET_INDEX = 0
RANDOM_SEED = 42
SAMPLE_N = 500

OCR_COL = 'ocr_standard_answer'
LABEL_COL_INDEX = 9

# 数字/字母 OCR 混淆（笔画级）
CONFUSABLE_BASE: dict[str, list[str]] = {
    '0': ['O', '○'],
    'O': ['0', '○'],
    '1': ['l', 'I'],
    'l': ['1', 'I'],
    '6': ['8'],
    '8': ['6'],
    '9': ['g'],
}

# 仅收录：① 经典 1～2 画之差 ② 同声旁异偏旁（形声，偏旁不同、形体仍相近）
# 不收录纯谐音、字形无关的组。
TIGHT_GROUPS: list[list[str]] = [
    ['己', '已', '巳', '巴'],
    ['土', '士', '工', '干'],
    ['王', '玉', '主', '壬'],
    ['日', '曰', '白', '目', '自', '百'],
    ['田', '由', '甲', '申'],
    ['天', '无', '大', '太', '夫', '夭'],
    ['木', '本', '未', '末', '米'],
    ['千', '干', '于', '十'],
    ['人', '入', '八'],
    ['儿', '几', '九'],
    ['刀', '力', '刁'],
    ['尸', '户'],
    ['石', '右', '古'],
    ['戊', '戌', '戍', '戎'],
    ['刺', '剌'],
    ['侯', '候'],
    ['寇', '冠'],
    ['茶', '荼'],
    ['辩', '辨', '辫', '瓣'],
    ['历', '厉', '励'],
    ['折', '拆'],
    ['徒', '徙', '陡'],
    ['宵', '霄'],
    ['度', '渡', '镀'],
    ['拦', '栏', '阑', '澜'],
    ['沧', '苍'],
    ['郎', '朗', '浪'],
    ['雁', '燕'],
    ['涯', '崖', '厓'],
    ['园', '圆'],
    ['青', '清', '情', '请', '轻', '晴', '睛', '静'],
    ['见', '现'],
    ['唯', '维', '惟', '帷'],
    ['壁', '璧', '避'],
    ['墓', '暮', '幕', '慕'],
    ['嬴', '赢', '羸'],
    ['须', '需'],
    ['买', '卖'],
    ['令', '今'],
    ['雀', '鹊'],
    ['的', '地', '得'],
    ['在', '再'],
    ['做', '作'],
    ['象', '像'],
    ['即', '既'],
    ['采', '釆'],
    ['盲', '肓'],
    ['炙', '灸'],
    ['崇', '祟'],
    ['市', '巿'],
    ['姬', '姫'],
    ['壶', '壺'],
    ['籍', '藉'],
    ['亳', '毫'],
    ['一', '壹', '乙'],
    ['二', '贰'],
    ['三', '叁'],
    ['十', '什', '拾'],
    ['碣', '揭', '竭'],
    ['竦', '耸', '悚'],
    ['峙', '持', '恃'],
    ['萧', '箫', '肃', '潇'],
    ['杨', '扬', '羊', '洋'],
    ['啼', '蹄', '提'],
    ['瑟', '涩', '塞'],
    ['洪', '烘', '哄', '鸿'],
    ['阑', '澜', '栏'],
    ['岛', '鸟'],
    ['洲', '州'],
    ['尽', '烬', '劲'],
    ['临', '监'],
    ['防', '访', '放', '房', '芳', '仿', '坊', '纺'],
    ['春', '椿'],
    ['问', '闻', '间'],
    ['东', '车', '冬'],
    ['进', '近'],
    ['长', '常'],
    ['花', '华'],
    ['月', '越'],
    ['鸟', '袅'],
    ['鱼', '渔'],
    ['云', '运'],
    ['钟', '终'],
    ['澹', '淡'],
    ['箫', '霄'],
    ['何', '河', '荷'],
    ['里', '理', '李'],
    ['流', '留', '刘'],
    ['到', '道', '倒'],
    ['之', '乏', '止'],
    ['山', '删', '衫'],
    ['夜', '液', '野'],
    ['雨', '宇', '语'],
    ['涨', '张', '掌'],
    ['秋', '丘', '邱'],
    ['池', '迟', '驰'],
    ['江', '姜', '浆'],
    ['湖', '胡', '蝴'],
    ['城', '诚', '成'],
    ['楼', '娄', '搂'],
    ['客', '课', '刻'],
    ['乡', '向', '香'],
    ['子', '字', '自'],
    ['父', '付', '负'],
    ['手', '首', '守'],
    ['目', '木', '牧'],
]

# 字表未覆盖时兜底：仅允许「单笔/双笔」级经典互变（与上表不冲突即可）
TINY_ONE_STROKE: dict[str, str] = {
    '日': '曰',
    '曰': '日',
    '土': '士',
    '士': '土',
    '王': '玉',
    '玉': '王',
    '己': '已',
    '已': '巳',
    '巳': '己',
    '千': '干',
    '干': '千',
    '人': '入',
    '入': '人',
    '大': '太',
    '太': '大',
    '木': '本',
    '本': '木',
    '未': '末',
    '末': '未',
    '白': '自',
    '自': '白',
    '刀': '力',
    '力': '刀',
    '问': '间',
    '间': '问',
    '夭': '天',
    '天': '大',
    '几': '儿',
    '儿': '几',
}


def _merge_stroke_groups(
    base: dict[str, list[str]], groups: list[list[str]]
) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: list(v) for k, v in base.items()}
    for g in groups:
        for ch in g:
            others = [x for x in g if x != ch]
            if not others:
                continue
            cur = out.setdefault(ch, [])
            for o in others:
                if o not in cur:
                    cur.append(o)
    return out


CONFUSABLE: dict[str, list[str]] = _merge_stroke_groups(CONFUSABLE_BASE, TIGHT_GROUPS)


def _substitute_options(ch: str) -> list[str]:
    if ch not in CONFUSABLE:
        return []
    return [x for x in CONFUSABLE[ch] if x != ch]


def _indices_replaceable(chars: list[str]) -> list[int]:
    return [
        i
        for i, c in enumerate(chars)
        if _substitute_options(c)
    ]


def _corrupt_text(s: str, rng: random.Random) -> str:
    """仅替换：优先 1 处；小概率 2 处（两处均须为表内形近替换）。"""
    if not isinstance(s, str) or not s.strip():
        return s
    chars = list(s)
    rep = _indices_replaceable(chars)
    if not rep:
        for i, ch in enumerate(chars):
            if ch in TINY_ONE_STROKE:
                chars[i] = TINY_ONE_STROKE[ch]
                return ''.join(chars)
        return s

    two = len(rep) >= 2 and rng.random() < 0.08
    n = 2 if two else 1
    pick = rng.sample(rep, n)
    for i in pick:
        opts = _substitute_options(chars[i])
        if not opts:
            continue
        chars[i] = rng.choice(opts)
    return ''.join(chars)


def _label_column(df: pd.DataFrame) -> str:
    for c in df.columns:
        cs = str(c)
        if '识别' in cs and ('0' in cs or '错误' in cs):
            return c
    if len(df.columns) > LABEL_COL_INDEX:
        c = df.columns[LABEL_COL_INDEX]
        s = df[c].dropna()
        if len(s) and set(pd.unique(s)).issubset({0, 1, 0.0, 1.0}):
            return c
    raise RuntimeError('无法定位「识别结果」列，请检查 Excel/CSV 表头')


def _core_text(s: str) -> str:
    return ''.join(
        c
        for c in s
        if ('\u4e00' <= c <= '\u9fff')
        or c.isdigit()
        or (c.isascii() and c.isalnum())
    )


def _force_substantive_corrupt(s: str, rng: random.Random) -> str:
    """强制至少一处表内形近替换；若无则尝试单笔/双笔兜底。"""
    chars = list(s)
    rep = _indices_replaceable(chars)
    if rep:
        i = rng.choice(rep)
        opts = _substitute_options(chars[i])
        if opts:
            chars[i] = rng.choice(opts)
            return ''.join(chars)
    for i, ch in enumerate(chars):
        if ch in TINY_ONE_STROKE:
            chars[i] = TINY_ONE_STROKE[ch]
            return ''.join(chars)
    for i, ch in enumerate(chars):
        if ch.isdigit():
            chars[i] = rng.choice(['0', 'O', '8', '6', '1'])
            return ''.join(chars)
    return s


def _transpose_adjacent_han(s: str, rng: random.Random) -> str:
    """相邻位置互换（含汉字与标点相邻），仅改变字序，作 OCR 串行误识兜底。"""
    chars = list(s)
    if len(chars) < 2:
        return s
    for _ in range(32):
        i = rng.randrange(len(chars) - 1)
        chars[i], chars[i + 1] = chars[i + 1], chars[i]
        if ''.join(chars) != s and _core_text(''.join(chars)) != _core_text(s):
            return ''.join(chars)
    return s


def _minimal_pool_substitute(s: str, rng: random.Random) -> str:
    """最后兜底：仅用笔画极少、互混度高的字替换首个汉字（尽量少用）。"""
    pool = list('土士日曰千干于十人入八己已巳大太天无木本未末白自目王玉')
    chars = list(s)
    for i, ch in enumerate(chars):
        if '\u4e00' <= ch <= '\u9fff':
            alts = [p for p in pool if p != ch]
            if alts:
                chars[i] = rng.choice(alts)
                return ''.join(chars)
    return s


def _apply_corruption_to_raw(raw: str, rng: random.Random) -> str:
    if not _core_text(raw):
        raise RuntimeError(f'无核心汉字/数字，无法造负样本: {raw!r}')
    new_s = raw
    for _ in range(48):
        new_s = _corrupt_text(raw, rng)
        if new_s == raw:
            continue
        if _core_text(new_s) == _core_text(raw):
            continue
        break
    else:
        new_s = _force_substantive_corrupt(raw, rng)
        if new_s == raw or _core_text(new_s) == _core_text(raw):
            new_s = _transpose_adjacent_han(raw, rng)
        if new_s == raw or _core_text(new_s) == _core_text(raw):
            new_s = _minimal_pool_substitute(raw, rng)
        if new_s == raw or _core_text(new_s) == _core_text(raw):
            raise RuntimeError(f'无法生成实质性扰动: {raw!r}')
    return new_s


def _regenerate_from_csv(df: pd.DataFrame, label_col: str) -> pd.DataFrame:
    orig_col = 'original_ocr'
    if orig_col not in df.columns:
        raise RuntimeError('缺少 original_ocr 列，无法从 CSV 刷新')

    for i in df.index:
        if df.at[i, label_col] != 0:
            continue
        raw = df.at[i, orig_col]
        if pd.isna(raw) or not str(raw).strip():
            continue
        raw = str(raw).strip()
        seq = df.at[i, 'global_blank_seq'] if 'global_blank_seq' in df.columns else i
        try:
            seq_i = int(seq)
        except (TypeError, ValueError):
            seq_i = int(i) if isinstance(i, int) else hash(str(i)) % (10**9)
        rng = random.Random(RANDOM_SEED + seq_i)
        df.at[i, OCR_COL] = _apply_corruption_to_raw(raw, rng)
    return df


def main() -> None:
    if INPUT_XLSX.is_file():
        df = pd.read_excel(INPUT_XLSX, sheet_name=SHEET_INDEX, engine='openpyxl')
        label_col = _label_column(df)

        if OCR_COL not in df.columns:
            raise SystemExit(f'缺少列 {OCR_COL}')

        m1 = df[label_col] == 1
        idx_one = df.index[m1].tolist()
        if len(idx_one) < SAMPLE_N:
            raise SystemExit(f'识别结果=1 仅 {len(idx_one)} 条，不足 {SAMPLE_N}')

        rng = random.Random(RANDOM_SEED)
        picked = sorted(rng.sample(idx_one, SAMPLE_N))

        original_col = 'original_ocr'
        df[original_col] = ''

        for i in picked:
            raw = df.at[i, OCR_COL]
            if pd.isna(raw):
                raw = ''
            else:
                raw = str(raw).strip()
            if not _core_text(raw):
                raise RuntimeError(
                    f'行 {i} 无核心汉字/数字，无法造「实质性错误」负样本: {raw!r}'
                )
            df.at[i, original_col] = raw
            seq = df.at[i, 'global_blank_seq'] if 'global_blank_seq' in df.columns else i
            try:
                seq_i = int(seq)
            except (TypeError, ValueError):
                seq_i = int(i) if isinstance(i, int) else hash(str(i)) % (10**9)
            row_rng = random.Random(RANDOM_SEED + seq_i)
            df.at[i, OCR_COL] = _apply_corruption_to_raw(raw, row_rng)
            df.at[i, label_col] = 0

        source = 'Excel'
    else:
        df = None
        src_path = None
        for p in INPUT_FALLBACKS:
            if p.is_file():
                df = pd.read_csv(p, encoding='utf-8-sig')
                src_path = p
                break
        if df is None:
            raise SystemExit(
                f'需要 {INPUT_XLSX} 或以下之一: ' + ', '.join(str(p) for p in INPUT_FALLBACKS)
            )
        label_col = _label_column(df)
        df = _regenerate_from_csv(df, label_col)
        source = f'{src_path.name} 重扰动'

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_CSV, index=False, encoding='utf-8-sig')
    print(f'已写入: {OUTPUT_CSV}  （来源: {source}）')

    try:
        df.to_csv(OUTPUT_LEGACY, index=False, encoding='utf-8-sig')
        print(f'已同步: {OUTPUT_LEGACY}')
    except OSError as e:
        print(f'（跳过同步 {OUTPUT_LEGACY}: {e}）')

    label_col = _label_column(df)
    print(f'识别结果列: {label_col!r}')
    print(f'当前识别结果分布:\n{df[label_col].value_counts()}')


if __name__ == '__main__':
    main()
