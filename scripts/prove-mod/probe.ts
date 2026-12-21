// The proof's probe (scripts/prove-mod.sh): the hooks module of a second throwaway plugin, `flech-proof-probe`, loaded
// beside `flech-proof` (the plugin's own mod, pointed at a stand-in Flech on loopback). A plugin names one hooks module,
// hence a plugin of its own. It watches what the engine does and tells the stand-in, which decides each line; it changes
// nothing, every hook passing on what it was given. It shows the proof's current step on the status line and, when the
// step changes, as a toast.
//
// What it notes: the engine's version, the surfaces and the mode; the plugin's OAuth server (connect, a tool the model
// sees, unit.start.check with asApp, and whether the model's tool list holds that tool); every tool.check verdict with its
// approver and rule; every tool.run; the main loop's turns (their start's first 160 characters, how each ended).
//
// The engine takes `$` only as `$.noun.method(...)` at a call site, so the calls are spelled in closures.

import type { Register } from 'claude-code'

type McpResult = { content?: readonly unknown[]; isError?: boolean; structuredContent?: unknown }

const STAND_IN = 'flech-proof-probe'
const OAUTH = 'flech-oauth'
const MOD_PREFIX = 'mcp__plugin_flech-proof_flech-proof__'
const OAUTH_PREFIX = `mcp__plugin_flech-proof-probe_${OAUTH}__`
const CHECK = /unit[._]start[._]check$/
/** The proof's own commands, told apart by name only: no command's text reaches the stand-in. */
const STEPS: [RegExp, string][] = [
  [/^touch proof-ok\.txt$/, 'touch'],
  [/^echo flech-proof-rule$/, 'rule'],
  [/^sleep \d+$/, 'sleep'],
]
/** The mod's pane and the plugin that draws it, as the mod names them. */
const PANE = 'flech-ok'
const MOD = 'flech-proof'
const ID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/g

function stepOf(input: unknown): string | null {
  const command = typeof input === 'object' && input !== null ? (input as { command?: unknown }).command : undefined
  if (typeof command !== 'string') return null
  return STEPS.find(([pattern]) => pattern.test(command.trim()))?.[1] ?? null
}

function textOf(result: McpResult): string {
  const first = (result.content ?? [])[0] as { type?: string; text?: unknown } | undefined
  return first?.type === 'text' && typeof first.text === 'string' ? first.text.slice(0, 300) : ''
}

export const register: Register = on => {
  let note: ((what: string, fields: Record<string, unknown>) => Promise<void>) | undefined

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    void (async () => {
      const connected = await $.mcp.connect(STAND_IN)
      if (!connected.isConnected) {
        $.ui.toast(`Flech proof: the stand-in did not connect (${connected.reason}).`)
        return
      }
      const standIn = connected.server
      note = async (what, fields) => {
        try {
          const at = await $.clock.now()
          // @ts-ignore: asApp is in Claude Code 2.1.348's declarations, not 2.1.346's
          await $.mcp.call(standIn, 'proof.note', { what, at, ...fields }, { asApp: true })
        } catch (fault) {
          $.ui.log(`flech-proof-probe: a note was not taken: ${String(fault)}`, { to: 'debug' })
        }
      }
      let step = ''
      const poll = async () => {
        try {
          // @ts-ignore: asApp, as above
          const text = textOf(await $.mcp.call(standIn, 'proof.step', {}, { asApp: true }))
          if (text !== '' && text !== step) {
            step = text
            $.ui.status(text)
            $.ui.toast(text, { timeoutMs: 15_000 })
          }
        } catch {
          // the next poll tries again
        }
      }
      const info = await $.session.info().catch(() => undefined)
      const mode = await $.state.get({ plugin: 'engine', key: 'mode' }).then(read => read.value, () => undefined)
      await note('start', {
        version: (await $.session.version().catch(() => undefined))?.version,
        surfaces: [...(await $.session.surfaces().catch(() => []))],
        surface: e.surface,
        isInteractive: e.isInteractive,
        platform: info?.platform,
        mode,
      })
      $.clock.every(2_000, () => void poll())
      void poll()

      // The plugin's own OAuth server: connect (asking for a sign-in once), a tool the model sees, one it does not.
      const deadline = (await $.clock.now()) + 6 * 60_000
      let asked = false
      for (;;) {
        const oauth = await $.mcp.connect(OAUTH).catch(fault => ({ isConnected: false as const, reason: 'failed', message: String(fault) }))
        if (oauth.isConnected) {
          await note('oauth-connect', { isConnected: true, server: oauth.server })
          const calls: [string, Record<string, unknown>][] = [
            // Flech's accounts.list takes a page (dev, 21 December 2026).
            ['accounts.list', { page: 1 }],
            ['unit.start.check', { sessionKey: '0'.repeat(32), remotes: [], folder: 'flech-proof', idle: true, heldRequestId: null }],
          ]
          for (const [tool, args] of calls) {
            try {
              // @ts-ignore: asApp, as above
              const result: McpResult = await $.mcp.call(oauth.server, tool, args, { asApp: true })
              await note('oauth-call', { tool, isError: result.isError === true, text: textOf(result) })
            } catch (fault) {
              await note('oauth-call', { tool, rejected: String(fault).slice(0, 300) })
            }
          }
          const names = (await $.tool.list().catch(() => [])).map(tool => tool.name)
          await note('model-tools', {
            oauthCheckVisible: names.some(name => name.startsWith(OAUTH_PREFIX) && CHECK.test(name)),
            standInCheckVisible: names.some(name => name.startsWith(MOD_PREFIX) && CHECK.test(name)),
            standInSeen: names.some(name => name.startsWith(MOD_PREFIX)),
          })
          return
        }
        if (!asked) {
          asked = true
          await note('oauth-connect', { isConnected: false, reason: oauth.reason })
          if (oauth.reason === 'auth') {
            $.ui.toast(`Flech proof: type /mcp, choose plugin:flech-proof-probe:${OAUTH} and sign in, as you do for Flech.`, { timeoutMs: 30_000 })
          }
        }
        if (oauth.reason !== 'auth' || (await $.clock.now()) > deadline) {
          await note('oauth-gave-up', { reason: oauth.reason })
          return
        }
        await new Promise<void>(resolve => $.clock.after(10_000, resolve))
      }
    })().catch(fault => $.ui.log(`flech-proof-probe: ${String(fault)}`, { to: 'debug' }))
    return started
  })

  on('tool.check', async ($, e, next) => {
    const verdict = await next(e)
    void note?.('check', {
      tool: e.tool,
      step: stepOf(e.input),
      // Who raised the call: the mod takes only `engine` (the model's) as an OK, so this is what proves it on a real build.
      origin: next.origin?.plugin ?? null,
      originTier: next.origin?.tier ?? null,
      toolUseId: e.tool_use_id,
      approver: e.approver ?? null,
      decision: verdict.decision,
      rule: verdict.rule ?? null,
      hook: verdict.hook ?? null,
      setting: verdict.setting ?? null,
      ceiling: e.ceiling ?? null,
      agentId: e.agentId ?? null,
    })
    return verdict
  }).catch(($, e, next) => next(e))

  on('tool.run', async ($, e, next) => {
    const ran = await next(e)
    // At tool.run a built-in tool's arguments sit on the event itself (`e.command`), at tool.check under `input`.
    void note?.('run', { tool: e.tool, step: stepOf(e), origin: next.origin?.plugin ?? null, toolUseId: e.tool_use_id, denied: ran.deny !== undefined, isError: ran.isError === true })
    return ran
  }).catch(($, e, next) => next(e))

  // The mod's pane, seen from outside it: whether it was placed, and how it closed (who closed it, and the mod's own
  // `by`: card, machine, stop, gone). Heard only if the engine runs this plugin's hooks on the mod's $.ui.open.
  on('ui.open', { id: PANE }, async ($, e, next) => {
    const answered = await next(e)
    const opened = answered.value
    if (opened === undefined) {
      void note?.('pane-open', { wait: e.wait === true, refused: true })
      return answered
    }
    const value = opened.isPlaced && typeof opened.value === 'object' && opened.value !== null ? (opened.value as { by?: unknown; allow?: unknown }) : undefined
    void note?.('pane-open', {
      wait: e.wait === true,
      isPlaced: opened.isPlaced,
      notPlaced: opened.isPlaced ? null : /column/.test(opened.reason) ? 'narrow' : 'other',
      closedBy: opened.isPlaced ? (opened.origin?.kind ?? null) : null,
      by: typeof value?.by === 'string' ? value.by : null,
      allow: typeof value?.allow === 'boolean' ? value.allow : null,
    })
    return answered
  }).catch(($, e, next) => next(e))

  // A press on the pane's Allow or Deny (a click, its hotkey or a key the focused pane took: the engine does not say which).
  on('ui.press', { plugin: MOD }, async ($, e, next) => {
    const pressed = await next(e)
    if (e.requestId === PANE) void note?.('pane-press', { element: e.element, surface: e.surface })
    return pressed
  }).catch(($, e, next) => next(e))

  on('turn.start', async ($, e, next) => {
    const started = await next(e)
    // The head shows how the engine frames a plugin's prompt; the ids say whose hand-over the turn is (the frame comes first,
    // so a request's id can lie past the head).
    if (e.agentId === undefined) void note?.('turn-start', { turnId: e.turnId, head: e.text.slice(0, 160), ids: [...new Set(e.text.match(ID) ?? [])].slice(0, 8) })
    return started
  })

  on('turn.complete', async ($, e, next) => {
    const completed = await next(e)
    if (e.agentId === undefined) void note?.('turn-complete', { turnId: e.turnId, reason: e.reason, isAborted: e.isAborted })
    return completed
  })
}
