---
name: run-remote
description: 外から繋ぐマシンで Remote Control（rc）の server mode を見張り役の下に常駐させ，切れても終わっても自動で起動し直す仕組みを導入・停止・再開・立て直し・撤去し，その claude の窓を出し入れする．「rc を常駐させて」「rc が切れないようにして」など，rc を保つことを頼まれたとき，「rc の窓を見せて」「rc の窓を隠して」と頼まれたとき，また「この会話を rc に引き継いで」と頼まれたときに，スキル名の指定が無くても使う．rc の状態を尋ねられただけなら /ops:check-job を使う．
---

対象：このマシンで Remote Control（以下 rc）を保つ**見張り役**の導入・停止・再開・立て直し・撤去と，その claude の窓の出し入れ．見張り役は，覗ける端末の中で，作業ディレクトリの `claude remote-control`（server mode）か，引き継いだ会話の `claude --resume` を動かし続け，終われば待って起動し直す．server mode は直せない状態になると自分で終わり，生きたまま繋がらなくなったものは，`debug.log` から見分けられるかぎり見張り役が終わらせる（下の「制約」）．そのため，起動し直し一つで，切断の表示もプロセスの消失も直る．

**対象外**：見張り役の様子の照会（/ops:check-job が `remote.log` から答える）．ジョブの起動し直し——学習などを自動で起動し直すと，二重に走らせたりチェックポイントを上書きしたりする．ジョブは /ops:run-job が分離の形で起動し，claude の起動し直しを越えて残す．

まず [OPS.md](../../OPS.md) を読む．

## 導入の手順

1. **前提を確かめる**：
   - `claude --version` が 2.1.238 以上か（server mode のセッションが落ちても，メッセージを送れば戻る版）．`claude auth status` でログインしているか．
   - 作業ディレクトリはどこか（既定は今のディレクトリ）．
   - `~/claude-remote/*/remote.env` を読み，同じ `DIR` の `KIND=server` が既に在れば，新たに作らずそれを使う．見張り役の数が上限（下の「置き場」の `bin/limit`）に達していれば断り，止めるか消すものを選んでもらう．
   - POSIX では tmux（3.0 以上）が在るか．無ければ入れるかを問う．
2. **初回の承認をユーザーに済ませてもらう**：`Enable Remote Control?` と `Trust <dir>?` は，端末が無いと答えられずに終わる．ユーザー自身の端末で，作業ディレクトリに入って `claude remote-control` を一度起動し，自分で答えて，繋がったら Ctrl+C で終えてもらう．Claude が代わりに `y` を送らない——何を許すかはユーザーが決めることである．
3. **設定を決める**：下の「置き場」から `<名前>` と `remote.env` の表の既定を示し，変えるものだけを問う．`SPAWN` は必ず決めて書く——空のままだと，保存済みの選択の無いフォルダでは claude が選択を問うて待つおそれがあり，見張り役の下では誰も答えられない．`PERMISSION_MODE` はユーザーが選んだときだけ書き，承認なしに緩いモードを選ばない．自動接続（下の「ほかの入口で始めた会話」）を有効にするかも問う．
4. **置いて登録する**：
   - `setup` の `install` を走らせる（呼び方は下の「部品」の表）．既に導入済みでも走らせてよい——`bin/` を今の版へ写し直す．動いている見張り役は古い版のまま動き続けるので，新しい版を使わせるなら，下の「立て直し」を行う．
   - Linux の systemd では，ログインしていなくても動くよう linger を確かめる（`loginctl show-user "$USER" -p Linger`）．`no` なら `sudo loginctl enable-linger "$USER"` を示して承認を得て，ユーザー自身の端末で打ってもらう——パスワードを Claude は扱わない．有効になったら `~/claude-remote/bin/linger-enabled` を置く．元から `yes` なら置かない．
   - `<名前>/remote.env` を書き，`setup` の `kick` で起動役を起こす．起動役を二つ立てないため，`start` を直に走らせない．
5. **確かめる**：
   - 30秒ほどで `remote.log` に `start` の行が出ること．
   - `debug.log` に，`[bridge:init] Registered` を含む行が，その `start` より後に出ること．前後は行頭の時刻で比べる——`debug.log` は UTC，`remote.log` は現地の時刻で書く．claude が起動しただけでは，server が登録されたとは言えない．1分待っても出なければ，導入できたと報告しない——`debug.log` の末尾を読み，claude の画面を出して（下の「窓の出し入れ」），claude が何かを問うて止まっていないかをユーザーに見てもらう．この行の形は Claude Code の版で変わりうる．claude が止まっていないのに行が出なければ，スマホのアプリで新しいセッションを作るときにこのマシンを選べるかをユーザーに確かめてもらう．選べても導入できたとは報告しない——行が出ないまま選べたことを伝え，/heal:heal-skill を呼ぶ．
   - 起動の直後に，`Session failed: Process exited with error` の1行が `debug.log` か claude の画面に出ることがある．server が前に動かしていた会話を引き取り直そうとして断られたもの（409 `session_not_active`）で，server はそのあと待機に戻る——この1行だけで失敗と読まない．
   - スマホのアプリで新しいセッションを作るときに，このマシンを選べること．選んで会話を一つ作ってもらう——server は会話が無いうちはセッションの一覧に出ず，できた会話の画面に出るのは `NAME` でなくマシンの名前である．
   - 最後の `start` の行の `pid=` の claude を強制終了し，1分以内に次の `start` の行と，それより後の `[bridge:init] Registered` の行が出ること．そのあと，作った会話にスマホからメッセージを送り，続けられることをユーザーに確かめてもらう．
   - `/config` の「Push when Claude decides」が有効か——設定のキー `agentPushNotifEnabled` を，`~/.claude/settings.json`・プロジェクトの `.claude/settings.json`・`.claude/settings.local.json` の順に読み，値のある最後のものに従う．どこにも無ければ `~/.claude.json` の同じキー（古い版の置き場）に従い，そこにも無ければ無効である．読めないときだけ，ユーザーに見てもらう．無効なら，ジョブの完了の通知がスマホへ届かないと伝える．
6. **使い方を伝える**：
   - rc で続けたい会話は，スマホのアプリか claude.ai/code で，このマシンの server に新しいセッションとして作る．スマホのアプリでは，新しいセッションを作るときにこのマシンを選ぶ．VS Code や端末の `claude` で始めた会話は，見張り役の外にある（下の「ほかの入口で始めた会話」）．
   - 学習などは，その会話で /ops:run-job に分離の形で起動させる．claude が起動し直されると待ちと完了の通知は失われるが，ジョブは残り，結末は /ops:check-job がログから答える．
   - macOS・Windows・linger の無い systemd では，再起動のあとログインするまで見張り役が立ち上がらない．外から繋ぐ間は，ログインしたままにしておく（画面のロックとスリープからの復帰は差し支えない）．
   - rc で進めた会話は，VS Code の会話の履歴に出ない（VS Code は，server が動かした会話を一覧に載せない）．このマシンで続けるには，/ops:check-job に rc の会話の一覧を尋ね，作業ディレクトリの端末で `claude --resume <ID>` を打つ．スマホの側でまだ動いている会話は，終えてから開く．
   - 覗き方：POSIX は `tmux attach -t rc-<名前>`（離れるときは Ctrl+B のあと D）．Windows は窓を隠してあるので，「rc の窓を見せて」「rc の窓を隠して」と頼む（下の「窓の出し入れ」）．置き場の `README.txt` は，起動役が最後に書いた時点の状態を述べる．

## 窓の出し入れ・停止・再開・立て直し・撤去

`~/claude-remote/*/` の一覧（名前・作業ディレクトリ・止まっているか）を示し，対象を選んでもらう．「すべて」も選べる．

- **窓の出し入れ**：Windows は，`setup` の `show <名前>` で claude の窓を出し，`hide <名前>` で隠す．出した窓を閉じると claude は終わるが，見張り役が起動し直す．起動し直した claude の窓は，また隠れている．POSIX は，`show <名前>` が示す `tmux attach` のコマンドをユーザー自身の端末で打ってもらう．`hide <名前>` を走らせれば，その端末が離れる．
- **停止**：`<名前>/stopped`（空のファイル）を置く．
- **再開**：`stopped` を消し，`setup` の `kick` を走らせる．
- **立て直し**（動いている見張り役を，止めてすぐ起動し直す）：先に `setup` の `install` を走らせ，`bin/` を今の版にする．`<名前>/pid` の見張り役が生きていることを確かめる——止まっているものは，再開で足りる．`setup` の `release <名前> <その PID>` を，この会話が終わっても残る形で起動し（形は下の「会話の引き継ぎ」の手順3），それから `stopped` を置く．`release` は見張り役が終わるのを待って `stopped` を消し，起動役を起こす．この会話が残るなら，1分ほどで `remote.log` に新しい `start` の行が出ることを確かめ，出なければ `setup` の `kick` を走らせる．
- **起動役の更新**：立て直しでは，起動役は新しい版になるとは限らない．起動役も新しくするなら，見張り役の下に無い会話で，すべての見張り役を停止し，`bin/start.pid` が消えるのを待ってから再開する．
- **撤去**：消すもの（`<名前>/` とその中身）を示して承認を得てから，`<名前>/` を消す．
- **すべて撤去**：消すもの（すべての `<名前>/`・`bin/`・`README.txt`・OS の登録）を示して承認を得る．`bin/linger-enabled` が在れば，`sudo loginctl disable-linger "$USER"` も示してユーザーに打ってもらう（無ければ linger に触れない）．そのあと `setup` の `uninstall` を走らせる．

停止・立て直し・撤去では，見張り役が claude を終わらせるので，その claude の下で動く会話（スマホなど外から繋いだ会話と，引き継いだ会話）も切れる．**この会話がそれに当たるとき**も頼みは受け，次のとおりに行う．

- **見分ける**：この会話のシェルから親のプロセスをたどり（Windows は `Get-CimInstance Win32_Process` の `ParentProcessId`，POSIX は `ps -o ppid= -p <PID>`），祖先に，対象の `<名前>/remote.log` の最後の `start` 行の `pid=` が在れば当たる．たどれなければ，外から繋いでいるかをユーザーに問う．
- **先に伝える**：停止なら，この会話も切れて外からは再開できないと伝え，承認を得る．立て直しなら，いったん切れると伝える．撤去なら，承認を得るときに，この会話も切れると添える．
- **応答を終えてから切れるようにする**：応答の途中で切れた会話は，見張り役が戻ったときに「Continue from where you left off.」で続きを促され，止める操作を打ち直してしまう．停止と立て直しでは，`stopped` を直に置かず，1分遅らせて置くコマンドを，この会話が終わっても残る形で起動する（POSIX は `nohup sh -c 'sleep 60; : > "$HOME/claude-remote/<名前>/stopped"' > /dev/null 2>&1 &`，Windows は `Start-Process conhost.exe -WindowStyle Hidden -ArgumentList '--headless powershell.exe -NoProfile -Command "Start-Sleep 60; New-Item -ItemType File -Force $env:USERPROFILE\claude-remote\<名前>\stopped"'`）．ほかの作業と報告を先に済ませ，これを最後の操作にして，1分ほどで切れると伝えて応答を終える．
- **撤去は最後に行う**：撤去のあとは報告できないので，ほかの作業と，下の「撤去しても残るもの」の説明を先に済ませる．すべて撤去では，`setup` の `uninstall` を，この会話が終わっても残る形で起動する（形は下の「会話の引き継ぎ」の手順3）——この会話の中で走らせると，途中で会話ごと終わり，OS の登録と `~/claude-remote/` が残る．
- **戻ったら打ち直さない**：切れたあとに続きを促されたら，中断された操作（`install` と止める操作）を打ち直さない．`remote.log` を読み，済んでいればそう報告し，済んでいなければ，そう伝えてどうするかを問う．

撤去しても残るもの——どれも見張り役のごみではない：Claude Code 自身の会話の記録（`~/.claude/projects/` の下．消すなら /ops:clean-traces），claude.ai のセッション一覧の項目（オフラインのまま残るので，不要ならスマホからアーカイブする）．撤去を報告するときに添える．

## ほかの入口で始めた会話

見張り役が保てるのは，自分が起動した claude の会話だけである．VS Code や端末で起動した `claude` は別のプロセスで，閉じれば終わり，見張り役は起動し直せない．この差を次の二つで埋める．

- **自動接続**：`~/.claude/settings.json` の `remoteControlAtStartup` を `true` にすると，このマシンで始まる対話の会話（VS Code を含む）がすべて rc に繋がる．マシンのすべての会話に効くので，導入の手順3で問い，望まれたときだけ変える．それでも VS Code を閉じれば会話は終わり，接続に失敗した会話は自分では戻らないと伝える．
- **会話の引き継ぎ**：「この会話を rc に引き継いで」と頼まれたときだけ行う——どの会話が移ったかを人が把握できるよう，見張り役は自分からは引き継がない．元の会話が rc を持ったままだと再開した側は rc を取らないので，元の会話が終わってから再開させる．
  1. 会話の ID は `${CLAUDE_SESSION_ID}`，作業ディレクトリは今のディレクトリを使う．同じ `SESSION` の `<名前>/` が既に在れば作らない．この会話の claude の PID を，`claude agents --json`（OPS.md の「プロセスの列挙」）から ID で引く．
  2. `stopped` を置いた `<名前>/` を作り，`remote.env` に `KIND=resume`・`SESSION=<ID>`・`DIR` を書く．
  3. `setup` の `release <名前> <PID>` を，この会話が終わっても残る形で起動する（POSIX は `nohup ... > /dev/null 2>&1 &`，Windows は，起動役と同じく窓を作らない `Start-Process conhost.exe -WindowStyle Hidden -ArgumentList '--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<setup.ps1 のパス>" release <名前> <PID>'`）．
  4. ユーザーに，この会話を閉じるよう伝える（VS Code ならそのタブを閉じ，端末なら claude を終える）．閉じれば見張り役が `claude --resume <ID> --remote-control` で再開し，スマホの一覧の同じ項目で続けられる．

## 置き場

見張り役が書くものは，すべて `~/claude-remote/` に置く（本スキルの `~` は，Windows では `%USERPROFILE%`）．作業ディレクトリにも隠しフォルダにも書かない——人がファイルの一覧から見つけて読めるようにするためである．

- **`<名前>/`**：見張り役一つにつき一つ．`remote.env` を持つこのフォルダが，見張り役の唯一の正である——在って `stopped` が無ければ，起動役が見張り役を立ち上げる．`stopped` を置けば，見張り役は30秒以内に claude を終わらせて止まり，起動役も立ち上げない．フォルダを消せば，同じく止まり，二度と立ち上がらない．中身は `remote.env`（設定）・`remote.log`（見張り役のログ）・`debug.log`（claude の debug ログ）・`pid`（見張り役の PID）・`stopped`．ほかに，claude が，会話ごとの debug ログ `debug-<会話>.log` と，その最新を指すリンク `latest` を置く．
- **`bin/`**：起動役・見張り役とその共通部（本スキルの `scripts/` のうち，その OS のものから `setup` を除いた写し）．プラグインは版ごとに別の道へ展開されるので，OS の登録は写しを指す．ほかに `limit`（同時に動かす見張り役の数の上限．整数1つ．無ければ3），`linger-enabled`（本スキルが linger を有効にした印），`start.pid`（起動役の PID）を置く．
- **`README.txt`**：人向けの説明．起動役が，状態の変わるたびと自分が止まるときに書き直し，書いた時刻と起動役の状態を載せる．起動役が強制終了されると古い状態が残るので，今の状態は /ops:check-job が実物から答える．

`<名前>` は英数字・`-`・`_` で作る（端末の名前 `rc-<名前>` に使う）．既定は `<ホスト名>-<ディレクトリ名>`（引き継いだ会話は，末尾に `-<会話の ID の先頭8字>` を足す）で，`bin` は使わない．`remote.env` は `KEY=VALUE` の行で書く：

| キー | 中身 | 既定 |
| --- | --- | --- |
| `DIR` | 作業ディレクトリ（絶対パス） | 導入時のディレクトリ |
| `NAME` | server の名前（`claude remote-control --name` に渡す） | `<名前>` |
| `SPAWN` | 新しい会話を動かす場所．`same-dir` か `worktree` | そのフォルダの保存済みの選択．無ければ `same-dir` |
| `PERMISSION_MODE` | 開始時の権限モード | 空（Claude Code の既定） |
| `KIND` | `server`（server mode）か `resume`（引き継いだ会話） | `server` |
| `SESSION` | `KIND=resume` の会話の ID | 空 |

保存済みの選択は，`~/.claude.json` の `projects` の，`DIR` の項の `remoteControlSpawnMode` に在る．Windows では，同じフォルダの項がドライブ文字の大小だけ違う綴りで並ぶことがあるので，大小を区別せずに探す．項の綴りは区切りが `/` である（`C:/Users/...`）．

`remote.log` の行の形は OPS.md の「ログの刻印」が，`pid` と `start` 行の `pid=` の生死の読み方は同書の「生死の判定」が定める．

## 部品

`scripts/` に置く．POSIX は sh，Windows は PowerShell で書き，どちらも同じ契約を持つ．

- **起動役**（`start`）：OS に登録するのはこれ一つだけ．下の表の時に立ち上がり，30秒ごとに `<名前>/` を数えて，止められていない見張り役を立ち上げる．同じ持ち場（`KIND=server` の `DIR`，`KIND=resume` の `SESSION`）の二つ目と，上限を超える分は立ち上げない．見張り役が一つも動いていなければ終わる．
- **見張り役**（`watch`）：POSIX は tmux のセッション `rc-<名前>`，Windows は題名 `rc-<名前>` の隠した窓で claude を動かす（起動役と見張り役自身は窓を持たない）．単一起動で，5秒ごとに正の確認（`remote.env` が在り，`stopped` が無く，作業ディレクトリが在ること）をし，崩れたら claude を終わらせて止まる．作業ディレクトリが消えたときは，起動役に立ち上げ直させないよう `stopped` を置く．起動し直しの待ちは5秒から倍々に延ばし，上限は5分，10分続けて動いたら5秒へ戻す．ログは claude を起動する前に，10MB を超えていれば回して3世代残す．会話ごとの debug ログは，7日書かれていないものを1時間ごとに消す．1分ごとに `debug.log` を読み，claude が生きたまま繋がらないと見たら終わらせて起動し直す（下の「制約」の「繋がらないまま残る claude」）．
- **導入**（`setup`）：`install`（`bin/` へ写して起動役を登録する）・`kick`（OS の仕組みを通して起動役を起こす）・`uninstall`（見張り役をすべて止めて消し，登録を外して `~/claude-remote/` を消す）・`release <名前> <PID>`（その PID が終わるのを待って `stopped` を消し，起動役を起こす．終わりかけの起動役に当たっても起きるよう，10秒おいてもう一度起こす）・`show <名前>` と `hide <名前>`（Windows は claude の窓を画面に出す・隠す．POSIX は，`show` が覗くコマンドを示し，`hide` が覗いている端末を離す）．

| OS | 起動役の登録 | `setup` の呼び方 |
| --- | --- | --- |
| Linux | systemd のユーザーサービス `claude-remote`（linger が有効なら起動時，無ければログイン時．`Restart=on-failure`）．systemd が無ければ cron の `@reboot` | `sh "${CLAUDE_SKILL_DIR}/scripts/setup.sh" <操作>` |
| macOS | launchd の LaunchAgent `claude-remote`（ログイン時，異常終了のときだけ起こし直す） | 同上 |
| Windows | タスクスケジューラのタスク `claude-remote`（ログオン時，ユーザーの対話の形） | `powershell -NoProfile -ExecutionPolicy Bypass -File "${CLAUDE_SKILL_DIR}\scripts\setup.ps1" <操作>` |

## 自己点検

- **承認の代行**：`Enable Remote Control?`・`Trust <dir>?`・sudo に，Claude が代わりに答えていないか．
- **権限**：`PERMISSION_MODE` を，ユーザーが選ばないのに書いていないか．
- **SPAWN**：`KIND=server` の `remote.env` に `SPAWN` を書いたか．
- **登録の確かめ**：`start` より後の `[bridge:init] Registered` の行を見ずに，導入できたと報告していないか．
- **持ち場**：同じ `DIR` の server，同じ `SESSION` の resume を二つ作っていないか．上限を超えて作っていないか．
- **起動役**：`start` を直に走らせず，`kick` で起こしたか．
- **自分の会話を落とさない**：この会話が見張り役の下にあるかを見分けたか．当たるのに，切れると伝えずに止めるか撤去していないか，`stopped` を直に置いていないか，撤去を最後の操作にしたか，すべて撤去をこの会話の中で走らせていないか，続きを促されて，中断された操作を打ち直していないか．立て直しで，`release` を起動する前に `stopped` を置いていないか．
- **撤去の承認**：消すものを示して承認を得てから消したか．linger は，本スキルが有効にした印があるときだけ戻したか．
- **置き場**：作業ディレクトリと隠しフォルダに何も書いていないか（OS の登録と，望まれた自動接続の設定を除く）．

## 制約

- **繋がらないまま残る claude**：通信が断られる切断では，server は10分ほどで自分で終わる．通信が黙って止まる切断では終わらず，約5分おきの再試行のたびに，`debug.log` へ切断の印（`[bridge:work] Detected system sleep` を含む行）を書く——スリープと見誤って，諦めるまでの時間を数え直すからである．見張り役は，切断の印が，接続の印（`work/poll -> 2`・`[bridge:poll] Reconnected`・`[bridge:init] Registered` のどれかを含む行）を挟まずに20分の間に3回増えたら，`remote.log` に `stale` の行を書いて claude を終わらせ，起動し直す．切断の印が出始めるまでにも10分ほどかかるので，検知は切断の20分あまり後になる．切断の印は，文言のとおり本物のスリープからの復帰でも出うるので，1行では動かない．どの印の文言も Claude Code 2.1.337 のものである．版が変わって切断の印が出なくなれば，検知が働かなくなるだけで，claude を誤って終わらせることはない．接続の印だけが出なくなると，繋がり直したばかりの claude を終わらせることがありうる．切断の印を書かずに繋がらないまま残った claude は拾わない——そう尋ねられたら，`remote.log` の最後の `start` の行の `pid=` を終わらせれば見張り役が起動し直すと伝える．
- **直せないもの**：ログインの失効（`/login` が要る），電源やネットワークが無い間，組織の方針で rc が無効にされたとき．見張り役は待ちを続け，`debug.log` に理由が残る．ログインの失効は，ユーザーに端末で `claude` を起動して `/login` してもらう．

## 失敗時

/heal:heal-skill を呼ぶ．
