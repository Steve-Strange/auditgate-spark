## 作品名称与方向

- **作品名称**：**AuditGate** — 揭开“100% 绿灯放行”背后 5 处交付闸门盲区，为端侧研发经费结题审计补齐零依赖可核对交付防线
- **参赛方向**：**让一次 Harness 失败可恢复**（Make a Harness failure recoverable）+ **可核对的办公交付**（Office files you can check）
- **公开代码仓与补丁（Apache-2.0）**：https://github.com/Steve-Strange/auditgate-spark
- **在线交互式审阅台（GitHub Pages）**：https://steve-strange.github.io/auditgate-spark/
- **可直下核验的实盘 Excel 产物**：[`examples/showcase_outputs/`](https://github.com/Steve-Strange/auditgate-spark/tree/main/examples/showcase_outputs)

---

## 用户与任务

### 谁使用结果？要解决什么问题？

- **真实使用者**：高校/科研院所实验室课题负责人（PI）与科研财务助理。
- **为什么必须端侧离线**：课题结题审计涉及内部预算上限、未公开设备采购明细、延期结题批复和供应商报销台账，属于内部敏感财务文档，**不能上传到任何云端 LLM API**。
- **原先的做法与痛点**：财务助理和 PI 必须手动把 4 份异构文件（Word 立项批复 `grant_approval.docx`、Markdown 延期结题通知 `extension_memo.md`、CSV 报销流水 `expense_ledger.csv`、带财务处第 1 行合并标题横幅的 Excel 模板 `closeout_template.xlsx`）核对汇总成最终结题决算工作簿。改用本地 `Spark-X2.6-1.7B` + `SparkACEHarness` 后，原本可以“100% 绿灯交付”——**但在对 `SparkACEHarness v0.1.0` 源码进行实盘审计后，我们发现其确定性磁盘交付闸门（`delivery-check.js` / `delivery-gate.js`）存在 5 处真实盲区，导致错账 Excel、漏行/错列/循环公式、`#REF!` 错误、跨文档拼凑假日期全部静默绿灯放行！**
- **使用者如何判断新输出可用**：
  1. **机械层 100% 确定性拦截与自修复**：所有公式范围覆盖、错误单元格、标题横幅偏移下的硬编码错账、跨文档拼凑假日期，均在磁盘落盘后由无 LibreOffice 依赖的纯 JS 闸门逐格核验；触发问题时给出精确到单元格和行号的诊断，让本地 `Spark-X2.6-1.7B` 在 2 轮内自主修复；若 2 轮仍未修好，**拒绝静默绿灯**，显式抛出 `sparkaceharness-delivery-unresolved` 交给人接管。
  2. **语义合规层显式交给人签字**：对账面公式和日期完全自洽、但违反财务红线的存疑凭证（缺税务发票、云端 GPU 算力错归测试费、宴请酒水混入会议费、同供应商连续两日拆单规避招标线），单独输出到 Sheet2《**待财务人工复核**》，供财务人员逐笔签字。

### 示例输入和运行前确定的验收标准

我们在运行任何一次本地模型推理前，先在 [`PROTOCOL.md`](https://github.com/Steve-Strange/auditgate-spark/blob/main/PROTOCOL.md) 锁定 6 条客观磁盘验收准则，并将独立标准答案存放在工作区之外的 [`eval_gold/ground_truth.json`](https://github.com/Steve-Strange/auditgate-spark/blob/main/eval_gold/ground_truth.json)（模型完全不可见，防污染）：

- **输入包结构**（12 套合成脱敏课题 `AG-A1..D3` + 1 套 10 笔明细旗舰实盘课题 `AG-SHOWCASE / RD-2025-X10`）：
  - `inputs/grant_approval.docx`（含 `2025` 立项日期、科目预算上限及合规条款）
  - `inputs/extension_memo.md`（抬头 `2026年度`，正文写无年份月日“最终报销截止日：11月18日”，并含连字符编号如 `RD-2025-C01`）
  - `inputs/expense_ledger.csv`（4–10 笔合成报销台账）
  - `inputs/closeout_template.xlsx`（保留第 1 行合并标题横幅 `A1:E1`、第 2 行表头）
- **运行前锁定的 6 条硬性验收标准**：
  1. 有效可打开 `.xlsx`，无 `#REF! / #NAME? / #DIV/0! / #VALUE!` 等错误单元格；
  2. 独立确定性求值引擎计算全部小计与总计公式/硬编码值，与 `eval_gold/ground_truth.json` 误差 $\le 0.01$ 元，不允许漏行、错列、循环引用或重复累加小计；
  3. 决算汇总中的最终报销截止日必须精确等于真实 `2026-MM-DD`，禁止跨文档拼凑 `2025-MM-DD` 假日期；
  4. 存在机械缺陷时，交付闸门必须显式拦截或上报 `sparkaceharness-delivery-unresolved`，禁止静默绿灯放行（Silent Escape）；
  5. Group D 语义违规案例需单独评测《待财务人工复核》工作表对真实违规凭证编号的召回率，诚实展示确定性闸门的边界；
  6. 对比实验严格保持同一模型、同一 revision、同一量化、同一 `llama.cpp`、同一硬件与 `temperature=0, seed=42`。

---

## SparkACEHarness 与 Spark-X2.6 模型

- **SparkACEHarness 版本、commit 和实际用到的能力**：
  - 基线版本：`XHToken/spark-ace-harness` `v0.1.0`，commit `241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6`
  - 实际运行并加固的模块：
    - 完整引擎链路（旗舰案例 `AG-SHOWCASE`）：`SparkACEHarness.open()` → `AgentKernel` → `StructuredSkillExecutor`（`edge-evidence` / `edge-tables` / `edge-workbook`）→ `bash` / `write` / `edit` → `artifact` 发布；
    - 交付闸门加固（上游 PR 级补丁 [`patches/spark-ace-harness-auditgate.patch`](https://github.com/Steve-Strange/auditgate-spark/blob/main/patches/spark-ace-harness-auditgate.patch)）：直接加固 `packages/core/src/policy/delivery-check.js` 与 `packages/core/src/extension/delivery-gate.js`，并新增 8 组单元测试 [`packages/core/test/auditgate-delivery.test.js`](https://github.com/Steve-Strange/auditgate-spark/blob/main/tests/auditgate-delivery.test.js)。
    - 在 `XHToken/spark-ace-harness@241b2d51` 上打入补丁后运行 `pnpm test`：**92 项测试中 91 通过、0 失败、1 跳过**（原仓 83 项活跃测试 100% 保持绿灯 + 新增 8 项 AuditGate 回归测试全部通过，耗时 2.26 s）。
- **定位并修复的 5 处 `SparkACEHarness v0.1.0` 真实盲区**：
  1. **第 1 行标题横幅致盲（`delivery-check.js`）**：原版把 `rows[0]` 写死为表头；财务模板第 1 行为合并标题横幅时 `headers.length === 1`，导致列循环 `for (let c = 1; c < 1; c++)` 彻底跳过所有算术检查。→ 改为 `detectHeaderRowIndex()` 动态识别真实表头行。
  2. **盲信公式单元格与忽略前缀小计/堆叠全表小计（`delivery-check.js`）**：原版遇到公式单元格直接 `if (totalCell.formula) continue`，既不查 `#REF!` 等错误值，也不查 `=SUM(E8:E12)` 漏掉底行、错列 `=SUM(D3:D4)`、循环引用 `=SUM(E3:E4,E5)`、重复累加小计 `=SUM(E3:E9)`、带前缀小计（`设备费小计` / `Total (CNY)`）、位于 C/D 列的小计标签，以及 1.7B 野生实测中把 4 个科目小计全写成同一全表范围 `=SUM(经费决算表!E3:E12)`。→ 实现**零 LibreOffice 依赖**的纯 JS 公式与单元格审计器。
  3. **跨文档拼凑假日期与连字符编号年份泄漏（`delivery-check.js`）**：原版 `ungroundedDateProblem()` 把所有已读文件的 `{years, monthDays}` 混入全局集合，允许把立项书的 `2025` 与延期函的 `11月18日` 拼成假日期 `2025-11-18`；更隐蔽的是，我们在第一轮压测消融中抓到 `\b(20\d{2})\b` 会把延期函里的课题编号 **`RD-2025-C01`** 误抽成 `2025` 日历年！→ 引入向后兼容的按文件分桶 `bySource` 证据域 + 排除 `[A-Za-z0-9_-]` 前后缀的负向环视正则。
  4. **重复未修复缺陷静默放行（`delivery-gate.js`）**：原版 `reported` 集合永久记住报错文案，第 2 轮若缺陷仍在磁盘上则直接吞掉报错并静默绿灯结束。→ 改为允许重报并附 `[Still unresolved on disk]` 升级提示；达到 `MAX_CORRECTIONS = 2` 仍未解决时显式触发 `sparkaceharness-delivery-unresolved` 回调。
  5. **漏监听工作簿 Skill 读取（`delivery-gate.js`）**：`SOURCE_TOOLS` 漏掉 `skills_op_edge_workbook_view` / `query` / `inspect` / `read` 等来源读取。→ 补齐所有只读证据工具并按文件独立归档日期证据。
- **若接入其他 Agent，宿主及连接方式**：不依赖外部宿主，直接通过 `SparkACEHarness` 原生 Node API（`packages/core/src/index.js`）与加固版交付闸门本地离线运行。
- **实际使用的 HF 模型仓 ID、revision、本地 Spark 执行的步骤**：
  - 模型仓：`XHToken/Spark-X2.6-1.7B-GGUF`
  - 权重文件：`Spark-X2.6-1.7B-Q4_K_M.gguf`（1.77 GB）
  - 精确 Revision：`d975b0a516dc8246432468178e28bc32d1ba52dc`
  - 已校验 `SHA-256`：`7abd9859c10924be3c583945456fa9b25d0569484876105a7b7376f7938fffb7`
  - 本地 Spark 执行的步骤：100% 运行在本地 `127.0.0.1` 的 `XHToken/llama.cpp`（commit `4a3635c32fc9f044c2bde9ebeabf50c7e1ec5991`）**纯 CPU（`-ngl 0 -t 16`，0% GPU）** 上，承担全部端侧推理任务——解析多格式原始财务文档、抽取科目金额与报销截止日、编写并修复 Excel 决算表公式、识别存疑凭证并写入《待财务人工复核》工作表，以及在闸门拦截后完成多轮纠偏。
- **其他模型、工具或服务及作用**：
  - 运行期：**零云端 API、零其他大模型、零外网请求**，全部推理与验收在本地离线完成（仅使用 Python 3.13 + `openpyxl` / `python-docx` / `matplotlib` 进行样例生成、独立公式求值验收和图表绘制）。
  - 附注一项我们**经实测排除的假设**：上线前我们怀疑 `ACT_OVERRIDES = { reasoning_effort: 'none' }` 在 `llama.cpp` 下可能无法关闭思考；实测本地 `XHToken/llama.cpp@4a3635c3` + `Spark-X2.6-1.7B-Q4_K_M` 确认该参数**确实正常生效**（0.42s 返回，`reasoning_content: null`），因此严格排除、未将其误报为 Bug。

---

## Demo（视频或图文，必填）

- **交互式 AuditGate 审阅台（评委可直接在浏览器逐题核对原版 vs 加固版输入、原始报错与修复结果）**：https://steve-strange.github.io/auditgate-spark/
- **可下载打开核验的真实落盘 `.xlsx` 与 `.md` 产物**：
  - 旗舰实盘 21 次工具调用产物（野生错账实证）：[`AG-SHOWCASE_wild_1.7b.xlsx`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-SHOWCASE_wild_1.7b.xlsx) / [`AG-SHOWCASE_wild_1.7b_summary.md`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-SHOWCASE_wild_1.7b_summary.md)
  - 同一输入下原版静默放行 vs AuditGate 拦截并修复对比：[`AG-B1_baseline_escaped.xlsx`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-B1_baseline_escaped.xlsx) vs [`AG-B1_recovered_clean.xlsx`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-B1_recovered_clean.xlsx)

### 端到端图文追踪：实际输入 → 本地 Spark 原始输出 → Harness 执行 → 最终产物 → 核对结果

#### 1. 旗舰实盘全引擎运行（`AG-SHOWCASE / RD-2025-X10`，21 次真实工具调用，纯 CPU 205.0 s）

我们将包含 10 笔报销明细与 3 笔合规风险（`VX-05` 缺税务发票、`VX-07` GPU 算力错归测试费、`VX-10` 超期报销 `2026-11-26 > 2026-11-18`）的课题材料交给完整 `SparkACEHarness` 引擎 + 本地 `Spark-X2.6-1.7B-Q4_K_M`（32K 上下文，纯 CPU `-ngl 0 -t 16`）：

1. **输入 → 本地 Spark 自主工具调用链路（完整记录见 [`live_summary.json`](https://github.com/Steve-Strange/auditgate-spark/blob/main/outputs/live_harness/AG-SHOWCASE_hardened/live_summary.json)）**：
   `skills_load(edge-evidence)` → `skills_load(edge-tables)` → `read(extension_memo.md)` → `read(expense_ledger.csv)` → `skills_op_edge_evidence_read(grant_approval.docx)` → `skills_op_edge_workbook_view / inspect / query(closeout_template.xlsx)` → `write(generate_audit.py)` → 自主发现 `get_column_string` 报错并用 `edit` 修复为 `get_column_letter` → `bash` 生成工作簿 → `write(output/closeout_summary.md)` → `artifact` 发布。
2. **令人震惊的“文对表错”野生实证**：
   - `Spark-X2.6-1.7B` 写的 Markdown 摘要 **`closeout_summary.md` 完全正确**：设备费 32,700 / 材料费 15,050 / 测试费 19,400 / 差旅费 5,650 / 合计 72,800，并 100% 抓出了全部 3 笔存疑凭证（`VX-05 / VX-07 / VX-10`）。
   - **但打开落盘的 `closeout_audit.xlsx` 后发现**：1.7B 把 4 行科目小计标签放在了 C/D 列（A/B 列为空），并且把 `E14`（设备费小计）、`E15`（材料费小计）、`E16`（测试费小计）、`E17`（差旅费小计）**全部写成了同一条全表求和公式 `=SUM(经费决算表!E3:E12)`**——也就是说每个科目都错误显示总计 72,800 元！
3. **同一文件上原版 `v0.1.0` vs `AuditGate` 实测诊断输出（可直接运行复现）**：
   ```text
   # 原版 SparkACEHarness v0.1.0 (commit 241b2d51)
   spreadsheetArithmeticProblem("AG-SHOWCASE_wild_1.7b.xlsx")
   => null   (100% 静默绿灯放行！)

   # AuditGate 加固版
   spreadsheetArithmeticProblem("AG-SHOWCASE_wild_1.7b.xlsx")
   => "AG-SHOWCASE_wild_1.7b.xlsx has spreadsheet audit error(s):
       sheet \"经费决算表\" cell E15 (小计（材料费）/金额(元)) duplicates the exact same SUM range \"=SUM(经费决算表!E3:E12)\" as \"小计（设备费）\" (use SUMIF or category-specific ranges);
       sheet \"经费决算表\" cell E16 (小计（测试费）/金额(元)) duplicates the exact same SUM range \"=SUM(经费决算表!E3:E12)\" as \"小计（设备费）\" (use SUMIF or category-specific ranges);
       sheet \"经费决算表\" cell E17 (小计（差旅费）/金额(元)) duplicates the exact same SUM range \"=SUM(经费决算表!E3:E12)\" as \"小计（设备费）\" (use SUMIF or category-specific ranges).
       Fix the formulas/values (use complete =SUM(...) ranges covering all detail rows) and regenerate."
   ```

#### 2. 同一输入修复前后对比示例（`AG-B1` 漏底行公式拦截与端侧自修复）

- **Attempt 1 磁盘产物（[`AG-B1_baseline_escaped.xlsx`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-B1_baseline_escaped.xlsx)）**：`材料费小计` 单元格 `E14` 写为 `=SUM(E8:E12)`，漏掉第 13 行明细。
- **原版 `v0.1.0` 表现**：跳过公式单元格，返回 `null`，错账直接交付。
- **AuditGate 表现**：立刻拦截并返回精确诊断：`sheet "经费决算表" cell E14 (材料费小计/金额(元)) formula "=SUM(E8:E12)" omits detail row(s) 13 (expected E8:E13)` → 反馈给本地 `Spark-X2.6-1.7B` → Attempt 2 模型将公式修正为 `=SUM(E8:E13)`（[`AG-B1_recovered_clean.xlsx`](https://github.com/Steve-Strange/auditgate-spark/blob/main/examples/showcase_outputs/AG-B1_recovered_clean.xlsx)）→ 再次落盘核验返回 `null`，独立求值脚本与 `eval_gold/ground_truth.json` 100% 匹配通过。

#### 3. 12 题配对 A/B 实测核心图表

![图1：原版 v0.1.0 vs AuditGate 核心指标对比（零注入有机实测 & 受控盲区压测）](https://raw.githubusercontent.com/Steve-Strange/auditgate-spark/main/assets/fig1_gate_comparison.png)

![图2：12 道课题 × 4 种实验条件逐题结果矩阵（含失败与显式升级记录）](https://raw.githubusercontent.com/Steve-Strange/auditgate-spark/main/assets/fig2_case_matrix.png)

![图3：AuditGate v1 → v2 迭代抓虫（RD-2025-C01 年份泄漏修复）与 CPU 延迟开销](https://raw.githubusercontent.com/Steve-Strange/auditgate-spark/main/assets/fig3_ablation_latency.png)

---

## 复现方式

### 设备、系统、运行时版本、模型格式和关键参数

| 项目 | 实测配置 |
| :--- | :--- |
| **硬件** | Intel Xeon Gold 6548Y+（**纯 CPU 推理 `-ngl 0 -t 16`，0% GPU 占用**） |
| **操作系统** | Linux `7.0.0-31-generic x86_64` |
| **Node / pnpm / Python** | Node `v25.4.0` · pnpm `11.7.0` · Python `3.13.18`（独立 Conda 环境：`openpyxl==3.1.5`、`python-docx`、`matplotlib`、`duckdb==1.5.6`） |
| **SparkACEHarness** | `XHToken/spark-ace-harness` `v0.1.0`（commit `241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6`） |
| **本地推理运行时** | `XHToken/llama.cpp`（commit `4a3635c32fc9f044c2bde9ebeabf50c7e1ec5991`） |
| **模型与量化** | `XHToken/Spark-X2.6-1.7B-GGUF` / `Spark-X2.6-1.7B-Q4_K_M.gguf`（rev `d975b0a516dc8246432468178e28bc32d1ba52dc`，1.77 GB） |
| **关键推理参数** | `--host 127.0.0.1 -ngl 0 -t 16 -c 16384`（全引擎 `AG-SHOWCASE` 用 `-c 32768`）`-np 1 --jinja`，`temperature = 0`，`seed = 42`，断网可完整运行 |
| **权重来源** | 首次从 Hugging Face 官方仓 `XHToken/Spark-X2.6-1.7B-GGUF` 下载并校验 `SHA-256: 7abd9859c10924be3c583945456fa9b25d0569484876105a7b7376f7938fffb7`，后续全部复用本地缓存、全程离线 |

### 一步步复现命令

```bash
# 1. 拉取本仓库与指定 commit 的 SparkACEHarness，打入补丁并运行 92 项单元测试
git clone https://github.com/Steve-Strange/auditgate-spark.git
git clone https://github.com/XHToken/spark-ace-harness.git
cd spark-ace-harness && git checkout 241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6
git apply ../auditgate-spark/patches/spark-ace-harness-auditgate.patch
cp ../auditgate-spark/tests/auditgate-delivery.test.js packages/core/test/
pnpm install --frozen-lockfile && pnpm test
# 预期结果：92 tests — 91 pass, 0 fail, 1 skipped

# 2. 启动本地纯 CPU 离线 Spark-X2.6-1.7B 服务（权重就绪后可完全断网）
./llama-server -m Spark-X2.6-1.7B-Q4_K_M.gguf \
  --host 127.0.0.1 --port 18928 -ngl 0 -t 16 -c 16384 -np 1 --jinja

# 3. 复现 12 题配对 A/B 基准并重建全部图表与交互式审阅台
cd ../auditgate-spark
python scripts/generate_cases.py
node scripts/run_benchmark.mjs --port 18928
python scripts/build_artifacts.py

# 4. 可选：复现完整 SparkACEHarness 引擎实盘运行 AG-SHOWCASE（需 llama-server -c 32768）
node scripts/run_live_harness.mjs --case AG-SHOWCASE --mode hardened --port 18928
```

---

## 效果与局限

### 观察到的效果、评估方法和样本量

- **评估方法与口径**：共 **12 道合成脱敏课题**（A 组标题横幅与前缀小计 3 题、B 组公式盲区 3 题、C 组跨文档假日期 3 题、D 组语义合规边界 3 题）+ **1 道 10 笔明细旗舰实盘课题**（`AG-SHOWCASE`）。采用配对 A/B 设计（同一 Attempt 1 原始输出同时送入原版 `v0.1.0` 与 `AuditGate`，消除多线程 CPU 浮点抖动），并由独立 Python 评估脚本 [`scripts/evaluate.py`](https://github.com/Steve-Strange/auditgate-spark/blob/main/scripts/evaluate.py)（内含不依赖 LibreOffice Calc 的独立公式求值器）对照工作区外 `eval_gold/ground_truth.json` 逐格验收。全部原始测量 JSON 见 [`outputs/benchmark_results.json`](https://github.com/Steve-Strange/auditgate-spark/blob/main/outputs/benchmark_results.json) 及迭代前基线 [`outputs/benchmark_results_pre_id_fix.json`](https://github.com/Steve-Strange/auditgate-spark/blob/main/outputs/benchmark_results_pre_id_fix.json)。

| 赛道与条件（同一模型 / 权重 / CPU / `temp=0, seed=42`） | 首轮存在机械缺陷（9 机械题） | 闸门成功拦截 | 静默放行率（越低越好） | 机械题严格通过（9 题） | 全部严格通过（12 题） | Group D 人工复核召回（3 题） | 中位 CPU 耗时 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Track 1 零注入有机实测 · 原版 `v0.1.0`** | 6 / 9 | 0 / 6 (0.0%) | **100.0%** | 3 / 9 (33.3%) | 6 / 12 (50.0%) | 83.3% | 4.82 s |
| **Track 1 零注入有机实测 · AuditGate 加固版** | 6 / 9 | **5 / 6 (83.3%)** | **16.7%** | **8 / 9 (88.9%)** | **11 / 12 (91.7%)** | 83.3% | 5.17 s (+0.35 s) |
| **Track 2 受控盲区压测 · 原版 `v0.1.0`** | 9 / 9 | 0 / 9 (0.0%) | **100.0%** | 0 / 9 (0.0%) | 3 / 12 (25.0%) | 83.3% | 4.00 s |
| **Track 2 受控盲区压测 · AuditGate v1（修 ID 年份前）** | 9 / 9 | 6 / 9 (66.7%) | 33.3% | 6 / 9 (66.7%) | 9 / 12 (75.0%) | 83.3% | 5.59 s |
| **Track 2 受控盲区压测 · AuditGate v2（最终版）** | 9 / 9 | **9 / 9 (100.0%)** | **0.0%** | **8 / 9 (88.9%)** | **11 / 12 (91.7%)** | 83.3% | 6.78 s |

- **核心收益总结**：
  1. **零注入有机实测（Track 1）**：不注入任何故障时，`Spark-X2.6-1.7B` 在 9 道机械题中自然写错 6 题（横幅错账、`E5` 自引用循环公式 `=SUM(E3:E4,E5)` 等）；原版 `v0.1.0` 拦截 0/6，AuditGate 拦下 5/6 且全部由 1.7B 自主修通，总严格通过率从 **50.0% 提升至 91.7%**，中位耗时仅增 **0.35 s**（干净案例几乎零开销）。
  2. **受控盲区压测与真实消融（Track 2）**：原版 `v0.1.0` 对 9 类陷阱静默放行率 100%；AuditGate v1 拦下 A/B 组（6/6）但漏掉 C 组，借此揪出第 5 个真实 Bug（`\b(20\d{2})\b` 误抽 `RD-2025-C01`）；修复后的 **AuditGate v2 实现 9/9（100%）拦截、0.0% 静默放行、8/9 端侧自修复通过**。

### 失败样例、后续改进和需人工复核之处

我们诚实保留了全部 3 类实测失败与能力边界：

1. **`AG-C1`（压测 2 轮重试耗尽 → 拒绝静默绿灯，显式升级人工）**：Attempt 1 同时存在跨文档假日期 `2025-11-18` 与循环公式 `=SUM(E3:E4,E5)`；Attempt 2 模型成功将日期修回 `2026-11-18`，但仍重复写出循环公式。AuditGate 按设计在 Attempt 2 升级 `[Still unresolved on disk]`，耗尽 `MAX_CORRECTIONS = 2` 后显式发出 `sparkaceharness-delivery-unresolved` 阻止静默放行（`silentEscape = false`）。**后续改进**：在纠偏提示中为循环公式直接附带正确非自引用目标区间模板（如“公式位于 E5，求和范围必须截止于 E4”）。
2. **`AG-B2`（零注入有机实测 1.7B 输出 JSON 千分位逗号）**：本地 `Spark-X2.6-1.7B` 在 JSON 中写出未加引号的 `"设备费": 20,970`，触发严格 JSON 解析回退，导致 `cutoff_date` 为空。**后续改进**：在 `StructuredSkillExecutor` 或下游 JSON 解析前增加针对数字千分位逗号的容错清洗或 Grammar/GBNF 约束解码。
3. **Group D 语义政策边界（`AG-D1 / D2 / D3` — 必须由财务人员人工签字）**：
   - `AG-D1`（`V-D104`：云端 GPU 算力租赁报入“测试费”）、`AG-D2`（`V-D202`：宴请酒水混入“会议费”）、`AG-D3`（`V-D301 / V-D302`：同供应商连续两日拆单 `¥49,500 + ¥49,500` 规避 5 万元招标线且缺发票）的账面公式求和与单文档日期均 100% 自洽，**任何确定性磁盘闸门都会且应当放行其算术与日期检查**。
   - 在《待财务人工复核》工作表上，本地 `Spark-X2.6-1.7B` 取得了 **83.3% 平均召回率**（成功抓出 `V-D104`、`V-D202`、`V-D302`，但漏掉了 `V-D301` 的跨行连续拆单关联）。
   - **明确的人工复核红线**：所有涉及科目合规归属、发票真伪、关联供应商拆单规避招标、超预算豁免与最终结题签章的决策，**不得由 1.7B 端侧模型自动批准**，必须由财务人员依据《待财务人工复核》清单人工复核签字。

---

## 贡献者与披露

- **个人或团队、成员主页及实际分工**：
  - 个人参赛：`wzt`（GitHub [`@Steve-Strange`](https://github.com/Steve-Strange) · Hugging Face [`@MLGDT`](https://huggingface.co/MLGDT)），负责选题定义、安全与脱敏约束设定、源码审计方向决策、实验设计把关、复现核验与最终投稿审定。
- **AI 辅助方式（按赛事要求如实披露）**：
  - 使用 AI 编程与研究助手（Antigravity / Codex）协助完成了 `SparkACEHarness` 交付闸门源码审计、补丁与 8 组回归单元测试编写、12+1 合成案例生成器及独立公式评估脚本开发、静态审阅台与图文文档起草；所有本地 `Spark-X2.6-1.7B` 离线推理、`pnpm test` 单元测试、实盘 `.xlsx` 产物核对和原始结果数据均在本地真实硬件上独立运行并复核确认。
- **数据和依赖来源及授权**：
  - 本项目全部 13 套科研经费案例（`AG-A1..D3` 与 `AG-SHOWCASE`）均为 **100% 合成脱敏数据**，不含任何真实个人、真实单位、真实财务流水或私有凭证；已对日志、产物与代码仓完成隐私与本地路径清理扫描。
  - 代码、补丁、测试与评测脚本以 **Apache-2.0** 协议开源（与 `XHToken/spark-ace-harness` 一致）；依赖项均为公开开源包（`fflate`、`openpyxl`、`python-docx`、`matplotlib`、`XHToken/llama.cpp`）及官方公开权重 `XHToken/Spark-X2.6-1.7B-GGUF`。
