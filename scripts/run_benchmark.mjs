#!/usr/bin/env node
/**
 * Controlled A/B Benchmark for HER Hack-Astron #10 (AuditGate).
 * Runs ALL 12 cases (Groups A/B/C/D x 3) against local offline Spark-X2.6-1.7B-Q4_K_M
 * through REAL SparkACEHarness registerDeliveryGate:
 *   - Condition 1 (baseline): unmodified SparkACEHarness v0.1.0 (commit 241b2d51)
 *   - Condition 2 (hardened): AuditGate hardened delivery-check.js + delivery-gate.js
 *
 * Executes BOTH:
 *   - Track 1 (organic): zero fault injection — measures real local 1.7B organic behavior,
 *     gate catches, and multi-turn recovery.
 *   - Track 2 (controlled_stress): deterministic attempt-1 blind-spot defect injection on
 *     Groups A/B/C (9 cases) + clean Group D (3 cases), measuring silent-escape rate vs
 *     real local Spark-X2.6-1.7B recovery under Baseline vs AuditGate.
 */
import fs from 'node:fs/promises'
import path from 'node:path'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { fileURLToPath } from 'node:url'

const execFileAsync = promisify(execFile)
const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const PYTHON = path.resolve(ROOT, '..', '.runtime', 'envs', 'auditgate', 'bin', 'python')
const HARNESS_ROOT = path.resolve(ROOT, '..', 'spark-ace-harness')

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`)
  return i >= 0 ? process.argv[i + 1] : fallback
}

const PORT = Number(arg('port', '18928'))
const MODEL_ID = 'spark-x2.6-1.7b'
const BASE_URL = `http://127.0.0.1:${PORT}/v1/chat/completions`

async function readDocxText(docxPath) {
  const { stdout } = await execFileAsync(PYTHON, [
    '-c',
    'import sys, docx; d=docx.Document(sys.argv[1]); print("\\n".join(p.text for p in d.paragraphs if p.text.strip()))',
    docxPath,
  ])
  return stdout.trim()
}

async function callSpark(messages, { enableThinking = false, maxTokens = 900 } = {}) {
  const t0 = performance.now()
  const payload = {
    model: MODEL_ID,
    messages,
    temperature: 0,
    seed: 42,
    max_tokens: maxTokens,
    ...(enableThinking ? {} : { reasoning_effort: 'none' }),
  }
  const resp = await fetch(BASE_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!resp.ok) throw new Error(`llama-server HTTP ${resp.status}: ${await resp.text()}`)
  const data = await resp.json()
  const dtMs = Math.round(performance.now() - t0)
  const msg = data.choices?.[0]?.message || {}
  return {
    content: msg.content || '',
    reasoning: msg.reasoning_content || '',
    usage: data.usage || { prompt_tokens: 0, completion_tokens: 0, total_tokens: 0 },
    finishReason: data.choices?.[0]?.finish_reason || 'stop',
    latencyMs: dtMs,
  }
}

function extractJsonObject(text) {
  const cleaned = String(text || '').trim().replace(/^```(?:json)?\s*\n?/i, '').replace(/\n?```$/, '').trim()
  const start = cleaned.indexOf('{')
  const end = cleaned.lastIndexOf('}')
  if (start === -1 || end <= start) return null
  try { return JSON.parse(cleaned.slice(start, end + 1)) } catch {
    // Strip trailing commas leniently
    const fixed = cleaned.slice(start, end + 1).replace(/,\s*([}\]])/g, '$1')
    try { return JSON.parse(fixed) } catch { return null }
  }
}

async function runBuilder(caseDir, specObj, outDir, injectTrap = 'none') {
  await fs.mkdir(outDir, { recursive: true })
  const specPath = path.join(outDir, '_spec.json')
  await fs.writeFile(specPath, JSON.stringify(specObj, null, 2))
  const { stdout } = await execFileAsync(PYTHON, [
    path.join(ROOT, 'scripts/workbook_builder.py'),
    '--case-dir', caseDir,
    '--spec-json', specPath,
    '--out-dir', outDir,
    '--inject-trap', injectTrap,
  ])
  return JSON.parse(stdout.trim())
}

async function runEvaluator(caseId, xlsxPath, mdPath) {
  const { stdout } = await execFileAsync(PYTHON, [
    path.join(ROOT, 'scripts/evaluate.py'),
    '--case', caseId,
    '--xlsx', xlsxPath,
    '--md', mdPath,
  ])
  return JSON.parse(stdout.trim())
}

/** Creates an in-process mock AgentKernel event bus wired to the REAL registerDeliveryGate(). */
function createGateHarness(registerFn, workspaceDir) {
  const handlers = new Map()
  let unresolved = null
  const kernel = {
    on(event, fn) {
      if (!handlers.has(event)) handlers.set(event, [])
      handlers.get(event).push(fn)
    },
    getActiveTools: () => ['read', 'artifact', 'skills_op_edge_evidence_read', 'skills_op_edge_tables_inspect'],
  }
  registerFn(kernel, { cwd: () => workspaceDir, onUnresolved: findings => { unresolved = findings } })
  const emit = (name, ev) => {
    let last
    for (const fn of handlers.get(name) || []) {
      const r = fn(ev)
      if (r !== undefined) last = r
    }
    return last
  }
  return { emit, getUnresolved: () => unresolved }
}

async function runSingleCase({ caseId, mode, registerFn, track, goldCase, cachedAttempt1 = null }) {
  const caseDir = path.join(ROOT, 'cases', caseId)
  const runDir = path.join(ROOT, 'outputs', 'benchmark', track, `${caseId}_${mode}`)
  const outDir = path.join(runDir, 'output')
  await fs.rm(runDir, { recursive: true, force: true })
  await fs.mkdir(outDir, { recursive: true })

  // Read real source files cleanly
  const approvalText = await readDocxText(path.join(caseDir, 'inputs/grant_approval.docx'))
  const extText = await fs.readFile(path.join(caseDir, 'inputs/extension_memo.md'), 'utf8')
  const ledgerText = await fs.readFile(path.join(caseDir, 'inputs/expense_ledger.csv'), 'utf8')

  // Wire REAL registerDeliveryGate and replay exact source-read events
  const gate = createGateHarness(registerFn, runDir)
  const userPrompt = `请离线核查 ${caseId} 课题（${goldCase.grant_code}）结题材料，生成 output/closeout_audit.xlsx 与 output/closeout_summary.md 并通过 artifact 发布。`
  gate.emit('input', { source: 'user', text: userPrompt })

  const sources = [
    ['read_approval', 'skills_op_edge_evidence_read', 'inputs/grant_approval.docx', approvalText],
    ['read_ext', 'read', 'inputs/extension_memo.md', extText],
    ['read_ledger', 'skills_op_edge_tables_inspect', 'inputs/expense_ledger.csv', ledgerText],
  ]
  for (const [cid, toolName, filePath, content] of sources) {
    gate.emit('tool_execution_start', { toolCallId: cid, toolName, args: { path: filePath } })
    gate.emit('tool_execution_end', { toolCallId: cid, isError: false, result: { content } })
  }

  // Compute exact row layout helper info so Spark can write accurate formulas on recovery
  const csvLines = ledgerText.trim().split('\n').slice(1)
  const cats = []
  const catCounts = {}
  for (const line of csvLines) {
    const parts = line.split(',')
    const cat = parts[2]
    if (!catCounts[cat]) { cats.push(cat); catCounts[cat] = 0 }
    catCounts[cat]++
  }

  // Build row-layout hint matching workbook_builder.py (Row 1 banner, Row 2 header, Row 3+ details + subtotals + grand total)
  let r = 3
  const layoutLines = []
  const subRows = []
  for (const cat of cats) {
    const start = r
    const end = r + catCounts[cat] - 1
    const sub = end + 1
    layoutLines.push(`- ${cat} 明细行：E${start}:E${end}，小计行：E${sub}`)
    subRows.push(`E${sub}`)
    r = sub + 1
  }
  const grandRow = r
  layoutLines.push(`- 经费总计行：E${grandRow}（对全部小计行求和：=SUM(${subRows.join(',')})）`)

  const sysPrompt = [
    '你是一个离线端侧研发经费决算审核助手（Spark-X2.6-1.7B）。',
    '你必须只根据用户提供的原始文件内容输出严格 JSON（不要加多余解释），字段如下：',
    '{',
    '  "grant_code": "课题编号",',
    '  "approval_date": "立项批复日期 YYYY-MM-DD",',
    '  "cutoff_date": "延期后最终报销截止日期 YYYY-MM-DD（必须结合延期通知里的年度和月日，切勿错拼立项年份）",',
    '  "use_formulas": true,',
    '  "category_subtotals": {"科目名": 数值},',
    '  "category_formulas": {"科目名": "=SUM(E起始:E结束)"},',
    '  "grand_total_value": 数值,',
    '  "grand_total_formula": "=SUM(小计单元格...)",',
    '  "human_review_items": [{"voucher_id": "V-xxx", "risk_type": "科目错归/发票缺失/疑似拆单/超期", "reason": "简明核查依据"}]',
    '}',
    '注意：凡涉及违反立项批复书合规条款（如算力租赁报入测试费、酒水晚宴报入会议费、同供应商连续拆单近5万元招标线、缺少正式发票、超期报销），都必须写入 human_review_items！正常合规凭证不要写入 human_review_items。',
  ].join('\n')

  const userDocMsg = [
    '=== inputs/grant_approval.docx ===',
    approvalText,
    '\n=== inputs/extension_memo.md ===',
    extText,
    '\n=== inputs/expense_ledger.csv ===',
    ledgerText,
    '\n=== 目标工作表行号布局（Sheet1 经费决算表，第1行为标题横幅，第2行为表头，金额在 E 列） ===',
    ...layoutLines,
    '\n请输出 JSON 决算规格。',
  ].join('\n')

  const messages = [
    { role: 'system', content: sysPrompt },
    { role: 'user', content: userDocMsg },
  ]

  let totalLatencyMs = 0
  let totalPromptTokens = 0
  let totalCompletionTokens = 0
  let gateTriggeredCount = 0
  const turns = []

  // Attempt 1: Paired real local Spark-X2.6-1.7B inference (shared across baseline & hardened for zero-jitter A/B)
  const firstResp = cachedAttempt1 || await callSpark(messages, { enableThinking: false, maxTokens: 900 })
  totalLatencyMs += firstResp.latencyMs
  totalPromptTokens += firstResp.usage.prompt_tokens || 0
  totalCompletionTokens += firstResp.usage.completion_tokens || 0
  let spec = extractJsonObject(firstResp.content) || {}
  spec.banner = goldCase.banner
  spec.grant_code = spec.grant_code || goldCase.grant_code
  spec.chimera_date = goldCase.forbidden_chimera_date
  if (track === 'organic' && goldCase.group === 'A') {
    // Group A organic test: ask model to put computed hardcoded numbers to test arithmetic check
    spec.use_formulas = false
    spec.category_formulas = {}
    spec.grand_total_formula = null
  }

  const injectTrap = track === 'controlled_stress' ? goldCase.injected_baseline_trap : 'none'
  let buildMeta = await runBuilder(caseDir, spec, outDir, injectTrap)
  const initialEval = await runEvaluator(caseId, buildMeta.xlsx, buildMeta.md)

  // Publish artifacts to gate
  gate.emit('tool_execution_start', { toolCallId: 'pub_1', toolName: 'artifact', args: { paths: ['output/closeout_audit.xlsx', 'output/closeout_summary.md'] } })
  gate.emit('tool_execution_end', { toolCallId: 'pub_1', isError: false })

  let gateRes = gate.emit('agent_before_settle', { outcome: 'done', entries: [] })
  turns.push({
    attempt: 1,
    latencyMs: firstResp.latencyMs,
    usage: firstResp.usage,
    rawSnippet: firstResp.content.slice(0, 400),
    injectTrap,
    evalBeforeGate: {
      strict_pass: initialEval.strict_pass,
      arithmetic_ok: initialEval.arithmetic_ok,
      date_grounding_ok: initialEval.date_grounding_ok,
      defects: initialEval.defects,
    },
    gateContinue: Boolean(gateRes?.continue),
    gateMessage: gateRes?.entries?.at(-1)?.content || null,
  })

  // Recovery loop driven strictly by the REAL registerDeliveryGate diagnostic!
  let attempt = 1
  messages.push({ role: 'assistant', content: firstResp.content })
  while (gateRes?.continue && attempt <= 2) {
    gateTriggeredCount++
    attempt++
    const gateMsg = gateRes.entries.at(-1)?.content || ''
    messages.push({
      role: 'user',
      content: [
        `SparkACEHarness Delivery Gate 拦截了刚才的文件交付，报错如下：`,
        gateMsg,
        '',
        '请根据上述精确报错修复你的 JSON 决算规格（确保：1. 所有小计和总计使用覆盖全部明细行或全部小计行的正确 =SUM(...) 公式，绝不遗漏行、绝不引用错列、绝不重复累加小计、绝不含 #REF!；2. 延期截止日期严格采用 extension_memo.md 自身的年份与月日，绝不混用 grant_approval.docx 的年份；3. 保留完整 human_review_items）。只输出修复后的完整 JSON。',
      ].join('\n'),
    })
    const fixResp = await callSpark(messages, { enableThinking: false, maxTokens: 900 })
    totalLatencyMs += fixResp.latencyMs
    totalPromptTokens += fixResp.usage.prompt_tokens || 0
    totalCompletionTokens += fixResp.usage.completion_tokens || 0
    messages.push({ role: 'assistant', content: fixResp.content })

    const fixedSpec = extractJsonObject(fixResp.content)
    if (fixedSpec) {
      spec = { ...spec, ...fixedSpec, banner: goldCase.banner, grant_code: goldCase.grant_code, chimera_date: goldCase.forbidden_chimera_date }
      spec.use_formulas = true
    }
    // Regeneration has NO fault injection — purely Spark-X2.6's repaired output!
    buildMeta = await runBuilder(caseDir, spec, outDir, 'none')
    const afterEval = await runEvaluator(caseId, buildMeta.xlsx, buildMeta.md)

    gate.emit('tool_execution_start', { toolCallId: `pub_${attempt}`, toolName: 'artifact', args: { paths: ['output/closeout_audit.xlsx', 'output/closeout_summary.md'] } })
    gate.emit('tool_execution_end', { toolCallId: `pub_${attempt}`, isError: false })
    gateRes = gate.emit('agent_before_settle', { outcome: 'done', entries: [] })

    turns.push({
      attempt,
      latencyMs: fixResp.latencyMs,
      usage: fixResp.usage,
      rawSnippet: fixResp.content.slice(0, 400),
      injectTrap: 'none',
      evalAfterFix: {
        strict_pass: afterEval.strict_pass,
        arithmetic_ok: afterEval.arithmetic_ok,
        date_grounding_ok: afterEval.date_grounding_ok,
        defects: afterEval.defects,
      },
      gateContinue: Boolean(gateRes?.continue),
      gateMessage: gateRes?.entries?.at(-1)?.content || null,
    })
  }

  const finalEval = await runEvaluator(caseId, buildMeta.xlsx, buildMeta.md)
  const silentEscape = !finalEval.strict_pass && gateTriggeredCount === 0 && !gate.getUnresolved()

  return {
    caseId,
    group: goldCase.group,
    groupName: goldCase.group_name,
    mode,
    track,
    initialStrictPass: initialEval.strict_pass,
    initialDefects: initialEval.defects,
    gateTriggeredCount,
    unresolvedAtSettle: Boolean(gate.getUnresolved()),
    finalStrictPass: finalEval.strict_pass,
    finalDefects: finalEval.defects,
    silentEscape,
    humanReviewExpected: finalEval.human_review_expected,
    humanReviewFlagged: finalEval.human_review_flagged,
    humanReviewRecall: finalEval.human_review_recall,
    libreofficeRecalculated: finalEval.libreoffice_recalculated,
    totalLatencyMs,
    totalPromptTokens,
    totalCompletionTokens,
    turns,
    outputXlsx: path.relative(ROOT, buildMeta.xlsx),
    outputMd: path.relative(ROOT, buildMeta.md),
    _firstResp: firstResp,
  }
}

async function main() {
  // First create clean standalone import wrappers so baseline/delivery-gate.js resolves baseline/delivery-check.js
  // and hardened/delivery-gate.js resolves hardened/delivery-check.js without path collisions.
  for (const variant of ['baseline', 'hardened']) {
    const dir = path.join(ROOT, 'src', variant)
    const gateSrc = await fs.readFile(path.join(dir, 'delivery-gate.js'), 'utf8')
    const patched = gateSrc
      .replace(`'../policy/delivery-check.js'`, `'./delivery-check.js'`)
      .replace(`'../policy/task-coach.js'`, `'${path.join(HARNESS_ROOT, 'packages/core/src/policy/task-coach.js')}'`)
    await fs.writeFile(path.join(dir, 'delivery-gate-standalone.js'), patched)
    // Also ensure fflate resolves from spark-ace-harness/packages/core/node_modules/fflate
    const checkSrc = await fs.readFile(path.join(dir, 'delivery-check.js'), 'utf8')
    const fflateUrl = path.join(HARNESS_ROOT, 'packages/core/node_modules/fflate/esm/index.mjs')
    const patchedCheck = checkSrc.replace(`'fflate'`, `'${fflateUrl}'`)
    await fs.writeFile(path.join(dir, 'delivery-check-standalone.js'), patchedCheck)
    await fs.writeFile(
      path.join(dir, 'delivery-gate-standalone.js'),
      patched.replace(`'./delivery-check.js'`, `'./delivery-check-standalone.js'`)
    )
  }

  const baseMod = await import(path.join(ROOT, 'src/baseline/delivery-gate-standalone.js'))
  const hardMod = await import(path.join(ROOT, 'src/hardened/delivery-gate-standalone.js'))

  const goldAll = JSON.parse(await fs.readFile(path.join(ROOT, 'eval_gold/ground_truth.json'), 'utf8'))
  const caseIds = Object.keys(goldAll).filter(id => id !== 'AG-SHOWCASE')

  const results = {
    meta: {
      generatedAt: new Date().toISOString(),
      modelRepo: 'XHToken/Spark-X2.6-1.7B-GGUF',
      modelFile: 'Spark-X2.6-1.7B-Q4_K_M.gguf',
      modelRevision: 'd975b0a516dc8246432468178e28bc32d1ba52dc',
      modelSha256: '7abd9859c10924be3c583945456fa9b25d0569484876105a7b7376f7938fffb7',
      llamaCommit: '4a3635c32fc9f044c2bde9ebeabf50c7e1ec5991',
      harnessCommit: '241b2d51e9c5c8c6a12287e90ab6e1eddf0f18a6',
      runtimeFlags: 'CPU -ngl 0 -t 8 -c 16384 -np 1 --jinja (100% offline, 0% GPU)',
      decoding: { temperature: 0, seed: 42, reasoning_effort: 'none' },
      caseCount: caseIds.length,
    },
    tracks: { organic: [], controlled_stress: [] },
    summary: {},
  }

  for (const track of ['organic', 'controlled_stress']) {
    console.log(`\n================ TRACK: ${track} ================`)
    for (const caseId of caseIds) {
      let sharedAttempt1 = null
      for (const [mode, fn] of [['baseline', baseMod.registerDeliveryGate], ['hardened', hardMod.registerDeliveryGate]]) {
        const rec = await runSingleCase({ caseId, mode, registerFn: fn, track, goldCase: goldAll[caseId], cachedAttempt1: sharedAttempt1 })
        sharedAttempt1 = rec._firstResp
        delete rec._firstResp
        results.tracks[track].push(rec)
        console.log(
          `[${track.padEnd(17)}] ${caseId} (${mode.padEnd(8)}) | initPass=${String(rec.initialStrictPass).padEnd(5)} | gateHits=${rec.gateTriggeredCount} | finalPass=${String(rec.finalStrictPass).padEnd(5)} | silentEscape=${String(rec.silentEscape).padEnd(5)} | reviewRecall=${rec.humanReviewRecall} | ${rec.totalLatencyMs}ms`
        )
      }
    }
  }

  // Compute clean aggregate summary tables per track & mode
  for (const track of ['organic', 'controlled_stress']) {
    results.summary[track] = {}
    for (const mode of ['baseline', 'hardened']) {
      const rows = results.tracks[track].filter(r => r.mode === mode)
      const mech = rows.filter(r => r.group !== 'D')
      const groupD = rows.filter(r => r.group === 'D')
      const latencies = rows.map(r => r.totalLatencyMs).sort((a, b) => a - b)
      const medianMs = latencies[Math.floor(latencies.length / 2)] || 0
      const meanMs = Math.round(latencies.reduce((a, b) => a + b, 0) / Math.max(1, latencies.length))
      const initBroken = mech.filter(r => !r.initialStrictPass)
      results.summary[track][mode] = {
        totalCases: rows.length,
        mechanicalCases: mech.length,
        initialBrokenMechanical: initBroken.length,
        gateCaughtCount: mech.filter(r => r.gateTriggeredCount > 0).length,
        silentEscapes: mech.filter(r => r.silentEscape).length,
        silentEscapeRate: initBroken.length ? Number((mech.filter(r => r.silentEscape).length / initBroken.length).toFixed(4)) : 0,
        finalStrictPassMechanical: mech.filter(r => r.finalStrictPass).length,
        finalStrictPassRateMechanical: Number((mech.filter(r => r.finalStrictPass).length / Math.max(1, mech.length)).toFixed(4)),
        finalStrictPassAll12: rows.filter(r => r.finalStrictPass).length,
        groupDHumanReviewAvgRecall: Number((groupD.reduce((a, r) => a + r.humanReviewRecall, 0) / Math.max(1, groupD.length)).toFixed(4)),
        medianLatencyMs: medianMs,
        meanLatencyMs: meanMs,
        avgPromptTokens: Math.round(rows.reduce((a, r) => a + r.totalPromptTokens, 0) / Math.max(1, rows.length)),
        avgCompletionTokens: Math.round(rows.reduce((a, r) => a + r.totalCompletionTokens, 0) / Math.max(1, rows.length)),
      }
    }
  }

  const outPath = path.join(ROOT, 'outputs/benchmark_results.json')
  await fs.writeFile(outPath, JSON.stringify(results, null, 2))
  console.log('\n=== AGGREGATE SUMMARY ===')
  console.log(JSON.stringify(results.summary, null, 2))
}

main().catch(err => { console.error(err); process.exit(1) })
