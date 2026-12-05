# 起動役（start.sh）・見張り役（watch.sh）・導入（setup.sh）が共有する決まり．
# 読み込んで使う．単独では走らせない．

root=$HOME/claude-remote
bin=$root/bin
unit=$HOME/.config/systemd/user/claude-remote.service
plist=$HOME/Library/LaunchAgents/claude-remote.plist
cr=$(printf '\r')

# ISO 8601 の時刻（時差は +09:00 の形）．
stamp() {
    t=$(date +%Y-%m-%dT%H:%M:%S%z)
    printf '%s:%s' "${t%??}" "${t#"${t%??}"}"
}

# <名前>/remote.env を読む．KEY=VALUE の行だけを拾い，シェルとしては実行しない．
load() {
    DIR= NAME= SPAWN= PERMISSION_MODE= KIND= SESSION=
    [ -f "$1/remote.env" ] || return 1
    while IFS= read -r line || [ -n "$line" ]; do
        line=${line%"$cr"}
        case $line in
            DIR=*) DIR=${line#*=} ;;
            NAME=*) NAME=${line#*=} ;;
            SPAWN=*) SPAWN=${line#*=} ;;
            PERMISSION_MODE=*) PERMISSION_MODE=${line#*=} ;;
            KIND=*) KIND=${line#*=} ;;
            SESSION=*) SESSION=${line#*=} ;;
        esac
    done < "$1/remote.env"
    : "${NAME:=${1##*/}}" "${KIND:=server}"
}

# 見張り役の持ち場．同じ持ち場を二つの見張り役に持たせない
# （同じディレクトリで server が二つ動くと，セッションを取り戻せなくなる）．
seat() {
    if [ "$KIND" = resume ]; then echo "resume:$SESSION"; else echo "server:$DIR"; fi
}

# PID が生きていて，そのコマンドラインに $2 を含むか（PID は使い回されるため）．
running() {
    [ -n "$1" ] && ps -p "$1" -o args= 2>/dev/null | grep -qF "$2"
}

# 起動役を預ける OS の仕組み．登録が在ればそれに従う．
manager() {
    if [ -f "$unit" ]; then
        echo systemd
    elif [ -f "$plist" ] || [ "$(uname)" = Darwin ]; then
        echo launchd
    elif crontab -l 2> /dev/null | grep -q '# claude-remote$'; then
        echo cron
    elif command -v systemctl > /dev/null && systemctl --user show-environment > /dev/null 2>&1; then
        echo systemd
    else
        echo cron
    fi
}
