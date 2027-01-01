// プロジェクトの `.ledger/` にある記録のうち，会話の始まりに要る分だけをモデルへ渡す．
//
// 渡す文は，会話の最初のユーザー発言に付く文脈の塊として，CLAUDE.md と同じ場所に置かれる．
// エンジンはこの塊を会話ごとに1回作り，コンテキストの圧縮と /clear のあとに作り直すので，
// そのときの記録が渡る．会話の途中で書いた項は，書いた会話がすでに持っているので渡し直さない．
// 渡すのは，どの仕事にも効く項（general.md）の全文と，主題ごとのファイルの題と字数と，
// 書き込みの決まりの要約．決まりの全文は LEDGER.md が持ち，要約はそれと食い違わせない．
// 上限を超えたら，LEDGER.md の「上限」の順で，題・general.md の全文・ファイルの名前を省く．
// `.ledger/` が無ければ何も足さない．在処を探すか記録を読む途中で，エンジンに断られて調べられないパスがあれば，
// 無いとは見なさず，調べられなかったことを渡す．書き込みは，承認を経てスキルがする．

import type { EngineInterface, FsEntry, Register } from 'claude-code'

/** 記録の置き場． */
const LEDGER = '.ledger'
/** 私用の記録の置き場（`.ledger/` の中）． */
const LOCAL = 'local'
/** 塊の名前．エンジンの知らない名前なので，会話に1部だけ載る． */
const BLOCK = 'ledger'
/** 渡す量の上限（字）．会話のたびに読む量を小さく保つ． */
const LIMIT = 4000
/** どの仕事にも効く項のファイル．全文を渡し，一覧の先頭に置く． */
const GENERAL = 'general.md'

/** 記録のファイル一つ．`name` は `.ledger/` からの相対パスで，`/` で区切る．`chars` は字数，`titles` は項の題． */
type Doc = { name: string; text: string; chars: number; titles: readonly string[] }

/** どの仕事にも効く項のファイルか（`local/` のものも）． */
const isGeneral = (doc: Doc): boolean => doc.name === GENERAL || doc.name === `${LOCAL}/${GENERAL}`

/**
 * 渡す分の削り方．`whole` は general.md を全文で載せるか（偽なら一覧に並べる），`bare` は一覧で題を省くファイル，
 * `shown` は一覧に載せるファイルの数で，残りは数だけを書く．
 */
type Cut = { whole: boolean; bare: ReadonlySet<Doc>; shown: number }

/** 書き込みの決まりの要約．LEDGER.md の「受け持つもの」「置き分け」「項の書式」「書く条件」「案の示し方」「承認」と食い違わせない． */
const note = (guide: string): string =>
  [
    `書き込みの決まり（全文は ${guide}．書くときは /ledger:update-ledger に従う）：`,
    '- .ledger/ はプロジェクトの中身（目的・仕様・設計の決定・仮説・評価の基準・外の制約・分かったこと・未決の問い）を持つ．作業の仕方（コマンド・書き方の約束・道具・作業フォルダの扱い・してはいけない操作）は CLAUDE.md の領分で，.ledger/ に書かず，番号を振った案とは別に，置き先と文面をユーザーに示す．',
    '- このプロジェクトの中身は，自動メモリへ書かず，.ledger/ に書く案にする．',
    '- どの仕事にも効く項は general.md へ，特定の仕事にだけ効く項は <主題>.md へ書く．<主題>.md は，その仕事に触れる前に開く．',
    '- 書くのは，ユーザーが述べたか実物で確かめたことで，後の仕事を縛り，コード・差分・CLAUDE.md・自動メモリから読めないことだけ．一度きりの指示・作業の進み具合・ユーザー自身の好み・推し量ったこと・弱い項は書かない．',
    '- 記録に値することがあった返答では，末尾に番号を振った書き込みの案を添える．作業の途中では示さない．エージェントとして起こされた側は示さず，記録に値することを報告に書く．',
    '- 項は「## <題>」・1〜3文の文面・「出所：<出所>（YYYY-MM-DD）」の形で書く．出所は「ユーザーの発言」「`<パス>` を確かめた」「`<コマンド>` の出力を確かめた」「`<パス>` から移した」のどれかで，日付はユーザーが案を承認した日（案には示す日の日付で載せる）．英語の項では，出所の行を「Source: <出所> (YYYY-MM-DD)」とし，出所を「the user\'s statement」「checked `<パス>`」「the output of `<コマンド>`」「moved from `<パス>`」で書く．',
    '- 案ごとに，操作（足す・改める・消す・移す）・書き先・文面・出所・理由（一行）を並べる．改める・消す・移す案には，前の文面も並べる．文面（題の行から出所の行まで）と前の文面はコードブロックへ入れる．示す前に，同じ事柄を持つ項を .ledger/・CLAUDE.md・自動メモリから検索し，既にあれば示さず，.ledger/ の項と食い違えば改める案にする．ユーザーが取り消したことは，消す案にする．',
    '- 承認は，平文の案へのチャットの返信で受け，選択式の問いでは受けない．',
    '- 書くのは，ユーザーが番号か「全部」で認めた案だけで，示した文面のまま書く——承認が別の日に届いたときだけ，出所の日付を承認の日に置き換え，案は示し直さない．答えの無い案と断られた案は，この会話で自分から再び示さない．',
    '- 個人の事情は追跡される側へ書かず，このプロジェクトの後の仕事を縛るときだけ local/ へ書く．事情から決まった決定は，事情にも理由にも触れない文面で追跡される側へ書く．ユーザーが私用と言った事柄は，決定でも local/ へ書く．パスワード・鍵・トークンの値は，どこにも書かず，在処だけを書く．',
  ].join('\n')

/** 上限を文に書く形． */
const LIMIT_TEXT = `渡す量の上限（${LIMIT.toLocaleString('en-US')}字）`

/** 題を省いた主題のファイルの開き方を告げる文． */
const OPEN_BY_NAME = '題を省いて件数だけを書いた主題のファイルは，名前から見当をつけて，要る仕事の前に開く．'

/** general.md を全文で載せたまま，主題の題を省いた文に添える文．どの記録にも名前から辿り着けるので，整理は勧めない． */
const TRIM_NOTICE = `${LIMIT_TEXT}に収めるため，題の一覧が長いファイルから題を省いた．${OPEN_BY_NAME}`

/**
 * 主題の題を全部省いても上限を超えるときに添える文．`total` はそのときの渡す分の全体の量で，
 * 超えたのが一つのファイルでなく全体だと告げる．在る general.md（`local/` のものも）は全文を渡せないので，
 * どの仕事の前にも開かせる．general.md が無ければ general.md に，題を持つ主題のファイルが無ければ主題の題に，触れない．
 */
const overNotice = (cut: Cut, total: number, docs: readonly Doc[]): string => {
  const generals = docs.filter(isGeneral).map(doc => doc.name).join('・')
  const topics = docs.filter(doc => !isGeneral(doc) && doc.titles.length > 0)

  return [
    '会話の始まりに渡す分は，',
    generals === '' ? '' : `${generals} を全文で載せると，`,
    topics.length > 0 ? '主題のファイルの題を全部省いても，' : '',
    `全体で ${total.toLocaleString('en-US')}字になり，${LIMIT_TEXT}を超える．`,
    generals === ''
      ? 'そこで，載せきれないファイルは数だけを書く．'
      : `そこで，${generals} の全文は渡さない．どの仕事の前にも ${generals} を開く．`,
    topics.some(doc => cut.bare.has(doc)) ? OPEN_BY_NAME : '',
    '/ledger:tidy-ledger での整理を，ユーザーに一度だけ勧める．',
  ].join('')
}

/** 字数．サロゲートペアを1字に数える． */
const size = (text: string): number => [...text].length

/** パスの区切り．与えられたパスの書き方に合わせる． */
const separator = (path: string): string => (path.includes('\\') ? '\\' : '/')

/** `dir` の下の `name` のパス．`dir` が区切りで終わるとき（`C:\` など）は区切りを重ねない． */
const join = (dir: string, name: string, sep: string): string =>
  dir.endsWith(sep) ? `${dir}${name}` : `${dir}${sep}${name}`

/** `dir` とその上のディレクトリを，近い順に並べる（`C:\a\b` なら `C:\a\b`・`C:\a`・`C:\`）． */
const lineage = (dir: string, sep: string): string[] => {
  const lead = /^[\\/]+/.exec(dir)?.[0] ?? ''
  const parts = dir.split(/[\\/]/).filter(part => part !== '')
  const dirs = parts
    .map((_, i) => lead + parts.slice(0, parts.length - i).join(sep))
    .map(one => (/^[A-Za-z]:$/.test(one) ? `${one}${sep}` : one))

  return lead === '/' ? [...dirs, '/'] : dirs
}

/** 調べられなかった（断られた）パスを持つ例外．無いこととは分けて扱う． */
class Unread extends Error {
  readonly path: string

  constructor(path: string) {
    super(`unread: ${path}`)
    this.path = path
  }
}

/** 在るか．断られたときは，無いと見なさず `Unread` で拒む． */
const has = ($: EngineInterface, path: string): Promise<boolean> =>
  $.fs.exists(path).catch(() => Promise.reject(new Unread(path)))

/**
 * 使う `.ledger/` の在処を返す．作業ディレクトリから git の根まで上へたどり，最初に見つかったもの．
 * git の外では作業ディレクトリのものだけを使う——上の階にある別のプロジェクトの記録を取り違えない．
 * 作業ディレクトリに在れば，上の階がどうであっても答えはそれなので，上をたどらない．
 * 答えを決めるまでに調べられないパスがあれば，`Unread` で拒む．
 */
const locate = async ($: EngineInterface, cwd: string): Promise<string | undefined> => {
  const sep = separator(cwd)
  const [here = cwd, ...above] = lineage(cwd, sep)
  if (await has($, join(here, LEDGER, sep))) return join(here, LEDGER, sep)
  if (await has($, join(here, '.git', sep))) return undefined

  let found: string | undefined
  for (const dir of above) {
    if (found === undefined && (await has($, join(dir, LEDGER, sep)))) found = join(dir, LEDGER, sep)
    if (await has($, join(dir, '.git', sep))) return found
  }

  return undefined
}

/** 調べられないパスがあったときに渡す文．記録が無いとは見なさせず，ユーザーに一度伝えさせる． */
const unreadNotice = (path: string): string =>
  `このプロジェクトで承認された決定と事実の記録（.ledger/）を探したが，${path} を調べられなかった` +
  '（Claude Code に断られた）．記録が在るか無いかは分からないので，' +
  '無いものとして進めず，記録に関わる仕事の前に，そのことをユーザーに一度伝える．'

/** 断りを振り分ける：無いパスの断り（` failed: ENOENT` で終わる）なら `missing` で答え，ほかは `Unread` で拒む． */
const ifMissing =
  <T>(path: string, missing: T) =>
  (no: unknown): Promise<T> =>
    / failed: ENOENT$/.test(no instanceof Error ? no.message : String(no))
      ? Promise.resolve(missing)
      : Promise.reject(new Unread(path))

/**
 * 一覧の項目一つの種類．リンクの印を持つものは，辿った先の種類で決める——
 * 一覧が種類を確かめられなかった項目も，この印（`other` で `isLink`）で返る（UNC のパスの下など）．
 */
const kindOf = async ($: EngineInterface, path: string, one: FsEntry): Promise<FsEntry['kind'] | undefined> =>
  one.isLink ? (await $.fs.stat(path).catch(ifMissing(path, undefined)))?.kind : one.kind

/** 記録のファイル一つを作る．題は `## ` で始まる行． */
const record = (name: string, text: string): Doc => ({
  name,
  text,
  chars: size(text),
  titles: text
    .split(/\r?\n/)
    .filter(line => line.startsWith('## '))
    .map(line => line.slice(3).trim()),
})

/**
 * `.ledger/`（`sub` を渡せばその下の区画）の記録を読む．記録はその階の `.md` だけから成り，
 * general.md を先に，主題のファイルを名前の順に並べる．下のフォルダと空のファイルは除く．
 * 調べられない（無いのでなく断られた）パスがあれば，`Unread` で拒む．
 */
const gather = async ($: EngineInterface, at: string, sep: string, sub?: string): Promise<Doc[]> => {
  const dir = sub === undefined ? at : join(at, sub, sep)
  const prefix = sub === undefined ? '' : `${sub}/`
  const entries = await $.fs.list(dir).catch(ifMissing(dir, []))
  const found = await Promise.all(
    entries
      .filter(one => one.name.endsWith('.md'))
      .map(async one => ((await kindOf($, join(dir, one.name, sep), one)) === 'file' ? one.name : undefined)),
  )
  const files = found.filter((name): name is string => name !== undefined)
  const names = [...files.filter(name => name === GENERAL), ...files.filter(name => name !== GENERAL).sort()]

  const docs = await Promise.all(
    names.map(async name => {
      const path = join(dir, name, sep)
      const text = await $.fs.read(path).catch(ifMissing(path, undefined))

      return text === undefined ? undefined : record(`${prefix}${name}`, String(text))
    }),
  )

  return docs.filter((doc): doc is Doc => doc !== undefined && doc.text.trim() !== '')
}

/** 題の一覧． */
const listing = (doc: Doc): string => doc.titles.join('／')

/** ファイル一つを一覧の一行にする．`bare` なら題を省いて件数を書く．題の無いファイルは，名前と字数だけにする． */
const entry = (doc: Doc, bare: boolean): string => {
  if (doc.titles.length === 0) return `- ${doc.name}（${doc.chars}字）`
  if (bare) return `- ${doc.name}（${doc.chars}字・${doc.titles.length}件）`

  return `- ${doc.name}（${doc.chars}字）：${listing(doc)}`
}

/** 区画一つ分の段落．`shown` は，`cut.shown` のうちこの区画の分． */
const section = (docs: readonly Doc[], cut: Cut, shown: number): string[] => {
  const general = cut.whole ? docs.find(isGeneral) : undefined
  const rest = docs.filter(doc => doc !== general)
  const lines = rest.slice(0, shown).map(doc => entry(doc, cut.bare.has(doc)))
  const hidden = rest.length - lines.length
  const list = hidden > 0 ? [...lines, `- ほか${hidden}ファイル（名前は，フォルダを一覧して確かめる）`] : lines
  const heading = rest.some(doc => doc.titles.length > 0 && !cut.bare.has(doc)) ? '題の一覧' : 'ファイルの一覧'

  return [
    ...(general === undefined ? [] : [`どの仕事にも効く項（${general.name}）：\n${general.text.trim()}`]),
    ...(list.length === 0 ? [] : [`${heading}（中身は，要る仕事の前に開く）：\n${list.join('\n')}`]),
  ]
}

/**
 * 渡す文．`own` は `local/` の記録で，一覧には合わせて `cut.shown` ファイルまでを載せる．
 * `notice` は上限に収めるために省いたことを告げる文で，在処を告げる一文の次に置く．
 */
const compose = (
  at: string,
  guide: string,
  main: readonly Doc[],
  own: readonly Doc[],
  cut: Cut,
  notice: string | undefined,
): string => {
  const ownPart = section(own, cut, Math.max(0, cut.shown - main.length))

  return [
    `このプロジェクトで承認された決定と事実の記録が ${at} にある．以下は会話の始まりに渡す分で，ほかの項は要るときに開く．`,
    ...(notice === undefined ? [] : [notice]),
    ...section(main, cut, cut.shown),
    ...(ownPart.length === 0 ? [] : [`私用の記録（${LOCAL}/．git で追跡しない）：`, ...ownPart]),
    note(guide),
  ].join('\n\n')
}

/**
 * LEDGER.md の「上限」の順に省いていき，最初に上限へ収まった文を返す．題は，一覧が長い主題のファイルから順に，
 * 1ファイル分ずつ省く．主題の題を全部省いても超えるときに初めて general.md を題へ落とし，空いた分に
 * 主題の題を戻す．それでも超えるなら，全ファイルの題を省き，一覧を後ろから省く．
 * 一覧を空にしても超えるなら，その文を返す．
 */
const fit = (at: string, guide: string, main: readonly Doc[], own: readonly Doc[]): string => {
  const docs = [...main, ...own]
  const shown = docs.length
  const longest = docs
    .filter(doc => !isGeneral(doc) && doc.titles.length > 0)
    .sort((a, b) => size(listing(b)) - size(listing(a)))
  const bares = Array.from({ length: longest.length + 1 }, (_, count) => new Set(longest.slice(0, count)))

  let text = ''
  for (const bare of bares) {
    text = compose(at, guide, main, own, { whole: true, bare, shown }, bare.size === 0 ? undefined : TRIM_NOTICE)
    if (size(text) <= LIMIT) return text
  }

  const total = size(text)
  const titled = docs.some(isGeneral) ? bares.map((bare): Cut => ({ whole: false, bare, shown })) : []
  const untitled = new Set(docs)
  const named = Array.from({ length: shown + 1 }, (_, hidden): Cut => ({ whole: false, bare: untitled, shown: shown - hidden }))
  for (const cut of [...titled, ...named]) {
    text = compose(at, guide, main, own, cut, overNotice(cut, total, docs))
    if (size(text) <= LIMIT) return text
  }

  return text
}

/** 作業ディレクトリから見つかる記録を，渡す文にする．記録が無ければ undefined，調べられないパスがあれば `Unread` で拒む． */
const brief = async ($: EngineInterface): Promise<string | undefined> => {
  const cwd = await $.session.cwd()
  const at = await locate($, cwd)
  if (at === undefined) return undefined

  const sep = separator(cwd)
  const main = await gather($, at, sep)
  const own = await gather($, at, sep, LOCAL)
  const guide = join($.plugin.root, 'LEDGER.md', separator($.plugin.root))

  return main.length === 0 && own.length === 0 ? undefined : fit(at, guide, main, own)
}

export const register: Register = on => {
  on('prompt.context', async ($, e, next) => {
    const ran = await next(e)
    const text = await brief($).catch((no: unknown) => (no instanceof Unread ? unreadNotice(no.path) : undefined))

    return text === undefined ? ran : { ...ran, blocks: [...ran.blocks, { name: BLOCK, text }] }
  })
}
