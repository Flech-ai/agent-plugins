// The plugin's mod (hooks/start-mod.ts), run on Node against a stand-in engine and a stand-in Flech.
//
//   node --no-warnings tests/mod/start-mod.test.mjs <plugin folder>/hooks/start-mod.ts <plugin> <server>
//
// scripts/test_hooks.py runs it for every built plugin that has the mod (and so does build.py --self-test). Node 22.18 or
// later reads the module's TypeScript as it is (type stripping). Nothing here runs Claude Code, signs in or uses the network:
// every `$` call the mod makes is answered here, the way the declarations in claude-code.d.ts say the engine answers it.
// It prints one "ok:" line per case and, last, "TEXTS <json>": every text the mod hands a session or the model, which
// test_hooks.py holds to the plugin's wording rules. It exits 1 on the first case that fails.

import { pathToFileURL } from 'node:url'

const [modulePath, plugin, server] = process.argv.slice(2)
if (!modulePath || !plugin || !server) {
  console.error('usage: start-mod.test.mjs <hooks/start-mod.ts> <plugin> <server>')
  process.exit(2)
}

// The engine's JSX factory, a global in a mod's environment: plain data here, so a test can walk the tree.
globalThis.h = (tag, props, ...children) => ({ tag, props: props ?? {}, children: children.flat() })

const mod = await import(pathToFileURL(modulePath).href)
const texts = []
const SECRET = 'ghp_SECRETTOKEN123'
const REQUEST = '0193c0de-0000-7000-8000-00000000f001'
const OTHER_REQUEST = '0193c0de-0000-7000-8000-00000000f002'
const UNIT = '0193c0de-0000-7000-8000-00000000b001'
const VERSION = '0193c0de-0000-7000-8000-00000000b011'
const REPORT = '0193c0de-0000-7000-8000-00000000c002'
const MAIN_TURN = 'turn-1'

let failed = false
function check(condition, what) {
  if (!condition) throw new Error(what)
}
async function test(name, body) {
  try {
    await body()
    console.log(`ok: ${name}`)
  } catch (fault) {
    failed = true
    console.log(`FAIL: ${name}: ${fault instanceof Error ? fault.message : String(fault)}`)
  }
}
async function settle() {
  for (let i = 0; i < 30; i += 1) await new Promise(resolve => setImmediate(resolve))
}

// ---------------------------------------------------------------------------------------------------------------
// The stand-ins.

function standInFlech() {
  const flech = {
    calls: [],
    /** unit.start.check's answer, or a function of its arguments; a throw is a failed call. */
    check: () => ({ offer: null, held: null }),
    take: args => ({ taken: true, requestId: args.requestId, unitId: UNIT, versionId: VERSION, note: 'The first screen only.', instruction: '' }),
    /** How each answer comes back: structured, or as JSON text (both are read). */
    structured: false,
    waits: [],
    failUpdates: false,
    failWaits: 0,
    respond(tool, args) {
      flech.calls.push({ tool, args })
      if (tool === 'unit.start.check') return flech.answer(typeof flech.check === 'function' ? flech.check(args) : flech.check)
      if (tool === 'unit.start.take') return flech.answer(flech.take(args))
      if (tool === 'unit.start.update') {
        if (flech.failUpdates) return Promise.reject(new Error('update refused'))
        return flech.answer({ ok: true })
      }
      if (tool === 'unit.start.wait') {
        if (flech.failWaits > 0) {
          flech.failWaits -= 1
          return Promise.reject(new Error('wait failed'))
        }
        // The real tool answers within 20 s; here it answers when the test says so.
        return new Promise(resolve => flech.waits.push(answer => resolve(flech.answer(answer))))
      }
      return Promise.reject(new Error(`no tool ${tool}`))
    },
    answer(value) {
      if (value instanceof Error) return Promise.reject(value)
      return Promise.resolve(
        flech.structured ? { content: [], structuredContent: value } : { content: [{ type: 'text', text: JSON.stringify(value) }] },
      )
    },
    answerCard(answer) {
      const waiting = flech.waits.shift()
      check(waiting !== undefined, 'no unit.start.wait was waiting')
      waiting({ answer })
    },
    of(tool) {
      return flech.calls.filter(call => call.tool === tool)
    },
    updates() {
      return flech.of('unit.start.update').map(call => call.args)
    },
  }
  return flech
}

function standInEngine(flech, options = {}) {
  const engine = {
    now: 1_000_000,
    timers: [],
    submitted: [],
    aborted: [],
    toasts: [],
    logs: [],
    opened: [],
    closed: [],
    waitingPane: undefined,
    placed: options.placed ?? true,
    mode: options.mode ?? 'default',
    surfaces: options.surfaces ?? ['terminal'],
    remoteV: options.remoteV ?? `origin\thttps://x-access-token:${SECRET}@github.com/acme/shop.git (fetch)\norigin\thttps://x-access-token:${SECRET}@github.com/acme/shop.git (push)\n`,
    connect: options.connect ?? { isConnected: true, server: `plugin:${plugin}:${server}` },
    connectKeys: [],
    abortFails: false,
    submitFails: false,
    /** A hand-over waits (the session is busy) until the test lets it enter. */
    holdSubmits: false,
    heldSubmits: [],
    dropSubmits: false,
    stateKeys: [],
    redactFails: false,
    $: undefined,
  }
  engine.$ = {
    mcp: {
      connect: async key => {
        engine.connectKeys.push(key)
        return engine.connect
      },
      call: async (to, tool, args, callOptions) => {
        check(to === engine.connect.server, `called ${to}, not the connected server`)
        check(callOptions?.asApp === true, `${tool} called without asApp`)
        return flech.respond(tool, args)
      },
    },
    clock: {
      now: async () => engine.now,
      every: (ms, fn) => {
        const timer = { ms, fn, cancelled: false, cancel: () => (timer.cancelled = true) }
        engine.timers.push(timer)
        return timer
      },
    },
    session: {
      surfaces: async () => engine.surfaces,
      id: async () => 'session-one',
      info: async () => ({ state: { status: 'idle' } }),
      redact: async text => {
        if (engine.redactFails) throw new Error('redact failed')
        return text.split(SECRET).join('[redacted]')
      },
    },
    process: {
      run: async (argv, runOptions) => {
        check(argv.join(' ') === 'git remote -v', `ran ${argv.join(' ')}`)
        check(typeof runOptions?.cwd === 'string', 'git ran without the working folder')
        return { exitCode: 0, stdout: engine.remoteV, stderr: '' }
      },
    },
    prompt: {
      submit: async args => {
        if (engine.submitFails) throw new Error('refused')
        if (engine.dropSubmits) return { drop: 'a Stop stands' }
        engine.submitted.push(args)
        texts.push(args.text)
        if (engine.holdSubmits) return new Promise(resolve => engine.heldSubmits.push(() => resolve({ text: args.text })))
        return { text: args.text }
      },
    },
    turn: {
      abort: async args => {
        engine.aborted.push(args)
        if (engine.abortFails) throw new Error('no such turn')
      },
    },
    state: {
      get: async ref => {
        engine.stateKeys.push(ref)
        return { value: ref.plugin === 'engine' && ref.key === 'mode' ? engine.mode : undefined, version: 1 }
      },
    },
    ui: {
      open: async args => {
        engine.opened.push(args)
        if (!engine.placed) return { isPlaced: false, reason: 'narrow' }
        if (!args.wait) return { isPlaced: true }
        return new Promise(resolve => (engine.waitingPane = resolve))
      },
      close: async args => {
        engine.closed.push(args)
        const waiting = engine.waitingPane
        engine.waitingPane = undefined
        if (waiting) waiting({ isPlaced: true, origin: 'plugin', value: args.value })
      },
      resolve: () => ({ Box: props => props, Text: props => props, Button: props => props }),
      toast: text => engine.toasts.push(text),
      log: text => engine.logs.push(text),
    },
  }
  /** The person closes the pane (Escape or its close mark): no value. */
  engine.personCloses = () => {
    const waiting = engine.waitingPane
    engine.waitingPane = undefined
    check(waiting !== undefined, 'no pane was waiting')
    waiting({ isPlaced: true, origin: { kind: 'person' } })
  }
  /** The engine closes the pane itself (an ended turn, a reload, a drawing that failed): no value. */
  engine.engineCloses = () => {
    const waiting = engine.waitingPane
    engine.waitingPane = undefined
    check(waiting !== undefined, 'no pane was waiting')
    waiting({ isPlaced: true, origin: { kind: 'unload' } })
  }
  return engine
}

/** The hooks register() adds, as the engine keeps them. */
function registered() {
  const hooks = []
  const on = (event, matcherOrHook, maybeHook) => {
    const entry = { event, matcher: maybeHook ? matcherOrHook : undefined, hook: maybeHook ?? matcherOrHook, caught: undefined }
    hooks.push(entry)
    const chain = {
      catch: handler => {
        entry.caught = handler
        return chain
      },
    }
    return chain
  }
  mod.register(on, {})
  const find = (event, filter = () => true) => {
    const found = hooks.find(entry => entry.event === event && filter(entry))
    check(found !== undefined, `no ${event} hook`)
    return found
  }
  return { hooks, find }
}

/** A session with the mod loaded: started, one check made. */
async function session(options = {}) {
  const flech = standInFlech()
  Object.assign(flech, options.flech ?? {})
  const engine = standInEngine(flech, options)
  const { hooks, find } = registered()
  const fire = (event, input, next = async () => ({}), filter) => find(event, filter).hook(engine.$, input, next)
  await fire('session.start', { cwd: options.cwd ?? '/home/someone/work/shop', surface: 'terminal', isInteractive: true })
  await settle()
  const tick = async () => {
    const timer = engine.timers.at(-1)
    check(timer !== undefined, 'no timer')
    timer.fn()
    await settle()
  }
  return { flech, engine, hooks, find, fire, tick }
}

const ask = { decision: 'ask' }
function okInput(extra = {}) {
  return { tool: 'Bash', input: { command: `deploy --token ${SECRET}` }, tool_use_id: 'toolu_1', approver: 'person', ...extra }
}

/** A session that took REQUEST and is running its turn. */
async function working(options = {}) {
  const s = await session({
    ...options,
    flech: { check: () => ({ offer: { requestId: REQUEST }, held: null }), ...(options.flech ?? {}) },
  })
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST } })
  await s.fire('turn.start', { text: 'x', turnId: MAIN_TURN }, async () => ({}))
  await settle()
  return s
}

// ---------------------------------------------------------------------------------------------------------------
// The cases.

await test('the names are in one place and the model take matches only this plugin\'s server', async () => {
  check(mod.FLECH.check === 'unit.start.check' && mod.FLECH.take === 'unit.start.take', 'tool names')
  check(mod.FLECH.update === 'unit.start.update' && mod.FLECH.wait === 'unit.start.wait', 'tool names')
  check(mod.FLECH.plugin === plugin && mod.FLECH.server === server, 'plugin and server names')
  const take = mod.FLECH.modelTake
  check(take.test(`mcp__plugin_${plugin}_${server}__unit_start_take`), 'the plugin server\'s take')
  check(take.test(`mcp__${server}__unit_start_take`) && take.test(`mcp__${server}__unit.start.take`), 'a server added by hand')
  check(!take.test(`mcp__plugin_other_${server}__unit_start_take`), 'another plugin\'s server')
  check(!take.test(`mcp__${server}__unit_start_check`) && !take.test(`mcp__${server}x__unit_start_take`), 'another tool')
})

await test('remotes are cleaned as session-start.sh cleans them', async () => {
  check(mod.cleanRemote(`https://x-access-token:${SECRET}@github.com/acme/shop.git`) === 'https://github.com/acme/shop.git', 'token')
  check(mod.cleanRemote(`https://${SECRET}@github.com/acme/shop.git`) === 'https://github.com/acme/shop.git', 'token as user')
  check(mod.cleanRemote(`git:${SECRET}@github.com:acme/shop.git`) === undefined, 'scp with a password is left out')
  check(mod.cleanRemote('git@github.com:acme/shop.git') === 'github.com:acme/shop.git', 'scp user')
  check(mod.cleanRemote('ssh://git@github.com/acme/other.git') === 'ssh://github.com/acme/other.git', 'ssh user')
  check(mod.cleanRemote('/Users/someone/private/repo') === undefined, 'a local path')
  const listed = mod.remotesOf('a\thttps://github.com/a/1.git (fetch)\na\thttps://github.com/a/1.git (push)\nb\tgit@github.com:a/2.git (fetch)\nc\t/x (fetch)\nd\thttps://github.com/a/3.git (fetch)\ne\thttps://github.com/a/4.git (fetch)\n')
  check(JSON.stringify(listed) === JSON.stringify(['https://github.com/a/1.git', 'github.com:a/2.git', 'https://github.com/a/3.git']), `three fetch remotes, got ${JSON.stringify(listed)}`)
  check(mod.folderOf('/home/someone/work/shöp/') === 'sh?p', 'folder name in ASCII')
  check(mod.folderOf(`/x/${'a'.repeat(90)}`).length === 60, 'folder name cut to 60')
})

await test('session.start connects to the plugin\'s own server and checks in every 5 s with ids, the folder and cleaned remotes', async () => {
  const s = await session()
  check(JSON.stringify(s.engine.connectKeys) === JSON.stringify([server]), `connected to ${s.engine.connectKeys}`)
  check(s.engine.timers.length === 1 && s.engine.timers[0].ms === 5000, 'one 5 s timer')
  const checks = s.flech.of('unit.start.check')
  check(checks.length === 1, `checked ${checks.length} times at start`)
  const args = checks[0].args
  check(/^[0-9a-f]{32}$/.test(args.sessionKey), `session key ${args.sessionKey}`)
  check(JSON.stringify(args.remotes) === JSON.stringify(['https://github.com/acme/shop.git']), `remotes ${JSON.stringify(args.remotes)}`)
  check(args.folder === 'shop' && args.idle === true && args.heldRequestId === null, `fields ${JSON.stringify(args)}`)
  check(!JSON.stringify(s.flech.calls).includes(SECRET) && !JSON.stringify(s.flech.calls).includes('/home/someone'), 'a token or a path was sent')
  await s.tick()
  check(s.flech.of('unit.start.check').length === 2, 'the timer checks again')
  check(s.flech.of('unit.start.check')[1].args.sessionKey === args.sessionKey, 'the key stays')
  const again = await session()
  check(again.flech.of('unit.start.check')[0].args.sessionKey === args.sessionKey, 'a reload of the module keeps the session\'s key')
})

await test('a session nothing draws (claude -p), a folder with no remote, or a server not signed in checks nothing in', async () => {
  const headless = await session({ surfaces: [] })
  check(headless.flech.calls.length === 0, 'claude -p checked in')
  const bare = await session({ remoteV: '' })
  check(bare.flech.calls.length === 0, 'a folder with no remote checked in')
  const signedOut = await session({ connect: { isConnected: false, reason: 'auth', message: 'sign in' } })
  check(signedOut.flech.calls.length === 0, 'checked in without a connection')
  signedOut.engine.connect = { isConnected: true, server: `plugin:${plugin}:${server}` }
  await signedOut.tick()
  check(signedOut.engine.connectKeys.length === 1, 'asked to connect again within a minute')
  signedOut.engine.now += 60_000
  await signedOut.tick()
  check(signedOut.engine.connectKeys.length === 2 && signedOut.flech.of('unit.start.check').length === 1, 'did not connect and check after a minute')
})

await test('failed checks back off, and a good one resets the pace', async () => {
  const s = await session({ flech: { check: () => new Error('down') } })
  check(s.flech.of('unit.start.check').length === 1, 'first check')
  await s.tick()
  check(s.flech.of('unit.start.check').length === 1, 'checked again during the pause')
  s.engine.now += 10_000
  await s.tick()
  check(s.flech.of('unit.start.check').length === 2, 'no check after the pause')
  s.engine.now += 10_000
  await s.tick()
  check(s.flech.of('unit.start.check').length === 2, 'the second pause is not longer')
  s.flech.check = () => ({ offer: null, held: null })
  s.engine.now += 30_000
  await s.tick()
  await s.tick()
  check(s.flech.of('unit.start.check').length === 4, 'a good check did not reset the pace')
  check(s.engine.logs.every(line => line.startsWith(`${plugin}: `)), 'debug lines name the plugin')
  check(s.engine.toasts.length === 0, 'a failed check showed something on the machine')
})

await test('an offer is taken, then handed over as from the plugin, never as the person, once', async () => {
  const s = await session({ flech: { check: () => ({ offer: { requestId: REQUEST }, held: null }) } })
  const takes = s.flech.of('unit.start.take')
  check(takes.length === 1 && takes[0].args.requestId === REQUEST && takes[0].args.sessionKey.length === 32, 'one take with the key')
  check(s.engine.submitted.length === 1, `submitted ${s.engine.submitted.length}`)
  const sent = s.engine.submitted[0]
  check(!('asUser' in sent) && !('consent' in sent), 'submitted as the person')
  check(sent.text.includes('Flech plugin') && sent.text.includes('did not type'), 'not named as from the plugin')
  check(sent.text.includes(REQUEST) && sent.text.includes(UNIT) && sent.text.includes('> The first screen only.'), 'ids and the quoted note')
  check(sent.text.length < 1400, `the brief is ${sent.text.length} characters`)
  s.flech.check = () => ({ offer: { requestId: REQUEST }, held: { requestId: REQUEST } })
  await s.tick()
  check(s.flech.of('unit.start.take').length === 1 && s.engine.submitted.length === 1, 'taken or handed over twice')
  check(s.flech.of('unit.start.check').at(-1).args.heldRequestId === REQUEST, 'the check does not name the held request')
})

await test('Flech\'s own instruction is handed over when the take gives one, and a refused take hands nothing', async () => {
  // Flech's own instruction is Flech's text; this stand-in is worded so the plugin's wording check can read the whole hand-over.
  const instruction = 'The request x is for Unit y, and Flech\'s working steps follow.'
  const s = await session({ flech: { check: () => ({ offer: { requestId: REQUEST }, held: null }), structured: true, take: args => ({ taken: true, requestId: args.requestId, instruction }) } })
  check(s.engine.submitted.length === 1 && s.engine.submitted[0].text.endsWith(instruction), 'the instruction')
  const refused = await session({ flech: { check: () => ({ offer: { requestId: REQUEST }, held: null }), take: () => ({ taken: false, reason: 'taken by another session' }) } })
  check(refused.engine.submitted.length === 0, 'a refused take was handed over')
})

await test('a hand-over the engine refuses is said on the machine', async () => {
  const s = await session()
  s.engine.submitFails = true
  s.flech.check = () => ({ offer: { requestId: REQUEST }, held: null })
  await s.tick()
  check(s.flech.of('unit.start.take').length === 1, 'not taken')
  check(s.engine.toasts.length === 1 && s.engine.toasts[0].includes('Flech'), `toasts ${JSON.stringify(s.engine.toasts)}`)
  texts.push(...s.engine.toasts)
})

await test('an answer from the card is handed over once, quoted, then reported as handed over', async () => {
  const s = await working()
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, answers: [{ reportId: REPORT, text: 'Only the first screen.\nKeep the old one.' }] } })
  await s.tick()
  await s.tick()
  const answers = s.engine.submitted.filter(sent => sent.text.includes('answer'))
  check(answers.length === 1, `handed over ${answers.length} times`)
  check(answers[0].text.includes('> Only the first screen.\n> Keep the old one.') && !('asUser' in answers[0]), 'quoted, from the plugin')
  const handed = s.flech.updates().filter(u => u.event === 'answer-handed-over')
  check(handed.length === 1 && handed[0].reportId === REPORT && handed[0].requestId === REQUEST, 'reported once')
})

await test('Stop before the work started leaves the person\'s own turn alone and ends the work\'s turn as it starts', async () => {
  const s = await session()
  await s.fire('turn.start', { text: 'the person\'s own question', turnId: 'their-turn' })
  s.engine.holdSubmits = true
  s.flech.check = () => ({ offer: { requestId: REQUEST }, held: null })
  await s.tick()
  check(s.engine.heldSubmits.length === 1, 'the work was not handed over while busy')
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, stopAsked: true } })
  await s.tick()
  check(s.engine.aborted.length === 0, 'ended the person\'s own turn')
  check(s.flech.updates().every(u => u.event !== 'turn-started' && u.event !== 'turn-ended'), 'told the person\'s own turn as the work\'s')
  check(s.flech.updates().every(u => u.event !== 'stopped'), 'said stopped before any turn of the work ended')
  await s.fire('turn.complete', { reason: 'answer', turnId: 'their-turn', isAborted: false, durationMs: 5 })
  await s.fire('turn.start', { text: s.engine.submitted[0].text, turnId: 'work-turn' })
  await settle()
  check(s.engine.aborted.length === 1 && s.engine.aborted[0].turnId === 'work-turn', `aborted ${JSON.stringify(s.engine.aborted)}`)
  check(s.flech.updates().filter(u => u.event === 'stopped').length === 1, 'stopped not told once')
  s.engine.heldSubmits.shift()()
  await settle()
  check(s.engine.aborted.length === 1, 'aborted twice')
})

await test('a hand-over the engine drops is told to Flech', async () => {
  const s = await session()
  s.engine.dropSubmits = true
  s.flech.check = () => ({ offer: { requestId: REQUEST }, held: null })
  await s.tick()
  check(s.flech.updates().some(u => u.event === 'hand-over-failed' && u.requestId === REQUEST), 'not told')
  check(s.engine.toasts.length === 1, 'not said on the machine')
})

await test('turns of the main loop are told to Flech while a request is held; a subagent\'s are not', async () => {
  const s = await working()
  check(s.flech.updates().some(u => u.event === 'turn-started'), 'turn start')
  await s.fire('turn.start', { text: 'x', turnId: 'sub', agentId: 'agent-1' })
  await s.fire('turn.complete', { reason: 'answer', turnId: 'sub', agentId: 'agent-1', isAborted: false, durationMs: 1 })
  await s.fire('turn.complete', { reason: 'answer', turnId: MAIN_TURN, isAborted: false, durationMs: 5 })
  await settle()
  const events = s.flech.updates().map(u => u.event)
  check(events.filter(e => e === 'turn-started').length === 1, `subagent turn told: ${events}`)
  const ended = s.flech.updates().filter(u => u.event === 'turn-ended')
  check(ended.length === 1 && ended[0].reason === 'answer', 'turn end with its reason')
  const idle = await session()
  await idle.fire('turn.start', { text: 'x', turnId: 't' })
  await settle()
  check(idle.flech.of('unit.start.update').length === 0, 'told a turn without a request')
})

await test('Stop ends the running turn, tells Flech, and hands over why', async () => {
  const s = await working()
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, stopAsked: true } })
  await s.tick()
  check(s.engine.aborted.length === 1 && s.engine.aborted[0].turnId === MAIN_TURN, 'turn.abort with the running turn')
  check(s.flech.updates().filter(u => u.event === 'stopped').length === 1, 'stopped told once')
  check(s.engine.submitted.at(-1).text === mod.STOP_TEXT && !('asUser' in s.engine.submitted.at(-1)), 'the stop handed over')
  await s.tick()
  check(s.engine.aborted.length === 1 && s.flech.updates().filter(u => u.event === 'stopped').length === 1, 'stopped twice')
})

await test('a Stop the engine cannot abort enters the turn, and its end confirms it', async () => {
  const s = await working()
  s.engine.abortFails = true
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, stopAsked: true } })
  await s.tick()
  check(s.flech.updates().every(u => u.event !== 'stopped'), 'said stopped before the turn ended')
  const entered = s.engine.submitted.at(-1)
  check(entered.text === mod.STOP_TEXT && entered.wait === false, 'the stop entered the running turn')
  await s.fire('turn.complete', { reason: 'answer', turnId: MAIN_TURN, isAborted: false, durationMs: 5 })
  await settle()
  check(s.flech.updates().filter(u => u.event === 'stopped').length === 1, 'the turn\'s end did not confirm it')
})

await test('the model\'s own take (a session opened from a link) is adopted; a second take of a held request is answered here', async () => {
  const s = await session()
  const callHook = s.find('tool.call', entry => entry.matcher?.tool instanceof RegExp)
  check(callHook.matcher.tool === mod.FLECH.modelTake && callHook.caught !== undefined, 'the take hook and its catch')
  const input = { tool: `mcp__plugin_${plugin}_${server}__unit_start_take`, tool_use_id: 'toolu_t', requestId: REQUEST }
  let ran = 0
  const result = await callHook.hook(s.engine.$, input, async () => {
    ran += 1
    return { result: {}, text: JSON.stringify({ taken: true, requestId: REQUEST, unitId: UNIT }), ref: 1 }
  })
  check(ran === 1 && result.ref === 1, 'the take did not run, or its result was changed')
  // Flech binds the request to the session that names it, as the person's own.
  s.flech.check = args => ({ offer: null, held: args.heldRequestId ? { requestId: args.heldRequestId } : null })
  await s.tick()
  check(s.flech.of('unit.start.check').at(-1).args.heldRequestId === REQUEST, 'not adopted')
  const again = await callHook.hook(s.engine.$, input, async () => {
    ran += 1
    return { result: {} }
  })
  check(ran === 1 && typeof again.deny === 'string' && again.deny.includes(REQUEST), 'a held request was taken twice')
  texts.push(again.deny)
  const t = await session()
  const hook = t.find('tool.call', entry => entry.matcher?.tool instanceof RegExp)
  await hook.hook(t.engine.$, input, async () => ({ result: {}, text: JSON.stringify({ taken: false, reason: 'gone' }) }))
  await hook.hook(t.engine.$, input, async () => ({ deny: 'refused by a rule' }))
  await t.tick()
  check(t.flech.of('unit.start.check').at(-1).args.heldRequestId === null, 'a refused take was adopted')
})

// ---- the OK

await test('an OK while working is held: the card answers Allow, the pane closes, the call runs', async () => {
  const s = await working()
  const checkHook = s.find('tool.check')
  check(checkHook.caught !== undefined, 'tool.check has no catch')
  const verdict = checkHook.hook(s.engine.$, okInput(), async () => ask)
  await settle()
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 1 && asked[0].canHold === true, `ok-asked ${JSON.stringify(asked)}`)
  check(asked[0].words === 'deploy --token [redacted]', `words ${asked[0].words}`)
  check(s.engine.opened.length === 2 && s.engine.opened[1].wait === true && s.engine.opened[1].focus === true, 'the pane did not wait')
  check(s.flech.of('unit.start.wait').at(-1).args.okId === asked[0].okId, 'the card is not asked for this OK')
  s.flech.answerCard('allow')
  const decided = await verdict
  check(decided.decision === 'allow', `decided ${JSON.stringify(decided)}`)
  check(s.engine.closed.at(-1).value.by === 'card', 'the pane was not closed by the card')
  check(s.flech.updates().every(u => u.event !== 'ok-answered-here'), 'told Flech an answer it gave')
})

await test('the card refuses: deny, with a reason', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  s.flech.answerCard('deny')
  const decided = await verdict
  check(decided.decision === 'deny' && typeof decided.reason === 'string', `decided ${JSON.stringify(decided)}`)
  texts.push(decided.reason)
})

await test('the person answers in the pane first: Flech is told, and the card\'s later answer changes nothing', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  const render = s.find('ui.render')
  check(render.matcher.component === 'Pane' && render.matcher.requestId === mod.PANE, 'the pane\'s render hook')
  const tree = render.hook(s.engine.$, { component: 'Pane', requestId: mod.PANE, surface: 'terminal' })
  const buttons = []
  const walk = node => {
    if (node && typeof node === 'object') {
      if (typeof node.props?.onPress === 'function') buttons.push(node.props)
      ;(node.children ?? []).forEach(walk)
    }
  }
  walk(tree)
  const words = JSON.stringify(tree)
  check(words.includes('deploy --token [redacted]') && !words.includes(SECRET), 'the pane shows the words')
  const allow = buttons.find(b => b.key === 'allow')
  check(allow !== undefined && buttons.some(b => b.key === 'deny'), 'Allow and Deny')
  allow.onPress({})
  const decided = await verdict
  check(decided.decision === 'allow', `decided ${JSON.stringify(decided)}`)
  await settle()
  const here = s.flech.updates().filter(u => u.event === 'ok-answered-here')
  check(here.length === 1 && here[0].allow === true, `ok-answered-here ${JSON.stringify(here)}`)
  s.flech.answerCard('deny')
  await settle()
  check(s.engine.closed.length === 1, 'closed twice')
})

await test('the card\'s answer can come with a check too, and the first answer counts', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  const okId = s.flech.updates().find(u => u.event === 'ok-asked').okId
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, okAnswer: { okId, allow: false } } })
  await s.tick()
  const decided = await verdict
  check(decided.decision === 'deny', `decided ${JSON.stringify(decided)}`)
  s.flech.answerCard('allow')
  await settle()
  check(s.engine.closed.length === 1, 'a second answer closed the pane again')
})

await test('Escape leaves it to Claude Code\'s prompt, and the card says to answer on the machine', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  s.engine.personCloses()
  const decided = await verdict
  check(decided === ask, `decided ${JSON.stringify(decided)}`)
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 2 && asked[1].canHold === false && asked[1].okId === asked[0].okId, `ok-asked ${JSON.stringify(asked)}`)
  await s.fire('tool.run', { tool: 'Bash', tool_use_id: 'toolu_1', input: {} }, async () => ({ result: {} }))
  await settle()
  const cleared = s.flech.updates().filter(u => u.event === 'ok-answered-here')
  check(cleared.length === 1 && cleared[0].allow === true && cleared[0].okId === asked[0].okId, 'the run did not clear the card')
})

await test('a pane that cannot be drawn: Claude Code asks, the card says "Answer it on your machine."', async () => {
  const s = await working({ placed: false })
  const decided = await s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  check(decided === ask, 'the verdict was changed')
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 1 && asked[0].canHold === false, `ok-asked ${JSON.stringify(asked)}`)
  check(s.flech.of('unit.start.wait').length === 0, 'waited on the card for an OK it cannot answer')
  await s.fire('turn.complete', { reason: 'answer', turnId: MAIN_TURN, isAborted: false, durationMs: 5 })
  await settle()
  const cleared = s.flech.updates().filter(u => u.event === 'ok-answered-here')
  check(cleared.length === 1 && cleared[0].allow === undefined, 'the turn\'s end did not clear it (outcome unknown)')
})

await test('no hold for an ask rule, a ceiling, a hook\'s or a setting\'s ask, auto or plan mode, or a question only the person answers', async () => {
  const cases = [
    ['an ask rule', okInput(), { decision: 'ask', rule: 'Bash(deploy:*)' }, {}],
    ['a hook\'s ask', okInput(), { decision: 'ask', hook: 'x' }, {}],
    ['a setting\'s ask', okInput(), { decision: 'ask', setting: 'x' }, {}],
    ['another plugin\'s ask', okInput(), { decision: 'ask', plugin: 'x' }, {}],
    ['a ceiling', okInput({ ceiling: 'managed' }), ask, {}],
    ['the host approves', okInput({ approver: 'host' }), ask, {}],
    ['a file call', okInput({ op: 'fs.write' }), ask, {}],
    ['auto mode', okInput(), ask, { mode: 'auto' }],
    ['plan mode', okInput(), ask, { mode: 'plan' }],
    ['a question', { tool: 'AskUserQuestion', input: { questions: [] }, tool_use_id: 'toolu_q', approver: 'person' }, ask, {}],
  ]
  for (const [what, input, given, options] of cases) {
    const s = await working(options)
    const decided = await s.find('tool.check').hook(s.engine.$, input, async () => given)
    check(decided === given, `${what}: the verdict was changed`)
    check(s.engine.opened.length === 0, `${what}: a pane was opened`)
    const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
    check(asked.length === 1 && asked[0].canHold === false, `${what}: the card was not told to answer on the machine`)
  }
  const nobody = await working()
  const unasked = okInput({ approver: undefined })
  check((await nobody.find('tool.check').hook(nobody.engine.$, unasked, async () => ask)) === ask, 'nobody to ask: verdict changed')
  check(nobody.flech.updates().every(u => u.event !== 'ok-asked'), 'nobody to ask, and the card was told to answer on the machine')
  const s = await working()
  const allowed = { decision: 'allow' }
  check((await s.find('tool.check').hook(s.engine.$, okInput(), async () => allowed)) === allowed, 'an allow was changed')
  check(s.flech.updates().every(u => u.event !== 'ok-asked'), 'an allowed call was told as an OK')
  const q = await working()
  await q.find('tool.check').hook(q.engine.$, { tool: 'AskUserQuestion', input: {}, tool_use_id: 'q', approver: 'person' }, async () => ask)
  check(q.flech.updates().find(u => u.event === 'ok-asked').words === 'answer its question', 'the question\'s words')
})

await test('no request held: tool.check passes the verdict through and calls nothing', async () => {
  const s = await session()
  const calls = s.flech.calls.length
  const decided = await s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  check(decided === ask && s.flech.calls.length === calls && s.engine.opened.length === 0, 'acted with no request')
  const t = await working()
  const own = { tool: `mcp__plugin_${plugin}_${server}__unit_start_update`, tool_use_id: 'u', approver: 'person', input: {} }
  check((await t.find('tool.check').hook(t.engine.$, own, async () => ask)) === ask && t.engine.opened.length === 0, 'held its own call')
})

await test('Flech unreachable while holding: the card\'s side ends, the pane still answers', async () => {
  const s = await working({ flech: { failWaits: 3 } })
  s.flech.failWaits = 3
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  check(s.engine.waitingPane !== undefined, 'the pane closed')
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 2 && asked[1].canHold === false, 'the card was not told to answer on the machine')
  s.engine.closed.length = 0
  s.engine.$.ui.close({ id: mod.PANE, value: { by: 'machine', okId: asked[0].okId, allow: false } })
  const decided = await verdict
  check(decided.decision === 'deny', `decided ${JSON.stringify(decided)}`)
})

await test('an OK that cannot be told to Flech is left to Claude Code at once', async () => {
  const s = await working()
  s.flech.failUpdates = true
  const decided = await s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  check(decided === ask && s.engine.waitingPane === undefined, 'held an OK Flech never heard of')
})

await test('Stop while an OK is held refuses the call', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, stopAsked: true } })
  await s.tick()
  const decided = await verdict
  check(decided.decision === 'deny' && s.engine.aborted.length === 1, `decided ${JSON.stringify(decided)}`)
  texts.push(decided.reason)
})

await test('the request ends in Flech while an OK is held: Claude Code asks', async () => {
  const s = await working()
  const verdict = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  s.flech.check = () => ({ offer: null, held: null })
  await s.tick()
  check((await verdict) === ask, 'the verdict was changed')
})

/** The OK of a command: what reached Flech, whether a pane opened, and the verdict. */
async function okOf(command, setup = () => {}) {
  const s = await working()
  setup(s)
  const verdict = s.find('tool.check').hook(s.engine.$, okInput({ input: { command } }), async () => ask)
  await settle()
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  return { s, verdict, asked }
}

await test('an OK\'s words are never cut: a long or a multi-line command is left to Claude Code, the card told so', async () => {
  const cases = [
    ['a long command', `deploy --all ${'x'.repeat(240)}`, mod.UNSHOWN_WORDS.long],
    ['a multi-line command', 'npm test\nrm -rf the-second-line', mod.UNSHOWN_WORDS.odd],
    ['a long multi-line command', `deploy ${'x'.repeat(170)} --token ${SECRET}\r\nrm -rf x\n${'y'.repeat(300)}`, mod.UNSHOWN_WORDS.long],
    ['a right-to-left override', 'echo safe\u202E; rm -rf ~', mod.UNSHOWN_WORDS.odd],
    ['a zero-width space', 'rm -rf /tmp/a\u200B /', mod.UNSHOWN_WORDS.odd],
    ['a no-break space', 'rm\u00A0-rf x', mod.UNSHOWN_WORDS.odd],
    ['a line separator', 'echo a\u2028rm -rf x', mod.UNSHOWN_WORDS.odd],
    ['a tab', 'echo a\trm', mod.UNSHOWN_WORDS.odd],
  ]
  for (const [what, command, fixed] of cases) {
    const { s, verdict, asked } = await okOf(command)
    check((await verdict) === ask, `${what}: the verdict was changed`)
    check(s.engine.opened.length === 0 && s.flech.of('unit.start.wait').length === 0, `${what}: held`)
    check(asked.length === 1 && asked[0].canHold === false && asked[0].words === fixed, `${what}: ${JSON.stringify(asked)}`)
    check(!JSON.stringify(s.flech.calls).includes('…') && !JSON.stringify(s.flech.calls).includes(SECRET), `${what}: cut or unmasked words sent`)
  }
})

await test('an OK for a file change or another tool\'s call is left to Claude Code: the card cannot show what Allow approves', async () => {
  const cases = [
    ['an Edit', { tool: 'Edit', input: { file_path: '/home/someone/work/shop/src/a.ts', old_string: 'a', new_string: 'b' } }],
    ['a Write', { tool: 'Write', input: { file_path: '/home/someone/work/shop/proof-ok.txt', content: 'ok' } }],
    ['an MCP call', { tool: 'mcp__github__create_pull_request', input: { title: 'x', body: 'y' } }],
    ['a Bash call with no command', { tool: 'Bash', input: {} }],
  ]
  for (const [what, call] of cases) {
    const s = await working()
    const verdict = s.find('tool.check').hook(s.engine.$, okInput(call), async () => ask)
    check((await verdict) === ask, `${what}: the verdict was changed`)
    await settle()
    const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
    check(s.engine.opened.length === 0 && s.flech.of('unit.start.wait').length === 0, `${what}: held`)
    check(asked.length === 1 && asked[0].canHold === false && asked[0].words === mod.UNSHOWN_WORDS.change, `${what}: ${JSON.stringify(asked)}`)
    check(!JSON.stringify(s.flech.calls).includes('src/a.ts') && !JSON.stringify(s.flech.calls).includes('create_pull_request'), `${what}: its words were sent`)
  }
})

/** A `next` as the engine hands it for a call `plugin` raised (`engine`: the model's own). */
function nextFrom(plugin, verdict) {
  return Object.assign(async () => verdict, { origin: { plugin, tier: plugin === 'engine' ? 'core' : 'user' } })
}

await test('a plugin\'s own calls are never OKs: no ask reaches the card, and a waiting OK is not cleared by them', async () => {
  const s = await working()
  const onCheck = s.find('tool.check').hook
  const onRun = s.find('tool.run').hook
  // An ask rule's OK, left to Claude Code's dialog: the card says to answer on the machine.
  const rule = { decision: 'ask', rule: 'Bash(echo flech-proof-rule)' }
  const ruleCall = okInput({ input: { command: 'echo flech-proof-rule' }, tool_use_id: 'toolu_01rule' })
  check((await onCheck(s.engine.$, ruleCall, nextFrom('engine', rule))) === rule, 'the rule\'s verdict was changed')
  await settle()
  const before = s.flech.updates().length
  // What the owner's run on Claude Code 2.1.353 showed: the probe's and the mod's own $.mcp.call, asked about every 2 s.
  const plugins = [
    ['another plugin', 'flech-proof-probe', 'toolu_plugin_aaa', 'mcp__plugin_flech-proof-probe_flech-proof-probe__proof_step'],
    ['this plugin', 'flech-beta', 'toolu_plugin_bbb', 'mcp__plugin_flech-beta_flech-beta__unit_start_check'],
    ['a settings hook', 'hook:PreToolUse', 'toolu_01hook', 'mcp__github__get_me'],
    ['an id the engine made for a plugin', 'engine', 'toolu_plugin_ccc', 'mcp__plugin_x_y__z'],
  ]
  for (let i = 0; i < 12; i += 1) {
    for (const [what, plugin, id, tool] of plugins) {
      const call = { tool, input: {}, tool_use_id: id, approver: 'person' }
      check((await onCheck(s.engine.$, call, nextFrom(plugin, ask))) === ask, `${what}: the verdict was changed`)
      await onRun(s.engine.$, { tool, tool_use_id: id, input: {} }, nextFrom(plugin, { result: {} }))
    }
  }
  await settle()
  check(s.flech.updates().length === before, `plugin calls sent ${s.flech.updates().length - before} updates`)
  check(s.engine.opened.length === 0, 'a pane opened for a plugin\'s call')
  // The person allows it in Claude Code's dialog: its run clears the card, with allow.
  await onRun(s.engine.$, { tool: 'Bash', tool_use_id: 'toolu_01rule', input: {} }, nextFrom('engine', { result: {} }))
  await settle()
  const here = s.flech.updates().filter(u => u.event === 'ok-answered-here')
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 1 && asked[0].words === 'echo flech-proof-rule' && asked[0].canHold === false, JSON.stringify(asked))
  check(here.length === 1 && here[0].okId === asked[0].okId && here[0].allow === true, JSON.stringify(here))
})

await test('a redaction that fails leaves the OK to Claude Code, and sends no words', async () => {
  const { s, verdict, asked } = await okOf('npm test', t => (t.engine.redactFails = true))
  check((await verdict) === ask && s.engine.opened.length === 0, 'held')
  check(asked.length === 1 && asked[0].canHold === false && asked[0].words === mod.UNSHOWN_WORDS.odd, JSON.stringify(asked))
})

await test('a one-line command of exactly 200 characters is held, and shown whole', async () => {
  const command = `npm run ${'x'.repeat(192)}`
  check(command.length === 200, 'the case is 200 characters')
  const { s, verdict, asked } = await okOf(command)
  check(asked.length === 1 && asked[0].canHold === true && asked[0].words === command, JSON.stringify(asked.map(a => [a.canHold, a.words.length])))
  check(s.engine.opened.length === 2, 'not held')
  s.flech.answerCard('allow')
  check((await verdict).decision === 'allow', 'not allowed')
  const masked = await okOf(`deploy ${'x'.repeat(170)} --token ${SECRET}`)
  check(masked.asked[0].canHold === true && masked.asked[0].words.endsWith('[redacted]'), 'masked whole, then fitted')
  masked.s.flech.answerCard('allow')
  await masked.verdict
})

await test('an OK Flech refuses anyway is left to Claude Code', async () => {
  const { s, verdict } = await okOf('npm test', t => (t.flech.failUpdates = true))
  check((await verdict) === ask && s.engine.waitingPane === undefined, 'an OK Flech refused was held')
})

/** The pane as drawn: its buttons in drawn order, its words, and a terminal's focus ring and keys over it. */
function paneOf(s) {
  const tree = s.find('ui.render').hook(s.engine.$, { component: 'Pane', requestId: mod.PANE, surface: 'terminal' })
  const buttons = []
  const words = []
  const walk = node => {
    if (typeof node === 'string') words.push(node)
    if (node && typeof node === 'object') {
      if (typeof node.props?.onPress === 'function') buttons.push(node.props)
      ;(node.children ?? []).forEach(walk)
    }
  }
  walk(tree)
  // The ring starts on the first autoFocus button, or on nothing; Enter presses what it is on; a key presses its hotkey.
  let at = buttons.findIndex(b => b.autoFocus === true)
  return {
    buttons,
    text: words.join(' '),
    enter: () => (at >= 0 ? buttons[at].onPress({}) : undefined),
    move: steps => (at = Math.max(0, Math.min(buttons.length - 1, at + steps))),
    key: k => buttons.filter(b => b.hotkey === k).forEach(b => b.onPress({})),
  }
}

await test('the pane gives an OK only by choosing Allow on purpose: no hotkeys, focus on Leave it to Claude Code', async () => {
  const s = await working()
  const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
  await settle()
  const pane = paneOf(s)
  check(JSON.stringify(pane.buttons.map(b => [b.key, b.label])) === JSON.stringify([['leave', 'Leave it to Claude Code'], ['deny', 'Deny'], ['allow', 'Allow']]), JSON.stringify(pane.buttons.map(b => b.key)))
  check(pane.buttons.every(b => b.hotkey === undefined), 'a button has a hotkey')
  check(pane.buttons.filter(b => b.autoFocus === true).map(b => b.key).join() === 'leave', 'the focus does not start on Leave it to Claude Code')
  check(pane.buttons.every(b => b.variant === undefined), 'a button is drawn as the one to press')
  check(pane.text.includes(mod.PANE_TITLE) && pane.text.includes('deploy --token [redacted]'), `the pane does not say what it is: ${pane.text}`)
  // y and n, as a reflex on Claude Code's own prompt might type them, press nothing.
  for (const k of ['y', 'n', '1', '2']) pane.key(k)
  await settle()
  check(s.engine.waitingPane !== undefined && s.flech.updates().every(u => u.event !== 'ok-answered-here'), 'a key answered the pane')
  // Enter as it opens: left to Claude Code's own prompt, never allowed.
  pane.enter()
  const decided = await v
  check(decided === ask, `Enter on open gave ${JSON.stringify(decided)}`)
  await settle()
  const asked = s.flech.updates().filter(u => u.event === 'ok-asked')
  check(asked.length === 2 && asked[1].canHold === false && asked[1].okId === asked[0].okId, 'the card was not told to answer on the machine')
  check(s.flech.updates().every(u => u.event !== 'ok-answered-here'), 'Enter on open answered the OK')
  await s.fire('tool.run', { tool: 'Bash', tool_use_id: 'toolu_1', command: 'x' }, async () => ({ result: {} }))
  await settle()
  const ended = s.flech.updates().filter(u => u.event === 'ok-outcome')
  check(ended.length === 1 && ended[0].how === 'dialog' && ended[0].why === 'left', JSON.stringify(ended))
})

await test('Allow in the pane only after moving to it; one move and Enter is Deny', async () => {
  for (const [steps, want] of [[2, 'allow'], [1, 'deny']]) {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    const pane = paneOf(s)
    pane.move(steps)
    pane.enter()
    const decided = await v
    check(decided.decision === want, `${steps} moves: ${JSON.stringify(decided)}`)
    await settle()
    const here = s.flech.updates().filter(u => u.event === 'ok-answered-here')
    check(here.length === 1 && here[0].allow === (want === 'allow'), JSON.stringify(here))
  }
})

await test('every OK says how it ended, in one word and with no words of the command', async () => {
  const ended = s => s.flech.updates().filter(u => u.event === 'ok-outcome')
  const asked = s => s.flech.updates().find(u => u.event === 'ok-asked')
  const endTurn = s => s.fire('turn.complete', { reason: 'answer', turnId: MAIN_TURN, isAborted: false, durationMs: 5 })
  const runIt = (s, id = 'toolu_1') => s.fire('tool.run', { tool: 'Bash', tool_use_id: id, command: 'x' }, async () => ({ result: {} }))
  const cases = []
  // The card answers first.
  {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    s.flech.answerCard('allow')
    await v
    await settle()
    cases.push(['card', s, { how: 'card', allow: true }])
  }
  // A button in the pane: what the owner's second run on 2.1.353 recorded (allow 17.5 s in, then the run).
  {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    s.engine.$.ui.close({ id: mod.PANE, value: { by: 'machine', okId: asked(s).okId, allow: true } })
    check((await v).decision === 'allow', 'not allowed')
    await settle()
    cases.push(['pane', s, { how: 'pane', allow: true }])
  }
  // Escape, then Claude Code's own dialog and the call ran.
  {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    s.engine.personCloses()
    await v
    await runIt(s)
    await settle()
    cases.push(['escape', s, { how: 'dialog', why: 'person-closed' }])
  }
  // The engine closed the pane (the turn ended), so the answer is not known.
  {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    s.engine.engineCloses()
    await v
    await endTurn(s)
    await settle()
    cases.push(['unload', s, { how: 'moved-on', why: 'unload' }])
  }
  // A pane that cannot be drawn.
  {
    const s = await working({ placed: false })
    await s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await runIt(s)
    await settle()
    cases.push(['not drawn', s, { how: 'dialog', why: 'not-drawn' }])
  }
  // Left to Claude Code from the start: an ask rule, a file change, a long command, auto mode.
  for (const [what, input, verdict, options, why] of [
    ['rule', okInput(), { decision: 'ask', rule: 'Bash(deploy:*)' }, {}, 'rule'],
    ['file', okInput({ tool: 'Edit', input: { file_path: '/home/someone/work/shop/a.ts' } }), ask, {}, 'tool'],
    ['words', okInput({ input: { command: `deploy ${'x'.repeat(300)}` } }), ask, {}, 'words'],
    ['mode', okInput(), ask, { mode: 'auto' }, 'mode'],
  ]) {
    const s = await working(options)
    await s.find('tool.check').hook(s.engine.$, input, async () => verdict)
    await runIt(s)
    await settle()
    cases.push([what, s, { how: 'dialog', why }])
  }
  // Stop while it waits.
  {
    const s = await working()
    const v = s.find('tool.check').hook(s.engine.$, okInput(), async () => ask)
    await settle()
    s.flech.check = () => ({ offer: null, held: { requestId: REQUEST, stopAsked: true } })
    await s.tick()
    await v
    await settle()
    cases.push(['stop', s, { how: 'stop' }])
  }
  for (const [what, s, want] of cases) {
    const got = ended(s)
    check(got.length === 1, `${what}: ${got.length} outcomes`)
    for (const [key, value] of Object.entries(want)) check(got[0][key] === value, `${what}: ${key} ${JSON.stringify(got[0])}`)
    check(got[0].okId === asked(s).okId, `${what}: another OK's id`)
    const words = JSON.stringify(got[0])
    check(!words.includes('deploy') && !words.includes('a.ts') && !words.includes(SECRET), `${what}: words of the command in ${words}`)
    check(Object.keys(got[0]).every(k => ['requestId', 'sessionKey', 'event', 'okId', 'how', 'allow', 'why'].includes(k)), `${what}: fields ${words}`)
  }
})

await test('a failing hook falls back to the engine\'s verdict', async () => {
  const s = await session()
  const caught = s.find('tool.check').caught
  const verdict = { decision: 'ask' }
  const next = Object.assign(async () => verdict, { called: true, error: new Error('x') })
  check((await caught(s.engine.$, okInput(), next)) === verdict, 'the catch did not give the verdict beneath')
})

await test('a /clear lets the request go and checks in under the new key', async () => {
  const s = await working()
  await s.fire('session.end', { reason: 'clear', sessionId: 'session-one', resume: {} })
  await s.tick()
  const last = s.flech.of('unit.start.check').at(-1).args
  check(last.heldRequestId === null, 'still holds after a clear')
  await s.fire('session.end', { reason: 'prompt_input_exit', sessionId: 'session-one', resume: {} })
  check(s.engine.timers.at(-1).cancelled, 'the timer runs on after the session ended')
})

await test('the words of an OK: the whole command, a file in the folder, a tool\'s name; the card takes them only whole', async () => {
  check(mod.wordsOf('Bash', { command: '\n  npm test\n' }, '/w') === 'npm test', 'outer spaces and line breaks')
  check(mod.wordsOf('Bash', { command: 'npm test\nrm x' }, '/w') === 'npm test\nrm x', 'a second line kept, so it is not shown')
  check(mod.wordsOf('Edit', { file_path: '/w/src/a.ts' }, '/w') === 'change src/a.ts', 'a file in the folder')
  check(mod.wordsOf('Write', { file_path: '/etc/hosts' }, '/w') === 'change /etc/hosts', 'a file outside')
  check(mod.wordsOf(`mcp__${server}__unit_add`, {}, '/w') === `use ${server} unit_add`, 'an MCP tool')
  check(mod.wordsOf('Bash', { command: 'x'.repeat(500) }, '/w').length === 500, 'never cut')
  check(mod.fitsCard('x'.repeat(200)) && !mod.fitsCard('x'.repeat(201)) && !mod.fitsCard(''), '200 and no more')
  for (const odd of ['a\u0007b', 'a\u202Eb', 'a\u200Bb', 'a\u2028b', 'a\u2029b', 'a\u00A0b', 'a\u3000b', 'a\uE000b', 'a\uD800b', 'a\u0378b', 'a\nb']) {
    check(!mod.fitsCard(odd), `${JSON.stringify(odd)} fits the card`)
  }
  check(mod.fitsCard('git push origin main --force-with-lease # ok: ünïcode, 日本'), 'ordinary words')
  check(mod.fromModel('engine', 'toolu_01x') && mod.fromModel(undefined, 'toolu_01x'), 'the model\'s call')
  check(!mod.fromModel('flech-beta', 'toolu_01x') && !mod.fromModel('engine', 'toolu_plugin_1') && !mod.fromModel('hook:Stop', 'toolu_01x'), 'a plugin\'s call')
  check(Object.values(mod.UNSHOWN_WORDS).every(mod.fitsCard), 'the fixed texts fit')
})

console.log(`TEXTS ${JSON.stringify(texts)}`)
process.exit(failed ? 1 : 0)
