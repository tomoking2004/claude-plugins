# ops の正典

ops のスキルが共有する決まり——ログの刻印・プロセスの列挙・生死の判定——は，本書だけが定める．/ops:run-job・/ops:check-job・/ops:clean-traces・/ops:run-remote は実行時に本書を読む．`remote.log` を書く見張り役のスクリプトと，それを読む mod（`hooks/register.ts`）も，「ログの刻印」の形に従う．どれか一つのスキルだけが使う決まりは，そのスキルが持つ．

## ログの刻印

ログだけから，動いたものの結末が分かるようにする．刻印は `ops-exit=<N>` の一つで，ジョブのログにも見張り役のログにも同じ形で書く．

- **ジョブ**：/ops:run-job が起動するジョブは，`logs/<名前>.log` に出力を，`logs/<名前>.pid` に PID を書く．出力はリダイレクトだけで書き出す（`> logs/<名前>.log 2>&1`）．`| tee` などの中継のパイプは付けない——パイプラインの終了コードは最後のコマンドのものになり，本体の異常終了が 0 に隠れる．本体の直後に `echo "ops-exit=$?" >> logs/<名前>.log` を続ける．
- **見張り役**：/ops:run-remote の見張り役は，`~/claude-remote/<名前>/remote.log`（Windows は `%USERPROFILE%\claude-remote\<名前>\remote.log`）に1行ずつ追記し，自分の PID を同じフォルダの `pid` に書く．行の形は `<ISO 8601 の時刻> <事象> <key=value ...>` で，事象は次の五つである．

  | 事象 | 値 | 書くとき |
  | --- | --- | --- |
  | `start` | `kind=<server か resume> pid=<claude の PID>` | claude を起動した |
  | `stale` | `signs=<切断の印の数>` | claude が生きたまま繋がらないと見て，終わらせる（直後に `exit` の行が続く） |
  | `exit` | `ops-exit=<N>` | claude が終了した（起動できなければ，`start` の行無しに書く） |
  | `restart` | `wait=<秒>s` | 待ってから起動し直す |
  | `stop` | `reason=<stopped か removed か dir-gone>` | 見張り役が止まった（順に，`stopped` が置かれた・`remote.env` が無くなった・作業ディレクトリが消えた） |

  `stale` の切断の印は，/ops:run-remote の「制約」が定める `debug.log` の行である．`signs=` は，claude が最後に繋がってから書いた切断の印の数である．

`ops-exit=<N>` の読み方：

- **N が 0**：正常に終了した．
- **N が 0 でない**：異常に終了した．
- **常駐するもの**（サーバ・見張り役の下の claude）：N によらず，落ちた合図である．ただし見張り役のログで直後に `stop` の行が続くものは，止めた結果である．
- **刻印が無い**：プロセスが在れば，まだ動いている（ハングを含む）．プロセスも無ければ，包むシェルごと消える強制終了（マシンの再起動，シェルにも及ぶ OOM や Kill）か，刻印を書かない手段で起動されたかである．

## プロセスの列挙

- **Windows**：PowerShell の `Get-CimInstance Win32_Process | Where-Object CommandLine -like '*<対象>*' | Select-Object ProcessId, CreationDate, CommandLine` を使う．Git Bash の `ps` は使わない——MSYS が追跡するプロセスしか見えず，コマンドラインの引数も落ちるので，どのスクリプトが走っているかを判別できない．
- **POSIX**：`ps -eo pid,etime,args | grep <対象>`（経過時間とすべての引数が要る）．
- **Claude Code のセッション**：`claude agents --json` で列挙する——`pid`・`status`・`sessionId` などが分かる．Remote Control の server mode のセッションがここに載るとは限らないので，載っていないことを，生きていないことと読まない．

## 生死の判定

PID は，書いたシェルの側の判定で読む．

- **Git Bash が書いた PID**（Windows で `$!`・`$$` から書いたもの．/ops:run-job の `logs/<名前>.pid`）：Git Bash の `kill -0 <PID>` で読む．MSYS の PID なので，PowerShell からは見えない．
- **それ以外の PID**（`Get-CimInstance` の `ProcessId`，`claude agents --json` の `pid`，`~/.claude/ide/*.lock` の `pid`，見張り役の `pid` と `start` 行の `pid=`，起動役の `bin/start.pid`）：Windows は PowerShell の `Get-Process -Id <PID>`，POSIX は `kill -0 <PID>` で読む．
- **PID は使い回される**：マシンの再起動のあとなど，古い PID を別のプロセスが継いでいることがある．取り違えると結論が変わるなら，「プロセスの列挙」でその PID のコマンドラインを確かめる．
