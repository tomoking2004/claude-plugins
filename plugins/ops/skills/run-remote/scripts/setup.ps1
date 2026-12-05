# run-remote の導入と撤去．/ops:run-remote が呼ぶ．
# 使い方：setup.ps1 install | kick | uninstall | release <名前> <PID>
#   install    起動役と見張り役を ~\claude-remote\bin\ へ写し，起動役をタスクスケジューラに登録する
#   kick       タスクスケジューラを通して起動役を起こす（動いていれば何もしない）
#   uninstall  見張り役をすべて止めて消し，登録を外して ~\claude-remote\ を消す
#   release    <PID> のプロセスが終わるのを待ち，<名前>\stopped を消して起動役を起こす

param([string]$Action, [string]$Name, [int]$ProcessId)

. (Join-Path $PSScriptRoot 'common.ps1')

# 失敗を終了コード 1 で返す（既定のままでは，コマンドレットが失敗しても 0 で終わる）．
$ErrorActionPreference = 'Stop'

function Exit-Usage {
    [Console]::Error.WriteLine('使い方：setup.ps1 install | kick | uninstall | release <名前> <PID>')
    exit 2
}

function Install-Remote {
    New-Item -ItemType Directory -Force -Path $bin | Out-Null
    foreach ($f in 'common.ps1', 'start.ps1', 'watch.ps1') {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $f) -Destination (Join-Path $bin $f) -Force
    }
    # 見張り役の窓を人の画面に出すため，ログオン時に，そのユーザーの対話の形で走らせる．
    # 再起動のあとは，ログオンするまで立ち上がらない．
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$(Join-Path $bin 'start.ps1')`""
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Description 'Claude Code Remote Control starter (see %USERPROFILE%\claude-remote\README.txt)' -Force | Out-Null
}

function Start-Remote {
    Start-ScheduledTask -TaskName $task
}

function Uninstall-Remote {
    if (-not (Test-Path -LiteralPath $root)) { return }
    $ids = @()
    foreach ($folder in Get-ChildItem -LiteralPath $root -Directory | Where-Object Name -ne 'bin') {
        $ids += Read-Text (Join-Path $folder.FullName 'pid')
        # 使われていて消せないファイルは，見張り役が止まったあと，最後にまとめて消す．
        Remove-Item -LiteralPath $folder.FullName -Recurse -Force -ErrorAction SilentlyContinue
    }
    # 見張り役は，フォルダが消えてから30秒以内に claude を終わらせて止まる．
    for ($n = 0; $n -lt 45 -and @($ids | Where-Object { Test-Running $_ 'watch.ps1' }).Count; $n += 3) {
        Start-Sleep -Seconds 3
    }
    foreach ($id in $ids) {
        # 標準エラーは cmd の中で標準出力へ合わせて捨てる（PowerShell 5.1 は，Stop の下で native の標準エラーを例外にする）．
        if (Test-Running $id 'watch.ps1') { $null = & cmd.exe /c "taskkill.exe /T /F /PID $id 2>&1" }
    }
    $registered = Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    if ($registered) {
        if ($registered.State -eq 'Running') { Stop-ScheduledTask -TaskName $task }
        Unregister-ScheduledTask -TaskName $task -Confirm:$false
    }
    Remove-Item -LiteralPath $root -Recurse -Force
}

function Undo-Stop {
    if (-not $Name -or -not $ProcessId) { Exit-Usage }
    while (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 5 }
    Remove-Item -LiteralPath (Join-Path (Join-Path $root $Name) 'stopped') -Force -ErrorAction SilentlyContinue
    Start-Remote
}

switch ($Action) {
    'install' { Install-Remote }
    'kick' { Start-Remote }
    'uninstall' { Uninstall-Remote }
    'release' { Undo-Stop }
    default { Exit-Usage }
}
