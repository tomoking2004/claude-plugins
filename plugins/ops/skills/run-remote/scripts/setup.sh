#!/bin/sh
# run-remote の導入と撤去．/ops:run-remote が呼ぶ．
# 使い方：setup.sh install | kick | uninstall | release <名前> <PID> | show <名前> | hide <名前>
#   install    起動役と見張り役を ~/claude-remote/bin/ へ写し，起動役を OS に登録する
#   kick       OS の仕組みを通して起動役を起こす（動いていれば何もしない）
#   uninstall  見張り役をすべて止めて消し，登録を外して ~/claude-remote/ を消す
#   release    <PID> のプロセスが終わるのを待ち，<名前>/stopped を消して起動役を起こす
#   show       見張り役 <名前> の claude を覗くコマンドを示す（tmux は，人の端末からしか覗けない）
#   hide       見張り役 <名前> の claude を覗いている端末をすべて離す

here=$(cd "$(dirname "$0")" && pwd)
. "$here/common.sh"
uid=$(id -u)

# 動いている版を壊さないよう，写してから名前を付け替える（sh はスクリプトを読みながら実行する）．
copy() {
    mkdir -p "$bin" || exit 1
    for f in common.sh start.sh watch.sh; do
        cp "$here/$f" "$bin/$f.new" && mv -f "$bin/$f.new" "$bin/$f" || exit 1
    done
}

xml() {
    printf '%s' "$1" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'
}

install() {
    copy
    case $(manager) in
        systemd)
            mkdir -p "${unit%/*}"
            # KillMode=process：起動役が終わっても，見張り役が立てた tmux とその中のジョブを巻き込まない．
            cat > "$unit" << EOF
[Unit]
Description=Claude Code Remote Control starter (see ~/claude-remote/README.txt)

[Service]
ExecStart=/bin/sh %h/claude-remote/bin/start.sh
Restart=on-failure
RestartSec=30
KillMode=process
Environment="PATH=$(printf '%s' "$PATH" | sed 's/%/%%/g')"

[Install]
WantedBy=default.target
EOF
            systemctl --user daemon-reload && systemctl --user enable claude-remote.service
            ;;
        launchd)
            mkdir -p "${plist%/*}"
            cat > "$plist" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>claude-remote</string>
    <key>ProgramArguments</key>
    <array><string>/bin/sh</string><string>$(xml "$bin/start.sh")</string></array>
    <key>EnvironmentVariables</key>
    <dict><key>PATH</key><string>$(xml "$PATH")</string></dict>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
</dict>
</plist>
EOF
            launchctl bootout "gui/$uid/claude-remote" 2> /dev/null
            launchctl bootstrap "gui/$uid" "$plist"
            ;;
        cron)
            # cron の行では % が改行を表すので逃がす．
            line="@reboot PATH='$PATH' /bin/sh '$bin/start.sh' > /dev/null 2>&1 # claude-remote"
            { crontab -l 2> /dev/null | grep -v '# claude-remote$'; echo "$line" | sed 's/%/\\%/g'; } | crontab -
            ;;
    esac
}

kick() {
    case $(manager) in
        systemd) systemctl --user start claude-remote.service ;;
        launchd) launchctl kickstart "gui/$uid/claude-remote" ;;
        cron) nohup /bin/sh "$bin/start.sh" > /dev/null 2>&1 & ;;
    esac
}

uninstall() {
    # ~/claude-remote/ が先に消えていても，登録は外す（フォルダが無ければ，下の for は `[ -e ]` で何も拾わない）．
    pids= names=
    for d in "$root"/*/; do
        d=${d%/}
        name=${d##*/}
        [ "$name" != bin ] && [ -e "$d" ] || continue
        pids="$pids $(cat "$d/pid" 2> /dev/null)"
        names="$names $name"
        rm -rf "$d"
    done
    # 見張り役は，フォルダが消えてから30秒以内に claude を終わらせて止まる．
    n=0
    while [ $n -lt 45 ]; do
        alive=
        for p in $pids; do running "$p" watch.sh && alive=1; done
        [ -n "$alive" ] || break
        sleep 3
        n=$((n + 3))
    done
    for name in $names; do tmux kill-session -t "=rc-$name" 2> /dev/null; done
    case $(manager) in
        systemd)
            systemctl --user disable --now claude-remote.service
            rm -f "$unit"
            systemctl --user daemon-reload
            ;;
        launchd)
            launchctl bootout "gui/$uid/claude-remote"
            rm -f "$plist"
            ;;
        cron)
            crontab -l 2> /dev/null | grep -v '# claude-remote$' | crontab -
            ;;
    esac
    rm -rf "$root"
}

usage() {
    echo "使い方：setup.sh install | kick | uninstall | release <名前> <PID> | show <名前> | hide <名前>" >&2
    exit 2
}

release() {
    [ -n "$1" ] && [ -n "$2" ] || usage
    while kill -0 "$2" 2> /dev/null; do sleep 5; done
    rm -f "$root/$1/stopped"
    # 終わりかけの起動役が残っていると，起こしても無視される．終わりきるのを待って，もう一度起こす．
    kick
    sleep 10
    kick
}

# 見張り役 <名前> の tmux のセッションが在るかを確かめる．無ければ断って終わる．
session() {
    [ -n "$1" ] || usage
    tmux has-session -t "=rc-$1" 2> /dev/null && return
    echo "rc-$1 のセッションが無い（claude が動いていないか，起動し直しの待ちの間である）" >&2
    exit 1
}

show() {
    session "$1"
    echo "tmux attach -t rc-$1"
}

hide() {
    session "$1"
    tmux detach-client -s "=rc-$1"
}

case $1 in
    install) install ;;
    kick) kick ;;
    uninstall) uninstall ;;
    release) release "$2" "$3" ;;
    show) show "$2" ;;
    hide) hide "$2" ;;
    *) usage ;;
esac
