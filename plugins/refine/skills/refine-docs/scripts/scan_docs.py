"""文書の走査のうち，数える・探す・突き合わせる部分を一度に行う．

出すのは判断の材料で，判定ではない——当たりが規則に反するかは，読み手が文を読んで決める．
項目は SKILL.md か BEAUTY.md の規則に対応し，検索する語は本スクリプトだけが持つ．

出すもの（標準出力．診断は標準エラー）：
  対象    文書ごとの，文・敬体・常体・見出し・リンク・表の数
  当たり  規則ごとの，当たった箇所（コードの中は，見えない文字のほかは見ない）
  0件     当たりの無かった規則
  外部    開いて確かめる外部リンク
  前後    --before か --rev を付けたとき，保つべき字句の増減と，変更の塊

終了コード：0＝走査した（当たりの有無によらない），1＝読めない文書がある，2＝引数の誤り．
標準ライブラリだけで走る．
"""

from __future__ import annotations

import argparse
import difflib
import re
import subprocess
import sys
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path
from urllib.parse import unquote


def english(words: str) -> str:
    """英語の語——日本語に挟まれても拾えるよう，\\b を使わず，隣が英数字でないことを求める．"""
    return rf"(?<![A-Za-z0-9_])(?:{words})(?![A-Za-z0-9_])"


# 規則ごとの検索の語．英語の語は，同じ規則を英語の文書に当てるときの言い換えである．
WORDS = {
    "リンクと画像": r"\[(?:こちら|ここ|here|click here|this link)\]\(|!\[\s*\]\("
                    r"|<img\b(?![^<>]*\balt=)[^<>]*>",
    "言い切り": r"重要|言える|考えられ|を行|することができ",
    "程度の語": r"大幅|劇的|高速|大容量|非常に|極めて|圧倒的|包括的|"
                + english(r"fast(?:er|est)?|seamless(?:ly)?|reliabl[ey]|powerful|blazing"),
    "誤記": r"(?<!も)のの|をを|がが|にに|はは|でで|へへ|(?<![こひも])とと(?!も|の)"
            r"|([一-鿿]{2,})\1|(?<![ァ-ヶー])([ァ-ヶー]{2,})\2(?![ァ-ヶー])"
            r"|\b([A-Za-z]{2,})(?:[ \t]+|[ \t]*\n[ \t]*)\3\b",
    "経緯の残留": r"しました|確認済み|予定|最新|最近|現在|近年|今後|§\s*\d|\d+(?:\.\d+)*\s*[節章]|"
                  + english("TODO|FIXME|TBD|latest|currently|recently|upcoming"),
    "飾りの文": r"以下|見ていきます|このように|まとめると|ではなく|"
                + english("in this section|in conclusion|to sum up|not (?:just|only|merely)"),
    "事実の文": r"書かれている|とある|明記",
    "事実照合の言い切る語": r"全て|すべて|どれも|一つの|唯一|(?<!非)常に|"
                            + english("all|every|always|never|only"),
}
RULES = [
    "表題と見出し", "足した見出し", "表", "リンクと画像", "強調の描画", "見えない文字", "参照整合",
    "同梱の文書どうしのリンク", "一文一義（100字超）", "近接の反復（文末の3連続）", "文体（少ない方）",
    "用語統一（句読点の混在）", "言い切り", "程度の語", "誤記", "経緯の残留", "飾りの文", "事実の文",
    "事実照合の言い切る語",
]

# 読み手に見えない字句（リンク先・URL・記号）を，字数を保って置き換える印．リンクの終わりだけは
# 約物として働くので，印を分ける．
GONE, SHUT = "\0", "\1"
# 絵文字をつなぐ ZWJ（U+200D）は，字の一部なので除く．
INVISIBLE = re.compile(
    "[\u200b\u200c\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"
    "|(?<![\u2190-\u2bff\ufe0f\U0001f000-\U0001faff])\u200d"
)
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*$", re.M | re.S)
QUOTE = re.compile(r" {0,3}> ?")
MARKER = re.compile(r"( {0,3}(?:[-*+]|\d{1,9}[.)]))( +|$)")
FENCE = re.compile(r" {0,3}(`{3,}(?!.*`)|~{3,})")
BREAK = re.compile(r"\s*([-*_])(?:\s*\1){2,}\s*")
# コメントとインラインコードは，先に始まった方が効く．
HIDDEN = re.compile(
    r"(?P<comment><!--.*?-->)"
    r"|(?<!`)(?P<tick>`+)(?!`)"
    r"(?P<code>(?:(?!\n\s*\n|\n {0,3}#{1,6}[ \t]|\n\s*(?:[-*+]|\d+[.)])[ \t]).)+?)"
    r"(?<!`)(?P=tick)(?!`)", re.S)
LINK = re.compile(
    r"\]\(\s*(?:<([^<>\n]*)>|((?:[^()\s]|\([^()\s]*\))+))"  # [文字](先 "題")
    r"(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\([^()\n]*\)))?\s*\)"
    r"|^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*(?:<([^<>\n]*)>|(\S+))"  # [名]: 先
    r"|<(?:a|img)\b[^<>]*?\s(?:href|src)=[\"']([^\"'<>]+)[\"'][^<>]*>",
    re.M,
)
URL = re.compile(r"https?://(?:[^\s<>\"'`()\[\]\\^{|}\x80-\U0010ffff]|\([^\s()]*\))+(?<![.,;:!?])")
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*))?$")
ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+")
TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*")
SENTENCE = re.compile(r"(?:[^。．！？]|(?<=\d)．(?=\d))+(?:[。．！？]+|\Z)")
POLITE = re.compile(r"(?:です|ます|ません|でした|ました|ください|ましょう|でしょう)(?:か|ね|よ|よね)?$")
PLAIN = re.compile(r"[うくぐすつぬぶむるだたいん](?:か|ね|よ)?$")
NUMBER = re.compile(
    r"(?:(?<![A-Za-z0-9_)])[-−±])?\d+(?:[.,:/-]\d+)*(?:[ \t]?(?:[%％]|[A-Za-z]+|[一-鿿]{1,2}))?")


def fill(match: re.Match, char: str = " ") -> str:
    """当たった範囲を，行数と字数を保って塗りつぶす．"""
    return re.sub(r"[^\n]", char, match[0])


def hide(match: re.Match) -> str:
    """リンク先か URL を印に置き換える．[文字](先) の ] は残す．"""
    gone, is_link = fill(match, GONE), match.re is LINK
    if is_link:
        gone = ("]" if match[0][0] == "]" else GONE) + gone[1:-1] + SHUT
    return gone


def clean(text: str) -> str:
    """印を除いて一行にした文面．"""
    return text.replace(GONE, "").replace(SHUT, "").replace("\n", " ").strip()


def margin(text: str) -> int:
    return len(text) - len(text.lstrip(" "))


def mask_code(text: str) -> tuple[str, list[str]]:
    """囲みと4字下げのコードを塗りつぶし，その中の行を返す．

    CommonMark に従い，引用と箇条書きの入れ子を積んで追う——コードがどこで終わるかは，
    それを入れている引用と項がどこで終わるかで決まる．
    """
    out, codes = [], []
    nest: list[int] = []  # 外から順に，引用なら0，項なら中身の字下げ
    fence = ""
    paragraph = comment = False  # 直前の行が段落か・複数行のコメントの中か
    for line in text.split("\n"):
        rest, depth = line.expandtabs(4), 0
        for width in nest:
            if width == 0:
                found = QUOTE.match(rest)
                if not found:
                    break
                rest = rest[found.end():]
            elif rest.strip():
                if margin(rest) < width:
                    break
                rest = rest[width:]
            depth += 1
        if fence and depth == len(nest):
            body = rest.strip()
            if body and set(body) == {fence[0]} and len(body) >= len(fence) and margin(rest) < 4:
                fence = ""
            elif body:
                codes.append(body)
            out.append(" " * len(line))
            continue
        if comment:
            comment = "-->" not in line
            out.append(line)
            continue
        if depth < len(nest):
            del nest[depth:]
            fence = ""
        while margin(rest) < 4 and not BREAK.fullmatch(rest):
            if found := QUOTE.match(rest):
                nest.append(0)
                rest = rest[found.end():]
            elif found := MARKER.match(rest):
                # 印の後が5字以上空くなら，中身は4字下げのコードで始まる
                gap = len(found[2]) if len(found[2]) < 5 else 1
                nest.append(len(found[1]) + max(gap, 1))
                rest = rest[nest[-1]:]
            else:
                break
            paragraph = False
        opening = FENCE.match(rest)
        is_code = bool(rest.strip()) and margin(rest) >= 4 and not paragraph
        if opening:
            fence = opening[1]
        elif is_code:
            codes.append(rest.strip())
        elif margin(rest) < 4 and rest.lstrip().startswith("<!--"):
            comment = "-->" not in rest
        paragraph = bool(rest.strip()) and not (opening or is_code or HEADING.match(rest))
        out.append(" " * len(line) if opening or is_code else line)
    return "\n".join(out), codes


class Doc:
    """読んだ文書一つと，コードを塗りつぶした写し（行番号と字の位置は元と同じ）．"""

    def __init__(self, name: str, path: Path, raw: str) -> None:
        self.name, self.path = name, path
        raw = raw.replace("\r\n", "\n")
        raw = raw.replace(GONE, "\ufffd").replace(SHUT, "\ufffd")
        self.raw = raw[1:] if raw.startswith("\ufeff") else raw  # 先頭の BOM は許す
        self.lines = self.raw.split("\n")
        self.breaks = [m.start() for m in re.finditer("\n", self.raw)]
        self.front = FRONTMATTER.match(self.raw)
        text, self.code_lines = mask_code(FRONTMATTER.sub(fill, self.raw, count=1))
        self.codes = [m["code"].strip() for m in HIDDEN.finditer(text) if m["code"]]
        # marked は描画される範囲で，リンク先も残す．noted はコメントも残す
        self.marked = HIDDEN.sub(lambda m: fill(m, "`" if m["code"] else " "), text)
        noted = HIDDEN.sub(lambda m: fill(m, "`") if m["code"] else m[0], text)
        self.links = [(self.line(m.start()), next(g for g in m.groups() if g is not None))
                      for m in LINK.finditer(self.marked)]
        unlinked = LINK.sub(hide, self.marked)
        self.urls = [(self.line(m.start()), m[0]) for m in URL.finditer(unlinked)]
        self.shown = URL.sub(hide, unlinked)  # 文として読まれる字だけ
        self.prose = URL.sub(hide, LINK.sub(hide, noted))  # コメントの中の語も探す
        self.blocks = list(self.split_blocks())
        self.headings = [(n, level, self.title(n)) for n, level, _ in self.blocks if level > 0]
        self.sentences = [self.split_sentences(n, text) for n, level, text in self.blocks
                          if level == 0]
        self.polite = self.plain = 0

    def line(self, pos: int) -> int:
        return bisect_right(self.breaks, pos - 1) + 1

    def title(self, number: int) -> str:
        """見出しの文面（塗りつぶす前．閉じの # を除く）．"""
        line = self.lines[number - 1]
        found = HEADING.match(line)
        if not found:
            return line.strip()
        text = (found[2] or "").strip()
        bare = text.rstrip("#")
        return bare.rstrip() if not bare or bare[-1] in " \t" else text

    def split_blocks(self):
        """(行, 種類, 文面) の並び．種類は，見出しなら段の数，段落と項は0，表の行は-1．"""
        block: list[str] = []
        start = 0
        for number, line in enumerate(self.shown.split("\n") + [""], 1):
            heading = HEADING.match(line)
            table = line.lstrip().startswith("|")
            quoted = line.lstrip().startswith(">")
            under = re.fullmatch(r" {0,3}(=+|-+)[ \t]*", line)
            if under and block and self.underlined(start, block[0]):
                yield start, 1 if "=" in under[1] else 2, "\n".join(block)
                block = []
                continue
            rule = BREAK.fullmatch(line)
            if block and (heading or table or rule or not line.strip() or ITEM.match(line)
                          or quoted and not block[0].lstrip().startswith(">")):
                yield start, 0, "\n".join(block)
                block = []
            if heading:
                yield number, len(heading[1]), line
            elif table:
                yield number, -1, line
            elif line.strip() and not rule:
                if not block:
                    start = number
                item = ITEM.match(line)
                block.append(line[item.end():] if item else line)

    def underlined(self, start: int, first: str) -> bool:
        """下に === か --- の線が来たとき，見出しになる段落か（引用・項・HTML・参照の定義は違う）．"""
        line = self.lines[start - 1]
        return bool(clean(first)) and line[0] not in " \t><" and not ITEM.match(line)

    @staticmethod
    def split_sentences(start: int, text: str) -> tuple[int, bool, list[tuple[int, str, bool]]]:
        """段落か項を文に切る——(行, 引用か, [(文の行, 文面, 句点で終わるか)])．"""
        quoted = text.lstrip().startswith(">")
        text = re.sub(r"^[ \t]*(?:>[ \t]?)+", lambda m: fill(m, GONE), text, flags=re.M)
        text = re.sub(r"\*\*|\[\^[^\]\n]+\]", lambda m: fill(m, GONE), text)
        # 括った中の句点では切らない
        closed = re.sub(r"「[^「」]*」|『[^『』]*』|（[^（）]*）",
                        lambda m: re.sub(r"[。．！？]", "・", m[0]), text)
        closed = re.sub(r"(?<=[\w)\"'`])[.!?](?=\s|$)", "。", closed)  # 英語の文の終わり
        found = []
        for m in SENTENCE.finditer(closed):
            sentence = clean(text[m.start():m.end()])
            if re.search(r"[\w`]", sentence):
                lead = len(m[0]) - len(m[0].lstrip())
                line = start + closed.count("\n", 0, m.start() + lead)
                found.append((line, sentence, m[0][-1] in "。．！？"))
        return start, quoted, found

    @cached_property
    def anchors(self) -> set[str]:
        """見出しのアンカー（GitHub の作り方）と，HTML の id・name．"""
        seen: Counter[str] = Counter()
        found = {a.lower() for a in re.findall(r"\s(?:id|name)=[\"']([^\"']+)", self.raw)}
        for _, _, title in self.headings:
            title = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", title).lower()
            slug = "".join(
                "-" if c == " " else c for c in title
                if c in " -" or unicodedata.category(c)[0] in "LM"
                or unicodedata.category(c) in ("Nd", "Nl", "Pc")
            )
            found.add(f"{slug}-{seen[slug]}" if seen[slug] else slug)
            seen[slug] += 1
        return found


def check_headings(doc: Doc):
    ones = [(n, t) for n, level, t in doc.headings if level == 1]
    ones += [(doc.line(m.start()), "<h1>") for m in re.finditer(r"<h1\b", doc.marked)]
    if doc.front and re.search(r"^title:", doc.front[1], re.M):
        ones.insert(0, (1, "frontmatter の title"))
    named = doc.front and re.search(r"^name:", doc.front[1], re.M)
    if not ones and not named:
        yield 1, "表題が無い"
    if len(ones) > 1:
        yield from ((n, f"表題が{len(ones)}つある（{t}）") for n, t in ones)
    for (_, above, _), (n, level, title) in zip(doc.headings, doc.headings[1:]):
        if level > above + 1:
            yield n, f"見出しが H{above} から H{level} へ飛ぶ（{title}）"


def tables(doc: Doc):
    """表ごとの (見出しの行, 列の名, 本体の行)．"""

    def cells(line: str) -> list[str]:
        return [c.strip() for c in re.split(r"(?<!\\)\|", re.sub(r"^\||\|$", "", line.strip()))]

    masked = doc.marked.split("\n")
    for i in range(1, len(masked)):
        if "|" in masked[i] and "|" in masked[i - 1] and TABLE_RULE.fullmatch(masked[i]):
            end = next((j for j in range(i + 1, len(masked)) if "|" not in masked[j]), len(masked))
            yield i, cells(doc.lines[i - 1]), [cells(line) for line in doc.lines[i + 1:end]]


def check_tables(doc: Doc):
    for number, names, rows in tables(doc):
        if len(rows) < 2:
            yield number, f"本体が{len(rows)}行の表"
            continue
        for k, name in enumerate(names):
            column = {row[k] for row in rows if k < len(row)}
            if len(column) == 1:
                yield number, f"同じ語が並ぶ列（{name}：{column.pop()}）"


def check_emphasis(doc: Doc):
    """強調にならず，記号のまま出る `**`（CommonMark の，強調の開きと閉じを対にする手順）．"""

    def mark(char: str) -> bool:
        return char == SHUT or char != GONE and unicodedata.category(char)[0] in "PS"

    for start, _, text in doc.blocks:
        padded = f" {text} ".replace(r"\*", "..")
        runs, opened = [], []
        for m in re.finditer(r"\*+", padded):
            before, after = padded[m.start() - 1], padded[m.end()]
            opens = not after.isspace() and (not mark(after) or before.isspace() or mark(before))
            closes = not before.isspace() and (not mark(before) or after.isspace() or mark(after))
            size = len(m[0])
            run = {"at": m.start(), "size": size, "left": size, "both": opens and closes}
            runs.append(run)
            while closes and run["left"]:
                # 開きにも閉じにもなる並びは，長さの和が3の倍数なら対にしない（ともに3の倍数は別）
                pair = next((i for i in range(len(opened) - 1, -1, -1)
                             if not (opened[i]["both"] or run["both"])
                             or (opened[i]["size"] + size) % 3
                             or opened[i]["size"] % 3 == size % 3 == 0), None)
                if pair is None:
                    break
                del opened[pair + 1:]
                used = min(opened[pair]["left"], run["left"], 2)
                opened[pair]["left"] -= used
                run["left"] -= used
                if not opened[pair]["left"]:
                    opened.pop()
            if opens and run["left"]:
                opened.append(run)
        bare = [run["at"] for run in runs if run["left"] >= 2]
        for at, end in zip(bare[::2], bare[1::2] + [None]):
            shown = padded[at:at + 20 if end is None else end + 2]
            yield start + padded.count("\n", 0, at), f"閉じない {clean(shown)}"


def check_invisible(doc: Doc):
    for m in INVISIBLE.finditer(doc.raw):
        yield doc.line(m.start()), f"U+{ord(m[0]):04X}"


def check_links(doc: Doc, read: dict[Path, Doc], external: dict[str, list[str]]):
    for number, url in doc.urls:
        external[url].append(f"{doc.name}:{number}")
    for number, target in doc.links:
        if re.match(r"(?:https?:)?//", target):
            external[target].append(f"{doc.name}:{number}")
            continue
        if re.match(r"[a-z][a-z0-9+.-]*:", target, re.I):
            continue
        file, _, anchor = target.partition("#")
        file = unquote(file.split("?")[0])
        if file.startswith("/"):
            yield number, f"ルートからの参照なので，公開先で確かめる（{target}）"
            continue
        path = None if GONE in file else (doc.path.parent / file if file else doc.path).resolve()
        if path is None or not path.exists():
            yield number, f"参照先が無い（{target}）"
        elif anchor and path.is_file() and path.suffix.lower() in (".md", ".markdown", ".mdx"):
            if path not in read:
                read[path] = Doc(file, path, path.read_text("utf-8", "replace"))
            if unquote(anchor).lower() not in read[path].anchors:
                yield number, f"見出しが無い（{target}）"


def check_bundled(doc: Doc):
    """SKILL.md に添えた文書から，同じスキルの文書を指すリンク．"""
    path = doc.path.resolve()
    home = next((d for d in path.parents if (d / "SKILL.md").exists()), None)
    if home is None or path == home / "SKILL.md":
        return
    for number, target in doc.links:
        file = unquote(target.partition("#")[0])
        if file.endswith(".md") and "://" not in file and GONE not in file:
            linked = (path.parent / file).resolve()
            if linked.exists() and home in linked.parents and linked != path:
                yield number, target


def check_sentences(doc: Doc):
    """文の長さ・文末の連続・文体を，(規則の名, 行, 文面) で返す．"""
    polite, plain = [], []
    for _, quoted, found in doc.sentences:
        for number, sentence, _ in found:
            if len(sentence) > 100 and re.search(r"[ぁ-ん]", sentence):
                yield "一文一義（100字超）", number, f"{len(sentence)}字：{sentence[:24]}…"
        ended = [(n, s) for n, s, closed in found if closed]
        tails = [s.rstrip("。．！？.!?")[-2:] for _, s in ended]
        for i in range(len(tails) - 2):
            if tails[i] == tails[i + 1] == tails[i + 2] and re.search(r"[ぁ-ん]", tails[i]):
                yield "近接の反復（文末の3連続）", ended[i + 2][0], f"「{tails[i]}」が続く"
        if quoted:
            continue
        for number, sentence in ended:
            tail = re.sub(r"(?:（[^（）]*）|\([^()]*\))$", "", sentence.rstrip("。．！？.!?"))
            if POLITE.search(tail):
                polite.append((number, sentence))
            elif PLAIN.search(tail):
                plain.append((number, sentence))
    doc.polite, doc.plain = len(polite), len(plain)
    if polite and plain:
        few, name = (plain, "常体") if len(plain) <= len(polite) else (polite, "敬体")
        for number, sentence in few:
            yield "文体（少ない方）", number, f"{name}：…{sentence[-18:]}"


def check_added_headings(doc: Doc, old: Doc):
    """旧い版に無い見出し（表題を除く）のうち，中身が一文だけのもの．"""
    known = {title for _, _, title in old.headings}
    masked = doc.marked.split("\n")
    for i, (number, level, title) in enumerate(doc.headings):
        if level == 1 or title in known:
            continue
        end = doc.headings[i + 1][0] if i + 1 < len(doc.headings) else len(masked) + 1
        count = sum(len(found) for start, _, found in doc.sentences if number < start < end)
        # 一文にコードか表が続く節は，一文だけではない
        other = any(m.lstrip().startswith("|") or r.strip() and not m.strip()
                    for r, m in zip(doc.lines[number:end - 1], masked[number:end - 1]))
        if count == 1 and not other:
            yield number, f"一文だけの節（{title}）"


def check_punctuation(docs: list[Doc]):
    """全文書の読点と句点で，二つの形が混ざるときの少ない方．"""
    for pair in ("、，", "。．"):
        found = {c: [(d, m) for d in docs for m in re.finditer(
            rf"(?<!\d){c}|{c}(?!\d)", d.prose)] for c in pair}
        if all(found.values()):
            for doc, m in found[min(pair, key=lambda c: len(found[c]))]:
                yield doc.name, doc.line(m.start()), excerpt(doc.prose, m.start(), m.end())


def spots(pattern: str, text: str, around: int = 14):
    """当たりの位置——抜いた文面が重なる隣どうしは一つにまとめる．"""
    start = end = -1
    for m in re.finditer(pattern, text, re.I):
        if start >= 0 and m.start() - end <= around and "\n" not in text[end:m.start()]:
            end = m.end()
            continue
        if start >= 0:
            yield start, end
        start, end = m.span()
    if start >= 0:
        yield start, end


def excerpt(text: str, start: int, end: int, around: int = 14) -> str:
    """当たりの前後を一行で抜く．"""
    left = text.rfind("\n", 0, start) + 1
    right = text.find("\n", end)
    right = len(text) if right < 0 else right
    a, b = max(left, start - around), min(right, end + around)
    return ("…" if a > left else "") + clean(text[a:b]) + ("…" if b < right else "")


def kept(doc: Doc) -> dict[str, Counter]:
    """文の直しで変えない字句と，意味を担う数値．"""
    front = doc.front[1].splitlines() if doc.front else []
    body = re.sub(r"^[ \t]*\d+[.)][ \t]", fill, doc.shown, flags=re.M)  # 手順の番号を除く
    quotes = re.findall(r"「[^「」\n]+」|『[^『』\n]+』", doc.marked)
    quotes += [line.strip() for line, masked in zip(doc.lines, doc.marked.split("\n"))
               if masked.lstrip().startswith(">")]
    return {
        "frontmatter": Counter(line.strip() for line in front if line.strip()),
        "コードの行": Counter(doc.code_lines),
        "インラインコード": Counter(doc.codes),
        "リンク先と URL": Counter(target for _, target in doc.links + doc.urls),
        "引用": Counter(quotes),
        "数値": Counter(re.sub(r"[ \t]", "", n) for n in NUMBER.findall(body)),
    }


def total(counter: Counter) -> int:
    return sum(counter.values())


def span(start: int, end: int) -> str:
    return f"{start + 1}-{end}行" if end > start + 1 else f"{end}行" if end > start else "なし"


def show(rows: list[str], limit: int) -> None:
    """上限まで並べ，残りは数だけを出す．"""
    cut = rows[:limit] if limit else rows
    for row in cut:
        print(f"    {row}")
    if len(cut) < len(rows):
        print(f"    ほか{len(rows) - len(cut)}件（--limit 0 で全件）")


def changed(old: list[str], new: list[str]):
    """変わった行の範囲——(旧の始め, 旧の終わり, 新の始め, 新の終わり)．"""

    def differ(a: list[str], b: list[str], junk=None):
        found = difflib.SequenceMatcher(junk, a, b, autojunk=False).get_opcodes()
        return [op[1:] for op in found if op[0] != "equal"]

    # 空行まで手がかりにすると長い文書で終わらないので，まず空行を除いて大きく分け，中を割り直す
    for a, b, c, d in differ(old, new, lambda line: not line.strip()):
        if (b - a) * (d - c) > 250_000:
            yield a, b, c, d
            continue
        for e, f, g, h in differ(old[a:b], new[c:d]):
            yield a + e, a + f, c + g, c + h


def compare(doc: Doc, old: Doc, limit: int) -> None:
    """保つべき字句の増減と，変更の塊を出す．"""
    before, after = kept(old), kept(doc)
    print(f"### {doc.name}")
    same = [f"{name} {total(before[name])}" for name in before if before[name] == after[name]]
    print(f"- 変わらない：{'，'.join(same) or 'なし'}")
    for name in before:
        lost, gained = before[name] - after[name], after[name] - before[name]
        if not lost and not gained:
            continue
        print(f"- {name}：{total(before[name])} → {total(after[name])}"
              f"，消えた {total(lost)}，増えた {total(gained)}")
        for sign, items in (("-", lost), ("+", gained)):
            show([f"{sign} {text[:120]}" + (f"（×{n}）" if n > 1 else "")
                  for text, n in items.items()], limit)
    changes = list(changed(old.lines, doc.lines))
    print(f"- 変更の塊：{len(changes)}")
    show([f"{i}) 旧 {span(a, b)} → 新 {span(c, d)}"
          for i, (a, b, c, d) in enumerate(changes, 1)], limit)


def collect(args: list[Path]) -> list[tuple[Path, Path]]:
    """走査する文書と，旧い版を探すときの起点．"""
    found: dict[Path, tuple[Path, Path]] = {}
    for arg in args:
        for path in sorted(arg.rglob("*.md")) if arg.is_dir() else [arg]:
            base = arg if arg.is_dir() else arg.parent
            if path.is_file() and not {".git", "node_modules"} & set(path.relative_to(base).parts):
                found.setdefault(path.resolve(), (path, base))
    return list(found.values())


def git(folder: Path, *args: str) -> str | None:
    """git の出力．失敗したか git が無ければ None．"""
    try:
        done = subprocess.run(["git", *args], cwd=folder, capture_output=True)
    except OSError:
        return None
    return done.stdout.decode("utf-8") if done.returncode == 0 else None


def previous(path: Path, base: Path, before: Path | None, rev: str | None) -> str | None:
    """旧い版の本文．無ければ None．"""
    if rev:
        return git(path.parent, "show", f"{rev}:./{path.name}")
    file = before / path.relative_to(base) if before.is_dir() else before
    return file.read_text("utf-8") if file.exists() else None


def main() -> int:
    parser = argparse.ArgumentParser(
        description="文書の走査のうち，数える・探す・突き合わせる部分を一度に行う．")
    parser.add_argument("paths", nargs="+", type=Path, metavar="文書かフォルダ",
                        help="フォルダなら配下の *.md の全て")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--before", type=Path, metavar="写し",
                        help="直す前の写し（文書一つか，同じ並びのフォルダ）と比べる")
    source.add_argument("--rev", metavar="版", help="git のこの版（HEAD 等）と比べる")
    parser.add_argument("--limit", type=int, default=20, metavar="件数",
                        help="一つの規則に出す件数（既定は20．0 なら全件）")
    args = parser.parse_args()
    for path in [*args.paths, *([args.before] if args.before else [])]:
        if not path.exists():
            parser.error(f"見つからない：{path}")
    if args.limit < 0:
        parser.error("--limit は0以上")
    targets = collect(args.paths)
    if not targets:
        parser.error("走査する文書が無い")
    if args.before and args.before.is_file() and len(targets) > 1:
        parser.error("--before に文書一つを渡せるのは，走査する文書が一つのときだけ")
    if args.before and args.before.is_dir():
        places = Counter(path.relative_to(base) for path, base in targets)
        shared = [place.as_posix() for place, n in places.items() if n > 1]
        if shared:
            parser.error(f"写しの同じ文書に二つ以上が当たる（上のフォルダで渡す）：{'，'.join(shared)}")
    if args.rev:
        for folder in {path.parent for path, _ in targets}:
            if git(folder, "rev-parse", "--verify", "--quiet", f"{args.rev}^{{commit}}") is None:
                parser.error(f"git でその版を読めない：{args.rev}（{folder}）")

    comparing = bool(args.before or args.rev)
    hits: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    external: dict[str, list[str]] = defaultdict(list)
    docs: list[Doc] = []
    former: dict[str, Doc | None] = {}
    failed = False
    for path, base in targets:
        name = path.as_posix()
        try:
            doc = Doc(name, path, path.read_text("utf-8"))
            old = previous(path, base, args.before, args.rev) if comparing else None
        except (OSError, UnicodeDecodeError) as error:
            print(f"読めない：{name}（{error}）", file=sys.stderr)
            failed = True
            continue
        docs.append(doc)
        former[name] = None if old is None else Doc(name, path, old)

    read = {doc.path.resolve(): doc for doc in docs}
    for doc in docs:
        found = [("表題と見出し", *h) for h in check_headings(doc)]
        found += [("表", *h) for h in check_tables(doc)]
        found += [("強調の描画", *h) for h in check_emphasis(doc)]
        found += [("見えない文字", *h) for h in check_invisible(doc)]
        found += [("参照整合", *h) for h in check_links(doc, read, external)]
        found += [("同梱の文書どうしのリンク", *h) for h in check_bundled(doc)]
        found += check_sentences(doc)
        for rule, pattern in WORDS.items():
            text = doc.marked if rule == "リンクと画像" else doc.prose
            found += [(rule, doc.line(a), excerpt(text, a, b)) for a, b in spots(pattern, text)]
        if former[doc.name]:
            found += [("足した見出し", *h) for h in check_added_headings(doc, former[doc.name])]
        for rule, line, text in found:
            hits[rule].append((doc.name, line, text))
    hits["用語統一（句読点の混在）"] = list(check_punctuation(docs))

    print("## 対象")
    for doc in docs:
        print(f"- {doc.name}：文 {sum(len(found) for _, _, found in doc.sentences)}"
              f"（敬体 {doc.polite}・常体 {doc.plain}），見出し {len(doc.headings)}，"
              f"リンク {len(doc.links) + len(doc.urls)}，表 {sum(1 for _ in tables(doc))}")
    rules = [rule for rule in RULES if comparing or rule != "足した見出し"]
    print("\n## 当たり")
    for rule in rules:
        if hits[rule]:
            print(f"### {rule}：{len(hits[rule])}件")
            show([f"{name}:{line}  {text}" for name, line, text in sorted(hits[rule])], args.limit)
    print("\n## 0件\n" + "，".join(rule for rule in rules if not hits[rule]))
    if external:
        print(f"\n## 外部リンク：{len(external)}件")
        show([f"{url}（{'，'.join(where)}）" for url, where in external.items()], args.limit)
    if comparing:
        print("\n## 前後")
        for doc in docs:
            old = former[doc.name]
            if old and old.lines == doc.lines:
                print(f"### {doc.name}：変わらない")
            elif old:
                compare(doc, old, args.limit)
            else:
                print(f"### {doc.name}\n- 旧い版が無い（新しい文書）")
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
