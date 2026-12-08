# 見張り役．~/claude-remote/<名前>/ の設定で claude を題名 rc-<名前> の隠した窓の中に保ち，
# 終われば待って起動し直す．生きたまま繋がらない claude は終わらせる．
# 起動役（start.ps1）が立ち上げる．窓は setup.ps1 の show・hide で出し入れする．
# 使い方：watch.ps1 <名前>
# remote.log の行の形は ops の OPS.md の「ログの刻印」が定める．

param([string]$Name)

. (Join-Path $PSScriptRoot 'common.ps1')

if (-not $Name) { exit 0 }
$d = Join-Path $root $Name
$pidFile = Join-Path $d 'pid'
$debugLog = Join-Path $d 'debug.log'
$poll = 5        # 生死と正の確認の間隔（秒）
$calm = 600      # これだけ続けて動いたら，待ちを最短へ戻す（秒）
$delay = 5       # 起動し直すまでの待ち（秒）．倍々に延ばす
$ceiling = 300   # 待ちの上限（秒）
$keep = 7        # 会話ごとの debug ログを残す日数
$swept = [datetime]::MinValue  # 古い debug ログを最後に消した時刻
$probe = 60      # 繋がらない状態を調べる間隔（秒）
$span = 1200     # この間に切断の印が $signs 回増えたら，繋がらないとみなす（秒）
$signs = 3
$settle = 60     # 最後の印からこれだけ待つ——復帰の行が続くかもしれない（秒）

# remote.log へ1行を足す．<名前>\ が消えていれば何も作らない．
function Add-Note([string]$text) {
    if (Test-Path -LiteralPath $d -PathType Container) {
        try { [IO.File]::AppendAllText((Join-Path $d 'remote.log'), "$(Get-Stamp) $text`n", $utf8) } catch { }
    }
}

# 10MB を超えたら回し，3世代まで残す．claude が書いていない間に呼ぶ．
function Limit-Log([string]$path) {
    $file = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
    if (-not $file -or $file.Length -le 10MB) { return }
    if (Test-Path -LiteralPath "$path.1") { Move-Item -LiteralPath "$path.1" -Destination "$path.2" -Force }
    Move-Item -LiteralPath $path -Destination "$path.1" -Force
}

# claude が debug.log の隣に会話ごとに書く debug-*.log のうち，$keep 日書かれていないものを消す．
# 1時間に1度だけ働く．
function Clear-Old {
    if (((Get-Date) - $script:swept).TotalHours -lt 1) { return }
    $script:swept = Get-Date
    Get-ChildItem -LiteralPath $d -Filter 'debug-*.log' -File -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -lt $script:swept.AddDays(-$keep) } |
        Remove-Item -Force -ErrorAction SilentlyContinue
}

# 正の確認：<名前>\remote.env が在り，stopped が無く，作業ディレクトリが在るか．崩れたら理由を返す．
function Get-Reason {
    if (-not (Test-Path -LiteralPath (Join-Path $d 'remote.env') -PathType Leaf)) { return 'removed' }
    if (Test-Path -LiteralPath (Join-Path $d 'stopped')) { return 'stopped' }
    if (-not $conf.DIR -or -not (Test-Path -LiteralPath $conf.DIR -PathType Container)) { return 'dir-gone' }
    ''
}

# 止まる．作業ディレクトリが消えたときは stopped を置き，起動役に立ち上げ直させない．
function Stop-Watch([string]$reason) {
    if ($reason -eq 'dir-gone') { [IO.File]::WriteAllText((Join-Path $d 'stopped'), '') }
    Add-Note "stop reason=$reason"
    if ((Read-Text $pidFile) -eq "$PID") { Remove-Item -LiteralPath $pidFile -Force }
    exit 0
}

# 今の claude が debug.log に書いた分のうち，最後の接続の印より後にある切断の印を数える．
# 黙って止まる切断の間，claude は終わらず，再試行のたびに切断の印を1行書く（約5分おき）．
# 繋がると接続の印を書く．文言は Claude Code 2.1.337 のもの．読むのは末尾の 256KB までに留める．
function Measure-Sign {
    $n = 0
    try {
        $stream = [IO.File]::Open($debugLog, 'Open', 'Read', 'ReadWrite, Delete')
        try {
            $null = $stream.Seek([Math]::Max($script:debugFrom, $stream.Length - 256KB), 'Begin')
            $reader = New-Object IO.StreamReader($stream, $utf8)
            while ($null -ne ($line = $reader.ReadLine())) {
                if ($line -cmatch 'work/poll -> 2|\[bridge:poll\] Reconnected|\[bridge:init\] Registered') { $n = 0 }
                elseif ($line -cmatch '\[bridge:work\] Detected system sleep') { $n++ }
            }
        } finally { $stream.Dispose() }
    } catch { }
    $n
}

# 生きているのに繋がらないか．切断の印が，接続の印を挟まずに $span 秒の間に $signs 回増え，
# 最後に増えてから $settle 秒たっていれば真．本物のスリープからの復帰でも印は出うるので，1回では動かない．
# 調べの間があいたら（マシンが眠っていた），数え直す——起きた claude が繋がる前に終わらせない．
function Test-Stale {
    $now = [datetime]::UtcNow
    $gap = ($now - $script:probed).TotalSeconds
    if ($gap -lt $probe) { return $false }
    $script:probed = $now
    $n = Measure-Sign
    if ($n -lt $script:seen -or $gap -ge 2 * $probe) { $script:rises = @() }
    if ($n -gt 0 -and $n -ne $script:seen) { $script:rises += $now }
    $script:seen = $n
    $script:rises = @($script:rises | Where-Object { ($now - $_).TotalSeconds -le $span })
    $script:rises.Count -ge $signs -and ($now - $script:rises[-1]).TotalSeconds -ge $settle
}

function Format-Literal([string]$s) { "'" + $s.Replace("'", "''") + "'" }

# claude を窓の中で起動し，終わるか止める理由が出るまで待つ．
function Invoke-Claude {
    $claude = Get-Command claude -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $claude) { Add-Note 'exit ops-exit=127'; return }
    $argv = New-Object System.Collections.Generic.List[string]
    if ($conf.KIND -eq 'resume') {
        $argv.AddRange([string[]]@('--resume', $conf.SESSION, '--remote-control'))
    } else {
        $argv.AddRange([string[]]@('remote-control', '--name', $conf.NAME))
        if ($conf.SPAWN) { $argv.AddRange([string[]]@('--spawn', $conf.SPAWN)) }
    }
    if ($conf.PERMISSION_MODE) { $argv.AddRange([string[]]@('--permission-mode', $conf.PERMISSION_MODE)) }
    $argv.AddRange([string[]]@('--debug-file', $debugLog))
    # 検知の状態を初めに戻す．debug.log の今の末尾から先が，これから起動する claude の分になる．
    $file = Get-Item -LiteralPath $debugLog -ErrorAction SilentlyContinue
    $script:debugFrom = if ($file) { $file.Length } else { 0 }
    $script:probed = [datetime]::UtcNow
    $script:seen = 0
    $script:rises = @()

    # setup.ps1 が窓を題名 rc-<名前> で探すので，claude には題名を書き換えさせない．
    # 隠して起動した窓は Windows Terminal に渡らず，素のコンソールの窓になる．
    $inner = @(
        "`$Host.UI.RawUI.WindowTitle = $(Format-Literal "rc-$Name")"
        "`$env:CLAUDE_CODE_DISABLE_TERMINAL_TITLE = '1'"
        "& $(Format-Literal $claude.Source) $(($argv | ForEach-Object { Format-Literal $_ }) -join ' ')"
        'exit $LASTEXITCODE'
    ) -join "`n"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($inner))
    $shell = Start-Process powershell.exe -PassThru -WindowStyle Hidden -WorkingDirectory $conf.DIR `
        -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $encoded
    $null = $shell.Handle  # 終了コードを後で読むために，ハンドルを今つかむ

    # 窓の中の claude の PID（claude.cmd なら，それを包む cmd の PID）．
    $claudeId = $null
    for ($i = 0; $i -lt 20 -and -not $claudeId -and -not $shell.HasExited; $i++) {
        Start-Sleep -Milliseconds 500
        $claudeId = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($shell.Id)" |
            Where-Object Name -ne 'conhost.exe' | Select-Object -First 1 -ExpandProperty ProcessId
    }
    if (-not $claudeId) { $claudeId = $shell.Id }
    Add-Note "start kind=$($conf.KIND) pid=$claudeId"

    while (-not $shell.WaitForExit($poll * 1000)) {
        $reason = Get-Reason
        $stale = -not $reason -and (Test-Stale)
        if ($stale) { Add-Note "stale signs=$script:seen" }
        if ($reason -or $stale) {
            & taskkill.exe /T /F /PID $claudeId 2>&1 | Out-Null
            if (-not $shell.WaitForExit(10000)) { & taskkill.exe /T /F /PID $shell.Id 2>&1 | Out-Null; $shell.WaitForExit() }
            break
        }
        Clear-Old
    }
    Add-Note "exit ops-exit=$($shell.ExitCode)"
}

# 単一起動：pid の見張り役が生きていれば，二つ目は立たない．
if (-not (Read-Remote $d)) { exit 0 }
if (Test-Running (Read-Text $pidFile) 'watch.ps1') { exit 0 }
[IO.File]::WriteAllText($pidFile, "$PID")

while ($true) {
    $conf = Read-Remote $d
    $reason = Get-Reason
    if ($reason) { Stop-Watch $reason }
    Limit-Log (Join-Path $d 'remote.log')
    Limit-Log $debugLog
    $began = Get-Date
    Invoke-Claude
    $reason = Get-Reason
    if ($reason) { Stop-Watch $reason }
    if (((Get-Date) - $began).TotalSeconds -ge $calm) { $delay = 5 }
    Add-Note "restart wait=${delay}s"
    for ($n = 0; $n -lt $delay; $n += $poll) {
        Start-Sleep -Seconds $poll
        $reason = Get-Reason
        if ($reason) { Stop-Watch $reason }
    }
    $delay = [Math]::Min($delay * 2, $ceiling)
}
