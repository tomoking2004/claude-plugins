# 起動役（start.ps1）・見張り役（watch.ps1）・導入（setup.ps1）が共有する決まり．
# どの窓も人の画面に出さない：起動役と見張り役は窓を持たず，claude の窓は隠して起動する．
# ドットで読み込んで使う．Windows PowerShell 5.1 で動く書き方に留める．

$root = Join-Path $env:USERPROFILE 'claude-remote'
$bin = Join-Path $root 'bin'
$task = 'claude-remote'
$utf8 = New-Object System.Text.UTF8Encoding $false

# ISO 8601 の時刻（時差は +09:00 の形）．
function Get-Stamp {
    (Get-Date).ToString('yyyy-MM-ddTHH:mm:sszzz', [Globalization.CultureInfo]::InvariantCulture)
}

# 小さなテキストファイルの中身．無ければ空．
function Read-Text([string]$path) {
    if (Test-Path -LiteralPath $path -PathType Leaf) { [IO.File]::ReadAllText($path).Trim() } else { '' }
}

# <名前>\remote.env を読む．KEY=VALUE の行だけを拾う．無ければ $null．
function Read-Remote([string]$dir) {
    $path = Join-Path $dir 'remote.env'
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $null }
    $conf = @{ DIR = ''; NAME = ''; SPAWN = ''; PERMISSION_MODE = ''; KIND = ''; SESSION = '' }
    foreach ($line in [IO.File]::ReadAllLines($path)) {
        $i = $line.IndexOf('=')
        if ($i -gt 0 -and $conf.ContainsKey($line.Substring(0, $i))) { $conf[$line.Substring(0, $i)] = $line.Substring($i + 1) }
    }
    if (-not $conf.NAME) { $conf.NAME = Split-Path -Leaf $dir }
    if (-not $conf.KIND) { $conf.KIND = 'server' }
    $conf
}

# 見張り役の持ち場．同じ持ち場を二つの見張り役に持たせない
# （同じディレクトリで server が二つ動くと，セッションを取り戻せなくなる）．
function Get-Seat($conf) {
    if ($conf.KIND -eq 'resume') { "resume:$($conf.SESSION)" } else { "server:$($conf.DIR)" }
}

# PID が生きていて，そのコマンドラインに $script を含むか（PID は使い回されるため）．
function Test-Running([string]$id, [string]$script) {
    if ($id -notmatch '^\d+$') { return $false }
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$id" -ErrorAction SilentlyContinue
    [bool]($p -and $p.CommandLine -like "*$script*")
}

# 窓を持たずに PowerShell のスクリプトを走らせる，conhost.exe への引数．
# powershell.exe の -WindowStyle Hidden は，既定の端末が Windows Terminal だと窓が残る．
# 残った窓を閉じるとスクリプトも終わるので，窓を作らない conhost.exe --headless に端末の役をさせる．
function Format-HeadlessArgument([string]$script, [string[]]$rest = @()) {
    (@('--headless', 'powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$script`"") + $rest) -join ' '
}

# 窓を持たずに PowerShell のスクリプトを立ち上げる．
function Start-Headless([string]$script, [string[]]$rest) {
    Start-Process conhost.exe -WindowStyle Hidden -ArgumentList (Format-HeadlessArgument $script $rest)
}
