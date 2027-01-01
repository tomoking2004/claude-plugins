"""リリースの材料を集め，案を確かめ，承認された案のとおりに公開する．

  survey   リリース単位ごとの直近のタグ・コミット・版の参照箇所と，origin との差と，GitHub の
           デフォルトブランチ・About 欄・直近のリリースノートを出す（fetch する）
  show     タグの注釈・指すコミットの文面・リリースノートを，手本として出す
  check    案を今の状態に当てて確かめ，控えを出す（リポジトリにも GitHub にも何も書かない）
  publish  控えが今の状態と一致するときだけ，bump コミット・タグ・push・About 欄・ノートの順に
           行い，書いたものを取り直して案と照らす

案は，リポジトリの外のフォルダに置く．N はリリース単位の順の番号である．
  N/tag.txt         タグの名前
  N/annotation.txt  タグの注釈の全文（無ければ，注釈の無いタグを打つ）
  N/commit.txt      bump コミットの文面の全文（無ければ，コミットを作らず今の HEAD にタグを打つ）
  N/edits.txt       版を書き換える行．1行に一つ「パス:行番号 旧 新」（パスはリポジトリ最上位から）
  N/files/          行の置き換えで済まないファイルの，書き換えた後の中身の全文．最上位からと同じ並び
  N/title.txt       リリースノートのタイトル
  N/notes.md        リリースノートの本文
  N/prerelease.txt  プレリリースとして公開する印（中身は見ない．無ければ，正式版として公開する）
  about.json        About 欄のうち変える項目（description・homepage・topics）だけを持つ JSON

check が出すのは判断の材料で，判定ではない．控えは，HEAD・ブランチ・作業ツリー・タグ・案の
状態を表す．publish が途中で止まれば，check からやり直すと，済んだ分を飛ばして続きを行う．
GitHub への書き込みと，このリポジトリについての照会は，origin の push の先のリポジトリへ送る．
終了コード：0＝済んだ（check は当たりの有無によらない），1＝進められない，2＝引数の誤り．
Python 3.9 以降の標準ライブラリと git・gh だけで走る．
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass, field
from itertools import takewhile
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True  # 導入先のプラグインのフォルダに __pycache__ を作らない
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "commit-changes" / "scripts"))

from commits import (  # noqa: E402
    API, CLOSING, CLUTTER, Commit, Repo, Stop, capped, clipped, contents, decode, digest, gh,
    has_head, has_origin, hits, measure, open_repo, origin_repo, read_terms, require_outside, run,
    tidy)

COMMITS_SHOWN, FILES_SHOWN, REFS_SHOWN, VERSIONS_SHOWN = 100, 12, 20, 5  # 一覧に出す件数
LINE_SHOWN = 100  # 版の現れる行に出す字数
NOTES_SHOWN = 8000  # 一つのノートに出す字数
RETRY_WAIT = 5  # push の後，issue が閉じるのを待つ秒数
TAGS_PER_PUSH = 3  # 一度にこれより多く push すると，GitHub はタグのイベントを作らない

VERSION = re.compile(r"\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.+-]+)?")
TAGGED = re.compile(  # タグの中の版と，その続き．三つ以上の数から成る版を先に採る
    r".*?(?<![0-9.])\d+(?:\.\d+){2,}(?P<long>.*)|(?:.*[^0-9.])?(?:\d+\.\d+|v\d+)(?P<short>.*)")
EARLY = re.compile(r"-|[._]?(?:(?:a|b|c|m|cr)\.?\d|rc|alpha|beta|pre|dev)", re.I)  # プレリリースの続き
MANIFEST = re.compile(r"(?:.*/)?(?:package\.json|pyproject\.toml|Cargo\.toml|plugin\.json)")
FIELD = re.compile(r"""^\s*["']?version["']?\s*[:=]\s*["']([^"']+)["']""", re.M)
EDIT = re.compile(r"(?P<path>.+):(?P<line>[1-9]\d*)\s+(?P<old>\S+)\s+(?P<new>\S+)")
TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
SIGNED = re.compile(r"^-----BEGIN [A-Z ]*SIGNATURE-----.*", re.M | re.S)  # 署名は注釈に数えない
PARTS = {"tag.txt", "annotation.txt", "commit.txt", "edits.txt", "files", "title.txt", "notes.md",
         "prerelease.txt"}
ABOUT = {"description": "", "homepage": "", "topics": []}  # 項目 -> 空のときの値
STATES = ("HEAD", "ブランチ", "作業ツリー", "タグ", "案")


@dataclass
class Edit:
    """版を書き換える行一つ．"""

    path: str
    line: int
    old: str
    new: str
    count: int = 0  # 行の中で書き換えた数


@dataclass
class Unit:
    """案の中のリリース単位一つ．"""

    number: int
    tag: str
    title: str
    notes: str
    prerelease: bool
    annotation: str | None = None
    message: str | None = None
    edits: list[Edit] = field(default_factory=list)
    files: dict[str, bytes] = field(default_factory=dict)  # パス -> 書き換えた後の中身

    def paths(self) -> list[str]:
        return sorted({edit.path for edit in self.edits} | self.files.keys())


@dataclass
class Plan:
    units: list[Unit]
    about: dict


# ---- 案を読む

def read_text(file: Path) -> str:
    return file.read_text("utf-8-sig").strip("\n")


def read_edits(file: Path) -> list[Edit]:
    edits = []
    for line in filter(str.strip, read_text(file).split("\n")):
        found = EDIT.fullmatch(line.strip())
        if not found:
            raise Stop(f"{file.parent.name}/edits.txt に「パス:行番号 旧 新」の形でない行がある：{line}")
        if found["old"] == found["new"]:
            raise Stop(f"{file.parent.name}/edits.txt に，旧と新が同じ行がある：{line}")
        edits.append(Edit(found["path"], int(found["line"]), found["old"], found["new"]))
    return edits


def read_unit(folder: Path) -> Unit:
    number = int(folder.name)
    extra = sorted(e.name for e in folder.iterdir() if e.name not in PARTS | CLUTTER)
    if extra:
        raise Stop(f"{number}/ に，案の部品でないものがある：{'，'.join(extra)}")
    need = [name for name in ("tag.txt", "title.txt", "notes.md")
            if not (folder / name).is_file() or not read_text(folder / name).strip()]
    if need:
        raise Stop(f"{number}/ に無いか，空である：{'，'.join(need)}")
    unit = Unit(number, tag=read_text(folder / "tag.txt").strip(),
                title=read_text(folder / "title.txt").strip(), notes=read_text(folder / "notes.md"),
                prerelease=(folder / "prerelease.txt").is_file())
    if (folder / "annotation.txt").is_file():
        unit.annotation = tidy(read_text(folder / "annotation.txt"))
    if (folder / "commit.txt").is_file():
        unit.message = tidy(read_text(folder / "commit.txt"))
    if "" in (unit.annotation, unit.message):
        raise Stop(f"{number}/ の annotation.txt か commit.txt が空である")
    if (folder / "edits.txt").is_file():
        unit.edits = read_edits(folder / "edits.txt")
    root = folder / "files"
    unit.files = {file.relative_to(root).as_posix(): file.read_bytes()
                  for file in sorted(root.rglob("*"))
                  if file.is_file() and file.name not in CLUTTER}
    if bool(unit.paths()) != bool(unit.message):
        raise Stop(f"{number}/ は，書き換え（edits.txt か files/）と commit.txt の片方だけを持つ")
    return unit


def read_plan(folder: Path, repo: Repo) -> Plan:
    require_outside(folder, repo)
    about, units = {}, []
    for entry in sorted(folder.iterdir()):
        if entry.is_dir() and re.fullmatch(r"[1-9][0-9]*", entry.name):
            units.append(read_unit(entry))
        elif entry.name == "about.json":
            try:
                about = json.loads(entry.read_text("utf-8-sig"))
            except json.JSONDecodeError as error:
                raise Stop(f"about.json を読めない：{error}") from error
        elif entry.name not in CLUTTER:
            raise Stop(f"案のフォルダに，N/ でも about.json でもないものがある：{entry.name}")
    if not units:
        raise Stop(f"案が無い：{folder}")
    if not isinstance(about, dict) or not about.keys() <= ABOUT.keys():
        raise Stop(f"about.json が持てるのは {'・'.join(ABOUT)} だけである")
    about = {key: value or ABOUT[key] for key, value in about.items()}
    if not all(isinstance(value, type(ABOUT[key])) for key, value in about.items()):
        raise Stop("about.json の topics は配列，ほかは文字列で書く")
    units.sort(key=lambda unit: unit.number)
    tags = [unit.tag for unit in units]
    if len(set(tags)) < len(tags):
        raise Stop("同じ名前のタグが，二つ以上の単位にある")
    return Plan(units, about)


# ---- git と GitHub

def message_of(repo: Repo, commit: str) -> str:
    return tidy(repo.text("-c", "log.showSignature=false", "log", "-1", "--encoding=UTF-8",
                          "--format=%B", commit))


def annotation_of(repo: Repo, tag: str) -> str | None:
    """タグの注釈．注釈の無いタグなら None．"""
    kind, _, text = repo.text("for-each-ref", "--format=%(objecttype)%0a%(contents)",
                              f"refs/tags/{tag}").partition("\n")
    return tidy(SIGNED.sub("", text)) if kind == "tag" else None


def exists(repo: Repo, name: str) -> bool:
    """name の指すもの（参照かコミット）が在るか．git が失敗すれば，無いとは読まずに止まる．"""
    found = run(["git", "rev-parse", "--verify", "--quiet", name], repo.top, repo.env, ok=(0, 1))
    return found.returncode == 0


def has_tag(repo: Repo, tag: str) -> bool:
    return exists(repo, f"refs/tags/{tag}")


def require_own_tags(repo: Repo, plan: Plan) -> None:
    """案と同じ名前のタグが origin にあれば，前の publish が push した，手元のタグそのものだと確かめる．"""
    if not has_origin(repo):
        return
    names = [f"refs/tags/{unit.tag}" for unit in plan.units]
    for row in repo.text("ls-remote", "origin", *names).splitlines():
        there, name = row.split("\t")
        if name in names and not (exists(repo, name) and repo.text("rev-parse", name) == there):
            raise Stop(f"タグ {name.removeprefix('refs/tags/')} が origin に既にあり，手元に無いか，手元の"
                       "ものと違う——別の版なら名前を変え，同じ公開の続きなら origin のタグを取り込んで，"
                       "check からやり直す")


def branch(repo: Repo) -> str:
    return repo.text("branch", "--show-current")


def upstream(repo: Repo) -> str | None:
    """今のブランチの，origin での先頭を指す名前．まだ無ければ None．"""
    here = branch(repo)
    name = f"refs/remotes/origin/{here}"
    return name if here and exists(repo, name) else None


def fetch(repo: Repo, *options: str) -> None:
    """origin の全ブランチを取り直す．一つのブランチだけを追う clone でも，遅れを見落とさない．"""
    repo.text("fetch", "-q", *options, "origin", "+refs/heads/*:refs/remotes/origin/*")


def behind(repo: Repo) -> int:
    there = upstream(repo)
    return int(repo.text("rev-list", "--count", f"HEAD..{there}")) if there else 0


def release_at(repo: Repo, where: str) -> dict | None:
    """releases/<where> のリリース．無ければ None．"""
    try:
        return gh(repo, f"{API}/releases/{where}")
    except Stop as error:
        if "HTTP 404" not in str(error):
            raise
        gh(repo, API)  # リポジトリごと引けなければ，リリースが無いとは読めない
        return None


def release_of(repo: Repo, tag: str) -> dict | None:
    return release_at(repo, f"tags/{quote(tag, safe='')}")


def looks_early(tag: str) -> bool:
    """タグの版が，プレリリース（1.0.0-rc.1，1.0.0rc1 等）の形か．形だけでは決まらないので，目安である．"""
    version = TAGGED.fullmatch(tag)
    return bool(version and EARLY.match(version["long"] or version["short"] or ""))


def same_text(ours: str, theirs: str | None) -> bool:
    return ours.strip() == (theirs or "").replace("\r\n", "\n").strip()


# ---- 版の参照箇所

def whole(version: str) -> re.Pattern:
    """版が，別の版の一部（0.1.2 に対する 10.1.2 や 0.1.23）でなく現れる所．"""
    return re.compile(rf"(?<![0-9.]){re.escape(version)}(?![0-9]|\.[0-9])")


def nearness(path: str, place: str) -> int:
    """二つのパスが，最上位から揃う階層の数．"""
    pairs = zip(path.split("/"), Path(place).as_posix().split("/"))
    return sum(1 for _ in takewhile(lambda pair: pair[0] == pair[1], pairs))


def lines_with(version: str, content: bytes) -> list[tuple[int, str]]:
    """版が現れる行の番号と，行．バイナリは見ない．"""
    lines = [] if b"\0" in content else content.decode("utf-8", "replace").split("\n")
    return [(n, line.strip()) for n, line in enumerate(lines, 1) if whole(version).search(line)]


def references(repo: Repo, version: str, near: list[str]) -> list[tuple[str, int, str]]:
    """版が現れる追跡ファイルの (パス, 行番号, 行)．near に近い所から並べる．"""
    done = run(["git", "grep", "--no-color", "--no-column", "-nIzF", "-e", version], repo.top,
               ok=(0, 1))
    found = []
    for row in done.stdout.decode("utf-8", "surrogateescape").split("\n"):
        path, line, text = (row.split("\0", 2) + ["", ""])[:3]
        if line and whole(version).search(text):
            found.append((path, int(line), text.strip()))
    return sorted(found, key=lambda ref: (
        -max((nearness(ref[0], place) for place in near), default=0), ref[0], ref[1]))


def listed(refs: list[tuple[str, int, str]]) -> list[str]:
    return capped([f"{path}:{line}　{text[:LINE_SHOWN]}" for path, line, text in refs], REFS_SHOWN)


# ---- survey と show

def units_of(repo: Repo, pattern: str, paths: list[str]) -> list[tuple[str, list[str]]]:
    """単位ごとの (タグに当たる glob, パス)．除くパスは，どの単位にも効かせる．"""
    without = [path for path in paths if path.startswith(":")]
    where = []
    for path in (path for path in paths if not path.startswith(":")):
        # シェルが展開しなかった glob は，ここで展開する．
        found = [path] if not re.search(r"[*?[]", path) else sorted(
            hit.relative_to(repo.top).as_posix() for hit in repo.top.glob(path) if hit.is_dir())
        if not found or not all((repo.top / one).exists() for one in found):
            raise Stop(f"パスが無い：{path}")
        where += [Path(one).as_posix() for one in found]
    if not where:
        raise Stop("単位のパスが無い")
    if "{}" not in pattern:
        return [(pattern, where + without)]
    # シェルが展開した glob には，単位にならないファイルも混じる．
    folders = [path for path in where if (repo.top / path).is_dir()]
    if not folders:
        raise Stop("単位のパスに，フォルダが無い")
    return [(pattern.replace("{}", Path(path).name), [path, *without]) for path in folders]


def versions_of(repo: Repo, tag: str, where: list[str]) -> list[str]:
    """単位が名乗る版——直近のタグの版と，マニフェストの版．"""
    versions = VERSION.findall(tag)[:1]
    for path in repo.names("ls-files", "-z", "--", *where):
        if MANIFEST.fullmatch(path) and (repo.top / path).is_file():
            versions += FIELD.findall((repo.top / path).read_text("utf-8", "replace"))[:1]
    return list(dict.fromkeys(versions))


def nearest_tag(repo: Repo, glob: str) -> str:
    """glob に当たるタグのうち，HEAD から辿れる最も近いもの．無ければ空．"""
    describe = ("describe", "--tags", "--abbrev=0", "--match", glob, "HEAD")
    return repo.text(*describe) if repo.holds(*describe) else ""


def commits_since(repo: Repo, tag: str, where: list[str]) -> list[tuple[str, list[str]]]:
    """where に触れた，タグより後の（タグが空なら全ての）コミットの (ID と件名, 触れたファイル)．"""
    log = repo.bytes("-c", "core.quotepath=false", "-c", "log.showSignature=false", "log",
                     "--full-history", "--no-merges", "--name-only", "--encoding=UTF-8",
                     "--format=%x00%h %s", f"{tag}..HEAD" if tag else "HEAD",
                     "--", *where).decode("utf-8", "replace")
    found = []
    for part in filter(str.strip, log.split("\0")):
        subject, *names = part.strip().split("\n")
        found.append((subject, [name for name in names if name]))
    return found


def print_unit(repo: Repo, where: list[str], tag: str,
               commits: list[tuple[str, list[str]]]) -> None:
    """単位一つの，コミットと，版の現れる所を出す．"""
    blocks = ["\n".join([subject, *(f"    {name}" for name in capped(names, FILES_SHOWN))])
              for subject, names in commits]
    print("\n".join(capped(blocks, COMMITS_SHOWN)))
    versions = versions_of(repo, tag, where)
    for version in versions[:VERSIONS_SHOWN]:
        refs = listed(references(repo, version, where))
        print(f"\n{version} の現れる所：\n" + ("\n".join(refs) or "（なし）"))
    if len(versions) > VERSIONS_SHOWN:
        print(f"\n…ほか {len(versions) - VERSIONS_SHOWN}つの版")


def survey(repo: Repo, pattern: str, paths: list[str]) -> None:
    if not has_head(repo):
        raise Stop("コミットが1件も無い")
    if repo.text("rev-parse", "--is-shallow-repository") == "true":
        raise Stop("浅い clone なので，タグとコミットが揃わない——git fetch --unshallow --tags をしてから使う")
    units = units_of(repo, pattern, paths)
    site = None
    if has_origin(repo):
        fetch(repo)
        there = upstream(repo)
        ahead = repo.text("rev-list", "--count", f"{there}..HEAD") if there else "全て"
        print(f"origin の {branch(repo) or '（ブランチなし）'} に対し，"
              f"未 push {ahead}，遅れ {behind(repo)}")
        try:
            site = gh(repo, API)
            print(f"GitHub の {site['full_name']}：デフォルトブランチ {site['default_branch']}")
        except Stop as error:
            print(f"GitHub：取得不可——{error}")
    else:
        print("origin が無い")
    unchanged = []
    for glob, where in units:
        tag, tags = nearest_tag(repo, glob), repo.text("tag", "-l", glob).split()
        commits = commits_since(repo, tag, where)
        if tag:
            known = f"直近のタグ {tag}"
        elif tags:
            known = f"HEAD から辿れるタグが無い（当たるタグは {len(tags)}件）"
        else:
            known = "タグが無い"
        if commits or (tags and not tag):
            print(f"\n## {glob}　{known}，コミット {len(commits)}件")
            print_unit(repo, where, tag, commits)
        else:
            unchanged.append(tag or f"{glob}（タグもコミットも無い）")
    if unchanged:
        print(f"\n変更なし：{'，'.join(unchanged)}")
    if site:
        print_site(repo, site)


def print_site(repo: Repo, site: dict) -> None:
    """About 欄の現状と，直近のリリースノートを出す．"""
    print("\n## About 欄の現状")
    for key, value in about_of(site).items():
        shown = "，".join(value) if key == "topics" else value
        print(f"{key}：{shown or '（空）'}")
    try:
        note = note_of(release_at(repo, "latest"))
    except Stop as error:
        note = f"（取得不可——{error}）"
    print(f"\n## 直近のリリースノート（様式の手本）\n{note}")


def note_of(release: dict | None) -> str:
    """リリースノートの，タイトルと本文．"""
    if release is None:
        return "（なし）"
    body = (release["body"] or "").replace("\r\n", "\n").strip()
    return f"{release['name'] or '（題なし）'}\n\n{clipped(body, NOTES_SHOWN)}"


def show(repo: Repo, tags: list[str]) -> None:
    failed = []
    for tag in tags:
        if not has_tag(repo, tag):
            failed.append(f"タグが無い：{tag}")
            continue
        annotation = annotation_of(repo, tag)
        print(f"## {tag}\n\n### 注釈\n{'（注釈なし）' if annotation is None else annotation}\n\n"
              f"### 指すコミットの文面\n{message_of(repo, f'refs/tags/{tag}^{{commit}}')}\n")
        try:
            print(f"### ノート\n{note_of(release_of(repo, tag))}\n")
        except Stop as error:
            failed.append(f"{tag} のノートを読めない——{error}")
    if failed:
        raise Stop("\n".join(failed))


# ---- check と publish の土台

def state(repo: Repo, folder: Path) -> str:
    """STATES の順の状態を，点でつないだ一語にする．作業ツリーは，変わったパスだけを見る（書き換える
    ファイルが清潔なことは，bumped が確かめる）．"""
    return ".".join((repo.text("rev-parse", "--short=12", "HEAD"), *map(digest, (
        [branch(repo).encode()],
        [repo.bytes("--no-optional-locks", "status", "--porcelain", "-z")],
        [repo.bytes("for-each-ref", "refs/tags")],
        contents(folder)))))


def rewrite(content: bytes, edit: Edit) -> tuple[bytes, int]:
    """行一つの版を書き換えた中身と，書き換えた数．"""
    lines = content.split(b"\n")
    if edit.line > len(lines):
        return content, 0
    text, count = whole(edit.old).subn(
        lambda _: edit.new, lines[edit.line - 1].decode("utf-8", "surrogateescape"))
    lines[edit.line - 1] = text.encode("utf-8", "surrogateescape")
    return b"\n".join(lines), count


def is_bump(repo: Repo, unit: Unit, commit: str) -> bool:
    """commit が，この単位の bump コミットそのもの（文面・触れたパス・中身）か．"""
    def blob(at: str, path: str) -> bytes | None:
        """at の時点の中身．パスがその時点に無ければ None．"""
        if path not in repo.names("ls-tree", "-r", "-z", "--name-only", at, "--", path):
            return None
        return repo.bytes("show", f"{at}:{path}").replace(b"\r\n", b"\n")

    if message_of(repo, commit) != unit.message or not exists(repo, f"{commit}^"):
        return False
    names = repo.names("diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "-z",
                       commit)
    if not names or not set(names) <= set(unit.paths()):
        return False
    want = {path: content.replace(b"\r\n", b"\n") for path, content in unit.files.items()}
    for edit in unit.edits:
        if edit.path not in want:
            want[edit.path] = blob(f"{commit}^", edit.path)
        if want[edit.path] is None:
            return False
        want[edit.path], _ = rewrite(want[edit.path], edit)
    return all(blob(commit, path) == content for path, content in want.items())


def committed(repo: Repo, plan: Plan, unit: Unit) -> str | None:
    """この単位のタグを打つコミットが既にあれば，その ID．途中で止まった公開を続けるときに要る．"""
    if has_tag(repo, unit.tag):
        target = repo.text("rev-parse", f"refs/tags/{unit.tag}^{{commit}}")
        if annotation_of(repo, unit.tag) != unit.annotation or (
                unit.message and not is_bump(repo, unit, target)):
            raise Stop(f"タグ {unit.tag} が既にあり，注釈か，指すコミットが案と違う")
        if not repo.holds("merge-base", "--is-ancestor", target, "HEAD"):
            raise Stop(f"タグ {unit.tag} の指すコミットが，今のブランチに無い——タグが origin に"
                       "無ければ，消して check からやり直す")
        return target
    if unit.message:
        # 先頭に続けて並ぶ，案の bump コミットの中だけを探す．間に別のコミットがあれば，それが
        # bump を取り消したかもしれない．
        messages = {other.message for other in plan.units}
        for commit in repo.text("rev-list", f"--max-count={len(plan.units)}", "HEAD").split():
            if is_bump(repo, unit, commit):
                return commit
            if message_of(repo, commit) not in messages:
                break
    return None


def bumped(repo: Repo, unit: Unit, overlay: dict[str, bytes]) -> dict[str, bytes]:
    """単位の書き換えの後の中身（パス -> 中身）．overlay は，前の単位が書き換えた中身．"""
    for path in unit.paths():
        if repo.top.resolve() not in (repo.top / path).resolve().parents:
            raise Stop(f"リポジトリの外を指すパスがある：{path}")
        if repo.bytes("--no-optional-locks", "--literal-pathspecs", "status", "--porcelain",
                      "--untracked-files=all", "--ignored", "--", path):
            raise Stop(f"書き換えるファイルに，未コミットの変更があるか，git が無視している：{path}")
    new = dict(unit.files)
    for edit in unit.edits:
        if edit.path in unit.files:
            raise Stop(f"edits.txt と files/ の両方に挙げたパスがある：{edit.path}")
        if edit.path not in new:
            if edit.path not in overlay and repo.names(
                    "--literal-pathspecs", "ls-files", "-z", "--", edit.path) != [edit.path]:
                raise Stop(f"書き換えるファイルが無いか，git の示すパスと綴りが違う：{edit.path}")
            new[edit.path] = (overlay[edit.path] if edit.path in overlay
                              else (repo.top / edit.path).read_bytes())
        new[edit.path], edit.count = rewrite(new[edit.path], edit)
        if not edit.count:
            line = b"".join(new[edit.path].split(b"\n")[edit.line - 1:edit.line])
            done = whole(edit.new).search(line.decode("utf-8", "surrogateescape"))
            raise Stop(f"{edit.path} の {edit.line}行目に {edit.old} が無い"
                       + (f"（既に {edit.new} になっている）" if done else ""))
    return new


def named_issues(repo: Repo, plan: Plan) -> list[str]:
    """push するコミットの文面が，閉じる語で名指す番号．他のリポジトリのものは owner/repo#N で表す．"""
    there = upstream(repo)
    pushed = repo.text("log", "--encoding=UTF-8", "--format=%B",
                       f"{there}..HEAD" if there else "HEAD")
    texts = [pushed, *(unit.message or "" for unit in plan.units)]
    own = origin_repo(repo)
    names = {}
    for found in CLOSING.findall("\n".join(texts)):
        where, number = found.split("#")
        if own and where.casefold() == own[1].casefold():
            where = ""
        name = f"{where}#{int(number)}"
        names.setdefault(name.casefold(), name)
    return list(names.values())


def issue_of(repo: Repo, name: str) -> dict:
    where, number = name.split("#")
    return gh(repo, f"{f'repos/{where}' if where else API}/issues/{number}")


def closing(repo: Repo, plan: Plan) -> tuple[list[str], dict[str, str], str]:
    """push で閉じる issue の番号と，ほかの番号とその理由と，GitHub に届かなかった理由．"""
    names = named_issues(repo, plan) if has_origin(repo) else []
    if not names:
        return [], {}, ""
    try:
        gh(repo, API)
    except Stop as error:
        return [], dict.fromkeys(names, "確かめていない"), str(error)
    closes, others = [], {}
    for name in names:
        try:
            got = issue_of(repo, name)
        except Stop:
            others[name] = "引けない"
            continue
        if "pull_request" in got:
            others[name] = "PR"
        elif got["state"] != "open":
            others[name] = "閉じ済み"
        else:
            closes.append(name)
    return closes, others, ""


def about_of(site: dict) -> dict:
    """GitHub のリポジトリの情報のうち，About 欄の項目．"""
    return {key: site.get(key) or empty for key, empty in ABOUT.items()}


def about_now(repo: Repo) -> dict:
    return about_of(gh(repo, API))


def about_differs(now: dict, want: dict) -> list[str]:
    return [key for key in ABOUT if key in want
            and (set(now[key]) != set(want[key]) if key == "topics"
                 else now[key].strip() != want[key].strip())]


# ---- check

def check_done(repo: Repo, plan: Plan, unit: Unit, done: str) -> list[str]:
    """前の publish が済ませた分を出す．返すのは当たり．"""
    made = "タグも" if has_tag(repo, unit.tag) else "bump コミットは"
    print(f"{made}既にある（{done[:7]}）——publish は作り直さない")
    messages = {other.message for other in plan.units}
    later = [commit for commit in repo.text("rev-list", f"{done}..HEAD").split()
             if message_of(repo, commit) not in messages]
    return [f"そのコミットより後に，案に無いコミットが {len(later)}件ある"] if later else []


def check_edits(repo: Repo, unit: Unit, overlay: dict[str, bytes]) -> None:
    """書き換えた後の行と，旧バージョンの残る所を出し，書き換えた中身を overlay に足す．"""
    new = bumped(repo, unit, overlay)
    overlay.update(new)
    print("書き換え：")
    for edit in unit.edits:
        line = new[edit.path].split(b"\n")[edit.line - 1].decode("utf-8", "replace").strip()
        print(f"  {edit.path}:{edit.line}　{line[:LINE_SHOWN]}")
    for path in unit.files:
        print(f"  {path}（中身の全文）")
    fixed = {(edit.path, edit.line) for edit in unit.edits}
    for old in dict.fromkeys(edit.old for edit in unit.edits):
        left = [(path, *hit) for path, content in unit.files.items()
                for hit in lines_with(old, content)]
        left += [ref for ref in references(repo, old, unit.paths())
                 if ref[:2] not in fixed and ref[0] not in unit.files]
        print(f"{old} の残る所：\n" + ("\n".join(f"  {ref}" for ref in listed(left)) or "  （なし）"))
    if not unit.edits:
        print("旧バージョンの残る所：edits.txt が無いので，調べていない")


def check_texts(unit: Unit, terms: list[str]) -> list[str]:
    """単位の文面と書き換えの当たり．"""
    found = measure(Commit(unit.number, unit.message)) if unit.message else []
    found += [f"1行の中の {edit.count}か所を書き換える：{edit.path}:{edit.line}"
              for edit in unit.edits if edit.count > 1]
    found += [f"タグの名前に新しい版が無い：{edit.new}（{edit.path}:{edit.line}）"
              for edit in unit.edits if not whole(edit.new).search(unit.tag)]
    if looks_early(unit.tag) != unit.prerelease:
        found.append("版の形はプレリリースに見えるが，prerelease.txt が無い" if not unit.prerelease
                     else "版の形はプレリリースに見えないが，prerelease.txt がある")
    for name, text in (("tag.txt", unit.tag), ("annotation.txt", unit.annotation),
                       ("commit.txt", unit.message), ("title.txt", unit.title),
                       ("notes.md", unit.notes)):
        found += [f"私的な語：{unit.number}/{name} の{n}行目" for n in hits(text or "", terms)]
    for path, content in unit.files.items():
        if b"\0" not in content:
            found += capped([f"私的な語：{unit.number}/files/{path} の{n}行目"
                             for n in hits(decode(content), terms)], REFS_SHOWN)
    return found


def check_about(repo: Repo, want: dict, terms: list[str]) -> None:
    try:
        now = about_now(repo) if has_origin(repo) else ABOUT
        for key in about_differs(now, want):
            print(f"{key}：{now[key] or '（空）'} → {want[key] or '（空）'}")
        if not about_differs(now, want):
            print("（変わる所なし）")
    except Stop as error:
        print(f"現状を確かめられない——{error}")
    bad = [str(topic) for topic in want.get("topics", []) if not TOPIC.fullmatch(str(topic))]
    if bad:
        print(f"- GitHub が受け付けない topic：{'，'.join(bad)}")
    if hits(json.dumps(want, ensure_ascii=False), terms):
        print("- 私的な語：about.json")


def check(repo: Repo, folder: Path) -> None:
    plan = read_plan(folder, repo)
    terms, note = read_terms(repo)
    mark = state(repo, folder)
    print(f"ブランチ：{branch(repo) or '（なし——detached HEAD）'}\n私的な語の控え：{note}")
    require_own_tags(repo, plan)
    overlay: dict[str, bytes] = {}
    for unit in plan.units:
        print(f"\n## {unit.number}　{unit.tag}")
        if not repo.holds("check-ref-format", f"refs/tags/{unit.tag}"):
            raise Stop(f"タグに使えない名前である：{unit.tag}")
        found, done = [], committed(repo, plan, unit)
        if done:
            found += check_done(repo, plan, unit, done)
        elif unit.message:
            check_edits(repo, unit, overlay)
        if unit.message:
            subject, *rest = unit.message.split("\n")
            print(f"件名 {len(subject)}字，本文の最長 {max(map(len, rest), default=0)}字")
        if unit.prerelease:
            print("ノートは，プレリリースとして公開する")
        found += check_texts(unit, terms)
        print("\n".join(f"- {line}" for line in found) or "- 当たりなし")

    closes, others, why = closing(repo, plan)
    print("\n## push で閉じる issue\n" + ("，".join(
        name if name.startswith("#") else f"{name}（他のリポジトリなので，閉じるとは限らない）"
        for name in closes) or "（なし）"))
    if others:
        print("閉じないか，確かめられないもの："
              + "，".join(f"{name}（{reason}）" for name, reason in others.items())
              + (f"\n理由：{why}" if why else ""))
    if plan.about:
        print("\n## About 欄")
        check_about(repo, plan.about, terms)
    print(f"\n控え：{mark}")


# ---- publish

def dirty(repo: Repo) -> set[str]:
    """作業ツリーの変わったパス．一つずつ，git status の「状態 パス」の形で持つ．"""
    return set(repo.names("--no-optional-locks", "status", "--porcelain", "--no-renames", "-z"))


def bump(repo: Repo, unit: Unit) -> str:
    """書き換えて bump コミットを作り，その ID を返す．できないか，案と違うものができれば，元に戻す．

    戻さないのは二つ——案どおりのコミットができた後で止まったとき（戻すと，コミットとファイルが
    食い違う）と，コミットができたかを読めないとき．コミットを取り消すのは，案と違うコミットが
    始めの HEAD の直後にあるときだけである．ほかの，HEAD に残ったコミットは取り消さず，ファイル
    だけを戻す．案の外のファイルは戻せないので，状態が変わったものを告げる．
    """
    new = bumped(repo, unit, {})
    old = {path: (repo.top / path).read_bytes() if (repo.top / path).is_file() else None
           for path in new}
    paths, touched, start = sorted(new), set(new), repo.text("rev-parse", "HEAD")
    before = dirty(repo)

    def strayed() -> list[str]:
        """案の外で，状態が始めと違うパスを告げる文．"""
        try:
            moved = sorted({entry[3:] for entry in dirty(repo) ^ before} - new.keys())
        except (Stop, OSError) as unread:
            return [f"案の外のファイルが変わっていないかは，確かめられなかった．{unread}"]
        return [] if not moved else [
            "案の外で，状態が変わったファイルがある（git の hook が書き換えた等）——戻していないので，"
            f"確かめる：{'，'.join(capped(moved, FILES_SHOWN))}"]

    try:
        for path in paths:
            (repo.top / path).parent.mkdir(parents=True, exist_ok=True)
            (repo.top / path).write_bytes(new[path])
        repo.bytes("--literal-pathspecs", "add", "--", *paths)
        want = {path: repo.text("rev-parse", f":{path}") for path in repo.names(
            "--literal-pathspecs", "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD",
            "--", *paths)}
        repo.bytes("--literal-pathspecs", "commit", "-q", "--cleanup=whitespace", "-F", "-",
                   "--", *paths, data=unit.message.encode())
        made = repo.text("rev-parse", "HEAD")
        names = repo.names("diff-tree", "--root", "--no-commit-id", "--name-only", "--no-renames",
                           "-r", "-z", made)
        touched.update(names)
        wrong = [what for what, same in (
            ("文面", message_of(repo, made) == unit.message),
            ("中身", set(names) == want.keys() and all(
                repo.text("rev-parse", f"{made}:{path}") == blob for path, blob in want.items())))
            if not same]
        if wrong:
            what = "と".join(wrong)
            if repo.text("log", "-1", "--format=%P", made).split() != [start]:
                # 別のコミットが上に載ったか，間に入った．どれが bump コミットかは，後始末が探す．
                raise Stop(f"{unit.tag} の bump コミットを作った後の HEAD（{made[:7]}）は，{what}が"
                           "案と違う．その親は，始めの HEAD でない")
            repo.text("update-ref", "-m", "release: take back", "HEAD", start, made)
            raise Stop(f"{unit.tag} の bump コミットの{what}が案と違ったので，コミットを"
                       "取り消して止めた——git の hook が書き換えていないかを見る")
    except (Stop, OSError) as error:
        notes = [str(error)]
        try:
            head = repo.text("rev-parse", "HEAD")
            since = repo.text("rev-list", "--ancestry-path", f"{start}..{head}").split()
            done = next((commit for commit in since if is_bump(repo, unit, commit)), None)
        except (Stop, OSError) as unread:
            raise Stop(f"{error}\nbump コミットができたかを読めなかったので，ファイルとインデックスを"
                       f"戻していない——git status と git log で確かめる．{unread}") from error
        if done:
            after = ("その後で止まった——check からやり直すと，続きを行う" if done == head else
                     f"その上に別のコミットが載った（HEAD は {head[:7]}）．どれも取り消さず，ファイルも"
                     "戻していない——誰が載せたか（post-commit の hook 等）を確かめる")
            raise Stop("\n".join([f"bump コミット {done[:7]} は案のとおりにできたが，{after}．{error}",
                                  *strayed()])) from error
        if head != start:
            # 同時に走った別の git のコミットかもしれないので，取り消さない．
            more = f"（始めの HEAD より後のコミットは {len(since)}件）" if len(since) > 1 else ""
            notes.append(f"案と違うコミット {head[:7]} が HEAD にある{more}——取り消していないので，"
                         "誰が作ったかを確かめる．書き換えがコミットに入っていれば，元に戻した"
                         "ファイルとの差が作業ツリーに残っている")
        stuck = []
        for path, content in old.items():
            file = repo.top / path
            try:
                if content is None:
                    file.unlink(missing_ok=True)
                elif not file.is_file() or file.read_bytes() != content:  # 書き換える前に止まっていれば，触らない
                    file.write_bytes(content)
            except OSError as unwritten:
                stuck.append(f"{path}（{unwritten}）")
        if stuck:
            notes.append("元に戻せなかったファイルがある——git restore で戻し（新しいファイルなら消し），"
                         f"check からやり直す：{'，'.join(stuck)}")
        try:
            repo.with_paths("reset", "-q", paths=sorted(touched))
        except (Stop, OSError) as second:
            notes.append(("" if stuck else "ファイルは元に戻したが，") + "インデックスを揃えられ"
                         f"なかった——{'，'.join(sorted(touched))} を git reset で揃えてから，"
                         f"check からやり直す．{second}")
        raise Stop("\n".join([*notes, *strayed()])) from error
    print(f"bump コミット {made[:7]}：{unit.message.splitlines()[0]}（案と一致）", flush=True)
    return made


def put_tag(repo: Repo, unit: Unit, target: str) -> None:
    if unit.annotation is None:
        repo.text("tag", "--no-sign", unit.tag, target)
    else:
        repo.text("tag", "-a", "--cleanup=whitespace", "-F", "-", unit.tag, target,
                  data=unit.annotation.encode())
    if annotation_of(repo, unit.tag) != unit.annotation:
        raise Stop(f"タグ {unit.tag} の注釈が案と違うので，push せずに止めた")
    print(f"タグ {unit.tag} → {target[:7]}（案と一致）", flush=True)


def put_about(repo: Repo, want: dict) -> None:
    differs = about_differs(about_now(repo), want)
    fields = {key: want[key] for key in differs if key != "topics"}
    if fields:
        gh(repo, API, "PATCH", fields)
    if "topics" in differs:
        gh(repo, f"{API}/topics", "PUT", {"names": want["topics"]})
    left = about_differs(about_now(repo), want) if differs else []
    if left:
        raise Stop(f"About 欄の {'・'.join(left)} が，書いた後も案と違う")
    print(f"About 欄（{'・'.join(differs) or '変更なし'}）：案と一致", flush=True)


def put_release(repo: Repo, unit: Unit) -> None:
    there = release_of(repo, unit.tag)
    if there is None:
        gh(repo, f"{API}/releases", "POST", {"tag_name": unit.tag, "name": unit.title,
                                             "body": unit.notes, "prerelease": unit.prerelease})
        there = release_of(repo, unit.tag) or {}
    wrong = [what for what, same in (
        ("タイトル", same_text(unit.title, there.get("name"))),
        ("本文", same_text(unit.notes, there.get("body"))),
        ("プレリリースの印", there.get("prerelease") == unit.prerelease)) if not same]
    if wrong:
        raise Stop(f"{unit.tag} のノートの{'と'.join(wrong)}が案と違う：{there.get('html_url')}")
    print(f"ノート {there['html_url']}（案と一致）", flush=True)


def still_open(repo: Repo, names: list[str]) -> list[str]:
    return [name for name in names if issue_of(repo, name)["state"] != "closed"]


def require_ready(repo: Repo) -> None:
    """取り直した origin へ，今のブランチをそのまま push できることを確かめる．"""
    if not branch(repo):
        raise Stop("detached HEAD なので，何も書いていない")
    if not has_origin(repo):
        raise Stop("origin が無いので，何も書いていない——リポジトリを作って origin に設定してから"
                   "走らせ直す")
    fetch(repo, "--no-tags")  # 取り込むと，origin にだけあるタグが手元のものと見分けられない
    late = behind(repo)
    if late:
        raise Stop(f"{branch(repo)} が origin より {late}件遅れているので，何も書いていない")


def push(repo: Repo, kind: str, names: list[str]) -> None:
    """git の設定によらず，挙げたブランチ（heads）かタグ（tags）だけを push する．"""
    repo.text("push", "--no-follow-tags", "origin", *(f"refs/{kind}/{name}" for name in names))
    print(f"push：{'，'.join(names)}", flush=True)


def announce(repo: Repo, plan: Plan) -> None:
    """About 欄とノートを書く．一つが書けなくても，残りは書く．"""
    try:
        gh(repo, API)
    except Stop as error:
        raise Stop("タグの push までで終えた——GitHub に届かず，ノートと About 欄は書いていない．"
                   f"{error}") from error
    puts = [(put_about, plan.about)] if plan.about else []
    puts += [(put_release, unit) for unit in plan.units]
    failed = []
    for put, what in puts:
        try:
            put(repo, what)
        except Stop as error:
            failed.append(str(error))
    if failed:
        raise Stop("\n".join(failed))


def confirm_closed(repo: Repo, names: list[str]) -> None:
    """閉じるはずの issue が閉じたかを出す．GitHub が閉じるまで，一度だけ待つ．"""
    left = still_open(repo, names)
    if left:
        time.sleep(RETRY_WAIT)
        left = still_open(repo, left)
    print("閉じた issue：" + ("，".join(name for name in names if name not in left) or "（なし）"))
    if left:
        print(f"まだ開いている issue：{'，'.join(left)}")


def publish(repo: Repo, folder: Path, expected: str) -> None:
    now, old = state(repo, folder), expected.split(".")
    if now != expected:
        moved = [name for name, a, b in zip(STATES, old, now.split(".")) if a != b]
        raise Stop("控えと違うので，何も書いていない——"
                   + (f"変わったもの：{'・'.join(moved)}" if len(old) == len(STATES) else "控えの形でない"))
    plan = read_plan(folder, repo)
    require_ready(repo)
    require_own_tags(repo, plan)
    closes, others, why = closing(repo, plan)

    # コミットを作らない単位のタグは，bump コミットで HEAD が動く前に打つ．
    for unit in sorted(plan.units, key=lambda unit: unit.message is not None):
        target = committed(repo, plan, unit) or (
            bump(repo, unit) if unit.message else repo.text("rev-parse", "HEAD"))
        if not has_tag(repo, unit.tag):
            put_tag(repo, unit, target)
    unsure = "，".join(others if why else closes)
    rest = f"\n閉じたかを確かめていない issue：{unsure}" if unsure else ""
    push(repo, "heads", [branch(repo)])
    try:
        tags = [unit.tag for unit in plan.units]
        for start in range(0, len(tags), TAGS_PER_PUSH):
            push(repo, "tags", tags[start:start + TAGS_PER_PUSH])
        announce(repo, plan)
        if closes:
            confirm_closed(repo, closes)
    except Stop as error:
        raise Stop(f"{error}{rest}") from error
    if why:
        print(rest.strip())
    print("\n残った変更：\n" + (decode(repo.bytes(
        "-c", "core.quotepath=false", "status", "--short")).rstrip() or "（なし）"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    does = parser.add_subparsers(dest="does", required=True, metavar="survey|show|check|publish")
    one = does.add_parser("survey", help="単位ごとの直近のタグ・コミット・版の参照箇所を出す")
    one.add_argument("pattern", metavar="命名の型",
                     help="単位のタグに当たる glob．{} を含めば，パスごとに一つの単位とし，"
                          "{} をその末尾の名前に置き換える．含まなければ，全パスで一つの単位とする")
    one.add_argument("paths", nargs="+", metavar="パス",
                     help="リポジトリ最上位からの置き場（git の pathspec．「:!パス」で除く）")
    two = does.add_parser("show", help="タグの注釈・コミットの文面・ノートを出す")
    two.add_argument("tags", nargs="+", metavar="タグ")
    three = does.add_parser("check", help="案を確かめ，控えを出す")
    three.add_argument("folder", type=Path, metavar="案のフォルダ")
    four = does.add_parser("publish", help="控えが一致すれば，案のとおりに公開する")
    four.add_argument("folder", type=Path, metavar="案のフォルダ")
    four.add_argument("--state", required=True, metavar="控え", help="check が出した控え")
    args = parser.parse_args()
    if args.does in ("check", "publish") and not args.folder.is_dir():
        parser.error(f"フォルダが見つからない：{args.folder}")
    try:
        repo = open_repo()
        if args.does == "survey":
            survey(repo, args.pattern, args.paths)
        elif args.does == "show":
            show(repo, args.tags)
        elif args.does == "check":
            check(repo, args.folder)
        else:
            publish(repo, args.folder, args.state)
    except (Stop, OSError, UnicodeDecodeError) as error:
        sys.stdout.flush()
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
