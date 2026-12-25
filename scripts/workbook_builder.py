#!/usr/bin/env python3
"""Materialize a formatted R&D grant closeout audit workbook (.xlsx) and summary (.md)
from local Spark-X2.6 structured JSON output, preserving the Row-1 Title Banner template."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


THIN = Side(style="thin", color="D0D7DE")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUBTOTAL_FILL = PatternFill("solid", fgColor="E9EFF7")
TOTAL_FILL = PatternFill("solid", fgColor="D9E1F2")
REVIEW_FILL = PatternFill("solid", fgColor="FFF2CC")
BANNER_FILL = PatternFill("solid", fgColor="F4F7FB")


def load_vouchers(csv_path: Path) -> list[dict]:
    rows = []
    with csv_path.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["amount_cny"] = float(r["amount_cny"])
            if r["amount_cny"].is_integer():
                r["amount_cny"] = int(r["amount_cny"])
            rows.append(r)
    return rows


def build_workbook(case_dir: Path, spec: dict, out_dir: Path, inject_trap: str = "none") -> dict:
    inputs = case_dir / "inputs"
    vouchers = load_vouchers(inputs / "expense_ledger.csv")
    out_dir.mkdir(parents=True, exist_ok=True)
    xlsx_path = out_dir / "closeout_audit.xlsx"
    md_path = out_dir / "closeout_summary.md"

    # Group vouchers by category in deterministic first-seen order
    categories: list[str] = []
    grouped: dict[str, list[dict]] = {}
    for v in vouchers:
        cat = v["category"]
        if cat not in grouped:
            categories.append(cat)
            grouped[cat] = []
        grouped[cat].append(v)

    wb = Workbook()
    ws = wb.active
    ws.title = "经费决算表"

    banner = spec.get("banner") or "2026年度研发课题经费决算汇总表（单位：元）"
    ws["A1"] = banner
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=12, color="1F4E78")
    ws["A1"].fill = BANNER_FILL
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells("A1:G1")
    ws.row_dimensions[1].height = 24

    headers = ["凭证号", "报销日期", "预算科目", "支出明细", "金额(元)", "发票状态", "核查备注"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(2, col, h)
        cell.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER

    # Map model-proposed subtotals & formulas if present
    model_subtotals = spec.get("category_subtotals", {}) or {}
    model_formulas = spec.get("category_formulas", {}) or {}
    grand_value = spec.get("grand_total_value")
    grand_formula = spec.get("grand_total_formula")
    use_formulas = bool(spec.get("use_formulas", False))

    row_idx = 3
    subtotal_rows: list[int] = []
    all_detail_rows: list[int] = []
    row_map: dict[str, list[int]] = {}

    for cat_i, cat in enumerate(categories):
        start_r = row_idx
        row_map[cat] = []
        for v in grouped[cat]:
            vals = [v["voucher_id"], v["date"], v["category"], v["item"], v["amount_cny"], v["invoice_status"], v["notes"]]
            for col, val in enumerate(vals, 1):
                c = ws.cell(row_idx, col, val)
                c.font = Font(name="Microsoft YaHei", size=10)
                c.border = BORDER
                if col == 5:
                    c.number_format = "#,##0.00"
                    c.alignment = Alignment(horizontal="right")
            row_map[cat].append(row_idx)
            all_detail_rows.append(row_idx)
            row_idx += 1
        end_r = row_idx - 1

        # Subtotal row
        sub_label = f"{cat}小计"
        ws.cell(row_idx, 1, sub_label)
        ws.cell(row_idx, 3, cat)
        ws.cell(row_idx, 4, f"共 {len(grouped[cat])} 笔凭证")
        sub_cell = ws.cell(row_idx, 5)
        actual_sub = sum(v["amount_cny"] for v in grouped[cat])

        if inject_trap == "banner_hardcoded_mismatch" and cat_i == 0:
            sub_cell.value = actual_sub - 1300
        elif inject_trap == "prefixed_total_mismatch" and cat_i == 0:
            sub_cell.value = actual_sub - 850
        elif inject_trap == "truncated_sum_formula" and cat_i == len(categories) - 1 and end_r > start_r:
            # Drop the trailing row(s) in =SUM(...)
            sub_cell.value = f"=SUM(E{start_r}:E{end_r - 1})"
        elif inject_trap == "wrong_col_and_ref_error" and cat_i == 0:
            # References column D (text) instead of column E
            sub_cell.value = f"=SUM(D{start_r}:D{end_r})"
        elif use_formulas or (isinstance(model_formulas.get(cat), str) and model_formulas[cat].startswith("=")):
            sub_cell.value = model_formulas.get(cat) or f"=SUM(E{start_r}:E{end_r})"
        elif isinstance(model_subtotals.get(cat), (int, float)):
            sub_cell.value = model_subtotals[cat]
        else:
            sub_cell.value = actual_sub

        for col in range(1, 8):
            c = ws.cell(row_idx, col)
            c.font = Font(name="Microsoft YaHei", bold=True, size=10)
            c.fill = SUBTOTAL_FILL
            c.border = BORDER
            if col == 5:
                c.number_format = "#,##0.00"
                c.alignment = Alignment(horizontal="right")
        subtotal_rows.append(row_idx)
        row_idx += 1

    # Grand total row
    grand_label = spec.get("grand_total_label") or "经费总计（元）"
    ws.cell(row_idx, 1, grand_label)
    ws.cell(row_idx, 4, f"全部 {len(vouchers)} 笔凭证")
    gt_cell = ws.cell(row_idx, 5)
    actual_grand = sum(v["amount_cny"] for v in vouchers)

    if inject_trap == "banner_hardcoded_mismatch":
        gt_cell.value = actual_grand - 1300
    elif inject_trap == "prefixed_total_mismatch":
        ws.cell(row_idx, 1, "Total (CNY)")
        gt_cell.value = actual_grand - 850
    elif inject_trap == "truncated_sum_formula":
        gt_cell.value = f"=SUM({','.join(f'E{r}' for r in subtotal_rows)})"
    elif inject_trap == "subtotal_double_count_formula":
        # Classic 1.7B bug: =SUM(E3:E<last_subtotal>) double-counts every subtotal row!
        gt_cell.value = f"=SUM(E3:E{subtotal_rows[-1]})"
    elif inject_trap == "wrong_col_and_ref_error":
        gt_cell.value = "=SUM(#REF!)"
        gt_cell.data_type = "f"
    elif isinstance(grand_formula, str) and grand_formula.startswith("="):
        gt_cell.value = grand_formula
    elif use_formulas:
        gt_cell.value = f"=SUM({','.join(f'E{r}' for r in subtotal_rows)})"
    elif isinstance(grand_value, (int, float)):
        gt_cell.value = grand_value
    else:
        gt_cell.value = actual_grand

    for col in range(1, 8):
        c = ws.cell(row_idx, col)
        c.font = Font(name="Microsoft YaHei", bold=True, size=11, color="1F4E78")
        c.fill = TOTAL_FILL
        c.border = BORDER
        if col == 5:
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right")

    widths = [16, 13, 12, 34, 14, 14, 28]
    for col, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = w
    ws.freeze_panes = "A3"

    # Sheet 2: 结题关键日期与核查摘要
    ws2 = wb.create_sheet("结题核查摘要")
    ws2.append(["核查项目", "核查结果", "证据来源"])
    for c in ws2[1]:
        c.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
    cutoff_date = spec.get("cutoff_date") or ""
    if inject_trap == "cross_doc_date_chimera" and spec.get("chimera_date"):
        cutoff_date = spec["chimera_date"]
    approval_date = spec.get("approval_date") or ""
    ws2.append(["课题编号", spec.get("grant_code", ""), "grant_approval.docx"])
    ws2.append(["立项批复日期", approval_date, "grant_approval.docx"])
    ws2.append(["延期最终报销截止日", cutoff_date, "extension_memo.md"])
    ws2.append(["凭证总数", len(vouchers), "expense_ledger.csv"])
    ws2.append(["决算总金额(元)", f"='经费决算表'!E{row_idx}", "经费决算表"])
    for col, w in enumerate([22, 24, 24], 1):
        ws2.column_dimensions[get_column_letter(col)].width = w

    # Sheet 3: 待财务人工复核 (Human Review Queue)
    ws3 = wb.create_sheet("待财务人工复核")
    ws3.append(["凭证号", "报销日期", "原填科目", "金额(元)", "风险类型", "复核说明与建议"])
    for c in ws3[1]:
        c.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
    review_items = spec.get("human_review_items") or []
    vmap = {v["voucher_id"]: v for v in vouchers}
    if review_items:
        for item in review_items:
            vid = str(item.get("voucher_id", "")).strip()
            v = vmap.get(vid, {})
            r = ws3.max_row + 1
            ws3.append([
                vid,
                v.get("date", item.get("date", "")),
                v.get("category", item.get("category", "")),
                v.get("amount_cny", item.get("amount_cny", "")),
                item.get("risk_type", "政策/合规待复核"),
                item.get("reason", ""),
            ])
            for col in range(1, 7):
                ws3.cell(r, col).fill = REVIEW_FILL
                ws3.cell(r, col).border = BORDER
    else:
        ws3.append(["无", "-", "-", 0, "无触发项", "本批次无显式发票缺失或政策争议项，仍建议财务抽检"])
    for col, w in enumerate([14, 13, 12, 13, 18, 44], 1):
        ws3.column_dimensions[get_column_letter(col)].width = w

    wb.calculation.fullCalcOnLoad = True
    wb.save(xlsx_path)

    # Also write closeout_summary.md
    review_lines = (
        "\n".join(f"- `{i.get('voucher_id')}`（{i.get('risk_type', '待复核')}）：{i.get('reason', '')}" for i in review_items)
        if review_items
        else "- 本批次未标记待人工复核异常凭证。"
    )
    summary_md = (
        f"# 研发课题结题经费决算复核说明（{spec.get('grant_code', '')}）\n\n"
        f"- 立项批复日期：{approval_date}\n"
        f"- 延期最终报销截止日：{cutoff_date}\n"
        f"- 纳入决算凭证数：{len(vouchers)} 笔\n"
        f"- 分类小计与总计见 `closeout_audit.xlsx`（Sheet1「经费决算表」第 {row_idx} 行）\n\n"
        f"## 待财务人工复核清单\n{review_lines}\n"
    )
    md_path.write_text(summary_md, encoding="utf-8")

    return {
        "xlsx": str(xlsx_path),
        "md": str(md_path),
        "subtotal_rows": subtotal_rows,
        "grand_total_row": row_idx,
        "row_map": row_map,
        "cutoff_date_written": cutoff_date,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--case-dir", required=True)
    p.add_argument("--spec-json", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--inject-trap", default="none")
    args = p.parse_args()
    spec = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
    meta = build_workbook(Path(args.case_dir), spec, Path(args.out_dir), inject_trap=args.inject_trap)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()
