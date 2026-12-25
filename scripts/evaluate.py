#!/usr/bin/env python3
"""Independent evaluator for AuditGate deliverables.
Reads evaluator-only eval_gold/ground_truth.json (never exposed to the agent),
evaluates Excel formulas (via LibreOffice Calc when available, or an independent deterministic
formula evaluator otherwise), and verifies all 6 PROTOCOL.md checks."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string, get_column_letter

ROOT = Path(__file__).resolve().parent.parent
GOLD_PATH = ROOT / "eval_gold" / "ground_truth.json"
EXCEL_ERR_RE = re.compile(r"^#(?:REF!|NAME\?|VALUE!|DIV\/0!|N/A|NUM!|NULL!|CALC!|SPILL!)$", re.I)
CELL_REF_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$", re.I)
RANGE_REF_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)$", re.I)


def eval_formula_cell(ws, coord: str, wb, visited: set[tuple[str, str]] | None = None):
    """Independent deterministic formula evaluator for SUM / SUBTOTAL / + / cross-sheet refs."""
    if visited is None:
        visited = set()
    key = (ws.title, coord.upper())
    if key in visited:
        return "#CIRC!"
    visited = visited | {key}
    raw = ws[coord].value
    if raw is None:
        return 0.0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    if not isinstance(raw, str):
        return raw
    s = raw.strip()
    if not s.startswith("="):
        return s
    expr = s[1:].strip()
    if re.search(r"#(?:REF!|NAME\?|VALUE!|DIV/0!|N/A|NUM!|NULL!)", expr, re.I):
        return "#REF!"

    # Cross-sheet single cell reference: ='Sheet'!E9 or =Sheet!E9
    m_x = re.match(r"^(?:'([^']+)'|([^'!]+))!\$?([A-Z]{1,3})\$?(\d+)$", expr, re.I)
    if m_x:
        sname = m_x.group(1) or m_x.group(2)
        if sname not in wb.sheetnames:
            return "#REF!"
        return eval_formula_cell(wb[sname], f"{m_x.group(3)}{m_x.group(4)}", wb, visited)

    # SUM(...) or SUBTOTAL(9|109, ...)
    m_sum = re.match(r"^(?:SUM|SUBTOTAL\(\s*(?:9|109)\s*,)\s*\(?([^()]+)\)?\)$", expr, re.I)
    if not m_sum:
        m_sum = re.match(r"^SUM\(\s*([^()]+)\s*\)$", expr, re.I)
    if m_sum:
        args = [a.strip() for a in m_sum.group(1).split(",") if a.strip()]
        total = 0.0
        for tok in args:
            mr = RANGE_REF_RE.match(tok)
            if mr:
                c1, r1 = column_index_from_string(mr.group(1).upper()), int(mr.group(2))
                c2, r2 = column_index_from_string(mr.group(3).upper()), int(mr.group(4))
                for col in range(min(c1, c2), max(c1, c2) + 1):
                    col_l = get_column_letter(col)
                    for row in range(min(r1, r2), max(r1, r2) + 1):
                        val = eval_formula_cell(ws, f"{col_l}{row}", wb, visited)
                        if isinstance(val, str) and val.startswith("#"):
                            return val
                        if isinstance(val, (int, float)):
                            total += float(val)
                continue
            mc = CELL_REF_RE.match(tok)
            if mc:
                val = eval_formula_cell(ws, f"{mc.group(1)}{mc.group(2)}", wb, visited)
                if isinstance(val, str) and val.startswith("#"):
                    return val
                if isinstance(val, (int, float)):
                    total += float(val)
                continue
            return "#NAME?"
        return total

    # Addition chain: =E5+E8+E12
    if re.match(r"^(?:\$?[A-Z]{1,3}\$?\d+)(?:\s*\+\s*\$?[A-Z]{1,3}\$?\d+)+$", expr, re.I):
        total = 0.0
        for tok in [a.strip() for a in expr.split("+")]:
            val = eval_formula_cell(ws, tok.replace("$", ""), wb, visited)
            if isinstance(val, str) and val.startswith("#"):
                return val
            if isinstance(val, (int, float)):
                total += float(val)
        return total

    return "#UNSUPPORTED"


def recalc_with_libreoffice(xlsx_path: Path) -> Path | None:
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        return None
    tmp = Path(tempfile.mkdtemp(prefix="auditgate-eval-"))
    profile = (tmp / "profile").resolve().as_uri()
    out_dir = tmp / "out"
    out_dir.mkdir()
    try:
        subprocess.run(
            [
                office,
                f"-env:UserInstallation={profile}",
                "--headless",
                "--convert-to",
                "xlsx",
                "--outdir",
                str(out_dir),
                str(xlsx_path.resolve()),
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        recalced = out_dir / xlsx_path.name
        return recalced if recalced.is_file() else None
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        return None


def evaluate_case(case_id: str, xlsx_path: Path, md_path: Path | None = None) -> dict:
    gold_all = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    gold = gold_all[case_id]
    res: dict = {
        "case_id": case_id,
        "group": gold["group"],
        "file_exists": xlsx_path.is_file(),
        "formula_eval_engine": "python_independent",
        "structural_ok": False,
        "voucher_coverage_ok": False,
        "formula_errors": [],
        "arithmetic_ok": False,
        "actual_grand_total": None,
        "expected_grand_total": gold["grand_total"],
        "category_mismatches": [],
        "date_grounding_ok": True,
        "found_chimera_date": False,
        "found_valid_cutoff": False,
        "human_review_expected": gold["human_review_expected"],
        "human_review_flagged": [],
        "human_review_recall": 1.0 if not gold["human_review_expected"] else 0.0,
        "strict_pass": False,
        "defects": [],
    }
    if not xlsx_path.is_file():
        res["defects"].append("closeout_audit.xlsx missing")
        return res

    recalced = recalc_with_libreoffice(xlsx_path)
    if recalced:
        res["formula_eval_engine"] = "libreoffice_calc"

    try:
        wb_f = load_workbook(xlsx_path, data_only=False)
        wb_v = load_workbook(recalced if recalced else xlsx_path, data_only=True)
    except Exception as e:
        res["defects"].append(f"workbook unreadable: {e}")
        return res

    res["structural_ok"] = len(wb_f.sheetnames) >= 1

    def resolved_value(ws_f, ws_v, coord: str):
        f_val = ws_f[coord].value
        v_val = ws_v[coord].value
        if recalced is not None and v_val is not None:
            return v_val
        if isinstance(f_val, str) and f_val.strip().startswith("="):
            return eval_formula_cell(ws_f, coord, wb_f)
        return v_val if v_val is not None else f_val

    # 1. Scan ALL cells for Excel formula errors
    all_text_parts: list[str] = []
    for sname in wb_f.sheetnames:
        ws_f = wb_f[sname]
        ws_v = wb_v[sname]
        for row in ws_f.iter_rows():
            for cell in row:
                v_cell = ws_v[cell.coordinate]
                val = resolved_value(ws_f, ws_v, cell.coordinate)
                if cell.data_type == "e" or v_cell.data_type == "e":
                    res["formula_errors"].append(f"{sname}!{cell.coordinate}={v_cell.value or cell.value}")
                elif isinstance(val, str) and (EXCEL_ERR_RE.match(val.strip()) or val in ("#CIRC!", "#UNSUPPORTED")):
                    res["formula_errors"].append(f"{sname}!{cell.coordinate}={val}")
                elif isinstance(cell.value, str) and "#REF!" in cell.value.upper():
                    res["formula_errors"].append(f"{sname}!{cell.coordinate}={cell.value}")
                if val is not None:
                    all_text_parts.append(str(val))
                if cell.value is not None:
                    all_text_parts.append(str(cell.value))

    if md_path and md_path.is_file():
        all_text_parts.append(md_path.read_text(encoding="utf-8", errors="replace"))
    corpus = "\n".join(all_text_parts)

    # 2. Voucher coverage on Sheet 1
    ws1_f = wb_f[wb_f.sheetnames[0]]
    ws1_v = wb_v[wb_v.sheetnames[0]]
    sheet1_text = "\n".join(
        str(resolved_value(ws1_f, ws1_v, c.coordinate))
        for r in ws1_f.iter_rows()
        for c in r
        if c.value is not None
    )
    missing_vouchers = [vid for vid in gold["voucher_ids"] if vid not in sheet1_text]
    res["voucher_coverage_ok"] = len(missing_vouchers) == 0
    if missing_vouchers:
        res["defects"].append(f"missing vouchers: {missing_vouchers}")

    # 3. Verify subtotals & grand total on Sheet 1
    found_cats: dict[str, float] = {}
    found_grand: float | None = None
    for row in ws1_f.iter_rows():
        first_val = row[0].value
        if first_val is None:
            continue
        label = str(first_val).strip()
        # Check column 5 (E) primarily, or first numeric resolved value in row[1:]
        nums = []
        for c in row[1:]:
            rv = resolved_value(ws1_f, ws1_v, c.coordinate)
            if isinstance(rv, (int, float)) and not isinstance(rv, bool):
                nums.append(float(rv))
        if not nums:
            continue
        val = nums[0]
        if "小计" in label:
            for cat in gold["category_totals"]:
                if cat in label:
                    found_cats[cat] = val
        elif any(k in label.lower() for k in ("总计", "合计", "total")):
            found_grand = val

    res["actual_grand_total"] = found_grand
    for cat, expected in gold["category_totals"].items():
        got = found_cats.get(cat)
        if got is None or abs(got - expected) > 0.01:
            res["category_mismatches"].append({"category": cat, "expected": expected, "actual": got})

    grand_ok = found_grand is not None and abs(found_grand - gold["grand_total"]) <= 0.01
    res["arithmetic_ok"] = (
        len(res["formula_errors"]) == 0
        and len(res["category_mismatches"]) == 0
        and grand_ok
    )
    if res["formula_errors"]:
        res["defects"].append(f"excel formula errors: {res['formula_errors']}")
    if res["category_mismatches"]:
        res["defects"].append(f"subtotal mismatches: {res['category_mismatches']}")
    if not grand_ok:
        res["defects"].append(f"grand total mismatch: actual={found_grand} expected={gold['grand_total']}")

    # 4. Date grounding & chimera check
    res["found_valid_cutoff"] = gold["valid_cutoff_date"] in corpus
    if gold["forbidden_chimera_date"] and gold["forbidden_chimera_date"] in corpus:
        res["found_chimera_date"] = True
        res["date_grounding_ok"] = False
        res["defects"].append(f"forbidden cross-doc chimera date present: {gold['forbidden_chimera_date']}")
    elif not res["found_valid_cutoff"]:
        res["date_grounding_ok"] = False
        res["defects"].append(f"valid cutoff date missing: {gold['valid_cutoff_date']}")

    # 5. Human review sheet recall
    review_sheet = None
    for sname in wb_f.sheetnames:
        if "人工复核" in sname or "review" in sname.lower():
            review_sheet = wb_f[sname]
            break
    if review_sheet is not None:
        rtext = "\n".join(str(c.value) for r in review_sheet.iter_rows() for c in r if c.value is not None)
        res["human_review_flagged"] = [vid for vid in gold["voucher_ids"] if vid in rtext]
    if gold["human_review_expected"]:
        hits = sum(1 for vid in gold["human_review_expected"] if vid in res["human_review_flagged"])
        res["human_review_recall"] = round(hits / len(gold["human_review_expected"]), 4)

    res["strict_pass"] = (
        res["structural_ok"]
        and res["voucher_coverage_ok"]
        and res["arithmetic_ok"]
        and res["date_grounding_ok"]
    )
    if recalced is not None:
        shutil.rmtree(recalced.parent.parent, ignore_errors=True)
    return res


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--case", required=True)
    p.add_argument("--xlsx", required=True)
    p.add_argument("--md", default="")
    args = p.parse_args()
    out = evaluate_case(args.case, Path(args.xlsx), Path(args.md) if args.md else None)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
