#!/bin/sh
# 起動役．OS の起動時かログイン時に立ち上がり，30秒ごとに ~/claude-remote/*/ を数えて，
# 止められていない見張り役を立ち上げ，状態が変わるたびと止まるときに README.txt を書き直す．
# 見張り役が一つも動いておらず，立ち上げるものも無ければ終わる．
# OS の仕組みが一つだけ立てる．直に走らせず，setup.sh kick で起こす．

. "$(dirname "$0")/common.sh"

[ -d "$bin" ] || exit 0
running "$(cat "$bin/start.pid" 2> /dev/null)" start.sh && exit 0
echo $$ > "$bin/start.pid"
trap finish EXIT
trap 'exit 0' HUP INT TERM

# OS への登録を where に，それが起動役を立ち上げる時を at に，ログイン時なら添える注を after に置く．
registration() {
    case $(manager) in
        systemd)
            where="systemd のユーザーサービス claude-remote（~/.config/systemd/user/claude-remote.service）"
            # linger が無効なら，ユーザーのサービスはログインするまで始まらない．
            at=ログイン時
            [ "$(loginctl show-user "$(id -u)" -p Linger --value 2> /dev/null)" = yes ] && at=起動時
            ;;
        launchd)
            where="launchd の LaunchAgent claude-remote（~/Library/LaunchAgents/claude-remote.plist）"
            at=ログイン時
            ;;
        cron)
            where="cron の @reboot の行（crontab -l で「# claude-remote」の付いた行）"
            at=起動時
            ;;
    esac
    after=
    [ "$at" = ログイン時 ] && after=再起動のあとは，ログインするまで立ち上がらない．
}

# README.txt の文面．$1 は起動役の状態．
readme() {
    registration
    cat << EOF
claude-remote

Claude Code の Remote Control を保つ見張り役の置き場．見張り役は，作業ディレクトリで
claude remote-control（引き継いだ会話なら claude --resume）を tmux の中で動かし続け，
終われば待って起動し直す．

この説明が述べるのは，起動役が最後に書いた時点の状態である．起動役は，状態が変わるたびと，
自分が止まるときに書き直す．強制終了などで書き直せずに終わると，古い状態が残る．
  書いた時刻  $(stamp)
  起動役      $1

見張り役
$(printf '%s' "${rows:-  （無い）}")

OS への登録
  $where
  ${at}に，起動役 bin/start.sh を立ち上げる．$after

扱い方
  覗く        tmux attach -t rc-<名前>（離れるときは Ctrl+B のあと D）
  止める      <名前>/ に stopped という空のファイルを置く．30秒以内に止まり，${at}にも立ち上がらない．
  再開する    Claude Code に「rc を再開して」と頼む（stopped を消すだけでも，次の${at}に立ち上がる）．
  消す        <名前>/ を消す．30秒以内に止まり，以後は立ち上がらない．
  すべて消す  Claude Code に「rc の見張り役をすべて撤去して」と頼む．OS への登録も外す．
  記録        <名前>/remote.log が見張り役の記録，<名前>/debug.log が claude の記録．
EOF
}

# 見張り役を数え，README.txt の行を rows に，動いている数を count に置く．
# $1 が launch なら，止められていない見張り役を立ち上げる．
survey() {
    limit=$(cat "$bin/limit" 2> /dev/null)
    case $limit in '' | *[!0-9]*) limit=3 ;; esac
    count=0 taken= rows=

    # 動いている見張り役を先に数え，その持ち場を押さえる．
    for d in "$root"/*/; do
        d=${d%/}
        [ "${d##*/}" != bin ] && load "$d" || continue
        running "$(cat "$d/pid" 2> /dev/null)" watch.sh || continue
        count=$((count + 1))
        taken="$taken<$(seat)>"
    done

    for d in "$root"/*/; do
        d=${d%/}
        name=${d##*/}
        [ "$name" != bin ] && load "$d" || continue
        if running "$(cat "$d/pid" 2> /dev/null)" watch.sh; then
            state=動作中
        elif [ -e "$d/stopped" ]; then
            state=停止中
        elif case $name in *[!A-Za-z0-9_-]*) true ;; *) false ;; esac; then
            state="名前に使えない字がある（英数字・-・_ だけにする）"
        elif case $taken in *"<$(seat)>"*) true ;; *) false ;; esac; then
            state="待機中（同じ持ち場の見張り役が動いている）"
        elif [ "$count" -ge "$limit" ]; then
            state="待機中（数の上限 $limit に達している）"
        elif [ "$1" = launch ]; then
            nohup sh "$bin/watch.sh" "$name" > /dev/null 2>&1 &
            count=$((count + 1))
            taken="$taken<$(seat)>"
            state=動作中
        else
            state=動いていない
        fi
        rows="$rows  $name  $state
    作業ディレクトリ：$DIR
    種類：$KIND${SESSION:+（会話 $SESSION）}
"
    done
}

# README.txt を，述べる状態が前に書いたものから変わったときだけ書き直す．$1 は起動役の状態．
written=
write() {
    [ -d "$bin" ] && [ "$1$rows" != "$written" ] || return 0
    readme "$1" > "$root/README.txt"
    written=$1$rows
}

finish() {
    [ "$(cat "$bin/start.pid" 2> /dev/null)" = $$ ] && rm -f "$bin/start.pid"
    survey
    registration
    write "止まっている（${at}か，Claude Code に「rc を再開して」と頼んだときに立ち上がる）"
}

while [ -d "$bin" ]; do
    survey launch
    write 動作中
    [ "$count" -gt 0 ] || exit 0
    sleep 30
done
