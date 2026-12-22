import type { AgentInfo, CommandInfo, ModelUsage, On, TurnUsage } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'
import type { Engine, Plugin } from 'claude-code/testing'

import * as cast from './cast'

const PANE = {
  plugin: 'theater',
  component: 'Pane',
  requestId: 'theater',
  props: {
    title: 'キツネ',
    isFocused: false,
    bodyColumns: 40,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

// キャラクターのプラグイン．セッションの開始時に，自分を theater に加える．プラグインは検査の外の変数を
// 読めないので，名前を1つずつ書く．FOX と KIT は，受け取った `isLead` を `<name>.isLead` に残す．
const FOX: Plugin = {
  name: 'fox',
  register(on) {
    on('session.start', async ($, e, next) => {
      const { isLead } = await $.theater.join({ name: 'fox', title: 'キツネ', root: '/fox' })
      await $.store.set('fox.isLead', isLead)

      return next(e)
    })
  },
}
// 絵を1枚しか持たないキャラクター．
const KIT: Plugin = {
  name: 'kit',
  register(on) {
    on('session.start', async ($, e, next) => {
      const { isLead } = await $.theater.join({ name: 'kit', title: 'キット', root: '/kit' })
      await $.store.set('kit.isLead', isLead)

      return next(e)
    })
  },
}
// 動く絵が大きいキャラクター．動く絵の大きさの合計は，「書く」の絵なら3体，「考える」の絵なら7体で，上限を超える．
// 止め絵は小さい．
const BIG: Plugin = {
  name: 'big',
  register(on) {
    on('session.start', async ($, e, next) => {
      await $.theater.join({ name: 'big', title: 'ビッグ', root: '/big' })

      return next(e)
    })
  },
}
// 「書く」の動く絵1枚だけで，並べる絵の大きさの合計の上限を超えるキャラクター．
const VAST: Plugin = {
  name: 'vast',
  register(on) {
    on('session.start', async ($, e, next) => {
      await $.theater.join({ name: 'vast', title: 'ヴァスト', root: '/vast' })

      return next(e)
    })
  },
}
// 止め絵が大きいキャラクター．止め絵でも，3体で上限を超える．
const SOLID: Plugin = {
  name: 'solid',
  register(on) {
    on('session.start', async ($, e, next) => {
      await $.theater.join({ name: 'solid', title: 'ソリッド', root: '/solid' })

      return next(e)
    })
  },
}
// 個体と場面を持つキャラクター．本体になれる個体が3つ，それ以外が2つ．
const BIRD: Plugin = {
  name: 'bird',
  register(on) {
    on('session.start', async ($, e, next) => {
      await $.theater.join({ name: 'bird', title: 'トリ', root: '/bird' })

      return next(e)
    })
  },
}
// まれな色変わりを，必ず起こるものとして持つキャラクター．
const GILT: Plugin = {
  name: 'gilt',
  register(on) {
    on('session.start', async ($, e, next) => {
      await $.theater.join({ name: 'gilt', title: 'ギルト', root: '/gilt' })

      return next(e)
    })
  },
}
const ONE = { plugins: [FOX] }
const GILDED = { plugins: [GILT] }
const TWO = { plugins: [FOX, KIT] }
const HEAVY = { plugins: [BIG] }
const OVERSIZED = { plugins: [VAST] }
const DENSE = { plugins: [SOLID] }
const FLOCK = { plugins: [BIRD] }
const MIXED = { plugins: [BIRD, FOX] }
const LEADS = ['red', 'blue', 'green']
const EXTRAS = ['white', 'brown']
const WORKING = ['think', 'research', 'write', 'run', 'watch', 'call']
const INDEX = {
  '/fox': {
    ticks: 48,
    sprites: [
      ...WORKING.flatMap(role => [0, 1, 2, 3].map(level => `main-${role}-${level}`)),
      ...WORKING.map(role => `sub-${role}`),
      'main-rest',
      'sub-rest',
    ],
    variants: [['#964034'], ['#345b96']],
  },
  '/kit': { ticks: 8, sprites: ['main-think'], variants: [] },
  // 分身ごとの色と同じ色を，まれな色変わりも置き換える．
  '/gilt': {
    ticks: 8,
    sprites: ['main-think', 'main-research'],
    variants: [['#964034'], ['#345b96']],
    rares: [{ chance: 1, swaps: { '#964034': '#d8b242' } }],
  },
  '/big': { ticks: 8, sprites: ['main-think', 'main-write', 'sub-write', 'sub-rest'], variants: [] },
  '/vast': { ticks: 8, sprites: ['main-think', 'sub-write'], variants: [] },
  '/solid': { ticks: 8, sprites: ['main-think'], variants: [] },
  // 本体になれる個体は，「考える」と「見守る」に場面を1つずつ持ち，「見守る」の場面は眠気の段階2も描き分ける．
  // それ以外の個体は，「考える」と眠る絵だけを持つ．
  '/bird': {
    ticks: 8,
    sprites: [
      ...LEADS.flatMap(who =>
        [
          'main-think-0',
          'main-think-scratch-0',
          'main-research-0',
          'main-watch-0',
          'main-watch-2',
          'main-watch-bath-0',
          'main-watch-bath-2',
          'main-rest',
          'main-deep',
        ].map(name => `${who}/${name}`),
      ),
      ...EXTRAS.flatMap(who => ['main-think-0', 'main-rest', 'main-deep'].map(name => `${who}/${name}`)),
    ],
    variants: [],
    leads: LEADS,
    extras: EXTRAS,
  },
}
const BIG_SIZE = { think: 40_000, other: 100_000 } // BIG の動く絵の大きさ（文字数）．「考える」の絵だけが小さい
const VAST_WRITE = 300_000 // VAST の「書く」の動く絵の大きさ（文字数）
const SOLID_STILL = 100_000 // SOLID の止め絵の大きさ（文字数）
/**
 * 絵（`tools/build.py` が書く形）．`moving` 字ぶんを刻み0に見せない層に，`still` 字ぶんを下地に詰める．
 * 止め絵にすると，層とキーフレームとアニメーションの宣言が落ち，下地だけが残る．
 */
const SPRITE = (name: string, moving = 0, still = 0) =>
  `<svg xmlns="http://www.w3.org/2000/svg"><style>.layer{animation-duration:1s;animation-delay:0s}.off{opacity:0}.a{stroke:#964034}@keyframes k0{0%{opacity:0}50%{opacity:1}}</style><title>${name}</title><g>${' '.repeat(still)}<g class="layer off" style="animation-name:k0">${' '.repeat(moving)}</g></g></svg>`
/** 絵の名前（`SPRITE` が `<title>` に書いたパスの，拡張子を除く末尾）． */
const nameOf = (source: string) => source.match(/([a-z0-9-]+)\.svg<\/title>/)?.[1]
/** 絵の個体（`SPRITE` が `<title>` に書いたパスの，`sprites/` の下のディレクトリ）． */
const whoOf = (source: string) => source.match(/sprites\/([a-z]+)\/[a-z0-9-]+\.svg<\/title>/)?.[1]

/**
 * エンジンの代わり：プラグインが呼ぶ時計・コマンドの登録と一覧・パネル・保存した値・ファイル・コンテキストの量・
 * エージェントの一覧・小さなモデルに答える．`callIds` は，ツールの呼び出しの id を呼ばれた順に控える．
 */
const world = (on: On, usage = { tokens: 10_000 }) => {
  const clock = mock.clock(on, { now: 100_000 })
  on('command.register', (_, e) => ({ value: { command: e.name } }))
  const commands: CommandInfo[] = []
  on('command.list', () => ({ value: commands }))
  // `reason` が空なら置かれ，そうでなければ，その理由で置かれない．`titles` は開いたパネルの題．
  const pane = { reason: '', titles: [] as string[] }
  on('ui.open', (_, e) => {
    pane.titles.push(e.title ?? '')

    return {
      value: pane.reason === '' ? { isPlaced: true } : { isPlaced: false, reason: pane.reason },
    }
  })
  const stored = new Map<string, unknown>()
  on('store.get', (_, e) => ({ value: stored.get(e.key) }))
  on('store.set', (_, e) => {
    stored.set(e.key, e.value)

    return { value: undefined }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.attach', (_, e) => ({ clientId: e.clientId }))
  const callIds: string[] = []
  on('tool.call', (_, e) => {
    callIds.push(e.tool_use_id)

    return { result: {} }
  })
  const agents: AgentInfo[] = []
  on('agent.list', () => ({ value: agents }))
  // `calls` は一言を頼まれた回数，`prompt` は最後に読まされた依頼の文．答えるのは，`ready` を待ってから．
  const labels = {
    text: 'README の校正',
    isAnswered: true,
    calls: 0,
    prompt: '',
    ready: Promise.resolve(),
  }
  on('model.complete', async (_, e) => {
    labels.calls += 1
    labels.prompt = e.prompt
    await labels.ready

    return {
      value: labels.isAnswered
        ? { isAnswered: true, text: labels.text, usage: {} as ModelUsage }
        : { isAnswered: false, reason: 'empty-reply', usage: {} as ModelUsage },
    }
  })
  on('prompt.submit', (_, e) => ({ text: e.text }))
  on('classic.SubagentStart', () => ({}))
  on('classic.SubagentStop', () => ({}))
  on('classic.UserPromptSubmit', () => ({}))
  on('classic.Stop', () => ({}))
  on('classic.PermissionRequest', () => ({}))
  on('classic.PostToolUse', () => ({}))
  on('classic.PostToolUseFailure', () => ({}))
  on('classic.PermissionDenied', () => ({}))
  on('classic.PostCompact', () => ({}))
  on('classic.SessionStart', () => ({}))
  on('turn.complete', () => ({ text: '' }))
  // 本体と分身の要求．`step.usage` を，次の要求の使用量として返す（検査が書き換える）．
  const step = { usage: null as TurnUsage | null }
  on('turn.step', async function* (_, e) {
    return {
      turnId: e.turnId,
      index: e.index,
      answer: '',
      toolUses: [],
      stopReason: 'end_turn' as const,
      usage: step.usage,
    }
  })
  on('session.usage', () => ({
    value: { startedAt: 0, context: { window: 1_000_000, tokens: usage.tokens }, rateLimits: [] },
  }))
  on('fs.read', (_, e) => {
    const path = e.path.replaceAll('\\', '/')
    const root =
      (['/kit', '/gilt', '/big', '/vast', '/solid', '/bird'] as const).find(at => path.includes(`${at}/`)) ?? '/fox'
    const moving =
      root === '/big'
        ? path.includes('think')
          ? BIG_SIZE.think
          : BIG_SIZE.other
        : root === '/vast' && path.includes('write')
          ? VAST_WRITE
          : 0

    return {
      value: path.endsWith('index.json')
        ? JSON.stringify(INDEX[root])
        : SPRITE(path, moving, root === '/solid' ? SOLID_STILL : 0),
    }
  })

  return { clock, usage, agents, commands, labels, pane, step, callIds, stored }
}

/** 要求1件の使用量．`written` は寿命ごとにキャッシュへ書いた量，`read` は読んだ量． */
const spent = (written: { '5m'?: number; '1h'?: number }, read = 0): TurnUsage => ({
  input_tokens: 10,
  output_tokens: 10,
  cache_read_input_tokens: read,
  cache_creation_input_tokens: (written['5m'] ?? 0) + (written['1h'] ?? 0),
  ephemeral_5m_input_tokens: written['5m'] ?? 0,
  ephemeral_1h_input_tokens: written['1h'] ?? 0,
  model: 'claude-test',
})

/** 本体（`agentId` を渡せば分身）が要求を1件送り，応答を読み終える． */
const request = async ($: Engine, agentId?: string) => {
  const stream = $.turn.step({
    turnId: 't1',
    index: 0,
    model: 'claude-test',
    messageCount: 1,
    ...(agentId === undefined ? {} : { agentId }),
  })
  for await (const _ of stream);
}

/** 本体が返答を終える． */
const rest = ($: Engine) => $.classic.Stop({ stop_hook_active: false })

/** パネルに並ぶ演者の，読み上げ用の文（本体か分身か：役割）と絵を返す．画面は，名指さなければ VS Code． */
const actors = async ($: Engine, surface: 'vscode' | 'desktop' | 'mobile' = 'vscode') => {
  const ui = await $.ui.mount({ ...PANE, surface })
  const drawn = await ui.findAll({ type: 'Svg' })
  await ui.unmount()

  return drawn.map(svg => ({ alt: String(svg.props.alt), source: String(svg.props.source) }))
}

/** 絵の下に書かれた一言を，並び順に返す． */
const captions = async ($: Engine) => {
  const ui = await $.ui.mount({ ...PANE, surface: 'vscode' })
  const drawn = await ui.findAll({ type: 'Text' })
  await ui.unmount()

  return drawn.map(text => text.text)
}

/** ユーザーが文を送る． */
const say = async ($: Engine, text: string) => {
  await $.prompt.submit({ text, wait: false, origin: { kind: 'composer' } })
  await $.classic.UserPromptSubmit({ prompt: text })
}

/** ユーザーがスラッシュコマンド（`/<name> <args>`）を送る． */
const command = async ($: Engine, name: string, args = '') => {
  const text = `/${name} ${args}`.trim()
  await $.prompt.submit({ text, wait: false, origin: { kind: 'composer' }, command: { name, args } })
  await $.classic.UserPromptSubmit({ prompt: text })
}

/** 完了の知らせが届く（機械が入れた番）． */
const notify = async ($: Engine, text: string) => {
  await $.prompt.submit({ text, wait: false, isMeta: true, origin: { kind: 'task-notification' } })
  await $.classic.UserPromptSubmit({ prompt: text })
}

/** セッションを始める．キャラクターのプラグインが，ここで加わる． */
const start = ($: Engine) => $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

/** ユーザーがキャラクターのコマンド（`/fox` など）を打ち，返ってきた文を返す． */
const open = async ($: Engine, command = 'fox') => {
  const answer = await $.command.run({
    command,
    args: '',
    origin: { kind: 'composer' },
    presentation: { isFullscreen: false, columns: 80 },
  })

  return answer.text
}

test('本体は，最後に使ったツールの役割を次のツールまで続ける', ONE, async ($, on) => {
  const { clock } = world(on)
  await start($)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])

  await $.tool.call({ tool: 'Read', file_path: '/a' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：調べる'])

  await clock.advance(cast.HOLD_MS)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：調べる'])

  await $.tool.call({ tool: 'Bash', command: 'ls' })
  expect((await actors($))[0]?.alt).toBe('本体：実行する')
  expect((await actors($))[0]?.source).toContain('main-run-0.svg')
})

test('切り替えてすぐの役割は，2秒経ってから替わる', ONE, async ($, on) => {
  const { clock } = world(on)
  await start($)
  await $.tool.call({ tool: 'Read', file_path: '/a' })
  await $.tool.call({ tool: 'Edit', file_path: '/a', old_string: 'a', new_string: 'b' })
  expect((await actors($))[0]?.alt).toBe('本体：調べる')

  await clock.advance(cast.HOLD_MS + 10)
  expect((await actors($))[0]?.alt).toBe('本体：書く')
})

test('分身の絵は，分身ごとに位相と色が変わる', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'general-purpose' })
  await $.tool.call({ tool: 'Grep', pattern: 'x', agentId: 'a1' })

  const [main, sub] = await actors($)
  expect(sub?.source).toContain('sub-research.svg')
  expect(sub?.source).not.toContain('animation-delay:0s')
  expect(main?.source).toContain('animation-delay:0s')
  // 色は，一覧（`variants`）の2通りのうち，この分身の id が選ぶほうに替わる．本体は元の色のまま．
  expect(sub?.source).toContain('#345b96')
  expect(sub?.source).not.toContain('#964034')
  expect(main?.source).toContain('#964034')
})

test('必ず起こるまれな色変わりは，本体にも分身にも当たり，分身ごとの色に勝つ', GILDED, async ($, on) => {
  world(on)
  await start($)
  await $.tool.call({ tool: 'Read', file_path: '/a' })
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'general-purpose' })
  const [main, sub] = await actors($)
  for (const actor of [main, sub]) {
    expect(actor?.source).toContain('#d8b242')
    expect(actor?.source).not.toContain('#964034')
    expect(actor?.source).not.toContain('#345b96')
  }
  // 色変わりは位相を変えない．分身の位相は，色変わりが当たってもずれる．
  expect(main?.source).toContain('animation-delay:0s')
  expect(sub?.source).not.toContain('animation-delay:0s')
})

test('分身は開始で列に加わり，終えても次の依頼まで列に残る', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'general-purpose' })
  await $.tool.call({ tool: 'Grep', pattern: 'x', agentId: 'a1' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：調べる'])

  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'general-purpose',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：眠る'])
  expect((await actors($))[1]?.source).toContain('sub-rest.svg')

  // 知らせなどの機械が入れた番では外さず，ユーザーが次の依頼を送ったときに外す．
  await notify($, '知らせ')
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：眠る'])

  await say($, '次の依頼')
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])
})

test('絵の下の一言は，指示が届いたときだけ替わる', ONE, async ($, on) => {
  const { agents, clock, labels } = world(on)
  // 一覧のうち，この検査でプラグインが読むのは id・description・name だけである．
  agents.push({ id: 'a1', description: 'リンクの確認' } as AgentInfo)
  await start($)
  await say($, 'README を直して')
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  // 本体の一言は，依頼の受け付けを待たせず，あとから届く．
  expect(await captions($)).toEqual(['', 'リンクの確認'])
  await clock.settle()
  expect(await captions($)).toEqual(['README の校正', 'リンクの確認'])

  // 知らせが届いても，ツールを使っても，一言は変わらない．
  labels.text = '表の追加'
  agents[0] = { id: 'a1', description: '別の仕事', name: 'checker' } as AgentInfo
  await notify($, '知らせ')
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  await $.tool.call({ tool: 'Bash', command: 'ls', agentId: 'a1' })
  await clock.settle()
  expect(await captions($)).toEqual(['README の校正', 'リンクの確認'])

  // ユーザーの次の依頼で，本体の一言が替わる（届くまでは前の一言のまま）．
  await say($, '表を足して')
  expect((await captions($))[0]).toBe('README の校正')
  await clock.settle()
  expect(await captions($)).toEqual(['表の追加', 'リンクの確認'])

  // 本体が分身へ追加の指示を送ると，その分身の一言が替わる（宛先は id でも呼び名でもよい）．
  await $.tool.call({ tool: 'SendMessage', to: 'checker', summary: '画像リンクの確認', message: '…' })
  expect(await captions($)).toEqual(['表の追加', '画像リンクの確認'])

  // 分身が本体へ送っても，本体の一言は替わらない．
  await $.tool.call({ tool: 'SendMessage', to: 'main', summary: '調べ終えた', message: '…', agentId: 'a1' })
  expect(await captions($)).toEqual(['表の追加', '画像リンクの確認'])

  // 一覧に載らない分身には，エージェントの種類を書く．
  await $.classic.SubagentStart({ agent_id: 'a2', agent_type: 'Explore' })
  expect((await captions($))[2]).toBe('Explore')
})

test('返答を終えた本体は，働いている分身がいれば見守り，いなければ眠る', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'general-purpose' })
  await $.classic.Stop({ stop_hook_active: false })
  expect((await actors($))[0]?.alt).toBe('本体：見守る')

  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'general-purpose',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：眠る', '分身：眠る'])

  await say($, 'again')
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])
})

test('終了の出来事が来ない分身も，一覧で終えたと記されるか10分動かなければ，返答の終わりに眠る', ONE, async ($, on) => {
  const { agents, clock } = world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.classic.SubagentStart({ agent_id: 'a2', agent_type: 'Explore' })
  // 一覧のうち，この検査でプラグインが読むのは id と status だけである．
  agents.push({ id: 'a1', status: 'completed' } as AgentInfo)
  await rest($)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：見守る', '分身：眠る', '分身：考える'])

  await clock.advance(10 * 60_000 - 1)
  await rest($)
  expect((await actors($))[2]?.alt).toBe('分身：考える')

  await clock.advance(1)
  await rest($)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：眠る', '分身：眠る', '分身：眠る'])
})

test('分身は，終了の出来事が来なくても，自分の番が終われば（止められても）すぐに眠る', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.classic.SubagentStart({ agent_id: 'a2', agent_type: 'Explore' })
  await $.tool.call({ tool: 'Agent', description: '調べもの', prompt: '…', subagent_type: 'Explore' })
  await $.tool.call({ tool: 'Grep', pattern: 'x', agentId: 'a1' })
  await $.tool.call({ tool: 'Grep', pattern: 'x', agentId: 'a2' })

  // 本体がまだ返答を終えないうちに，a1 の番が止められて終わる．a2 は働き続ける．
  const ended = { answer: '', durationMs: 1, isAborted: true, reason: 'aborted', turnId: 't2' } as const
  await $.turn.complete({ ...ended, agentId: 'a1' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：見守る', '分身：眠る', '分身：調べる'])

  // 本体の番の終わりは，分身を眠らせない．
  await $.turn.complete(ended)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：見守る', '分身：眠る', '分身：調べる'])

  // 眠った分身も，追加の指示で動き出せば，また働く．
  await $.tool.call({ tool: 'Read', file_path: '/a', agentId: 'a1' })
  expect((await actors($))[1]?.alt).toBe('分身：調べる')
})

test('モデルが答えなければ，依頼の文をそのまま一言にする', ONE, async ($, on) => {
  const { clock, labels } = world(on)
  labels.isAnswered = false
  await start($)
  await say($, '表を\n  足して')
  await clock.settle()
  expect(await captions($)).toEqual(['表を 足して'])
})

test('モデルが依頼そのものに答えたら，その返事は一言にせず，依頼の文を使う', ONE, async ($, on) => {
  const { clock, labels } = world(on)
  labels.text = 'Bashの実行環境がないため、pwdを実際に実行することはできません。ターミナルで `pwd` と入力してください。'
  await start($)
  await say($, 'Bash で pwd を実行して')
  await clock.settle()
  expect(await captions($)).toEqual(['Bash で pwd を実行して'])

  // 短くても，句点で終わる返事は捨てる．
  labels.text = '実行しました。'
  await say($, 'ls を実行して')
  await clock.settle()
  expect(await captions($)).toEqual(['ls を実行して'])

  // 句点で終わらなくても，幅が半角24字を超える返事は捨てる．ちょうど24字なら一言にする．
  labels.text = '設計文書と実装の照合の確認'
  await say($, 'もう一度')
  await clock.settle()
  expect(await captions($)).toEqual(['もう一度'])

  labels.text = '設計文書と実装の照合確認'
  await say($, 'さらにもう一度')
  await clock.settle()
  expect(await captions($)).toEqual(['設計文書と実装の照合確認'])
})

test('画面が依頼の文に足した段は，一言に使わない', ONE, async ($, on) => {
  const { clock, labels } = world(on)
  const added = '<browser_instruction># Example\n\nYou have access to example tools.</browser_instruction>'
  await start($)
  await say($, `${added}\n表を足して`)
  await clock.settle()
  expect(labels.prompt).toBe('表を足して')

  // モデルが答えないときに使う依頼の文にも，足された段は入らない．貼り付けた文は，囲むタグだけを外す．
  labels.isAnswered = false
  await say($, `${added}\n<ide_opened_file>The user opened a file.</ide_opened_file>\n図を足して`)
  await clock.settle()
  expect(await captions($)).toEqual(['図を足して'])
  await say($, '\n\n<pasted_content id="a1">\n節を足して\n</pasted_content>')
  await clock.settle()
  expect(await captions($)).toEqual(['節を足して'])

  // ユーザーが書いた部分が無ければ，一言を頼まず，前の一言を残す．
  const calls = labels.calls
  await say($, added)
  await clock.settle()
  expect(labels.calls).toBe(calls)
  expect(await captions($)).toEqual(['節を足して'])

  // 依頼の頭でなく，ユーザーが依頼の中に書いたタグは残す．
  await say($, '表を足して <my-tag>例</my-tag>')
  await clock.settle()
  expect(await captions($)).toEqual(['表を足して <my-tag>例</my-tag>'])
})

test('スラッシュコマンドでは，打った行とコマンドの説明から一言を付ける', ONE, async ($, on) => {
  const { clock, commands, labels } = world(on)
  commands.push({ name: 'docs:polish', description: '文書を\n仕上げる．', source: 'plugin' })
  await start($)
  await command($, 'docs:polish', 'README の\n見出しを直して')
  await clock.settle()
  // どちらも1行に詰める．
  expect(labels.prompt).toBe('/docs:polish README の 見出しを直して\n文書を 仕上げる．')
  expect(await captions($)).toEqual(['README の校正'])

  // 引数が無くても，何を頼んだかが説明から読める．
  await command($, 'docs:polish')
  await clock.settle()
  expect(labels.prompt).toBe('/docs:polish\n文書を 仕上げる．')

  // 一覧に無いコマンドでは，打った行だけを読ませる．
  await command($, 'tidy')
  await clock.settle()
  expect(labels.prompt).toBe('/tidy')

  // モデルが答えなければ，打った行だけを一言にする（説明は入れない）．
  labels.isAnswered = false
  await command($, 'docs:polish', '表を直して')
  await clock.settle()
  expect(await captions($)).toEqual(['/docs:polish 表を直して'])
})

test('一言を待つ間に会話が替わったら，前の会話の一言は付けない', ONE, async ($, on) => {
  const { clock, labels } = world(on)
  await start($)
  for (const source of ['clear', 'resume', 'fork'] as const) {
    let answer = () => {}
    labels.ready = new Promise(resolve => (answer = resolve))
    const { calls } = labels
    await say($, '前の依頼')
    await clock.advance(1)
    expect(labels.calls).toBe(calls + 1)
    await $.classic.SessionStart({ source })
    answer()
    await clock.settle()
    expect(await captions($)).toEqual([''])
  }
})

test('絵は演者の数によらず同じ大きさで，入力欄の上のパネルでは一段，最小化した小さな形では二段小さい', ONE, async ($, on) => {
  world(on)
  await start($)
  const widths = async (placement: 'dock' | 'inline' | 'widget') => {
    const ui = await $.ui.mount({ ...PANE, props: { ...PANE.props, placement }, surface: 'vscode' })
    const drawn = await ui.findAll({ type: 'Svg' })
    await ui.unmount()

    return drawn.map(svg => svg.props.width)
  }
  expect(await widths('dock')).toEqual([256])
  expect(await widths('inline')).toEqual([192])
  expect(await widths('widget')).toEqual([128])
  // 知らない置き場は，横に置かれたパネルとして描く．
  expect(await widths('popup' as never)).toEqual([256])

  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  expect(await widths('dock')).toEqual([256, 256])
  expect(await widths('inline')).toEqual([192, 192])
})

test('演者を，パネルの幅に入るだけ横に並べて折り返す', ONE, async ($, on) => {
  world(on)
  await start($)
  for (const id of ['a1', 'a2', 'a3', 'a4']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
  }

  const ui = await $.ui.mount({ ...PANE, surface: 'vscode' })
  const page = await ui.drawn()
  await ui.unmount()
  expect(page).toMatchObject({ type: 'Box', props: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center' } })
  expect('children' in page ? [page.children].flat().length : 0).toBe(5)
})

test('許可待ちの間は呼び，ツールが終わると元の役割へ戻る', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {} })
  expect((await actors($))[0]?.alt).toBe('本体：呼ぶ')

  await $.classic.PostToolUse({
    tool_name: 'Bash',
    tool_input: {},
    tool_response: {},
    tool_use_id: 't1',
  })
  expect((await actors($))[0]?.alt).toBe('本体：実行する')
})

test('質問を出した演者は，すぐに呼び，その呼び出しが終わると呼ぶのをやめる', ONE, async ($, on) => {
  const { callIds } = world(on)
  await start($)
  await $.tool.call({ tool: 'Read', file_path: '/a' })
  // 役割を替えてすぐでも，「呼ぶ」は2秒を待たずに出す．
  await $.tool.call({ tool: 'AskUserQuestion', questions: [] })
  expect((await actors($))[0]?.alt).toBe('本体：呼ぶ')

  // 別の呼び出しが終わっても，呼び続ける．
  await $.classic.PostToolUse({ tool_name: 'Read', tool_input: {}, tool_response: {}, tool_use_id: callIds[0]! })
  expect((await actors($))[0]?.alt).toBe('本体：呼ぶ')

  await $.classic.PostToolUse({
    tool_name: 'AskUserQuestion',
    tool_input: {},
    tool_response: {},
    tool_use_id: callIds[1]!,
  })
  expect((await actors($))[0]?.alt).toBe('本体：調べる')
})

test('許可待ちは，ツールが失敗しても，断られても解ける', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {} })
  await $.classic.PostToolUseFailure({ tool_name: 'Bash', tool_input: {}, tool_use_id: 't1', error: 'failed' })
  expect((await actors($))[0]?.alt).toBe('本体：考える')

  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {} })
  await $.classic.PermissionDenied({ tool_name: 'Bash', tool_input: {}, tool_use_id: 't2', reason: 'denied' })
  expect((await actors($))[0]?.alt).toBe('本体：考える')
})

test('仕事を終えた分身は，遅れて届いた許可待ちでは呼ばない', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {}, agent_id: 'a1' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：眠る'])
})

test('許可待ちの呼び出しが並ぶと，片方が終わっても演者は呼び続ける', ONE, async ($, on) => {
  world(on)
  await start($)
  const done = (id: string) =>
    $.classic.PostToolUse({ tool_name: 'Bash', tool_input: {}, tool_response: {}, tool_use_id: id })
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {} })
  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {} })

  await done('t1')
  expect((await actors($))[0]?.alt).toBe('本体：呼ぶ')
  await done('t2')
  expect((await actors($))[0]?.alt).toBe('本体：実行する')
})

test('許可を待つ分身は，本体の次へ寄る', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.classic.SubagentStart({ agent_id: 'a2', agent_type: 'Explore' })
  await $.tool.call({ tool: 'Bash', command: 'ls', agentId: 'a2' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：考える', '分身：実行する'])

  await $.classic.PermissionRequest({ tool_name: 'Bash', tool_input: {}, agent_id: 'a2' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：呼ぶ', '分身：考える'])

  await $.classic.PostToolUse({
    tool_name: 'Bash',
    tool_input: {},
    tool_response: {},
    tool_use_id: 't1',
    agent_id: 'a2',
  })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える', '分身：考える', '分身：実行する'])
})

test('本体の眠気は窓の大きさによらずトークン数で決まり，圧縮で減れば目覚める', ONE, async ($, on) => {
  // 100万の窓の25%でも，眠気は最も深い．
  const { usage } = world(on, { tokens: 250_000 })
  await start($)
  await $.tool.call({ tool: 'Read', file_path: '/a' })
  expect((await actors($))[0]?.source).toContain('main-research-3.svg')

  usage.tokens = 20_000
  await $.classic.PostCompact({ trigger: 'manual', compact_summary: '' })
  expect((await actors($))[0]?.source).toContain('main-research-0.svg')
})

test('キャラクターのコマンドは，パネルが置かれなかったら，その理由を伝える', ONE, async ($, on) => {
  const { pane } = world(on)
  await start($)
  expect(await open($)).toBe('キツネのパネルを開いた．')

  pane.reason = 'no-surface: no surface is attached ($.session.surfaces() is empty)'
  expect(await open($)).toBe(`キツネのパネルを開いたが，画面に置かれていない：${pane.reason}`)
})

test('キャラクターがいなければ，何も映さず，パネルも開かず，一言も頼まない', async ($, on) => {
  const { clock, labels, pane } = world(on)
  await start($)
  await say($, 'README を直して')
  await clock.settle()
  expect(await actors($)).toEqual([])
  expect(pane.titles).toEqual([])
  expect(labels.calls).toBe(0)
})

test('キャラクターが加わると，その題でパネルを開く', ONE, async ($, on) => {
  const { pane } = world(on)
  await start($)
  expect(pane.titles).toContain('キツネ')
  expect(new Set(pane.titles).size).toBe(1)
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])
})

test('端末で始めたセッションでは，端末でない画面がつながったときにパネルを開く', ONE, async ($, on) => {
  const { pane } = world(on)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  await $.session.attach({ surface: 'terminal', clientId: 'terminal:default' })
  expect(pane.titles).toEqual([])

  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(pane.titles).toEqual(['キツネ'])
})

test('映すのは最初に加わったキャラクターで，コマンドで選ぶと替わり，次のセッションにも残る', TWO, async ($, on) => {
  const { pane, stored } = world(on)
  const leads = () => [stored.get('fox.isLead'), stored.get('kit.isLead')]
  await start($)
  expect((await actors($))[0]?.source).toContain('fox/sprites/main-think-0.svg')
  // 加わったキャラクターは，映すキャラクターかを受け取る．
  expect(leads()).toEqual([true, false])

  expect(await open($, 'kit')).toBe('キットのパネルを開いた．')
  expect(pane.titles.at(-1)).toBe('キット')
  expect((await actors($))[0]?.source).toContain('kit/sprites/main-think.svg')

  // 次のセッションでも，選んだキャラクターを映す．
  await start($)
  expect(pane.titles.at(-1)).toBe('キット')
  expect(leads()).toEqual([false, true])
  expect((await actors($))[0]?.source).toContain('kit/sprites/main-think.svg')
})

test('持っていない絵は，本体の絵・眠気を描き分けない絵・「考える」の絵で代える', TWO, async ($, on) => {
  world(on, { tokens: 250_000 })
  await start($)
  await open($, 'kit')
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.tool.call({ tool: 'Read', file_path: '/a' })
  await $.tool.call({ tool: 'Grep', pattern: 'x', agentId: 'a1' })

  const drawn = await actors($)
  expect(drawn.map(actor => actor.alt)).toEqual(['本体：調べる', '分身：調べる'])
  expect(drawn.every(actor => actor.source.includes('kit/sprites/main-think.svg'))).toBe(true)
  // 位相は，キャラクターの刻み（8刻み）のどこかへ，分身ごとにずらす．
  expect(drawn[1]?.source).toMatch(/animation-delay:-0(\.[1-7])?s/)
})

test('動く絵が大きすぎて入らない演者は，省かずに，同じ絵の刻み0の止め絵で出す', HEAVY, async ($, on) => {
  const { clock } = world(on)
  await start($)
  const write = (agentId?: string) =>
    $.tool.call({ tool: 'Write', file_path: '/a', content: '', ...(agentId === undefined ? {} : { agentId }) })
  for (const id of ['a1', 'a2']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
    await write(id)
  }
  await write()

  // 「書く」の動く絵は2枚まで入る．本体と先に加わった分身が取り，後の分身は，別の絵で代えずに，同じ絵の止め絵で出す．
  const drawn = await actors($)
  expect(drawn.map(actor => nameOf(actor.source))).toEqual(['main-write', 'sub-write', 'sub-write'])
  expect(drawn.map(actor => actor.source.includes('animation'))).toEqual([true, true, false])
  // 止め絵は，刻み0に見せない層もキーフレームも持たない．
  expect(drawn[2]?.source).not.toContain('layer off')
  expect(drawn[2]?.source).not.toContain('@keyframes')
  expect(drawn.reduce((sum, actor) => sum + actor.source.length, 0)).toBeLessThan(262_144)
  expect(await captions($)).toEqual(['', 'Explore', 'Explore'])

  // 眠る分身は，働く分身より後に絵を取る．先に加わっていても，止め絵になる（動かす絵の入れ替えは，間を置く）．
  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  await actors($)
  await clock.advance(500)
  expect((await actors($)).map(actor => [nameOf(actor.source), actor.source.includes('animation')])).toEqual([
    ['main-write', true],
    ['sub-rest', false],
    ['sub-write', true],
  ])

  // 入らない絵の後の演者でも，入る絵は動かす．
  await $.classic.SubagentStart({ agent_id: 'a3', agent_type: 'Explore' })
  expect((await actors($)).map(actor => [nameOf(actor.source), actor.source.includes('animation')])).toEqual([
    ['main-write', true],
    ['sub-rest', false],
    ['sub-write', true],
    ['main-think', true],
  ])
})

test('止め絵も入らない演者は，一言ごと省いて断る', DENSE, async ($, on) => {
  world(on)
  await start($)
  for (const id of ['a1', 'a2']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
  }

  // 止め絵は2枚まで入る．3体目は省く．
  expect((await actors($)).map(actor => nameOf(actor.source))).toEqual(['main-think', 'main-think'])
  expect(await captions($)).toEqual(['', 'Explore', 'ほか1体は，この画面が一度に描ける量を超えるので，省いている．'])
})

test('絵の大きさの合計と動かす数を，上限に収める', () => {
  const size = (moving: number, still = 10) => ({ moving, still })
  // 先の演者から，入るだけ動かし，残りは止め絵で出す．
  expect(cast.fitted([size(100), size(100), size(100)], 250, 6)).toEqual(['moving', 'moving', 'still'])
  // 残りにちょうど入る絵は動かす．
  expect(cast.fitted([size(100), size(140), size(100)], 250, 6)).toEqual(['moving', 'moving', 'still'])
  // 入らない絵の後の演者でも，入る絵は動かす．
  expect(cast.fitted([size(100), size(100), size(100), size(40)], 250, 6)).toEqual([
    'moving',
    'moving',
    'still',
    'moving',
  ])
  // 動かす数の上限を超えた演者は，止め絵で出す．
  expect(cast.fitted([size(20), size(20), size(20)], 250, 2)).toEqual(['moving', 'moving', 'still'])
  // 止め絵を先に置く：後の演者の止め絵が入らなくなるなら，先の演者も動かさない．
  expect(cast.fitted([size(100, 40), size(100, 40), size(100, 40)], 150, 6)).toEqual(['still', 'still', 'still'])
  // 止め絵も入らない演者と，絵の無い演者は，省く．
  expect(cast.fitted([size(100, 60), size(100, 60), undefined, size(100, 30)], 100, 6)).toEqual([
    'still',
    'omitted',
    'omitted',
    'still',
  ])
  // 上限が無ければ，どの演者も動かす．
  expect(cast.fitted([size(100), size(100)], Infinity, Infinity)).toEqual(['moving', 'moving'])
})

test('動かす絵は6枚までで，本体・働く分身・眠る分身の順に取る', ONE, async ($, on) => {
  const { clock } = world(on)
  await start($)
  for (const id of ['a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
  }
  const moving = async () => (await actors($)).map(actor => actor.source.includes('animation'))
  expect(await moving()).toEqual([true, true, true, true, true, true, false, false])

  // 眠った分身は止めて，働く分身を動かす．入れ替えは2回の描画に分け，先に止めて，間を置いてから動かす．
  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  expect(await moving()).toEqual([true, false, true, true, true, true, false, false])
  expect(await moving()).toEqual([true, false, true, true, true, true, false, false])
  await clock.advance(500)
  expect(await moving()).toEqual([true, false, true, true, true, true, true, false])
})

test('動く絵が入らず止め絵になった演者は，動かす枠を取らない', OVERSIZED, async ($, on) => {
  const { clock } = world(on)
  await start($)
  for (const id of ['a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
  }
  const moving = async () => (await actors($)).map(actor => actor.source.includes('animation'))
  expect(await moving()).toEqual([true, true, true, true, true, true, false, false])

  // 書き始めた分身は動く絵が入らず，止め絵になる．空いた枠は，次の演者が，間を置いてから取る．
  await $.tool.call({ tool: 'Write', file_path: '/a', content: '', agentId: 'a2' })
  expect(await moving()).toEqual([true, true, false, true, true, true, false, false])
  await clock.advance(500)
  expect(await moving()).toEqual([true, true, false, true, true, true, true, false])
})

test('省いた演者は，動かす絵の位置に数えない', () => {
  // 位置は，置く絵の並びで数える．止め絵も入らない演者の後ろの演者は，前へ詰めて数える．
  expect(cast.fitted([{ moving: 50, still: 10 }, { moving: 500, still: 300 }, { moving: 50, still: 10 }], 200, 6)).toEqual([
    'moving',
    'omitted',
    'moving',
  ])
})

test('絵の大きさと動かす数の上限は VS Code だけに当て，ほかの画面では全員をその絵のまま動かす', HEAVY, async ($, on) => {
  world(on)
  await start($)
  await $.tool.call({ tool: 'Write', file_path: '/a', content: '' })
  for (const id of ['a1', 'a2', 'a3', 'a4', 'a5', 'a6', 'a7']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
    await $.tool.call({ tool: 'Write', file_path: '/a', content: '', agentId: id })
  }

  const names = ['main-write', ...Array<string>(7).fill('sub-write')]
  for (const surface of ['desktop', 'mobile'] as const) {
    const drawn = await actors($, surface)
    expect(drawn.map(actor => nameOf(actor.source))).toEqual(names)
    expect(drawn.every(actor => actor.source.includes('animation'))).toBe(true)
  }

  // VS Code では，入る2体だけを動かし，残りは止め絵で出す．
  const drawn = await actors($)
  expect(drawn.map(actor => nameOf(actor.source))).toEqual(names)
  expect(drawn.map(actor => actor.source.includes('animation'))).toEqual([true, true, ...Array<boolean>(6).fill(false)])
})

test('本体が眠る間，パネルの下に，キャッシュが切れるまでの残りを分で書き，切れたら深く眠る', ONE, async ($, on) => {
  const { clock, step } = world(on)
  await start($)
  step.usage = spent({ '5m': 100 })
  await request($)
  // 分身の要求は，本体のキャッシュの寿命に数えない．
  step.usage = spent({ '1h': 100 })
  await request($, 'a1')
  // 働いている間は書かない．
  expect(await captions($)).toEqual([''])

  await clock.advance(30_000)
  await rest($)
  const ui = await $.ui.mount({ ...PANE, surface: 'vscode' })
  const note = async () => (await ui.findAll({ type: 'Text' })).map(text => text.text).at(-1)
  // 寿命は，返答を終えた時刻でなく，要求を送った時刻から数える．残りの分は切り上げる．
  expect(await note()).toBe('深く眠るまで，あと5分．')
  await clock.advance(30_000)
  expect(await note()).toBe('深く眠るまで，あと4分．')
  await clock.advance(3 * 60_000)
  expect(await note()).toBe('深く眠るまで，あと1分．')
  // 切れても行は消さず，切れたことを書く．
  await clock.advance(60_000)
  expect(await note()).toBe('深く眠っている．')
  await ui.unmount()

  // 話しかけると，起きるので書かない．
  await say($, '次の依頼')
  expect(await captions($)).toEqual([''])
})

test('眠りの深さの行は端末でも書き，見守る間と，寿命が分からないか忘れたときは書かない', ONE, async ($, on) => {
  const { step } = world(on)
  await start($)
  // 要求を送る前は，寿命が分からない．
  await rest($)
  expect(await captions($)).toEqual([''])

  step.usage = spent({ '1h': 100 })
  await request($)
  await rest($)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.findAll({ type: 'Text' })).map(text => text.text)).toEqual([
    '本体：眠る',
    '深く眠るまで，あと60分．',
  ])
  await ui.unmount()

  // 裏で分身が働く間，本体は見守るので書かない．
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  expect(await captions($)).toEqual(['', 'Explore'])

  // 分身が終われば，本体はまた眠るので書く．
  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  expect((await captions($)).at(-1)).toBe('深く眠るまで，あと60分．')

  // 圧縮のあとは，前の寿命を忘れる．
  await $.classic.PostCompact({ trigger: 'manual', compact_summary: '' })
  expect(await captions($)).toEqual(['', 'Explore'])

  // 会話の消去のあとも，前の寿命を忘れる．
  await request($)
  await $.classic.SessionStart({ source: 'clear' })
  await rest($)
  expect(await captions($)).toEqual([''])
})

test('開き直した会話では，本体が返答を待って眠り，期限切れと告げられたときだけ深く眠る', FLOCK, async ($, on) => {
  const { clock, step } = world(on)
  await start($)
  const names = async () => (await actors($)).map(actor => nameOf(actor.source))
  // 起動では「考える」で始まる．
  await $.classic.SessionStart({ source: 'startup' })
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])

  for (const source of ['resume', 'fork'] as const) {
    // 前の会話の分身と一言と寿命は，開き直した会話に残さない．
    await say($, '前の依頼')
    await clock.settle()
    await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
    step.usage = spent({ '1h': 100 })
    await request($)
    await $.classic.SessionStart({ source, context_tokens: 1000, prompt_cache_likely_expired: false })
    expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：眠る'])
    expect(await names()).toEqual(['main-rest'])
    // 期限内なら，寿命は分からないので，行は出ない．
    expect(await captions($)).toEqual([''])

    await $.classic.SessionStart({ source, context_tokens: 1000, prompt_cache_likely_expired: true })
    expect(await names()).toEqual(['main-deep'])
    expect(await captions($)).toEqual(['', '深く眠っている．'])
  }

  // 話しかけると起き，次の要求からは，その寿命を数える．
  await say($, '次の依頼')
  expect((await actors($)).map(actor => actor.alt)).toEqual(['本体：考える'])
  step.usage = spent({ '5m': 100 })
  await request($)
  await rest($)
  expect((await captions($)).at(-1)).toBe('深く眠るまで，あと5分．')
})

test('開き直した本体の眠気は，開き直した会話の量で決まる', FLOCK, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SessionStart({ source: 'resume', context_tokens: 160_000 })
  // 眠る絵は眠気を描き分けないので，本体が分身を見守る絵で確かめる．
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  expect(nameOf((await actors($))[0]?.source ?? '')).toMatch(/^main-watch(-bath)?-2$/)
})

test('切れたとだけ分かっている寿命は残りが0分で，次の要求には引き継がない', () => {
  const lapsed = cast.lapsed(1_000)
  expect(cast.minutesLeft(lapsed, 1_000)).toBe(0)
  expect(cast.untilNextMinute(lapsed, 1_000)).toBe(undefined)
  const { ephemeral_5m_input_tokens: _5m, ephemeral_1h_input_tokens: _1h, ...unnamed } = spent({ '5m': 100 })
  for (const usage of [unnamed, spent({}, 500), spent({}), null]) {
    expect(cast.cached(lapsed, usage, 2_000)).toBe(null)
  }
  expect(cast.cached(lapsed, spent({ '1h': 50 }), 2_000)).toEqual({ at: 2_000, lifetime: 60 * 60_000 })
})

test('省いた演者の断りと眠りの深さの行が両方あれば，断りを先に書く', DENSE, async ($, on) => {
  const { step } = world(on)
  await start($)
  for (const id of ['a1', 'a2']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
    await $.classic.SubagentStop({
      agent_id: id,
      agent_type: 'Explore',
      agent_transcript_path: '/t',
      stop_hook_active: false,
    })
  }
  step.usage = spent({ '5m': 100 })
  await request($)
  await rest($)

  // 止め絵は2枚まで入り，3体目を省く．
  expect((await captions($)).slice(-2)).toEqual([
    'ほか1体は，この画面が一度に描ける量を超えるので，省いている．',
    '深く眠るまで，あと5分．',
  ])
})

test('キャッシュに書いた要求は，その書き込みの寿命（5分か1時間．両方なら短い方）を持つ', () => {
  const at = 1_000
  expect(cast.cached(null, spent({ '5m': 50 }), at)).toEqual({ at, lifetime: 5 * 60_000 })
  expect(cast.cached(null, spent({ '1h': 50 }), at)).toEqual({ at, lifetime: 60 * 60_000 })
  expect(cast.cached(null, spent({ '5m': 50, '1h': 50 }), at)).toEqual({ at, lifetime: 5 * 60_000 })
})

test('読むだけの要求は，前と同じ長さの寿命を，その要求を送った時刻から改めて持つ', () => {
  const at = 1_000
  const hour = 60 * 60_000
  expect(cast.cached({ at: 0, lifetime: hour }, spent({}, 500), at)).toEqual({ at, lifetime: hour })
  // 前の寿命が分からなければ，分からないまま．
  expect(cast.cached(null, spent({}, 500), at)).toBe(null)
})

test('読みも書きもしない要求と，使用量が届かない要求は，前の寿命をそのまま残す', () => {
  const was = { at: 0, lifetime: 60 * 60_000 }
  expect(cast.cached(was, spent({}), 1_000)).toBe(was)
  expect(cast.cached(was, null, 1_000)).toBe(was)
})

test('使用量がキャッシュの寿命を伝えない接続先では，寿命が分からない', () => {
  const { ephemeral_5m_input_tokens: _5m, ephemeral_1h_input_tokens: _1h, ...unnamed } = spent({ '5m': 100 })
  expect(cast.cached(null, unnamed, 1_000)).toBe(null)
})

test('キャッシュが切れるまでの残りの分と，表示が次に変わるまでの時間', () => {
  const kept = { at: 0, lifetime: 5 * 60_000 }
  expect([0, 1, 60_000, 299_999, 300_000, 400_000].map(now => cast.minutesLeft(kept, now))).toEqual([
    5, 5, 4, 1, 0, 0,
  ])
  expect([0, 1, 60_000, 299_999, 300_000].map(now => cast.untilNextMinute(kept, now))).toEqual([
    60_000, 59_999, 60_000, 1, undefined,
  ])
})

test('絵は，分身の絵・眠気の段階の絵・描き分けない絵・「考える」の絵の順に探す', () => {
  const sub = { ...cast.EMPTY.actors[0]!, id: 'a1', role: 'run' as const }
  const all = { actors: [{ ...cast.EMPTY.actors[0]!, role: 'run' as const }, sub], sleepiness: 2 }
  const [main] = all.actors
  const pick = (actor: typeof sub, owned: string[]) => cast.pictured(all, actor, owned, false)
  expect(pick(main!, ['main-run-2', 'main-run-0', 'main-think-2'])).toBe('main-run-2')
  expect(pick(main!, ['main-run-0', 'main-think-2'])).toBe('main-run-0')
  expect(pick(main!, ['main-run', 'main-think-2'])).toBe('main-run')
  expect(pick(main!, ['main-think-2', 'main-think-0'])).toBe('main-think-2')
  expect(pick(main!, ['main-think'])).toBe('main-think')
  expect(pick(main!, [])).toBe(undefined)
  // 分身に眠気は無い．
  expect(pick(sub, ['sub-run', 'main-run-2', 'main-run-0'])).toBe('sub-run')
  expect(pick(sub, ['main-run-2', 'main-run-0', 'sub-think'])).toBe('main-run-0')
  expect(pick(sub, ['main-run', 'sub-think'])).toBe('main-run')
  expect(pick(sub, ['sub-think', 'main-think-0'])).toBe('sub-think')
})

test('役割の場面は，持っている絵の名前から読み，くじで同じ確率に選ぶ', () => {
  const actor = { ...cast.EMPTY.actors[0]!, role: 'watch' as const }
  const owned = ['main-think-0', 'main-watch-0', 'main-watch-2', 'main-watch-bath-0', 'main-watch-preen']
  const at = (lot: number, sleepiness = 0, id = 'main') => {
    const one = { ...actor, id, lot }

    return cast.pictured({ actors: [one], sleepiness }, one, owned, false)
  }
  // 場面は3つ（場面の付かない絵，bath，preen）で，くじの3等分に当たる．
  expect([0, 0.33, 0.34, 0.66, 0.67, 0.99].map(lot => at(lot))).toEqual([
    'main-watch-0',
    'main-watch-0',
    'main-watch-bath-0',
    'main-watch-bath-0',
    'main-watch-preen',
    'main-watch-preen',
  ])
  // 眠気の段階が変わっても場面は変わらず，その段階の絵が無ければ段階0の絵で代える．
  expect([0, 0.5, 0.9].map(lot => at(lot, 2))).toEqual(['main-watch-2', 'main-watch-bath-0', 'main-watch-preen'])
  // 分身も，本体の絵の場面から選ぶ．
  expect(at(0.5, 2, 'a1')).toBe('main-watch-bath-0')
  // 場面を持たない役割では，くじによらず同じ絵．
  const thinker = { ...actor, role: 'think' as const, lot: 0.9 }
  expect(cast.pictured({ actors: [thinker], sleepiness: 0 }, thinker, owned, false)).toBe('main-think-0')
})

test('深い眠りの間，眠る演者には深い眠りの絵を出し，無ければ眠る絵で代える', () => {
  const main = { ...cast.EMPTY.actors[0]!, isIdle: true }
  const sub = { ...cast.EMPTY.actors[0]!, id: 'a1', isDone: true }
  const busy = { ...cast.EMPTY.actors[0]!, id: 'a2', isDone: false }
  const asleep = { actors: [main, sub], sleepiness: 1 }
  const owned = ['main-think-0', 'main-rest', 'main-deep', 'sub-rest']
  expect(cast.pictured(asleep, main, owned, true)).toBe('main-deep')
  expect(cast.pictured(asleep, sub, owned, true)).toBe('main-deep')
  expect(cast.pictured(asleep, sub, [...owned, 'sub-deep'], true)).toBe('sub-deep')
  expect(cast.pictured(asleep, main, ['main-think-0', 'main-rest'], true)).toBe('main-rest')
  // 深い眠りでなければ，眠る絵．
  expect(cast.pictured(asleep, main, owned, false)).toBe('main-rest')
  expect(cast.pictured(asleep, sub, owned, false)).toBe('sub-rest')
  // 眠っていない演者は，深い眠りの絵にならない．
  expect(cast.pictured({ actors: [main, busy], sleepiness: 0 }, busy, owned, true)).toBe('main-think-0')
})

test('個体は，列にいない本体になれる個体から付け，出払えば，それ以外の個体を少ない順・並び順に付ける', () => {
  const troupe = { leads: LEADS, extras: EXTRAS }
  const first = () => 0
  const born = (id: string) => ({ ...cast.EMPTY.actors[0]!, id })
  const who = (state: typeof cast.EMPTY) => state.actors.map(actor => actor.individual)
  const of = (ids: string[]) => cast.enrolled({ actors: ids.map(born), sleepiness: 0 }, troupe, first)
  expect(who(of(['main', 'a1', 'a2', 'a3', 'a4', 'a5', 'a6']))).toEqual([
    'red',
    'blue',
    'green',
    'white',
    'brown',
    'white',
    'brown',
  ])
  // 乱数は，空いている個体の中から選ぶ．
  expect(who(cast.enrolled({ actors: [born('main'), born('a1')], sleepiness: 0 }, troupe, () => 0.99))).toEqual([
    'green',
    'blue',
  ])
  // 付いた個体は変えず，状態も変えない．
  const full = of(['main', 'a1', 'a2', 'a3'])
  expect(cast.enrolled(full, troupe, () => 0.5)).toBe(full)
  // 分身が列を外れて空いた個体は，次の分身が取る．
  const left = { ...full, actors: full.actors.filter(actor => actor.id !== 'a1') }
  expect(who(cast.enrolled({ ...left, actors: [...left.actors, born('a9')] }, troupe, first))).toEqual([
    'red',
    'green',
    'white',
    'blue',
  ])
  // 個体を持たないキャラクターでは，誰にも付けない．付いていた個体は外す．
  const none = { leads: [], extras: [] }
  expect(who(cast.enrolled(full, none, first))).toEqual(['', '', '', ''])
  expect(cast.enrolled(cast.EMPTY, none, first)).toBe(cast.EMPTY)
  // 本体になれない個体を持つ本体と，このキャラクターのものでない個体を持つ演者には，付け直す．
  const odd = { actors: [{ ...born('main'), individual: 'white' }, { ...born('a1'), individual: 'grey' }], sleepiness: 0 }
  expect(who(cast.enrolled(odd, troupe, first))).toEqual(['red', 'blue'])
})

test('本体は，いまの個体と列にいる分身の個体を除いた個体へ替わり，空きが無ければ替わらない', () => {
  const troupe = { leads: LEADS, extras: EXTRAS }
  const born = (id: string, individual: string) => ({ ...cast.EMPTY.actors[0]!, id, individual })
  const who = (state: typeof cast.EMPTY) => state.actors[0]?.individual
  const alone = { actors: [born('main', 'red')], sleepiness: 0 }
  expect(who(cast.swapped(alone, troupe, () => 0))).toBe('blue')
  expect(who(cast.swapped(alone, troupe, () => 0.99))).toBe('green')
  const pair = { actors: [born('main', 'red'), born('a1', 'blue')], sleepiness: 0 }
  expect(who(cast.swapped(pair, troupe, () => 0))).toBe('green')
  const trio = { actors: [...pair.actors, born('a2', 'green')], sleepiness: 0 }
  expect(cast.swapped(trio, troupe, () => 0)).toBe(trio)
})

test('場面のくじは，画面に出す役割が替わった演者と，加わった演者だけが引き直す', () => {
  const main = { ...cast.EMPTY.actors[0]!, lot: 0.1 }
  const sub = { ...cast.EMPTY.actors[0]!, id: 'a1', lot: 0.2 }
  const was = { actors: [main, sub], sleepiness: 0 }
  const lots = (next: typeof was) => cast.staged(was, next, () => 0.9).actors.map(actor => actor.lot)
  // 役割が続く間は，眠気の段階が変わっても引き直さない．
  const sleepier = { ...was, sleepiness: 2 }
  expect(cast.staged(was, sleepier, () => 0.9)).toBe(sleepier)
  // 役割が替わった演者．
  expect(lots({ ...was, actors: [{ ...main, role: 'watch' as const }, sub] })).toEqual([0.9, 0.2])
  // 「呼ぶ」になったときも，元の役割へ戻ったときも引き直す．
  const calling = { ...was, actors: [main, { ...sub, asks: ['t1'] }] }
  expect(lots(calling)).toEqual([0.1, 0.9])
  expect(cast.staged(calling, was, () => 0.9).actors.map(actor => actor.lot)).toEqual([0.1, 0.9])
  // 加わった演者．
  expect(lots({ ...was, actors: [main, sub, { ...sub, id: 'a2', lot: 0 }] })).toEqual([0.1, 0.2, 0.9])
})

test('まれな色変わりのくじは，場面のくじと同じときに，場面の次に引き直す', () => {
  const main = { ...cast.EMPTY.actors[0]!, lot: 0.1, luck: 0.2 }
  const sub = { ...main, id: 'a1' }
  const was = { actors: [main, sub], sleepiness: 0 }
  const rolls = [0.3, 0.995, 0.4, 0.5]
  const draw = () => rolls.shift() ?? 0
  // 役割が替わった本体と，加わった分身が，場面，色変わりの順に引く．役割が続く分身は引かない．
  const next = { ...was, actors: [{ ...main, role: 'watch' as const }, sub, { ...sub, id: 'a2' }] }
  expect(cast.staged(was, next, draw).actors.map(actor => [actor.lot, actor.luck])).toEqual([
    [0.3, 0.995],
    [0.1, 0.2],
    [0.4, 0.5],
  ])
  // 眠気の段階が変わっても引き直さない．
  const sleepier = { ...was, sleepiness: 2 }
  expect(cast.staged(was, sleepier, draw)).toBe(sleepier)
})

test('まれな色変わりは，くじの上の端から，確率の幅ずつに当たる', () => {
  // 1%の色変わりは，くじが0.99以上で当たる．引き直す前のくじ（0）には当たらない．
  expect([0, 0.5, 0.9899, 0.99, 0.999].map(luck => cast.rareOf([0.01], luck))).toEqual([
    undefined,
    undefined,
    undefined,
    0,
    0,
  ])
  // 幾つもあれば，先のものから順に幅を取る．
  expect([0.69, 0.7, 0.89, 0.9, 0.99].map(luck => cast.rareOf([0.1, 0.2], luck))).toEqual([undefined, 1, 1, 0, 0])
  expect(cast.rareOf([], 0.999)).toBeUndefined()
  expect(cast.rareOf([1], 0)).toBe(0)
})

test('個体を持つキャラクターでは，演者ごとに個体が付き，本体になれる個体は重ならない', FLOCK, async ($, on) => {
  world(on)
  await start($)
  const who = async () => (await actors($)).map(actor => whoOf(actor.source))
  // 本体には，加わってすぐ，本体になれる個体が付く．
  const [main] = await who()
  expect(LEADS).toContain(main)
  expect((await actors($))[0]?.source).toContain(`/bird/sprites/${main}/main-think-0.svg`)

  for (const id of ['a1', 'a2', 'a3', 'a4', 'a5']) {
    await $.classic.SubagentStart({ agent_id: id, agent_type: 'Explore' })
  }
  const flock = await who()
  // 先の3体が本体になれる個体を分け合い，4体目からは，それ以外の個体を並び順に繰り返す．
  expect([...flock.slice(0, 3)].sort()).toEqual([...LEADS].sort())
  expect(flock.slice(3)).toEqual(['white', 'brown', 'white'])

  // 役割が替わっても，分身が眠っても，個体は変わらない．
  await $.tool.call({ tool: 'Read', file_path: '/a', agentId: 'a1' })
  await $.classic.SubagentStop({
    agent_id: 'a3',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  expect([...(await who())].sort()).toEqual([...flock].sort())
  // それ以外の個体は，持っていない役割の絵を「考える」の絵で代え，眠れば眠る絵になる．
  expect((await actors($)).filter(actor => whoOf(actor.source) === 'white').map(actor => nameOf(actor.source)).sort()).toEqual([
    'main-rest',
    'main-think-0',
  ])
})

test('本体は，ユーザー自身の依頼のたびに別の個体へ替わる', FLOCK, async ($, on) => {
  world(on)
  await start($)
  const who = async () => (await actors($)).map(actor => whoOf(actor.source))
  let [main] = await who()
  for (const text of ['一つ目', '二つ目', '三つ目', '四つ目']) {
    await say($, text)
    const [next] = await who()
    expect(LEADS).toContain(next)
    expect(next).not.toBe(main)
    main = next
  }

  // 機械が入れた番では替わらない．
  await notify($, '知らせ')
  expect((await who())[0]).toBe(main)

  // スラッシュコマンドも依頼なので，替わる．
  await command($, 'docs:polish')
  const [switched] = await who()
  expect(LEADS).toContain(switched)
  expect(switched).not.toBe(main)
  main = switched

  // 働いている分身の個体へは替わらない．2体が残りの個体を持っていれば，替わらない．
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  const [, sub] = await who()
  await say($, '五つ目')
  const [next] = await who()
  expect([main, sub]).not.toContain(next)
  await $.classic.SubagentStart({ agent_id: 'a2', agent_type: 'Explore' })
  await say($, '六つ目')
  expect((await who())[0]).toBe(next)
})

test('役割が替わるたびに場面を選び直し，役割が続く間は，眠気の段階が変わっても保つ', FLOCK, async ($, on) => {
  const { clock, usage } = world(on)
  await start($)
  const name = async () => nameOf((await actors($))[0]?.source ?? '')
  const seen = new Set<string | undefined>()
  // 「見守る」と「調べる」を行き来する．「見守る」のたびに，2つの場面のどちらかが出る．
  for (let i = 0; i < 40; i++) {
    await $.tool.call({ tool: 'Agent', description: '調べもの', prompt: '…', subagent_type: 'Explore' })
    const scene = await name()
    seen.add(scene)
    // 役割が続く間は変わらない．眠気の段階が上がれば，同じ場面の，その段階の絵になる．
    usage.tokens = 160_000
    await $.tool.call({ tool: 'Agent', description: '調べもの', prompt: '…', subagent_type: 'Explore' })
    expect(await name()).toBe(scene?.replace(/0$/, '2'))
    usage.tokens = 10_000
    await clock.advance(cast.HOLD_MS)
    await $.tool.call({ tool: 'Read', file_path: '/a' })
    expect(await name()).toBe('main-research-0')
    await clock.advance(cast.HOLD_MS)
  }
  expect([...seen].sort()).toEqual(['main-watch-0', 'main-watch-bath-0'])
})

test('眠りの深さの行が「深く眠っている．」に替わると，本体も眠る分身も深い眠りの絵に替わる', FLOCK, async ($, on) => {
  const { clock, step } = world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  await $.classic.SubagentStop({
    agent_id: 'a1',
    agent_type: 'Explore',
    agent_transcript_path: '/t',
    stop_hook_active: false,
  })
  step.usage = spent({ '5m': 100 })
  await request($)
  await rest($)
  const names = async () => (await actors($)).map(actor => nameOf(actor.source))
  expect(await names()).toEqual(['main-rest', 'main-rest'])
  expect((await captions($)).at(-1)).toBe('深く眠るまで，あと5分．')

  await clock.advance(5 * 60_000 - 1)
  expect(await names()).toEqual(['main-rest', 'main-rest'])
  await clock.advance(1)
  expect((await captions($)).at(-1)).toBe('深く眠っている．')
  expect(await names()).toEqual(['main-deep', 'main-deep'])

  // 話しかけると，起きる（「考える」の場面は，2つのどちらか）．
  await say($, '次の依頼')
  expect(await names()).toEqual([expect.stringMatching(/^main-think(-scratch)?-0$/)])
})

test('深い眠りの絵を持たないキャラクターは，深く眠っても眠る絵のまま', ONE, async ($, on) => {
  const { clock, step } = world(on)
  await start($)
  step.usage = spent({ '5m': 100 })
  await request($)
  await rest($)
  await clock.advance(5 * 60_000)
  expect((await captions($)).at(-1)).toBe('深く眠っている．')
  expect((await actors($)).map(actor => nameOf(actor.source))).toEqual(['main-rest'])
})

test('映すキャラクターを切り替えると，個体の割り当てをやり直す', MIXED, async ($, on) => {
  world(on)
  await start($)
  await $.classic.SubagentStart({ agent_id: 'a1', agent_type: 'Explore' })
  const who = async () => (await actors($)).map(actor => whoOf(actor.source))
  const flock = await who()
  expect(new Set(flock).size).toBe(2)
  expect(flock.every(name => LEADS.includes(name ?? ''))).toBe(true)

  // 個体を持たないキャラクターでは，今までどおり，個体の無い絵で映る．
  await open($, 'fox')
  expect((await actors($)).map(actor => actor.source.match(/\/fox\/sprites\/[a-z0-9-]+\.svg/) !== null)).toEqual([true, true])

  // 個体を持つキャラクターへ戻すと，付け直す．
  await open($, 'bird')
  const again = await who()
  expect(new Set(again).size).toBe(2)
  expect(again.every(name => LEADS.includes(name ?? ''))).toBe(true)
})

test('端末では，役割を文字で並べる', ONE, async ($, on) => {
  world(on)
  await start($)
  await $.tool.call({ tool: 'Write', file_path: '/a', content: '' })

  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text' }))?.text).toBe('本体：書く')
  await ui.unmount()
})

test('絵の下の一言は，切った印まで含めて幅に収まるよう切る（全角と「…」は2字ぶん）', () => {
  expect(cast.brief('abcdef', 6)).toBe('abcdef')
  expect(cast.brief('abcdefg', 6)).toBe('abcd…')
  expect(cast.brief('設計文書と実装の照合', 10)).toBe('設計文書…')
})

test('眠気の段階の境目', () => {
  expect(
    [undefined, 99_999, 100_000, 149_999, 150_000, 199_999, 200_000, 900_000].map(
      cast.sleepinessOf,
    ),
  ).toEqual([0, 0, 1, 1, 2, 2, 3, 3])
})
