// 演者たちの状態と見せ方の決まり．状態を進める関数は，受け取った状態を変えずに次の状態を返す．

import type { TurnUsage } from 'claude-code'

import type {
  TheaterActor as Actor,
  TheaterCache as Cache,
  TheaterCast as Cast,
  TheaterRole as Role,
} from '../types'

export const MAIN = 'main'
/** 一度出した役割を，最低これだけ続けてから切り替える（ちらつきを防ぐ）． */
export const HOLD_MS = 2000
// 終了の出来事が来ないまま，これだけ動かなかった分身は，終えた扱いにする．
const STALE_MS = 10 * 60_000
// `seen` を書き直す間隔．ツールのたびに書くと，絵が変わらないのに描き直しが走る．
const SEEN_STEP_MS = 60_000

const ASKING = 'AskUserQuestion'
const PERMIT = 'permit:' // 許可待ちの印の頭．許可待ちの出来事は呼び出しの id を持たないので，ツール名で控える
const ROLE_OF: Record<string, Role> = {
  Read: 'research',
  Grep: 'research',
  Glob: 'research',
  WebSearch: 'research',
  WebFetch: 'research',
  Write: 'write',
  Edit: 'write',
  NotebookEdit: 'write',
  Bash: 'run',
  PowerShell: 'run',
  Agent: 'watch',
  Task: 'watch',
}

/** ツール名から役割を決める．どれにも当たらないツールは「考える」． */
const roleOf = (tool: string): Role => ROLE_OF[tool] ?? 'think'

const born = (id: string, now: number, label = ''): Actor => ({
  id,
  label,
  role: 'think',
  since: now - HOLD_MS,
  queued: null,
  asks: [],
  isIdle: false,
  isDone: false,
  seen: now,
  individual: '',
  lot: 0,
  luck: 0,
})

export const EMPTY: Cast = { actors: [born(MAIN, 0)], sleepiness: 0 }

const altered = (cast: Cast, id: string, change: (actor: Actor) => Actor): Cast => ({
  ...cast,
  actors: cast.actors.map(actor => (actor.id === id ? change(actor) : actor)),
})

export const has = (cast: Cast, id: string): boolean => cast.actors.some(actor => actor.id === id)

/** 役割を替える．替えてすぐなら，次の役割として控えるだけにする． */
const turned = (actor: Actor, role: Role, now: number): Actor =>
  role === actor.role
    ? { ...actor, queued: null }
    : now - actor.since >= HOLD_MS
      ? { ...actor, role, since: now, queued: null }
      : { ...actor, queued: role }

/** ツールを使った．列にいない演者の分は捨てる． */
export const used = (cast: Cast, id: string, tool: string, callId: string, now: number): Cast =>
  altered(cast, id, actor => ({
    ...turned(actor, roleOf(tool), now),
    asks: tool === ASKING ? [...actor.asks, callId] : actor.asks,
    isIdle: false,
    isDone: false,
    seen: now - actor.seen >= SEEN_STEP_MS ? now : actor.seen,
  }))

/** 控えていた役割のうち，切り替えてよい時刻になったものを出す． */
export const flushed = (cast: Cast, now: number): Cast => ({
  ...cast,
  actors: cast.actors.map(actor =>
    actor.queued === null ? actor : turned(actor, actor.queued, now),
  ),
})

/** 控えた役割を出せるようになるまでの時間．控えが無ければ undefined． */
export const untilFlush = (cast: Cast, now: number): number | undefined => {
  const left = cast.actors
    .filter(actor => actor.queued !== null)
    .map(actor => Math.max(0, actor.since + HOLD_MS - now))

  return left.length === 0 ? undefined : Math.min(...left)
}

/** ツールの許可を待ち始めた．仕事を終えた分身には印を付けない． */
export const asked = (cast: Cast, id: string, tool: string): Cast =>
  altered(cast, id, actor =>
    actor.isDone ? actor : { ...actor, asks: [...actor.asks, PERMIT + tool] },
  )

/** ツールが終わった：その呼び出しの質問の印と，同じツールの許可待ちの印を1つ外す． */
export const answered = (cast: Cast, id: string, tool: string, callId: string): Cast =>
  altered(cast, id, actor => {
    const permit = actor.asks.indexOf(PERMIT + tool)
    const asks = actor.asks.filter((mark, i) => mark !== callId && i !== permit)

    return asks.length === actor.asks.length ? actor : { ...actor, asks }
  })

/** まだ一言の無い演者に，一言を付ける． */
const labeled = (cast: Cast, id: string, label: string): Cast =>
  altered(cast, id, actor => (actor.label !== '' || label === '' ? actor : { ...actor, label }))

/** 演者に新しい指示が届いた：一言を付け替える．1つの指示を進める間（ツールを使うたび）には呼ばない． */
export const relabeled = (cast: Cast, id: string, label: string): Cast =>
  altered(cast, id, actor => (label === '' || actor.label === label ? actor : { ...actor, label }))

/** 分身が加わった．既にいるなら，一言がまだ無いときだけ書き足す． */
export const joined = (cast: Cast, id: string, now: number, label = ''): Cast =>
  has(cast, id)
    ? labeled(cast, id, label)
    : { ...cast, actors: [...cast.actors, born(id, now, label)] }

const done = (actor: Actor): Actor =>
  actor.isDone ? actor : { ...actor, queued: null, asks: [], isDone: true }

/** 分身が仕事を終えた．すぐには外さず，眠る姿で列に残す． */
export const finished = (cast: Cast, id: string): Cast =>
  id === MAIN ? cast : altered(cast, id, done)

/** ユーザーが次の依頼を送った：終えた分身を列から外す． */
export const tidied = (cast: Cast): Cast =>
  cast.actors.some(actor => actor.isDone)
    ? { ...cast, actors: cast.actors.filter(actor => !actor.isDone) }
    : cast

/** 本体が動き出した：すぐ「考える」に戻す． */
export const woken = (cast: Cast, now: number): Cast =>
  altered(cast, MAIN, actor => ({
    ...actor,
    role: 'think',
    since: now,
    queued: null,
    asks: [],
    isIdle: false,
  }))

/** 本体が返答を終えた． */
export const stopped = (cast: Cast): Cast =>
  altered(cast, MAIN, actor => ({ ...actor, queued: null, asks: [], isIdle: true }))

/**
 * 会話を開き直した：列を本体1体に戻し，ユーザーの依頼を待つので眠らせる．眠気は，その会話の
 * コンテキストのトークン数（`tokens`）から決める．
 */
export const reopened = (tokens: number | undefined): Cast => ({
  ...stopped(EMPTY),
  sleepiness: sleepinessOf(tokens),
})

/** 終了の出来事を取りこぼした分身（`ended`）と，長く動いていない分身を，終えた扱いにする． */
export const swept = (cast: Cast, ended: readonly string[], now: number): Cast => ({
  ...cast,
  actors: cast.actors.map(actor =>
    actor.id !== MAIN && (ended.includes(actor.id) || now - actor.seen >= STALE_MS)
      ? done(actor)
      : actor,
  ),
})

/**
 * 画面に出す役割．終えた分身は眠り，ほかは「呼ぶ」が最優先．止まった本体は，働く分身がいれば
 * 見守り，いなければ眠る．
 */
export const shown = (cast: Cast, actor: Actor): Role =>
  actor.isDone
    ? 'rest'
    : actor.asks.length > 0
      ? 'call'
      : actor.id === MAIN && actor.isIdle
        ? cast.actors.some(other => other.id !== MAIN && !other.isDone)
          ? 'watch'
          : 'rest'
        : actor.role

/** 演者の順位．本体，「呼ぶ」の分身，ほかの働く分身，眠る分身の順に先． */
const rankOf = (cast: Cast, actor: Actor): number => {
  if (actor.id === MAIN) return 0
  const role = shown(cast, actor)

  return role === 'call' ? 1 : role === 'rest' ? 3 : 2
}

/**
 * 並べる順．本体が先頭で，「呼ぶ」の分身をその次へ寄せる（「呼ぶ」の分身が折り返しの
 * 下の段に隠れると，待たせていることを見落とすため）．ほかの分身は加わった順．
 */
export const lined = (cast: Cast): Actor[] => {
  const at = (actor: Actor) => Math.min(rankOf(cast, actor), 2)

  return [0, 1, 2].flatMap(rank => cast.actors.filter(actor => at(actor) === rank))
}

/** 画面が描ける絵の量か動かせる絵の数が足りないときに，絵を先に取る順．順位の先から，同じ順位では加わった順． */
export const ranked = (cast: Cast): Actor[] =>
  [0, 1, 2, 3].flatMap(rank => cast.actors.filter(actor => rankOf(cast, actor) === rank))

/** 演者の絵の出し方：動かす（`moving`），刻み0の止め絵で出す（`still`），省く（`omitted`）． */
export type Fit = 'moving' | 'still' | 'omitted'

/**
 * 絵の大きさの合計を `room` に，動かす絵の数を `limit` に収めるよう，演者ごとの絵の出し方を決める．
 * `sizes` は，絵を先に取る順に並べた演者ごとの，動く絵と止め絵の大きさで，絵の無い演者は undefined．
 * まず，先の演者から順に，残りに入るだけ止め絵を置く（なるべく誰も省かない）．止め絵も入らない演者は省く．
 * 次に，先の演者から順に，残りに入る絵を，`limit` 体まで動く絵に替える．
 */
export const fitted = (
  sizes: ({ moving: number; still: number } | undefined)[],
  room: number,
  limit: number,
): Fit[] => {
  let left = room
  const fits = sizes.map((size): Fit => {
    if (size === undefined || size.still > left) return 'omitted'
    left -= size.still

    return 'still'
  })
  let free = limit

  return fits.map((fit, i) => {
    const size = sizes[i]
    if (fit === 'omitted' || size === undefined || free <= 0) return fit
    if (size.moving - size.still > left) return fit
    left -= size.moving - size.still
    free -= 1

    return 'moving'
  })
}

const widthOf = (ch: string): number => (ch.charCodeAt(0) > 0xff ? 2 : 1)

/** 文字列の幅（半角1字を1，全角1字を2と数える）． */
export const widthOfText = (text: string): number =>
  [...text].reduce((sum, ch) => sum + widthOf(ch), 0)

const ELLIPSIS = '…' // 一言を切った印

/** 文を1行に詰める． */
export const flat = (text: string): string => text.split(/\s+/).join(' ').trim()

/** 絵の下に書く一言を1行に詰め，幅（`widthOfText` の数え方）に収まらなければ，切った印まで含めて収まるよう切る． */
export const brief = (label: string, width: number): string => {
  const line = flat(label)
  if (widthOfText(line) <= width) return line

  let spent = widthOfText(ELLIPSIS)
  const kept = [...line].filter(ch => (spent += widthOf(ch)) <= width)

  return `${kept.join('')}${ELLIPSIS}`
}

// 眠気の段階が上がるコンテキストのトークン数．決め方は，DESIGN.md の「本体の眠気」が定める．
const SLEEPINESS_EDGES = [100_000, 150_000, 200_000]

/** コンテキストのトークン数から，本体の眠気の段階を決める． */
export const sleepinessOf = (tokens: number | undefined): number =>
  tokens === undefined ? 0 : SLEEPINESS_EDGES.filter(edge => tokens >= edge).length

const MINUTE_MS = 60_000
// キャッシュに書いた分が保たれる長さ．使用量は，書いた量をこの2つの寿命ごとに分けて伝える．
const FIVE_MINUTES_MS = 5 * MINUTE_MS
const ONE_HOUR_MS = 60 * MINUTE_MS

/**
 * 本体の要求1件（`at` に送った）が，キャッシュをいつまで保つか．書いたなら，その寿命（両方に書いたなら
 * 短い方）．読むだけなら，前と同じ長さの寿命を，送った時刻から改めて持つ．使用量が届かないか，どちらもしていなければ，
 * 前のままにする．ただし，切れたとだけ分かっている寿命（`lapsed`．長さは0）は，要求のあとも切れたままかが
 * 分からないので，引き継がない．
 */
export const cached = (was: Cache | null, usage: TurnUsage | null, at: number): Cache | null => {
  const kept = was?.lifetime === 0 ? null : was
  if (usage === null) return kept
  const lifetime =
    (usage.ephemeral_5m_input_tokens ?? 0) > 0
      ? FIVE_MINUTES_MS
      : (usage.ephemeral_1h_input_tokens ?? 0) > 0
        ? ONE_HOUR_MS
        : usage.cache_read_input_tokens > 0
          ? kept?.lifetime
          : undefined

  return lifetime === undefined ? kept : { at, lifetime }
}

/** 切れたとだけ分かっている寿命．長さが分からないので，0とする． */
export const lapsed = (now: number): Cache => ({ at: now, lifetime: 0 })

/** キャッシュが切れるまでの残り（分．切り上げる）．切れていれば0． */
export const minutesLeft = (cache: Cache, now: number): number =>
  Math.max(0, Math.ceil((cache.at + cache.lifetime - now) / MINUTE_MS))

/** 残りの分の表示が次に変わるまでの時間（ms）．切れていれば undefined． */
export const untilNextMinute = (cache: Cache, now: number): number | undefined => {
  const left = cache.at + cache.lifetime - now

  return left <= 0 ? undefined : left % MINUTE_MS || MINUTE_MS
}

/**
 * 役割の場面の名前（名前順．場面の付かない絵は空の名前で，先頭）．`owned` が持つ絵の名前から読む．
 * 数えるのは，眠気の無い演者に出せる絵（分身の絵・本体の段階0の絵・描き分けない絵）がある場面だけ．
 */
const scenesOf = (owned: readonly string[], role: Role, isMain: boolean): string[] => {
  const named = new RegExp(`^(?:main${isMain ? '' : '|sub'})-${role}(?:-([a-z]+))?(?:-0)?$`)

  return [...new Set(owned.flatMap(name => named.exec(name)?.slice(1, 2) ?? []))]
    .map(scene => scene ?? '')
    .sort()
}

/**
 * 演者に出す絵の名前（拡張子を除く）．`owned` は，演者の個体（個体が無ければキャラクター）が持つ絵の名前．
 * 役割の場面を，演者のくじで同じ確率に1つ選ぶ．選んだ場面の中で，分身の絵が無ければ本体の絵で，
 * 眠気の段階の絵が無ければ段階0の絵か描き分けない絵で代える．役割の絵が無ければ「考える」の絵で代える．
 * 眠気は本体だけが持つ．深い眠り（`isDeep`）の間，眠る演者には深い眠りの絵を出し，無ければ眠る絵で代える．
 * 出せる絵が無ければ undefined．
 */
export const pictured = (
  cast: Cast,
  actor: Actor,
  owned: readonly string[],
  isDeep: boolean,
): string | undefined => {
  const isMain = actor.id === MAIN
  const level = isMain ? cast.sleepiness : 0
  const role = shown(cast, actor)
  const of = (played: Role): string[] => {
    const scenes = scenesOf(owned, played, isMain)
    const scene = scenes[Math.min(scenes.length - 1, Math.floor(actor.lot * scenes.length))]
    if (scene === undefined) return []
    const stem = scene === '' ? played : `${played}-${scene}`

    return [...(isMain ? [] : [`sub-${stem}`]), `main-${stem}-${level}`, `main-${stem}-0`, `main-${stem}`]
  }
  const deep = role === 'rest' && isDeep ? [...(isMain ? [] : ['sub-deep']), 'main-deep'] : []

  return [...deep, ...of(role), ...of('think')].find(name => owned.includes(name))
}

/** キャラクターの個体．`leads` は本体になれる個体，`extras` はそれ以外．個体を持たなければ，どちらも空． */
export type Troupe = { leads: readonly string[]; extras: readonly string[] }

/** 0以上1未満の乱数を返す関数． */
export type Draw = () => number

const picked = <T>(items: readonly T[], draw: Draw): T | undefined =>
  items[Math.min(items.length - 1, Math.floor(draw() * items.length))]

/** `names` のうち，`held` に最も少ないもの（同じ数なら，先に並ぶもの）． */
const rarest = (names: readonly string[], held: readonly string[]): string | undefined => {
  const count = (name: string) => held.filter(other => other === name).length

  return names.reduce<string | undefined>(
    (best, name) => (best === undefined || count(name) < count(best) ? name : best),
    undefined,
  )
}

/**
 * 個体をまだ持たない演者に，個体を付ける．持つ個体がこのキャラクターのものでない演者と，本体になれない個体を
 * 持つ本体にも，付け直す．列にいない `leads` からランダムに取り，出払っていれば，`extras` のうち列に最も
 * 少ないものを，並び順に取る（`extras` が無ければ `leads` から同じように取る）．既に付いた個体は変えない．
 */
export const enrolled = (cast: Cast, troupe: Troupe, draw: Draw): Cast => {
  const known = [...troupe.leads, ...troupe.extras]
  const isKept = (actor: Actor) =>
    (actor.id === MAIN ? troupe.leads : known).includes(actor.individual)
  const held = cast.actors.filter(isKept).map(actor => actor.individual)
  const actors = cast.actors.map(actor => {
    if (isKept(actor)) return actor
    const individual =
      picked(troupe.leads.filter(name => !held.includes(name)), draw) ??
      rarest(troupe.extras.length > 0 ? troupe.extras : troupe.leads, held) ??
      ''
    held.push(individual)

    return individual === actor.individual ? actor : { ...actor, individual }
  })

  return actors.every((actor, i) => actor === cast.actors[i]) ? cast : { ...cast, actors }
}

/** 映すキャラクターが替わった：全員の個体を外す（付け直すのは `enrolled`）． */
export const released = (cast: Cast): Cast => ({
  ...cast,
  actors: cast.actors.map(actor => (actor.individual === '' ? actor : { ...actor, individual: '' })),
})

/**
 * ユーザーが次の依頼を送った：本体を，別の個体へ替える．いまの個体と，列にいる分身の個体を除いた `leads` から
 * ランダムに選ぶ．空きが無ければ替えない．終えた分身を列から外したあと（`tidied`）に呼ぶ．
 */
export const swapped = (cast: Cast, troupe: Troupe, draw: Draw): Cast => {
  const held = cast.actors.map(actor => actor.individual)
  const individual = picked(troupe.leads.filter(name => !held.includes(name)), draw)

  return individual === undefined ? cast : altered(cast, MAIN, actor => ({ ...actor, individual }))
}

/**
 * まれな色変わりのうち，くじ `luck`（0以上1未満）に当たるものの位置．`chances` は，色変わりごとの起こる確率
 * （合計は1以下）．くじの上の端から順に，確率の幅ずつを色変わりに充てる．どれにも当たらなければ undefined．
 */
export const rareOf = (chances: readonly number[], luck: number): number | undefined => {
  let edge = 1
  const at = chances.findIndex(chance => luck >= (edge -= chance))

  return at === -1 ? undefined : at
}

/**
 * 状態が `was` から `next` へ進んだ：画面に出す役割が替わった演者と，新しく加わった演者の，場面のくじと
 * まれな色変わりのくじを引き直す（場面，色変わりの順に引く）．役割が続く間は引き直さないので，眠気の段階が
 * 変わっても，場面も色変わりも変わらない．
 */
export const staged = (was: Cast, next: Cast, draw: Draw): Cast => {
  const actors = next.actors.map(actor => {
    const before = was.actors.find(other => other.id === actor.id)

    return before !== undefined && shown(was, before) === shown(next, actor)
      ? actor
      : { ...actor, lot: draw(), luck: draw() }
  })

  return actors.every((actor, i) => actor === next.actors[i]) ? next : { ...next, actors }
}
