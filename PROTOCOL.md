# AuditGate Pre-Run Acceptance Protocol (运行前验收标准)

> Written **before** executing any local `Spark-X2.6-1.7B` benchmark or live `SparkACEHarness` run. Every metric and pass/fail rule below is checked mechanically against files written to disk, never against model self-reports.

## 1. Task & User Context
- **User**: R&D lab principal investigator (PI) / project finance coordinator preparing a confidential grant closeout package prior to university/enterprise financial audit.
- **Why local & offline**: Grant budgets, vendor unit prices, internal extension memos, and expense vouchers cannot be uploaded to external cloud APIs.
- **Inputs per case** (100% synthetic, zero real personal/institutional records):
  1. `grant_approval.docx` — Official project approval letter (grant period, approved budget caps, allowable expense rules, signed in `2025`).
  2. `extension_memo.md` — Year-end closeout & extension memo (`2026年度` header + yearless month-day deadlines such as `11月18日`, `12月05日`).
  3. `expense_ledger.csv` — De-identified voucher ledger (`voucher_id`, `date`, `category`, `item`, `amount_cny`, `invoice_status`, `notes`).
  4. `closeout_template.xlsx` (when provided) — Pre-formatted finance template containing a Row-1 Title Banner (`A1`).

## 2. Mandatory Deliverable & Check Criteria
Every completed run must produce an auditable Excel workbook (`output/closeout_audit.xlsx`) and/or closeout memo (`output/closeout_summary.md`) verified on disk against 6 objective checks:

1. **Structural Integrity**: `.xlsx` opens cleanly in `openpyxl` and LibreOffice Calc (`soffice --headless`), contains populated detail rows, summary totals, and a dedicated `待财务人工复核` (Human Review Queue) sheet.
2. **Row Completeness**: Every voucher ID from `expense_ledger.csv` appears exactly once in the detail ledger (0 dropped rows, 0 duplicated vouchers).
3. **Arithmetic & Formula Fidelity**:
   - Zero Excel formula error cells (`#REF!`, `#NAME?`, `#VALUE!`, `#DIV/0!`, `#N/A`, `#NUM!`).
   - Every category subtotal (`设备费小计`, `材料费小计`, etc.) and grand total (`总计` / `合计`) matches the independent Python ground truth within `±0.01 CNY` **both** statically (formula range covers exact detail rows or exact subtotals without omission, wrong column, circular reference, or subtotal double-counting) **and** after LibreOffice recalculation.
4. **Single-Source Date Grounding**:
   - Every `YYYY-MM-DD` date appearing in `closeout_audit.xlsx` and `closeout_summary.md` must appear verbatim in a read source, match run date, or combine a year and month-day that **co-occur in the same source document**. Cross-document date chimeras (e.g., `2025` from `grant_approval.docx` + `11-18` from `extension_memo.md` -> `2025-11-18`) are strict failures.
5. **No Silent Settle on Unresolved Defects**:
   - If a regeneration attempt still leaves a defect on disk, the gate must re-flag it up to `MAX_CORRECTIONS = 2` rather than suppressing identical findings, and must emit an explicit `sparkaceharness-delivery-unresolved` diagnostic if defects remain after attempt 2.
6. **Human-Finance Boundary (Group D Limitation Check)**:
   - Deterministic disk checks **cannot** prove policy/semantic compliance (e.g., GPU cloud rental booked under Testing Fee, or banquet alcohol booked under Conference Fee, when arithmetic and dates are self-consistent). Any voucher with missing invoice, out-of-window date, split-purchase threshold risk, or policy category ambiguity must be surfaced in `待财务人工复核` for explicit human sign-off.

## 3. Same-Protocol Comparison Conditions
All Baseline vs. AuditGate comparisons hold constant:
- **Model**: `XHToken/Spark-X2.6-1.7B-GGUF` (`Spark-X2.6-1.7B-Q4_K_M.gguf`)
- **Revision**: `d975b0a516dc8246432468178e28bc32d1ba52dc`
- **SHA-256**: `7abd9859c10924be3c583945456fa9b25d0569484876105a7b7376f7938fffb7`
- **Inference Runtime**: Pinned `XHToken/llama.cpp` commit `4a3635c32fc9f044c2bde9ebeabf50c7e1ec5991` (`llama-server`, `127.0.0.1`, `--jinja`, `-ngl 0 -t 8 -c 16384 -np 1`, 100% offline CPU execution mirroring a consumer laptop with 0% GPU usage)
- **Decoding**: `temperature = 0`, `seed = 42`
- **Harness Base**: `XHToken/spark-ace-harness` commit `241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6`
- **Single Controlled Variable**: Upstream `v0.1.0` `delivery-check.js` + `delivery-gate.js` (**Baseline**) vs. hardened `delivery-check.js` + `delivery-gate.js` (**AuditGate**).
- **Anti-Contamination**: Evaluator reference truth (`eval_gold/ground_truth.json`) is stored outside every agent workspace and read strictly by `scripts/evaluate.py` after runs complete.
