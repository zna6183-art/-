---
name: literature-pdf-parser
description: 解析科研文献 PDF 为可复核的结构化结果。把正文、图表题注、脚注、参考文献逐字提取，还原双栏/多栏与跨页阅读顺序，重建章节层级、表格行列与合并单元格、公式上下标与希腊字母，并给每段文字、每张表格、每个公式附页码与区块坐标定位；读不出的部分如实标注。当任务要求读取、提取、翻译、问答、结构化一份研究 PDF（尤其双栏论文、复杂表格、公式、扫描件）时使用。
---

# 文献 PDF 解析（literature-pdf-parser）

把一份科研 PDF 解析成「可复核的结构化结果」，而不是「看起来像全文」的文本。四个不变量贯穿全部流程：

1. **提得全**：正文、图表题注、脚注、参考文献逐字提取，不漏行、不丢段；页眉页脚单独存放，不混进正文。
2. **排得对**：双栏/多栏按原版面顺序输出，不串栏、不错行；相邻段落不拼成一句；跨页内容正确续接。
3. **拆得清**：标题/摘要/章节层级、表格行列与合并单元格、公式上下标与希腊字母还原成可继续处理的结构。
4. **核得回**：每段文字、每张表格、每个公式指回原文页码与区块坐标；读不出的部分如实标注，绝不靠猜补齐。

## 输入与输出

- 输入：`/input/case.json`（含 `case_id`、`output_contract`、材料文件路径）与 `/input/task.md`（任务要求）。PDF 按 case.json 指明的路径读取（通常在 `/input/` 下，是真实 PDF，没有预提取答案层）。
- 工作目录：`/app/work`（中间产物）。最终产物目录：`/app/output/`（`result.json` + 任务要求的可编辑产物）。
- 本 Skill 资源根目录：`/skills/weekly-skill/`（`scripts/`、`references/`、`assets/` 均相对此目录）。若安装位置不同，先定位 SKILL.md 所在目录再以该目录为基准。

## 工作流（按序执行，先跑脚本后人工校核）

### 阶段 0 认领任务
1. 读 `/input/case.json` 与 `/input/task.md`。
2. 记录：`case_id`、`output_contract` 的全部字段名、PDF 文件路径、任务类型（提取 / 翻译 / 问答 / 表格 / 公式 / 结构化）。
3. 若 case.json、task.md 或 PDF 缺失、路径无效，立即写 `/app/output/result.json`（`status=refused`，`uncertainty` 说明原因），不臆造内容。

### 阶段 1 摸底 PDF
1. 用 `pdf-text-tool` 提取文本层（要坐标与字号）；用 `pdf-render-tool` 把每页渲染成图片存到 `/app/work/pages/`。
2. 判定类型：文本层非空且字形正常 → 走阶段 2；文本层为空或几乎全乱码 → 扫描件，走 `references/ocr-and-scanned.md`；加密/无权限 → 记录并 `status=partial/refused`。
3. 把工具输出归一化为统一块结构（Block schema 见 `references/output-contract.md`），写入 `/app/work/blocks.json`。

### 阶段 2 版面重建（确定性优先）
1. 跑 `python3 /skills/weekly-skill/scripts/pdf_layout.py --in /app/work/blocks.json --out /app/work/layout.json --pretty`。
2. 脚本输出：每页分栏、栏内阅读顺序、页眉页脚、标题层级、段落合并、跨页续接标记。
3. 对照渲染图抽查关键页（首页、表格页、公式页、多栏页）。脚本明显错排才人工修正，并在 `changes` 记录「改了什么、为什么」。

### 阶段 3 元素级提取
- **表格**：把疑似表格区域的单元格整理成 `cells.json`，跑 `scripts/table_grid.py` 输出网格（含 rowspan/colspan）与 Markdown/HTML。跨页续表合并为一张表并标 `continued_from`/`continues_on`。方法见 `references/tables.md`。
- **公式**：按 `references/formulas-and-symbols.md` 保留上下标与希腊字母，用 Unicode 或 LaTeX，按公式编号定位；不理解的公式也按结构原样保留，不臆造含义。
- **图表题注/脚注/参考文献**：单独成块，保留编号与页码，不混入正文段落。

### 阶段 4 复核与溯源
- 每个结构化结果都必须带 `source`：页码 + 区块 bbox（+ 行号/公式号/表号）。
- 无法读取、低置信、OCR 存疑、材料冲突处：显式写入 `uncertainty`，绝不写成确定事实。
- 抽样比对文本层与渲染图，确认不漏行、不串栏、不错字。

### 阶段 5 输出
1. 用 `scripts/result_writer.py` 生成 `/app/output/result.json`：先 `skeleton` 读合同字段，再 `merge` 各阶段产物，最后 `check` 校验。
2. `status` 只能取 `success` / `partial` / `unable` / `refused` 之一，并附原因；部分完成必须写明缺失项与人工接管位置。
3. 任务若要求可编辑产物（Markdown/HTML/JSON），同时写到 `/app/output/`；若是 Office/图/幻灯片，另存渲染后的 PDF/PNG 预览供检查。

## 关键规则

- 事实只来自 PDF 文本/图像；不依据错误的领域标签补造数据。
- 顺序与结构优先用脚本确定性计算；脚本失效才用模型判断，并在 `changes` 记录理由。
- 同一 case 三重复跑时，脚本路径输出确定；人工判断部分在 `uncertainty` 记录随机性来源。
- 预算内尽早写出 `/app/output/result.json` 的部分结果快照，再增量完善，避免超时丢结果。

## 异常处理

- 加密 PDF：先尝试只读提取；不行则 `refused` 并说明。
- 扫描件 / 图片型表格：OCR + 渲染图对照，见 `references/ocr-and-scanned.md`。
- 乱码字体 / 页码错乱：用渲染图校准，写入 `uncertainty`。
- 跨页表格 / 公式 / 段落：合并或标注续接，不拆成两份。

## 写 result.json 前逐条自查

- [ ] `output_contract` 的每个字段都有值或显式 `null`（未报告）？
- [ ] 每个关键结论都有页码 + 区块定位？
- [ ] 页眉页脚没有混进正文？
- [ ] 多栏顺序无串栏、无错行？
- [ ] 表格行列与合并单元格归属正确？
- [ ] 公式上下标与希腊字母未失真？
- [ ] 不确定项未写成事实？

详细方法见 `references/`；脚本用法见各脚本 `--help`。
