import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { zipSync, strToU8 } from 'fflate'
import {
  createDateEvidence,
  extractDates,
  recordDateEvidence,
  spreadsheetArithmeticProblem,
  ungroundedDateProblem,
} from '../src/policy/delivery-check.js'
import { DELIVERY_GATE_TYPE, DELIVERY_UNRESOLVED_TYPE, registerDeliveryGate } from '../src/extension/delivery-gate.js'

function colName(idx) {
  let n = idx + 1, s = ''
  while (n > 0) { const rem = (n - 1) % 26; s = String.fromCharCode(65 + rem) + s; n = Math.floor((n - 1) / 26) }
  return s
}

function escapeXml(str) {
  return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

/** Builds a valid minimal .xlsx workbook in memory (no external deps) for deterministic unit tests. */
function makeXlsx(sheets) {
  const shared = []
  const sharedIdx = text => {
    const existing = shared.indexOf(text)
    if (existing >= 0) return existing
    shared.push(text)
    return shared.length - 1
  }
  const files = {}
  const sheetEntries = []
  const relEntries = []
  sheets.forEach((sheet, i) => {
    const sid = i + 1
    const rid = `rId${sid}`
    sheetEntries.push(`<sheet name="${escapeXml(sheet.name)}" sheetId="${sid}" r:id="${rid}"/>`)
    relEntries.push(`<Relationship Id="${rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${sid}.xml"/>`)
    const rowXml = sheet.rows.map((row, rIdx) => {
      const rNum = row.rowNum ?? (rIdx + 1)
      const cells = Array.isArray(row) ? row : row.cells
      const cellXml = cells.map((val, cIdx) => {
        if (val === null || val === undefined) return ''
        const ref = `${colName(cIdx)}${rNum}`
        if (typeof val === 'object' && val.error) {
          return `<c r="${ref}" t="e">${val.formula ? `<f>${escapeXml(val.formula.replace(/^=/, ''))}</f>` : ''}<v>${escapeXml(val.error)}</v></c>`
        }
        if (typeof val === 'object' && val.formula !== undefined) {
          const vPart = val.cached !== undefined ? `<v>${val.cached}</v>` : ''
          return `<c r="${ref}"><f>${escapeXml(val.formula.replace(/^=/, ''))}</f>${vPart}</c>`
        }
        if (typeof val === 'number') return `<c r="${ref}"><v>${val}</v></c>`
        return `<c r="${ref}" t="s"><v>${sharedIdx(String(val))}</v></c>`
      }).join('')
      return `<row r="${rNum}">${cellXml}</row>`
    }).join('')
    files[`xl/worksheets/sheet${sid}.xml`] = strToU8(
      `<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${rowXml}</sheetData></worksheet>`
    )
  })
  files['xl/workbook.xml'] = strToU8(
    `<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>${sheetEntries.join('')}</sheets></workbook>`
  )
  files['xl/_rels/workbook.xml.rels'] = strToU8(
    `<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${relEntries.join('')}</Relationships>`
  )
  files['xl/sharedStrings.xml'] = strToU8(
    `<?xml version="1.0" encoding="UTF-8"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">${shared.map(s => `<si><t>${escapeXml(s)}</t></si>`).join('')}</sst>`
  )
  return Buffer.from(zipSync(files))
}

async function withTempXlsx(sheets, fn) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'auditgate-test-'))
  const file = path.join(dir, 'closeout.xlsx')
  try {
    await fs.writeFile(file, makeXlsx(sheets))
    return await fn(file, dir)
  } finally {
    await fs.rm(dir, { recursive: true, force: true })
  }
}

test('AuditGate catches wrong hardcoded total below a Row-1 title banner and prefixed subtotal label', async () => {
  await withTempXlsx([{
    name: '经费决算表',
    rows: [
      ['2026 年度研发课题经费决算表（单位：元）'],
      ['科目', '预算金额', '实际支出'],
      ['服务器采购', 10000, 9500],
      ['传感器套件', 5000, 4800],
      ['设备费小计', 15000, 13000], // wrong: 9500 + 4800 = 14300
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem, 'expected mismatch to be detected below title banner')
    assert.match(problem, /13000/)
    assert.match(problem, /14300/)
  })
})

test('AuditGate catches truncated =SUM() formula range that omits trailing detail rows', async () => {
  await withTempXlsx([{
    name: '支出明细',
    rows: [
      ['2026 研发决算明细'],
      ['单号', '科目', '金额(元)'],
      ['EXP-01', '材料费', 1000],
      ['EXP-02', '材料费', 2000],
      ['EXP-03', '材料费', 3000],
      ['EXP-04', '材料费', 4000],
      ['合计（元）', '', { formula: '=SUM(C3:C5)' }], // omits row 6 (EXP-04 = 4000)
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem, 'expected truncated SUM range to be flagged')
    assert.match(problem, /omits detail row\(s\) 6/)
    assert.match(problem, /C3:C6/)
  })
})

test('AuditGate catches wrong-column =SUM() and circular =SUM() references', async () => {
  await withTempXlsx([{
    name: '预算对比',
    rows: [
      ['项目', '预算', '支出'],
      ['A', 100, 80],
      ['B', 200, 190],
      ['总计', { formula: '=SUM(B2:B3)' }, { formula: '=SUM(B2:B3)' }], // col C sums col B!
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem)
    assert.match(problem, /references B2:B3 instead of column C/)
  })

  await withTempXlsx([{
    name: '循环引用',
    rows: [
      ['项目', '金额'],
      ['A', 100],
      ['B', 200],
      ['总计', { formula: '=SUM(B2:B4)' }],
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem)
    assert.match(problem, /circular reference/)
  })
})

test('AuditGate catches Excel formula error cells (#REF!, #NAME?, #DIV/0!) without LibreOffice', async () => {
  await withTempXlsx([{
    name: '汇总',
    rows: [
      ['科目', '支出'],
      ['设备费', 1000],
      ['材料费', 2000],
      ['总计', { formula: '=SUM(#REF!)', error: '#REF!' }],
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem)
    assert.match(problem, /#REF!/)
  })
})

test('AuditGate catches subtotal double-counting in grand total and allows clean subtotal sums', async () => {
  // Double-counting: grand total sums rows 2..7 including subtotals at rows 4 and 7
  await withTempXlsx([{
    name: '分组决算',
    rows: [
      ['项目', '金额'],
      ['设备A', 100],
      ['设备B', 200],
      ['设备费小计', { formula: '=SUM(B2:B3)' }],
      ['材料A', 50],
      ['材料B', 60],
      ['材料费小计', { formula: '=SUM(B5:B6)' }],
      ['总计', { formula: '=SUM(B2:B7)' }], // double counts B4 and B7!
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem)
    assert.match(problem, /double-counts subtotal row/)
  })

  // Clean grand total summing subtotals with empty <v></v> (openpyxl uncached formula serialization) -> MUST PASS!
  await withTempXlsx([{
    name: '分组决算',
    rows: [
      ['2026 课题经费决算表'],
      ['项目', '金额'],
      ['设备A', 100],
      ['设备B', 200],
      ['设备费小计', { formula: '=SUM(B3:B4)', cached: '' }],
      ['材料A', 50],
      ['材料B', 60],
      ['材料费小计', { formula: '=SUM(B6:B7)', cached: '' }],
      ['经费总计（元）', { formula: '=SUM(B5,B8)', cached: '' }],
    ],
  }], file => {
    assert.equal(spreadsheetArithmeticProblem(file), null)
  })
})

test('AuditGate catches cross-document date chimera while allowing same-document year + month-day', async () => {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'auditgate-dates-'))
  try {
    const ev = createDateEvidence()
    recordDateEvidence(ev, '课题 RD-2025-C01 立项批复日期：2025年3月15日，周期起始 2025-04-01。', 'inputs/grant_approval.docx')
    recordDateEvidence(ev, '2026年度课题延期通知（适用课题：RD-2025-C01）：最终报销截止 11月18日。', 'inputs/extension_memo.md')

    // Identifier RD-2025-C01 in extension_memo.md must NOT pollute extension_memo's calendar years with 2025!
    assert.equal(ev.bySource.get('inputs/extension_memo.md').years.has(2025), false)
    assert.equal(ev.bySource.get('inputs/extension_memo.md').years.has(2026), true)

    // Valid same-doc combination: 2026 + 11月18日 both appear in extension_memo.md
    const ok = path.join(dir, 'ok.md')
    await fs.writeFile(ok, '报销截止日期：2026-11-18，立项日期：2025-03-15')
    assert.equal(ungroundedDateProblem(ok, ev, new Date('2026-12-25T12:00:00Z')), null)

    // Invalid cross-doc chimera: 2025 (from grant_approval.docx) + 11-18 (from extension_memo.md)
    const bad = path.join(dir, 'bad.md')
    await fs.writeFile(bad, '报销截止日期：2025-11-18')
    const problem = ungroundedDateProblem(bad, ev, new Date('2026-12-25T12:00:00Z'))
    assert.ok(problem, 'expected cross-doc date chimera 2025-11-18 to be flagged')
    assert.match(problem, /2025-11-18/)
    assert.match(problem, /cross-doc chimera/)

    // Legacy caller compatibility (flat extractDates without bySource)
    const legacy = extractDates('2025-03-15 and 11月18日')
    assert.equal(ungroundedDateProblem(bad, legacy, new Date('2026-12-25T12:00:00Z')), null)
  } finally {
    await fs.rm(dir, { recursive: true, force: true })
  }
})

test('DeliveryGate re-flags an unresolved identical defect on attempt 2 and emits unresolved notice after MAX_CORRECTIONS', async () => {
  await withTempXlsx([{
    name: '决算',
    rows: [
      ['2026 决算汇总'],
      ['项目', '金额'],
      ['A', 100],
      ['B', 200],
      ['合计', 999],
    ],
  }], (file, dir) => {
    const handlers = new Map()
    const kernel = {
      on(name, fn) { handlers.set(name, fn) },
      getActiveTools: () => ['artifact'],
    }
    let unresolvedPayload = null
    registerDeliveryGate(kernel, { cwd: () => dir, onUnresolved: findings => { unresolvedPayload = findings } })

    handlers.get('input')({ source: 'user', text: '生成 closeout.xlsx' })
    handlers.get('tool_execution_start')({ toolCallId: 'c1', toolName: 'artifact', args: { paths: ['closeout.xlsx'] } })
    handlers.get('tool_execution_end')({ toolCallId: 'c1', isError: false })

    // Attempt 1: flags mismatch and asks kernel to continue
    const r1 = handlers.get('agent_before_settle')({ outcome: 'done', entries: [] })
    assert.equal(r1?.continue, true)
    assert.equal(r1.entries[0].customType, DELIVERY_GATE_TYPE)
    assert.match(r1.entries[0].content, /999/)

    // Model fails to fix file; Attempt 2 MUST still flag (not silently settle!)
    const r2 = handlers.get('agent_before_settle')({ outcome: 'done', entries: [] })
    assert.equal(r2?.continue, true)
    assert.match(r2.entries[0].content, /Still unresolved on disk/)

    // Model still fails after MAX_CORRECTIONS=2; settles with explicit unresolved notice!
    const r3 = handlers.get('agent_before_settle')({ outcome: 'done', entries: [] })
    assert.equal(r3?.continue, false)
    assert.equal(r3.entries[0].customType, DELIVERY_UNRESOLVED_TYPE)
    assert.ok(unresolvedPayload && unresolvedPayload.length === 1)
  })
})

test('AuditGate catches stacked category subtotals in Col C/D that all copy the same full-table =SUM(Sheet!E3:E12)', async () => {
  await withTempXlsx([{
    name: '经费决算表',
    rows: [
      ['2026年度研发课题经费决算汇总表'],
      ['凭证号', '报销日期', '预算科目', '支出明细', '金额(元)'],
      ['VX-01', '2026-04-10', '设备费', '传感器', 18500],
      ['VX-02', '2026-05-22', '设备费', '相机', 14200],
      ['VX-03', '2026-06-18', '材料费', '夹具', 5600],
      [null, null, '设备费', '小计（设备费）', { formula: '=SUM(经费决算表!E3:E5)', cached: '' }],
      [null, null, '材料费', '小计（材料费）', { formula: '=SUM(经费决算表!E3:E5)', cached: '' }],
      [null, null, '经费总计（元）', '合计', { formula: '=SUM(经费决算表!E3:E5)', cached: '' }],
    ],
  }], file => {
    const problem = spreadsheetArithmeticProblem(file)
    assert.ok(problem, 'expected duplicated full-table subtotal SUM formulas to be flagged')
    assert.match(problem, /duplicates the exact same SUM range/)
  })
})
