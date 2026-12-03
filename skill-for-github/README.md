# literature-pdf-parser — 文献 PDF 文档解析 Skill

把一个科研文献 PDF 解析成**可复核的结构化结果**：正文/图表题注/脚注/参考文献逐字提取，双栏/多栏与跨页阅读顺序还原，章节层级、表格行列与合并单元格、公式上下标与希腊字母重建，并给每段文字、每张表格、每个公式附页码与区块坐标定位；读不出的部分如实标注。

## 适用场景

- 需要从研究 PDF 中**提取、翻译、问答、结构化**内容的任务。
- 尤其适合：双栏/多栏论文、复杂表格、含公式与特殊字符、扫描版 PDF。
- 图表与公式按**结构元素**识别（位置、编号、上下标、希腊字母保真），不要求理解科学含义。

## 不适用 / 限制

- 不处理加密且无法只读提取的 PDF（会 `refused` 并说明）。
- 不保证 100% 自动正确；脚本给确定性基线，关键页需对照渲染图人工校核。
- 不注册新工具：本 Skill 只编排运行时已有的 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`scientific-python` 等。

## 目录结构

```
SKILL.md                      Skill 本体（工作流与规则）
README.md                     本说明
scripts/
  pdf_layout.py               版面重建：分栏、阅读顺序、页眉页脚、章节、段落、跨页
  table_grid.py               表格行列/合并单元格重建，输出 Markdown/HTML/JSON
  result_writer.py            result.json 生成与校验（skeleton/merge/check）
references/
  output-contract.md          统一 Block schema 与 result.json 规范
  tool-catalog.md             运行时工具探测与归一化
  layout-reconstruction.md    阅读顺序算法与人工校核点
  tables.md                   表格解析方法
  formulas-and-symbols.md     公式与特殊字符保真
  ocr-and-scanned.md          扫描件与 OCR
assets/example/               最小调用示例（输入/调用/示意输出，标记为示例）
```

## 依赖与运行条件

- 脚本只依赖 Python 3 标准库（无需 NumPy/第三方包），可在 `scientific-python` 中直接运行。
- 运行时工具：`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`scientific-python`；`latex-compiler`、`office-renderer` 用于可编辑产物预览（可选）。
- 运行目录约定：输入 `/input/`，工作目录 `/app/work`，输出 `/app/output/`，Skill 根目录 `/skills/weekly-skill/`（按实际安装位置调整）。

## 完整调用步骤（Agent 视角）

1. **认领**：读 `/input/case.json`、`/input/task.md`，记录 `case_id`、`output_contract` 字段、PDF 路径。
2. **摸底**：`pdf-text-tool` 提文本层（要坐标字号），`pdf-render-tool` 逐页渲染到 `/app/work/pages/`；判定文本层/扫描件/加密。
3. **归一化**：工具输出归一化为 `blocks.json`（Block schema 见 `references/output-contract.md`）。
4. **版面重建**：
   ```bash
   python3 scripts/pdf_layout.py --in /app/work/blocks.json --out /app/work/layout.json --pretty
   ```
   对照渲染图抽查关键页，明显错排才人工修正并记 `changes`。
5. **表格**：整理单元格为 `cells.json`，跑
   ```bash
   python3 scripts/table_grid.py --in /app/work/cells.json --out /app/work/tables.json --pretty
   ```
6. **公式/题注/脚注/参考文献**：按 `references/formulas-and-symbols.md` 等保真提取并带定位。
7. **出结果**：
   ```bash
   python3 scripts/result_writer.py skeleton --case /input/case.json --out /app/work/result.skeleton.json
   python3 scripts/result_writer.py merge --case /input/case.json --out /app/output/result.json \
     --status partial --parts /app/work/part_*.json --pretty
   python3 scripts/result_writer.py check --case /input/case.json --result /app/output/result.json
   ```

## 输入输出

- 输入：`/input/case.json`（`case_id` + `output_contract` + 材料路径）、`/input/task.md`、PDF 原文。
- 输出：`/app/output/result.json`，字段见 `references/output-contract.md`（`case_id`、`status`、`result`、`sources`、`uncertainty`、`changes`）；任务要求的可编辑产物（Markdown/HTML/JSON/Office）一并放入 `/app/output/`，Office/图另存渲染预览。

## 关键方法

- **阅读顺序**：正文带内左边缘聚类分栏 → 顶部全宽 + 第 0 栏 + 中部全宽 + 其余栏 + 底部全宽（左栏读完读右栏）。
- **页眉页脚**：紧边界 + 跨页重复文本 + 页码识别，与正文分离。
- **章节层级**：编号正则 + 无编号关键词 + 字号启发。
- **段落合并**：同栏、字号一致、无缩进变化、行距阈值内合并。
- **表格**：行列边界聚类 + bbox 中心归位 + 覆盖多行列检测合并单元格。
- **溯源**：每段/表/公式带 `页码 + bbox + locator`。

## 异常处理

- 加密 PDF → 只读提取，失败则 `refused`。
- 扫描件/图片表格 → OCR + 渲染图对照（`references/ocr-and-scanned.md`）。
- 乱码字体/页码错乱 → 渲染图校准，写 `uncertainty`。
- 跨页表格/公式/段落 → 合并或标注续接，不拆两份。

## 自查方法

提交前跑 `result_writer.py check`，并逐条核对 `SKILL.md` 末尾的自查清单（合同字段全覆盖、逐条溯源、页眉页脚不混入、多栏不串栏、表格归属正确、公式不失真、不确定项不成事实）。

## 最小调用示例（示例，非正式案例结果）

输入 `/input/case.json`（示例）：

```json
{
  "case_id": "example-001",
  "output_contract": {
    "title": "论文标题",
    "authors": "作者与单位",
    "abstract": "摘要",
    "sections": "章节层级",
    "table_1": "表1结构"
  },
  "pdf": "/input/example.pdf"
}
```

调用（示意）：

```text
请用 literature-pdf-parser 解析 /input/example.pdf，按 case.json 的 output_contract
输出 /app/output/result.json，要求逐字段溯源并标注不确定项。
```

示意输出 `/app/output/result.json`（示例，标明为示例）：

```json
{
  "case_id": "example-001",
  "status": "partial",
  "result": {
    "title": "Example Paper Title",
    "authors": "A. Author; B. Author (Example Univ.)",
    "abstract": "…示例摘要…",
    "sections": [
      {"title": "1 Introduction", "level": 1, "page": 1},
      {"title": "2 Methods", "level": 1, "page": 2}
    ],
    "table_1": {"n_rows": 3, "n_cols": 2, "markdown": "| Model | Acc |\n|---|---|\n| A | 0.9 |"}
  },
  "sources": {
    "title": {"page": 1, "bbox": [200, 40, 420, 58]},
    "table_1": {"page": 3, "locator": "Table 1", "bbox": [80, 200, 520, 300]}
  },
  "uncertainty": [
    {"item": "abstract", "note": "第 1 页摘要右栏部分被水印遮挡，取左栏文字"}
  ],
  "changes": [
    {"step": "阶段2", "action": "第 1 页标题未识别为 heading", "reason": "字号启发漏判，人工标注 kind=title"}
  ]
}
```

> 上例为示意输出，字段值均为占位示例，不冒充正式案例结果。

## GitHub 公开链接（可选加分项）

如已把本作品公开到 GitHub，请在本目录根路径放 `GITHUB_URL.txt`，第一行写可匿名访问的仓库/目录/文件链接；如需指定作品文件，第二行写本次提交目录中的相对路径。未提供则该项不计分，其余评分项不受影响。
