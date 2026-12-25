# AuditGate: Verifying What Slipped Past a 100%-Green Local Agent Delivery Gate

**HER Hack-Astron #10 | Spark × SparkACEHarness Local Agent Challenge**  
**Tracks**: Make a Harness failure recoverable (`让一次 Harness 失败可恢复`) + Office files you can check (`可核对的办公交付`)

- **Official Hugging Face Submission Discussion**: https://huggingface.co/XHToken/Spark-X2.6-1.7B-GGUF/discussions/41
- **Interactive Audit Desk (GitHub Pages)**: https://steve-strange.github.io/auditgate-spark/
- **Pre-Run Acceptance Protocol**: [PROTOCOL.md](PROTOCOL.md)
- **Full Illustrated Walkthrough**: [WALKTHROUGH.md](WALKTHROUGH.md)
- **Downloadable Real `.xlsx` Deliverables**: [examples/showcase_outputs/](examples/showcase_outputs/)
- **Upstream-PR-Ready Patch (`SparkACEHarness v0.1.0`)**: [patches/spark-ace-harness-auditgate.patch](patches/spark-ace-harness-auditgate.patch)
- **Raw Measured Results**: [outputs/benchmark_results.json](outputs/benchmark_results.json)

---

## Why This Matters

When an R&D lab PI or project finance coordinator closes out a confidential research grant, budgets, vendor quotes, internal extension memos, and expense vouchers **cannot be uploaded to cloud LLMs**. Running **Spark-X2.6-1.7B (`Q4_K_M`)** offline inside **SparkACEHarness** keeps every file on device—and achieves a 100% natural delivery rate.

Yet when we audited `XHToken/spark-ace-harness` (`v0.1.0`, commit `241b2d51`) on real confidential-style R&D grant closeout packages, we discovered **five deterministic blind spots** in the delivery gate (`packages/core/src/policy/delivery-check.js` and `packages/core/src/extension/delivery-gate.js`) that let broken Excel workbooks and fabricated cross-document dates ship **100% green**:

1. **Row-1 Title Banner Blindness (`delivery-check.js`)**: `spreadsheetArithmeticProblem()` assumed row 0 is always headers (`rows[0]`). Any finance template with a Row-1 title banner (`A1: "2026年度研发课题经费决算汇总表"`) produces `headers.length === 1`, skipping every column check (`for (let c = 1; c < 1; c++)`).
2. **Blind Trust of Formula Cells & Prefixed Subtotals (`delivery-check.js`)**: Formula cells were unconditionally skipped (`if (totalCell.formula) continue`). Truncated `=SUM(E8:E12)` ranges omitting trailing rows, wrong-column `=SUM(D3:D4)`, circular `=SUM(E3:E4,E5)` self-references, subtotal double-counting `=SUM(E3:E9)`, `#REF!` errors (when LibreOffice Calc is absent), stacked category subtotals copying the same full-table `=SUM(Sheet!E3:E12)`, and prefixed labels (`设备费小计`, `Total (CNY)`) all slipped past unchecked.
3. **Cross-Document Date Chimeras & Hyphenated-ID Year Leaks (`delivery-check.js`)**: `ungroundedDateProblem()` pooled all `years` and `monthDays` globally across all read files, allowing year `2025` from `grant_approval.docx` to combine with `11月18日` from `extension_memo.md` (`2026年度`) to bless a fabricated `2025-11-18`. Worse, `\b(20\d{2})\b` extracted `2025` from hyphenated project codes like `RD-2025-C01` inside `extension_memo.md`!
4. **Silent Settle on Repeated Unresolved Defects (`delivery-gate.js`)**: The `reported` Set suppressed identical diagnostics on attempt 2, settling quietly after 1 retry even when the defect remained on disk.
5. **Unwatched Workbook Skill Reads (`delivery-gate.js`)**: `SOURCE_TOOLS` omitted `skills_op_edge_workbook_view` / `query` / `inspect` / `read`.

---

## Headline Measured Results (100% Offline Local CPU, `Spark-X2.6-1.7B-Q4_K_M`)

All experiments ran strictly offline on `127.0.0.1` via pinned `XHToken/llama.cpp` (`commit 4a3635c3`), `Spark-X2.6-1.7B-Q4_K_M.gguf` (`revision d975b0a5`, `SHA-256 7abd9859...`), pure CPU (`-ngl 0 -t 16`, 0% GPU), `temperature=0`, `seed=42`, evaluated by an independent script against out-of-workspace ground truth (`eval_gold/ground_truth.json`).

| Track & Condition | Initial Broken (9 Mech.) | Gate Caught | Silent Escape Rate | Mech. Strict Pass (9) | Overall Strict Pass (12) | Group D Human-Review Recall | Median CPU Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Track 1 Organic · Baseline `v0.1.0`** | 6 / 9 | 0 / 6 (0.0%) | **100.0%** | 3 / 9 (33.3%) | 6 / 12 (50.0%) | 83.3% | 4.82 s |
| **Track 1 Organic · AuditGate Hardened** | 6 / 9 | **5 / 6 (83.3%)** | **16.7%** | **8 / 9 (88.9%)** | **11 / 12 (91.7%)** | 83.3% | 5.17 s |
| **Track 2 Stress · Baseline `v0.1.0`** | 9 / 9 | 0 / 9 (0.0%) | **100.0%** | 0 / 9 (0.0%) | 3 / 12 (25.0%) | 83.3% | 4.00 s |
| **Track 2 Stress · AuditGate v1 (pre ID-fix)** | 9 / 9 | 6 / 9 (66.7%) | 33.3% | 6 / 9 (66.7%) | 9 / 12 (75.0%) | 83.3% | 5.59 s |
| **Track 2 Stress · AuditGate v2 (Final)** | 9 / 9 | **9 / 9 (100.0%)** | **0.0%** | **8 / 9 (88.9%)** | **11 / 12 (91.7%)** | 83.3% | 6.78 s |

![Baseline vs AuditGate Comparison](assets/fig1_gate_comparison.png)
![12-Case Outcome Matrix](assets/fig2_case_matrix.png)
![Iterative Hardening & Latency](assets/fig3_ablation_latency.png)

### Unit Regression Suite
Applying `patches/spark-ace-harness-auditgate.patch` onto `XHToken/spark-ace-harness@241b2d51`:
- **92 tests total: 91 pass, 0 fail, 1 skipped** (all 83 original active tests remain green + 8 new AuditGate regression suites pass in 2.26 s).

---

## Honest Limitations (What Deterministic Gates Cannot Replace)

1. **Semantic Policy Compliance (Group D)**: When a voucher is arithmetically balanced and properly dated—such as cloud GPU rental booked under "Testing Fee" (`AG-D1`, `V-D104`), banquet alcohol booked under "Conference Fee" (`AG-D2`, `V-D202`), or consecutive-day split procurement (`¥49,500 + ¥49,500`) right below a `¥50,000` tender threshold (`AG-D3`, `V-D301`/`V-D302`)—deterministic disk gates pass cleanly. `Spark-X2.6-1.7B` achieved **83.3% average recall** routing these to the `待财务人工复核` sheet (catching `V-D104`, `V-D202`, `V-D302`, but missing `V-D301`'s cross-row split pattern). Human finance sign-off remains mandatory.
2. **Unparseable 1.7B JSON Thousands-Comma (`AG-B2` Organic)**: On `AG-B2`, `Spark-X2.6-1.7B` emitted `"设备费": 20,970` (unquoted thousands comma inside JSON), causing downstream JSON parsing to fall back and leave `cutoff_date` blank.
3. **Bounded Retry Exhaustion (`AG-C1` Stress)**: On `AG-C1`, `Spark-X2.6-1.7B` fixed the cross-doc chimera `2025-11-18 -> 2026-11-18` on attempt 2, but persisted with a circular `=SUM(E3:E4,E5)` formula through both retries. AuditGate escalated `[Still unresolved on disk]` on attempt 2 and emitted `sparkaceharness-delivery-unresolved` instead of settling silently green (`silentEscape = false`).

---

## Quick Reproduction

```bash
# 1. Clone SparkACEHarness at pinned commit and apply AuditGate patch
git clone https://github.com/XHToken/spark-ace-harness.git
cd spark-ace-harness && git checkout 241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6
git apply ../auditgate-spark/patches/spark-ace-harness-auditgate.patch
cp ../auditgate-spark/tests/auditgate-delivery.test.js packages/core/test/
pnpm install --frozen-lockfile && pnpm test

# 2. Generate the 12 synthetic cases + showcase case (zero real personal data)
python scripts/generate_cases.py

# 3. Start local offline Spark-X2.6-1.7B-Q4_K_M on CPU via pinned XHToken/llama.cpp (4a3635c3)
./llama-server -m Spark-X2.6-1.7B-Q4_K_M.gguf --host 127.0.0.1 --port 18928 -ngl 0 -t 16 -c 16384 -np 1 --jinja

# 4. Run paired A/B benchmark & rebuild figures + interactive desk
node scripts/run_benchmark.mjs --port 18928
python scripts/build_artifacts.py
```

## License & Attribution
- Released under [Apache-2.0](LICENSE) alongside SparkACEHarness.
- Human author & reviewer: `wzt` (GitHub `@Steve-Strange`, Hugging Face `@MLGDT`).
- AI-assisted development (disclosed per challenge rules): Architecture audit, test generation, benchmark scripting, and documentation were developed with AI coding assistants (Antigravity / Codex) under human direction, with all local `Spark-X2.6-1.7B` inference runs, unit tests, and disk outputs independently verified on local hardware.
