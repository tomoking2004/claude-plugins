// 仕事の分担を，徴候が数に現れた時にだけモデルへ促す．
//
// 促すのは二つの時だけ：一つの依頼の読み・調べ・書きとコマンドを主の文脈のまま独りで長く続けている時と，
// エージェントを多く起こした時．どちらも依頼ごとに1回，ツールの結果に添える知らせでモデルにだけ伝える．
// 任せるかどうかはモデルが決める——独りの知らせは，分担を定めるスキルを読み込んで残りの仕事を割るよう求めるが，
// 何を任せるかはスキルの見分けに委ね，呼び出しを止めも書き換えもせず，ユーザーへの問いも求めない．
// 始める前の見分けと見積もりは，スキルが担う．依頼を受けた時点では促さない——その時に数えられるのは依頼の文だけで，
// その長さや語からは仕事の大きさを見分けられず，毎回の依頼に添えれば費用と雑音になるため．
// コンテキストの量は数えず，知らせにも入れない（量に応じて新しいセッションを勧めるのは別の役目）．
// 呼び出しは，走り終えた後の出来事（PostToolUse と PostToolUseFailure）で数える——`tool.call` に掛けると，
// 眺めるだけのフックでも，エンジンがそのツールの裏への切り替えと逐次の出力を止めてしまうため．
// 断られた呼び出しは別の出来事（PermissionDenied）になるので，数えない．

import type { Register } from 'claude-code'

const SKILL = '/crew:divide-work'
// エージェントを起こすツール．
const AGENT = 'Agent'
// 独りの知らせが数える，読み・調べ・書きとコマンドのツール．編集が主の仕事でも分担を変える余地の残るうちに
// 知らせが届くよう，書くツールも数える．読み書きはコマンドでも済まされるので，Bash と PowerShell も数える．
const COUNTED = ['Read', 'Grep', 'Glob', 'WebFetch', 'WebSearch', 'Edit', 'Write', 'NotebookEdit', 'Bash', 'PowerShell']
// 独りで続けていると見なす，一つの依頼の中の回数．
const SOLO = 20
// 費用への注意を促す，一つの依頼の中のエージェントの数．スキルの「見積もる」と同じ数にする．
const MANY = 8
// 人が送った文の出どころ：端末の入力欄，スマホやウェブ（Remote Control），VS Code のパネル．
// パネルからの送信は `sdk` で届く．知らせや他のセッションの伝言は依頼に数えない．
const FROM_USER = ['composer', 'bridge', 'sdk']

const SOLO_NOTE =
  `crew：この依頼で，主の文脈のまま読み・調べ・書きとコマンドのツール（${COUNTED.join('・')}）を${SOLO}回使い，エージェントには何も任せていない．` +
  `次の呼び出しの前に ${SKILL} を読み込み，残りの仕事にその「割る」を当てる．全部が残る側に当たるなら，このまま独りで続ける．` +
  'この知らせは依頼ごとに1回だけ届く．'

const MANY_NOTE =
  `crew：この依頼で起こしたエージェントが${MANY}体に達した．起こすたびに文脈を一から読み込むので，費用は数に比例して増える．` +
  'この先は，ユーザーには問わず，本当に要る分だけを起こす．' +
  `戻った報告は，${SKILL} の「確かめ」に従って決め手だけを自分で確かめる．この知らせは依頼ごとに1回だけ届く．`

/** 一つの依頼の中で，主の文脈が数えるツールを使った回数と，起こしたエージェントの数と，届けた知らせ． */
type Tally = { calls: number; agents: number; isSoloTold: boolean; isManyTold: boolean }

const fresh = (): Tally => ({ calls: 0, agents: 0, isSoloTold: false, isManyTold: false })

// 数えるのは進行中の依頼だけなので，セッションをまたいで残さない．
let tally = fresh()

/** 主の文脈の呼び出しを一つ受け，数える対象なら数えて，届ける知らせがあれば返す． */
const count = (tool: string): string | undefined => {
  if (tool === AGENT) {
    tally.agents += 1
    if (tally.agents < MANY || tally.isManyTold) return undefined
    tally.isManyTold = true

    return MANY_NOTE
  }

  if (!COUNTED.includes(tool)) return undefined

  tally.calls += 1
  if (tally.calls < SOLO || tally.agents > 0 || tally.isSoloTold) return undefined
  tally.isSoloTold = true

  return SOLO_NOTE
}

/** 走り終えた呼び出しを数え，知らせがあれば下の層の文脈の後ろに足す．エージェント自身の呼び出し（`agent_id` を持つ）は数えない． */
const tell = <R extends { additionalContext?: string[] }>(ran: R, agentId: string | undefined, tool: string): R => {
  if (agentId !== undefined) return ran

  const note = count(tool)

  return note === undefined ? ran : { ...ran, additionalContext: [...(ran.additionalContext ?? []), note] }
}

export const register: Register = on => {
  // 人が新しい依頼を送ったら数え直す．
  on('prompt.submit', ($, e, next) => {
    if (e.isMeta !== true && FROM_USER.includes(e.origin.kind)) tally = fresh()

    return next(e)
  })

  // 失敗した呼び出しも，使ったことに変わりはないので数える．
  on('classic.PostToolUse', async ($, e, next) => tell(await next(e), e.agent_id, e.tool_name))
  on('classic.PostToolUseFailure', async ($, e, next) => tell(await next(e), e.agent_id, e.tool_name))
}
