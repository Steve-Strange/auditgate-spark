import path from 'node:path'
import { createDateEvidence, deliverableProblem, recentDeliverables, recordDateEvidence, spreadsheetArithmeticProblem, ungroundedDateProblem } from '../policy/delivery-check.js'
import { workspaceFiles } from '../policy/task-coach.js'

// Before the run settles, the files on disk are checked instead of the
// model's account of them: generated deliverables that were never published, and published files
// that do not open, are empty, hold a sheet with only a header, contain broken/truncated formulas
// or mismatched totals, or introduce ungrounded/cross-document dates. A failed check adds one
// message that names the file and the next action and asks the kernel for one more request.
// Up to MAX_CORRECTIONS recovery turns follow one user input; if defects remain on disk after
// MAX_CORRECTIONS, the gate records an explicit unresolved-defect notice instead of settling green.
export const DELIVERY_GATE_TYPE = 'sparkaceharness-delivery-check'
export const DELIVERY_UNRESOLVED_TYPE = 'sparkaceharness-delivery-unresolved'
const MAX_CORRECTIONS = 2
const ARTIFACT_TOOL = 'artifact'
const SOURCE_TOOLS = new Set([
  'read',
  'skills_op_edge_evidence_read',
  'skills_op_edge_evidence_search',
  'skills_op_edge_tables_inspect',
  'skills_op_edge_tables_calculate',
  'skills_op_edge_tables_query',
  'skills_op_edge_workbook_inspect',
  'skills_op_edge_workbook_view',
  'skills_op_edge_workbook_query',
  'skills_op_edge_workbook_read',
  'skills_op_edge_word_read',
])
const OUTPUT_PATH = /(?:^|[/\\])output[/\\]/i
const FILE_RENAME_INTENT = /(?:重命名|改名|更名|整理[^，。；\n]{0,16}名称|\brename\b)/i
const DEFER_FILE_ACTION = /(?:先不要|不要删除|等我确认|待确认|仅预览|preview\s+only|do\s+not\s+delete|wait\s+for\s+confirmation)/i

const resultText = content => typeof content === 'string'
  ? content
  : Array.isArray(content) ? content.map(block => block?.text || '').join('\n') : ''

export function registerDeliveryGate(kernel, { cwd = () => process.cwd(), onUnresolved = null } = {}) {
  let since = Date.now(), corrections = 0, userPrompt = '', startFiles = null
  const pendingPaths = new Map(), pendingSources = new Map(), published = new Set(), seenBefore = new Set()
  const sourceEvidence = createDateEvidence()
  const collectDates = (text, sourceId) => recordDateEvidence(sourceEvidence, text, sourceId)

  kernel.on('input', event => {
    if (event.source === 'extension') return
    since = Date.now(); corrections = 0; published.clear(); seenBefore.clear()
    sourceEvidence.full.clear(); sourceEvidence.years.clear(); sourceEvidence.monthDays.clear(); sourceEvidence.bySource.clear()
    userPrompt = event.text || event.prompt || ''
    startFiles = workspaceFiles(cwd())
    collectDates(userPrompt, 'user_prompt')
  })
  kernel.on('tool_execution_start', event => {
    if (event.toolName === ARTIFACT_TOOL && Array.isArray(event.args?.paths)) pendingPaths.set(event.toolCallId, event.args.paths)
    if (SOURCE_TOOLS.has(event.toolName)) {
      const target = String(event.args?.path || event.args?.file || event.args?.source?.file || '')
      if (!OUTPUT_PATH.test(target)) pendingSources.set(event.toolCallId, target || event.toolName)
    }
  })
  kernel.on('tool_execution_end', event => {
    const paths = pendingPaths.get(event.toolCallId)
    pendingPaths.delete(event.toolCallId)
    if (paths && !event.isError) for (const file of paths) published.add(path.resolve(cwd(), file))
    if (pendingSources.has(event.toolCallId)) {
      const sourceId = pendingSources.get(event.toolCallId)
      pendingSources.delete(event.toolCallId)
      if (!event.isError) collectDates(resultText(event.result?.content), sourceId)
    }
  })
  kernel.on('agent_before_settle', event => {
    if (event.outcome === 'aborted') return
    const findings = []
    for (const file of published) {
      const problems = [deliverableProblem(file), spreadsheetArithmeticProblem(file), ungroundedDateProblem(file, sourceEvidence)].filter(Boolean)
      for (const problem of problems) {
        findings.push(`${problem} Correct it, regenerate the file at the same path, and publish it with ${ARTIFACT_TOOL}.`)
      }
    }
    // If the user explicitly asked to rename files directly (not preview-only) and no existing
    // workspace file changed on disk, remind the model before settling.
    if (startFiles && startFiles.size && FILE_RENAME_INTENT.test(userPrompt) && !DEFER_FILE_ACTION.test(userPrompt)) {
      const nowFiles = workspaceFiles(cwd())
      const changed = [...startFiles.keys()].some(file => !nowFiles.has(file) || nowFiles.get(file) !== startFiles.get(file))
      if (!changed) findings.push('Existing workspace files have not been renamed or modified on disk yet. Apply the actual file renames (for example via edge-files or authorized commands) in addition to writing the mapping table.')
    }
    // Asking to publish is only useful when this run offers the publishing tool.
    if (!published.size && kernel.getActiveTools?.().includes(ARTIFACT_TOOL)) {
      const generated = recentDeliverables(cwd(), since).map(file => path.relative(cwd(), file).split(path.sep).join('/'))
      if (generated.length) findings.push(`Created but unpublished: ${generated.slice(0, 8).join(', ')}${generated.length > 8 ? ` (${generated.length} files total)` : ''}. Publish final deliverables with ${ARTIFACT_TOOL} in paths. Leave intermediate files unpublished.`)
    }
    if (!findings.length) return
    if (corrections >= MAX_CORRECTIONS) {
      onUnresolved?.(findings)
      return {
        entries: [...event.entries, { type: 'custom_message', customType: DELIVERY_UNRESOLVED_TYPE, content: `Unresolved delivery findings after ${MAX_CORRECTIONS} correction attempts (human review required):\n${findings.map(item => `- ${item}`).join('\n')}`, display: true }],
        continue: false,
      }
    }
    // Do NOT suppress a defect that is still present on disk after a failed fix attempt:
    // escalate wording instead so all MAX_CORRECTIONS attempts are actually used.
    const formatted = findings.map(item => seenBefore.has(item) ? `[Still unresolved on disk] ${item}` : item)
    for (const item of findings) seenBefore.add(item)
    corrections++
    return {
      entries: [...event.entries, { type: 'custom_message', customType: DELIVERY_GATE_TYPE, content: `Delivery check (attempt ${corrections}/${MAX_CORRECTIONS}):\n${formatted.map(item => `- ${item}`).join('\n')}`, display: false }],
      continue: true,
    }
  })
}
