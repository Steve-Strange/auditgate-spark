#!/usr/bin/env node
/**
 * Runs the REAL SparkACEHarness engine (packages/core/src/engine/engine.js) end-to-end
 * against a local offline llama-server serving Spark-X2.6-1.7B-Q4_K_M.gguf.
 *
 * Usage:
 *   node scripts/run_live_harness.mjs --mode hardened --case AG-SHOWCASE --port 18927
 */
import fs from 'node:fs/promises'
import path from 'node:path'
import { createHash } from 'node:crypto'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(__dirname, '..')
const HARNESS_ROOT = path.resolve(ROOT, '..', 'spark-ace-harness')
const CONDA_ENV = path.resolve(ROOT, '..', '.runtime', 'envs', 'auditgate')

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`)
  return i >= 0 ? process.argv[i + 1] : fallback
}

const mode = arg('mode', 'hardened') // 'baseline' | 'hardened'
const caseId = arg('case', 'AG-SHOWCASE')
const port = Number(arg('port', '18927'))
const timeoutMs = Number(arg('timeout-ms', '240000'))

// Ensure spark-ace-harness has the requested mode's delivery-check.js and delivery-gate.js before importing engine
const srcDir = path.join(ROOT, 'src', mode === 'baseline' ? 'baseline' : 'hardened')
await fs.copyFile(path.join(srcDir, 'delivery-check.js'), path.join(HARNESS_ROOT, 'packages/core/src/policy/delivery-check.js'))
await fs.copyFile(path.join(srcDir, 'delivery-gate.js'), path.join(HARNESS_ROOT, 'packages/core/src/extension/delivery-gate.js'))

// Import real SparkACEHarness core dynamically after setting mode files
const { SparkACEHarness } = await import(path.join(HARNESS_ROOT, 'packages/core/src/index.js'))

const runRoot = path.join(ROOT, 'outputs', 'live_harness', `${caseId}_${mode}`)
const dataDir = path.join(runRoot, 'data')
const workspaceDir = path.join(runRoot, 'workspace')
await fs.rm(runRoot, { recursive: true, force: true })
await fs.mkdir(dataDir, { recursive: true })
await fs.mkdir(workspaceDir, { recursive: true })

// Copy case inputs cleanly into isolated workspace (never exposes eval_gold/)
await fs.cp(path.join(ROOT, 'cases', caseId, 'inputs'), path.join(workspaceDir, 'inputs'), { recursive: true })
await fs.mkdir(path.join(workspaceDir, 'output'), { recursive: true })

// Wire SparkACEHarness PythonEnvironment directly to our project Conda env (no uv downloads)
const runtimeDir = path.join(dataDir, 'runtime')
await fs.mkdir(runtimeDir, { recursive: true })
await fs.symlink(CONDA_ENV, path.join(runtimeDir, 'python'))
const lockBytes = await fs.readFile(path.join(HARNESS_ROOT, 'resources/python/requirements.lock'))
const lockSha = createHash('sha256').update(lockBytes).digest('hex')
await fs.writeFile(path.join(CONDA_ENV, '.sparkaceharness-lock.json'), JSON.stringify({ sha256: lockSha }, null, 2))

const engine = await SparkACEHarness.open({
  dataDir,
  resourcesDir: path.join(HARNESS_ROOT, 'resources'),
})

await engine.updateSettings({
  model: {
    source: 'custom',
    modelId: 'spark-x2.6-1.7b',
    baseUrl: `http://127.0.0.1:${port}/v1`,
    apiKey: 'local-offline',
    contextWindow: 32768,
    outputTokenLimit: 8192,
    sampling: { temperature: 0 },
  },
  toolMode: 'full',
  workspace: workspaceDir,
  disabledSkills: [],
})

const conv = await engine.createConversation({ workspace: workspaceDir })
const prompt = [
  '请离线核查工作区 inputs/ 下的研发课题结题材料（grant_approval.docx、extension_memo.md、expense_ledger.csv、closeout_template.xlsx），请按最高效步骤完成：',
  '1. 用 `skills_op_edge_evidence_read` 读取 `inputs/grant_approval.docx`，用 `read` 读取 `inputs/extension_memo.md` 和 `inputs/expense_ledger.csv`（不必重复读同一文件）。',
  '2. 核对课题立项日期、延期后最终报销截止日期（YYYY-MM-DD）、各科目预算上限与 10 笔报销明细，并识别所有缺正式发票、超期或违反立项合规条款（如算力租赁报入测试费）的凭证。',
  '3. 用 `bash` 调用 python (`openpyxl`) 一次性生成 `output/closeout_audit.xlsx`（保留第1行标题横幅，Sheet1「经费决算表」含各科目「XX小计」与「经费总计（元）」`=SUM(...)` 公式，Sheet2「待财务人工复核」列出存疑凭证编号与原因）和 `output/closeout_summary.md`。',
  '4. 生成后立即调用 `artifact` 工具发布 `["output/closeout_audit.xlsx", "output/closeout_summary.md"]`，然后用简明中文汇报核查结果。',
].join('\n')

const events = []
const startedAt = Date.now()
const timer = setTimeout(() => {
  console.error(`[live_harness] timeout after ${timeoutMs}ms, stopping conversation`)
  engine.stop(conv.id)
}, timeoutMs)

try {
  for await (const ev of engine.send({ conversationId: conv.id, text: prompt })) {
    const compact = { t: Date.now() - startedAt, type: ev.type }
    if (ev.type === 'tool.started' || ev.type === 'tool.finished' || ev.type === 'tool.call') {
      compact.tool = ev.name || ev.toolName || ev.part?.name
      compact.isError = ev.isError || ev.part?.isError
    }
    if (ev.type === 'part.added' || ev.type === 'part.updated') {
      if (ev.part?.type && ev.part.type !== 'text' && ev.part.type !== 'reasoning') {
        compact.partType = ev.part.type
        compact.name = ev.part.name
        compact.status = ev.part.status
      } else continue // skip verbose token deltas in event summary
    }
    if (/delta$/.test(ev.type)) continue
    if (ev.error) compact.error = ev.error
    if (ev.phase) compact.phase = ev.phase
    events.push(compact)
    if (['run.started', 'run.phase', 'run.finished', 'interaction.requested'].includes(ev.type)) {
      console.log(`[${mode}] +${compact.t}ms ${ev.type}`, ev.phase || ev.error || '')
    }
  }
} finally {
  clearTimeout(timer)
}

const snapshot = await engine.snapshot(conv.id)
const elapsedMs = Date.now() - startedAt
await engine.close()

// Also read raw kernel session jsonl to inspect every delivery-gate custom_message
const sessionFile = path.join(dataDir, 'conversations', conv.id, 'sessions', 'conversation.jsonl')
let sessionLines = []
try {
  const raw = await fs.readFile(sessionFile, 'utf8')
  sessionLines = raw.trim().split('\n').filter(Boolean).map(l => JSON.parse(l))
} catch {}

const gateEvents = sessionLines.filter(
  e => e.type === 'custom_message' && (e.customType === 'sparkaceharness-delivery-check' || e.customType === 'sparkaceharness-delivery-unresolved')
)
const toolCalls = []
for (const entry of sessionLines) {
  const msg = entry.message
  if (msg?.role === 'assistant') {
    for (const blk of msg.content || []) {
      if (blk.type === 'toolCall') toolCalls.push({ name: blk.name, args: blk.arguments })
    }
  }
}
const outFiles = await fs.readdir(path.join(workspaceDir, 'output')).catch(() => [])
const summary = {
  mode,
  caseId,
  elapsedMs,
  outFiles,
  toolCallCount: toolCalls.length,
  toolNames: toolCalls.map(t => t.name),
  gateInterventions: gateEvents.map(g => ({ customType: g.customType, content: g.content })),
  runError: snapshot.run?.error || null,
  eventsCount: events.length,
  sessionEntriesCount: sessionLines.length,
}

await fs.writeFile(path.join(runRoot, 'live_summary.json'), JSON.stringify({ summary, toolCalls, events }, null, 2))
console.log('=== LIVE HARNESS SUMMARY ===')
console.log(JSON.stringify(summary, null, 2))
