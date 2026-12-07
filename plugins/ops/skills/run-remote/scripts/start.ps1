# 起動役．ログオン時に立ち上がり，30秒ごとに ~/claude-remote/*/ を数えて，
# 止められていない見張り役を立ち上げ，状態が変わるたびと止まるときに README.txt を書き直す．
# 見張り役が一つも動いておらず，立ち上げるものも無ければ終わる．
# タスクスケジューラが一つだけ立てる．直に走らせず，setup.ps1 kick で起こす．

. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Path -LiteralPath $bin -PathType Container)) { exit 0 }
$pidFile = Join-Path $bin 'start.pid'
if (Test-Running (Read-Text $pidFile) 'start.ps1') { exit 0 }
[IO.File]::WriteAllText($pidFile, "$PID")

function Format-Readme([string]$starter, [string[]]$rows) {
    if (-not $rows) { $rows = @('  （無い）') }
    @(
        'claude-remote'
        ''
        'Claude Code の Remote Control を保つ見張り役の置き場．見張り役は，作業ディレクトリで'
        'claude remote-control（引き継いだ会話なら claude --resume）を隠した窓の中で動かし続け，'
        '終われば待って起動し直す．'
        ''
        'この説明が述べるのは，起動役が最後に書いた時点の状態である．起動役は，状態が変わるたびと，'
        '自分が止まるときに書き直す．強制終了などで書き直せずに終わると，古い状態が残る．'
        "  書いた時刻  $(Get-Stamp)"
        "  起動役      $starter"
        ''
        '見張り役'
        $rows
        ''
        'OS への登録'
        "  タスクスケジューラのタスク $task（taskschd.msc の「タスク スケジューラ ライブラリ」）"
        '  ログオン時に，起動役 bin\start.ps1 を立ち上げる．再起動のあとは，ログオンするまで立ち上がらない．'
        ''
        '扱い方'
        '  覗く        Claude Code に「rc の窓を見せて」と頼む．しまうときは「rc の窓を隠して」と頼む．'
        '              窓を閉じると claude は終わるが，見張り役が起動し直す．'
        '  止める      <名前>\ に stopped という空のファイルを置く．30秒以内に止まり，ログオン時にも立ち上がらない．'
        '  再開する    Claude Code に「rc を再開して」と頼む（stopped を消すだけでも，次のログオン時に立ち上がる）．'
        '  消す        <名前>\ を消す．30秒以内に止まり，以後は立ち上がらない．'
        '  すべて消す  Claude Code に「rc の見張り役をすべて撤去して」と頼む．OS への登録も外す．'
        '  記録        <名前>\remote.log が見張り役の記録，<名前>\debug.log が claude の記録．'
    ) -join "`r`n"
}

# 見張り役を数え，README.txt の行（Rows）と動いている数（Count）を返す．
# $launch が真なら，止められていない見張り役を立ち上げる．
function Get-Watchers([bool]$launch) {
    $limit = 3
    $raw = Read-Text (Join-Path $bin 'limit')
    if ($raw -match '^\d+$') { $limit = [int]$raw }
    $folders = @(Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -ne 'bin' -and (Read-Remote $_.FullName) } | Sort-Object Name)

    # 動いている見張り役を先に数え，その持ち場を押さえる．
    $alive = @{}
    $taken = New-Object System.Collections.Generic.List[string]
    foreach ($folder in $folders) {
        if (Test-Running (Read-Text (Join-Path $folder.FullName 'pid')) 'watch.ps1') {
            $alive[$folder.Name] = $true
            $taken.Add((Get-Seat (Read-Remote $folder.FullName)))
        }
    }
    $count = $alive.Count

    $rows = foreach ($folder in $folders) {
        $conf = Read-Remote $folder.FullName
        $seat = Get-Seat $conf
        if ($alive[$folder.Name]) {
            $state = '動作中'
        } elseif (Test-Path -LiteralPath (Join-Path $folder.FullName 'stopped')) {
            $state = '停止中'
        } elseif ($folder.Name -notmatch '^[A-Za-z0-9_-]+$') {
            $state = '名前に使えない字がある（英数字・-・_ だけにする）'
        } elseif ($taken -contains $seat) {
            $state = '待機中（同じ持ち場の見張り役が動いている）'
        } elseif ($count -ge $limit) {
            $state = "待機中（数の上限 $limit に達している）"
        } elseif ($launch) {
            Start-Headless (Join-Path $bin 'watch.ps1') @($folder.Name)
            $count++
            $taken.Add($seat)
            $state = '動作中'
        } else {
            $state = '動いていない'
        }
        "  $($folder.Name)  $state"
        "    作業ディレクトリ：$($conf.DIR)"
        "    種類：$($conf.KIND)$(if ($conf.SESSION) { "（会話 $($conf.SESSION)）" })"
    }
    @{ Rows = @($rows); Count = $count }
}

# README.txt を，述べる状態が前に書いたものから変わったときだけ書き直す．
$written = $null
function Write-Readme([string]$starter, [string[]]$rows) {
    $state = (@($starter) + $rows) -join "`n"
    if (-not (Test-Path -LiteralPath $bin -PathType Container) -or $state -ceq $script:written) { return }
    [IO.File]::WriteAllText((Join-Path $root 'README.txt'), "$(Format-Readme $starter $rows)`r`n", $utf8)
    $script:written = $state
}

try {
    while (Test-Path -LiteralPath $bin -PathType Container) {
        $seen = Get-Watchers $true
        Write-Readme '動作中' $seen.Rows
        if ($seen.Count -eq 0) { break }
        Start-Sleep -Seconds 30
    }
} finally {
    if ((Read-Text $pidFile) -eq "$PID") { Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue }
    Write-Readme '止まっている（ログオン時か，Claude Code に「rc を再開して」と頼んだときに立ち上がる）' (Get-Watchers $false).Rows
}
