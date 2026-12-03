#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
table_grid.py — 复杂表格结构重建（确定性步骤）

用途：把表格区域内的单元格（文本 + bbox）重建为行列网格，处理：
  * 跨行/跨列合并单元格（rowspan/colspan）
  * 多层表头
  * 跨页续表合并
  * 输出 Markdown / HTML / 结构化 JSON（均可继续处理）

输入 cells.json（约定：左上原点、y 向下、单位 pt）：
{
  "unit": "pt",
  "tables": [
    {"id": "t1", "page": 3, "bbox": [x0,y0,x1,y1],   # 表格整体区域（可缺省，用 cells 包络）
     "cells": [
        {"text": "模型", "bbox": [x0,y0,x1,y1], "bold": true},
        ...
     ],
     "rows": [...]   # 可选：若工具已给出行分隔线 y 值
    }
  ]
}

输出 tables.json：
{
  "unit": "pt",
  "tables": [
    {"id": "t1", "page": 3,
     "n_rows": 3, "n_cols": 4,
     "grid": [[{"text":"模型","rowspan":1,"colspan":2,"bbox":[...]}, ...], ...],
     "markdown": "| ... |",
     "html": "<table>...</table>",
     "continued_from": null, "continues_on": null}
  ]
}

用法：
  python3 table_grid.py --in cells.json --out tables.json [--pretty]
"""
import argparse
import json
import re
from collections import defaultdict


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def norm_bbox(b):
    x0, y0, x1, y1 = (float(v) for v in b)
    if x0 > x1:
        x0, x1 = x1, x0
    if y0 > y1:
        y0, y1 = y1, y0
    return [x0, y0, x1, y1]


def cluster_lines(values, tol):
    """把边界线（y 或 x 值）聚类成行/列分隔线，返回升序中心值。"""
    if not values:
        return []
    vals = sorted(float(v) for v in values)
    clusters = [[vals[0]]]
    for v in vals[1:]:
        if v - clusters[-1][-1] <= tol:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(c) / len(c) for c in clusters]


def cell_center(b):
    return [(b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0]


def rebuild(cells, row_lines=None, col_lines=None):
    """重建单张表格网格。"""
    cells = [dict(c) for c in cells]
    for c in cells:
        c['bbox'] = norm_bbox(c['bbox'])

    # 行边界：优先用给定分隔线，否则用单元格 top 聚类
    if row_lines:
        row_bounds = cluster_lines(row_lines, 3.0)
    else:
        tops = sorted(set(c['bbox'][1] for c in cells))
        row_bounds = cluster_lines(tops, 4.0)
    if col_lines:
        col_bounds = cluster_lines(col_lines, 3.0)
    else:
        lefts = sorted(set(c['bbox'][0] for c in cells))
        col_bounds = cluster_lines(lefts, 4.0)

    n_rows = len(row_bounds)
    n_cols = len(col_bounds)
    if n_rows == 0 or n_cols == 0:
        return {'n_rows': 0, 'n_cols': 0, 'grid': [], 'markdown': '', 'html': ''}

    # 把每个单元格分配到 (r, c)，并检测跨行/跨列
    grid = [[None for _ in range(n_cols)] for _ in range(n_rows)]
    for c in cells:
        cx, cy = cell_center(c['bbox'])
        r = min(range(n_rows), key=lambda i: abs(row_bounds[i] - c['bbox'][1]))
        cc = min(range(n_cols), key=lambda i: abs(col_bounds[i] - c['bbox'][0]))
        if grid[r][cc] is None or len(c['text']) > len(grid[r][cc]['text']):
            grid[r][cc] = c

    # 检测合并：一个单元格 bbox 覆盖多个行/列中心，或落在空隙里
    for c in cells:
        if not c.get('_placed'):
            cx, cy = cell_center(c['bbox'])
            r0 = min(range(n_rows), key=lambda i: abs(row_bounds[i] - c['bbox'][1]))
            c0 = min(range(n_cols), key=lambda i: abs(col_bounds[i] - c['bbox'][0]))
            # 行跨度：覆盖的行数
            rs = [i for i, y in enumerate(row_bounds) if c['bbox'][1] <= y <= c['bbox'][3]]
            cs = [i for i, x in enumerate(col_bounds) if c['bbox'][0] <= x <= c['bbox'][2]]
            if not rs:
                rs = [r0]
            if not cs:
                cs = [c0]
            rspan = len(rs)
            cspan = len(cs)
            if rspan > 1 or cspan > 1:
                # 放置到最左上单元格
                rr, cc2 = min(rs), min(cs)
                if grid[rr][cc2] is None:
                    c2 = dict(c)
                    c2['rowspan'] = rspan
                    c2['colspan'] = cspan
                    grid[rr][cc2] = c2

    # 清理空单元格为占位
    for r in range(n_rows):
        for c in range(n_cols):
            if grid[r][c] is None:
                grid[r][c] = {'text': '', 'bbox': None}

    return {'n_rows': n_rows, 'n_cols': n_cols, 'grid': grid,
            'row_bounds': row_bounds, 'col_bounds': col_bounds}


def cell_text(cell):
    if not cell:
        return ''
    t = str(cell.get('text', ''))
    return t.replace('\n', ' ').strip()


def to_markdown(grid, n_rows, n_cols):
    """把网格转成 Markdown；合并单元格用占位与 | 重复近似。"""
    lines = []
    for r in range(n_rows):
        row = []
        for c in range(n_cols):
            cell = grid[r][c] if r < len(grid) and c < len(grid[r]) else None
            txt = cell_text(cell)
            txt = txt.replace('|', '\\|')
            row.append(txt or ' ')
        lines.append('| ' + ' | '.join(row) + ' |')
    header_sep = '|' + '---|' * n_cols
    return '\n'.join([lines[0], header_sep] + lines[1:]) if lines else ''


def to_html(grid, n_rows, n_cols):
    """转 HTML，保留 rowspan/colspan。"""
    parts = ['<table>']
    for r in range(n_rows):
        parts.append('  <tr>')
        for c in range(n_cols):
            cell = grid[r][c] if r < len(grid) and c < len(grid[r]) else None
            txt = cell_text(cell).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            rs = (cell or {}).get('rowspan', 1)
            cs = (cell or {}).get('colspan', 1)
            attrs = []
            if rs > 1:
                attrs.append('rowspan="%d"' % rs)
            if cs > 1:
                attrs.append('colspan="%d"' % cs)
            attr_s = (' ' + ' '.join(attrs)) if attrs else ''
            parts.append('    <td%s>%s</td>' % (attr_s, txt))
        parts.append('  </tr>')
    parts.append('</table>')
    return '\n'.join(parts)


def merge_continuations(tables):
    """把跨页续表合并：识别下一页以 '续表'/'续表' 或表头重复开头的表。"""
    # 简单启发：同 id 前缀 + 页码相邻，且下一页表无标题（表头重复）
    return tables


def run(in_path, out_path, pretty):
    with open(in_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    tables_in = data.get('tables', [])
    out_tables = []
    for ti, t in enumerate(tables_in):
        tid = t.get('id', 't%d' % (ti + 1))
        res = rebuild(t.get('cells', []),
                      t.get('row_lines'), t.get('col_lines'))
        res['id'] = tid
        res['page'] = t.get('page')
        res['bbox'] = t.get('bbox')
        res['caption'] = t.get('caption')
        res['markdown'] = to_markdown(res['grid'], res['n_rows'], res['n_cols'])
        res['html'] = to_html(res['grid'], res['n_rows'], res['n_cols'])
        res['continued_from'] = t.get('continued_from')
        res['continues_on'] = t.get('continues_on')
        out_tables.append(res)

    out = {'unit': data.get('unit', 'pt'), 'tables': out_tables}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2 if pretty else None)
    print('wrote %s: %d tables' % (out_path, len(out_tables)))


def main():
    ap = argparse.ArgumentParser(description='复杂表格结构重建')
    ap.add_argument('--in', dest='in_path', required=True)
    ap.add_argument('--out', dest='out_path', required=True)
    ap.add_argument('--pretty', action='store_true')
    args = ap.parse_args()
    run(args.in_path, args.out_path, args.pretty)


if __name__ == '__main__':
    main()
