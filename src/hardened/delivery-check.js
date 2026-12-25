// Deterministic hand-in checks for edge runs, read from the files on disk rather than from what
// the model says. Bees (3-4B local models) refuses empty deliverables at hand-in and found that
// prompts alone do not bind small models; Mingbird's completion gate added +0.10. In the ten-case
// run HR-01 delivered a workbook with an empty sheet and several runs generated files without
// publishing them. Each check names the file and the next action.
//
// AuditGate hardening (backward-compatible with SparkACEHarness v0.1.0):
//   1. Dynamic header-row detection (title-banner rows no longer disable arithmetic checks).
//   2. Formula error cells (#REF!, #NAME?, #VALUE!, #DIV/0!, #N/A, #NUM!) and =SUM()/=SUBTOTAL()
//      range-coverage / wrong-column / circular / subtotal-double-count checks without LibreOffice.
//   3. Prefixed/suffixed subtotal & grand-total labels and 2-row sub-tables.
//   4. Per-source date evidence scoping to catch cross-document date chimeras while preserving
//      legacy extractDates() / ungroundedDateProblem() callers.
import fs from 'node:fs'
import path from 'node:path'
import { unzipSync, strFromU8 } from 'fflate'

export const DELIVERABLE_EXTENSIONS = new Set(['.docx', '.xlsx', '.pptx', '.pdf', '.md', '.csv'])
const MAIN_PART = { '.docx': 'word/document.xml', '.xlsx': 'xl/workbook.xml', '.pptx': 'ppt/presentation.xml' }
const SKIP_DIRECTORIES = new Set(['node_modules', '__pycache__'])
const SCAN_LIMIT = 3000

function officeParts(file, wanted) {
  return unzipSync(Buffer.isBuffer(file) ? file : fs.readFileSync(file), { filter: entry => wanted(entry.name) })
}

function sheetRows(file) {
  const parts = officeParts(file, name => name === 'xl/workbook.xml' || name === 'xl/_rels/workbook.xml.rels' || /^xl\/worksheets\/[^/]+\.xml$/.test(name))
  const workbook = strFromU8(parts['xl/workbook.xml'])
  const rels = strFromU8(parts['xl/_rels/workbook.xml.rels'] || new Uint8Array())
  // Attribute order differs between writers (openpyxl puts Target before Id), so read each one.
  const attribute = (tag, name) => tag.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1]
  const targets = Object.fromEntries((rels.match(/<Relationship\b[^>]*>/g) || []).map(tag => [attribute(tag, 'Id'), (attribute(tag, 'Target') || '').replace(/^\/?(xl\/)?/, 'xl/')]))
  return (workbook.match(/<sheet\b[^>]*>/g) || []).map(tag => [attribute(tag, 'name'), attribute(tag, 'r:id')]).flatMap(([name, id]) => {
    const sheet = parts[targets[id]]
    if (!sheet) return []
    return [{ name, rows: (strFromU8(sheet).match(/<row\b/g) || []).length }]
  })
}

// Unfilled script templates in a delivered text (QA-02 handed in {total_comp} and
// {overall_rate:.4f}): a snake_case name, a name with a format spec, or a call in braces. Braces
// in formulas such as {x} or {aₙ} do not match.
const TEMPLATE = /\{(?:[a-z][a-z0-9]*(?:_[a-z0-9]+)+|[a-z_]\w*:[^{}\n]+|[a-z_]\w*\([^{}\n]*\))\}/g
const MONTHS = { jan: 1, january: 1, feb: 2, february: 2, mar: 3, march: 3, apr: 4, april: 4, may: 5, jun: 6, june: 6, jul: 7, july: 7, aug: 8, august: 8, sep: 9, sept: 9, september: 9, oct: 10, october: 10, nov: 11, november: 11, dec: 12, december: 12 }
const pad2 = n => String(n).padStart(2, '0')
const validDate = (y, m, d) => y >= 1990 && y <= 2100 && m >= 1 && m <= 12 && d >= 1 && d <= 31

/**
 * Extract normalized date evidence from text: full YYYY-MM-DD dates, years, and yearless MM-DD mentions
 * (e.g. "12 November", "Nov 12", "11月12日") so combining a document header year with a month-day is never false-flagged.
 */
export function extractDates(text) {
  const full = new Set(), years = new Set(), monthDays = new Set()
  if (typeof text !== 'string' || !text) return { full, years, monthDays }
  const recordFull = (y, mo, d) => {
    if (!validDate(y, mo, d)) return
    const md = `${pad2(mo)}-${pad2(d)}`
    full.add(`${y}-${md}`); years.add(y); monthDays.add(md)
  }
  const recordMD = (mo, d) => { if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) monthDays.add(`${pad2(mo)}-${pad2(d)}`) }
  // Avoid extracting years embedded inside hyphenated/underscored ID codes such as "RD-2025-C01" or "PO-2024-088".
  for (const m of text.matchAll(/(?<![A-Za-z0-9_-])(20\d{2}|199\d)(?![A-Za-z0-9_-])/g)) years.add(+m[1])
  for (const m of text.matchAll(/(?<![A-Za-z0-9_-])(20\d{2}|199\d)\s*年/g)) years.add(+m[1])
  for (const m of text.matchAll(/\b(20\d{2}|199\d)[-/.](\d{1,2})[-/.](\d{1,2})\b/g)) recordFull(+m[1], +m[2], +m[3])
  for (const m of text.matchAll(/(20\d{2}|199\d)\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日/g)) recordFull(+m[1], +m[2], +m[3])
  for (const m of text.matchAll(/(\d{1,2})\s*月\s*(\d{1,2})\s*日/g)) recordMD(+m[1], +m[2])
  for (const m of text.matchAll(/\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d{2}|199\d))?\b/gi)) {
    const mo = MONTHS[m[1].toLowerCase()], d = +m[2]
    if (m[3]) recordFull(+m[3], mo, d); else recordMD(mo, d)
  }
  for (const m of text.matchAll(/\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?:,?\s+(20\d{2}|199\d))?\b/gi)) {
    const mo = MONTHS[m[2].toLowerCase()], d = +m[1]
    if (m[3]) recordFull(+m[3], mo, d); else recordMD(mo, d)
  }
  return { full, years, monthDays }
}

/** Per-source date evidence container, backward-compatible with flat `{ full, years, monthDays }`. */
export function createDateEvidence() {
  return { full: new Set(), years: new Set(), monthDays: new Set(), bySource: new Map() }
}

/** Records dates extracted from one named source into both the global and per-source evidence sets. */
export function recordDateEvidence(evidence, text, sourceId = 'default') {
  const found = extractDates(text)
  for (const d of found.full) evidence.full.add(d)
  for (const y of found.years) evidence.years.add(y)
  for (const md of found.monthDays) evidence.monthDays.add(md)
  if (evidence.bySource instanceof Map) {
    const key = String(sourceId || 'default')
    let bucket = evidence.bySource.get(key)
    if (!bucket) {
      bucket = { full: new Set(), years: new Set(), monthDays: new Set() }
      evidence.bySource.set(key, bucket)
    }
    for (const d of found.full) bucket.full.add(d)
    for (const y of found.years) bucket.years.add(y)
    for (const md of found.monthDays) bucket.monthDays.add(md)
  }
  return found
}

function deliverableText(file) {
  const extension = path.extname(file).toLowerCase()
  try {
    if (extension === '.docx') {
      const parts = officeParts(file, name => name === 'word/document.xml')
      const xml = strFromU8(parts['word/document.xml'] || new Uint8Array())
      return (xml.match(/<w:t[^>]*>[^<]*<\/w:t>/g) || []).map(tag => tag.replace(/<[^>]+>/g, '')).join(' ')
    }
    if (extension === '.xlsx') {
      const parts = officeParts(file, name => name === 'xl/sharedStrings.xml' || /^xl\/worksheets\/[^/]+\.xml$/.test(name))
      return Object.values(parts).map(buf => strFromU8(buf).replace(/<[^>]+>/g, ' ')).join(' ')
    }
    if (['.md', '.csv'].includes(extension)) return new TextDecoder('utf-8', { fatal: true }).decode(fs.readFileSync(file))
  } catch { return '' }
  return ''
}

/**
 * Flags explicit YYYY-MM-DD dates in a deliverable that never appeared in read sources (neither directly
 * nor via same-source year + month-day co-occurrence) or today's date, catching silent month/day
 * transcription slips and cross-document date chimeras at zero model cost.
 */
export function ungroundedDateProblem(file, sourceEvidence, now = new Date()) {
  if (!sourceEvidence || (!sourceEvidence.full?.size && !sourceEvidence.monthDays?.size)) return null
  const found = extractDates(deliverableText(file)).full
  if (!found.size) return null
  const todayUtc = now.toISOString().slice(0, 10)
  const todayLocal = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`
  const hasScoped = sourceEvidence.bySource instanceof Map && sourceEvidence.bySource.size > 0
  const grounded = date => {
    if (date === todayUtc || date === todayLocal || sourceEvidence.full.has(date)) return true
    const [y, mo, d] = date.split('-')
    const year = +y, md = `${mo}-${d}`
    if (hasScoped) {
      for (const bucket of sourceEvidence.bySource.values()) {
        if (bucket.years.has(year) && bucket.monthDays.has(md)) return true
      }
      return false
    }
    return sourceEvidence.years.has(year) && sourceEvidence.monthDays.has(md)
  }
  const unmatched = [...found].filter(date => !grounded(date))
  if (!unmatched.length) return null
  const described = unmatched.slice(0, 3).map(date => {
    if (!hasScoped) return date
    const [y, mo, d] = date.split('-')
    const year = +y, md = `${mo}-${d}`
    if (sourceEvidence.years.has(year) && sourceEvidence.monthDays.has(md)) {
      const yearSrc = [...sourceEvidence.bySource.entries()].find(([, b]) => b.years.has(year))?.[0]
      const mdSrc = [...sourceEvidence.bySource.entries()].find(([, b]) => b.monthDays.has(md))?.[0]
      if (yearSrc && mdSrc && yearSrc !== mdSrc) {
        return `${date} (cross-doc chimera: year ${year} from ${path.basename(yearSrc)} + ${md} from ${path.basename(mdSrc)})`
      }
    }
    return date
  })
  return `${path.basename(file)} contains date(s) not grounded in any single read source (${described.join('; ')}). Verify each date against its original source document and fix any transcription or cross-document year slip.`
}

// Body paragraphs (not table cells) that occur more than once: a section written twice.
function repeatProblem(name, xml) {
  const body = xml.replace(/<w:tbl>[\s\S]*?<\/w:tbl>/g, '')
  const seen = new Set(), repeated = new Set()
  for (const paragraph of body.match(/<w:p[ >][\s\S]*?<\/w:p>/g) || []) {
    const text = (paragraph.match(/<w:t[^>]*>[^<]*<\/w:t>/g) || []).map(tag => tag.replace(/<[^>]+>/g, '')).join('').trim()
    if (text.length < 40) continue
    if (seen.has(text)) repeated.add(text)
    seen.add(text)
  }
  return repeated.size >= 2 ? `${name} contains ${repeated.size} repeated passages (e.g. “${[...repeated][0].slice(0, 20)}…”). Remove the duplicates and regenerate it.` : null
}

function templateProblem(name, text) {
  const found = [...new Set(text.match(TEMPLATE) || [])]
  return found.length >= 2 ? `${name} still has ${found.length} unfilled placeholders (${found.slice(0, 3).join(', ')}). Compute and insert the actual values.` : null
}

const SUBTOTAL_ROW = /(?:^小计(?:[\s（(：:].*)?$|^(?:[\u4e00-\u9fffA-Za-z0-9_\-\s]{1,16})小计(?:[\s（(：:].*)?$|^(?:[\w\s\-]{0,16}\b)?subtotal(?:[\s（(:].*)?$)/i
const GRAND_TOTAL_ROW = /(?:^(?:总计|合计|总体|汇总|total|grand\s+total|overall|sum)(?:[\s（(：:].*)?$|^(?:[\u4e00-\u9fffA-Za-z0-9_\-\s]{1,16})(?:总计|合计|汇总)(?:[\s（(：:].*)?$|^(?:[\w\s\-]{1,16}\s)?(?:grand\s+)?total(?:[\s（(:].*)?$)/i
const NON_ADDITIVE_HEADER = /(?:率|比|比例|百分比|占比|rate|pct|%|编号|序号|\bid\b|年|月|日|期|平均|均值|avg|单价|系数|档位|标准|阈值|上限|下限|状态|说明|备注|日期|时间|date|time)/i
const EXCEL_ERROR_VALUE = /^#(?:REF!|NAME\?|VALUE!|DIV\/0!|N\/A|NUM!|NULL!|CALC!|SPILL!)$/i

function classifyTotalRow(label) {
  if (!label || label.length > 28 || /[。，；！？]/.test(label)) return null
  if (SUBTOTAL_ROW.test(label)) return 'subtotal'
  if (GRAND_TOTAL_ROW.test(label)) return 'grand'
  return null
}

const xmlText = value => value
  .replace(/<[^>]+>/g, '')
  .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
  .replace(/&#(\d+);/g, (_, dec) => String.fromCodePoint(Number(dec)))
  .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'")
  .trim()

function colIndex(ref) {
  const letters = (ref.match(/^[A-Z]+/) || [''])[0]
  let idx = 0
  for (const ch of letters) idx = idx * 26 + (ch.charCodeAt(0) - 64)
  return idx - 1
}

function colLetter(index) {
  let n = index + 1, out = ''
  while (n > 0) {
    const rem = (n - 1) % 26
    out = String.fromCharCode(65 + rem) + out
    n = Math.floor((n - 1) / 26)
  }
  return out
}

function parseSharedStrings(xml) {
  if (!xml) return []
  return (xml.match(/<si\b[\s\S]*?<\/si>/g) || []).map(si => (si.match(/<t\b[^>]*>[\s\S]*?<\/t>/g) || []).map(xmlText).join(''))
}

function parseSheetCells(xml, shared) {
  const rows = []
  let implicitRow = 0
  for (const rowTag of xml.match(/<row\b[\s\S]*?<\/row>/g) || []) {
    const explicitNum = Number(rowTag.match(/\sr="(\d+)"/)?.[1])
    const rowNum = Number.isInteger(explicitNum) && explicitNum > 0 ? explicitNum : ++implicitRow
    implicitRow = rowNum
    const cells = []
    for (const cTag of rowTag.match(/<c\b[^>]*>(?:[\s\S]*?<\/c>)?/g) || []) {
      const ref = cTag.match(/\sr="([A-Z]+\d+)"/)?.[1]
      if (!ref) continue
      const col = colIndex(ref)
      const type = cTag.match(/\st="([^"]*)"/)?.[1] || ''
      const fMatch = cTag.match(/<f([^>]*)>([\s\S]*?)<\/f>/)
      const selfClosingF = /<f\b[^>]*\/>/.test(cTag)
      const hasFormula = Boolean(fMatch || selfClosingF)
      const formulaText = fMatch ? xmlText(fMatch[2]) : ''
      const sharedFollower = selfClosingF && /\bt="shared"/.test(cTag)
      let raw = null
      let isError = type === 'e'
      if (type === 's') {
        const idx = Number(cTag.match(/<v>([^<]*)<\/v>/)?.[1])
        raw = Number.isInteger(idx) ? (shared[idx] ?? '') : ''
      } else if (type === 'inlineStr') {
        raw = (cTag.match(/<t\b[^>]*>[\s\S]*?<\/t>/g) || []).map(xmlText).join('')
      } else {
        const v = cTag.match(/<v>([^<]*)<\/v>/)?.[1]
        if (v !== undefined && v.trim() !== '') {
          if (type === 'e' || EXCEL_ERROR_VALUE.test(v.trim())) {
            raw = v.trim()
            isError = true
          } else {
            raw = (type === 'str' || type === 'b') ? v : Number(v)
          }
        }
      }
      if (typeof raw === 'string' && EXCEL_ERROR_VALUE.test(raw.trim())) isError = true
      cells[col] = { col, ref, rowNum, value: raw, formula: hasFormula, formulaText, sharedFollower, isError }
    }
    if (cells.some(cell => cell && (cell.formula || cell.isError || (cell.value !== null && String(cell.value).trim() !== '')))) {
      rows.push({ rowNum, cells })
    }
  }
  return rows
}

function detectHeaderRowIndex(rows) {
  const limit = Math.min(rows.length, 6)
  for (let i = 0; i < limit; i++) {
    const nonEmpty = rows[i].cells.filter(c => c && c.value !== null && String(c.value).trim() !== '' && !c.formula)
    const textCells = nonEmpty.filter(c => typeof c.value === 'string')
    if (textCells.length >= 2 && !classifyTotalRow(String(rows[i].cells[0]?.value ?? '').trim())) return i
  }
  return 0
}

function rowLabel(row) {
  let fallback = ''
  for (let c = 0; c < Math.min(row.cells.length, 6); c++) {
    const v = row.cells[c]?.value
    if (typeof v === 'string' && v.trim()) {
      const s = v.trim()
      if (classifyTotalRow(s)) return s
      if (!fallback) fallback = s
    }
  }
  return fallback
}

function balancedParens(expr) {
  let depth = 0, inStr = false
  for (const ch of expr) {
    if (ch === '"') { inStr = !inStr; continue }
    if (inStr) continue
    if (ch === '(') depth++
    else if (ch === ')' && --depth < 0) return false
  }
  return depth === 0 && !inStr
}

/**
 * Parses `SUM(...)`, `SUBTOTAL(9|109, ...)`, or pure cell-addition chains (`C2+C3+C4`) on the
 * current sheet. Returns `{ refs: [{ col, startRow, endRow, raw }] }` or `null` for other formulas.
 */
function parseSimpleSumFormula(rawFormula, currentSheetName = '') {
  const expr = String(rawFormula || '').trim().replace(/^=/, '').trim()
  if (!expr) return { syntaxError: 'empty formula' }
  if (!balancedParens(expr)) return { syntaxError: 'unbalanced parentheses' }
  if (/#(?:REF!|NAME\?|VALUE!|DIV\/0!|N\/A|NUM!|NULL!)/i.test(expr)) return { syntaxError: `contains error literal in "=${expr}"` }

  let args = null
  const sumMatch = expr.match(/^SUM\(\s*([^()]+)\s*\)$/i)
  const subMatch = expr.match(/^SUBTOTAL\(\s*(?:9|109)\s*,\s*([^()]+)\s*\)$/i)
  if (sumMatch) args = sumMatch[1].split(',').map(s => s.trim()).filter(Boolean)
  else if (subMatch) args = subMatch[1].split(',').map(s => s.trim()).filter(Boolean)
  else if (/^(?:\$?[A-Z]{1,3}\$?\d+)(?:\s*\+\s*\$?[A-Z]{1,3}\$?\d+)+$/i.test(expr)) {
    args = expr.split('+').map(s => s.trim()).filter(Boolean)
  } else {
    return null
  }
  const refs = []
  for (let token of args) {
    if (token.includes('!')) {
      const bang = token.lastIndexOf('!')
      const sheetPrefix = token.slice(0, bang).replace(/^'|'$/g, '')
      if (!currentSheetName || sheetPrefix !== currentSheetName) return null // true cross-sheet ref
      token = token.slice(bang + 1)
    }
    const rangeMatch = token.match(/^\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)$/i)
    if (rangeMatch) {
      const c1 = colIndex(rangeMatch[1].toUpperCase()), c2 = colIndex(rangeMatch[3].toUpperCase())
      const r1 = Number(rangeMatch[2]), r2 = Number(rangeMatch[4])
      refs.push({ startCol: Math.min(c1, c2), endCol: Math.max(c1, c2), startRow: Math.min(r1, r2), endRow: Math.max(r1, r2), raw: token })
      continue
    }
    const cellMatch = token.match(/^\$?([A-Z]{1,3})\$?(\d+)$/i)
    if (cellMatch) {
      const c1 = colIndex(cellMatch[1].toUpperCase()), r1 = Number(cellMatch[2])
      refs.push({ startCol: c1, endCol: c1, startRow: r1, endRow: r1, raw: token })
      continue
    }
    return { syntaxError: `unrecognized SUM operand "${token}" in "=${expr}"` }
  }
  return { expr, refs }
}

/**
 * Deterministic spreadsheet self-consistency check:
 *   - Flags Excel formula/cached error cells (#REF!, #NAME?, #VALUE!, #DIV/0!, #N/A, #NUM!) anywhere.
 *   - Dynamically detects the header row even when row 1 holds a title banner.
 *   - Audits both hardcoded totals AND =SUM() / =SUBTOTAL(9|109,...) / + chains on subtotal and
 *     grand-total rows for missing detail rows (truncated ranges), wrong columns, circular refs,
 *     and subtotal double-counting — with zero LibreOffice dependency.
 */
export function spreadsheetArithmeticProblem(file) {
  if (path.extname(file).toLowerCase() !== '.xlsx') return null
  try {
    const parts = officeParts(file, name => name === 'xl/workbook.xml' || name === 'xl/_rels/workbook.xml.rels' || name === 'xl/sharedStrings.xml' || /^xl\/worksheets\/[^/]+\.xml$/.test(name))
    const workbook = strFromU8(parts['xl/workbook.xml'] || new Uint8Array())
    const rels = strFromU8(parts['xl/_rels/workbook.xml.rels'] || new Uint8Array())
    const shared = parseSharedStrings(parts['xl/sharedStrings.xml'] ? strFromU8(parts['xl/sharedStrings.xml']) : '')
    const attribute = (tag, name) => tag.match(new RegExp(`\\s${name}="([^"]*)"`))?.[1]
    const targets = Object.fromEntries((rels.match(/<Relationship\b[^>]*>/g) || []).map(tag => [attribute(tag, 'Id'), (attribute(tag, 'Target') || '').replace(/^\/?(xl\/)?/, 'xl/')]))
    const mismatches = []

    for (const tag of workbook.match(/<sheet\b[^>]*>/g) || []) {
      const sheetName = attribute(tag, 'name'), id = attribute(tag, 'r:id')
      const sheetBuf = parts[targets[id]]
      if (!sheetBuf) continue
      const rows = parseSheetCells(strFromU8(sheetBuf), shared)

      // 1. Scan all cells for Excel error values or broken formulas regardless of table layout.
      for (const row of rows) {
        for (const cell of row.cells) {
          if (!cell) continue
          if (cell.isError) {
            mismatches.push(`sheet "${sheetName}" cell ${cell.ref} has Excel error ${cell.value || '#ERROR'}`)
          } else if (cell.formula && !cell.sharedFollower && cell.formulaText) {
            if (!balancedParens(cell.formulaText) || /#(?:REF!|NAME\?|VALUE!|DIV\/0!|N\/A|NUM!|NULL!)/i.test(cell.formulaText)) {
              mismatches.push(`sheet "${sheetName}" cell ${cell.ref} has malformed formula "=${cell.formulaText}"`)
            }
          }
        }
      }

      if (rows.length < 3) continue
      const headerIdx = detectHeaderRowIndex(rows)
      const headerRow = rows[headerIdx]
      const headers = headerRow.cells.map(c => (c ? String(c.value ?? '').trim() : ''))
      const maxCols = Math.max(headers.length, ...rows.slice(headerIdx + 1).map(r => r.cells.length))

      let lastSubtotalIdx = headerIdx
      const seenSubtotalFormulas = new Map() // key: `${c}\0${normRange}` -> first subtotal label
      for (let r = headerIdx + 1; r < rows.length; r++) {
        const label = rowLabel(rows[r])
        const kind = classifyTotalRow(label)
        if (!kind) continue
        const scopeStart = kind === 'subtotal' ? lastSubtotalIdx + 1 : headerIdx + 1
        const scopeRows = rows.slice(scopeStart, r)
        const detailRows = scopeRows.filter(row => !classifyTotalRow(rowLabel(row)))
        const subtotalRowsAbove = kind === 'grand' ? scopeRows.filter(row => classifyTotalRow(rowLabel(row)) === 'subtotal') : []
        if (kind === 'subtotal') lastSubtotalIdx = r
        // Also inspect stacked category-subtotal blocks (e.g. multiple "小计（科目）" rows placed at the bottom)
        const stackedSubtotal = kind === 'subtotal' && detailRows.length === 0
        if (!stackedSubtotal && detailRows.length < 2) continue

        for (let c = 1; c < maxCols; c++) {
          const header = headers[c] || `col ${c + 1}`
          if (NON_ADDITIVE_HEADER.test(header)) continue
          const totalCell = rows[r].cells[c]
          if (!totalCell || totalCell.isError) continue

          // Catch stacked category subtotals that all copy the exact same =SUM(all-rows) range
          if (kind === 'subtotal' && totalCell.formula && !totalCell.sharedFollower) {
            const parsedSub = parseSimpleSumFormula(totalCell.formulaText, sheetName)
            if (parsedSub?.refs?.length) {
              const normKey = `${c}\0${parsedSub.refs.map(ref => `${ref.startCol}:${ref.startRow}-${ref.endCol}:${ref.endRow}`).join(',')}`
              if (seenSubtotalFormulas.has(normKey)) {
                const prev = seenSubtotalFormulas.get(normKey)
                mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) duplicates the exact same SUM range "=${parsedSub.expr}" as "${prev}" (use SUMIF or category-specific ranges)`)
                continue
              }
              seenSubtotalFormulas.set(normKey, label)
            }
          }
          if (stackedSubtotal) continue

          const detailNums = []
          const detailRowNums = []
          let nonNumeric = false
          for (const dRow of detailRows) {
            const cell = dRow.cells[c]
            if (!cell || (!cell.formula && (cell.value === null || String(cell.value).trim() === ''))) continue
            if (typeof cell.value === 'number' && Number.isFinite(cell.value)) {
              detailNums.push(cell.value)
              detailRowNums.push(dRow.rowNum)
            } else if (cell.formula) {
              // Detail row computed by formula (without cached value): still track its row number for formula coverage checks.
              detailRowNums.push(dRow.rowNum)
              nonNumeric = true
            } else {
              nonNumeric = true
              break
            }
          }
          const subtotalRowNums = subtotalRowsAbove.filter(sRow => {
            const cell = sRow.cells[c]
            return cell && (cell.formula || (typeof cell.value === 'number' && Number.isFinite(cell.value)))
          }).map(sRow => sRow.rowNum)

          if (detailRowNums.length < 2) continue

          // 2. Formula cell coverage & column audit (no LibreOffice needed).
          if (totalCell.formula && !totalCell.sharedFollower) {
            const parsed = parseSimpleSumFormula(totalCell.formulaText, sheetName)
            if (parsed?.syntaxError) {
              mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) has invalid formula: ${parsed.syntaxError}`)
              continue
            }
            if (parsed?.refs?.length) {
              const targetColLetter = colLetter(c)
              const wrongCol = parsed.refs.find(ref => ref.startCol !== c || ref.endCol !== c)
              if (wrongCol) {
                mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" references ${wrongCol.raw} instead of column ${targetColLetter}`)
                continue
              }
              const covered = []
              for (const ref of parsed.refs) {
                for (let rn = ref.startRow; rn <= ref.endRow; rn++) covered.push(rn)
              }
              if (covered.includes(totalCell.rowNum)) {
                mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" references its own row ${totalCell.rowNum} (circular reference)`)
                continue
              }
              const coveredSet = new Set(covered)
              const detailSet = new Set(detailRowNums)
              const subtotalSet = new Set(subtotalRowNums)
              const hitsDetail = detailRowNums.filter(rn => coveredSet.has(rn))
              const hitsSubtotal = subtotalRowNums.filter(rn => coveredSet.has(rn))

              if (kind === 'grand' && hitsSubtotal.length > 0 && hitsDetail.length > 0) {
                mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" double-counts subtotal row(s) ${hitsSubtotal.join(', ')} together with detail rows`)
                continue
              }
              const sumsSubtotalsCleanly = kind === 'grand' && subtotalRowNums.length >= 2 && hitsDetail.length === 0 && subtotalRowNums.every(rn => coveredSet.has(rn)) && hitsSubtotal.length === subtotalRowNums.length
              if (!sumsSubtotalsCleanly) {
                const missingRows = detailRowNums.filter(rn => !coveredSet.has(rn))
                const duplicateRows = covered.filter((rn, idx) => detailSet.has(rn) && covered.indexOf(rn) !== idx)
                if (missingRows.length > 0) {
                  const minR = Math.min(...detailRowNums), maxR = Math.max(...detailRowNums)
                  mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" omits detail row(s) ${missingRows.join(', ')} (expected ${targetColLetter}${minR}:${targetColLetter}${maxR})`)
                  continue
                }
                if (duplicateRows.length > 0) {
                  mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" counts row(s) ${[...new Set(duplicateRows)].join(', ')} more than once`)
                  continue
                }
                // Check if formula accidentally sums a row outside its scope (e.g. a previous subtotal or unrelated section)
                const unexpectedTotalRows = rows.slice(headerIdx + 1, r)
                  .filter(other => other.rowNum !== totalCell.rowNum && classifyTotalRow(rowLabel(other)) && coveredSet.has(other.rowNum))
                  .map(other => other.rowNum)
                if (unexpectedTotalRows.length > 0 && !subtotalSet.has(unexpectedTotalRows[0])) {
                  mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) formula "=${parsed.expr}" includes summary row(s) ${unexpectedTotalRows.join(', ')}`)
                  continue
                }
              }
              // Also verify cached numeric value when present and all detail rows are literal numbers.
              if (!nonNumeric && detailNums.length >= 2 && typeof totalCell.value === 'number' && Number.isFinite(totalCell.value)) {
                const expected = detailNums.reduce((a, b) => a + b, 0)
                if (Math.abs(totalCell.value - expected) > Math.max(0.01, Math.abs(expected) * 1e-4)) {
                  const shownExp = Number.isInteger(expected) ? expected : Number(expected.toFixed(4))
                  mismatches.push(`sheet "${sheetName}" cell ${totalCell.ref} (${label}/${header}) cached value is ${totalCell.value}, but detail rows sum to ${shownExp}`)
                }
              }
            }
            continue
          }

          // 3. Hardcoded total cell check.
          if (nonNumeric || detailNums.length < 2 || typeof totalCell.value !== 'number' || !Number.isFinite(totalCell.value)) continue
          const expected = detailNums.reduce((a, b) => a + b, 0)
          if (Math.abs(totalCell.value - expected) > Math.max(0.01, Math.abs(expected) * 1e-4)) {
            const shownExp = Number.isInteger(expected) ? expected : Number(expected.toFixed(4))
            mismatches.push(`sheet "${sheetName}" row "${label}" column "${header}" is ${totalCell.value}, but the rows above sum to ${shownExp}`)
          }
        }
      }
    }
    if (!mismatches.length) return null
    return `${path.basename(file)} has spreadsheet audit error(s): ${mismatches.slice(0, 4).join('; ')}. Fix the formulas/values (use complete =SUM(...) ranges covering all detail rows) and regenerate.`
  } catch { return null }
}

/**
 * Return null for a usable deliverable, otherwise a single diagnostic.
 * Callers preparing Office downloads can supply a Buffer and a display name
 * to run the same checks before any file is written.
 */
export function deliverableProblem(file, officeBytes) {
  const name = path.basename(file), extension = path.extname(file).toLowerCase()
  if (officeBytes !== undefined && (!MAIN_PART[extension] || !Buffer.isBuffer(officeBytes))) {
    throw new TypeError('In-memory checks require an Office file name and a Buffer')
  }
  const input = officeBytes ?? file
  let size
  try { size = input === file ? fs.statSync(file).size : input.length } catch { return `${name} does not exist.` }
  if (!size) return `${name} is empty.`
  try {
    if (MAIN_PART[extension]) {
      const parts = officeParts(input, entry => entry === MAIN_PART[extension])
      if (!parts[MAIN_PART[extension]]) return `${name} is not a valid ${extension.slice(1)} file and cannot be opened.`
      if (extension === '.docx') {
        const xml = strFromU8(parts[MAIN_PART[extension]])
        if (!/<w:t[ >]/.test(xml)) return `${name} contains no text.`
        const template = templateProblem(name, (xml.match(/<w:t[^>]*>[^<]*<\/w:t>/g) || []).map(tag => tag.replace(/<[^>]+>/g, '')).join(''))
        if (template) return template
        const repeat = repeatProblem(name, xml)
        if (repeat) return repeat
      }
      if (extension === '.xlsx') {
        // Only a workbook with no data at all: a one-row sheet (a total, a list without findings) is valid.
        const sheets = sheetRows(input)
        if (sheets.length && sheets.every(sheet => sheet.rows <= 1)) return `Every sheet in ${name} has at most one row. Add data if it has only headers. If one row is the complete result, explain that in your reply.`
      }
    } else if (extension === '.pdf') {
      if (fs.readFileSync(file).subarray(0, 5).toString('latin1') !== '%PDF-') return `${name} is not a valid PDF.`
    } else if (['.md', '.csv'].includes(extension)) {
      const text = new TextDecoder('utf-8', { fatal: true }).decode(fs.readFileSync(file))
      if (!text.trim()) return `${name} has no content.`
      const template = templateProblem(name, text)
      if (template) return template
    }
  } catch { return `${name} is corrupt or cannot be opened.` }
  return null
}

/** Deliverable-type files under `root` modified at or after `since` (ms), nearest first. */
export function recentDeliverables(root, since) {
  const found = []
  let seen = 0
  const walk = (directory, depth) => {
    let entries
    try { entries = fs.readdirSync(directory, { withFileTypes: true }) } catch { return }
    for (const entry of entries) {
      if (++seen > SCAN_LIMIT || entry.name.startsWith('.')) continue
      const full = path.join(directory, entry.name)
      if (entry.isDirectory()) { if (depth < 4 && !SKIP_DIRECTORIES.has(entry.name)) walk(full, depth + 1); continue }
      if (!entry.isFile() || !DELIVERABLE_EXTENSIONS.has(path.extname(entry.name).toLowerCase())) continue
      try { if (fs.statSync(full).mtimeMs >= since) found.push(full) } catch { /* removed meanwhile */ }
    }
  }
  walk(root, 0)
  return found.sort((a, b) => a.split(path.sep).length - b.split(path.sep).length || a.localeCompare(b))
}
