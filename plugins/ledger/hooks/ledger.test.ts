import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, test } from 'claude-code/testing'

const LIMIT = 4000

/** 字数．mod と同じく，サロゲートペアを1字に数える． */
const size = (text: string): number => [...text].length

/**
 * 区切りを `/` にそろえ，ドライブと末尾の区切りを除く．エンジンは `$.fs` へのパスを手元の絶対パスに
 * 直して渡す（Windows では `/work` が `C:\work` になる）ので，ドライブを除いて照らす．
 */
const plain = (path: string): string =>
  path
    .replaceAll('\\', '/')
    .replace(/^[A-Za-z]:/, '')
    .replace(/(?<=.)\/$/, '')

/**
 * エンジンの代わり：`files` だけがあるファイルシステムで，`cwd` で動くセッション．
 * `dirs` は，ファイルを持たずに在るディレクトリ（`.git` など）．`refused` が真を返すパスは，
 * 何を問われても断る（エンジンがネットワーク上の場所として断るパスの代わり）．`blind` なら，一覧は
 * 項目の種類を確かめられなかった印（`other` で `isLink`）で返す（UNC のパスの下での一覧の代わり）．
 */
const world = (
  on: On,
  cwd: string,
  files: Record<string, string>,
  dirs: readonly string[] = [],
  refused: (path: string) => boolean = () => false,
  blind = false,
): void => {
  const paths = Object.keys(files).map(plain)
  const folders = new Set([
    ...dirs.map(plain),
    ...paths.flatMap(path => path.split('/').slice(1, -1).map((_, i, all) => `/${all.slice(0, i + 1).join('/')}`)),
  ])
  const text = (path: string): string | undefined =>
    Object.entries(files).find(([name]) => plain(name) === plain(path))?.[1]

  on('session.cwd', () => ({ value: cwd }))
  on('fs.exists', (_, e) => {
    if (refused(plain(e.path))) return { deny: `fs.exists failed: refused` }

    return { value: text(e.path) !== undefined || folders.has(plain(e.path)) }
  })
  on('fs.read', (_, e) => {
    if (refused(plain(e.path))) return { deny: `fs.read failed: refused` }
    const found = text(e.path)
    if (found === undefined) return { deny: `fs.read failed: ENOENT` }

    return { value: found }
  })
  on('fs.stat', (_, e) => {
    if (refused(plain(e.path))) return { deny: `fs.stat failed: refused` }
    const isDir = folders.has(plain(e.path))
    if (!isDir && text(e.path) === undefined) return { deny: `fs.stat failed: ENOENT` }

    return { value: { kind: isDir ? ('dir' as const) : ('file' as const), size: 0, mtimeMs: 0, isLink: false, version: 1 } }
  })
  on('fs.list', (_, e) => {
    const at = plain(e.path)
    if (refused(at)) return { deny: `fs.list failed: refused` }
    if (!folders.has(at)) return { deny: `fs.list failed: ENOENT` }
    const below = [...paths, ...folders].filter(path => path.startsWith(`${at}/`) && !path.slice(at.length + 1).includes('/'))

    return {
      value: below.map(path => ({
        name: path.slice(at.length + 1),
        kind: blind ? ('other' as const) : folders.has(path) ? ('dir' as const) : ('file' as const),
        size: 0,
        mtimeMs: 0,
        isLink: blind,
      })),
    }
  })
  on('prompt.context', (_, e) => ({ blocks: e.blocks }))
}

/** 会話の始まりの文脈を作らせ，ledger の塊を返す（無ければ undefined）． */
const brief = async ($: Engine): Promise<string | undefined> =>
  (await $.prompt.context({ blocks: [{ name: 'currentDate', text: '今日' }] })).blocks.find(one => one.name === 'ledger')
    ?.text

const GENERAL = '## 応答の言語\n\nAPI の応答は日本語で返す．\n\n出所：ユーザーの発言（YYYY-MM-DD）\n'
const API = '## 呼び出しの上限\n\n外部 API は1分に60回で止まる．\n\n出所：`api/client.py` を確かめた（YYYY-MM-DD）\n'

test('.ledger/ が無ければ，塊を足さず，ほかの塊をそのまま通す', async ($, on) => {
  world(on, '/work/app', { '/work/app/main.py': '' }, ['/work/app/.git'])

  const blocks = (await $.prompt.context({ blocks: [{ name: 'currentDate', text: '今日' }] })).blocks
  expect(blocks).toEqual([{ name: 'currentDate', text: '今日' }])
})

test('general.md は全文を，主題のファイルは題と字数を渡す', async ($, on) => {
  world(
    on,
    '/work/app',
    { '/work/app/.ledger/general.md': GENERAL, '/work/app/.ledger/api.md': API },
    ['/work/app/.git'],
  )

  const text = await brief($)
  expect(text).toContain('どの仕事にも効く項（general.md）：\n## 応答の言語\n\nAPI の応答は日本語で返す．')
  expect(text).toContain(`- api.md（${size(API)}字）：呼び出しの上限`)
  expect(text).not.toContain('1分に60回')
  expect(text).toContain('/ledger:update-ledger')
})

test('general.md を先に，主題のファイルを名前の順に並べ，名前の似たファイルは主題として扱う', async ($, on) => {
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/evaluation.md': '## 比べる指標\n\n手法は精度でなく再現率で比べる．\n\n出所：ユーザーの発言（YYYY-MM-DD）\n',
      '/work/app/.ledger/my-general.md': '## 似た名前\n\n主題のファイル．\n',
      '/work/app/.ledger/general.md': GENERAL,
      '/work/app/.ledger/api.md': API,
    },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  const order = ['API の応答は日本語で返す．', '- api.md（', '- evaluation.md（', '- my-general.md（'].map(one => text.indexOf(one))
  expect(order.every(at => at >= 0)).toBe(true)
  expect([...order].sort((a, b) => a - b)).toEqual(order)
  expect(text).not.toContain('主題のファイル．')
  expect(text).not.toContain('再現率で比べる')
})

test('local/ 以外の下のフォルダと，.md でないファイルは渡さない', async ($, on) => {
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/general.md': GENERAL,
      '/work/app/.ledger/archive/old.md': '## 古い項\n\n片づけた項．\n',
      '/work/app/.ledger/.gitignore': 'local/\n',
    },
    ['/work/app/.git'],
  )

  const text = await brief($)
  expect(text).toContain('API の応答は日本語で返す．')
  expect(text).not.toContain('old.md')
  expect(text).not.toContain('古い項')
  expect(text).not.toContain('.gitignore')
})

test('作業ディレクトリから git の根まで上へたどり，根より上の記録は使わない', async ($, on) => {
  world(on, '/work/app/src/lib', { '/work/app/.ledger/general.md': GENERAL, '/work/.ledger/general.md': '## 上の階\n\n別の記録．\n' }, [
    '/work/app/.git',
  ])

  const text = await brief($)
  expect(text).toContain('/work/app/.ledger')
  expect(text).toContain('API の応答は日本語で返す．')
  expect(text).not.toContain('別の記録')
})

test('git の外では，上の階の記録を使わない', async ($, on) => {
  world(on, '/home/notes/sub', { '/home/notes/.ledger/general.md': GENERAL })

  expect(await brief($)).toBeUndefined()
})

test('git の外でも，作業ディレクトリの記録は使う', async ($, on) => {
  world(on, '/home/notes', { '/home/notes/.ledger/general.md': GENERAL })

  expect(await brief($)).toContain('API の応答は日本語で返す．')
})

test('Windows のパスでも上へたどる', async ($, on) => {
  world(on, 'C:\\work\\app\\src', { 'C:\\work\\app\\.ledger\\general.md': GENERAL }, ['C:\\work\\app\\.git'])

  const text = await brief($)
  expect(text).toContain('C:\\work\\app\\.ledger')
  expect(text).toContain('API の応答は日本語で返す．')
})

test('ネットワーク上の場所として断られて在処を調べられなければ，無いと見なさず，調べられなかったことを渡す', async ($, on) => {
  world(on, '\\\\server\\share\\app', { '\\\\server\\share\\app\\.ledger\\general.md': GENERAL }, [], () => true)

  const text = (await brief($)) ?? ''
  expect(text).toContain('調べられなかった')
  expect(text).toContain('server')
  expect(text).toContain('ユーザーに一度伝える')
  expect(text).not.toContain('API の応答は日本語で返す．')
  expect(text).not.toContain('/ledger:update-ledger')
})

test('一覧が項目の種類を確かめられなくても，辿った先がファイルなら記録を渡す', async ($, on) => {
  world(
    on,
    '\\\\localhost\\c$\\work\\app',
    { '\\\\localhost\\c$\\work\\app\\.ledger\\local\\general.md': GENERAL },
    ['\\\\localhost\\c$\\work\\app\\.git'],
    () => false,
    true,
  )

  const text = (await brief($)) ?? ''
  expect(text).toContain('私用の記録')
  expect(text).toContain('API の応答は日本語で返す．')
})

test('在処が分かっても記録を読む途中で断られたら，無いと見なさず，調べられなかったことを渡す', async ($, on) => {
  world(
    on,
    '/work/app',
    { '/work/app/.ledger/general.md': GENERAL },
    ['/work/app/.ledger/local'],
    path => path === '/work/app/.ledger/local',
  )

  const text = (await brief($)) ?? ''
  expect(text).toContain('local を調べられなかった')
  expect(text).not.toContain('API の応答は日本語で返す．')
})

test('作業ディレクトリの記録が在れば，上の階を調べられなくても使う', async ($, on) => {
  world(on, '/work/app', { '/work/app/.ledger/general.md': GENERAL }, [], path => !path.startsWith('/work/app/.ledger'))

  expect(await brief($)).toContain('API の応答は日本語で返す．')
})

test('上の階の在処を調べられなければ，その先の記録を使わず，調べられなかったことを渡す', async ($, on) => {
  world(
    on,
    '/work/app/src',
    { '/work/app/.ledger/general.md': GENERAL, '/work/.ledger/general.md': '## 上の階\n\n別の記録．\n' },
    ['/work/app/.git'],
    path => path === '/work/app/.ledger',
  )

  const text = (await brief($)) ?? ''
  expect(text).toContain('.ledger を調べられなかった')
  expect(text).not.toContain('API の応答は日本語で返す．')
  expect(text).not.toContain('別の記録')
})

test('local/ の記録は，私用と分かる印を付けて同じ形で渡す', async ($, on) => {
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/general.md': GENERAL,
      '/work/app/.ledger/local/general.md': '## 手の空かない週\n\n今月の第3週は，ユーザーが私用で手が空かない．\n\n出所：ユーザーの発言（YYYY-MM-DD）\n',
      '/work/app/.ledger/local/draft.md': '## 草稿の公開\n\n第2章の草稿は，審査が済むまで外に出さない．\n\n出所：ユーザーの発言（YYYY-MM-DD）\n',
    },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  const mark = text.indexOf('私用の記録')
  expect(mark).toBeGreaterThan(text.indexOf('API の応答は日本語で返す．'))
  expect(text.indexOf('今月の第3週は，ユーザーが私用で手が空かない．')).toBeGreaterThan(mark)
  expect(text).toContain('どの仕事にも効く項（local/general.md）：')
  expect(text).toContain('- local/draft.md（')
  expect(text).toContain('：草稿の公開')
  expect(text).not.toContain('審査が済むまで')
})

test('空のファイルしか無ければ，塊を足さない', async ($, on) => {
  world(on, '/work/app', { '/work/app/.ledger/general.md': '\n', '/work/app/.ledger/.gitignore': 'local/\n' }, ['/work/app/.git'])

  expect(await brief($)).toBeUndefined()
})

test('題の無いファイルは，名前と字数だけを並べる', async ($, on) => {
  const NOTE = 'まだ題の無いメモ．\n'
  world(on, '/work/app', { '/work/app/.ledger/general.md': GENERAL, '/work/app/.ledger/notes.md': NOTE }, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  expect(text).toMatch(new RegExp(`^- notes\\.md（${size(NOTE)}字）$`, 'm'))
  expect(text).not.toContain('まだ題の無いメモ')
})

/** 題が `count` 件ある記録．題は `word` を繰り返した長さで，文面は短い． */
const topic = (word: string, count: number): string =>
  Array.from({ length: count }, (_, i) => `## ${word.repeat(10)}${i}\n\n${word}の文面．\n`).join('\n')

test('題の一覧で上限を超えるなら，最も長いファイルの題だけを省き，general.md の全文とほかの題を残し，整理は勧めない', async ($, on) => {
  const long = topic('長い題', 80)
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/general.md': GENERAL,
      '/work/app/.ledger/api.md': API,
      '/work/app/.ledger/zeta.md': topic('短い題', 5),
      '/work/app/.ledger/local/general.md': '## 私用の項\n\n私用の文面．\n',
      '/work/app/.ledger/local/draft.md': long,
    },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toContain('API の応答は日本語で返す．')
  expect(text).toContain('私用の文面．')
  expect(text).toMatch(new RegExp(`^- local/draft\\.md（${size(long)}字・80件）$`, 'm'))
  expect(text).not.toContain('長い題')
  expect(text).toContain(`- api.md（${size(API)}字）：呼び出しの上限`)
  expect(text).toContain('：短い題')
  expect(text).toContain('上限（4,000字）に収めるため')
  expect(text).toContain('名前から見当をつけて')
  expect(text).not.toContain('/ledger:tidy-ledger')
})

test('一つ省いても超えるなら，次に長いファイルの題も省く', async ($, on) => {
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/general.md': GENERAL,
      '/work/app/.ledger/a.md': topic('次に長い題', 50),
      '/work/app/.ledger/b.md': topic('最も長い題', 60),
      '/work/app/.ledger/c.md': topic('短い題', 3),
    },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toContain('API の応答は日本語で返す．')
  expect(text).toMatch(/^- a\.md（\d+字・50件）$/m)
  expect(text).toMatch(/^- b\.md（\d+字・60件）$/m)
  expect(text).toContain('：短い題')
  expect(text).not.toContain('/ledger:tidy-ledger')
})

test('主題の題を全部省いても超えるなら，general.md を題だけにして全体の字数を告げ，開かせ，整理を勧め，空いた分に主題の題を戻す', async ($, on) => {
  // general.md 単体は上限に収まり，決まりの要約と合わせると超える大きさにする．
  const many = Array.from({ length: 40 }, (_, i) => `## 項${i}\n\n${'長い文面．'.repeat(9)}\n\n出所：ユーザーの発言（YYYY-MM-DD）\n`).join('\n')
  world(
    on,
    '/work/app',
    {
      '/work/app/.ledger/general.md': many,
      '/work/app/.ledger/api.md': API,
      '/work/app/.ledger/long.md': topic('長い題', 80),
      '/work/app/.ledger/local/general.md': '## 私用の項\n\n私用の文面．\n',
    },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  expect(size(many)).toBeLessThan(LIMIT)
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toContain('/ledger:tidy-ledger')
  expect(text).not.toContain('長い文面')
  expect(text).not.toContain('私用の文面')
  expect(text).toContain('- general.md（')
  expect(text).toContain('：項0／項1')
  expect(text).toContain(`- api.md（${size(API)}字）：呼び出しの上限`)
  expect(text).toMatch(/^- long\.md（\d+字・80件）$/m)
  expect(text).toContain('general.md・local/general.md の全文は渡さない')
  expect(text).toContain('名前から見当をつけて')
  expect(text).toContain('どの仕事の前にも general.md・local/general.md を開く')
  expect(text).toContain('上限（4,000字）')
  const total = Number(/全体で ([\d,]+)字になり/.exec(text)?.[1]?.replaceAll(',', ''))
  expect(total).toBeGreaterThan(LIMIT)
  expect(total).toBeGreaterThan(size(many))
})

test('general.md の題も載せきれないなら，全ファイルを名前・字数・件数だけにし，general.md を開かせ，整理を勧める', async ($, on) => {
  world(
    on,
    '/work/app',
    { '/work/app/.ledger/general.md': topic('長い題', 80), '/work/app/.ledger/api.md': API },
    ['/work/app/.git'],
  )

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).not.toContain('長い題')
  expect(text).toMatch(/^- general\.md（\d+字・80件）$/m)
  expect(text).toMatch(/^- api\.md（\d+字・1件）$/m)
  expect(text).toContain('general.md の全文は渡さない')
  expect(text).toContain('どの仕事の前にも general.md を開く')
  expect(text).toContain('名前から見当をつけて')
  expect(text).toContain('/ledger:tidy-ledger')
})

test('local/general.md だけが在って収まらず，主題の題が全て戻るなら，題を省いたファイルの開き方は告げない', async ($, on) => {
  const many = Array.from({ length: 40 }, (_, i) => `## 項${i}\n\n${'長い文面．'.repeat(12)}\n`).join('\n')
  world(on, '/work/app', { '/work/app/.ledger/api.md': API, '/work/app/.ledger/local/general.md': many }, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toContain('そこで，local/general.md の全文は渡さない．どの仕事の前にも local/general.md を開く．')
  expect(text).toContain(`- api.md（${size(API)}字）：呼び出しの上限`)
  expect(text).not.toContain('長い文面')
  expect(text).not.toContain('名前から見当をつけて')
})

test('主題が無く，題の無い general.md だけで超えるなら，名前と字数だけを渡し，無い主題と題には触れない', async ($, on) => {
  const plainText = '題の無い文面．'.repeat(500)
  world(on, '/work/app', { '/work/app/.ledger/general.md': plainText }, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toMatch(new RegExp(`^- general\\.md（${size(plainText)}字）$`, 'm'))
  expect(text).toContain('general.md の全文は渡さない')
  expect(text).not.toContain('主題のファイル')
  expect(text).not.toContain('題だけ')
})

test('general.md が無ければ，題を全部省いて収まるかぎり，整理を勧めない', async ($, on) => {
  world(on, '/work/app', { '/work/app/.ledger/a.md': topic('長い題', 80), '/work/app/.ledger/b.md': topic('長い題', 80) }, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toMatch(/^- a\.md（\d+字・80件）$/m)
  expect(text).toMatch(/^- b\.md（\d+字・80件）$/m)
  expect(text).toContain('ファイルの一覧（')
  expect(text).not.toContain('/ledger:tidy-ledger')
})

test('ファイルが多すぎて題を全部省いても超えるなら，載せきれない分は数だけを書いて整理を勧め，無い general.md には触れない', async ($, on) => {
  const files = Object.fromEntries(
    Array.from({ length: 300 }, (_, i) => [`/work/app/.ledger/topic-${String(i).padStart(3, '0')}.md`, topic('長い題', 1)]),
  )
  world(on, '/work/app', files, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).not.toContain('長い題')
  expect(text).toContain('- topic-000.md（')
  expect(text).toMatch(/^- ほか\d+ファイル（名前は，フォルダを一覧して確かめる）$/m)
  expect(text).toContain('/ledger:tidy-ledger')
  expect(text).toContain('載せきれないファイルは数だけを書く')
  expect(text).toContain('ファイルの一覧（')
  expect(text).not.toContain('全文は渡さない')
  expect(text).not.toContain('題の一覧（')
  expect(text).not.toContain('全文で載せると')
  expect(text).not.toContain('どの仕事の前にも')
  expect(text).toMatch(/全体で [\d,]+字になり/)
})

test('載せきれない分が local/ に及ぶなら，local/ の一覧の終わりに数を書く', async ($, on) => {
  const files = Object.fromEntries(
    Array.from({ length: 300 }, (_, i) => [`/work/app/.ledger/local/topic-${String(i).padStart(3, '0')}.md`, topic('長い題', 1)]),
  )
  world(on, '/work/app', { '/work/app/.ledger/api.md': API, ...files }, ['/work/app/.git'])

  const text = (await brief($)) ?? ''
  const listed = text.match(/^- local\/topic-\d+\.md（/gm)?.length ?? 0
  expect(size(text)).toBeLessThanOrEqual(LIMIT)
  expect(text).toMatch(/^- api\.md（\d+字・1件）$/m)
  expect(listed).toBeGreaterThan(0)
  expect(text).toMatch(new RegExp(`^- local/topic-.*\\n- ほか${300 - listed}ファイル（`, 'm'))
})
