import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, mock, test } from 'claude-code/testing'

const ROOT = '/work/project'
const KEY = `handoff:${ROOT}`
const HANDOFF = 'docs/plan.md を読み，続きから進める．'
const SKILL = '/baton:write-handoff'
const BODY = '対象：このセッションの仕事の続き．'
const CRITERIA = '**移る**のは，次のどれかに当たるとき．\n\n- **別の仕事の前**：次の仕事が独立である．'
// スキルの文面の代わり：見立ての節を，前後の節で挟む．
const SKILL_TEXT = `---\nname: write-handoff\n---\n\n${BODY}\n\n## 手順\n\n1. 見立てる．\n\n## 見立て\n\n${CRITERIA}\n\n## 引き継ぎ文\n\n短く書く．\n`

/** 引き継ぎ文を，柵に `baton` と書いたコードブロックにする． */
const block = (text: string, fence = '```'): string => `${fence}baton\n${text}\n${fence}`

/** エンジンの代わり：コンテキストの量・キャッシュの寿命・入力欄・store・トーストに答える． */
const world = (on: On) => {
  const seen = {
    tokens: 10_000 as number | undefined,
    ttl: '1h' as '5m' | '1h' | undefined,
    session: 'old',
    root: ROOT,
    // スキルの文面．読めないなら undefined．
    skill: SKILL_TEXT as string | undefined,
    read: [] as string[],
    // 下の層（他のフック）がツールの結果に添えた知らせ．
    beneath: undefined as string[] | undefined,
    // 下の層の Stop フックの答え．
    stopped: {} as { block?: string; preventContinuation?: true; additionalContext?: string[] },
    // 下の層のフックが，人の送信を止める理由．止めないなら undefined．
    refused: undefined as string | undefined,
    // スキルの文面を読んでから・入力欄を読んでから・入力欄に入れてから，答える前に，検査が挟む仕事．
    during: {} as Partial<Record<'skill' | 'read' | 'fill', () => Promise<void>>>,
    toasts: [] as string[],
    // 入力欄に入れようとした回数と，入った文．
    tries: 0,
    filled: [] as string[],
    draft: '',
    // 入力欄が文を受けるか．受けないときの理由（`no_composer` など）は，フックからは返せない（エンジンが外す）．
    box: 'ready' as 'ready' | 'busy',
    store: new Map<string, unknown>(),
  }
  const clock = mock.clock(on, { now: 100_000 })
  on('store.get', (_, e) => ({ value: seen.store.get(e.key) }))
  on('store.set', (_, e) => {
    seen.store.set(e.key, e.value)

    return { value: undefined }
  })
  on('store.delete', (_, e) => {
    seen.store.delete(e.key)

    return { value: undefined }
  })
  on('session.root', () => ({ value: seen.root }))
  on('session.id', () => ({ value: seen.session }))
  on('session.usage', () => ({
    value: {
      startedAt: 0,
      context: { window: 1_000_000, tokens: seen.tokens },
      rateLimits: [],
      ...(seen.ttl === undefined ? {} : { promptCache: { isWarm: true, ttl: seen.ttl } }),
    },
  }))
  on('fs.read', async (_, e) => {
    seen.read.push(e.path)
    await seen.during.skill?.()

    return seen.skill === undefined ? { deny: 'no such file' } : { value: seen.skill }
  })
  on('ui.toast', (_, e) => {
    seen.toasts.push(e.text)

    return { value: undefined }
  })
  on('prompt.read', async () => {
    const text = seen.draft
    await seen.during.read?.()

    return { value: { text, cursor: text.length } }
  })
  on('prompt.fill', async (_, e) => {
    seen.tries += 1
    if (seen.box === 'busy') return { isFilled: false }
    seen.filled.push(e.text)
    seen.draft = e.text
    await seen.during.fill?.()

    return { isFilled: true }
  })
  on('session.attach', (_, e) => ({ clientId: e.clientId }))
  on('prompt.submit', (_, e) => (seen.refused === undefined ? { text: e.text } : { drop: seen.refused }))
  on('skill.prompt', (_, e) => ({ text: e.text }))
  on('classic.Stop', () => seen.stopped)
  on('classic.PostCompact', () => ({}))
  on('classic.SessionStart', () => ({}))
  on('classic.PostToolUse', () => (seen.beneath === undefined ? {} : { additionalContext: seen.beneath }))
  on('classic.PostToolUseFailure', () => ({}))

  return Object.assign(seen, { clock })
}

/** ツールを1回走らせ終え，結果に添えられた知らせを返す．`agentId` を渡すと，そのエージェントの呼び出しになる． */
const use = async ($: Engine, agentId?: string): Promise<readonly string[] | undefined> =>
  (
    await $.classic.PostToolUse({
      tool_name: 'Read',
      tool_input: { file_path: '/a' },
      tool_response: {},
      tool_use_id: 't',
      agent_id: agentId,
    })
  ).additionalContext

/** 返答を終える． */
const stop = ($: Engine, reply: string, more: Record<string, unknown> = {}): Promise<unknown> =>
  $.classic.Stop({ stop_hook_active: false, last_assistant_message: reply, ...more } as never)

/** 人が文を打って送る．`command` を渡すと，スラッシュコマンドの入力になる． */
const send = ($: Engine, text: string, command?: { name: string; args: string }): Promise<unknown> =>
  $.prompt.submit({ text, wait: false, origin: { kind: 'composer' }, ...(command === undefined ? {} : { command }) })

/** baton のスキルを読み込み，Claude に渡る文面を返す． */
const load = async ($: Engine): Promise<string> =>
  (await $.skill.prompt({ skill: 'baton:write-handoff', text: BODY, pluginName: 'baton' })).text

// ── 知らせる ─────────────────────────────────────────

test('コンテキストが決めた量に達したら，見立ての基準と事実を同梱した知らせをツールの結果に1回だけ添え，達する前は添えない', async ($, on) => {
  const seen = world(on)

  seen.tokens = 149_999
  expect(await use($)).toBeUndefined()

  seen.tokens = 163_000
  const note = await use($)
  expect(note).toHaveLength(1)
  expect(note?.[0]).toContain('約16万トークンに達した')
  expect(note?.[0]).toContain('急ぐ理由にはしない')
  expect(note?.[0]).toContain(`移ると決めたときだけ，${SKILL} を読み込んで従う`)
  expect(note?.[0]).toContain('15万トークンから，5万トークン増えるたびに届く')
  expect(note?.[0]).toContain(`## 見立て\n\n${CRITERIA}\n\n## いまの事実`)
  expect(note?.[0]).toContain('最後のやり取りから1時間')
  expect(note?.[0]).not.toContain('引き継ぎ文')
  expect(seen.read).toHaveLength(1)
  expect(seen.read[0]).toMatch(/skills[\\/]write-handoff[\\/]SKILL\.md$/)

  expect(await use($)).toBeUndefined()
})

test('量が5万トークン増えるたびに短く知らせ直し，基準は届け直さず，境目を飛び越えても1回にまとめる', async ($, on) => {
  const seen = world(on)

  seen.tokens = 163_000
  expect(await use($)).toHaveLength(1)
  seen.tokens = 199_999
  expect(await use($)).toBeUndefined()
  seen.tokens = 200_000
  const again = await use($)
  expect(again?.[0]).toContain('約20万トークン')
  expect(again?.[0]).toContain('急ぐ理由にはしない')
  expect(again?.[0]).toContain('先に届いた「見立て」')
  expect(again?.[0]).not.toContain(CRITERIA)
  expect(seen.read).toHaveLength(1)

  // 20万の次は25万で，30万を越えたら次は35万になる．
  seen.tokens = 310_000
  expect((await use($))?.[0]).toContain('約31万トークン')
  seen.tokens = 349_999
  expect(await use($)).toBeUndefined()
  seen.tokens = 350_000
  expect(await use($)).toHaveLength(1)
})

test('スキルの文面の改行が CRLF でも，見立ての基準を写す', async ($, on) => {
  const seen = world(on)
  seen.skill = SKILL_TEXT.replace(/\n/g, '\r\n')
  seen.tokens = 150_000

  expect((await use($))?.[0]).toContain(`## 見立て\n\n${CRITERIA}\n\n## いまの事実`)
})

test('見立ての基準を読めなければ，スキルを読み込むよう知らせ，次の知らせで読み直す', async ($, on) => {
  const seen = world(on)
  seen.skill = undefined
  seen.tokens = 150_000

  const note = await use($)
  expect(note?.[0]).toContain(`会話に見当たらなければ，${SKILL} を読み込む`)
  expect(note?.[0]).not.toContain('## 見立て')

  seen.skill = '見立ての節が無い文面'
  seen.tokens = 200_000
  expect((await use($))?.[0]).toContain(`会話に見当たらなければ，${SKILL} を読み込む`)

  seen.skill = SKILL_TEXT
  seen.tokens = 250_000
  expect((await use($))?.[0]).toContain(CRITERIA)
})

test('知らせは下の層の文脈の後ろに足し，失敗した呼び出しにも添え，エージェントの呼び出しには添えない', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  seen.beneath = ['下の層の知らせ']

  expect(await use($, 'a1')).toEqual(['下の層の知らせ'])
  const failure = { tool_name: 'Read', tool_input: { file_path: '/a' }, tool_use_id: 't', error: 'no such file' }
  expect((await $.classic.PostToolUseFailure({ ...failure, agent_id: 'a1' })).additionalContext).toBeUndefined()

  const note = await use($)
  expect(note).toHaveLength(2)
  expect(note?.[0]).toBe('下の層の知らせ')
  expect(note?.[1]).toContain('baton：')

  seen.tokens = 200_000
  expect((await $.classic.PostToolUseFailure(failure)).additionalContext).toHaveLength(1)
})

test('量が測れないうちは知らせない', async ($, on) => {
  const seen = world(on)
  seen.tokens = undefined

  expect(await use($)).toBeUndefined()
})

test('自動の要約のあとに，基準を届け直して1回知らせる．人が選んだ要約とエージェントの要約は知らせない', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect(await use($)).toHaveLength(1)

  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '', agent_id: 'a1' } as never)
  expect(await use($)).toBeUndefined()

  seen.tokens = 40_000
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  const note = await use($)
  expect(note?.[0]).toContain('自動で要約された')
  expect(note?.[0]).toContain('急ぐ理由にはしない')
  expect(note?.[0]).toContain(CRITERIA)
  expect(await use($)).toBeUndefined()

  // 要約のあとにもう一度量に達したら，短く知らせる——基準は，要約のあとに届けてある．
  seen.tokens = 150_000
  const again = await use($)
  expect(again?.[0]).toContain('約15万トークン')
  expect(again?.[0]).not.toContain(CRITERIA)

  // 人が選んだ要約は知らせないが，前に届けた基準は失われたので，次の知らせで届け直す．
  seen.tokens = 30_000
  await $.classic.PostCompact({ trigger: 'manual', compact_summary: '' })
  expect(await use($)).toBeUndefined()
  seen.tokens = 150_000
  expect((await use($))?.[0]).toContain(CRITERIA)
})

test('自動の要約のあとも量が大きければ，要約の知らせに量の知らせを重ねない', async ($, on) => {
  const seen = world(on)
  seen.tokens = 190_000
  expect(await use($)).toHaveLength(1)

  seen.tokens = 160_000
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  expect((await use($))?.[0]).toContain('自動で要約された')
  expect(await use($)).toBeUndefined()
  seen.tokens = 200_000
  expect((await use($))?.[0]).toContain('約20万トークン')
})

test('自動の要約で量が減ったら，次に量に達したとき，間に何も走らせていなくても知らせる', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect(await use($)).toHaveLength(1)

  seen.tokens = 40_000
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  expect((await use($))?.[0]).toContain('自動で要約された')
  seen.tokens = 155_000
  expect((await use($))?.[0]).toContain('約15万トークン')
})

test('量をまだ知らせないうちに自動で要約され，そのあとも量が大きければ，要約の知らせだけを添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })

  expect((await use($))?.[0]).toContain('自動で要約された')
  expect(await use($)).toBeUndefined()
})

test('自動の要約のあとにツールを並べて呼んでも，要約の知らせを1回だけ，基準も一度だけ添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })

  const notes = (await Promise.all([use($), use($)])).flatMap(note => note ?? [])
  expect(notes).toHaveLength(1)
  expect(notes[0]).toContain('自動で要約された')
  expect(notes[0]).toContain(CRITERIA)
  expect(seen.read).toHaveLength(1)
})

test('基準を読む間に次の知らせが重なっても，基準は一度だけ添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  let overlapped: readonly string[] | undefined
  seen.during.skill = async () => {
    seen.during.skill = undefined
    seen.tokens = 200_000
    overlapped = await use($)
  }

  expect((await use($))?.[0]).toContain(CRITERIA)
  expect(overlapped?.[0]).toContain('約20万トークン')
  expect(overlapped?.[0]).not.toContain(CRITERIA)
})

test('自動の要約のあとに量が測れなければ，要約だけを知らせ，量の跡は残す', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect(await use($)).toHaveLength(1)

  seen.tokens = undefined
  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  expect((await use($))?.[0]).toContain('自動で要約された')
  seen.tokens = 170_000
  expect(await use($)).toBeUndefined()
})

test('量が減って15万を割ったら，15万に戻るまで知らせない', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect(await use($)).toHaveLength(1)

  for (const tokens of [100_000, 120_000, 149_999]) {
    seen.tokens = tokens
    expect(await use($)).toBeUndefined()
  }
  seen.tokens = 150_000
  expect(await use($)).toHaveLength(1)
})

test('巻き戻しで量が減ったら，知らせの跡をその量まで戻し，基準を届けた所より前へ戻ったら届け直す', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect((await use($))?.[0]).toContain(CRITERIA)
  seen.tokens = 310_000
  expect(await use($)).toHaveLength(1)

  // 31万から17万へ戻ると，次の境目は20万になる．16万で届けた基準は，会話に残っている．
  seen.tokens = 170_000
  expect(await use($)).toBeUndefined()
  seen.tokens = 200_000
  const again = await use($)
  expect(again?.[0]).toContain('約20万トークン')
  expect(again?.[0]).not.toContain(CRITERIA)

  // 15万を割らなくても，16万より前へ戻れば，基準は会話に残っていない．
  seen.tokens = 155_000
  expect(await use($)).toBeUndefined()
  seen.tokens = 200_000
  expect((await use($))?.[0]).toContain(CRITERIA)
})

test('人が選んだ要約のあとも量が大きければ，次の知らせで基準を届け直す', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect((await use($))?.[0]).toContain(CRITERIA)

  await $.classic.PostCompact({ trigger: 'manual', compact_summary: '' })
  seen.tokens = 170_000
  expect(await use($)).toBeUndefined()
  seen.tokens = 200_000
  expect((await use($))?.[0]).toContain(CRITERIA)
})

test('ツールを並べて呼んでも，知らせは1回だけ添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000

  const notes = await Promise.all([use($), use($), use($)])
  expect(notes.filter(note => note !== undefined)).toHaveLength(1)
})

test('/clear と，同じ窓での再開のあとは，知らせの跡を始めに戻す', async ($, on) => {
  const seen = world(on)
  seen.tokens = 160_000
  expect((await use($))?.[0]).toContain(CRITERIA)

  await $.classic.SessionStart({ source: 'clear' })
  expect((await use($))?.[0]).toContain(CRITERIA)

  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  seen.session = 'other'
  await $.classic.SessionStart({ source: 'resume' })
  expect((await use($))?.[0]).toContain('約16万トークン')

  // 要約のあとの続きは同じ会話なので，跡を残す．
  await $.classic.SessionStart({ source: 'compact' })
  expect(await use($)).toBeUndefined()
})

// ── 添える ───────────────────────────────────────────

test('スキルの文面の末尾に，いまの量とキャッシュの寿命を添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 123_456
  seen.ttl = '5m'

  const text = await load($)
  expect(text.startsWith(`${BODY}\n\n## いまの事実`)).toBe(true)
  expect(text).toContain('コンテキストの量：約12万トークン')
  expect(text).toContain('最後のやり取りから5分')
})

test('量が測れなければそう添え，キャッシュの寿命が分からなければその行を省く', async ($, on) => {
  const seen = world(on)
  seen.tokens = undefined
  seen.ttl = undefined

  const text = await load($)
  expect(text).toContain('コンテキストの量：測れていない')
  expect(text).not.toContain('キャッシュ')
})

test('1万トークンに満たない量は，1万トークン未満と添える', async ($, on) => {
  const seen = world(on)
  seen.tokens = 9_999
  expect(await load($)).toContain('コンテキストの量：1万トークン未満')

  seen.tokens = 10_000
  expect(await load($)).toContain('コンテキストの量：約1万トークン')
})

test('スキルを読み込んだ会話には基準を届け直さず，要約のあとは届け直す', async ($, on) => {
  const seen = world(on)
  seen.tokens = 120_000
  await load($)

  seen.tokens = 150_000
  const note = await use($)
  expect(note?.[0]).toContain('約15万トークン')
  expect(note?.[0]).toContain('先に届いた「見立て」')
  expect(seen.read).toEqual([])

  await $.classic.PostCompact({ trigger: 'auto', compact_summary: '' })
  expect((await use($))?.[0]).toContain(CRITERIA)
})

test('他のプラグインのスキルの文面には手を付けず，読み込んでも基準を届けたものとしない', async ($, on) => {
  const seen = world(on)

  const { text } = await $.skill.prompt({ skill: 'crew:divide-work', text: BODY, pluginName: 'crew' })
  expect(text).toBe(BODY)
  seen.tokens = 150_000
  expect((await use($))?.[0]).toContain(CRITERIA)
})

// ── 預かる ───────────────────────────────────────────

test('返答にある引き継ぎ文を預かり，預かったことを1回だけ告げる', async ($, on) => {
  const seen = world(on)

  await stop($, `区切りがよいので移る．\n\n次のセッション：上位のモデル，エフォートは既定のまま．\n\n${block(HANDOFF)}\n`)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
  expect(seen.toasts).toHaveLength(1)
  expect(seen.toasts[0]).toContain('引き継ぎ文を預かった')

  // 同じ文を示し直しても告げ直さず，書き直した文は前のものに替える．
  await stop($, block(HANDOFF))
  expect(seen.toasts).toHaveLength(1)
  await stop($, block('書き直した文'))
  expect(seen.store.get(KEY)).toEqual({ text: '書き直した文', from: 'old' })
  expect(seen.toasts).toHaveLength(2)
})

test('引き継ぎ文の無い返答では何も変えず，前に預かった文を残す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'まえの文', from: 'older' })

  await stop($, '直した．\n\n```ts\nconst a = 1\n```\n')
  await stop($, '```baton\n```')
  await stop($, `- 箇条書きの中\n  ${block(HANDOFF)}`)
  await $.classic.Stop({ stop_hook_active: false })
  expect(seen.store.get(KEY)).toEqual({ text: 'まえの文', from: 'older' })
  expect(seen.toasts).toEqual([])
})

test('中にコードブロックを含む引き継ぎ文は，長い柵の終わりまでを採る', async ($, on) => {
  const seen = world(on)
  const inner = '次を走らせる．\n\n```sh\nnpm test\n```\n\n通ったら続ける．'

  await stop($, `${block(inner, '````')}\n\n以上．`)
  expect(seen.store.get(KEY)).toEqual({ text: inner, from: 'old' })
})

test('他のコードブロックの中に書かれた例は採らず，空のブロックは数えない', async ($, on) => {
  const seen = world(on)

  await stop($, `形の例：\n\n${['````markdown', block('（引き継ぎ文）'), '````'].join('\n')}\n`)
  await stop($, `~~~\n${block(HANDOFF)}\n~~~`)
  await stop($, '```baton\n```\n\n```ts\nconst a = 1\n```')
  expect(seen.store.has(KEY)).toBe(false)

  // 中身のあるブロックの後ろに空のブロックがあっても，中身のあるほうを採る．
  await stop($, `${block(HANDOFF)}\n\n\`\`\`baton\n\`\`\``)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('他のコードブロックの柵が3字まで字下げされていても，その中に書かれた例を採らない', async ($, on) => {
  const seen = world(on)

  for (const indent of [' ', '  ', '   ']) {
    await stop($, `1. 形の例：\n\n${indent}\`\`\`\`markdown\n${block(HANDOFF)}\n${indent}\`\`\`\`\n`)
    expect(seen.store.has(KEY)).toBe(false)
  }

  // 字下げした柵でも，閉じた後の引き継ぎ文は採る．
  await stop($, `1. 走らせるもの：\n\n   \`\`\`sh\n   npm test\n   \`\`\`\n\n${block(HANDOFF)}`)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('引き継ぎ文の中に字下げした柵があっても，行頭の柵までを採る', async ($, on) => {
  const seen = world(on)
  const inner = '1. 次を走らせる．\n\n   ```sh\n   npm test\n   ```\n\n2. 通ったら続ける．'

  await stop($, block(inner))
  expect(seen.store.get(KEY)).toEqual({ text: inner, from: 'old' })
})

test('開く柵と違う記号の柵，短い柵，言語の指定のある柵では，引き継ぎ文を閉じない', async ($, on) => {
  const seen = world(on)
  const inner = '一行目\n~~~~\n二行目\n```\n三行目\n````sh\n四行目'

  await stop($, block(inner, '````'))
  expect(seen.store.get(KEY)).toEqual({ text: inner, from: 'old' })
})

test('言語の指定が baton だけのブロックを採り，続きのある指定は採らない', async ($, on) => {
  const seen = world(on)

  for (const info of ['batonx', 'baton title=x', 'Baton', 'md baton']) await stop($, `\`\`\`${info}\n${HANDOFF}\n\`\`\``)
  expect(seen.store.has(KEY)).toBe(false)
  await stop($, `\`\`\` baton \n${HANDOFF}\n\`\`\``)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('波線の柵の引き継ぎ文も採り，前後の空白を除く', async ($, on) => {
  const seen = world(on)

  await stop($, block(`\n  ${HANDOFF}  \n\n`, '~~~'))
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('ドライブ文字の大小が違っても，同じプロジェクトの引き継ぎ文とする', async ($, on) => {
  const seen = world(on)
  seen.root = 'C:\\Work\\Project'
  await stop($, block(HANDOFF))
  expect([...seen.store.keys()]).toEqual(['handoff:c:\\Work\\Project'])

  seen.root = 'c:\\Work\\Project'
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual([HANDOFF])
})

test('閉じる柵が開く柵より長くても，改行が CRLF でも，引き継ぎ文を採る', async ($, on) => {
  const seen = world(on)

  await stop($, `\`\`\`baton\n${HANDOFF}\n\`\`\`\`\n\n\`\`\`ts\nconst a = 1\n\`\`\``)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })

  await stop($, block('一行目\n二行目').replace(/\n/g, '\r\n'))
  expect(seen.store.get(KEY)).toEqual({ text: '一行目\n二行目', from: 'old' })
})

test('行頭にあるインラインコードを，コードブロックの始まりと取り違えない', async ($, on) => {
  const seen = world(on)

  await stop($, `\`\`\`npm test\`\`\` は通った．\n\n${block(HANDOFF)}`)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('引き継ぎ文が幾つもあれば，最後のものを採る', async ($, on) => {
  const seen = world(on)

  await stop($, `${block('前の案')}\n\n直した全文：\n\n${block(HANDOFF)}`)
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

test('エージェントの返答と，他の Stop フックが会話を続けさせる回の返答は預からない', async ($, on) => {
  const seen = world(on)

  await stop($, block(HANDOFF), { agent_id: 'a1' })
  seen.stopped = { block: '続ける' }
  await stop($, block(HANDOFF))
  seen.stopped = { additionalContext: ['試験を走らせる'] }
  await stop($, block(HANDOFF))
  expect(seen.store.has(KEY)).toBe(false)
  expect(seen.toasts).toEqual([])
})

test('他の Stop フックが続けさせても，会話を終わらせる指示が勝つ回の返答は預かる', async ($, on) => {
  const seen = world(on)
  seen.stopped = { block: '続ける', preventContinuation: true }

  await stop($, block(HANDOFF))
  expect(seen.store.get(KEY)).toEqual({ text: HANDOFF, from: 'old' })
})

// ── 入れる ───────────────────────────────────────────

test('同じプロジェクトの新しいセッションで1回だけ入力欄に入れ，最初の文で消す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'

  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ'])

  // 裏のタスクの完了通知では消さず，人の最初の文で消す．
  await $.prompt.submit({ text: '終わった', wait: false, isMeta: true, origin: { kind: 'task-notification' } })
  expect(seen.store.has(KEY)).toBe(true)
  await send($, 'ひきつぎ')
  expect(seen.store.has(KEY)).toBe(false)
})

test('スラッシュコマンドの入力と，人が打っていない文では消さず，パネルやスマホから送った文で消す', async ($, on) => {
  const seen = world(on)
  for (const kind of ['sdk', 'bridge'] as const) {
    seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
    seen.session = `new-${kind}`
    seen.draft = ''
    await $.classic.SessionStart({ source: 'startup' })

    await $.prompt.submit({ text: '/model', wait: false, command: { name: 'model', args: '' }, origin: { kind } })
    await $.prompt.submit({ text: '差し込み', wait: false, isMeta: true, origin: { kind } })
    await $.prompt.submit({ text: '伝言', wait: false, origin: { kind: 'task-notification' } })
    expect(seen.store.has(KEY)).toBe(true)
    await $.prompt.submit({ text: 'ひきつぎ', wait: false, origin: { kind } })
    expect(seen.store.has(KEY)).toBe(false)
  }
})

test('入力欄に入れたあとで別のセッションが預けた新しい文は，最初の文を送っても消さない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })

  seen.store.set(KEY, { text: '新しい文', from: 'another' })
  await send($, 'ひきつぎ')
  expect(seen.store.get(KEY)).toEqual({ text: '新しい文', from: 'another' })
})

test('手で貼って送った引き継ぎ文は，入力欄に入れていないセッションでも消し，別の文では消さない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: '一行目\n二行目', from: 'old' })
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'resume' })

  await send($, '別の依頼')
  expect(seen.store.has(KEY)).toBe(true)
  await send($, '\n一行目\r\n二行目  \n')
  expect(seen.store.has(KEY)).toBe(false)
})

test('スラッシュで始まる引き継ぎ文は，コマンドの入力として送っても消す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: '/capstone:commit-changes plugins/baton だけ', from: 'old' })
  seen.session = 'new'

  await send($, '/model', { name: 'model', args: '' })
  expect(seen.store.has(KEY)).toBe(true)
  await send($, '/capstone:commit-changes plugins/baton だけ', { name: 'capstone:commit-changes', args: 'plugins/baton だけ' })
  expect(seen.store.has(KEY)).toBe(false)
})

test('他のフックが送信を止めたら消さず，送り直したら消す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })

  seen.refused = '秘密を含む'
  await send($, 'ひきつぎ')
  expect(seen.store.has(KEY)).toBe(true)
  seen.refused = undefined
  await send($, '別の依頼')
  expect(seen.store.has(KEY)).toBe(false)
})

test('入れる試みが重なっても，人が送るまでは預かった文を消さない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  // 入力欄に入れてから答えるまでの間に，画面がつながって，もう一つの試みが走る．
  let isFirst = true
  seen.during.fill = async () => {
    if (!isFirst) return
    isFirst = false
    seen.draft = ''
    await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  }

  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ', 'ひきつぎ'])
  expect(seen.store.has(KEY)).toBe(true)
  await send($, 'ひきつぎ')
  expect(seen.store.has(KEY)).toBe(false)
})

test('下書きを送らないまま同じ窓で別のセッションを再開したら，そこで文を送っても消さない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ'])

  seen.session = 'other'
  await $.classic.SessionStart({ source: 'resume' })
  await send($, '別の依頼')
  expect(seen.store.has(KEY)).toBe(true)
})

test('預かった文は，書いたセッションから /clear で始めたセッションにも入れる', async ($, on) => {
  const seen = world(on)

  await stop($, block(HANDOFF))
  seen.session = 'cleared'
  await $.classic.SessionStart({ source: 'clear' })
  expect(seen.filled).toEqual([HANDOFF])
})

test('書いたセッション自身と，再開したセッションと，会話から分かれたセッションには入れない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })

  await $.classic.SessionStart({ source: 'startup' })
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'resume' })
  await $.classic.SessionStart({ source: 'fork' })
  expect(seen.filled).toEqual([])
})

test('預かった文が無いまま始まったセッションには，あとから預けられた文を入れない', async ($, on) => {
  const seen = world(on)
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })

  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  await seen.clock.advance(60_000)
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(seen.filled).toEqual([])
})

test('別のプロジェクトの引き継ぎ文は入れない', async ($, on) => {
  const seen = world(on)
  await stop($, block(HANDOFF))

  seen.root = '/work/another'
  seen.session = 'new'
  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual([])
  expect(seen.store.has(KEY)).toBe(true)
})

test('入力欄が用意されるまで，間を置いて試し直す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.box = 'busy'

  await $.classic.SessionStart({ source: 'clear' })
  expect(seen.filled).toEqual([])

  seen.box = 'ready'
  await seen.clock.advance(1_000)
  expect(seen.filled).toEqual(['ひきつぎ'])
})

// 実機の VS Code では，画面がつながる前は入力欄が無いとして（`no_composer`）断られる．その理由はフックからは
// 返せない（エンジンが外す）ので，ここでは試し直しが尽きるまで入らない入力欄で代える．
test('入れられないまま画面がつながったら，そのとき入れる', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.box = 'busy'

  await $.classic.SessionStart({ source: 'startup' })
  await seen.clock.advance(60_000)
  expect(seen.tries).toBe(10)

  // 試し直しは尽きているので，入力欄が用意されただけでは入らない．
  seen.box = 'ready'
  await seen.clock.advance(10_000)
  expect(seen.filled).toEqual([])
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(seen.filled).toEqual(['ひきつぎ'])

  // 入れたあとに別の画面がつながっても，二度は入れない．
  await $.session.attach({ surface: 'mobile', clientId: 'mobile:default' })
  expect(seen.filled).toEqual(['ひきつぎ'])
})

test('試し直しを待つ間に画面がつながって入れたら，試し直しをやめる', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.box = 'busy'

  await $.classic.SessionStart({ source: 'startup' })
  seen.box = 'ready'
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(seen.filled).toEqual(['ひきつぎ'])

  // 人が下書きを消したあとで別の画面がつながっても，入れ直さない．
  await seen.clock.advance(10_000)
  seen.draft = ''
  await $.session.attach({ surface: 'mobile', clientId: 'mobile:default' })
  expect(seen.filled).toEqual(['ひきつぎ'])
})

test('再開したセッションでは，画面がつながっても入れない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'

  await $.classic.SessionStart({ source: 'resume' })
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(seen.filled).toEqual([])
})

test('入れられないまま同じ窓で別のセッションを再開したら，画面がつながっても入れない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.box = 'busy'

  await $.classic.SessionStart({ source: 'startup' })
  await seen.clock.advance(10_000)
  seen.session = 'other'
  await $.classic.SessionStart({ source: 'resume' })
  seen.box = 'ready'
  await $.session.attach({ surface: 'vscode', clientId: 'vscode:default' })
  expect(seen.filled).toEqual([])
})

test('人が打ちかけた下書きは上書きせず，空になってから入れる', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.draft = '打ちかけ'

  await $.classic.SessionStart({ source: 'clear' })
  expect(seen.filled).toEqual([])

  seen.draft = ''
  await seen.clock.advance(1_000)
  expect(seen.filled).toEqual(['ひきつぎ'])
})

test('人が文を送ったら，あとで画面がつながっても入れない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.draft = '打ちかけ'

  await $.classic.SessionStart({ source: 'startup' })
  await send($, '打ちかけ')
  seen.draft = ''
  await seen.clock.advance(10_000)
  await $.session.attach({ surface: 'mobile', clientId: 'mobile:default' })
  expect(seen.filled).toEqual([])
})

test('入力欄を読む間に人が文を送ったら，入れずに次の新しいセッションへ残す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.during.read = async () => {
    await send($, '別の依頼')
  }

  await $.classic.SessionStart({ source: 'startup' })
  await seen.clock.advance(10_000)
  expect(seen.filled).toEqual([])
  expect(seen.store.has(KEY)).toBe(true)
})

test('入力欄に入れる間に人が文を送ったら，次の新しいセッションには入れない', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.during.fill = async () => {
    await send($, 'ひきつぎ')
  }

  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ'])
  expect(seen.store.has(KEY)).toBe(false)
})

test('入力欄に入れる間に人が別の文を送ったら，入った下書きを残し，次に送った文で消す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.during.fill = async () => {
    await send($, '別の依頼')
  }

  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ'])
  expect(seen.store.has(KEY)).toBe(true)
  await send($, '続き')
  expect(seen.store.has(KEY)).toBe(false)
})

test('入力欄に入れる間に同じ窓で別のセッションを再開したら，預かった文を残す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.during.fill = async () => {
    seen.session = 'other'
    await $.classic.SessionStart({ source: 'resume' })
  }

  await $.classic.SessionStart({ source: 'startup' })
  expect(seen.filled).toEqual(['ひきつぎ'])
  expect(seen.store.has(KEY)).toBe(true)
  await send($, '別の依頼')
  expect(seen.store.has(KEY)).toBe(true)
})

test('入力欄にもう引き継ぎ文があれば入ったものとし，送ったら消す', async ($, on) => {
  const seen = world(on)
  seen.store.set(KEY, { text: 'ひきつぎ', from: 'old' })
  seen.session = 'new'
  seen.draft = 'ひきつぎ' // 答えが無いまま届いていたか，画面が前の下書きを引き継いだ

  await $.classic.SessionStart({ source: 'startup' })
  await seen.clock.advance(10_000)
  expect(seen.filled).toEqual([])

  await send($, 'ひきつぎ')
  expect(seen.store.has(KEY)).toBe(false)
})
