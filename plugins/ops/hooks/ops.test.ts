import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, mock, test } from 'claude-code/testing'

const NOW = Date.parse('2026-01-10T12:00:00Z')
const HOUR = 60 * 60 * 1000

/** `ms` の時刻を，見張り役が `remote.log` に書く形（秒まで・時差は `±HH:MM` の形）で書く． */
const at = (ms: number): string => new Date(ms).toISOString().replace(/\.\d{3}Z$/, '+00:00')

/**
 * 区切りを `/` にそろえ，ドライブと末尾の区切りを除く．エンジンは `$.fs` へのパスを手元の絶対パスに
 * 直して渡す（Windows では `/home/u` が `C:\home\u` になる）ので，ドライブを除いて照らす．
 */
const plain = (path: string): string =>
  path
    .replaceAll('\\', '/')
    .replace(/^[A-Za-z]:/, '')
    .replace(/(?<=.)\/$/, '')

/** 見張り役一つのフォルダの中身． */
type Folder = { pid?: string; stopped?: boolean; log?: string }

/**
 * エンジンの代わり：ホームの下に `claude-remote/` があり，`folders` の見張り役を持つ（`hasRoot` が偽なら置き場が無い）．
 * `living` は生きているプロセスの PID で，`isProbeBroken` が真なら生死を調べるコマンドが走らない．
 * 画面に出た行と，走らせたコマンドを集めて返す．
 */
const world = (
  on: On,
  options: {
    platform?: 'linux' | 'windows'
    folders?: Record<string, Folder>
    extraDirs?: readonly string[]
    living?: readonly string[]
    isProbeBroken?: boolean
    hasRoot?: boolean
  },
): { shown: string[]; probes: (readonly string[])[] } => {
  const { platform = 'linux', folders = {}, extraDirs = [], living = [], isProbeBroken = false, hasRoot = true } = options
  const isWindows = platform === 'windows'
  const home = isWindows ? 'C:\\Users\\u' : '/home/u'
  const root = plain(`${home}/claude-remote`)
  const shown: string[] = []
  const probes: (readonly string[])[] = []

  const files: Record<string, string> = {}
  for (const [name, folder] of Object.entries(folders)) {
    if (folder.pid !== undefined) files[`${root}/${name}/pid`] = folder.pid
    if (folder.stopped === true) files[`${root}/${name}/stopped`] = ''
    if (folder.log !== undefined) files[`${root}/${name}/remote.log`] = folder.log
    files[`${root}/${name}/remote.env`] = `NAME=${name}\n`
  }
  const dirs = new Set([...Object.keys(folders), ...extraDirs].map(name => `${root}/${name}`))

  mock.clock(on, { now: NOW })
  mock.env(on, isWindows ? { USERPROFILE: home } : { HOME: home })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.info', () => ({ value: { transcriptPath: '', platform } }))
  on('fs.list', (_, e) => {
    const dir = plain(e.path)
    if (dir === root && hasRoot) {
      return { value: [...dirs].map(path => ({ name: path.slice(root.length + 1), kind: 'dir' as const, size: 0, mtimeMs: 0, isLink: false })) }
    }
    if (!hasRoot || !dirs.has(dir)) throw new Error('fs.list failed: ENOENT')
    const below = Object.entries(files).filter(([path]) => path.startsWith(`${dir}/`))

    return {
      value: below.map(([path, text]) => ({
        name: path.slice(dir.length + 1),
        kind: 'file' as const,
        size: new TextEncoder().encode(text).length,
        mtimeMs: 0,
        isLink: false,
      })),
    }
  })
  on('fs.read', (_, e) => {
    const text = files[plain(e.path)]
    if (text === undefined) throw new Error('fs.read failed: ENOENT')
    const bytes = new TextEncoder().encode(text)
    const offset = e.offset ?? 0

    return { value: new TextDecoder().decode(bytes.slice(offset, offset + (e.length ?? bytes.length))) }
  })
  on('process.run', (_, e) => {
    probes.push(e.argv)
    if (isProbeBroken) return { deny: 'ps が無い' }
    if (isWindows) {
      const rows = ['4', ...living].map(pid => `"proc.exe","${pid}","Console","1","1,000 K"`)

      return { value: { exitCode: 0, stdout: `${rows.join('\r\n')}\r\n`, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    const asked = e.argv.filter((_, i) => e.argv[i - 1] === '-p')
    const alive = asked.filter(pid => living.includes(pid))

    return {
      value: {
        exitCode: alive.length === 0 ? 1 : 0,
        stdout: alive.map(pid => `  ${pid}\n`).join(''),
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false,
      },
    }
  })
  on('ui.log', (_, e) => {
    if (e.to === 'transcript') shown.push(e.text)

    return { value: undefined }
  })

  return { shown, probes }
}

/** セッションを始める． */
const start = ($: Engine): Promise<unknown> => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })

/** 見出しの行． */
const HEAD = 'Remote Control の見張り役'
/** 動くはずのものがあるときに添える行． */
const STOP = '止めるには「rc を止めて」と頼む'

test('動いている見張り役を，見出しの下に1行ずつ並べ，止め方を添える', async ($, on) => {
  const { shown } = world(on, { folders: { 'desk-notes': { pid: '4242\n', log: '' } }, living: ['4242'] })

  await start($)
  expect(shown).toEqual([HEAD, '  • desk-notes — 動作中', STOP])
})

test('見張り役が無ければ何も出さず，remote.env の無いフォルダ（bin/ など）は見張り役に数えない', async ($, on) => {
  const { shown, probes } = world(on, { extraDirs: ['bin', '.cache', 'leftover'] })

  await start($)
  expect(shown).toEqual([])
  expect(probes).toEqual([])
})

test('置き場が無ければ何も出さない', async ($, on) => {
  const { shown } = world(on, { hasRoot: false })

  await start($)
  expect(shown).toEqual([])
})

test('停止中と，止める印が無いのに動いていないものを分けて，名前の順に出す', async ($, on) => {
  const { shown } = world(on, {
    folders: {
      'web-api': { pid: '300' },
      'desk-notes': { pid: '100' },
      paused: { pid: '200', stopped: true },
      crashed: { pid: '400' },
      fresh: {},
    },
    living: ['100', '300'],
  })

  await start($)
  expect(shown).toEqual([
    HEAD,
    '  • crashed — 動いていない',
    '  • desk-notes — 動作中',
    '  • fresh — 動いていない',
    '  • paused — 停止中',
    '  • web-api — 動作中',
    STOP,
  ])
})

test('停止中のものだけでも出し，止め方の代わりに再開の仕方を添える', async ($, on) => {
  const { shown, probes } = world(on, { folders: { paused: { pid: '200', stopped: true } }, living: ['200'] })

  await start($)
  expect(shown).toEqual([HEAD, '  • paused — 停止中', '再開するには「rc を再開して」と頼む'])
  expect(probes).toEqual([])
})

test('直近24時間の起動し直しだけを数えて添え，それより前と他の事象は数えず，0回なら添えない', async ($, on) => {
  const log = [
    `${at(NOW - 30 * HOUR)} start kind=server pid=4100`,
    `${at(NOW - 25 * HOUR)} restart wait=5s`,
    `${at(NOW - 3 * HOUR)} exit ops-exit=1`,
    `${at(NOW - 3 * HOUR)} restart wait=5s`,
    `${at(NOW - 1 * HOUR)} exit ops-exit=1`,
    `${at(NOW - 1 * HOUR)} restart wait=10s`,
    `${at(NOW - 1 * HOUR)} stop reason=stopped`,
    '',
  ].join('\n')
  const { shown } = world(on, {
    folders: { 'desk-notes': { pid: '100', log }, 'web-api': { pid: '300', log: `${at(NOW - HOUR)} start kind=server pid=4300\n` } },
    living: ['100', '300'],
  })

  await start($)
  expect(shown).toEqual([HEAD, '  • desk-notes — 動作中（24時間の起動し直し 2回）', '  • web-api — 動作中', STOP])
})

test('Windows では USERPROFILE の下を見て，tasklist で生死を調べる', async ($, on) => {
  const log = ['2026-01-10T20:00:00+09:00 restart wait=5s', '2026-01-10T10:00:00+09:00 restart wait=5s', ''].join('\n')
  const { shown, probes } = world(on, {
    platform: 'windows',
    folders: { 'desk-notes': { pid: '5150', log }, idle: { pid: '6000' } },
    living: ['5150'],
  })

  await start($)
  expect(probes).toHaveLength(1)
  expect(probes[0]?.[0]).toBe('tasklist')
  // 10時（日本時間）は，基準の時刻（21時）から24時間の窓に入る．
  expect(shown).toEqual([HEAD, '  • desk-notes — 動作中（24時間の起動し直し 2回）', '  • idle — 動いていない', STOP])
})

test('長いログは末尾だけを読み，途中から読んだ先頭の行は数えない', async ($, on) => {
  const old = `${at(NOW - 2 * HOUR)} exit ops-exit=0\n`.repeat(8000)
  const log = `${old}${at(NOW - HOUR)} restart wait=5s\n`
  const { shown } = world(on, { folders: { 'desk-notes': { pid: '100', log } }, living: ['100'] })

  await start($)
  expect(shown).toEqual([HEAD, '  • desk-notes — 動作中（24時間の起動し直し 1回）', STOP])
})

test('生死を調べられなければ，フォルダを正として動作中と見なす', async ($, on) => {
  const { shown } = world(on, { folders: { 'desk-notes': { pid: '100' } }, isProbeBroken: true })

  await start($)
  expect(shown).toEqual([HEAD, '  • desk-notes — 動作中', STOP])
})
