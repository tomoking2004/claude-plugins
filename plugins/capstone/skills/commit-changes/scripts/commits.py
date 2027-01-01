"""コミットの案を確かめ，承認された案のとおりにコミットする．

  issue   番号を渡せば，その issue の状態・題・本文を出す．渡さなければ，開いている issue の
          番号と題を出す．見る先は，origin の push の先のリポジトリである
  check   案の全コミットを仮の置き場で組み立て，数えられる項を測り，控えを出す
          （リポジトリには何も書かない）
  commit  控えが今の状態と一致するときだけ，案のとおりにコミットする（push しない）

案は，リポジトリの外のフォルダに置く．N はコミットの順の番号である．
  N.txt    コミット N のメッセージの全文
  N.paths  丸ごと入れるパス（1行に一つ．リポジトリ最上位から．フォルダと，消したファイルも書ける）
  N/       変更の一部だけを入れるファイル——コミット N の時点の中身を，最上位からと同じ並びで置く
N.paths と N/ は，どちらか一方だけでもよい．

check が出すのは判断の材料で，判定ではない．控えは，HEAD・作業ツリー・案の三つの状態を表す．
終了コード：0＝済んだ（check は当たりの有無によらない），1＝案のとおりに進められない，
2＝引数の誤り．Python 3.9 以降の標準ライブラリと git（issue は gh も）だけで走る．
"""

from __future__ import annotations

import argparse
import codecs
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

# release-version の release.py も，このファイルの部品を使う．

SUBJECT_AIM, LINE_LIMIT = 50, 72
SHOWN = 20  # 一つのコミットに出す，私的な語の当たりの数
BODY_SHOWN = 8000  # issue の本文に出す字数
ISSUES_SHOWN, ISSUES_READ = 200, 1000  # 一覧に出す issue の数と，そのために読む件数（PR を含む）
PER_PAGE = 100  # GitHub が1回に返す件数の上限
DIFF_SHOWN = 2000  # --diff で一つのコミットに出す行数

API = "repos/{owner}/{repo}"  # gh コマンドが解く．解く先は，gh() が origin のリポジトリにする
ORIGIN = re.compile(  # origin の URL（https://host/owner/repo.git，git@host:owner/repo 等）
    r"(?:(?P<scheme>[a-z+]+)://(?:[^/@]*@)?(?P<host>(?!-)[^/:@]+)(?::\d+)?/"
    r"|(?:[^/:@]*@)?(?P<alias>(?!-)[^/:@]{2,}):)/?(?P<repo>[^/:]+/[^/]+?)(?:\.git)?/?")
SSH_HOSTS = {"ssh.github.com": "github.com"}  # SSH だけが使うホスト名 -> gh に渡すホスト名
TRAILER = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*: \S")  # 最後の段落だけで見る
SIGNATURE = re.compile(  # どの段落でも見る
    r"[A-Za-z-]+-by: |Claude-Session: |.*Generated with \[Claude Code\]", re.I)
ALLOWED = re.compile(r"BREAKING CHANGE: ")
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)(?:\s*:\s*|\s+)((?:[\w.-]+/[\w.-]+)?#\d+)", re.I)

CLUTTER = {".DS_Store", "Thumbs.db", "desktop.ini"}  # OS がフォルダに置くファイル
UNDERWAY = {"MERGE_HEAD": "マージ", "CHERRY_PICK_HEAD": "cherry-pick", "REVERT_HEAD": "revert"}

Entries = dict[str, tuple[str, str]]  # パス -> (モード, 中身の ID)


class Stop(Exception):
    """案のとおりに進められない理由．"""


@dataclass
class Commit:
    """案の中のコミット一つ．"""

    number: int
    message: str
    paths: list[str] = field(default_factory=list)
    partial: list[str] = field(default_factory=list)  # 変更の一部だけを入れるパス
    root: Path = Path()  # partial の，その時点の中身を持つフォルダ

    def covers(self, path: str) -> bool:
        return path in self.partial or any(within(path, whole) for whole in self.paths)


@dataclass
class Step:
    """組み立てたコミット一つ．"""

    commit: Commit
    before: str  # 親の tree
    after: str
    overwritten: list[str]  # ステージ済みの中身が作業ツリーと違うパス


def within(path: str, whole: str) -> bool:
    return whole == "." or path == whole or path.startswith(whole.rstrip("/") + "/")


def run(args: list[str], cwd: Path, env: dict[str, str] | None = None, data: bytes = b"",
        ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    done = subprocess.run(args, cwd=cwd, input=data, capture_output=True,
                          env={**os.environ, **(env or {})})
    if done.returncode not in ok:
        said = (done.stderr or done.stdout).decode("utf-8", "replace").strip()
        raise Stop(f"{' '.join(args[:3])} が失敗した（終了コード {done.returncode}）：{said}")
    return done


class Repo:
    """top で git を走らせる．env を渡すと，仮のインデックスと仮の置き場に向く．"""

    def __init__(self, top: Path, env: dict[str, str] | None = None) -> None:
        self.top, self.env = top, env or {}

    def bytes(self, *args: str, data: bytes = b"", **extra: str) -> bytes:
        return run(["git", *args], self.top, {**self.env, **extra}, data).stdout

    def text(self, *args: str, data: bytes = b"", **extra: str) -> str:
        return self.bytes(*args, data=data, **extra).decode("utf-8", "replace").strip()

    def holds(self, *args: str) -> bool:
        return run(["git", *args], self.top, self.env, ok=(0, 1, 128)).returncode == 0

    def names(self, *args: str) -> list[str]:
        out = self.bytes(*args).decode("utf-8", "surrogateescape")
        return [name for name in out.split("\0") if name]

    def git_path(self, name: str) -> Path:
        return self.top / self.text("rev-parse", "--git-path", name)

    def copy_index(self, to: Path, **extra: str) -> Repo:
        """インデックスの写しを向いた Repo．git diff は，読むだけでもインデックスを書き直しうる．"""
        real = self.git_path("index")
        if real.exists():  # 時刻も写す——git は index の時刻で，ファイルを読み直す要否を決める
            shutil.copy2(real, to)
        return Repo(self.top, {**self.env, **extra, "GIT_INDEX_FILE": str(to)})

    def with_paths(self, *args: str, paths: list[str]) -> None:
        """パスを glob と解かせず，数の上限も受けないよう，標準入力で渡す．"""
        if not paths:  # 空で渡すと，git は全体を指すと読む
            return
        self.bytes(*args, "--pathspec-from-file=-", "--pathspec-file-nul",
                   data="\0".join(paths).encode("utf-8", "surrogateescape"),
                   GIT_LITERAL_PATHSPECS="1")


def open_repo() -> Repo:
    found = run(["git", "rev-parse", "--show-toplevel"], Path.cwd())
    return Repo(Path(found.stdout.decode("utf-8").rstrip("\r\n")))


def tidy(message: str) -> str:
    """git が書き込むときと同じに，行末の空白・続く空行・前後の空行を除く．"""
    lines = "\n".join(line.rstrip() for line in message.splitlines())
    return re.sub(r"\n{3,}", "\n\n", lines).strip("\n")


def require_outside(folder: Path, repo: Repo) -> None:
    """案のフォルダが，git の見る所に無いことを確かめる（git が無視する所なら，中でもよい）．"""
    top, place = repo.top.resolve(), folder.resolve()
    if top in (place, *place.parents) and not repo.holds("check-ignore", "-q", str(place)):
        raise Stop(f"案のフォルダがリポジトリの中にある——外に置く：{folder}")


def read_plan(folder: Path, repo: Repo) -> list[Commit]:
    require_outside(folder, repo)
    parts: dict[int, dict[str, Path]] = {}
    for entry in folder.iterdir():
        if entry.name in CLUTTER:
            continue
        kind = "/" if entry.is_dir() else entry.suffix
        if not re.fullmatch(r"[1-9][0-9]*", entry.stem) or kind not in (".txt", ".paths", "/"):
            raise Stop(f"案のフォルダに，N.txt・N.paths・N/ のどれでもないものがある：{entry.name}")
        parts.setdefault(int(entry.stem), {})[kind] = entry
    if not parts:
        raise Stop(f"案が無い：{folder}")

    commits = []
    for number, part in sorted(parts.items()):
        if ".txt" not in part:
            raise Stop(f"{number}.txt（メッセージ）が無い")
        commit = Commit(number, tidy(part[".txt"].read_text("utf-8-sig")))
        if not commit.message:
            raise Stop(f"{number}.txt が空である")
        if ".paths" in part:
            lines = part[".paths"].read_text("utf-8-sig").splitlines()
            commit.paths = [line.strip() for line in lines if line.strip()]
        if "/" in part:
            commit.root = part["/"].resolve()
            commit.partial = [file.relative_to(part["/"]).as_posix()
                              for file in sorted(part["/"].rglob("*"))
                              if file.is_file() and file.name not in CLUTTER]
        if not commit.paths and not commit.partial:
            raise Stop(f"コミット {number} に入れるものが無い（{number}.paths も {number}/ も空）")
        both = sorted(set(commit.paths) & set(commit.partial))
        if both:
            raise Stop(f"コミット {number} で，丸ごとと一部の両方に挙げたパスがある：{'，'.join(both)}")
        commits.append(commit)
    return commits


def digest(chunks: list[bytes]) -> str:
    whole = hashlib.sha256()
    for chunk in chunks:
        whole.update(len(chunk).to_bytes(8, "big") + chunk)
    return whole.hexdigest()[:12]


def fingerprint(path: Path) -> bytes:
    """未追跡のファイルの中身を表す値．開けないファイルは，大きさと時刻で代える．"""
    if path.is_symlink():
        return os.fsencode(os.readlink(path))
    if not path.is_file():
        return b""
    whole = hashlib.sha256()
    try:
        with path.open("rb") as file:
            while chunk := file.read(1 << 20):
                whole.update(chunk)
    except OSError:
        seen = path.stat()
        return f"{seen.st_size}:{seen.st_mtime_ns}".encode()
    return whole.digest()


def contents(folder: Path) -> list[bytes]:
    """案のフォルダの，全ファイルのパスと中身．"""
    return [part for file in sorted(folder.rglob("*"))
            if file.is_file() and file.name not in CLUTTER
            for part in (file.relative_to(folder).as_posix().encode(), file.read_bytes())]


def state(repo: Repo, folder: Path) -> str:
    """HEAD・作業ツリー（未追跡の中身を含む）・案の状態を，点でつないだ一語にする．"""
    head = repo.text("rev-parse", "--short=12", "HEAD") if has_head(repo) else "none"
    with tempfile.TemporaryDirectory() as work:
        tree = [repo.bytes("ls-files", "-s", "-z"),
                repo.copy_index(Path(work, "index")).bytes(
                    "diff", "--full-index", "--no-ext-diff", "--no-textconv", "--no-color")]
    for name in repo.names("ls-files", "-o", "--exclude-standard", "-z"):
        tree += [name.encode("utf-8", "surrogateescape"), fingerprint(repo.top / name)]
    return f"{head}.{digest(tree)}.{digest(contents(folder))}"


def has_head(repo: Repo) -> bool:
    return repo.holds("rev-parse", "--verify", "--quiet", "HEAD")


def entries(repo: Repo) -> Entries:
    """インデックスの中身（衝突の残るパスを除く）．"""
    found = {}
    for entry in repo.names("ls-files", "-s", "-z"):
        meta, path = entry.split("\t", 1)
        mode, oid, conflict = meta.split()
        if conflict == "0":
            found[path] = (mode, oid)
    return found


def put(repo: Repo, new: dict[str, tuple[str, str] | None]) -> None:
    """インデックスの中身を直に置き換える（None なら除く）．除く方を先にすると，ファイルと
    フォルダが入れ替わる変更も通る．"""
    none = ("0", "0" * len(repo.text("write-tree")))
    lines = [f"{mode} {oid}\t{path}" for path, (mode, oid) in sorted(
        ((path, entry or none) for path, entry in new.items()), key=lambda item: item[1] != none)]
    repo.bytes("update-index", "-z", "--index-info",
               data="".join(line + "\0" for line in lines).encode("utf-8", "surrogateescape"))


def changed(repo: Repo, *which: str) -> list[str]:
    return repo.names("diff", *which, "--name-only", "--no-renames", "--no-ext-diff",
                      "--ignore-submodules=dirty", "-z")


def build(repo: Repo, commits: list[Commit], work: Path, scratch: bool
          ) -> tuple[Repo, list[Step], dict[str, str]]:
    """全コミットの tree を，本物のインデックスに触れずに組み立てる．返すのは，仮のインデックスを
    向いた Repo と，組み立てたコミットと，どのコミットにも入らない変更（パス -> 種類）である．
    scratch なら，作るオブジェクトもリポジトリに入れない．"""
    for name, what in UNDERWAY.items():
        if repo.git_path(name).exists():
            raise Stop(f"{what}の途中である——終えるか取りやめてから使う")

    env = {}
    if scratch:
        (work / "objects").mkdir()
        others = [str(repo.git_path("objects").resolve()),
                  os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES", "")]
        env = {"GIT_OBJECT_DIRECTORY": str(work / "objects"),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.pathsep.join(o for o in others if o)}
    final, staged = (repo.copy_index(work / name, **env) for name in ("final", "staged"))

    def covered(paths: list[str]) -> list[str]:
        return [path for path in paths if any(commit.covers(path) for commit in commits)]

    clash = covered(changed(final, "--diff-filter=U"))
    if clash:
        raise Stop(f"衝突が残っている——解消して git add してから使う：{'，'.join(clash)}")

    # final：全コミットの後の中身．本物の写しに git add するので，ステージだけが持つ変更（追跡を
    # やめたファイル・無視されるのに足したファイル・実行の可否・大文字小文字の改名）も残る．
    unstaged = changed(final)
    twice = set(unstaged) & set(changed(final, "--cached"))
    final.with_paths("add", "-u", paths=covered(unstaged))
    final.with_paths("add", paths=covered(final.names("ls-files", "-o", "--exclude-standard", "-z")))
    want = entries(final)

    # staged：HEAD から始め，コミットごとに want の中身を移す．
    staged.bytes("read-tree", *(["--reset", "HEAD"] if has_head(repo) else ["--empty"]))
    have = entries(staged)
    steps = []
    for commit in commits:
        before = staged.text("write-tree")
        moving = {path: want.get(path) for path in have.keys() | want.keys()
                  if have.get(path) != want.get(path) and path not in commit.partial
                  and commit.covers(path)}
        for whole in commit.paths:
            if not any(within(path, whole) for path in moving):
                raise Stop(f"コミット {commit.number} に挙げたパスに，変更が無い：{whole}")
        if moving:
            put(staged, moving)
        if commit.partial:
            # git add に任せて，改行などの変換を作業ツリーのファイルと同じにする．
            Repo(commit.root, {**staged.env, "GIT_WORK_TREE": str(commit.root),
                               "GIT_DIR": repo.text("rev-parse", "--absolute-git-dir")}
                 ).with_paths("add", "-f", paths=commit.partial)
            got = entries(staged)
            put(staged, {path: ((want.get(path) or have.get(path) or got[path])[0], got[path][1])
                         for path in commit.partial})
        have = entries(staged)
        after = staged.text("write-tree")
        if after == before:
            raise Stop(f"コミット {commit.number} に変更が無い")
        steps.append(Step(commit, before, after, sorted(filter(commit.covers, twice))))

    left = {path: "D" if path not in want else "A" if path not in have else "M"
            for path in have.keys() | want.keys() if have.get(path) != want.get(path)}
    flat = final.names("diff", "--name-status", "--no-renames", "--no-ext-diff", "-z")
    left.update(sorted(zip(flat[1::2], flat[::2])))  # 衝突は M と U の両方が出る——U を採る
    left.update(dict.fromkeys(final.names("ls-files", "-o", "--exclude-standard", "--directory",
                                          "--no-empty-directory", "-z"), "?"))
    return staged, steps, left


def decode(data: bytes) -> str:
    """UTF-8 でなければ，UTF-16（BOM 付き）と cp932 を試す．"""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", "replace")


def read_terms(repo: Repo) -> tuple[list[str], str]:
    """公にしない語と，その控えについて告げること．語そのものは出さない．"""
    own = ".claude/private-terms.txt"
    files, note = [Path.home() / own], ""
    if (repo.top / own).is_file():
        if repo.holds("check-ignore", "-q", own):
            files.append(repo.top / own)
        else:
            note = f"（{own} を git が無視していない——使わない）"
    lines = [line.strip() for file in files if file.is_file()
             for line in decode(file.read_bytes()).splitlines()]
    terms = sorted({line.casefold() for line in lines if line and not line.startswith("#")})
    return terms, (f"{len(terms)}語" if terms else "語が無い——検査していない") + note


def hits(text: str, terms: list[str]) -> list[int]:
    """語のどれかが始まる行の番号．語の中の空白は，改行にも当てる．"""
    if not terms:
        return []
    words = "|".join(r"\s+".join(map(re.escape, term.split())) for term in terms)
    folded = text.casefold()
    return sorted({folded.count("\n", 0, m.start()) + 1 for m in re.finditer(words, folded)})


def measure(commit: Commit) -> list[str]:
    """メッセージの，数えられる項の当たり．"""
    subject, *rest = commit.message.split("\n")
    found = []
    if len(subject) > SUBJECT_AIM:
        over = "上限の72字" if len(subject) > LINE_LIMIT else "目安の50字"
        found.append(f"件名が{over}を超える（{len(subject)}字）")
    if subject.endswith((".", "．", "。")):
        found.append("件名が句点で終わる")
    if rest and rest[0]:
        found.append("件名と本文の間に空行が無い")
    found += [f"{n}行目が72字を超える（{len(line)}字）" for n, line in enumerate(rest, 2)
              if len(line) > LINE_LIMIT]
    last = commit.message.split("\n\n")[-1].split("\n") if rest else []
    found += [f"トレーラの形の行：{line}" for line in dict.fromkeys(
        [line for line in rest if SIGNATURE.match(line)]
        + [line for line in last if TRAILER.match(line) and not ALLOWED.match(line)])]
    closing = list(dict.fromkeys(CLOSING.findall(commit.message)))
    if closing:
        found.append(f"既定のブランチに入ると閉じる issue：{'，'.join(closing)}")
    return found


def private_files(repo: Repo, before: str, after: str, terms: list[str]) -> list[str]:
    """コミットに入るファイルのうち，語を持つものの パス:行．パスの名前も見る．"""
    raw = repo.names("diff-tree", "-r", "-z", "--raw", "--no-renames", "--no-abbrev",
                     "--diff-filter=d", before, after)
    pairs = [(meta.split(), path) for meta, path in zip(raw[::2], raw[1::2])]
    files = [(meta[3], path) for meta, path in pairs if meta[1] != "160000"]
    found = [f"{path}（名前）" for _, path in files if hits(path, terms)]
    out = repo.bytes("cat-file", "--batch", data="".join(f"{oid}\n" for oid, _ in files).encode())
    at = 0
    for _, path in files:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        blob = out[end + 1:end + 1 + size]
        at = end + 1 + size + 1
        if b"\0" not in blob or blob.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            found += [f"{path}:{n}" for n in hits(decode(blob), terms)]
    return found


def capped(lines: list[str], limit: int) -> list[str]:
    return lines if len(lines) <= limit else [*lines[:limit], f"…ほか {len(lines) - limit}"]


def clipped(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]}\n…ほか {len(text) - limit}字"


def check(repo: Repo, folder: Path, diff: bool) -> None:
    commits = read_plan(folder, repo)
    terms, note = read_terms(repo)
    mark = state(repo, folder)
    split = sorted({path for commit in commits for path in commit.partial})
    with tempfile.TemporaryDirectory() as work:
        staged, steps, left = build(repo, commits, Path(work), scratch=True)
        print(f"控え：{mark}\n私的な語の控え：{note}")
        for step in steps:
            commit = step.commit
            subject, *rest = commit.message.split("\n")
            print(f"\n## {commit.number}　{subject}\n"
                  f"件名 {len(subject)}字，本文の最長 {max(map(len, rest), default=0)}字")
            found = measure(commit)
            found += [f"ステージ済みの中身が作業ツリーと違い，コミットの後に残らない：{path}"
                      for path in step.overwritten]
            lines = commit.message.split("\n")
            found += [f"私的な語（文面の{n}行目）：{lines[n - 1]}"
                      for n in hits(commit.message, terms)]
            if terms:
                files = private_files(staged, step.before, step.after, terms)
                found += [f"私的な語（ファイル）：{place}" for place in capped(files, SHOWN)]
            print("\n".join(f"- {line}" for line in found) or "- 当たりなし")
            show = ("diff", "--no-ext-diff", "--no-color", step.before, step.after)
            print(decode(staged.bytes("-c", "core.quotepath=false", *show, "--stat=100")).rstrip())
            if diff and split:
                text = decode(staged.bytes("--literal-pathspecs", *show, "--", *split))
                print("\n".join(capped(text.splitlines(), DIFF_SHOWN)))
        print("\n## どのコミットにも入らない変更\n"
              + ("\n".join(f"{kind} {path}" for path, kind in sorted(left.items())) or "（なし）"))


def record(repo: Repo, folder: Path, expected: str) -> None:
    def compare() -> None:
        now = state(repo, folder)
        if now != expected:
            old = expected.split(".")
            moved = [name for name, a, b in zip(("HEAD", "作業ツリー", "案"), old, now.split("."))
                     if a != b]
            raise Stop("控えと違うので，何もコミットしていない——"
                       + (f"変わったもの：{'・'.join(moved)}" if len(old) == 3 else "控えの形でない"))

    compare()
    if repo.git_path("index.lock").exists():
        raise Stop("別の git がインデックスを使っている（index.lock がある）ので，何もコミットしていない")
    with tempfile.TemporaryDirectory() as work:
        # 先に全部を組み立て，組み立てる間に変わっていないことを確かめる．この後に作業ツリーが
        # 変わっても（hook が書き換える等），コミットに入るのは組み立てた中身である．
        staged, steps, _ = build(repo, read_plan(folder, repo), Path(work), scratch=False)
        compare()
        for step in steps:
            message = step.commit.message
            staged.bytes("read-tree", "--reset", step.after)
            staged.bytes("commit", "-q", "--cleanup=whitespace", "-F", "-", data=message.encode())
            log = ("-c", "log.showSignature=false", "log", "-1", "--encoding=UTF-8")
            done = f"コミット {step.commit.number}（{repo.text(*log, '--format=%h')}）"
            wrong = [what for what, same in (
                ("メッセージ", tidy(repo.text(*log, "--format=%B")) == message),
                ("中身", repo.text("rev-parse", "HEAD^{tree}") == step.after)) if not same]
            print(f"{done}：{message.splitlines()[0]}"
                  + (f"（{'と'.join(wrong)}が案と違う）" if wrong else "（案と一致）"), flush=True)
            # 本物のインデックスは，コミットしたパスだけを新しい HEAD に揃える．
            try:
                repo.with_paths("reset", "-q", paths=repo.names(
                    "diff-tree", "--root", "--no-commit-id", "--name-only", "--no-renames", "-r",
                    "-z", "HEAD"))
            except Stop as error:
                raise Stop(f"{done}は済んだが，インデックスを揃えられなかった——このまま次のコミットを"
                           f"すると{done}を打ち消すので，先に git reset で揃える．{error}") from error
            if wrong:
                raise Stop(f"{done}の{'と'.join(wrong)}が案と違うので止めた——git の hook が"
                           "書き換えていないかを見る．後のコミットは作っていない")
    print("\n残った変更：\n" + (decode(repo.bytes(
        "-c", "core.quotepath=false", "status", "--short")).rstrip() or "（なし）"))


def has_origin(repo: Repo) -> bool:
    return "origin" in repo.text("remote").split()


@lru_cache(maxsize=None)
def origin_repo(repo: Repo) -> tuple[str, str] | None:
    """origin の push の先の (ホスト, owner/repo)．origin が無いか，URL からその二つを読めなければ None．

    ホストは，gh がリモートの URL から読むのと同じに読む．SSH の URL のホストは，ssh の設定が付けた
    別名でありうるので，ssh に解かせる——解けなければ，書かれたままを使う．
    """
    url = repo.text("remote", "get-url", "--push", "origin") if has_origin(repo) else ""
    found = ORIGIN.fullmatch(url)
    if not found:
        return None
    host = found["host"] or found["alias"]
    if found["alias"] or found["scheme"].endswith("ssh"):
        try:
            told = run(["ssh", "-G", host], repo.top).stdout.decode("utf-8", "replace")
        except (Stop, OSError):  # git は，PATH に無い ssh でも push できる（core.sshCommand 等）
            told = ""
        host = (re.findall(r"^hostname (\S+)", told, re.M) or [host])[-1]
        host = SSH_HOSTS.get(host.lower(), host)
    return host.lower().removeprefix("www."), found["repo"]


@lru_cache(maxsize=None)
def trusted(host: str) -> bool:
    """host が，gh の知る GitHub のホストか——github.com か，GH_HOST の名指すホストか，gh が
    ログインしているホストである．

    知らないホストへ gh api を向けると，環境変数のトークン（GH_ENTERPRISE_TOKEN）がそこへ送られる．
    ログインは，そのトークンを外した gh auth token の成否で見て，トークンは読まない．
    """
    if host in ("github.com", os.environ.get("GH_HOST", "").lower()):
        return True
    stored = {**os.environ, "GH_ENTERPRISE_TOKEN": "", "GITHUB_ENTERPRISE_TOKEN": ""}
    return subprocess.run(["gh", "auth", "token", "--hostname", host], env=stored,
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def gh(repo: Repo, path: str, method: str = "GET", body: dict | None = None) -> dict | list:
    """GitHub の REST API を呼ぶ．GraphQL を使う gh の副コマンドは，塞ぐ環境があるので使わない．

    ホストと，パスの {owner}/{repo} は，origin の push の先にする——gh に任せると，upstream の
    リモートを持つ fork では upstream に解きうるので，push の先と食い違う．origin から読めなければ，
    呼んだ側が環境変数 GH_REPO で送り先を名指しているときだけ，gh に任せる．
    """
    sent, data, env = [], b"", None
    if body is not None:
        sent, data = ["-X", method, "--input", "-"], json.dumps(body).encode()
    own = origin_repo(repo)
    try:
        if own:
            host, name = own
            if not trusted(host):
                raise Stop(f"origin のホスト {host} に，gh がログインしていない——GitHub のホストなら，"
                           f"gh auth login --hostname {host} をしてから使う")
            sent, env = ["--hostname", host, *sent], {"GH_REPO": name}
        elif not os.environ.get("GH_REPO"):
            raise Stop("origin が無いか，その URL から GitHub のリポジトリを読めない")
        return json.loads(run(["gh", "api", path, *sent], repo.top, env, data).stdout)
    except OSError as error:
        raise Stop(f"gh が使えない：{error}") from error
    except json.JSONDecodeError as error:
        raise Stop(f"gh api {path} の返事が JSON でない：{error}") from error


def repo_of(issue: dict) -> str:
    """GitHub が返した issue の，リポジトリの名前（owner/repo）．"""
    return issue["repository_url"].split("/repos/")[-1]


def open_issues(repo: Repo) -> None:
    """開いている issue の番号と題を，新しい順に出す．"""
    found, rest = [], True
    try:
        site = gh(repo, API)
        if not site["has_issues"]:  # fork は，作った時には無効になっている
            print(f"開いている issue（{site['full_name']}）：このリポジトリは issue を無効にしている")
            return
        for page in range(1, ISSUES_READ // PER_PAGE + 1):
            got = gh(repo, f"{API}/issues?state=open&per_page={PER_PAGE}&page={page}")
            # GitHub は PR も issue として返す．
            found += [f"{one['number']}\t{one['title']}" for one in got
                      if "pull_request" not in one]
            rest = len(got) == PER_PAGE
            if not rest or len(found) >= ISSUES_SHOWN:
                break
    except Stop as error:
        raise Stop(f"開いている issue の一覧を読めない——{error}") from error
    shown = found[:ISSUES_SHOWN]
    print(f"開いている issue（{site['full_name']}．新しい順）：{len(shown)}件"
          + ("——下の一覧より古いものがあっても，出していない"
             if rest or len(found) > ISSUES_SHOWN else ""))
    print("\n".join(shown))


def issue(repo: Repo, numbers: list[int]) -> None:
    if not numbers:
        open_issues(repo)
        return
    failed = []
    for number in numbers:
        try:
            got = gh(repo, f"{API}/issues/{number}")
        except Stop as error:
            failed.append(f"#{number} を読めない——{error}")
            continue
        body = (got.get("body") or "（本文なし）").replace("\r\n", "\n")
        kind = "PR" if "pull_request" in got else "issue"
        print(f"## {repo_of(got)}#{number}（{kind}，{got['state']}）{got['title']}\n\n"
              f"{clipped(body, BODY_SHOWN)}\n")
    if failed:
        raise Stop("\n".join(failed))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    does = parser.add_subparsers(dest="does", required=True, metavar="issue|check|commit")
    one = does.add_parser("issue", help="issue の状態・題・本文か，開いている issue の一覧を出す")
    one.add_argument("numbers", nargs="*", type=int, metavar="番号",
                     help="読む issue．渡さなければ，開いている issue の番号と題を出す")
    two = does.add_parser("check", help="案を仮の置き場で組み立てて測り，控えを出す")
    two.add_argument("folder", type=Path, metavar="案のフォルダ")
    two.add_argument("--diff", action="store_true",
                     help="どれかのコミットで分けたファイルの，コミットごとの差分も出す")
    three = does.add_parser("commit", help="控えが一致すれば，案のとおりにコミットする")
    three.add_argument("folder", type=Path, metavar="案のフォルダ")
    three.add_argument("--state", required=True, metavar="控え", help="check が出した控え")
    args = parser.parse_args()
    if args.does != "issue" and not args.folder.is_dir():
        parser.error(f"フォルダが見つからない：{args.folder}")
    try:
        repo = open_repo()
        if args.does == "issue":
            issue(repo, args.numbers)
        elif args.does == "check":
            check(repo, args.folder, args.diff)
        else:
            record(repo, args.folder, args.state)
    except (Stop, OSError, UnicodeDecodeError) as error:
        sys.stdout.flush()
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
