import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

const SOLO = 20
const MANY = 8

/** エンジンの代わり：ツールの出来事には何も足さず，送られた文をそのまま通す． */
const world = (on: On): void => {
  on('classic.PostToolUse', () => ({}))
  on('classic.PostToolUseFailure', () => ({}))
  on('classic.PermissionDenied', () => ({}))
  on('prompt.submit', (_, e) => ({ text: e.text }))
}

/** ツールを1回走らせ終え，結果に添えられた知らせを返す．`agentId` を渡すと，そのエージェントの呼び出しになる． */
const use = async (
  $: Engine,
  tool: string,
  input: Record<string, unknown>,
  agentId?: string,
): Promise<readonly string[] | undefined> =>
  (await $.classic.PostToolUse({ tool_name: tool, tool_input: input, tool_response: {}, tool_use_id: 't', agent_id: agentId }))
    .additionalContext

/** 読みのツールを1回使い，結果に添えられた知らせを返す．`agentId` を渡すと，そのエージェントの呼び出しになる． */
const read = ($: Engine, agentId?: string): Promise<readonly string[] | undefined> =>
  use($, 'Read', { file_path: '/a' }, agentId)

/** 数えるツールの種類の数（下の look が1回ずつ使う）． */
const KINDS = 10

/** 主の文脈が読み・調べ・書きとコマンドの十のツールを1回ずつ使い，結果に添えられた知らせを集めて返す． */
const look = async ($: Engine): Promise<(readonly string[])[]> => {
  const ran = [
    await use($, 'Read', { file_path: '/a' }),
    await use($, 'Grep', { pattern: 'x' }),
    await use($, 'Glob', { pattern: '*.md' }),
    await use($, 'WebFetch', { url: 'https://example.com', prompt: '要点' }),
    await use($, 'WebSearch', { query: 'x' }),
    await use($, 'Edit', { file_path: '/a', old_string: 'x', new_string: 'y' }),
    await use($, 'Write', { file_path: '/b', content: 'x' }),
    await use($, 'NotebookEdit', { notebook_path: '/c.ipynb', new_source: 'x' }),
    await use($, 'Bash', { command: 'cat a.py' }),
    await use($, 'PowerShell', { command: 'Get-Content a.py' }),
  ]

  return ran.flatMap(one => (one === undefined ? [] : [one]))
}

/** 主の文脈がエージェントを1体起こし，結果に添えられた知らせを返す． */
const spawn = ($: Engine): Promise<readonly string[] | undefined> =>
  use($, 'Agent', { description: 'リンクの確認', prompt: '…', subagent_type: 'general-purpose' })

/** 人が新しい依頼を送る． */
const ask = ($: Engine): Promise<unknown> =>
  $.prompt.submit({ text: '次の依頼', wait: false, origin: { kind: 'composer' } })

test('独りで続けると，決めた回数で1回だけ知らせ，スキルを読み込んで残りを割るよう求める', async ($, on) => {
  world(on)

  for (let i = 1; i < SOLO; i++) expect(await read($)).toBeUndefined()

  const note = await read($)
  expect(note).toHaveLength(1)
  expect(note?.[0]).toContain(`を${SOLO}回`)
  expect(note?.[0]).toContain('/crew:divide-work を読み込み')
  expect(note?.[0]).toContain('「割る」を当てる')

  for (let i = 0; i < SOLO; i++) expect(await read($)).toBeUndefined()
})

test('読み・調べ・書きとコマンドのツールは，どれも同じ一つの数に数える', async ($, on) => {
  world(on)

  const rounds = Math.floor((SOLO - 1) / KINDS)
  for (let i = 0; i < rounds; i++) expect(await look($)).toEqual([])
  for (let i = rounds * KINDS + 1; i < SOLO; i++) expect(await read($)).toBeUndefined()
  expect(await read($)).toHaveLength(1)
})

test('書くだけの仕事でも，決めた回数で知らせる', async ($, on) => {
  world(on)

  const edit = (): Promise<readonly string[] | undefined> =>
    use($, 'Edit', { file_path: '/a', old_string: 'x', new_string: 'y' })

  for (let i = 1; i < SOLO; i++) expect(await edit()).toBeUndefined()
  expect(await edit()).toHaveLength(1)
})

test('数える対象の外のツールは数えない', async ($, on) => {
  world(on)

  for (let i = 0; i < SOLO * 2; i++) expect(await use($, 'TodoWrite', { todos: [] })).toBeUndefined()

  for (let i = 1; i < SOLO; i++) expect(await read($)).toBeUndefined()
  expect(await read($)).toHaveLength(1)
})

test('エージェントに任せていれば，独りの知らせは出さない', async ($, on) => {
  world(on)

  expect(await spawn($)).toBeUndefined()
  for (let i = 0; i < SOLO * 2; i++) expect(await read($)).toBeUndefined()
})

test('エージェント自身の呼び出しは数えない', async ($, on) => {
  world(on)

  for (let i = 0; i < SOLO * 2; i++) expect(await read($, 'a1')).toBeUndefined()
  for (let i = 1; i < SOLO; i++) expect(await read($)).toBeUndefined()
  expect(await read($)).toHaveLength(1)
})

test('失敗した呼び出しは数え，断られた呼び出しは数えない', async ($, on) => {
  world(on)

  const refuse = (): Promise<unknown> =>
    $.classic.PermissionDenied({ tool_name: 'Read', tool_input: { file_path: '/a' }, tool_use_id: 't', reason: '許可されていない' })
  const fail = async (): Promise<readonly string[] | undefined> =>
    (await $.classic.PostToolUseFailure({ tool_name: 'Bash', tool_input: { command: 'false' }, tool_use_id: 't', error: 'exit 1' }))
      .additionalContext

  for (let i = 0; i < SOLO * 2; i++) await refuse()
  for (let i = 1; i < SOLO; i++) expect(await fail()).toBeUndefined()
  expect(await fail()).toHaveLength(1)
})

test('ツールの呼び出しそのものには掛からない', async ($, on) => {
  world(on)
  on('tool.call', () => ({ result: {} }))

  for (let i = 0; i < SOLO * 2; i++) {
    expect((await $.tool.call({ tool: 'Read', file_path: '/a' })).context).toBeUndefined()
  }
  for (let i = 1; i < SOLO; i++) expect(await read($)).toBeUndefined()
  expect(await read($)).toHaveLength(1)
})

test('人が新しい依頼を送ると数え直し，知らせや伝言では数え直さない', async ($, on) => {
  world(on)

  for (let i = 1; i < SOLO; i++) await read($)
  await ask($)
  for (let i = 1; i < SOLO; i++) expect(await read($)).toBeUndefined()

  await $.prompt.submit({ text: '終わった', wait: false, isMeta: true, origin: { kind: 'task-notification' } })
  await $.prompt.submit({ text: '別のセッションからの伝言', wait: false, origin: { kind: 'peer' } })
  expect(await read($)).toHaveLength(1)

  // 知らせは依頼ごとに1回なので，次の依頼ではまた届く．
  await ask($)
  for (let i = 1; i < SOLO; i++) await read($)
  expect(await read($)).toHaveLength(1)
})

test('エージェントを多く起こすと，決めた数で1回だけ注意を促し，ユーザーへの問いは求めない', async ($, on) => {
  world(on)

  for (let i = 1; i < MANY; i++) expect(await spawn($)).toBeUndefined()

  const note = await spawn($)
  expect(note).toHaveLength(1)
  expect(note?.[0]).toContain(`${MANY}体`)
  expect(note?.[0]).toContain('ユーザーには問わず')

  for (let i = 0; i < MANY; i++) expect(await spawn($)).toBeUndefined()
})

test('下の層が添えた知らせを残し，その後ろに足す', async ($, on) => {
  on('classic.PostToolUse', () => ({ additionalContext: ['下の層の知らせ'] }))

  for (let i = 1; i < SOLO; i++) expect(await read($)).toEqual(['下の層の知らせ'])

  const note = await read($)
  expect(note).toHaveLength(2)
  expect(note?.[0]).toBe('下の層の知らせ')
})
