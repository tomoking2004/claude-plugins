// 会話が長くなったことを Claude に知らせ，Claude が書いた引き継ぎ文を預かって，次のセッションの入力欄まで運ぶ．
//
// 続けるか移るかを見立てるのは Claude である——仕事の区切りを知っているのは Claude で，量しか見えない
// このモジュールではない．見立ての基準と引き継ぎ文の書き方は，スキル（skills/write-handoff）が定める．
// ここが担うのは，Claude から見えない事実を渡すことと，書かれた文を運ぶことだけである：
// - 知らせる：コンテキストが決めた量に達したことと，会話が自動で要約されたことを，ツールの結果に添える．
//   長い会話ではツールを1回呼ぶたびに会話の全部を読み直すので，見立ての基準をスキルの文面から写して同梱し，
//   続けるだけならスキルを読み込まずに済むようにする．
// - 添える：スキルが読み込まれるとき，いまの量とキャッシュの寿命を，その文面の末尾に足す．
// - 預かる：返答の最後のメッセージにある引き継ぎ文のコードブロックを，次の新しいセッションのために残す．
// - 入れる：同じプロジェクトで次に始まった新しいセッションの入力欄に，下書きとして入れる．
// 量を知ったモデルは仕事を早く切り上げがちなので，知らせの文面で，急ぐ理由にしないと定める．
// 人の画面に出すのは，預かったことを告げるトーストと，入力欄の下書きだけである．Claude が読むもの（ツールの
// 結果とスキルの文面）には末尾に足すだけで，元の中身を書き換えず，ツールの呼び出しも返答も止めない．
// 自動の要約には触れず，最後の網として残す．

import type { ClassicResultOf, EngineInterface, Register, SessionUsage } from 'claude-code'

const PLUGIN = 'baton'
const SKILL = '/baton:write-handoff'
// 見立ての基準の在処．定義はスキルの文面の「見立て」の節だけが持ち，知らせにはそこから写す．
const SKILL_FILE = 'skills/write-handoff/SKILL.md'
const CRITERIA = /^## 見立て\n+([\s\S]*?)\n+## /m
// 知らせ始めるコンテキストの量．コンテキストの上限に対する割合でなくトークン数で決める——Claude の精度は量に
// つれて落ち，上限が100万トークンのモデルで割合を取ると，知らせるのが遅すぎる．theater プラグインの眠気の段階2も，
// この量に合わせてある．
const THRESHOLD = 150_000
// 知らせ直す間隔．見立ては段の切れ目ごとにやり直すもので，量はモデルから見えないので，増えるたびに伝える．
const STEP = 50_000
// 新しいセッションの入力欄はすぐには用意されないので，入るまで間を置いて試し直す．
const FILL_TRIES = 10
const FILL_GAP_MS = 1_000
// 人が送った文の出どころ：端末の入力欄，スマホやウェブ（Remote Control），VS Code のパネル．
// パネルからの送信は `sdk` で届く（実機で確かめた）．裏のタスクの完了通知や，他のセッションの伝言は
// 含めない．
const FROM_USER = ['composer', 'bridge', 'sdk']

const TTL_TEXT = { '5m': '5分', '1h': '1時間' } as const

/** 改行を LF にそろえる． */
const withLf = (text: string): string => text.replace(/\r\n/g, '\n')

/** 量を「約15万トークン」の形で言う． */
const roughly = (tokens: number): string =>
  tokens < 10_000 ? '1万トークン未満' : `約${Math.floor(tokens / 10_000)}万トークン`

// 知らせの書き出し：きっかけを述べる．
const reached = (tokens: number): string =>
  `コンテキストが${roughly(tokens)}に達した．量が増えるほど精度は落ち，ツールを1回呼ぶごとの費用は増える．`
const COMPACTED =
  '会話が自動で要約された．要約より前の細部（決めた理由・確かめた結果・ユーザーの言葉）は，もう正確には残っていない．'
const CALM = 'これを急ぐ理由にはしない——頼まれた仕事を切り上げず，手順も確かめも省かない．'
// 基準を同梱する知らせ．
const BRIEF =
  '下の「見立て」で，続けるか移るかを決める．' +
  `移ると決めたときだけ，${SKILL} を読み込んで従う——見立てに従って区切るのは，仕事の切り上げに当たらない．` +
  `量の知らせは，${THRESHOLD / 10_000}万トークンから，${STEP / 10_000}万トークン増えるたびに届く．`
// 基準を届けた後の知らせと，基準を読めなかったときの知らせ．スキルの文面も「見立て」を持つ．
const AGAIN = `先に届いた「見立て」で，段の切れ目ごとに見立て直す．会話に見当たらなければ，${SKILL} を読み込む．`

const KEPT_TOAST =
  'baton：引き継ぎ文を預かった．このプロジェクトで新しいセッションを始めると，入力欄に下書きとして入る．'

/** Claude から見えない，いまの事実．スキルの文面と，基準を同梱する知らせに足す．キャッシュの寿命は，最初の返答の前には分からない． */
const facts = ({ context, promptCache }: SessionUsage): string =>
  [
    '## いまの事実',
    '',
    'baton が，この文面を渡す時点で測った．',
    '',
    `- コンテキストの量：${context.tokens === undefined ? '測れていない' : roughly(context.tokens)}`,
    ...(promptCache === undefined
      ? []
      : [`- プロンプトのキャッシュの寿命：最後のやり取りから${TTL_TEXT[promptCache.ttl]}`]),
  ].join('\n')

// ── 知らせる ─────────────────────────────────────────

// 知らせの跡はセッションをまたいで残さない．窓を開き直して再開したセッションには，もう一度知らせる——
// 間を置いて戻った時は，続けるかを見立て直す時でもある．
/** 知らせ終えた量の境目．いまの量がどの境目にも達していなければ undefined． */
let told: number | undefined
/** 自動の要約を終え，まだ知らせていないか． */
let isCompacted = false
/** 見立ての基準を，知らせかスキルの文面でいまの会話に届けたときの量（測れなければ 0）．届けていなければ undefined． */
let briefedAt: number | undefined

/** `tokens` 以下で最も近い，知らせの境目．知らせ始める量に達していなければ undefined． */
const edgeAt = (tokens: number): number | undefined =>
  tokens < THRESHOLD ? undefined : tokens - ((tokens - THRESHOLD) % STEP)

/** いま知らせることの書き出し．無ければ undefined．返したら，知らせたものとして跡を付ける． */
const cueOf = (tokens: number | undefined): string | undefined => {
  if (isCompacted) {
    isCompacted = false
    // 要約の後の量も知らせたものとする——すぐ後に量の知らせを重ねず，減った量がまた増えたら知らせる．
    if (tokens !== undefined) told = edgeAt(tokens)

    return COMPACTED
  }
  if (tokens === undefined) return undefined

  // 基準を届けた所より前へ巻き戻したら，基準も届け直す．巻き戻しは量の減りでしか見分けられず，戻った後に長い文を
  // 送られたときと，量が測れない間に届けたときは見逃す．そのときは，AGAIN の「見当たらなければ」が補う．
  if (briefedAt !== undefined && tokens < briefedAt) briefedAt = undefined
  // 量が減っていたら（要約・巻き戻し），跡もその量まで戻る．
  const before = told
  told = edgeAt(tokens)

  return told !== undefined && (before === undefined || told > before) ? reached(tokens) : undefined
}

/** 見立ての基準を，スキルの文面から読む．読めなければ undefined． */
const criteriaOf = async ($: EngineInterface): Promise<string | undefined> => {
  try {
    const text = await $.fs.read(`${$.plugin.root}/${SKILL_FILE}`)

    return CRITERIA.exec(withLf(text))?.[1]
  } catch {
    return undefined
  }
}

/**
 * 見立てのやり方．基準をいまの会話にまだ届けていなければ，事実とともに同梱し，届けた跡を付ける．
 * 基準を読めなければ，跡を付けず，次の知らせで読み直す．
 */
const guideOf = async ($: EngineInterface, usage: SessionUsage): Promise<string> => {
  if (briefedAt !== undefined) return AGAIN

  // 読む間に重なった知らせが基準をもう一度載せないよう，読む前に跡を付ける．
  briefedAt = usage.context.tokens ?? 0
  const criteria = await criteriaOf($)
  if (criteria === undefined) {
    briefedAt = undefined

    return AGAIN
  }

  return `${BRIEF}\n\n## 見立て\n\n${criteria}\n\n${facts(usage)}`
}

/**
 * 知らせがあれば，走り終えた呼び出しの結果の，他のフック（下の層）が添えた文脈の後ろに足す．
 * エージェント自身の呼び出し（`agent_id` を持つ）には足さない．
 */
const tell = async <R extends { additionalContext?: string[] }>(
  $: EngineInterface,
  ran: R,
  agentId: string | undefined,
): Promise<R> => {
  if (agentId !== undefined) return ran

  const usage = await $.session.usage()
  const cue = cueOf(usage.context.tokens)
  if (cue === undefined) return ran

  const note = `baton：${cue}${CALM}${await guideOf($, usage)}`

  return { ...ran, additionalContext: [...(ran.additionalContext ?? []), note] }
}

// ── 預かる ───────────────────────────────────────────

/** 預かった引き継ぎ文． */
type Handoff = {
  text: string
  /** 書いたセッションの id．そのセッション自身の入力欄には入れない． */
  from: string
}

// コードブロックの柵：3字までの字下げと，3つ以上続く同じ記号と，その後ろの言語の指定．後ろに「`」がまたあれば，
// 柵でなくインラインコードである．
const FENCE = /^( {0,3})(`{3,}(?!.*`)|~{3,})(.*)$/

/**
 * 返答にある引き継ぎ文：言語の指定を `baton` としたコードブロックの中身．幾つもあれば最後のものを採り，
 * 空のものは数えない．無ければ undefined．他のコードブロックの中に書かれた例は採らない——閉じる柵は，
 * 開く柵と同じ記号で，同じ長さ以上の，指定の無いものだけである．
 *
 * 引き継ぎ文の柵は，開くほうも閉じるほうも行頭だけを認める——中に字下げした柵があっても，そこで切らない．
 * 閉じないまま返答が終わったブロックと，`baton` の後ろに語が続く指定のブロックは採らない——スキルの定める形から
 * 外れたものを，推し量って預からない．
 */
const handoffIn = (reply: string): string | undefined => {
  let open: { mark: string; isHandoff: boolean; lines: string[] } | undefined
  let last: string | undefined
  for (const line of withLf(reply).split('\n')) {
    const fence = FENCE.exec(line)
    const isFlush = fence?.[1] === ''
    const mark = fence?.[2]
    const info = fence?.[3]?.trim()
    if (open === undefined) {
      if (mark !== undefined) open = { mark, isHandoff: isFlush && info === 'baton', lines: [] }
    } else if (
      mark !== undefined &&
      mark[0] === open.mark[0] &&
      mark.length >= open.mark.length &&
      info === '' &&
      (isFlush || !open.isHandoff)
    ) {
      const text = open.lines.join('\n').trim()
      if (open.isHandoff && text !== '') last = text
      open = undefined
    } else open.lines.push(line)
  }

  return last
}

/**
 * 引き継ぎ文を置く `$.store` のキー．引き継ぎ文は，プロジェクトごとに1つだけ預かる．
 * ドライブ文字は，大小が揺れても同じキーになるよう，小文字にそろえる．
 */
const keyOf = async ($: EngineInterface): Promise<string> => {
  const root = await $.session.root()

  return `handoff:${root.replace(/^[A-Z]:/, drive => drive.toLowerCase())}`
}

/** そのキーに預かっている引き継ぎ文．無ければ undefined． */
const keptAt = async ($: EngineInterface, key: string): Promise<Handoff | undefined> =>
  (await $.store.get(key)) as Handoff | undefined

/**
 * 返答に引き継ぎ文があれば，前のものに替えて残し，預かったことを人に告げる．無ければ何もしない——
 * 前に預かった文は，次の文に替わるか，人がその文を送るか，それを下書きに入れたセッションで人が次の文を
 * 送るまで残る．
 */
const keep = async ($: EngineInterface, reply: string): Promise<void> => {
  const text = handoffIn(reply)
  if (text === undefined) return

  const key = await keyOf($)
  // 同じ文をもう預かっていれば，告げ直さない．
  if ((await keptAt($, key))?.text === text) return

  const handoff: Handoff = { text, from: await $.session.id() }
  await $.store.set(key, handoff)
  await $.ui.toast(KEPT_TOAST)
}

/** 預かっている文が `text` なら除く．別の文（その後に別のセッションが預けた新しい文など）なら残す． */
const drop = async ($: EngineInterface, key: string, text: string): Promise<void> => {
  if ((await keptAt($, key))?.text === text) await $.store.delete(key)
}

/** 他の Stop フックの答えを受けて，会話が続くか．会話を終わらせる指示（`preventContinuation`）は `block` に勝つ． */
const isContinued = ({ block, additionalContext, preventContinuation }: ClassicResultOf['classic.Stop']): boolean =>
  preventContinuation !== true && (block !== undefined || (additionalContext ?? []).length > 0)

// ── 入れる ───────────────────────────────────────────

/** 入力欄に下書きとして入れた引き継ぎ文と，そのキー．人が次の文を送ったら，預かった文とともに除く． */
let filled: { key: string; text: string } | undefined
/**
 * 引き継ぎ文が入るのを待っているか．新しいセッションが始まると立て，入ったとき，入れるものが無いとき，人が文を
 * 送ったとき，新しいセッションでない始まり（再開・会話からの分岐・要約のあとの続き）のときに下ろす．試し直すかと，
 * 画面がつながったときに入れるかを決める．
 */
let isAwaiting = false

/**
 * 引き継ぎ文を入力欄に下書きとして入れる．人が打ちかけた下書きは上書きしない．
 * 灰色の提案（`prompt.suggest`）は VS Code のパネルに出ないので使わない．
 * VS Code の画面はセッションが始まってから結ばれ，その前に入れると `no_composer` で断られる
 * （実機で確かめた）．そのときは `session.attach` を待って入れる．
 */
const fill = async ($: EngineInterface, tries = FILL_TRIES): Promise<void> => {
  const key = await keyOf($)
  const handoff = await keptAt($, key)
  const session = await $.session.id()
  if (handoff === undefined || handoff.from === session) {
    isAwaiting = false

    return
  }

  // 入力欄にもう引き継ぎ文があれば，入ったものとする——入れる頼みが答えの無いまま届いていた
  // （拒否の値 `unanswered`）か，画面が前の下書きを引き継いだかである．
  const { text: draft } = await $.prompt.read()
  // 読む間に人が文を送ったら，もう入れない．
  if (!isAwaiting) return
  const { isFilled, refusal } =
    draft === ''
      ? await $.prompt.fill({ text: handoff.text })
      : { isFilled: draft === handoff.text, refusal: undefined }
  // 入れる間に別のセッションへ移ったら，いまのセッションに入れたものとは数えない．
  if (session !== (await $.session.id())) return
  if (isFilled) {
    // 入れる間に人が別の文を送っていても，下書きは入力欄に残っている．預かった文は，次に人が送るまで残す．
    filled = { key, text: handoff.text }
    isAwaiting = false
  } else if (refusal !== 'no_composer' && tries > 1) {
    // 待つ間に，画面がつながって入ったか，人が文を送ったら，試し直しをやめる．
    $.clock.after(FILL_GAP_MS, () => {
      if (isAwaiting) void fill($, tries - 1)
    })
  }
}

/**
 * 人が文を送ったので，預かった文のうち用の済んだものを除く：送った文そのもの（下書きからでも，手で貼っても）と，
 * 下書きに入れた文（人が代わりに別の文を送ったとき）．スラッシュコマンドの入力は，引き継ぎ文そのもののときだけ
 * 数える——モデルを切り替えるだけで，預かった文を失わせない．
 */
const settle = async ($: EngineInterface, sent: string, isCommand: boolean): Promise<void> => {
  await drop($, await keyOf($), withLf(sent).trim())
  if (isCommand || filled === undefined) return

  const { key, text } = filled
  filled = undefined
  await drop($, key, text)
}

// ── フック ───────────────────────────────────────────

export const register: Register = on => {
  on('classic.SessionStart', async ($, e, next) => {
    // 要約のあとの続きを除き，ここから先は別の会話なので，知らせの跡と，入れた印を始めに戻す．
    if (e.source !== 'compact') {
      told = undefined
      isCompacted = false
      briefedAt = undefined
      filled = undefined
    }
    // 引き継ぎ文を入れるのは，新しく始まったセッションだけである．再開したセッションと，会話から
    // 分かれたセッションには入れず，待つ印も下ろす．VS Code では，再開の出来事は一覧から選んだときでなく，
    // 最初の文を送ったときに届く．
    isAwaiting = e.source === 'startup' || e.source === 'clear'
    if (isAwaiting) await fill($)

    return next(e)
  })

  on('session.attach', async ($, e, next) => {
    if (isAwaiting) await fill($)

    return next(e)
  })

  // 走り終えた後の出来事に掛ける——`tool.call` にフックがあると，眺めるだけのものでも，エンジンが呼び出しの
  // 扱いの一部（裏への切り替えや逐次の出力）を止めることがある．失敗した呼び出しの後にも Claude は次の手を
  // 決めるので，失敗の出来事にも掛ける．
  on('classic.PostToolUse', async ($, e, next) => tell($, await next(e), e.agent_id))
  on('classic.PostToolUseFailure', async ($, e, next) => tell($, await next(e), e.agent_id))

  // 人が自ら選んだ要約（`/compact`）と，エージェントの要約は知らせない．前に届けた基準は，本体の要約なら，人が
  // 選んだものでも失われたものとして，次の知らせで届け直す．
  on('classic.PostCompact', async ($, e, next) => {
    if (e.agent_id === undefined) {
      briefedAt = undefined
      if (e.trigger === 'auto') isCompacted = true
    }

    return next(e)
  })

  // スキルの文面は「見立て」を持つので，基準を届けたものとする．本体とエージェントのどちらが読み込んだかは
  // 見分けられない．エージェントなら本体には届いていないが，AGAIN の「見当たらなければ」が補う．
  on('skill.prompt', async ($, e, next) => {
    const out = await next(e)
    if (e.pluginName !== PLUGIN) return out

    const usage = await $.session.usage()
    briefedAt = usage.context.tokens ?? 0

    return { text: `${out.text}\n\n${facts(usage)}` }
  })

  // 返答の区切り．エージェントの返答と，他の Stop フックが会話を続けさせる回の返答は預からない．
  on('classic.Stop', async ($, e, next) => {
    const out = await next(e)
    if (e.agent_id === undefined && !isContinued(out)) await keep($, e.last_assistant_message ?? '')

    return out
  })

  on('prompt.submit', async ($, e, next) => {
    const isFromUser = e.isMeta !== true && FROM_USER.includes(e.origin.kind)
    const isCommand = e.command !== undefined
    // 送った後の入力欄に引き継ぎ文が入らないよう，送る前に待つ印を下ろす．
    if (isFromUser && !isCommand) isAwaiting = false

    const out = await next(e)
    // 他のフックが送信を止めたら，引き継ぎ文はまだ渡っていないので残す．
    if (isFromUser && out.drop === undefined) await settle($, e.text, isCommand)

    return out
  })
}
