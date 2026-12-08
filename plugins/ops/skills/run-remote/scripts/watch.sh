#!/bin/sh
# 見張り役．~/claude-remote/<名前>/ の設定で claude を tmux のセッション rc-<名前> の中に保ち，
# 終われば待って起動し直す．起動役（start.sh）が立ち上げる．
# 使い方：watch.sh <名前>
# remote.log の行の形は ops の OPS.md の「ログの刻印」が定める．

. "$(dirname "$0")/common.sh"

name=$1
d=$root/$name
session=rc-$name
poll=5          # 生死と正の確認の間隔（秒）
calm=600        # これだけ続けて動いたら，待ちを最短へ戻す（秒）
delay=5         # 起動し直すまでの待ち（秒）．倍々に延ばす
ceiling=300     # 待ちの上限（秒）
keep=7          # 会話ごとの debug ログを残す日数
swept=0         # 古い debug ログを最後に消した時刻（エポック秒）

# remote.log へ1行を足す．<名前>/ が消えていれば何も作らない．
note() {
    [ -d "$d" ] && printf '%s %s\n' "$(stamp)" "$*" >> "$d/remote.log"
} 2> /dev/null

# 10MB を超えたら回し，3世代まで残す．claude が書いていない間に呼ぶ．
rotate() {
    [ -f "$1" ] && [ "$(wc -c < "$1")" -gt 10485760 ] || return 0
    [ -f "$1.1" ] && mv -f "$1.1" "$1.2"
    mv -f "$1" "$1.1"
}

# claude が debug.log の隣に会話ごとに書く debug-*.log のうち，$keep 日書かれていないものを消す．
# 1時間に1度だけ働く．
sweep() {
    now=$(date +%s)
    [ $((now - swept)) -ge 3600 ] || return 0
    swept=$now
    # -mtime +N は「N+1 日以上前」を拾うので，1を引く．
    find "$d" -maxdepth 1 -type f -name 'debug-*.log' -mtime +"$((keep - 1))" -exec rm -f {} + 2> /dev/null
}

# 正の確認：<名前>/remote.env が在り，stopped が無く，作業ディレクトリが在るか．崩れたら reason を置く．
fine() {
    if [ ! -f "$d/remote.env" ]; then reason=removed
    elif [ -e "$d/stopped" ]; then reason=stopped
    elif [ ! -d "$DIR" ]; then reason=dir-gone
    else return 0
    fi
    return 1
}

# 止まる．作業ディレクトリが消えたときは stopped を置き，起動役に立ち上げ直させない．
halt() {
    [ "$reason" = dir-gone ] && : > "$d/stopped"
    note stop "reason=$reason"
    exit 0
}

# pane の状態を「死んだか:終了コード:シグナル」で読む．セッションが無ければ空．
status() {
    tmux display-message -p -t "=$session:" '#{pane_dead}:#{pane_dead_status}:#{pane_dead_signal}' 2> /dev/null
}

# 生きているのに繋がらない状態の検知を足すなら，ここで判定して真を返す．
# 合図にする debug.log の文言は，切断を再現して確かめるまで決めない．
stale() {
    return 1
}

# claude を tmux の中で起動し，終わるか止める理由が出るまで待つ．
serve() {
    claude=$(command -v claude) || { note exit ops-exit=127; return; }
    set -- "$claude"
    if [ "$KIND" = resume ]; then
        set -- "$@" --resume "$SESSION" --remote-control
    else
        set -- "$@" remote-control --name "$NAME"
        [ -n "$SPAWN" ] && set -- "$@" --spawn "$SPAWN"
    fi
    [ -n "$PERMISSION_MODE" ] && set -- "$@" --permission-mode "$PERMISSION_MODE"
    set -- "$@" --debug-file "$d/debug.log"

    tmux kill-session -t "=$session" 2> /dev/null
    # 引数を分けて渡すと，tmux（3.0 以上）はシェルを挟まずに実行する．pane の PID が claude の PID になる．
    pid=$(tmux new-session -d -s "$session" -c "$DIR" -P -F '#{pane_pid}' -- "$@" \; \
        set-window-option -t "=$session:" remain-on-exit on) || { note exit "ops-exit=$?"; return; }
    note start "kind=$KIND" "pid=$pid"

    while :; do
        state=$(status)
        case $state in 1:*) break ;; '') state=1::1 && break ;; esac
        if ! fine || stale; then
            kill "$pid" 2> /dev/null
            n=0
            while [ $n -lt 10 ]; do
                case $(status) in 1:*|'') break ;; esac
                sleep 1
                n=$((n + 1))
            done
            # 10秒で終わらなければ，下の kill-session が SIGHUP で終わらせる．
            state=$(status)
            case $state in 1:*) ;; *) state=1::1 ;; esac
            break
        fi
        sweep
        sleep "$poll"
    done
    tmux kill-session -t "=$session" 2> /dev/null
    # 終了コードもシグナルも読めなければ，セッションを閉じた tmux が送る SIGHUP の 128+1 とみなす．
    code=${state#1:}
    signal=${code#*:}
    code=${code%%:*}
    note exit "ops-exit=${code:-$((128 + ${signal:-1}))}"
}

# 単一起動：pid の見張り役が生きていれば，二つ目は立たない．
[ -n "$name" ] && [ -f "$d/remote.env" ] || exit 0
running "$(cat "$d/pid" 2> /dev/null)" watch.sh && exit 0
echo $$ > "$d/pid"
trap '[ "$(cat "$d/pid" 2> /dev/null)" = $$ ] && rm -f "$d/pid"' EXIT
trap 'tmux kill-session -t "=$session" 2> /dev/null; exit 0' HUP INT TERM

while :; do
    load "$d"
    fine || halt
    rotate "$d/remote.log"
    rotate "$d/debug.log"
    began=$(date +%s)
    serve
    fine || halt
    [ $(($(date +%s) - began)) -lt "$calm" ] || delay=5
    note restart "wait=${delay}s"
    n=0
    while [ $n -lt "$delay" ]; do
        sleep "$poll"
        fine || halt
        n=$((n + poll))
    done
    delay=$((delay * 2))
    [ "$delay" -le "$ceiling" ] || delay=$ceiling
done
