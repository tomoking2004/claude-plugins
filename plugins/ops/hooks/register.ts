// Remote Control の見張り役の様子を，セッションの始まりに見張り役ごとの箇条書きで人の画面へ出し，
// 止め方（全部が停止中なら再開の仕方）を1行添える．
//
// 見張り役は /ops:run-remote が `~/claude-remote/<名前>/` に置く（Windows は `%USERPROFILE%\claude-remote\`）．
// `remote.env` を持つフォルダが見張り役の唯一の正で（`bin/` は持たない），`stopped` が在れば停止中，無ければ
// 動くはずのもの．動くはずのものは，`pid` のプロセスが生きていれば動作中，そうでなければ「動いていない」と
// 分けて出す．
// 見張り役が一つも無ければ何も出さない．詳しい様子は /ops:check-job が答える．
//
// 出すのは，会話の流れに残る薄い数行で，モデルには送らない．数秒で消える toast は始まりの慌ただしさに紛れ，
// 常に出ている帯やステータスラインは，見張り役が落ち着いている大半の時間に場所を取るので，どちらも採らない．
// `$.ui.log` は1回を1行として呼んだ順に出す約束で，改行を含む文の描き方は約束しないので，行ごとに呼ぶ．
// VS Code などの画面は文を書式でなく素の文字として描くので，Markdown の記号は入れず，記号と字下げだけで整える．
// 起動し直しの回数は，`remote.log` の `restart` の行のうち直近24時間のものを数える．「前回の知らせから」を
// 印のファイルで持つと，見張り役が立て直すたびに取り戻すセッションや並行するセッションが印を進め，
// 人が見る前に数が消える．時間の窓で数えれば，何も書かずに済む．

import type { EngineInterface, Register } from 'claude-code'

/** 見張り役の置き場（ホームの直下）． */
const ROOT = 'claude-remote'
/** 起動し直しを数える窓（時間）． */
const WINDOW_HOURS = 24
/** `remote.log` の末尾から読む量（バイト）．24時間に書く行は，最も速く起動し直し続けても 100KB ほどで，これに収まる． */
const TAIL_BYTES = 256 * 1024
/** 生きているかを調べるコマンドを待つ時間（ミリ秒）． */
const PROBE_MS = 10_000

/** 見張り役の様子． */
type State = 'running' | 'stopped' | 'down'
/** 様子の呼び名． */
const LABEL: Record<State, string> = { running: '動作中', stopped: '停止中', down: '動いていない' }

/** 見張り役一つ．`restarts` は窓の中の起動し直しの回数． */
type Watcher = { name: string; state: State; restarts: number }

/** 調べたままの見張り役．`pid` は停止中でなく，`pid` のファイルが読めたときだけ持つ． */
type Found = { name: string; isStopped: boolean; pid?: string; restarts: number }

/** `dir` の下の `name` のパス．`dir` が区切りで終わるときは区切りを重ねない． */
const join = (dir: string, name: string, sep: string): string =>
  dir.endsWith(sep) ? `${dir}${name}` : `${dir}${sep}${name}`

/** ログの `since` 以後の `restart` の行を数える．`isCut` なら，途中から読んだ先頭の行を除く．時刻の読めない行は数えない． */
const countRestarts = (log: string, since: number, isCut: boolean): number => {
  const lines = log.split(/\r?\n/)

  return (isCut ? lines.slice(1) : lines).filter(line => {
    const [time = '', event] = line.trim().split(/\s+/)

    return event === 'restart' && Date.parse(time) >= since
  }).length
}

/** 見張り役の置き場と，そのパスの区切りと，Windows か．ホームが分からなければ undefined． */
const place = async ($: EngineInterface): Promise<{ root: string; sep: string; isWindows: boolean } | undefined> => {
  const isWindows = (await $.session.info()).platform === 'windows'
  const home = isWindows ? await $.env.get('USERPROFILE') : await $.env.get('HOME')
  if (home === undefined || home === '') return undefined
  const sep = isWindows ? '\\' : '/'

  return { root: join(home, ROOT, sep), sep, isWindows }
}

/** 置き場のフォルダ一つを調べる．`remote.env` が無ければ見張り役でなく，undefined． */
const inspect = async ($: EngineInterface, dir: string, name: string, sep: string, since: number): Promise<Found | undefined> => {
  const entries = await $.fs.list(dir).catch(() => [])
  const file = (one: string): { size: number } | undefined => entries.find(entry => entry.name === one && entry.kind === 'file')
  if (file('remote.env') === undefined) return undefined
  const isStopped = entries.some(entry => entry.name === 'stopped')

  const pidText = isStopped || file('pid') === undefined ? undefined : await $.fs.read(join(dir, 'pid', sep)).catch(() => undefined)
  const pid = pidText === undefined ? undefined : /\d+/.exec(String(pidText))?.[0]

  const size = file('remote.log')?.size ?? 0
  const offset = Math.max(0, size - TAIL_BYTES)
  const log = size === 0 ? '' : await $.fs.read(join(dir, 'remote.log', sep), { offset, length: size - offset }).catch(() => '')

  return { name, isStopped, pid, restarts: countRestarts(String(log), since, offset > 0) }
}

/** `pids` のうち生きているもの．調べられなければ undefined． */
const living = async ($: EngineInterface, pids: readonly string[], isWindows: boolean): Promise<Set<string> | undefined> => {
  if (pids.length === 0) return new Set()

  if (isWindows) {
    const ran = await $.process.run(['tasklist', '/FO', 'CSV', '/NH'], { timeoutMs: PROBE_MS }).catch(() => undefined)
    if (ran === undefined || ran.exitCode !== 0) return undefined

    return new Set([...ran.stdout.matchAll(/^"[^"]*","(\d+)"/gm)].map(match => match[1] ?? ''))
  }

  // 一つも生きていなければ，ps は何も書かずに 1 で終わる．
  const ran = await $.process
    .run(['ps', '-o', 'pid=', ...pids.flatMap(pid => ['-p', pid])], { timeoutMs: PROBE_MS })
    .catch(() => undefined)
  if (ran === undefined || (ran.exitCode !== 0 && ran.stderr.trim() !== '')) return undefined

  return new Set(ran.stdout.split(/\s+/).filter(pid => pid !== ''))
}

/** 置き場の見張り役を，名前の順に調べる．置き場が無ければ空． */
const survey = async ($: EngineInterface): Promise<Watcher[]> => {
  const at = await place($)
  if (at === undefined) return []

  const entries = await $.fs.list(at.root).catch(() => [])
  const names = entries
    .filter(entry => entry.kind === 'dir')
    .map(entry => entry.name)
    .sort()

  const since = (await $.clock.now()) - WINDOW_HOURS * 60 * 60 * 1000
  const inspected = await Promise.all(names.map(name => inspect($, join(at.root, name, at.sep), name, at.sep, since)))
  const found = inspected.filter(one => one !== undefined)
  if (found.length === 0) return []
  const alive = await living($, found.flatMap(one => (one.pid === undefined ? [] : [one.pid])), at.isWindows)

  return found.map(({ name, isStopped, pid, restarts }) => {
    // 生きているかを調べられなければ，フォルダを正として，`pid` の読めたものを動作中と見なす．
    const isAlive = pid !== undefined && (alive === undefined || alive.has(pid))
    const state: State = isStopped ? 'stopped' : isAlive ? 'running' : 'down'

    return { name, state, restarts }
  })
}

/**
 * 画面に出す行：見出し，見張り役ごとの行（`watchers` の順），添える頼み方．見張り役が無ければ空．
 * 頼み方は，動くはずのものが一つでもあれば止め方，全部が停止中なら再開の仕方．
 */
const describe = (watchers: readonly Watcher[]): string[] => {
  if (watchers.length === 0) return []

  const rows = watchers.map(({ name, state, restarts }) => {
    const restarted = restarts === 0 ? '' : `（${WINDOW_HOURS}時間の起動し直し ${restarts}回）`

    return `  • ${name} — ${LABEL[state]}${restarted}`
  })
  const isAllStopped = watchers.every(one => one.state === 'stopped')
  const ask = isAllStopped ? '再開するには「rc を再開して」と頼む' : '止めるには「rc を止めて」と頼む'

  return ['Remote Control の見張り役', ...rows, ask]
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    const lines = await survey($)
      .then(describe)
      .catch((no: unknown) => {
        $.ui.log(`見張り役を調べられなかった：${String(no)}`, { to: 'debug' })

        return []
      })
    for (const line of lines) $.ui.log(line)

    return started
  })
}
