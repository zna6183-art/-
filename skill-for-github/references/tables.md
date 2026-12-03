# 复杂表格解析（tables）

目标：把表格区域还原成**行列网格**，正确归属每个单元格，处理跨行/跨列、多层表头、跨页续表。输出 Markdown、HTML 或结构化 JSON，供后续比对与复用。

## 1. 先圈出表格区域

- 用渲染图 + 文本块坐标找表格：区域内文字块密集、有规则的水平/垂直对齐、常伴「Table N」或「表 N」题注。
- 若 `pdf-text-tool` 输出里带**线框/分隔线**坐标（ruling lines），优先用它们定行界与列界。
- 若只有文字块，用单元格 bbox 聚类定行列（`table_grid.py` 已实现）。

## 2. 结构化

把单元格整理成 `cells.json`（见 `scripts/table_grid.py` 的输入说明），跑：

```bash
python3 scripts/table_grid.py --in /app/work/cells.json --out /app/work/tables.json --pretty
```

脚本做的事：

1. 按单元格 top 值聚类得**行界**，按 left 值聚类得**列界**。
2. 每个单元格按 bbox 中心归到 `(行, 列)`。
3. 检测**合并单元格**：一个 bbox 覆盖多个行/列中心 → 记为 `rowspan`/`colspan`，放到最左上格。
4. 输出网格 + Markdown + HTML。

## 3. 多层表头与合并单元格的人工校核

- 多层表头（表头跨两行、分组表头）：脚本按几何归位，但要对照渲染图确认「哪个格子是分组标题、哪些是子列」。需要时把表头行单独标 `header_row`。
- 跨页续表：下一页表若以「续表 / Table N (continued)」或重复表头开头，就与上一页表合并为一张，字段 `continued_from` 指向上页表 id；不要拆成两张无关表。
- 空单元格与占位：脚本把空位填成 `""`，不要凭空补值。

## 4. 输出要求

- 每张表带 `page`（起始页）、`bbox`、`caption`（题注，若有）、`n_rows`、`n_cols`。
- 表格单元格里的希腊字母、上下标、±、%、° 等符号必须保留，不得转成全角/丢失。
- 数字与单位保持原文（如 `0.891`、`110M`、`±0.02`），不四舍五入、不换算。
- 无法确定的合并关系写入 `uncertainty`，不猜。

## 5. 图片型表格（无文字层）

表格是图片时，转 `references/ocr-and-scanned.md`：先 `pdf-render-tool` 高分辨率渲染表格区域，再 `ocr-tool` 识别，最后按本节同样的几何方法重建网格；OCR 低置信的格子在 `uncertainty` 标注。
