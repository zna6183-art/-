# 运行时工具使用（tool-catalog）

运行环境（Harbor）固定提供这些工具。本 Skill 只做编排，不注册新工具。第一步先探测每个工具的真实接口，再把输出归一化到 Block schema。

## 工具清单与用途

| 工具 | 用途 | 本 Skill 中的角色 |
|---|---|---|
| `pdf-text-tool` | 提取 PDF 文本层（尽量要坐标、字号、字体） | 主提取，输出喂给 `pdf_layout.py` |
| `pdf-render-tool` | 把 PDF 页渲染成 PNG/PDF 图片 | 视觉复核、扫描件判断、表格/公式对照 |
| `ocr-tool` | 对图片做文字识别（尽量要框 + 置信度） | 扫描件、图片型表格的识别 |
| `scientific-python` | 运行 Python（含 NumPy 等） | 跑本 Skill 的确定性脚本 |
| `latex-compiler` | 编译 LaTeX | 公式渲染对照、可编辑产物预览 |
| `office-renderer` | Office/幻灯片渲染成 PDF/PNG | 可编辑产物预览 |
| `browser-automation` | 浏览器自动化 | 需要时核对复杂排版/网页源 |
| `font-discovery` | 查找字体 | 乱码/缺字形时定位字体 |

## 探测接口（每次先做，不默认猜）

对每个工具，先用 `--help` 或最小输入探测：

1. `pdf-text-tool`：先对一个 1 页 PDF 试跑，看输出是 JSON/文本/XML；是否带坐标、字号、字体、页号；坐标原点在左上还是左下。
2. `pdf-render-tool`：确认输出格式（PNG/PDF）、分辨率参数（DPI）、能否按页输出。
3. `ocr-tool`：确认输入（图片路径/PDF）、输出（文本/带框 JSON）、是否给置信度、语言参数。
4. `scientific-python`：确认调用方式（`python3` 是否在 PATH、工作目录、能否读写 `/app/work`）。

探测结果本身写入 `/app/work/tool-probe.md`，避免每阶段重复探测、浪费模型请求。

## 归一化规则（工具输出 → Block schema）

- 若工具给的是**行级/词级**文本 + 坐标：先按「同字号同字体、行距 ≤ 1.6×行高、横向连续」聚合成视觉块。
- 若工具给**块级**文本但坐标原点为左下：`y_top = page_height - y_bottom` 翻转。
- 若工具不区分栏：不要信工具给的「行号顺序」，保留坐标交给 `pdf_layout.py` 重排。
- 若工具已标页眉/页脚/脚注/表格：用 `kind` 字段带上，脚本尊重。

## 失败与降级

- `pdf-text-tool` 输出空或几乎全乱码 → 判定扫描件，转 `references/ocr-and-scanned.md`。
- `pdf-render-tool` 不可用 → 用 OCR 前无法对照，必须把「未经视觉复核」写入 `uncertainty`。
- `scientific-python` 缺 NumPy → 本 Skill 脚本只用标准库，应仍可运行；若连标准库 Python 都没有，退回模型逐步判断，并在 `changes` 记录。
