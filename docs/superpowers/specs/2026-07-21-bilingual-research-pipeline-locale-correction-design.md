# 双语研究管线语言贯穿修正设计

**状态：已批准 / 待实施**  
**批准日期：2026-07-21**  
**适用基线：`codex/bilingual-language-switch`**

## 1. 问题

中文界面启动研究时，`/api/run` 虽收到 `locale=zh-CN`，但只把它保存为 `user_reports.source_locale`，没有传入 `gov3_run.run_with_progress()`。因此研究管线仍固定执行英文画像投影、英文回答 prompt、英文维度归纳、英文过程证据和英文报告 prompt，形成“元数据标记中文、实际内容英文”的错配。

该缺口同时影响：最终报告、受访者卡片、分析回答、匹配受访者详情和采集来源。它不是五个前端翻译漏项，而是一个后端 locale 数据流被截断的问题。

本地测试还有独立数据问题：`bilingual.local` 的 `collector/data/tesla/tesla.db` 是英文占位研究库，271 条 kept comment 均不含中文；`D:\market pilot chinese\collector\data\tesla\tesla.db` 保留 269 条中文 kept comment。真实数据文件仍不进入 Git，只用于本地被忽略的数据目录。

## 2. 决策

保留一个 `/api/run` 和一条研究管线，不创建 `/api/run/zh`，不因语言切换重新爬取、重新匹配或重新研究。

运行开始时冻结 `output_locale`（仅允许 `en` 或 `zh-CN`），并从 API 边界贯穿以下阶段：

1. 受访者画像脱敏与展示投影。
2. 受访者标题、标签、决策阶段和匹配原因。
3. 逐受访者回答与证据。
4. 子维度归纳与未覆盖提示。
5. 采集、去噪、匹配和回答过程明细。
6. 最终报告、从业者提示、诚实边界与金句墙。

中文运行优先复用数据库实际保存的中文值和中文证据；发送给用户前仍执行现有脱敏。英文运行保留当前英文映射和英文生成行为。完成后切换另一语言仍使用 `report-localization-v1` 白名单 DTO、缓存、single-flight 和不变量校验，不重新研究。

## 3. 组件边界

### 3.1 API 与编排

- `collector/api/product.py` 把冻结后的 `source_locale` 传入 `gov3_run.run_with_progress(..., output_locale=source_locale)`。
- `collector/gov3_run.py` 只编排同一条管线，不自行读取 Cookie、账户或浏览器状态。
- 未知 locale 在 API 边界归一为 `en`，内部函数不接受其他值。

### 3.2 确定性展示投影

- `collector/display_i18n.py` 提供 locale-aware 的字段名、值、证据摘要、过程标签和固定提示。
- `zh-CN` 对数据库已有中文值直接返回；`en` 使用现有映射。
- 中文模式展示真实源评论时先调用 `mask.mask_text()`；不得展示原始昵称、IP、联系方式或未脱敏金额。
- 固定状态值如 `high/mid/low` 在中文界面映射为 `高/中/低`；底层结构和计数不变。

### 3.3 模型生成阶段

- `collector/answer.py`、`collector/induce.py`、`collector/aggregate.py` 和 `collector/persona_titles.py` 接收 `output_locale`，选择同结构的中英文 prompt。
- JSON 键保持当前稳定中文结构键，只有用户可见值随 locale 改变。
- 中文 prompt 要求中文表态、中文证据、中文维度名和中文报告值；英文 prompt 保持当前无中文输出约束。
- 中文证据必须来自实际保存的中文 grounding；不得声称恢复数据库中不存在的原文。

### 3.4 历史错标兼容

- 读取历史报告时不能仅信任 `source_locale`。当声明语言与 `report-localization-v1` 白名单叶子的实际语言明显冲突时，以检测结果为准。
- 已存在的英文内容、`source_locale=zh-CN` 记录应被识别为 `en` 或 `mixed`，从而允许请求中文缓存翻译。
- 不批量改写历史 `report_json`，不伪造历史中文原文。

## 4. 本地真实中文研究库恢复

实施前将当前英文占位库备份到 `D:\market pilot\bilingual.local\.local\research-db-backups\`，然后只读复制：

```text
源：D:\market pilot chinese\collector\data\tesla\tesla.db
目标：D:\market pilot\bilingual.local\collector\data\tesla\tesla.db
```

复制前后验证绝对路径、文件大小、表结构和 kept comment 的 CJK 计数。不得修改源库，不得把数据库加入 Git。

## 5. 验收

中文运行必须满足：

- 最终报告的用户可见值为中文；产品名、FSD、Model 3/Y 等专名可保留拉丁字符。
- 受访者标题、标签、决策阶段、画像字段和匹配原因为中文。
- 分析回答的表态、证据和置信度显示为中文。
- 采集来源展示脱敏后的真实中文评论；去噪规则和原因显示中文。
- `source_locale=zh-CN` 与实际新报告内容一致。
- 切换英文只创建/读取缓存翻译，不调用 `/api/run`，不重新研究。
- 英文运行行为不回退，仍为英文。
- 翻译请求继续排除完整 `report_json`、完整 `process`、IP、原始昵称、Cookie、token、邮箱和所有未白名单字段。

## 6. 非目标

- 不新增第二套中文研究 API。
- 不整体合并旧中文分支。
- 不把真实数据库提交到 Git。
- 不修改研究计数、样本选择、证据、态度或报告结构。
- 不处理与双语研究管线无关的 3.0 功能、重构或依赖升级。
