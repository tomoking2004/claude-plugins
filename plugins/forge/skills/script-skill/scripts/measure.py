"""Claude Code のセッション記録から，ある定義が走った回を切り出して測る．

回の切り出し方：
  --skill NAME  attributionSkill が NAME である assistant の行で回を始め，人の発言を挟んだ
                次のターンまでを同じ回とする（承認の後のコミットなど，帰属の付かない続きを
                拾うため）．他のスキルに帰属する行か，その続きのターンを終える人の発言で
                回が切れる．
  --match RE    ツールの入力が RE に当たる呼び出しを，セッションごとに1回へまとめる
                （スキルでない手順——フック・CLAUDE.md の手順——を測るとき）．スキルに
                帰属する行（評価で起こした回を含む）と，本スクリプトを走らせた呼び出しは除く．

  --rank        記録にあるスキルを，費やしたトークンの合計の多い順に並べる（的を選ぶとき）．

出すもの（標準出力．診断は標準エラー）：
  runs     回ごとの日時・API 呼び出しの数・トークン・ツール呼び出しの数・結果の字数
  steps    呼び出しの型（signature）ごとの，現れた回の数・呼び出しの数・字数の表
  written  回の中でファイルへ書かれたスクリプト（.py・.sh・.ps1・.js 等）の一覧
           （Write と，シェルのリダイレクト．python - のように渡したものは steps に出る）
  show     ある型の呼び出しの入力と結果を，記録のまま並べる（--show で型を指す）

トークンは API 呼び出し（requestId）ごとに一度だけ数える．サブエージェントの分は，
サブエージェントの記録の回を，親の回へ畳んで足す（--match では，親の回が無くても同じ
セッションの回を一つへ畳む）．日時はこのマシンのローカル時刻で出し，--since・--split の
日付もローカル時刻で比べる．標準ライブラリだけで走る．
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SHELLS = {"Bash", "PowerShell"}
SCRIPT_RE = re.compile(r"\.(?:py|sh|ps1|js|mjs|ts|rb|pl)$", re.I)
SELF = Path(__file__).name
SEPARATORS = {"&&", "||", ";", "|", "&", "(", ")"}  # & は背景実行と PowerShell の呼び出し
REDIRECT_RE = re.compile(r"[0-9]*[<>&]*[<>][<>&]*")
HEREDOC_RE = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")
INTERPRETER_RE = re.compile(r"(?:python[0-9.]*|py|node|deno|bash|sh|zsh|pwsh|powershell|ruby|perl)",
                            re.I)


@dataclass
class Call:
    """ツールの呼び出し一つ."""

    id: str
    tool: str
    input: dict
    signature: str
    result: str = ""


@dataclass
class Run:
    """定義が走った一回."""

    session: str
    start: str
    parent: str = ""  # サブエージェントの記録なら，親のセッション
    usage: dict[str, dict[str, int]] = field(default_factory=dict)  # requestId -> usage
    calls: list[Call] = field(default_factory=list)

    def add_usage(self, rid: str, usage: dict) -> None:
        """一つの API 呼び出しの usage を足す．同じ呼び出しが複数の行に分かれて記録されるので，
        項目ごとに大きい方を採る."""
        merged = self.usage.setdefault(rid, {})
        for k, v in usage.items():
            if isinstance(v, int):
                merged[k] = max(merged.get(k, 0), v)

    def tokens(self) -> dict[str, int]:
        """トークンを種類ごとと合計（total）で数える."""
        keys = ("input_tokens", "cache_creation_input_tokens",
                "cache_read_input_tokens", "output_tokens")
        total = {k: sum(u.get(k, 0) for u in self.usage.values()) for k in keys}
        total["total"] = sum(total.values())
        return total


def project_dir(cwd: str) -> Path:
    """作業フォルダから記録の置き場を求める（英数字以外を - に置き換えた名前）."""
    return Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", cwd)


def signature(tool: str, inp: dict) -> str:
    """同じ作業の呼び出しが同じ型になるよう，値の違いを畳む."""
    if tool in SHELLS:
        text = shell_shape(inp.get("command", ""))
    elif tool in ("Read", "Write", "Edit", "NotebookEdit"):
        path = inp.get("file_path", "") or inp.get("notebook_path", "")
        text = Path(path).name if tool == "Read" else Path(path).suffix or Path(path).name
    elif tool in ("Grep", "Glob"):
        text = inp.get("pattern", "")
    elif tool in ("Skill", "Agent"):
        text = inp.get("skill", "") or inp.get("subagent_type", "") or "general"
    else:
        text = json.dumps(inp, ensure_ascii=False, sort_keys=True)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\b[0-9a-f]{7,40}\b", "<hash>", text)
    text = re.sub(r"\d+", "N", text)
    text = re.sub(r"'[^']*'|\"[^\"]*\"", "<str>", text)
    return f"{tool}: {text[:100]}"


def strip_heredocs(command: str) -> str:
    """ヒアドキュメントの本文の行（<<TAG の次の行から TAG の行まで）を除く."""
    kept, tag = [], None
    for line in command.split("\n"):
        if tag is not None:
            if line.strip() == tag:
                tag = None
            continue
        found = HEREDOC_RE.search(line)
        if found:
            tag = found.group(1)
            line = HEREDOC_RE.sub("", line)
        kept.append(line)
    return "\n".join(kept)


def shell_words(command: str) -> list[str]:
    """引用を保ったまま語に割る．区切り（&& ; | ( ) など）とリダイレクトは一語になる．
    割れなければ空白で割る."""
    # 行の継ぎを畳み，改行を区切りにし，Windows のパスの \\ が escape として消えないようにする．
    text = command.replace("\\\n", " ").replace("\n", " ; ").replace("\\", "/")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        return list(lexer)
    except ValueError:
        return text.split()


def shell_segments(command: str) -> list[list[str]]:
    """コマンドを段に割り，段ごとに語の列を返す．リダイレクトは (演算子, 先) の2語で残す."""
    segments: list[list[str]] = [[]]
    for word in shell_words(strip_heredocs(command)):
        if word in SEPARATORS:
            segments.append([])
        else:
            segments[-1].append(word)
    return [words for words in segments if words]


def redirect_targets(words: list[str]) -> list[str]:
    """段の中で，出力のリダイレクト（> と >>）の先."""
    return [w for op, w in zip(words, words[1:]) if op in (">", ">>")]


def shell_shape(command: str) -> str:
    """コマンドを，各段のプログラム名・副コマンド（インタプリタならスクリプト名）・フラグだけの
    形にする（cd と Set-Location の段は除く）."""
    shapes = []
    for words in shell_segments(command):
        targets = redirect_targets(words)
        words = [w for w in words if not REDIRECT_RE.fullmatch(w) and w not in targets]
        while words and (words[0] in ("{", "}", "!")
                         or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=\S*", words[0])):
            words.pop(0)  # 波括弧・否定と，先頭の環境変数の代入
        if not words or words[0].lower() in ("cd", "set-location"):
            continue
        program = re.sub(r"\.exe$", "", Path(words[0]).name, flags=re.I)
        shape = [program]
        scripts = [w for w in words[1:] if SCRIPT_RE.search(w)]
        # 副コマンドは，フラグの値（フラグの直後の語）でない最初の素の語．
        verbs = [w for prev, w in zip(words, words[1:])
                 if not prev.startswith("-") and re.fullmatch(r"[a-z][a-z-]*", w)]
        if INTERPRETER_RE.fullmatch(program) and scripts:
            shape.append(Path(scripts[0]).name)
        elif verbs:
            shape.append(verbs[0])
        shape += [w.split("=")[0] for w in words[1:] if w.startswith("-")]
        shape += [">" + Path(t).suffix for t in targets if Path(t).suffix]
        shapes.append(" ".join(shape))
    return " | ".join(shapes)


def written_scripts(call: Call) -> list[tuple[str, int]]:
    """呼び出しがファイルへ書いたスクリプトの (パス, 字数)．Write と，シェルのリダイレクト."""
    if call.tool == "Write":
        path = call.input.get("file_path", "")
        return [(path, len(call.input.get("content", "")))] if SCRIPT_RE.search(path) else []
    if call.tool not in SHELLS:
        return []
    command = call.input.get("command", "")
    return [(t, len(command)) for words in shell_segments(command)
            for t in redirect_targets(words) if SCRIPT_RE.search(t)]


def result_text(block: dict) -> str:
    """tool_result の中身を一つの文字列にする."""
    content = block.get("content", "")
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
    return str(content)


def local_time(stamp: str) -> str:
    """記録の時刻（UTC）を，ローカル時刻の ISO 形式にする——日付で区切るとき，UTC のままでは
    日の境が9時などにずれる．読めない時刻はそのまま返す."""
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().isoformat()
    except ValueError:
        return stamp


def session_of(path: Path) -> str:
    """記録のファイルが属するセッション（サブエージェントの記録なら親のセッション）."""
    return path.parent.parent.name if path.parent.name == "subagents" else path.stem


def scan(path: Path, args: argparse.Namespace) -> list[Run]:
    """記録のファイル一つから，--skill か --match に当たる回を切り出す."""
    runs: list[Run] = []
    current: Run | None = None  # --skill の今の回
    whole: Run | None = None  # --match の，このファイルの回
    turns = 0  # current の最後の帰属の行から，人の発言を何度挟んだか
    pending: dict[str, Call] = {}
    pattern = re.compile(args.match) if args.match else None

    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            # 速さのため，要らない行は JSON に開く前に捨てる．
            if '"type":"assistant"' not in line and '"type":"user"' not in line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = row.get("type")
            stamp = local_time(row.get("timestamp", ""))
            if args.since and stamp[:10] < args.since:
                continue
            message = row.get("message") or {}
            content = message.get("content")
            blocks = content if isinstance(content, list) else []

            if kind == "user" and not row.get("isMeta") and not any(
                    b.get("type") == "tool_result" for b in blocks):
                turns += 1  # 人の発言．帰属の行から二度目で回を切る．
                if turns > 1:
                    current = None
                continue

            if kind == "assistant":
                owner = row.get("attributionSkill")
                if args.skill:
                    if owner == args.skill:
                        if current is None:
                            current = Run(session=session_of(path), start=stamp)
                            runs.append(current)
                        turns = 0
                    elif owner:
                        current = None
                    if current is None:
                        continue
                    run = current
                elif owner:
                    continue
                else:
                    run = None
                for b in blocks:
                    if b.get("type") != "tool_use":
                        continue
                    inp = b.get("input") or {}
                    text = json.dumps(inp, ensure_ascii=False)
                    if pattern and (not pattern.search(text) or SELF in text):
                        continue
                    if run is None:
                        if whole is None:
                            whole = Run(session=session_of(path), start=stamp)
                            runs.append(whole)
                        run = whole
                    call = Call(b.get("id", ""), b.get("name", ""), inp,
                                signature(b.get("name", ""), inp))
                    run.calls.append(call)
                    pending[call.id] = call
                if run is not None:
                    run.add_usage(row.get("requestId") or row.get("uuid"),
                                  message.get("usage") or {})
            elif kind == "user":
                for b in blocks:
                    if b.get("type") != "tool_result":
                        continue
                    call = pending.pop(b.get("tool_use_id", ""), None)
                    if call is None:
                        continue
                    call.result = result_text(b)
    if path.parent.name == "subagents":
        for run in runs:
            run.parent = path.parent.parent.name
    return runs


def fold(host: Run, sub: Run) -> None:
    """sub の呼び出しとトークンを host へ足す."""
    host.usage.update(sub.usage)  # 親の記録にも載る呼び出しは，requestId で一度だけ数える
    host.calls.extend(sub.calls)
    host.start = min(host.start, sub.start)


def merge_subagents(runs: list[Run], whole_session: bool) -> list[Run]:
    """サブエージェントの回を親の回へ畳む．whole_session（--match）なら，回はセッションごとに
    一つなので，同じセッションの回を全て一つへ畳む——親の回が無ければサブエージェントの
    回どうしで．そうでなければ，同じセッションでその前に始まった親の回へ畳む."""
    mains = [r for r in runs if not r.parent]
    if whole_session:
        merged: dict[str, Run] = {}
        for r in mains + [r for r in runs if r.parent]:
            host = merged.setdefault(r.session, r)
            if host is not r:
                fold(host, r)
        return list(merged.values())
    orphans = []
    for sub in (r for r in runs if r.parent):
        hosts = [m for m in mains if m.session == sub.parent and m.start <= sub.start]
        if not hosts:
            orphans.append(sub)
            continue
        fold(max(hosts, key=lambda m: m.start), sub)
    return mains + orphans


def rank(root: Path, since: str | None) -> int:
    """スキルごとに，API 呼び出しの数とトークンの合計を数える."""
    usage: dict[str, dict] = defaultdict(dict)
    for path in root.rglob("*.jsonl"):
        with path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"attributionSkill"' not in line or '"type":"assistant"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                skill = row.get("attributionSkill")
                if not skill or (since and local_time(row.get("timestamp", ""))[:10] < since):
                    continue
                rid = f"{path}/{row.get('requestId') or row.get('uuid')}"
                u = (row.get("message") or {}).get("usage") or {}
                total = sum(v for k, v in u.items() if k.endswith("tokens") and isinstance(v, int))
                usage[skill][rid] = max(usage[skill].get(rid, 0), total)  # 分かれた行は大きい方
    if not usage:
        print("帰属の付いた記録が無い", file=sys.stderr)
        return 1
    print("total\trequests\tskill")
    for skill, reqs in sorted(usage.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"{sum(reqs.values())}\t{len(reqs)}\t{skill}")
    return 0


def median(values: list[int]) -> int:
    """中央値（空なら0）."""
    return int(statistics.median(values)) if values else 0


def report_runs(runs: list[Run]) -> None:
    print("## runs")
    print("start\tsession\trequests\tinput\tcache_write\tcache_read\toutput\ttotal\tcalls\tresult_chars")
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
            "output_tokens", "total")
    rows = []
    for r in runs:
        t = r.tokens()
        rows.append([len(r.usage), *(t[k] for k in keys), len(r.calls),
                     sum(len(c.result) for c in r.calls)])
        print("\t".join([r.start[:16], r.session[:8], *map(str, rows[-1])]))
    if rows:
        print("\t".join(["median", "-", *(str(median(list(col))) for col in zip(*rows))]))


def report_steps(runs: list[Run], limit: int) -> None:
    seen: dict[str, set] = defaultdict(set)
    count: dict[str, int] = defaultdict(int)
    chars: dict[str, int] = defaultdict(int)
    inputs: dict[str, int] = defaultdict(int)
    for i, r in enumerate(runs):
        for c in r.calls:
            seen[c.signature].add(i)
            count[c.signature] += 1
            chars[c.signature] += len(c.result)
            inputs[c.signature] += len(json.dumps(c.input, ensure_ascii=False))
    print(f"\n## steps (runs={len(runs)})")
    print("in_runs\tcalls\tresult_chars\tinput_chars\tsignature")
    order = sorted(seen, key=lambda s: (-len(seen[s]), -chars[s]))
    for s in order[:limit]:
        print(f"{len(seen[s])}\t{count[s]}\t{chars[s]}\t{inputs[s]}\t{s}")


def report_written(runs: list[Run]) -> None:
    print("\n## written")
    print("start\tsession\tchars\tpath")
    for r in runs:
        for c in r.calls:
            for path, chars in written_scripts(c):
                print(f"{r.start[:16]}\t{r.session[:8]}\t{chars}\t{path}")


def report_show(runs: list[Run], target: str, width: int) -> None:
    print(f"\n## show: {target}")
    for r in runs:
        for c in r.calls:
            if c.signature != target:
                continue
            print(f"--- {r.start[:16]} {r.session[:8]}")
            print("input: " + json.dumps(c.input, ensure_ascii=False)[:width or None])
            print("result: " + c.result[:width or None])


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--rank", action="store_true", help="スキルを費やしたトークンの順に並べる")
    target.add_argument("--skill", help="attributionSkill の値（例 plugin:skill）")
    target.add_argument("--match", help="ツールの入力に当てる正規表現")
    p.add_argument("--project", default=".", help="記録を探す作業フォルダ（既定は今の場所）")
    p.add_argument("--records", help="記録の置き場を直に指す（--project より先に効く）")
    p.add_argument("--since", help="この日（YYYY-MM-DD．ローカル時刻）以降の記録だけを見る")
    p.add_argument("--split", help="この日（YYYY-MM-DD．ローカル時刻）の前と後で runs の中央値を比べる")
    p.add_argument("--show", help="steps の型を一つ指し，その入力と結果を並べる")
    p.add_argument("--limit", type=int, default=30, help="steps に出す型の数")
    p.add_argument("--width", type=int, default=600, help="show で一件に出す字数（0 なら切らない）")
    args = p.parse_args()

    root = Path(args.records) if args.records else project_dir(str(Path(args.project).resolve()))
    if not root.is_dir():
        print(f"記録の置き場が無い：{root}", file=sys.stderr)
        return 2
    if args.rank:
        return rank(root, args.since)
    runs: list[Run] = []
    for path in sorted(root.rglob("*.jsonl")):
        runs.extend(scan(path, args))
    runs = merge_subagents([r for r in runs if r.usage or r.calls], whole_session=bool(args.match))
    runs.sort(key=lambda r: r.start)
    if not runs:
        print("当たる回が記録に無い", file=sys.stderr)
        return 1

    if args.show:
        report_show(runs, args.show, args.width)
        return 0
    if args.split:
        before = [r for r in runs if r.start[:10] < args.split]
        after = [r for r in runs if r.start[:10] >= args.split]
        for name, group in (("before", before), ("after", after)):
            print(f"\n# {name} {args.split} (runs={len(group)})")
            report_runs(group)
        return 0
    report_runs(runs)
    report_steps(runs, args.limit)
    report_written(runs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
