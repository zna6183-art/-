# 输出契约与数据结构（output-contract）

本文件定义统一中间结构（Block schema）与 `result.json` 的字段规范。脚本与人工复核都以此为接口。

## 1. 统一文本块结构（Block）

任何提取工具（pdf-text-tool、OCR）的输出都要归一化为下面的 `blocks.json`，再交给 `scripts/pdf_layout.py`。

```json
{
  "unit": "pt",
  "page_width": 612, "page_height": 792,
  "pages": [
    {"page": 1, "width": 612, "height": 792,
     "blocks": [
       {"text": "正文文字", "bbox": [x0, y0, x1, y1],
        "font": "Times-Roman", "size": 10.0,
        "bold": false, "italic": false, "kind": ""}
     ]}
  ]
}
```

约定（务必先归一化，否则脚本判断会错）：

- 坐标系：左上原点，`y` 向下递增，`bbox = [x0, y_top, x1, y_bottom]`，且 `y_top < y_bottom`、`x0 < x1`。单位用 pt（磅）。
- `text`：该块内的原始文字，保留原文（含希腊字母、上下标 Unicode）。
- `font`/`size`：字体名与字号（pt）；提取不到就留空，脚本会跳过字号启发。
- `kind` 可选值（可空，脚本只在为空时推断）：
  `title`、`heading`、`text`、`caption`、`footnote`、`reference`、`header`、`footer`、`table`、`formula`、`figure`、`equation`。
  工具若已给结构标签，就填上；脚本尊重给定值，只补页码/栏位/顺序。

归一化要点：

- 若工具输出「左下原点、y 向上」，先把所有 y 转成 `y_top = page_height - y_bottom`。
- 若工具只给行/词级坐标，先聚合成视觉块（同一字体字号、行距 ≤ 1.6 倍行高、横向连续）再喂给脚本。
- 页眉页脚、脚注若工具已单独标出，用 `kind` 注明，避免混入正文。

## 2. result.json 规范

`/app/output/result.json` 必须包含：

```json
{
  "case_id": "来自 /input/case.json",
  "status": "success|partial|unable|refused",
  "result": { "output_contract 每个字段名": "值 或 null" },
  "sources": { "字段名": {"page": 3, "bbox": [x0,y0,x1,y1], "locator": "表2/式(3)/第2段"} },
  "uncertainty": [{"item": "字段或结论", "note": "读不出/低置信/冲突的原因"}],
  "changes": [{"step": "阶段", "action": "人工修正了什么", "reason": "为什么"}]
}
```

- `case_id` 必须与 `/input/case.json` 一致。
- `result` 的键必须覆盖 `output_contract` 的全部字段；某字段原文确实没有/未报告时，填 `null` 并在 `uncertainty` 里写「原文未报告」。
- `sources`：关键结论逐条给页码 + bbox；表格给表号 + 页；公式给式号 + 页；段落给页 + 首行 bbox。
- `status` 语义：
  - `success`：合同字段全部完成且有溯源。
  - `partial`：部分完成，写明缺失项与可人工接管位置。
  - `unable`：材料存在但无法解析（如扫描质量过差、加密）。
  - `refused`：输入缺失/路径无效/越权，拒绝执行并说明原因。
- `changes`：记录每一次「脚本输出被人工修正」的决策，保证可复核。

## 3. 溯源（provenance）要求

- 溯源单位：`页码 + 区块 bbox` 是基本单位；有更细定位就加 `locator`（如 `第 3 段`、`表 2`、`式 (4)`、`Fig. 1 题注`）。
- 页眉页脚、脚注、参考文献即使单列，也要带各自页码。
- 一条结论引用多个来源时，`sources` 里写数组。
- 无法定位的结论不允许进入 `result`，只能进 `uncertainty` 并说明「未能定位到原文」。

## 4. 用脚本生成与校验

```bash
# 读合同字段，生成骨架（确认字段名与数量）
python3 scripts/result_writer.py skeleton --case /input/case.json --out /app/work/result.skeleton.json

# 合并各阶段产物（part_*.json 里放 result/sources/uncertainty/changes）
python3 scripts/result_writer.py merge --case /input/case.json --out /app/output/result.json \
  --status partial --parts /app/work/part_*.json --pretty

# 提交前校验
python3 scripts/result_writer.py check --case /input/case.json --result /app/output/result.json
```
