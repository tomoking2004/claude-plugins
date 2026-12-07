"""キャラクターの絵を書き出す．

使い方：python build.py <キャラクターのディレクトリ> [確かめ用.gif]

絵の元は，キャラクターの art/ から読む．

- art/draw.py があれば，それを読み込む．`sprites()` が，絵の名前 → 刻みごとの絵
  （64×64，RGBA）を返す．`VARIANTS`（分身ごとに置き換える色の組．先頭の組が元の色），
  `RARES`（まれな色変わり．起こる確率 `chance` と，元の色 → 替える色の `swaps`）と
  `ICON`（アイコンにする絵）は，あれば使う．
  個体を描き分けるなら，`sprites()` のキーを全て <個体>/<絵の名前> にし，`LEADS`（本体に
  なれる個体）と `EXTRAS`（それ以外の個体．無くてもよい）に，個体の名前を並べる．
- 無ければ，art/ の GIF を読む．ファイル名（拡張子を除く）が絵の名前になる．

書き出すもの（キャラクターのディレクトリの下）：

- sprites/：パネルが流すアニメーション SVG と，絵の一覧 index.json．必ず書き出す．
  個体を描き分けるなら，SVG は個体ごとの下位ディレクトリに置く．
- .claude-plugin/icon.png：プラグインの一覧に出るアイコン．必ず作り直す．
- preview.gif：README に載せる，本体の働く役割を並べた1枚（透過）．必ず作り直す．
  個体を描き分けるなら，先頭の個体の絵で作る．
- 確かめ用.gif：全ての絵を並べた1枚（黒背景）．絵を目で確かめるためのもので，
  パスを渡したときだけ作る．まれな色変わりがあれば，1つごとに，色を置き換えた全ての絵も，
  新しい段から続けて並べる．

Pillow が要る．
"""
import importlib.util
import json
import re
import stat
import sys
from pathlib import Path

from PIL import Image

Color = tuple[int, int, int, int]
Variant = list[tuple[int, ...]]               # 分身ごとに置き換える色の組（RGB か RGBA）
Swaps = dict[tuple[int, ...], tuple[int, ...]]   # まれな色変わり：元の色 → 替える色（RGB か RGBA）
Rare = tuple[float, Swaps]                    # まれな色変わり：起こる確率と，色の置き換え
Point = tuple[int, int]
Frames = list[Image.Image]                    # 1枚の絵の，刻みごとの絵
Cells = dict[Point, Color]                    # 1刻みの絵：(x, y) → 色
Ticks = tuple[int, ...]                       # ドットを見せる刻み
Mark = tuple[Point, Color]                    # 1つのドット：位置と色
Layers = dict[Ticks, set[Mark]]               # 見せる刻み → その間だけ見せるドット

SIDE = 64               # キャンバスの一辺（ドット）
TICK = 100              # 1刻みの長さ（ms）
LIMIT = 131072          # パネルが受け取る SVG の上限（文字数）
WORKING = ["think", "research", "write", "run", "watch", "call"]   # 働く役割
ROLES = WORKING + ["rest"]                    # 全ての役割（働き終えた「眠る」を含む）
LEVELS = range(4)       # 本体の眠気の段階
REQUIRED = ["main-think-0", "main-think"]     # どちらかが要る（ほかの絵は，これで代えられる）
# 絵の名前：本体は main-<役割>（役割のもう1つの絵なら場面を，眠気の段階を描き分けるなら段階を
# 付けて main-<役割>-<場面>-<段階>），分身は sub-<役割>（sub-<役割>-<場面>），深い眠りは
# main-deep と sub-deep．
NAME = r"main-(%s)(-[a-z]+)?(-[0-%d])?|sub-(%s)(-[a-z]+)?|(main|sub)-deep" % (
    "|".join(ROLES), LEVELS[-1], "|".join(ROLES))
# sprites() のキー：絵の名前か，<個体>/<絵の名前>．
KEY = re.compile(r"((?P<body>[a-z][a-z0-9]*)/)?(%s)" % NAME)


def need(ok: object, message: str) -> None:
    """入力が決まりに合わなければ，その理由を出して止まる．"""
    if not ok:
        sys.exit("build.py：" + message)


# ── 絵の元 ────────────────────────────────────────────

def ticks(path: Path) -> Frames:
    """GIF を，刻みごとの絵（64×64，RGBA）にする．"""
    im = Image.open(path)
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        duration = im.info.get("duration", 0)
        need(duration and duration % TICK == 0,
             "%s：コマの長さが%dmsの倍数でない" % (path.name, TICK))
        need(im.width == im.height and im.width % SIDE == 0,
             "%s：一辺が%dドットの整数倍の正方形でない" % (path.name, SIDE))
        frame = im.convert("RGBA").resize((SIDE, SIDE), Image.NEAREST)
        out += [frame] * (duration // TICK)
    return out


def named(body: str, name: str) -> str:
    """個体（無ければ空）と絵の名前を，sprites() のキーの形にする．"""
    return "%s/%s" % (body, name) if body else name


def pick(wanted: dict[str, Frames], body: str, names: list[str]) -> str | None:
    """names のうち，個体 body が持つ最初の絵のキー（どれも無ければ None）．"""
    return next((named(body, name) for name in names
                 if named(body, name) in wanted), None)


def rare(declared: object) -> Rare:
    """draw.py が宣言したまれな色変わりの1つを確かめて，確率と色の置き換えにする．"""
    need(isinstance(declared, dict) and set(declared) == {"chance", "swaps"},
         "RARES の項が {\"chance\": 確率, \"swaps\": {元の色: 替える色}} の形でない")
    chance, swaps = declared["chance"], declared["swaps"]
    need(isinstance(chance, (int, float)) and 0 < chance <= 1,
         "RARES の chance が，0より大きく1以下の数でない：%r" % (chance,))
    need(isinstance(swaps, dict) and swaps, "RARES の swaps が空か，dict でない")
    need(len({hexa(color) for color in swaps}) == len(swaps),
         "RARES の swaps に，同じ元の色が2度ある")
    return chance, dict(swaps)


def load(art: Path) -> tuple[dict[str, Frames], list[Variant], list[Rare],
                             list[str], list[str], Image.Image]:
    """絵の元を読む：絵の名前 → 刻みごとの絵，分身ごとに置き換える色の組，まれな色変わり，
    本体になれる個体とそれ以外の個体（個体を描き分けなければ，どちらも空），アイコンにする絵．"""
    script = art / "draw.py"
    if script.exists():
        sys.path.insert(0, str(art))
        spec = importlib.util.spec_from_file_location("draw", script)
        draw = importlib.util.module_from_spec(spec)
        sys.modules["draw"] = draw
        spec.loader.exec_module(draw)
        wanted = draw.sprites()
        variants = getattr(draw, "VARIANTS", [])
        rares = [rare(declared) for declared in getattr(draw, "RARES", [])]
        picture = getattr(draw, "ICON", None)
        leads = list(getattr(draw, "LEADS", []))
        extras = list(getattr(draw, "EXTRAS", []))
    else:
        wanted = {path.stem: ticks(path) for path in sorted(art.glob("*.gif"))}
        variants, rares, picture, leads, extras = [], [], None, [], []
    need(sum(chance for chance, _ in rares) <= 1, "RARES の chance の合計が1を超える")

    bodies = set()
    for key in wanted:
        found = KEY.fullmatch(key)
        need(found, "絵の名前が決まりに合わない：%s" % key)
        bodies.add(found["body"])
    if None in bodies:
        need(bodies == {None}, "素の名前と，個体を付けた名前が混ざっている")
        leads, extras = [], []
    else:
        need(leads, "個体を描き分けるのに，LEADS が無い")
        need(len(set(leads + extras)) == len(leads + extras),
             "LEADS と EXTRAS に同じ個体がある")
        need(set(leads + extras) == bodies,
             "LEADS と EXTRAS の個体（%s）が，絵の個体（%s）と合わない"
             % ("・".join(sorted(set(leads + extras))), "・".join(sorted(bodies))))

    # 段階0の絵があると，theater はそれを先に探すので，描き分けない絵はどの演者にも映らない．
    for key in wanted:
        need(not (key.endswith("-0") and key[:-2] in wanted),
             "%s と %s の両方がある（%s は映らない）" % (key, key[:-2], key[:-2]))
    for body in leads + extras or [""]:
        need(pick(wanted, body, REQUIRED), "本体の「考える」の絵（%s）が無い"
             % "・".join(named(body, name) for name in REQUIRED))
    lengths = {len(frames) for frames in wanted.values()}
    need(len(lengths) == 1, "絵によって刻みの数が違う：%s" % sorted(lengths))
    idle = pick(wanted, (leads + [""])[0], REQUIRED)
    return wanted, variants, rares, leads, extras, picture or wanted[idle][0]


# ── アニメーション SVG ────────────────────────────────

def hexa(color: tuple[int, ...]) -> str:
    """色を，CSS の16進表記（#rrggbb）にする．"""
    return "#%02x%02x%02x" % color[:3]


def percent(tick: int, n: int) -> str:
    """刻みを，1周に占める位置（キーフレームの百分率）にする．"""
    return ("%.4f" % (tick * 100 / n)).rstrip("0").rstrip(".") + "%"


FROZEN = 0   # アニメーションを外して描かれるときに見せる刻み
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
# 色のクラス名：先頭の52色は1文字，53色目からは2文字．
CLASSES = list(LETTERS) + [a + b for a in LETTERS for b in LETTERS]
PATH = '<path class="%s" d="%s"/>'
LAYER = '<g class="layer%s" style="animation-name:k%d">%s</g>'
KEYFRAMES = "@keyframes k%d{%s}"


def cells(im: Image.Image) -> Cells:
    """1枚の絵を {(x, y): 色} にする（透明なドットは除く）．"""
    out = {}
    for y in range(SIDE):
        for x in range(SIDE):
            p = im.getpixel((x, y))
            need(p[3] in (0, 255), "半透明のドットがある")
            if p[3]:
                out[x, y] = p
    return out


def layers(pictures: list[Cells]) -> Layers:
    """ドットを，見せる刻みが同じものどうしの層に分ける．

    1周の間ずっと不透明な位置は，最も長く見せる色を全ての刻みで見せて下地にし，
    ほかの色は，その色の刻みの間だけ上に重ねる（下地は隠さずに済む）．透明になる
    刻みがある位置は，どの色も，その色の刻みの間だけ見せる．
    """
    always = tuple(range(len(pictures)))
    out = {}
    for y in range(SIDE):
        for x in range(SIDE):
            line = [cell.get((x, y)) for cell in pictures]
            shown = {}
            for t, color in enumerate(line):
                if color:
                    shown.setdefault(color, []).append(t)
            if None not in line:
                under = max(shown, key=lambda color: (len(shown[color]), color))
                shown[under] = always
            for color, at in shown.items():
                out.setdefault(tuple(at), set()).add(((x, y), color))
    return out


def steps(shown: Ticks, n: int) -> str:
    """層を見せる・隠すの切り替えを，1周 n 刻みのキーフレームの中身にする．"""
    on = set(shown)
    return "".join("%s{opacity:%d}" % (percent(t, n), t in on)
                   for t in range(n)
                   if t == 0 or (t in on) != (t - 1 in on))


def paths(marks: set[Mark], classes: dict[Color, str]) -> str:
    """ドットの集まりを，色ごとの横線の集まり（<path>）にする．

    線は左上から順に，前の線の終わりからの相対位置でつなぐ（絶対位置より短い）．
    """
    runs = {}
    for (x, y), color in sorted(marks, key=lambda mark: (mark[0][1], mark[0][0])):
        row = runs.setdefault(color, [])
        if row and row[-1][1] == y and row[-1][0] + row[-1][2] == x:
            row[-1][2] += 1
        else:
            row.append([x, y, 1])
    out = []
    for color, row in sorted(runs.items()):
        d, pen = [], (0, 0)
        for x, y, w in row:
            d.append("m%d %dh%d" % (x - pen[0], y - pen[1], w))
            pen = (x + w, y)
        out.append(PATH % (classes[color], "".join(d)))
    return "".join(out)


def layer(shown: Ticks, marks: set[Mark], classes: dict[Color, str],
          n: int, i: int) -> tuple[str, str]:
    """1つの層を，1周 n 刻みの SVG の記述（キーフレームと，ドットのまとまり）にする．

    アニメーションを外すと刻み FROZEN の絵になるよう，その刻みに見せない層は，
    素の状態で隠しておく（off）．
    """
    off = "" if FROZEN in shown else " off"
    return (KEYFRAMES % (i, steps(shown, n)),
            LAYER % (off, i, paths(marks, classes)))


def merged(found: Layers, n: int) -> Layers:
    """層を，ほかの層へ配って減らす．

    ある層の刻みを，それに含まれる刻みだけを見せるほかの層を幾つか合わせて，ちょうど
    覆えることがある．そのとき，層のドットをそれらの層へ配っても同じ絵になる（同じドットを
    2つの層が同時に見せてもよい）．配った先で増える文字数が，その層の記述の文字数より少なければ配る．
    記述の短い層から順に試し，配れる層が無くなるまで繰り返す．全ての刻みで見せる層は
    下地なので，配らない．
    """
    always = tuple(range(n))
    out = {shown: set(marks) for shown, marks in found.items()}
    sets = {shown: frozenset(shown) for shown in out}
    classes = {color: LETTERS[0] for marks in out.values() for _, color in marks}

    def length(shown: Ticks, marks: set[Mark]) -> int:
        return sum(map(len, layer(shown, marks, classes, n, 0)))

    def cover(shown: Ticks) -> list[Ticks] | None:
        """shown をちょうど覆う，ほかの層の組（残りを最も多く覆う層から取る）．"""
        inside = [other for other in sorted(out)
                  if other != shown and sets[other] <= sets[shown]]
        left, chosen = set(shown), []
        while left:
            best = max(inside, key=lambda other: len(sets[other] & left),
                       default=None)
            if best is None or not sets[best] & left:
                return None
            chosen.append(best)
            left -= sets[best]
        return chosen

    size = {shown: length(shown, marks) for shown, marks in out.items()}
    moved = True
    while moved:
        moved = False
        for shown in sorted(out, key=lambda shown: (size[shown], shown)):
            onto = None if shown == always else cover(shown)
            if onto is None:
                continue
            grown = {other: length(other, out[other] | out[shown])
                     for other in onto}
            if sum(grown[other] - size[other] for other in onto) < size[shown]:
                for other in onto:
                    out[other] |= out[shown]
                    size[other] = grown[other]
                del out[shown]
                moved = True
    return out


def encode(found: Layers, n: int) -> str:
    """層を，1周 n 刻みの SVG の文字列にする．

    層ごとに，見せる・隠すの切り替えを CSS のアニメーションで持つ．全ての刻みで
    見せる層（下地）を先に描き，ほかの層をその上に描く．
    """
    always = tuple(range(n))
    colors = sorted({color for marks in found.values() for _, color in marks})
    need(len(colors) <= len(CLASSES),
         "1枚の絵の色が%d色を超えた：%d色" % (len(CLASSES), len(colors)))
    classes = dict(zip(colors, CLASSES))

    css = [".%s{stroke:%s}" % (classes[color], hexa(color))
           for color in colors]
    groups = [paths(found.get(always, set()), classes)]
    for i, shown in enumerate(sorted(set(found) - {always})):
        keyframes, group = layer(shown, found[shown], classes, n, i)
        css.append(keyframes)
        groups.append(group)

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d"'
        ' shape-rendering="crispEdges">'
        "<style>.layer{animation-duration:%gs;"
        "animation-timing-function:step-end;"
        "animation-iteration-count:infinite;animation-delay:0s}"
        ".off{opacity:0}%s</style>"
        '<g fill="none" stroke-width="1" transform="translate(0 .5)">'
        "%s</g></svg>"
    ) % (SIDE, SIDE, n * TICK / 1000, "".join(css), "".join(groups))


def delay(tick: int) -> str:
    """刻みの数だけずらす位相を，theater が SVG に書く形（-0.3s など）にする．"""
    return "-%gs" % (tick * TICK / 1000)


def svg(frames: Frames) -> str:
    """刻みごとの絵を，1枚のアニメーション SVG にする．

    theater は，分身の絵の位相を `animation-delay:0s` の書き換えでずらす．最も長く
    なるずらし方でも上限に収まることを確かめる（色の置き換えは長さを変えない）．
    """
    n = len(frames)
    out = encode(merged(layers([cells(im) for im in frames]), n), n)
    longest = len(out) - len("0s") + max(len(delay(t)) for t in range(n))
    need(longest <= LIMIT, "SVG が上限を超えた：位相をずらすと %d 文字" % longest)
    return out


def sprites(
    out: Path, wanted: dict[str, Frames], variants: list[Variant],
    rares: list[Rare], leads: list[str], extras: list[str],
) -> None:
    """絵ごとの SVG と，絵の一覧を書き出す．個体を描き分けるなら，SVG は個体ごとの
    下位ディレクトリに置き，一覧に個体の名前を足す．

    書くのは中身が変わるファイルだけで，消すのは要らなくなったファイルと，空になった
    ディレクトリだけである．途中で止まっても，まだ書いていない絵は前のまま残る．
    """
    index = {
        "ticks": len(next(iter(wanted.values()))),
        "sprites": list(wanted),
        "variants": [[hexa(color) for color in variant]
                     for variant in variants],
        "rares": [{"chance": chance,
                   "swaps": {hexa(was): hexa(now) for was, now in swaps.items()}}
                  for chance, swaps in rares],
    }
    if leads:
        index |= {"leads": leads, "extras": extras}
    # 全ての絵が上限に収まってから，書き始める．
    written = {key + ".svg": svg(frames) for key, frames in wanted.items()}
    written["index.json"] = json.dumps(index, ensure_ascii=False, indent=2) + "\n"

    for name, text in written.items():
        path, data = out / name, text.encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != data:
            path.write_bytes(data)
    kept = {out / name for name in written}
    for old in sorted(out.rglob("*"), reverse=True):    # 中身を，入れ物より先に
        if old.is_dir():
            if not any(old.iterdir()):
                # OneDrive は配下のディレクトリを読み取り専用にし，Windows はそれを消させない．
                old.chmod(stat.S_IWRITE)
                old.rmdir()
        elif old not in kept:
            old.unlink()
    sizes = [f.stat().st_size for f in out.rglob("*.svg")]
    print("sprites: %d 枚，計 %d KB，最大 %d KB"
          % (len(sizes), sum(sizes) // 1024, max(sizes) // 1024))


# ── アイコン ──────────────────────────────────────────

def icon(out: Path, picture: Image.Image) -> None:
    """アイコンを書き出す：絵を8倍（512ドット）にした PNG．"""
    out.parent.mkdir(exist_ok=True)
    picture.resize((SIDE * 8, SIDE * 8), Image.NEAREST).save(out)
    print("icon:", out.name)


# ── 並べた GIF ────────────────────────────────────────

def sheet(
    out: Path, tiles: list[Frames],
    scale: int, cols: int, pad: int, margin: int, bg: Color | None,
) -> None:
    """刻みごとの絵を幾つか並べた GIF を書き出す．絵には説明の文字を入れない．

    絵を cols 個ずつ折り返して並べ，絵の間を pad，外周を margin ドット空けて，
    全体を scale 倍にする．bg が None なら背景を透過にする．
    """
    lines = (len(tiles) + cols - 1) // cols
    size = (cols * (SIDE + pad) - pad + 2 * margin,
            lines * (SIDE + pad) - pad + 2 * margin)
    shots = []
    for t in range(len(tiles[0])):
        fr = Image.new("RGBA", size, bg or (0, 0, 0, 0))
        for i, tile in enumerate(tiles):
            spot = (margin + (i % cols) * (SIDE + pad),
                    margin + (i // cols) * (SIDE + pad))
            fr.alpha_composite(tile[t], spot)
        shots.append(fr)

    # 色を減らさない：全ての刻みの色をそのまま並べたパレットに，1ドットずつ引き当てる
    # （quantize は近い色を取り違える）．透過にするなら，0番を透明に充てる．
    colors = sorted({c for fr in shots
                     for _, c in fr.getcolors(1 << 16) if c[3]})
    clear = bg is None
    first = 1 if clear else 0
    need(first + len(colors) <= 256, "%s：並べた絵%sの色が%d色を超えた：%d色" % (
        out.name, "" if clear else "と背景", 256 - first, len(colors)))
    index = {c: first + i for i, c in enumerate(colors)}
    palette = [0, 0, 0] * first + [v for c in colors for v in c[:3]]
    frames = []
    for fr in shots:
        rgba = fr.tobytes()
        dots = bytes(index[tuple(rgba[k:k + 4])] if rgba[k + 3] else 0
                     for k in range(0, len(rgba), 4))
        im = Image.frombytes("P", size, dots)
        im.putpalette(palette)
        frames.append(im.resize((size[0] * scale, size[1] * scale),
                                Image.NEAREST))
    extra = {"transparency": 0, "disposal": 2} if clear else {}
    frames[0].save(out, save_all=True, append_images=frames[1:],
                   duration=TICK, loop=0, **extra)
    print("%s: %d KB" % (out.name, out.stat().st_size // 1024))


def awake(wanted: dict[str, Frames], body: str) -> list[str]:
    """個体 body の本体の働く役割の，場面と眠気の無い絵のキー（持っているものだけ．役割の順）．"""
    found = [pick(wanted, body, ["main-%s-0" % role, "main-%s" % role])
             for role in WORKING]
    return [key for key in found if key]


def readme_preview(out: Path, wanted: dict[str, Frames], body: str) -> None:
    """README に載せる GIF を書き出す：個体 body の本体の働く役割を，透過の背景に1段で並べる．"""
    tiles = [wanted[key] for key in awake(wanted, body)]
    sheet(out, tiles, scale=2, cols=len(tiles), pad=8, margin=0, bg=None)


def recolored(frames: Frames, swaps: Swaps) -> Frames:
    """刻みごとの絵の色を，swaps のとおりに置き換える（theater がパネルでするのと同じ）．"""
    to = {bytes(was[:3]): bytes(now[:3]) for was, now in swaps.items()}
    done: dict[int, Image.Image] = {}       # 同じ絵が幾つもの刻みに並ぶので，1度だけ塗る
    for im in frames:
        if id(im) not in done:
            rgba = im.tobytes()
            dots = b"".join(to.get(rgba[k:k + 3], rgba[k:k + 3]) + rgba[k + 3:k + 4]
                            for k in range(0, len(rgba), 4))
            done[id(im)] = Image.frombytes("RGBA", im.size, dots)
    return [done[id(im)] for im in frames]


def check_preview(out: Path, wanted: dict[str, Frames], bodies: list[str],
                  rares: list[Rare]) -> None:
    """確かめ用の GIF を書き出す：全ての絵を，黒背景に6つずつ並べる．

    個体ごとに（bodies の順），本体の働く役割（段階0．無ければ眠気を描き分けない絵），
    分身の働く役割，本体の眠気の段階1・2・3それぞれの働く役割，「眠る」と深い眠りの順．
    同じ役割では，場面の無い絵を先に，場面の付いた絵を場面の名前の順に並べる．
    まれな色変わりがあれば，その1つごとに，色を置き換えた全ての絵を，新しい段から同じ順で
    続けて並べる．
    """
    def order(key: str) -> tuple[int, int, int, str]:
        body, _, name = key.rpartition("/")
        who, role, *more = name.split("-")
        scene = next((part for part in more if not part.isdigit()), "")
        level = int(more[-1]) if more and more[-1].isdigit() else 0
        line = (len(LEVELS) + 1 if role in ("rest", "deep") else 1 if who == "sub"
                else 1 + level if level else 0)
        return bodies.index(body), line, (ROLES + ["deep"]).index(role), scene

    plain = [wanted[key] for key in sorted(wanted, key=order)]
    if rares:                               # 色変わりの絵が新しい段から始まるよう，空きで埋める
        blank = [Image.new("RGBA", (SIDE, SIDE))] * len(plain[0])
        plain += [blank] * (-len(plain) % len(WORKING))
    tiles = plain + [recolored(tile, swaps) for _, swaps in rares for tile in plain]
    sheet(out, tiles, scale=4, cols=len(WORKING), pad=3, margin=3,
          bg=(0, 0, 0, 255))


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    character = Path(sys.argv[1]).resolve()
    wanted, variants, rares, leads, extras, picture = load(character / "art")
    bodies = leads + extras or [""]      # 個体の順（描き分けなければ，名の無い1つ）
    sprites(character / "sprites", wanted, variants, rares, leads, extras)
    icon(character / ".claude-plugin" / "icon.png", picture)
    readme_preview(character / "preview.gif", wanted, bodies[0])
    if len(sys.argv) > 2:
        check_preview(Path(sys.argv[2]), wanted, bodies, rares)
