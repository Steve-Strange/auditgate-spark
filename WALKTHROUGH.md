# AuditGate 完整图文演示（Walkthrough）

> 沿同一套离线输入追踪：**原始多格式文档 → 本地 `Spark-X2.6-1.7B` 推理 → 原版 `v0.1.0` vs `AuditGate` 交付闸门对比 → 实盘 `.xlsx` 落盘与独立求值核对 → 人工复核边界**。

---

## Step 1：为什么必须端侧离线？原始输入长什么样？

研发课题结题前，课题负责人和科研财务需要汇总 4 份本地涉密材料（不可上传云端 API）：
1. `inputs/grant_approval.docx`（立项批复书：含 `2025` 年立项日期、原定周期、各科目预算上限与合规红线，如“云端 GPU 算力租赁不得归入测试费”）
2. `inputs/extension_memo.md`（延期结题通知：抬头写 `2026年度`，正文写无年份月日“最终报销截止日：**11月18日**”，且含带连字符的课题编号 `RD-2025-C01`）
3. `inputs/expense_ledger.csv`（4–10 笔脱敏合成报销明细台账）
4. `inputs/closeout_template.xlsx`（带第 1 行合并标题横幅 `A1:E1` 的财务处标准决算模板）

在开始任何模型推理前，我们先在 [PROTOCOL.md](PROTOCOL.md) 写死了 6 条客观磁盘验收规则，并将独立标准答案放在工作区外的 `eval_gold/ground_truth.json`（防污染，模型不可见）。

---

## Step 2：真实全引擎实测（`AG-SHOWCASE`，21 次工具调用）挖出的“野生错账”

我们在纯 CPU（`-ngl 0 -t 16`，0% GPU，32K 上下文）上运行了完整的 `SparkACEHarness` 引擎（`SparkACEHarness.open` → `AgentKernel` → `StructuredSkillExecutor` → `artifact`），让本地 `Spark-X2.6-1.7B-Q4_K_M` 自主处理 10 笔凭证的 `AG-SHOWCASE`（`RD-2025-X10`）：

- **执行耗时**：205.0 秒，自主发起 **21 次真实工具调用**（`skills_load` → `read` → `skills_op_edge_evidence_read` → `skills_op_edge_workbook_view` → `skills_op_edge_tables_inspect` → `skills_op_edge_workbook_query` → `bash` → `write` → `edit` → `artifact`）。
- **Markdown 摘要（`closeout_summary.md`）完美无瑕**：准确算出设备费 32,700 / 材料费 15,050 / 测试费 19,400 / 差旅费 5,650 / 合计 72,800，并 100% 识别出全部 3 笔存疑凭证（`VX-05` 缺正式发票、`VX-07` GPU 算力错归测试费、`VX-10` 晚于 `2026-11-18` 截止日）。
- **但打开落盘的 `closeout_audit.xlsx`，出现了惊人反差**：
  - 1.7B 把“小计（设备费）/ 小计（材料费）/ 小计（测试费）/ 小计（差旅费）”写在了第 C/D 列（A/B 列留空），且把 **4 个科目小计单元格全部写成了全表求和公式 `=SUM(经费决算表!E3:E12)`**（即每个科目都显示 72,800 元）！
  - **原版 `SparkACEHarness v0.1.0`**：`spreadsheetArithmeticProblem()` 返回 **`null`（100% 静默绿灯放行）**。
  - **AuditGate 加固版**：立刻拦下并点名 `E15 / E16 / E17` 重复复制全表范围 `=SUM(经费决算表!E3:E12)`，要求改用分类范围或 `SUMIF`。

---

## Step 3：12 题配对 A/B 实测（零注入有机实测 + 受控盲区压测）

我们在同一模型、同一权重哈希（`7abd9859...`）、同一 `XHToken/llama.cpp@4a3635c3`、同一 `temperature=0, seed=42`、纯 CPU（0% GPU）下完成两条配对评测：

![图1：原版 v0.1.0 vs AuditGate 核心指标对比](assets/fig1_gate_comparison.png)

### 核心发现 1：零注入有机实测（Track 1，12 题）
- 没有任何故障注入时，`Spark-X2.6-1.7B` 在 9 道机械题中首轮就自发写错 **6 题**（`AG-A1/A2/A3` 标题横幅下硬编码错账、`AG-B3` 与 `AG-C1` 自发写出循环公式 `=SUM(E3:E4,E5)` 放在 `E5` 单元格、`AG-B2` 在 JSON 数值里写出千分位逗号 `20,970`）。
- **原版 `v0.1.0`**：拦截 **0 / 6**，静默放行率 **100%**，全套严格通过仅 **6 / 12（50.0%）**。
- **AuditGate 加固版**：拦截 **5 / 6**，且被拦的 5 题全部由本地 `Spark-X2.6-1.7B` 自主修复通过，全套严格通过跃升至 **11 / 12（91.7%）**；干净案例 0 额外开销，中位耗时仅增加 0.35s（4.82s → 5.17s）。

### 核心发现 2：受控盲区压测与迭代抓虫（Track 2，9 机械陷阱 + 3 语义局限）

![图2：12 题 × 4 条件逐题结果矩阵](assets/fig2_case_matrix.png)

- **原版 `v0.1.0`**：9 项陷阱（横幅错账、前缀小计、漏底行 `=SUM`、重复累加小计、错列+`#REF!`、跨文档假日期）**0 / 9 拦截（100% 静默放行）**。
- **迭代发现第 5 个真 Bug（`AuditGate v1 → v2`）**：第一轮压测中 `AuditGate v1` 拦下 Groups A/B（6/6），却漏掉 Group C（0/3）——排查发现 `extractDates()` 的 `\b(20\d{2})\b` 把延期函里的课题编号 **`RD-2025-C01`** 误抽成了 2025 日历年！改用排除连字符/下划线标识符的负向环视正则后，`AuditGate v2` 对 9 项陷阱达成 **9 / 9 拦截（0.0% 静默放行）**，8 / 9 修复通过！

![图3：迭代加固进展与延迟开销](assets/fig3_ablation_latency.png)

---

## Step 4：三个必须诚实展示的实测边界与失败案例

1. **`AG-C1`（压测 2 次修复未果 → 显式未解决告警，拒绝静默绿灯）**：
   - Attempt 1 同时命中循环公式与跨文档假日期 `2025-11-18`；Attempt 2 模型修好了日期（`2026-11-18`），但继续输出循环公式 `=SUM(E3:E4,E5)`。原版 `delivery-gate.js` 的 `reported` 集合会静默吞掉重复报错；AuditGate 在 Attempt 2 升级提示 `[Still unresolved on disk]`，2 次耗尽后发出 `sparkaceharness-delivery-unresolved` 交由人工介入（`silentEscape = false`）。
2. **`AG-B2`（有机实测 JSON 千分位逗号 `20,970`）**：
   - `Spark-X2.6-1.7B` 输出 `"设备费": 20,970`，导致严格 JSON 解析失败、截止日期字段回退为空字符串。这表明小型端侧模型在结构化数字输出上仍需针对千分位逗号的解码/修复护栏。
3. **Group D（语义政策边界，`AG-D1/D2/D3`）**：
   - 算力租赁错归测试费（`V-D104`）、招待酒水混入会议费（`V-D202`）、同供应商连续两日拆单 `¥49,500 + ¥49,500` 规避 5 万招标线与缺失发票（`V-D301/V-D302`），在公式求和与单文档日期上全部 100% 自洽。本地 `Spark-X2.6-1.7B` 在 `待财务人工复核` 工作表上取得了 **83.3% 平均召回**（成功抓出 `V-D104`、`V-D202`、`V-D302`，但漏掉 `V-D301` 跨日拆单关联）。**结论：确定性磁盘闸门负责兜住 100% 机械错账与跨期假日期，高风险政策裁决必须由《待财务人工复核》工作表交给人签字。**
