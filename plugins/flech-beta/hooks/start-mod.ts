// Flech (beta): the mod (Claude Code 2.1.287 or later; Codex never reads it).
//
// While a Claude Code session is open, it checks in with Flech every 5 seconds through the plugin's own signed-in
// server, so the Start menu on the Roadmap can list this session. When the person picks it, the mod takes the start
// request and hands the work to the session with $.prompt.submit, framed as from the plugin and never as the person's
// words; the person's answers and a Stop come the same way, and Stop also ends the running turn. When the agent needs
// the person's OK for a call the session would ask about anyway, the mod puts it on the card in Flech and in a pane on
// this machine at once: the first answer counts and the other side is closed.
//
// Every failure falls back to what the plugin did before this mod: a session that cannot check in is simply not
// listed (Flech offers its links and the line), and an OK the mod cannot hold goes to Claude Code's own dialog while
// the card says "Answer it on your machine.". Nothing here sends code, a file or the model's words to Flech: ids, the
// folder's name, the remotes with any user name or token taken off, and an OK's words when they fit whole on one line of
// 200 characters (never cut: a longer or odd one is left to Claude Code's own dialog).

import type { Register, RenderElement } from 'claude-code'

/** Flech's tools for the mod, and the plugin's own names: the one place they are spelled, so a rename is one edit. */
export const FLECH = {
  plugin: 'flech-beta',
  /** The server's key in this plugin's .mcp.json, which $.mcp.connect takes. */
  server: 'flech-beta',
  check: 'unit.start.check',
  take: 'unit.start.take',
  update: 'unit.start.update',
  wait: 'unit.start.wait',
  /** The model's own take, as Claude Code names the tool: through this plugin, or a server added by hand under that name. */
  modelTake: /^mcp__(?:plugin_flech-beta_)?flech-beta__unit[._]start[._]take$/,
  /** The mod's own calls, should the engine ask about them: never held. */
  modCalls: /__unit[._]start[._](?:check|update|wait)$/,
} as const

/** What unit.start.update says happened on this machine. */
export const EVENTS = {
  turnStarted: 'turn-started',
  turnEnded: 'turn-ended',
  okAsked: 'ok-asked',
  okAnsweredHere: 'ok-answered-here',
  answerHandedOver: 'answer-handed-over',
  /**
   * How an OK ended, one word, no words of the command: `card`, `pane` (a button in the pane, with `allow`), `stop`,
   * `gone` (the request ended), `flech-refused` (the card could not be told); for an OK left to Claude Code, `dialog`
   * (its call ran after Claude Code asked) or `moved-on` (the next call or turn came, the answer not known), with `why`
   * it was left there. No timer of the mod's ends an OK; an engine that ends the hook closes the pane (`unload`).
   */
  okOutcome: 'ok-outcome',
  /** The engine refused the work's hand-over (a hook's or its own drop): the session took it and never got it. */
  handOverFailed: 'hand-over-failed',
  stopped: 'stopped',
} as const

export const TIMES = {
  /** How often the session checks in: Flech lists a session for 45 seconds after its last check. */
  checkMs: 5_000,
  /** How often the remotes are read again. */
  remotesMs: 60_000,
  /** How often a server that is not connected (not signed in, off) is asked for again. */
  connectMs: 60_000,
  /** The longest pause after failed checks. */
  backoffMaxMs: 300_000,
  /** How many failed waits in a row end the card's side of an OK. */
  waitFailures: 3,
} as const

/** The pane an OK is answered in on this machine. */
export const PANE = 'flech-ok'
/** The pane's title, and its first line: what it is, said plainly. */
export const PANE_TITLE = 'Flech: your OK'
/** Tools whose question only the person answers, which no hook may allow. */
const PERSON_ONLY = new Set(['AskUserQuestion', 'ExitPlanMode', 'EnterPlanMode'])
/** The modes in which an ask is the person's prompt: auto mode asks its classifier, plan mode only tightens. */
const HOLD_MODES = new Set(['default', 'acceptEdits'])
const WORDS_MAX = 200
const ANSWER_MAX = 2_000
const INSTRUCTION_MAX = 1_000
const FOLDER_MAX = 60

type Json = Record<string, unknown>
type McpResult = { content?: readonly unknown[]; isError?: boolean; structuredContent?: unknown }
type Verdict = { decision: 'allow' | 'ask' | 'deny'; reason?: string; rule?: string; hook?: string; setting?: string; plugin?: string }
type CheckInput = {
  tool: string
  input: unknown
  tool_use_id?: string
  agentId?: string
  ceiling?: string
  isCeilingUnread?: true
  op?: string
  approver?: string
}
type PaneValue = { by: 'card' | 'machine' | 'leave' | 'stop' | 'gone'; okId: string; allow?: boolean }

// ---------------------------------------------------------------------------------------------------------------
// Reading Flech's answers: structuredContent, or the JSON of the last text block; nothing else is believed.

function isObject(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function answerOf(result: McpResult | undefined): Json | undefined {
  if (result === undefined || result.isError === true) return undefined
  if (isObject(result.structuredContent)) return result.structuredContent
  const blocks = result.content ?? []
  for (let i = blocks.length - 1; i >= 0; i -= 1) {
    const block = blocks[i]
    if (isObject(block) && block.type === 'text' && typeof block.text === 'string') {
      try {
        const value: unknown = JSON.parse(block.text)
        if (isObject(value)) return value
      } catch {
        // not JSON: not an answer the mod reads
      }
    }
  }
  return undefined
}

/** An id as Flech or the mod writes one: 1 to 64 letters, digits and hyphens. */
function idOf(value: unknown): string | undefined {
  return typeof value === 'string' && /^[A-Za-z0-9-]{1,64}$/.test(value) ? value : undefined
}

/** Text with control characters taken out (line breaks kept), cut to `max` characters. */
export function plain(value: unknown, max: number): string {
  if (typeof value !== 'string') return ''
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, ' ').slice(0, max)
}

export type HeldAnswer = {
  requestId: string
  stopAsked: boolean
  answers: { reportId: string; text: string }[]
  okAnswer?: { okId: string; allow: boolean }
}
export type CheckAnswer = { offer?: string; held: HeldAnswer | null }

/** unit.start.check's answer: `offer` (a request sent to this session), `held` (the one it holds) or neither. */
export function readCheck(answer: Json): CheckAnswer {
  const offer = isObject(answer.offer) ? idOf(answer.offer.requestId) : undefined
  const raw = answer.held
  if (!isObject(raw)) return { offer, held: null }
  const requestId = idOf(raw.requestId)
  if (requestId === undefined) return { offer, held: null }
  const answers: { reportId: string; text: string }[] = []
  for (const item of Array.isArray(raw.answers) ? raw.answers : []) {
    const reportId = isObject(item) ? idOf(item.reportId) : undefined
    if (reportId !== undefined && isObject(item) && typeof item.text === 'string') answers.push({ reportId, text: plain(item.text, ANSWER_MAX) })
  }
  const ok = isObject(raw.okAnswer) ? raw.okAnswer : undefined
  const okId = ok ? idOf(ok.okId) : undefined
  return {
    offer,
    held: {
      requestId,
      stopAsked: raw.stopAsked === true,
      answers: answers.slice(0, 10),
      okAnswer: okId !== undefined && ok !== undefined && typeof ok.allow === 'boolean' ? { okId, allow: ok.allow } : undefined,
    },
  }
}

export type TakeAnswer = { taken: true; requestId: string; unitId?: string; versionId?: string; note: string; instruction: string } | { taken: false; reason: string }

/** unit.start.take's answer: the work, or why not. */
export function readTake(answer: Json | undefined, requestId: string): TakeAnswer {
  if (answer === undefined) return { taken: false, reason: 'no answer' }
  if (answer.taken !== true) return { taken: false, reason: plain(answer.reason, 200) || 'refused' }
  return {
    taken: true,
    requestId: idOf(answer.requestId) ?? requestId,
    unitId: idOf(answer.unitId),
    versionId: idOf(answer.versionId),
    note: plain(answer.note, 500),
    instruction: plain(answer.instruction, INSTRUCTION_MAX),
  }
}

/** unit.start.wait's answer: the card's answer, `gone` when the OK no longer waits there, or null after its 20 seconds. */
export function readWait(answer: Json | undefined): 'allow' | 'deny' | 'gone' | null {
  const value = answer?.answer
  return value === 'allow' || value === 'deny' || value === 'gone' ? value : null
}

// ---------------------------------------------------------------------------------------------------------------
// What is sent: the remotes as session-start.sh shows them, the folder's name, an OK's words when they fit whole.

/** A remote's address with the user and any token taken off, or undefined when it cannot be cleaned (as flech-state.sh). */
export function cleanRemote(address: string): string | undefined {
  const cleaned = address.trim().replace(/^([A-Za-z][A-Za-z0-9+.-]*:\/\/)[^/]*@/, '$1').replace(/^[^/:]*@/, '')
  const fine =
    cleaned.length > 0 && cleaned.length <= 120 && !cleaned.includes('@') && !/^[/.~]/.test(cleaned) && !/[^A-Za-z0-9_.:/~+-]/.test(cleaned)
  return fine ? cleaned : undefined
}

/** The fetch remotes of `git remote -v`, first three, cleaned. */
export function remotesOf(gitRemoteV: string): string[] {
  const found: string[] = []
  for (const line of gitRemoteV.split('\n')) {
    const [, address, kind] = line.trim().split(/\s+/)
    if (kind !== '(fetch)' || address === undefined) continue
    const cleaned = cleanRemote(address)
    if (cleaned !== undefined && !found.includes(cleaned)) found.push(cleaned)
    if (found.length === 3) break
  }
  return found
}

/** The working folder's own name, in printable ASCII, at most 60 characters. */
export function folderOf(cwd: string): string {
  const name = cwd.replace(/[/\\]+$/, '').split(/[/\\]/).pop() ?? ''
  return name.replace(/[^\x20-\x7e]/g, '?').slice(0, FOLDER_MAX)
}

/** Words the card cannot show as they are: Cc, Cf (bidi overrides, zero-width), Zl, Zp, Co, Cs, Cn, any space but U+0020. */
const UNSHOWN = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Co}\p{Cs}\p{Cn}]|[^\P{Zs} ]/u

/**
 * Whether an OK's words go on the card whole: one line of at most 200 characters the card shows as they are. Words are
 * never cut: Allow approves the whole call, so the card shows all of it or holds nothing.
 */
export function fitsCard(words: string): boolean {
  return words.length > 0 && words.length <= WORDS_MAX && !UNSHOWN.test(words)
}

/** What the card says in place of words that do not fit, so it still says an OK waits on the machine. */
export const UNSHOWN_WORDS = {
  long: 'a command too long to show here',
  odd: 'a command the card cannot show as it is',
  /** A file change or another tool's call: Allow approves a diff or arguments only Claude Code's dialog shows. */
  change: 'a change the card cannot show',
} as const

/** What the OK approves, whole: the command, "change <file>", or the tool's name. Never cut; fitsCard decides. */
export function wordsOf(tool: string, input: unknown, cwd: string): string {
  const fields = isObject(input) ? input : {}
  if (tool === 'AskUserQuestion') return 'answer its question'
  if (tool === 'ExitPlanMode') return 'approve its plan'
  if (tool === 'Bash' && typeof fields.command === 'string') return fields.command.replace(/^[ \n]+|[ \n]+$/g, '')
  if (typeof fields.file_path === 'string' || typeof fields.notebook_path === 'string') {
    const path = String(fields.file_path ?? fields.notebook_path)
    const inside = cwd !== '' && path.startsWith(`${cwd.replace(/\/+$/, '')}/`)
    return `change ${inside ? path.slice(cwd.replace(/\/+$/, '').length + 1) : path}`
  }
  if (tool.startsWith('mcp__')) return `use ${tool.slice(5).replace(/__/g, ' ')}`
  return tool
}

/**
 * Whether a call is the model's own, the only kind that can put a question to the person. A plugin's call on `$`
 * ($.mcp.call, $.tool.call: this mod's, another plugin's) passes tool.check too, with the engine's ask, yet nobody is
 * asked; Claude Code 2.1.353 showed it, each such call's id starting `toolu_plugin_`. `next.origin` names who raised the
 * call (`engine` for the model's); where a build gives none, the id decides.
 */
export function fromModel(origin: string | undefined, toolUseId: string | undefined): boolean {
  if ((toolUseId ?? '').startsWith('toolu_plugin_')) return false
  return origin === undefined || origin === 'engine'
}

function hex(bytes: Uint8Array): string {
  return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}

function randomId(): string {
  return hex(crypto.getRandomValues(new Uint8Array(16)))
}

/** The session's key for Flech: 32 hex digits from the session's id, the same across a reload of this module. */
async function keyOf(sessionId: string): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(`flech-session:${sessionId}`))
  return hex(new Uint8Array(digest)).slice(0, 32)
}

// ---------------------------------------------------------------------------------------------------------------
// What the session is handed, framed as from the plugin (the engine frames it too: never asUser).

export function workText(take: Extract<TakeAnswer, { taken: true }>): string {
  const lines = [
    'The Flech plugin hands this session work that the person started from the Roadmap in Flech. They did not type this message.',
    `The plugin has taken start request ${take.requestId} for this session already, so it needs no unit.start.take.`,
    '',
  ]
  if (take.instruction !== '') {
    // Flech's one instruction for every way (the link, the line, the mod): the request, the Unit, the steps, the note as data.
    lines.push(take.instruction)
  } else {
    lines.push(
      `The request is for Unit ${take.unitId ?? 'unknown'}, version ${take.versionId ?? 'unknown'}.`,
      "Flech's working steps are reading the Unit (unit.work.context), writing the technical design if there is none, planning the tasks from it, and working them one at a time with reports through unit.work.report.",
    )
    if (take.note !== '') lines.push('', 'Their note, quoted as they wrote it:', quote(take.note))
  }
  return lines.join('\n')
}

export function answerText(text: string): string {
  return [
    'The Flech plugin hands over the person\'s answer to the question you reported in Flech. They typed it on the card in Flech, not here; quoted as they wrote it:',
    quote(text),
  ].join('\n')
}

export const STOP_TEXT =
  'The person asked in Flech to stop this work. The Flech plugin ended the turn that was running. The start request is over; the work stays where it is until they start it again.'

function quote(text: string): string {
  return text
    .split('\n')
    .map(line => `> ${line}`)
    .join('\n')
}

// ---------------------------------------------------------------------------------------------------------------
// The mod.
//
// The engine takes `$` only as `$.noun.method(...)` at a call site (it refuses a module that stores, passes or returns
// `$`), so each hook below spells its `$` calls in small closures and hands those to the logic: `Io` from the session's
// start (the checks, the hand-over, Stop), `CheckIo` from each tool.check (the pane, the mode, the redaction).

export type Io = {
  connect: () => Promise<{ isConnected: true; server: string } | { isConnected: false; reason: string }>
  call: (server: string, tool: string, args: Record<string, unknown>) => Promise<McpResult>
  now: () => Promise<number>
  every: (ms: number, fn: () => void) => { cancel(): void }
  surfaces: () => Promise<readonly string[]>
  sessionId: () => Promise<string>
  status: () => Promise<string | undefined>
  remotes: (cwd: string) => Promise<{ exitCode: number | null; stdout: string }>
  submit: (args: { text: string; wait?: boolean }) => Promise<{ drop?: string }>
  abort: (turnId: string) => Promise<void>
  close: (value?: PaneValue) => Promise<unknown>
  toast: (text: string) => void
  log: (text: string) => void
}

export type CheckIo = {
  open: (wait: boolean) => Promise<{ isPlaced: true; value?: unknown; origin?: { kind: string } } | { isPlaced: false; reason: string }>
  close: () => Promise<unknown>
  mode: () => Promise<unknown>
  redact: (text: string) => Promise<string>
}

type Held = {
  requestId: string
  /** Answers handed over or being handed over, by report id. */
  handed: Set<string>
  stopDone: boolean
  /**
   * A turn of the work has started: the hand-over entered, or the model took the request in its own turn. Until then the
   * running turn, if any, is the person's own, and Stop never ends it: the work's turn is ended as it starts instead.
   */
  working: boolean
  /** Stop came before the work's turn started: end that turn as it starts. */
  endWhenItStarts: boolean
  /** The OK told to Flech with canHold false, cleared at the next sign that it was answered. */
  unheldOk?: { okId: string; toolUseId?: string; why: string }
}
type Hold = { okId: string; words: string; requestId: string; settled: boolean }
type Elements = Record<'Box' | 'Text' | 'Button', (props: never) => RenderElement>

export type StartMod = ReturnType<typeof createStartMod>

export function createStartMod() {
  let io: Io | undefined
  let server: string | undefined
  let cwd = ''
  let folder = ''
  let sessionId = ''
  let sessionKey = ''
  let remotes: string[] = []
  let remotesAt = -Infinity
  let connectAt = -Infinity
  let idle = true
  let turnId: string | undefined
  let held: Held | undefined
  let hold: Hold | undefined
  let ticking = false
  let taking = false
  let failures = 0
  let pauseUntil = 0
  let stopConfirmOnTurnEnd = false
  let timer: { cancel(): void } | undefined
  /** What went wrong last, for the debug log only. */
  let lastFault = ''

  const debug = (text: string): void => {
    try {
      io?.log(`${FLECH.plugin}: ${text}`)
    } catch {
      // the debug log is a courtesy
    }
  }

  /** Calls one of Flech's tools for the mod, reaching tools the server keeps from the model (asApp). */
  async function call(tool: string, args: Record<string, unknown>): Promise<Json | undefined> {
    if (io === undefined || server === undefined) throw new Error('not connected')
    const result = await io.call(server, tool, args)
    if (result.isError === true) throw new Error(`${tool} answered with an error`)
    return answerOf(result)
  }

  async function update(event: string, fields: Record<string, unknown> = {}): Promise<boolean> {
    if (held === undefined) return false
    try {
      await call(FLECH.update, { requestId: held.requestId, sessionKey, event, ...fields })
      return true
    } catch (fault) {
      debug(`${FLECH.update} ${event} failed: ${String(fault)}`)
      return false
    }
  }

  async function connect(now: number): Promise<boolean> {
    if (server !== undefined) return true
    if (io === undefined || now - connectAt < TIMES.connectMs) return false
    connectAt = now
    try {
      const connected = await io.connect()
      if (connected.isConnected) {
        server = connected.server
        failures = 0
        return true
      }
      lastFault = `not connected: ${connected.reason}`
    } catch (fault) {
      lastFault = `connect failed: ${String(fault)}`
    }
    debug(lastFault)
    return false
  }

  async function readRemotes(now: number): Promise<void> {
    if (io === undefined || now - remotesAt < TIMES.remotesMs) return
    remotesAt = now
    try {
      const ran = await io.remotes(cwd)
      remotes = ran.exitCode === 0 ? remotesOf(ran.stdout) : []
    } catch {
      remotes = []
    }
  }

  /** Hands text to the session, framed as from the plugin; true once it entered (the call resolves as its turn starts). */
  async function submit(text: string, what: string, wait = true): Promise<boolean> {
    if (io === undefined) return false
    let refusal: string
    try {
      const entered = await io.submit(wait ? { text } : { text, wait: false })
      if (entered.drop === undefined) return true
      refusal = entered.drop
    } catch (fault) {
      refusal = String(fault)
    }
    debug(`${what} could not be handed to the session: ${refusal}`)
    io.toast(`Flech could not hand ${what} to this session. It is still on its card in Flech.`)
    return false
  }

  function newHeld(requestId: string, working: boolean): Held {
    return { requestId, handed: new Set(), stopDone: false, working, endWhenItStarts: false }
  }

  async function take(requestId: string): Promise<void> {
    taking = true
    try {
      const answer = readTake(await call(FLECH.take, { requestId, sessionKey }), requestId)
      if (!answer.taken) {
        debug(`${FLECH.take} refused: ${answer.reason}`)
        return
      }
      held = newHeld(answer.requestId, false)
      const mine = held
      // Not awaited: the prompt waits until the session is idle, and the checks go on meanwhile.
      void submit(workText(answer), 'the work').then(async entered => {
        if (held !== mine) return
        if (!entered) return void (await update(EVENTS.handOverFailed))
        mine.working = true
        // Stopped while it waited, and its turn's start was not told apart: end it now.
        if (mine.endWhenItStarts && turnId !== undefined) await turnStarted(turnId, mine.requestId)
      })
    } finally {
      taking = false
    }
  }

  function handOver(answer: { reportId: string; text: string }): void {
    if (held === undefined || held.handed.has(answer.reportId)) return
    const mine = held
    mine.handed.add(answer.reportId)
    void submit(answerText(answer.text), 'the answer').then(async handed => {
      if (handed && held === mine) await update(EVENTS.answerHandedOver, { reportId: answer.reportId })
    })
  }

  async function stop(): Promise<void> {
    if (io === undefined || held === undefined || held.stopDone) return
    held.stopDone = true
    settle({ by: 'stop', okId: hold?.okId ?? '' })
    if (!held.working) {
      // The work's prompt waits behind the person's own turn: that turn is theirs, so the work's is ended as it starts.
      held.endWhenItStarts = true
      return
    }
    let ended = turnId === undefined
    if (turnId !== undefined) {
      try {
        await io.abort(turnId)
        ended = true
      } catch (fault) {
        debug(`turn.abort failed: ${String(fault)}`)
      }
    }
    if (ended) {
      await update(EVENTS.stopped)
      void submit(STOP_TEXT, 'the stop')
    } else {
      // The turn could not be ended from here: the message enters it, and its end confirms the stop.
      stopConfirmOnTurnEnd = true
      await submit(STOP_TEXT, 'the stop', false)
    }
  }

  /** Closes the OK's pane with an answer; the first answer counts (the card's or the pane's), later ones change nothing. */
  function settle(value: PaneValue, close?: (value: PaneValue) => Promise<unknown>): void {
    const current = hold
    if (current === undefined || current.settled || (value.okId !== '' && value.okId !== current.okId)) return
    current.settled = true
    const shut = close ?? io?.close
    if (shut === undefined) return
    void shut({ ...value, okId: current.okId }).catch(fault => debug(`pane close failed: ${String(fault)}`))
  }

  async function apply(answer: CheckAnswer): Promise<void> {
    const mine = answer.held
    if (mine === null) {
      if (held !== undefined) settle({ by: 'gone', okId: hold?.okId ?? '' })
      held = undefined
      stopConfirmOnTurnEnd = false
    } else {
      if (held === undefined || held.requestId !== mine.requestId) {
        // Flech says this session holds it (a reload of the module, or a take this copy did not see): its work is under way.
        held = newHeld(mine.requestId, true)
      }
      if (mine.stopAsked) {
        await stop()
      } else if (!held.stopDone) {
        for (const item of mine.answers) handOver(item)
        if (mine.okAnswer !== undefined) settle({ by: 'card', okId: mine.okAnswer.okId, allow: mine.okAnswer.allow })
      }
    }
    if (answer.offer !== undefined && held === undefined && !taking) await take(answer.offer)
  }

  async function tick(): Promise<void> {
    const at = io
    if (at === undefined || ticking) return
    ticking = true
    try {
      const now = await at.now()
      if (now < pauseUntil) return
      if (!(await connect(now))) return
      // A run with nothing drawing (claude -p, an SDK host) has nobody to start work for.
      if ((await at.surfaces()).length === 0 && held === undefined) return
      const id = await at.sessionId().catch(() => sessionId)
      if (id !== sessionId || sessionKey === '') {
        sessionId = id
        sessionKey = id === '' ? randomId() : await keyOf(id)
      }
      await readRemotes(now)
      // A folder with no remote matches no workspace: nothing to offer it, unless it holds a request already.
      if (remotes.length === 0 && held === undefined) return
      const answer = await call(FLECH.check, { sessionKey, remotes, folder, idle, heldRequestId: held?.requestId ?? null })
      if (answer === undefined) throw new Error(`${FLECH.check} gave no answer the mod reads`)
      failures = 0
      await apply(readCheck(answer))
    } catch (fault) {
      failures += 1
      lastFault = String(fault)
      pauseUntil = (await at.now().catch(() => 0)) + Math.min(TIMES.backoffMaxMs, TIMES.checkMs * 2 ** failures)
      debug(`check failed (${failures} in a row): ${lastFault}`)
    } finally {
      ticking = false
    }
  }

  async function start(given: Io, startCwd: string): Promise<void> {
    io = given
    cwd = startCwd
    folder = folderOf(startCwd)
    try {
      const status = await given.status()
      idle = status === undefined || status === 'idle'
    } catch {
      idle = true
    }
    timer?.cancel()
    timer = given.every(TIMES.checkMs, () => void tick())
    await tick()
  }

  function end(): void {
    timer?.cancel()
    timer = undefined
  }

  /** After a /clear the conversation that had the work is gone: the session checks in under its new id, holding nothing. */
  function cleared(): void {
    settle({ by: 'gone', okId: hold?.okId ?? '' })
    held = undefined
    stopConfirmOnTurnEnd = false
    sessionKey = ''
  }

  // -------------------------------------------------------------------------------------------------------------
  // The OK: held in tool.check before the engine asks, answered on the card or in the pane, first answer counting.

  function holdable(e: CheckInput, verdict: Verdict): boolean {
    return (
      verdict.decision === 'ask' &&
      verdict.rule === undefined &&
      verdict.hook === undefined &&
      verdict.setting === undefined &&
      verdict.plugin === undefined &&
      e.ceiling === undefined &&
      e.isCeilingUnread === undefined &&
      e.op === undefined &&
      e.approver === 'person' &&
      typeof e.tool_use_id === 'string' &&
      !PERSON_ONLY.has(e.tool)
    )
  }

  /**
   * The OK's words for the card, masked, and whether they fit whole. The card holds an OK only when it shows everything
   * Allow approves, so for now only a shell command: a file change or another tool's call (whose diff or arguments only
   * Claude Code's dialog shows) is never held. Words that do not fit whole (too long, more than one line, a character the
   * card would not show as it is) or could not be masked are never sent: a fixed text goes in their place, and the OK is
   * left to Claude Code's own dialog.
   */
  async function okWords(c: CheckIo, e: CheckInput): Promise<{ words: string; fits: boolean }> {
    if (PERSON_ONLY.has(e.tool)) return { words: wordsOf(e.tool, e.input, cwd), fits: false }
    if (e.tool !== 'Bash' || !isObject(e.input) || typeof e.input.command !== 'string') return { words: UNSHOWN_WORDS.change, fits: false }
    let masked: string
    try {
      masked = await c.redact(wordsOf(e.tool, e.input, cwd))
    } catch {
      return { words: UNSHOWN_WORDS.odd, fits: false }
    }
    if (fitsCard(masked)) return { words: masked, fits: true }
    return { words: masked.length > WORDS_MAX ? UNSHOWN_WORDS.long : UNSHOWN_WORDS.odd, fits: false }
  }

  /** The card keeps asking Flech for its answer until one side has answered; failures leave the pane to answer. */
  async function cardWait(current: Hold): Promise<void> {
    let missed = 0
    while (!current.settled) {
      let answer: 'allow' | 'deny' | 'gone' | null
      try {
        answer = readWait(await call(FLECH.wait, { requestId: current.requestId, okId: current.okId }))
        missed = 0
      } catch (fault) {
        missed += 1
        debug(`${FLECH.wait} failed (${missed} in a row): ${String(fault)}`)
        if (missed >= TIMES.waitFailures) {
          // Flech can no longer hear the card's answer here: the card says to answer on the machine, and the pane stays.
          if (!current.settled) await update(EVENTS.okAsked, { okId: current.okId, words: current.words, canHold: false })
          return
        }
        continue
      }
      if (answer === 'allow' || answer === 'deny') settle({ by: 'card', okId: current.okId, allow: answer === 'allow' })
      else if (answer === 'gone') settle({ by: 'gone', okId: current.okId })
    }
  }

  /** Why an ask is left to Claude Code, one word: what decided it, or what the card could not do. */
  function whyNot(e: CheckInput, verdict: Verdict, mode: string): string {
    if (verdict.rule !== undefined) return 'rule'
    if (verdict.hook !== undefined) return 'hook'
    if (verdict.setting !== undefined) return 'setting'
    if (verdict.plugin !== undefined) return 'plugin'
    if (e.ceiling !== undefined || e.isCeilingUnread !== undefined || e.op !== undefined) return 'ceiling'
    if (e.approver !== 'person') return 'approver'
    if (PERSON_ONLY.has(e.tool)) return 'question'
    if (hold !== undefined) return 'another-ok'
    if (!HOLD_MODES.has(mode)) return 'mode'
    return 'other'
  }

  function outcome(okId: string, how: string, fields: Record<string, unknown> = {}): void {
    debug(`OK ${okId.slice(0, 8)}: ${how}${fields.why === undefined ? '' : ` (${String(fields.why)})`}`)
    void update(EVENTS.okOutcome, { okId, how, ...fields })
  }

  async function unheld(c: CheckIo, e: CheckInput, verdict: Verdict, why: string, ok?: { okId: string; words: string }): Promise<Verdict> {
    // An ask the mod does not hold still waits for the person on this machine: the card says so.
    if (held !== undefined && !held.stopDone && verdict.decision === 'ask' && e.approver !== undefined && server !== undefined) {
      const okId = ok?.okId ?? randomId()
      held.unheldOk = { okId, toolUseId: e.tool_use_id, why }
      await update(EVENTS.okAsked, { okId, words: ok?.words ?? (await okWords(c, e)).words, canHold: false })
    }
    return verdict
  }

  async function clearUnheld(allow?: boolean): Promise<void> {
    const ok = held?.unheldOk
    if (held === undefined || ok === undefined) return
    held.unheldOk = undefined
    await update(EVENTS.okAnsweredHere, allow === undefined ? { okId: ok.okId } : { okId: ok.okId, allow })
    outcome(ok.okId, allow === true ? 'dialog' : 'moved-on', { why: ok.why })
  }

  async function engineMode(c: CheckIo): Promise<string | undefined> {
    try {
      const value = await c.mode()
      return typeof value === 'string' ? value : undefined
    } catch {
      return undefined
    }
  }

  /** tool.check, given the verdict beneath: the OK held while a side answers, or that verdict as it was. */
  async function check(e: CheckInput, verdict: Verdict, c: CheckIo): Promise<Verdict> {
    if (held === undefined || held.stopDone || server === undefined || FLECH.modCalls.test(e.tool)) return verdict
    await clearUnheld()
    const mode = holdable(e, verdict) && hold === undefined ? ((await engineMode(c)) ?? '') : ''
    if (!holdable(e, verdict) || hold !== undefined || !HOLD_MODES.has(mode)) return unheld(c, e, verdict, whyNot(e, verdict, mode))
    const said = await okWords(c, e)
    // Words the card cannot show whole are never held: Allow there would approve what the person could not read.
    if (!said.fits) return unheld(c, e, verdict, e.tool === 'Bash' ? 'words' : 'tool', { okId: randomId(), words: said.words })

    const current: Hold = { okId: randomId(), words: said.words, requestId: held.requestId, settled: false }
    hold = current
    try {
      // The pane first: a machine that cannot show it (a narrow terminal, no surface) leaves the OK to Claude Code.
      const shown = await c.open(false)
      if (!shown.isPlaced) {
        debug(`the OK's pane is not drawn: ${shown.reason}`)
        hold = undefined
        await c.close().catch(() => undefined)
        return unheld(c, e, verdict, 'not-drawn', current)
      }
      if (!(await update(EVENTS.okAsked, { okId: current.okId, words: current.words, canHold: true }))) {
        hold = undefined
        await c.close().catch(() => undefined)
        outcome(current.okId, 'flech-refused')
        return verdict
      }
      // The hook waits inside this one call, which stops its clock, until a side answers and the pane closes.
      const waiting = c.open(true)
      void cardWait(current)
      const closed = await waiting
      current.settled = true
      const value = closed.isPlaced && isObject(closed.value) ? (closed.value as PaneValue) : undefined
      if (value?.okId === current.okId && value.by === 'card') {
        outcome(current.okId, 'card', { allow: value.allow === true })
        return value.allow === true ? { decision: 'allow' } : { decision: 'deny', reason: 'The person refused this from Flech.' }
      }
      if (value?.okId === current.okId && value.by === 'machine') {
        void update(EVENTS.okAnsweredHere, { okId: current.okId, allow: value.allow === true })
        outcome(current.okId, 'pane', { allow: value.allow === true })
        return value.allow === true ? { decision: 'allow' } : { decision: 'deny', reason: 'The person refused this.' }
      }
      if (value?.okId === current.okId && value.by === 'stop') {
        outcome(current.okId, 'stop')
        return { decision: 'deny', reason: 'The person asked in Flech to stop this work.' }
      }
      hold = undefined
      if (value?.okId === current.okId && value.by === 'leave') {
        // The person chose "Leave it to Claude Code" (Enter as the pane opens does): its own prompt asks now.
        return unheld(c, e, verdict, 'left', current)
      }
      if (value?.by === 'gone') {
        outcome(current.okId, 'gone')
        return verdict
      }
      // Closed with no answer: the person's Escape or close mark (`person`), or the engine's (`unload`: an ended turn, a
      // reload, a drawing that failed). Claude Code's own prompt asks, and the card says to answer on the machine.
      const kind = closed.isPlaced ? closed.origin?.kind : undefined
      return unheld(c, e, verdict, kind === 'person' ? 'person-closed' : kind === 'unload' ? 'unload' : 'closed', current)
    } finally {
      if (hold === current) hold = undefined
    }
  }

  async function ran(toolUseId: string): Promise<void> {
    if (held?.unheldOk !== undefined && held.unheldOk.toolUseId === toolUseId) await clearUnheld(true)
  }

  async function turnStarted(id: string, text: string): Promise<void> {
    turnId = id
    idle = false
    const mine = held
    if (mine === undefined) return
    // The hand-over names its request: the turn it starts is the work's, even before submit resolves.
    if (!mine.working && text.includes(mine.requestId)) mine.working = true
    if (!mine.stopDone) {
      // A turn of the person's own, while the work waits behind it, is not the work's.
      if (mine.working) await update(EVENTS.turnStarted)
    } else if (mine.endWhenItStarts && mine.working && io !== undefined) {
      mine.endWhenItStarts = false
      try {
        await io.abort(id)
      } catch (fault) {
        debug(`turn.abort failed: ${String(fault)}`)
      }
      await update(EVENTS.stopped)
      void submit(STOP_TEXT, 'the stop')
    }
  }

  async function turnEnded(reason: string): Promise<void> {
    turnId = undefined
    if (held === undefined) return
    await clearUnheld()
    if (stopConfirmOnTurnEnd) {
      stopConfirmOnTurnEnd = false
      await update(EVENTS.stopped)
    } else if (!held.stopDone && held.working) {
      await update(EVENTS.turnEnded, { reason })
    }
  }

  /** The session holds this request already (the mod took it): the model's own take is answered here, never sent twice. */
  function holds(e: Json): string | undefined {
    const requestId = idOf(e.requestId)
    return requestId !== undefined && held !== undefined && held.requestId === requestId ? requestId : undefined
  }

  /** The model took a request itself (a session opened from Flech's link): this session holds it from now on. */
  function adopted(e: Json, text: string | undefined): void {
    let answer: Json | undefined
    try {
      const value: unknown = text === undefined ? undefined : JSON.parse(text)
      answer = isObject(value) ? value : undefined
    } catch {
      answer = undefined
    }
    // A refusal said as one (taken: false) is not adopted; any other answer is, and Flech's next check says whether
    // this session holds the request (held), so a take that was not this session's is let go there.
    const requestId = idOf(e.requestId)
    if (requestId === undefined || answer?.taken === false) return
    const taken = idOf(answer?.requestId) ?? requestId
    if (held?.requestId !== taken) held = newHeld(taken, true)
    pauseUntil = 0
  }

  /** The pane: what the OK is for, Allow and Deny. `close` is the render hook's own `$.ui.close` for this pane. */
  function drawPane({ Box, Text, Button }: Elements, close: (value: PaneValue) => Promise<unknown>): RenderElement {
    // h is the engine's JSX factory (a global); the module calls it directly, as JSX would.
    const el = (tag: (props: never) => RenderElement, props: Record<string, unknown> | null, ...children: unknown[]) =>
      h(tag, props, ...children) as RenderElement
    const current = hold
    if (current === undefined || current.settled) {
      return el(Box, { flexDirection: 'column' }, el(Text, { dimColor: true }, 'Nothing waits for your OK.'))
    }
    const answer = (allow: boolean) => () => settle({ by: 'machine', okId: current.okId, allow }, close)
    const leave = () => settle({ by: 'leave', okId: current.okId }, close)
    // Consent first: no key approves by itself. There are no hotkeys, and the focus the pane takes starts on "Leave it to
    // Claude Code", so Enter as it opens hands the OK to Claude Code's own prompt; Allow needs a move to it, then Enter or
    // a click. Escape leaves it to Claude Code too.
    return el(
      Box,
      { flexDirection: 'column' },
      el(Text, { bold: true }, PANE_TITLE),
      el(Text, null, 'Your agent asks for your OK to run:'),
      el(Text, { bold: true }, current.words),
      el(Text, { dimColor: true }, 'Work you started from Flech. Answer here or on its card in Flech: the first answer counts.'),
      el(
        Box,
        { flexDirection: 'row', columnGap: 2 },
        el(Button, { key: 'leave', label: 'Leave it to Claude Code', autoFocus: true, onPress: leave }),
        el(Button, { key: 'deny', label: 'Deny', onPress: answer(false) }),
        el(Button, { key: 'allow', label: 'Allow', onPress: answer(true) }),
      ),
    )
  }

  return {
    start,
    end,
    cleared,
    tick,
    check,
    ran,
    turnStarted,
    turnEnded,
    holds,
    adopted,
    drawPane,
    setIdle: (value: boolean) => {
      idle = value
    },
  }
}


export const register: Register = on => {
  const mod = createStartMod()

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    void mod
      .start(
        {
          connect: () => $.mcp.connect(FLECH.server),
          // asApp reaches the tools Flech keeps from the model; Claude Code 2.1.346's declarations lack the option.
          // @ts-ignore
          call: (server, tool, args) => $.mcp.call(server, tool, args, { asApp: true }),
          now: () => $.clock.now(),
          every: (ms, fn) => $.clock.every(ms, fn),
          surfaces: () => $.session.surfaces(),
          sessionId: () => $.session.id(),
          status: () => $.session.info().then(info => info.state?.status),
          remotes: folderPath => $.process.run(['git', 'remote', '-v'], { cwd: folderPath, timeoutMs: 5_000 }),
          submit: args => $.prompt.submit(args),
          abort: id => $.turn.abort({ turnId: id }),
          close: value => $.ui.close(value === undefined ? { id: PANE } : { id: PANE, value }),
          toast: text => $.ui.toast(text),
          log: text => $.ui.log(text, { to: 'debug' }),
        },
        e.cwd,
      )
      .catch(() => undefined)
    return started
  })

  on('session.end', async ($, e, next) => {
    // A /clear goes on under a new id and raises no session.start: the checks go on, under a new key.
    if (e.reason === 'clear') mod.cleared()
    else mod.end()
    return next(e)
  })

  on('session.state', async ($, e, next) => {
    mod.setIdle(e.status === 'idle')
    return next(e)
  })

  on('turn.start', async ($, e, next) => {
    const started = await next(e)
    if (e.agentId === undefined) void mod.turnStarted(e.turnId, e.text).catch(() => undefined)
    return started
  })

  on('turn.complete', async ($, e, next) => {
    const completed = await next(e)
    if (e.agentId === undefined) void mod.turnEnded(e.reason).catch(() => undefined)
    return completed
  })

  // The OK from the card: a hook that fails leaves the engine's own verdict, so the usual prompt shows.
  on('tool.check', async ($, e, next) => {
    const verdict = await next(e)
    // A plugin's own call is never an OK: nobody sees its ask, so the card must not either.
    if (!fromModel(next.origin?.plugin, e.tool_use_id)) return verdict
    return mod.check(e, verdict, {
      open: wait =>
        wait
          ? $.ui.open({ id: PANE, title: PANE_TITLE, focus: true, closeOnEscape: true, wait: true })
          : $.ui.open({ id: PANE, title: PANE_TITLE, focus: true, closeOnEscape: true }),
      close: () => $.ui.close({ id: PANE }),
      mode: () => $.state.get({ plugin: 'engine', key: 'mode' }).then(read => read.value),
      redact: text => $.session.redact(text),
    })
  }).catch(($, e, next) => next(e))

  on('tool.run', async ($, e, next) => {
    if (fromModel(next.origin?.plugin, e.tool_use_id)) void mod.ran(e.tool_use_id).catch(() => undefined)
    return next(e)
  }).catch(($, e, next) => next(e))

  // A session opened from Flech's link takes the request through the model; the mod adopts it.
  on('tool.call', { tool: FLECH.modelTake }, async ($, e, next) => {
    const mine = mod.holds(e as unknown as Json)
    if (mine !== undefined) {
      return { deny: `This session holds start request ${mine} already: the Flech plugin took it for this session, and Flech's working steps come next.` }
    }
    const ran = await next(e)
    if (ran.deny === undefined && ran.isError !== true) mod.adopted(e as unknown as Json, ran.text)
    return ran
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'Pane', requestId: PANE }, ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    return mod.drawPane({ Box, Text, Button } as unknown as Elements, value => $.ui.close({ id: PANE, value }))
  })
}
