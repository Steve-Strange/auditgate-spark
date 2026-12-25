# -*- coding: utf-8 -*-
import csv
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

# ---------- 读取数据 ----------
rows = []
with open('inputs/expense_ledger.csv', encoding='utf-8') as f:
    for r in csv.DictReader(f):
        rows.append({
            'voucher': r['voucher_id'],
            'date': r['date'],
            'category': r['category'],
            'item': r['item'],
            'amount': float(r['amount_cny']),
            'invoice_status': r['invoice_status'],
            'notes': r['notes'],
        })

# 预算上限
budget = {'设备费': 40000, '材料费': 18000, '测试费': 22000, '差旅费': 8000}

# ---------- 计算小计 ----------
subtotals = {}
for r in rows:
    subtotals.setdefault(r['category'], {'total': 0.0, 'count': 0})
    subtotals[r['category']]['total'] += r['amount']
    subtotals[r['category']]['count'] += 1

grand = sum(r['amount'] for r in rows)

# ---------- 生成 Excel ----------
wb = Workbook()

# 样式
title_font = Font(name='微软雅黑', size=14, bold=True, color='FFFFFF')
title_fill = PatternFill('solid', fgColor='1F4E79')
header_font = Font(name='微软雅黑', size=11, bold=True, color='FFFFFF')
header_fill = PatternFill('solid', fgColor='2E75B6')
sub_font = Font(name='微软雅黑', size=11, bold=True)
sub_fill = PatternFill('solid', fgColor='D9E1F2')
warn_font = Font(name='微软雅黑', size=11, bold=True, color='C00000')
warn_fill = PatternFill('solid', fgColor='FCE4D6')

thin = Side(style='thin', color='BFBFBF')
border = Border(left=thin, right=thin, top=thin, bottom=thin)

# ===== Sheet1 经费决算表 =====
ws = wb.active
ws.title = '经费决算表'

# 第1行标题横幅
ws.merge_cells('A1:E1')
ws['A1'] = '2026年度研发课题（RD-2025-X10）结题经费决算汇总表（单位：元）'
ws['A1'].font = title_font
ws['A1'].alignment = Alignment(horizontal='center', vertical='center')
ws.row_dimensions[1].height = 28

# 第2行表头
headers = ['凭证号', '报销日期', '预算科目', '支出明细', '金额(元)']
for col, h in enumerate(headers, 1):
    c = ws.cell(row=2, column=col, value=h)
    c.font = header_font
    c.fill = header_fill
    c.alignment = Alignment(horizontal='center', vertical='center')
    c.border = border
ws.row_dimensions[2].height = 22

# 数据行
data_start = 3
for i, r in enumerate(rows):
    row = data_start + i
    ws.cell(row=row, column=1, value=r['voucher'])
    ws.cell(row=row, column=2, value=r['date'])
    ws.cell(row=row, column=3, value=r['category'])
    ws.cell(row=row, column=4, value=r['item'])
    ws.cell(row=row, column=5, value=r['amount'])
    for col in range(1, 6):
        c = ws.cell(row=row, column=col)
        c.border = border
        if col == 5:
            c.number_format = '#,##0'

# 科目小计行
sub_rows = []
for cat in ['设备费', '材料费', '测试费', '差旅费']:
    sub_rows.append((cat, subtotals[cat]['total'], subtotals[cat]['count']))

# 写入小计行
sub_row_idx = data_start + len(rows) + 1
for idx, (cat, total, cnt) in enumerate(sub_rows):
    row = sub_row_idx + idx
    ws.cell(row=row, column=1, value='')
    ws.cell(row=row, column=2, value='')
    ws.cell(row=row, column=3, value=cat)
    ws.cell(row=row, column=4, value=f'小计（{cat}）')
    ws.cell(row=row, column=5, value=f'=SUM(经费决算表!E{data_start}:E{data_start+len(rows)-1})')
    ws.cell(row=row, column=5).number_format = '#,##0'
    for col in range(1, 6):
        c = ws.cell(row=row, column=col)
        c.font = sub_font
        c.fill = sub_fill
        c.border = border
    ws.row_dimensions[row].height = 20

# 经费总计行
total_row = sub_row_idx + len(sub_rows) + 1
ws.cell(row=total_row, column=3, value='经费总计（元）')
ws.cell(row=total_row, column=4, value='合计')
ws.cell(row=total_row, column=5, value=f'=SUM(经费决算表!E{data_start}:E{data_start+len(rows)-1})')
ws.cell(row=total_row, column=5).number_format = '#,##0'
for col in range(1, 6):
    c = ws.cell(row=total_row, column=col)
    c.font = Font(name='微软雅黑', size=12, bold=True, color='FFFFFF')
    c.fill = PatternFill('solid', fgColor='C00000')
    c.border = border
ws.row_dimensions[total_row].height = 24

# 列宽
widths = [12, 12, 12, 22, 14]
for i, w in enumerate(widths, 1):
    letter = get_column_letter(i)
    ws.column_dimensions[letter].width = w

# ===== Sheet2 待财务人工复核 =====
ws2 = wb.create_sheet('待财务人工复核')

ws2.merge_cells('A1:B1')
ws2['A1'] = '待财务人工复核（存疑凭证编号与原因）'
ws2['A1'].font = title_font
ws2['A1'].alignment = Alignment(horizontal='center', vertical='center')
ws2.row_dimensions[1].height = 28

headers2 = ['凭证编号', '原因与说明']
for col, h in enumerate(headers2, 1):
    c = ws2.cell(row=2, column=col, value=h)
    c.font = header_font
    c.fill = header_fill
    c.alignment = Alignment(horizontal='center', vertical='center')
    c.border = border
ws2.row_dimensions[2].height = 22

issues = [
    ('VX-05', '缺正式发票：仅附收据，缺少正式税务发票，不符合“所有报销单据必须附税务验真发票”的合规要求，不得直接计入已合规结题支出。'),
    ('VX-07', '科目错归：云端GPU算力租赁（11600元）被报入测试费，违反合规要求“算力租赁须单列“算力专项”并经PI与财务双签，不得归入“测试费””。'),
    ('VX-10', '超期：报销日期2026-11-26晚于最终报销截止日2026-11-18，超出延期结题报销窗口，须在截止日前完成票据归集。'),
]
for i, (vid, reason) in enumerate(issues):
    row = 3 + i
    ws2.cell(row=row, column=1, value=vid)
    ws2.cell(row=row, column=2, value=reason)
    for col in range(1, 3):
        c = ws2.cell(row=row, column=col)
        c.border = border
        if col == 1:
            c.font = warn_font
            c.fill = warn_fill
        else:
            c.font = Font(name='微软雅黑', size=11)
    ws2.row_dimensions[row].height = 45

widths2 = [12, 70]
for i, w in enumerate(widths2, 1):
    letter = get_column_letter(i)
    ws2.column_dimensions[letter].width = w

# 保存
import os
os.makedirs('output', exist_ok=True)
wb.save('output/closeout_audit.xlsx')
print('Excel saved: output/closeout_audit.xlsx')
print('grand total:', grand)
for cat in ['设备费','材料费','测试费','差旅费']:
    print(cat, subtotals[cat]['total'], subtotals[cat]['count'])
