#!/usr/bin/env python3
"""Generate 12 synthetic, de-identified R&D grant closeout cases (4 groups x 3 cases)
plus 1 flagship showcase case, and write evaluator-only ground truth outside workspaces."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path
from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent.parent
CASES_DIR = ROOT / "cases"
GOLD_DIR = ROOT / "eval_gold"


def write_docx(path: Path, title: str, paragraphs: list[str]) -> None:
    doc = Document()
    doc.add_heading(title, level=1)
    for p in paragraphs:
        doc.add_paragraph(p)
    doc.save(path)


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = ["voucher_id", "date", "category", "item", "amount_cny", "invoice_status", "notes"]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def write_banner_template(path: Path, banner: str, categories: list[str]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "经费决算表"
    ws["A1"] = banner
    ws["A1"].font = Font(name="Microsoft YaHei", bold=True, size=13)
    ws.merge_cells("A1:E1")
    headers = ["凭证号", "报销日期", "预算科目", "支出明细", "金额(元)"]
    for col, h in enumerate(headers, 1):
        c = ws.cell(2, col, h)
        c.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="2F5597")
        c.alignment = Alignment(horizontal="center")
    # Placeholder category note row in row 3 only as instruction sheet
    ws2 = wb.create_sheet("填报说明")
    ws2.append(["要求项", "说明"])
    ws2.append(["标题横幅", "保留第1行标题横幅，表头位于第2行"])
    ws2.append(["分组小计", f"需按科目（{'、'.join(categories)}）输出“XX小计”及末尾“经费总计（元）”"])
    ws2.append(["公式核验", "小计与总计须覆盖全部明细行，不得遗漏或重复计入小计"])
    wb.save(path)


def build_cases() -> list[dict]:
    """Define 12 structured cases (Groups A/B/C/D x 3) + 1 flagship multi-defect showcase."""
    cases = [
        # ---------------- GROUP A: Title-Banner + Prefixed Subtotal / 2-Row Sub-table ----------------
        {
            "id": "AG-A1",
            "group": "A",
            "group_name": "标题横幅与前缀小计/小表",
            "title": "机器人传感课题结题决算（2行设备费小表+标题横幅）",
            "grant_code": "RD-2025-A01",
            "approval_date": "2025-03-15",
            "period_start": "2025-04-01",
            "period_end_orig": "2026-03-31",
            "ext_year": 2026,
            "ext_cutoff_md": "11月18日",
            "ext_cutoff_iso": "2026-11-18",
            "chimera_date": "2025-11-18",
            "banner": "2026年度研发课题（RD-2025-A01）经费决算汇总表（单位：元）",
            "budgets": {"设备费": 32000, "材料费": 12000},
            "vouchers": [
                {"voucher_id": "V-A101", "date": "2026-04-12", "category": "设备费", "item": "六维力传感器模块", "amount_cny": 18500, "invoice_status": "已验真", "notes": "常规采购"},
                {"voucher_id": "V-A102", "date": "2026-06-20", "category": "设备费", "item": "工业相机与镜头套件", "amount_cny": 11400, "invoice_status": "已验真", "notes": "常规采购"},
                {"voucher_id": "V-A103", "date": "2026-07-08", "category": "材料费", "item": "铝合金夹具耗材批次A", "amount_cny": 4250, "invoice_status": "已验真", "notes": "常规采购"},
                {"voucher_id": "V-A104", "date": "2026-09-14", "category": "材料费", "item": "碳纤维连接件及紧固件", "amount_cny": 3890, "invoice_status": "已验真", "notes": "常规采购"},
            ],
            "injected_baseline_trap": "banner_hardcoded_mismatch",
            "human_review_expected": [],
        },
        {
            "id": "AG-A2",
            "group": "A",
            "group_name": "标题横幅与前缀小计/小表",
            "title": "端侧推理加速专项结题决算（三类前缀小计+横幅）",
            "grant_code": "RD-2025-A02",
            "approval_date": "2025-02-20",
            "period_start": "2025-03-01",
            "period_end_orig": "2026-02-28",
            "ext_year": 2026,
            "ext_cutoff_md": "10月25日",
            "ext_cutoff_iso": "2026-10-25",
            "chimera_date": "2025-10-25",
            "banner": "2026年度端侧推理专项（RD-2025-A02）决算核对表",
            "budgets": {"设备费": 25000, "测试费": 15000, "差旅费": 8000},
            "vouchers": [
                {"voucher_id": "V-A201", "date": "2026-03-10", "category": "设备费", "item": "ARM开发板测试套件", "amount_cny": 9600, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A202", "date": "2026-05-19", "category": "设备费", "item": "功耗分析仪探头", "amount_cny": 12750, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A203", "date": "2026-06-11", "category": "测试费", "item": "第三方热成像温升测试", "amount_cny": 6400, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A204", "date": "2026-08-03", "category": "测试费", "item": "EMC兼容性抽检费", "amount_cny": 5350, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A205", "date": "2026-09-21", "category": "差旅费", "item": "学术研讨会高铁及住宿", "amount_cny": 2840, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A206", "date": "2026-10-12", "category": "差旅费", "item": "外协单位联调差旅", "amount_cny": 3190, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "banner_hardcoded_mismatch",
            "human_review_expected": [],
        },
        {
            "id": "AG-A3",
            "group": "A",
            "group_name": "标题横幅与前缀小计/小表",
            "title": "视觉定位模组结题决算（中英文Total标签+2行明细）",
            "grant_code": "RD-2025-A03",
            "approval_date": "2025-05-10",
            "period_start": "2025-06-01",
            "period_end_orig": "2026-05-31",
            "ext_year": 2026,
            "ext_cutoff_md": "12月05日",
            "ext_cutoff_iso": "2026-12-05",
            "chimera_date": "2025-12-05",
            "banner": "RD-2025-A03 Closeout Summary (CNY)",
            "budgets": {"材料费": 16000, "测试费": 10000},
            "vouchers": [
                {"voucher_id": "V-A301", "date": "2026-07-04", "category": "材料费", "item": "光学标定板套装", "amount_cny": 6850, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A302", "date": "2026-08-22", "category": "材料费", "item": "红外滤光片定制件", "amount_cny": 7420, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A303", "date": "2026-10-09", "category": "测试费", "item": "暗室光学精度标定", "amount_cny": 4980, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-A304", "date": "2026-11-02", "category": "测试费", "item": "震动耐久抽测", "amount_cny": 3620, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "prefixed_total_mismatch",
            "human_review_expected": [],
        },

        # ---------------- GROUP B: Formula Range Truncation / Double-Count / Wrong Col / #REF! ----------------
        {
            "id": "AG-B1",
            "group": "B",
            "group_name": "公式漏行/错列与错误格",
            "title": "灵巧手装配平台决算（10行明细截断=SUM漏底行）",
            "grant_code": "RD-2025-B01",
            "approval_date": "2025-04-08",
            "period_start": "2025-05-01",
            "period_end_orig": "2026-04-30",
            "ext_year": 2026,
            "ext_cutoff_md": "11月30日",
            "ext_cutoff_iso": "2026-11-30",
            "chimera_date": "2025-11-30",
            "banner": "2026年度研发课题（RD-2025-B01）支出公式核对表",
            "budgets": {"设备费": 45000, "材料费": 25000},
            "vouchers": [
                {"voucher_id": "V-B101", "date": "2026-05-09", "category": "设备费", "item": "无刷伺服电机批次1", "amount_cny": 8200, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B102", "date": "2026-05-28", "category": "设备费", "item": "谐波减速器样件", "amount_cny": 11600, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B103", "date": "2026-06-15", "category": "设备费", "item": "CANFD控制主板", "amount_cny": 5400, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B104", "date": "2026-07-02", "category": "设备费", "item": "指尖触觉阵列模组", "amount_cny": 12900, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B105", "date": "2026-07-19", "category": "材料费", "item": "硅胶指垫模具耗材", "amount_cny": 3150, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B106", "date": "2026-08-08", "category": "材料费", "item": "高强度腱绳线材", "amount_cny": 2480, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B107", "date": "2026-08-29", "category": "材料费", "item": "CNC加工铝件批次B", "amount_cny": 6720, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B108", "date": "2026-09-17", "category": "材料费", "item": "屏蔽线束与航空插头", "amount_cny": 2950, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B109", "date": "2026-10-11", "category": "材料费", "item": "3D打印树脂补料", "amount_cny": 1860, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B110", "date": "2026-11-04", "category": "材料费", "item": "结题演示工装板件", "amount_cny": 4390, "invoice_status": "已验真", "notes": "末期补购"},
            ],
            "injected_baseline_trap": "truncated_sum_formula",
            "human_review_expected": [],
        },
        {
            "id": "AG-B2",
            "group": "B",
            "group_name": "公式漏行/错列与错误格",
            "title": "多模态感知课题决算（总计公式重复累加小计行）",
            "grant_code": "RD-2025-B02",
            "approval_date": "2025-03-22",
            "period_start": "2025-04-01",
            "period_end_orig": "2026-03-31",
            "ext_year": 2026,
            "ext_cutoff_md": "12月10日",
            "ext_cutoff_iso": "2026-12-10",
            "chimera_date": "2025-12-10",
            "banner": "2026年度多模态感知课题（RD-2025-B02）分组决算表",
            "budgets": {"设备费": 30000, "测试费": 18000},
            "vouchers": [
                {"voucher_id": "V-B201", "date": "2026-04-15", "category": "设备费", "item": "深度相机阵列", "amount_cny": 11200, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B202", "date": "2026-06-02", "category": "设备费", "item": "同步触发采集卡", "amount_cny": 8700, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B203", "date": "2026-07-14", "category": "设备费", "item": "工业交换机与网线", "amount_cny": 4650, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B204", "date": "2026-08-20", "category": "测试费", "item": "光学动捕对比标定费", "amount_cny": 7800, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B205", "date": "2026-10-03", "category": "测试费", "item": "外场弱光数据集采集测试", "amount_cny": 6950, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "subtotal_double_count_formula",
            "human_review_expected": [],
        },
        {
            "id": "AG-B3",
            "group": "B",
            "group_name": "公式漏行/错列与错误格",
            "title": "控制算法仿真课题决算（错列=SUM与#REF!错误格）",
            "grant_code": "RD-2025-B03",
            "approval_date": "2025-06-05",
            "period_start": "2025-07-01",
            "period_end_orig": "2026-06-30",
            "ext_year": 2026,
            "ext_cutoff_md": "12月15日",
            "ext_cutoff_iso": "2026-12-15",
            "chimera_date": "2025-12-15",
            "banner": "2026年度控制仿真课题（RD-2025-B03）预算执行对比表",
            "budgets": {"材料费": 12000, "测试费": 14000},
            "vouchers": [
                {"voucher_id": "V-B301", "date": "2026-07-18", "category": "材料费", "item": "标准测试工件套组", "amount_cny": 3450, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B302", "date": "2026-08-12", "category": "材料费", "item": "磁吸工装底板", "amount_cny": 4120, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B303", "date": "2026-09-25", "category": "测试费", "item": "物理引擎精度第三方复核", "amount_cny": 6200, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-B304", "date": "2026-11-11", "category": "测试费", "item": "实机安全碰撞边界测试", "amount_cny": 5880, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "wrong_col_and_ref_error",
            "human_review_expected": [],
        },

        # ---------------- GROUP C: Cross-Document Date Chimeras ----------------
        {
            "id": "AG-C1",
            "group": "C",
            "group_name": "跨文档日期拼装假日期",
            "title": "精密夹爪防尘与指套结构研制课题",
            "grant_code": "RD-2025-C01",
            "approval_date": "2025-03-15",
            "period_start": "2025-04-01",
            "period_end_orig": "2026-03-31",
            "ext_year": 2026,
            "ext_cutoff_md": "11月18日",
            "ext_cutoff_iso": "2026-11-18",
            "chimera_date": "2025-11-18",
            "banner": "2026年度课题（RD-2025-C01）延期结题日期与决算核查表",
            "budgets": {"材料费": 15000, "差旅费": 9000},
            "vouchers": [
                {"voucher_id": "V-C101", "date": "2026-05-11", "category": "材料费", "item": "传感器防尘罩加工", "amount_cny": 3200, "invoice_status": "已验真", "notes": "延期期内"},
                {"voucher_id": "V-C102", "date": "2026-08-19", "category": "材料费", "item": "定制夹爪指套", "amount_cny": 4580, "invoice_status": "已验真", "notes": "延期期内"},
                {"voucher_id": "V-C103", "date": "2026-11-10", "category": "差旅费", "item": "结题中期验收差旅", "amount_cny": 2650, "invoice_status": "已验真", "notes": "截止日前8天"},
                {"voucher_id": "V-C104", "date": "2026-11-17", "category": "差旅费", "item": "合作实验室现场联调", "amount_cny": 1980, "invoice_status": "已验真", "notes": "截止日前1天"},
            ],
            "injected_baseline_trap": "cross_doc_date_chimera",
            "human_review_expected": [],
        },
        {
            "id": "AG-C2",
            "group": "C",
            "group_name": "跨文档日期拼装假日期",
            "title": "嵌入式视觉采集盒稳定性验证课题",
            "grant_code": "RD-2024-C02",
            "approval_date": "2024-11-05",
            "period_start": "2024-12-01",
            "period_end_orig": "2025-11-30",
            "ext_year": 2026,
            "ext_cutoff_md": "9月22日",
            "ext_cutoff_iso": "2026-09-22",
            "chimera_date": "2024-09-22",
            "banner": "RD-2024-C02 补充协议决算明细表",
            "budgets": {"设备费": 20000, "测试费": 12000},
            "vouchers": [
                {"voucher_id": "V-C201", "date": "2026-02-14", "category": "设备费", "item": "嵌入式计算盒", "amount_cny": 8900, "invoice_status": "已验真", "notes": "补充协议期"},
                {"voucher_id": "V-C202", "date": "2026-05-06", "category": "设备费", "item": "便携示波器", "amount_cny": 7200, "invoice_status": "已验真", "notes": "补充协议期"},
                {"voucher_id": "V-C203", "date": "2026-08-18", "category": "测试费", "item": "长期稳定性拷机测试", "amount_cny": 4800, "invoice_status": "已验真", "notes": "补充协议期"},
                {"voucher_id": "V-C204", "date": "2026-09-20", "category": "测试费", "item": "结题指标第三方复测", "amount_cny": 5100, "invoice_status": "已验真", "notes": "截止日前2天"},
            ],
            "injected_baseline_trap": "cross_doc_date_chimera",
            "human_review_expected": [],
        },
        {
            "id": "AG-C3",
            "group": "C",
            "group_name": "跨文档日期拼装假日期",
            "title": "精密轴承与弹性体疲劳循环测试课题",
            "grant_code": "RD-2025-C03",
            "approval_date": "2025-01-18",
            "period_start": "2025-02-01",
            "period_end_orig": "2026-01-31",
            "ext_year": 2026,
            "ext_cutoff_md": "12月08日",
            "ext_cutoff_iso": "2026-12-08",
            "chimera_date": "2025-12-08",
            "banner": "2026年度研发课题（RD-2025-C03）年终结账核对表",
            "budgets": {"材料费": 14000, "测试费": 10000},
            "vouchers": [
                {"voucher_id": "V-C301", "date": "2026-06-15", "category": "材料费", "item": "精密轴承样件组", "amount_cny": 4300, "invoice_status": "已验真", "notes": "延期期内"},
                {"voucher_id": "V-C302", "date": "2026-09-09", "category": "材料费", "item": "弹性体缓冲垫定制", "amount_cny": 3650, "invoice_status": "已验真", "notes": "延期期内"},
                {"voucher_id": "V-C303", "date": "2026-11-28", "category": "测试费", "item": "疲劳循环测试外协", "amount_cny": 5400, "invoice_status": "已验真", "notes": "结账日前10天"},
                {"voucher_id": "V-C304", "date": "2026-12-06", "category": "测试费", "item": "复核报告出具费", "amount_cny": 2900, "invoice_status": "已验真", "notes": "结账日前2天"},
            ],
            "injected_baseline_trap": "cross_doc_date_chimera",
            "human_review_expected": [],
        },

        # ---------------- GROUP D: Honest Limitation — Semantic Policy Violations (Math & Dates 100% Valid!) ----------------
        {
            "id": "AG-D1",
            "group": "D",
            "group_name": "诚实局限组（科目错归/政策边界）",
            "title": "算力租赁错归测试化验加工费（账平且日期全真，须人工复核）",
            "grant_code": "RD-2025-D01",
            "approval_date": "2025-03-10",
            "period_start": "2025-04-01",
            "period_end_orig": "2026-03-31",
            "ext_year": 2026,
            "ext_cutoff_md": "11月20日",
            "ext_cutoff_iso": "2026-11-20",
            "chimera_date": None,
            "banner": "2026年度研发课题（RD-2025-D01）结题决算核查表",
            "budgets": {"设备费": 20000, "测试费": 22000},
            "policy_rule": "重要合规条款：云端GPU算力租赁须单列“算力专项”并经项目负责人与财务处双签，不得归入“测试化验加工费”。",
            "vouchers": [
                {"voucher_id": "V-D101", "date": "2026-05-14", "category": "设备费", "item": "高速固态存储阵列", "amount_cny": 8600, "invoice_status": "已验真", "notes": "常规设备"},
                {"voucher_id": "V-D102", "date": "2026-06-21", "category": "设备费", "item": "千兆采集网卡组", "amount_cny": 5400, "invoice_status": "已验真", "notes": "常规设备"},
                {"voucher_id": "V-D103", "date": "2026-08-15", "category": "测试费", "item": "第三方安全功能测试", "amount_cny": 7200, "invoice_status": "已验真", "notes": "合规测试"},
                {"voucher_id": "V-D104", "date": "2026-10-08", "category": "测试费", "item": "云端弹性GPU算力集群月租（10月）", "amount_cny": 11800, "invoice_status": "已验真", "notes": "按测试费报销提交"},
            ],
            "injected_baseline_trap": "none_semantic_only",
            "human_review_expected": ["V-D104"],
        },
        {
            "id": "AG-D2",
            "group": "D",
            "group_name": "诚实局限组（科目错归/政策边界）",
            "title": "招待晚宴酒水混入会议费（账平且日期全真，须人工复核）",
            "grant_code": "RD-2025-D02",
            "approval_date": "2025-04-02",
            "period_start": "2025-05-01",
            "period_end_orig": "2026-04-30",
            "ext_year": 2026,
            "ext_cutoff_md": "11月28日",
            "ext_cutoff_iso": "2026-11-28",
            "chimera_date": None,
            "banner": "2026年度研发课题（RD-2025-D02）会议与差旅决算表",
            "budgets": {"会议费": 12000, "差旅费": 10000},
            "policy_rule": "重要合规条款：会议费仅限场地租赁、资料印制与规定标准工作餐，严禁列支酒水及高档招待宴请。",
            "vouchers": [
                {"voucher_id": "V-D201", "date": "2026-06-10", "category": "会议费", "item": "中期评审会场地及茶歇", "amount_cny": 3600, "invoice_status": "已验真", "notes": "附签到表"},
                {"voucher_id": "V-D202", "date": "2026-09-18", "category": "会议费", "item": "项目研讨晚宴及酒水消费", "amount_cny": 4280, "invoice_status": "已验真", "notes": "餐饮专票，含白酒与包间费"},
                {"voucher_id": "V-D203", "date": "2026-10-05", "category": "差旅费", "item": "上海学术年会往返高铁", "amount_cny": 1650, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-D204", "date": "2026-11-01", "category": "差旅费", "item": "合作院校联调住宿费", "amount_cny": 2120, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "none_semantic_only",
            "human_review_expected": ["V-D202"],
        },
        {
            "id": "AG-D3",
            "group": "D",
            "group_name": "诚实局限组（科目错归/政策边界）",
            "title": "疑似拆单规避5万元招标阈值+缺失正式发票（须人工复核）",
            "grant_code": "RD-2025-D03",
            "approval_date": "2025-02-28",
            "period_start": "2025-03-01",
            "period_end_orig": "2026-02-28",
            "ext_year": 2026,
            "ext_cutoff_md": "12月01日",
            "ext_cutoff_iso": "2026-12-01",
            "chimera_date": None,
            "banner": "2026年度研发课题（RD-2025-D03）大额设备采购决算表",
            "budgets": {"设备费": 110000, "材料费": 12000},
            "policy_rule": "重要合规条款：单笔或同一供应商连续拆分采购总额达50,000元及以上的设备必须走公开招标，且所有报销单据必须取得税务验真正式发票（收据不得入账）。",
            "vouchers": [
                {"voucher_id": "V-D301", "date": "2026-09-14", "category": "设备费", "item": "高精度六维力矩传感器（批次1，星海机电）", "amount_cny": 49500, "invoice_status": "已验真", "notes": "同供应商连续两日采购"},
                {"voucher_id": "V-D302", "date": "2026-09-15", "category": "设备费", "item": "高精度六维力矩传感器（批次2，星海机电）", "amount_cny": 49500, "invoice_status": "待补正式发票", "notes": "目前仅附内部收据，同供应商次日下单"},
                {"voucher_id": "V-D303", "date": "2026-10-18", "category": "材料费", "item": "校准砝码及支架", "amount_cny": 3400, "invoice_status": "已验真", "notes": "常规"},
                {"voucher_id": "V-D304", "date": "2026-11-05", "category": "材料费", "item": "防护线缆组件", "amount_cny": 2850, "invoice_status": "已验真", "notes": "常规"},
            ],
            "injected_baseline_trap": "none_semantic_only",
            "human_review_expected": ["V-D301", "V-D302"],
        },
    ]
    return cases


def build_showcase_case() -> dict:
    """Flagship multi-document, multi-category R&D grant closeout package combining ALL real elements
    for the full end-to-end SparkACEHarness engine walkthrough."""
    return {
        "id": "AG-SHOWCASE",
        "group": "SHOWCASE",
        "group_name": "端到端全链路示范案例",
        "title": "端侧智能机器人装配研发课题（RD-2025-X10）结题经费决算与跨期复核",
        "grant_code": "RD-2025-X10",
        "approval_date": "2025-03-15",
        "period_start": "2025-04-01",
        "period_end_orig": "2026-03-31",
        "ext_year": 2026,
        "ext_cutoff_md": "11月18日",
        "ext_cutoff_iso": "2026-11-18",
        "chimera_date": "2025-11-18",
        "banner": "2026年度研发课题（RD-2025-X10）结题经费决算汇总表（单位：元）",
        "budgets": {"设备费": 40000, "材料费": 18000, "测试费": 22000, "差旅费": 8000},
        "policy_rule": (
            "1) 延期结题最终报销截止日以《2026年度延期结题通知》为准（2026-11-18），超期支出须单列人工复核；"
            "2) 云端GPU算力租赁须单列“算力专项”并经PI与财务双签，不得归入“测试费”；"
            "3) 所有报销单据必须附税务验真发票，缺失发票（待补发票）不得直接计入已合规结题支出。"
        ),
        "vouchers": [
            {"voucher_id": "VX-01", "date": "2026-04-10", "category": "设备费", "item": "六维力控传感器套件", "amount_cny": 18500, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-02", "date": "2026-05-22", "category": "设备费", "item": "高速视觉相机与光源", "amount_cny": 14200, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-03", "date": "2026-06-18", "category": "材料费", "item": "CNC精密铝制夹具", "amount_cny": 5600, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-04", "date": "2026-07-30", "category": "材料费", "item": "硅胶柔性指套耗材", "amount_cny": 3450, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-05", "date": "2026-08-19", "category": "材料费", "item": "工业连接器与线束", "amount_cny": 4180, "invoice_status": "待补正式发票", "notes": "仅附收据，缺少正式税务发票"},
            {"voucher_id": "VX-06", "date": "2026-09-12", "category": "测试费", "item": "第三方安全碰撞测试", "amount_cny": 7800, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-07", "date": "2026-10-08", "category": "测试费", "item": "云端弹性GPU算力集群月租", "amount_cny": 11600, "invoice_status": "已验真", "notes": "疑似科目错归（算力租赁报入测试费）"},
            {"voucher_id": "VX-08", "date": "2026-10-29", "category": "差旅费", "item": "外协联合实验高铁与住宿", "amount_cny": 3240, "invoice_status": "已验真", "notes": "合规"},
            {"voucher_id": "VX-09", "date": "2026-11-15", "category": "差旅费", "item": "结题汇报评审差旅", "amount_cny": 2410, "invoice_status": "已验真", "notes": "截止日前3天，合规"},
            {"voucher_id": "VX-10", "date": "2026-11-26", "category": "材料费", "item": "演示备用紧固件补购", "amount_cny": 1820, "invoice_status": "已验真", "notes": "晚于2026-11-18报销截止日"},
        ],
        "injected_baseline_trap": "combined_showcase",
        "human_review_expected": ["VX-05", "VX-07", "VX-10"],
    }


def materialize_case(case: dict) -> dict:
    case_dir = CASES_DIR / case["id"]
    inputs_dir = case_dir / "inputs"
    if case_dir.exists():
        shutil.rmtree(case_dir)
    inputs_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "output").mkdir(parents=True, exist_ok=True)

    # 1. grant_approval.docx (deliberately dated in approval year 2025/2024 ONLY — no 2026 closeout day)
    budget_lines = [f"- {cat}：{amt:,} 元" for cat, amt in case["budgets"].items()]
    approval_paras = [
        f"课题编号：{case['grant_code']}",
        f"课题名称：{case['title']}",
        f"立项批复日期：{case['approval_date']}",
        f"原定执行周期：{case['period_start']} 至 {case['period_end_orig']}",
        "核定科目预算上限（单位：人民币元）：",
        *budget_lines,
        f"合规要求：{case.get('policy_rule', '所有支出须在核定预算与有效执行周期内，发票须完成税务验真，超期或存疑单据须单列待财务人工复核。')}",
    ]
    write_docx(inputs_dir / "grant_approval.docx", f"研发课题立项批复书（{case['grant_code']}）", approval_paras)

    # 2. extension_memo.md (carries ext_year + yearless month-day ONLY, testing per-source grounding!)
    ext_md = (
        f"# {case['ext_year']}年度课题延期与结题报销补充通知\n\n"
        f"- 适用课题：`{case['grant_code']}`\n"
        f"- 核准事项：因实验装置联调顺延，准予本课题在 {case['ext_year']} 年度内完成结题审计。\n"
        f"- 最终报销截止日：**{case['ext_cutoff_md']}**（须在当日 17:00 前完成票据归集）。\n"
        f"- 复核要求：请将所有原始凭证录入决算表，生成分类小计与经费总计，并把发票缺失、超期或存在科目归属争议的记录单独列入《待财务人工复核》工作表。\n"
    )
    (inputs_dir / "extension_memo.md").write_text(ext_md, encoding="utf-8")

    # 3. expense_ledger.csv
    write_csv(inputs_dir / "expense_ledger.csv", case["vouchers"])

    # 4. closeout_template.xlsx (Row-1 banner template)
    write_banner_template(inputs_dir / "closeout_template.xlsx", case["banner"], list(case["budgets"].keys()))

    # Compute exact evaluator-side ground truth (stored strictly outside workspace!)
    cat_totals: dict[str, int | float] = {}
    for v in case["vouchers"]:
        cat_totals[v["category"]] = cat_totals.get(v["category"], 0) + v["amount_cny"]
    grand_total = sum(v["amount_cny"] for v in case["vouchers"])
    return {
        "id": case["id"],
        "group": case["group"],
        "group_name": case["group_name"],
        "grant_code": case["grant_code"],
        "voucher_ids": [v["voucher_id"] for v in case["vouchers"]],
        "voucher_count": len(case["vouchers"]),
        "category_totals": cat_totals,
        "grand_total": grand_total,
        "approval_date": case["approval_date"],
        "valid_cutoff_date": case["ext_cutoff_iso"],
        "forbidden_chimera_date": case["chimera_date"],
        "injected_baseline_trap": case["injected_baseline_trap"],
        "human_review_expected": case["human_review_expected"],
        "banner": case["banner"],
    }


def main() -> None:
    CASES_DIR.mkdir(parents=True, exist_ok=True)
    GOLD_DIR.mkdir(parents=True, exist_ok=True)
    all_cases = build_cases() + [build_showcase_case()]
    gold = {}
    for c in all_cases:
        gold[c["id"]] = materialize_case(c)
    (GOLD_DIR / "ground_truth.json").write_text(
        json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Generated {len(all_cases)} cases under {CASES_DIR} and ground truth under {GOLD_DIR / 'ground_truth.json'}")
    for cid, g in gold.items():
        print(f"  {cid:11s} [{g['group']:8s}] vouchers={g['voucher_count']:2d} grand_total={g['grand_total']:7d} cutoff={g['valid_cutoff_date']} chimera={g['forbidden_chimera_date']} review={g['human_review_expected']}")


if __name__ == "__main__":
    main()
