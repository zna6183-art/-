#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pdf_layout.py — 文献 PDF 版面重建（确定性步骤）

用途：把 pdf-text-tool 等提取的文本块，按原版面重建为可复核的阅读顺序与结构：
  * 分栏检测与栏内排序（双栏/多栏，不串栏、不错行）
  * 页眉/页脚识别（与正文分离，不混入正文）
  * 标题/章节层级识别（多级编号 + 关键词 + 字号启发）
  * 段落合并（相邻段落不拼成一句）
  * 跨页续接标记（不断章取义）
  * 每个块保留页码 + bbox，作为溯源依据

输入 blocks.json（约定：左上原点、y 向下递增、单位 pt）：
{
  "unit": "pt",
  "pages": [
    {"page": 1, "width": 612, "height": 792,
     "blocks": [
        {"text": "...", "bbox": [x0, y0, x1, y1],   # y0 < y1
         "font": "Times-Roman", "size": 10.0,
         "bold": false, "italic": false,
         "kind": ""}    # 可空；脚本只在为空时推断
     ]}
  ]
}
kind 可选值：title, heading, text, caption, footnote, reference, header, footer,
             table, formula, figure, equation
（缺省为空，脚本推断；若已给定，脚本尊重给定值，仅补页码/栏位/顺序。）

输出 layout.json：
{
  "unit": "pt",
  "meta": {"total_pages": N, "median_font_size": ..,
           "header_texts": [...], "footer_texts": [...]},
  "sections": [{"id":"s1","title":"...","level":1,"start_page":1,"bbox":[...]}],
  "pages": [
    {"page": 1,
     "columns": [{"index":0,"x0":..,"x1":..,"block_count":..}],
     "header": [...], "footer": [...],
     "reading_order": [{"id":"p1-b3","text":"...","bbox":[...],"column":0,"rank":1,"kind":"text"}],
     "notes": ["..."]}
  ],
  "warnings": [...]
}

用法：
  python3 pdf_layout.py --in blocks.json --out layout.json [--pretty]
"""
import argparse
import json
import re
import sys
from collections import defaultdict

# ----------------------------------------------------------------------------
# 常量与工具
# ----------------------------------------------------------------------------
TERMINAL_PUNCT = '.!?。！？；;:：'

KEYWORD_HEADINGS = [
    'abstract', 'introduction', 'background', 'methods', 'method',
    'materials', 'results', 'result', 'discussion', 'conclusion',
    'acknowledgements', 'acknowledgments', 'acknowledgement',
    'references', 'appendix', 'supplementary', 'keywords',
    'data availability', 'competing interests', 'author contributions',
    'table of contents',
    '摘要', '关键词', '引言', '绪论', '背景', '方法', '材料', '结果',
    '讨论', '结论', '致谢', '参考文献', '附录', '目录', '前言',
]

NUMBERED_HEADING_RES = [
    # 英文数字编号：1 / 1. / 1.1 / 1.2.3
    re.compile(r'^\s*\d+(\.\d+)*[\.、]?\s+\S'),
    # 罗马数字编号：I. / II.
    re.compile(r'^\s*[IVXLC]+\.\s+\S'),
    # 附录字母编号：Appendix A / A.1
    re.compile(r'^\s*Appendix\s+[A-Z]', re.I),
    # 中文数字编号：一、 / 二、
    re.compile(r'^\s*[一二三四五六七八九十]+、'),
    # 中文数字编号：1.1 / 2.2（带顿号或点）
    re.compile(r'^\s*\d+(\.\d+)*、'),
    # 第X章 / 第X节 / 第一部分
    re.compile(r'^\s*第\s*[一二三四五六七八九十0-9]+\s*[章节部分]'),
]


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def clean_text(t):
    if t is None:
        return ''
    return re.sub(r'\s+', ' ', t).strip()


def norm_bbox(b):
    x0, y0, x1, y1 = (float(v) for v in b)
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    return [x0, y0, x1, y1]


def bbox_w(bb):
    return bb[2] - bb[0]


def bbox_h(bb):
    return bb[3] - bb[1]


def bbox_cx(bb):
    return (bb[0] + bb[2]) / 2.0


def bbox_cy(bb):
    return (bb[1] + bb[3]) / 2.0


def is_page_number(text):
    t = clean_text(text)
    return bool(re.fullmatch(r'(?:page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?', t, re.I)) \
        or bool(re.fullmatch(r'\d{1,4}', t))


def zone_of(bb, page_h):
    """返回 header/footer/None（body）。页眉页脚用较紧的边界，避免吞掉续页正文。"""
    top = max(28.0, 0.055 * page_h)
    bottom = max(28.0, 0.06 * page_h)
    if bb[1] <= top:
        return 'header'
    if bb[3] >= page_h - bottom:
        return 'footer'
    return None


def body_band(page_h):
    return 0.13 * page_h, 0.86 * page_h


# ----------------------------------------------------------------------------
# 分栏检测（只用正文带内的窄块）
# ----------------------------------------------------------------------------
def cluster_values(vals, tol):
    if not vals:
        return []
    vals = sorted(float(v) for v in vals)
    clusters = [[vals[0]]]
    for v in vals[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [c for c in clusters if c]


def detect_columns(blocks, page_w, page_h):
    top, bottom = body_band(page_h)
    narrow = [b for b in blocks
              if top <= bbox_cy(b['bbox']) <= bottom
              and bbox_w(b['bbox']) <= 0.62 * page_w]
    if not narrow:
        return []
    tol = max(12.0, 0.02 * page_w)
    x0s = [b['bbox'][0] for b in narrow]
    clusters = cluster_values(x0s, tol)
    cols = []
    for c in clusters:
        mean_x0 = sum(c) / len(c)
        members = [b for b in narrow if abs(b['bbox'][0] - mean_x0) <= tol]
        if not members:
            continue
        # 过滤单块噪声：垂直跨度太小的孤立簇不算栏
        ys = [bb['bbox'][1] for bb in members]
        vspan = max(ys) - min(ys)
        if len(members) < 2 and vspan < 0.25 * page_h:
            continue
        cols.append({
            'x0': min(b['bbox'][0] for b in members),
            'x1': max(b['bbox'][2] for b in members),
            'block_count': len(members),
        })
    cols.sort(key=lambda c: c['x0'])
    for i, c in enumerate(cols):
        c['index'] = i
    return cols


def assign_column(bb, cols, tol):
    if not cols:
        return None
    cx = bbox_cx(bb)
    best, best_d = None, 1e18
    for c in cols:
        c_cx = (c['x0'] + c['x1']) / 2.0
        d = abs(cx - c_cx)
        if d < best_d:
            best_d, best = d, c['index']
    return best


# ----------------------------------------------------------------------------
# 页眉/页脚识别（跨页重复 + 页码）
# ----------------------------------------------------------------------------
def detect_header_footer(pages):
    freq = defaultdict(lambda: {'header': 0, 'footer': 0, 'pages': set()})
    for pg in pages:
        ph = pg.get('height', 0) or 0
        for b in pg['blocks']:
            z = zone_of(b['bbox'], ph)
            if not z:
                continue
            key = clean_text(b['text']).lower()
            if key:
                freq[key][z] += 1
                freq[key]['pages'].add(pg['page'])
    n = len(pages)
    hset, fset = set(), set()
    for key, d in freq.items():
        if d['header'] >= max(2, int(n * 0.5)):
            hset.add(key)
        if d['footer'] >= max(2, int(n * 0.5)):
            fset.add(key)
        if is_page_number(key) and (d['header'] + d['footer']) >= max(2, int(n * 0.5)):
            hset.add(key)
            fset.add(key)
    return hset, fset


def classify_header_footer(b, page_h, hset, fset):
    kind = b.get('kind', '')
    if kind == 'header':
        return 'header'
    if kind == 'footer':
        return 'footer'
    z = zone_of(b['bbox'], page_h)
    if not z:
        return None
    key = clean_text(b['text']).lower()
    if key in hset or key in fset:
        return z
    if is_page_number(key):
        return z
    return None   # 顶部/底部的普通正文（续页首行等）不算页眉页脚


# ----------------------------------------------------------------------------
# 标题识别
# ----------------------------------------------------------------------------
def is_heading(b, page_w, median_size):
    text = clean_text(b['text'])
    if not text:
        return False
    kind = b.get('kind', '')
    if kind == 'heading':
        return True
    if kind and kind not in ('', 'text'):
        return False
    nwords = len(text.split())
    # 1) 编号标题
    for r in NUMBERED_HEADING_RES:
        if r.match(text) and nwords <= 15:
            return True
    # 2) 无编号关键词标题：整行基本就是关键词（短、无句末标点）
    low = text.lower()
    if nwords <= 5 and text[-1] not in TERMINAL_PUNCT:
        for kw in KEYWORD_HEADINGS:
            if low == kw or low.startswith(kw + ':') or low.startswith(kw + '：'):
                return True
    # 3) 字号启发：明显大于正文且短
    size = _num(b.get('size'))
    if size and median_size and size >= median_size + 1.5 \
            and nwords <= 12 and text[-1] not in TERMINAL_PUNCT:
        return True
    return False


def heading_level(text):
    text = clean_text(text)
    m = re.match(r'^\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?[\.、]?\s', text)
    if m:
        groups = [g for g in m.groups() if g is not None]
        return min(len(groups), 4) if groups else 1
    if re.match(r'^\s*[IVXLC]+\.\s', text) or re.match(r'^\s*第\s*[一二三四五六七八九十0-9]+\s*章', text):
        return 1
    if re.match(r'^\s*[一二三四五六七八九十]+、', text):
        return 1
    low = text.lower()
    if any(low.startswith(s) for s in ('abstract', 'references', 'appendix',
                                       'introduction', 'conclusion',
                                       '摘要', '参考文献', '附录', '引言', '结论')):
        return 1
    return 2


# ----------------------------------------------------------------------------
# 单页阅读顺序
# ----------------------------------------------------------------------------
def order_page(pg, cols, hset, fset):
    ph = pg.get('height', 0) or 0
    pw = pg.get('width', 0) or 0
    header_blocks, footer_blocks, body = [], [], []
    for b in pg['blocks']:
        z = classify_header_footer(b, ph, hset, fset)
        if z == 'header':
            header_blocks.append(b)
        elif z == 'footer':
            footer_blocks.append(b)
        else:
            body.append(b)

    top, bottom = body_band(ph)
    top_blocks, bottom_blocks, middle = [], [], []
    for b in body:
        cy = bbox_cy(b['bbox'])
        if cy < top:
            top_blocks.append(b)
        elif cy > bottom:
            bottom_blocks.append(b)
        else:
            middle.append(b)

    top_blocks.sort(key=lambda b: bbox_cy(b['bbox']))
    bottom_blocks.sort(key=lambda b: bbox_cy(b['bbox']))

    upper_fw, mid_fw, lower_fw, narrow = [], [], [], []
    tol = max(12.0, 0.02 * pw)
    for b in middle:
        if bbox_w(b['bbox']) > 0.62 * pw:
            cy = bbox_cy(b['bbox'])
            if cy < 0.35 * ph:
                upper_fw.append(b)
            elif cy > 0.65 * ph:
                lower_fw.append(b)
            else:
                mid_fw.append(b)
        else:
            col = assign_column(b['bbox'], cols, tol)
            b['_col'] = col
            narrow.append(b)

    # 栏内按 y 排序；无栏位的窄块（孤块）按 y 放到最后
    col_narrow = [b for b in narrow if b.get('_col') is not None]
    orphan = [b for b in narrow if b.get('_col') is None]
    col_narrow.sort(key=lambda b: (b['_col'], bbox_cy(b['bbox'])))
    orphan.sort(key=lambda b: bbox_cy(b['bbox']))

    # 分栏集合：第 0 栏在前，其余栏依次
    by_col = defaultdict(list)
    for b in col_narrow:
        by_col[b['_col']].append(b)
    ordered = []
    ordered.extend(top_blocks)
    ordered.extend(upper_fw)
    for ci in sorted(by_col):
        if ci == 0:
            ordered.extend(by_col[ci])
    ordered.extend(mid_fw)
    for ci in sorted(by_col):
        if ci != 0:
            ordered.extend(by_col[ci])
    ordered.extend(orphan)
    ordered.extend(lower_fw)
    ordered.extend(bottom_blocks)

    seen = set()
    reading_order = []
    for b in ordered:
        key = (pg['page'], tuple(b['bbox']), clean_text(b['text']))
        if key in seen:
            continue
        seen.add(key)
        reading_order.append(b)

    notes = []
    if mid_fw:
        notes.append('mid-page full-width blocks placed between column groups; verify against render')
    return reading_order, header_blocks, footer_blocks, notes


# ----------------------------------------------------------------------------
# 段落合并（按栏，行距感知）
# ----------------------------------------------------------------------------
def merge_paragraphs(ordered):
    # 计算每栏文本行高（用于同段判定）
    col_heights = defaultdict(list)
    for b in ordered:
        if b.get('kind', '') in ('', 'text') or clean_text(b['text']):
            col = b.get('_col')
            if col is not None:
                col_heights[col].append(bbox_h(b['bbox']))
    col_line = {c: (sum(hs) / len(hs)) for c, hs in col_heights.items() if hs}

    paras = []
    cur = None
    for b in ordered:
        kind = b.get('kind', '')
        if kind in ('heading', 'title', 'caption', 'footnote', 'reference',
                    'table', 'formula', 'equation', 'figure', 'header', 'footer'):
            if cur is not None:
                paras.append(cur)
                cur = None
            paras.append(b)
            continue
        if cur is None:
            cur = dict(b)
            cur['_lines'] = [clean_text(b['text'])]
            continue
        same_col = (cur.get('_col') == b.get('_col'))
        gap = b['bbox'][1] - cur['bbox'][3]
        line_h = col_line.get(b.get('_col'), max(bbox_h(cur['bbox']), bbox_h(b['bbox']), 1.0))
        size_same = abs(_num(cur.get('size')) - _num(b.get('size'))) < 0.6
        indent_change = abs(cur['bbox'][0] - b['bbox'][0]) > 4.0
        if same_col and not indent_change and gap <= 1.8 * line_h and size_same:
            cur['_lines'].append(clean_text(b['text']))
            cur['bbox'] = [min(cur['bbox'][0], b['bbox'][0]),
                           min(cur['bbox'][1], b['bbox'][1]),
                           max(cur['bbox'][2], b['bbox'][2]),
                           max(cur['bbox'][3], b['bbox'][3])]
            cur['text'] = ' '.join(cur['_lines'])
        else:
            paras.append(cur)
            cur = dict(b)
            cur['_lines'] = [clean_text(b['text'])]
    if cur is not None:
        paras.append(cur)
    for p in paras:
        p.pop('_lines', None)
    return paras


# ----------------------------------------------------------------------------
# 跨页续接检测
# ----------------------------------------------------------------------------
def ends_mid_sentence(text):
    t = clean_text(text)
    if not t:
        return False
    return t[-1] not in TERMINAL_PUNCT and not re.search(r'\d$', t)


def detect_continuations(pages):
    cont = {}
    for i in range(len(pages) - 1):
        cur, nxt = pages[i], pages[i + 1]
        cur_ro = cur.get('reading_order') or []
        nxt_ro = nxt.get('reading_order') or []
        if not cur_ro or not nxt_ro:
            continue
        last = cur_ro[-1]
        first = nxt_ro[0]
        if ends_mid_sentence(last['text']) and clean_text(first['text']) \
                and clean_text(first['text'])[0].islower():
            key = (cur['page'], tuple(last['bbox']), clean_text(last['text']))
            cont[key] = {'continues_on_page': nxt['page'],
                         'next_block': (nxt['page'], tuple(first['bbox']))}
    return cont


# ----------------------------------------------------------------------------
# 章节树
# ----------------------------------------------------------------------------
def build_sections(pages, median_size):
    sections = []
    sid = 0
    for pg in pages:
        for b in pg.get('reading_order') or []:
            if is_heading(b, pg.get('width', 0) or 0, median_size):
                sid += 1
                sections.append({
                    'id': 's%d' % sid,
                    'title': clean_text(b['text']),
                    'level': heading_level(b['text']),
                    'start_page': pg['page'],
                    'bbox': b['bbox'],
                })
    return sections


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def run(in_path, out_path, pretty):
    with open(in_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    pages = data.get('pages', [])
    if not pages:
        raise ValueError('blocks.json 缺 pages 数组')

    global_w = data.get('page_width') or data.get('width')
    global_h = data.get('page_height') or data.get('height')

    sizes = [b.get('size') for pg in pages for b in pg['blocks'] if b.get('size')]
    median_size = None
    if sizes:
        ss = sorted(float(s) for s in sizes if s)
        if ss:
            median_size = ss[len(ss) // 2]

    # 归一化
    for pi, pg in enumerate(pages):
        page = pg.get('page', pi + 1)
        pw = pg.get('width') or global_w or 612
        ph = pg.get('height') or global_h or 792
        blocks = pg.get('blocks', [])
        for i, b in enumerate(blocks):
            b = dict(b)
            b['bbox'] = norm_bbox(b['bbox'])
            if 'id' not in b:
                b['id'] = 'p%d-b%d' % (page, i)
            blocks[i] = b
        pages[pi] = dict(pg, blocks=blocks, width=pw, height=ph, page=page)

    hset, fset = detect_header_footer(pages)

    out_pages = []
    for pg in pages:
        pw = pg['width']
        ph = pg['height']
        cols = detect_columns(pg['blocks'], pw, ph)
        reading_order, hdr, ftr, notes = order_page(pg, cols, hset, fset)
        reading_order = merge_paragraphs(reading_order)
        for rank, b in enumerate(reading_order, 1):
            b['rank'] = rank
            if not b.get('kind'):
                b['kind'] = 'heading' if is_heading(b, pw, median_size) else 'text'
        out_pages.append({
            'page': pg['page'],
            'width': pw,
            'height': ph,
            'columns': cols,
            'header': hdr,
            'footer': ftr,
            'reading_order': reading_order,
            'notes': notes,
        })

    continuations = detect_continuations(out_pages)
    for pg in out_pages:
        for b in pg['reading_order']:
            key = (pg['page'], tuple(b['bbox']), clean_text(b['text']))
            if key in continuations:
                b['continuation'] = continuations[key]

    sections = build_sections(out_pages, median_size)

    out = {
        'unit': data.get('unit', 'pt'),
        'meta': {
            'total_pages': len(out_pages),
            'page_size': [out_pages[0]['width'], out_pages[0]['height']] if out_pages else [global_w, global_h],
            'median_font_size': median_size,
            'header_texts': sorted(hset),
            'footer_texts': sorted(fset),
        },
        'sections': sections,
        'pages': out_pages,
        'warnings': [],
    }
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2 if pretty else None)
    print('wrote %s: %d pages, %d sections'
          % (out_path, len(out_pages), len(sections)))


def main():
    ap = argparse.ArgumentParser(description='文献 PDF 版面重建')
    ap.add_argument('--in', dest='in_path', required=True)
    ap.add_argument('--out', dest='out_path', required=True)
    ap.add_argument('--pretty', action='store_true')
    args = ap.parse_args()
    run(args.in_path, args.out_path, args.pretty)


if __name__ == '__main__':
    main()
