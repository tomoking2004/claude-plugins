"""役割ごとのキツネを描く．

ベースキャラ（fox_main.gif＝本体，fox_sub.gif＝分身）の待機アニメーションに，
役割の小道具・前足・目・眠気を重ねる．時間の刻みは100ms，1周48刻み（4.8秒）で，
ベースキャラと同じ長さ．書き出しは theater の tools/build.py が担い，この
モジュールの sprites()・VARIANTS・RARES・ICON を読む．
"""
import colorsys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image

Color = tuple[int, int, int, int]
Point = tuple[int, int]
Pixels = Any  # Image.load() が返す，[x, y] で読み書きするドットの表
Palette = dict[str, Color]

ART = Path(__file__).resolve().parent
MAIN, SUB = ART / "fox_main.gif", ART / "fox_sub.gif"
N, TICK = 48, 100

EDGE = (122, 52, 16, 255)
FUR = (242, 162, 58, 255)
PAW = (56, 40, 36, 255)
EYE = (58, 32, 16, 255)
PINK = (236, 120, 120, 255)
METAL_D = (78, 78, 92, 255)
PAPER, PAPER_D = (250, 240, 215, 255), (196, 170, 130, 255)
INK = (40, 50, 80, 255)
STEAM = (225, 222, 215, 255)


# ── ベースキャラ ────────────────────────────────────

def ticks(path: Path) -> list[Image.Image]:
    """ベースキャラの GIF を，100msごとの48刻みの絵（64×64）にする．"""
    im = Image.open(path)
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        f = im.convert("RGBA").resize((64, 64), Image.NEAREST)
        out += [f] * (im.info["duration"] // TICK)
    assert len(out) == N, len(out)
    return out


SUB_BASE, MAIN_BASE = ticks(SUB), ticks(MAIN)   # 分身・本体のベースキャラ（48刻み）


# ── 描画の道具 ──────────────────────────────────────

def line(px: Pixels, a: Point, b: Point, color: Color, r: int = 0) -> None:
    """a から b へ線を引く．線の幅は 2r+1 ドット．"""
    (x0, y0), (x1, y1) = a, b
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1):
        x, y = round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n)
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if 0 <= x + dx < 64 and 0 <= y + dy < 64:
                    px[x + dx, y + dy] = color


def rect(
    px: Pixels, x0: int, y0: int, x1: int, y1: int,
    fill: Color, edge: Color | None = None,
) -> None:
    """四角を塗る．edge を渡せば，外周の1ドットをその色にする．"""
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            framed = edge and (x in (x0, x1) or y in (y0, y1))
            px[x, y] = edge if framed else fill


def paw(px: Pixels, x: int, y: int) -> None:
    """前足の先を，(x, y) を中心に描く．"""
    rect(px, x - 2, y - 2, x + 2, y + 1, PAW, EDGE)


def arm(px: Pixels, shoulder: Point, hand: Point) -> None:
    """shoulder から hand へ腕を伸ばし，hand に前足の先を描く．"""
    line(px, shoulder, hand, EDGE, 2)
    line(px, shoulder, hand, FUR, 1)
    paw(px, *hand)


def stamp(px: Pixels, x0: int, y0: int, rows: list[str], pal: Palette) -> None:
    """文字の並びで描いた小さな絵を置く（"." は透明）．"""
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch != ".":
                px[x0 + i, y0 + j] = pal[ch]


# ベースキャラで，刻み0（目を閉じている）と同じ姿勢のまま目だけを開いた刻み
OPEN = SUB_BASE[16]
# ベースキャラで，頭と体が1ドット沈む刻み
DY = [1 if t % 16 >= 8 else 0 for t in range(N)]
EYE_BOXES = [(range(17, 28), range(21, 31)), (range(33, 45), range(21, 31))]
EYE_COLORS = {   # 開いた目の色
    (74, 42, 24, 255), (104, 62, 36, 255),
    (255, 250, 240, 255), (176, 120, 84, 255),
}


class Sleepiness:
    """刻み t での，本体の眠気（コンテキストの量）の表れ．分身は常に段階0．

    level：眠気の段階（0〜3）．shut：目を閉じる．yawn：あくびの経過（あくび中でなければ None）．
    nod：頭が下がる量（船をこぐ）．
    """

    def __init__(self, t: int, level: int) -> None:
        """段階1でまぶたが重くなり，2であくびが加わる．3は目を閉じて船をこぎ，起きてあくびをする．"""
        self.level = level
        self.shut = level >= 1 and t % 12 < 3
        start = {2: 18, 3: 36}.get(level)   # あくびの始まり（3はハッと起きたあと）
        self.yawn = None
        if start is not None and 0 <= t - start < 12:
            self.yawn = t - start
        self.nod = 0
        if level == 3:
            self.nod = (0 if t < 10 or t >= 34 else 1 if t < 18
                        else 2 if t < 26 else 3)
            self.shut = 6 <= t < 34


def head_shift(f: Image.Image, dx: int, dy: int) -> None:
    """頭（上37行，左53列）だけをずらす．dy は下向き（0以上）．"""
    if not (dx or dy):
        return
    px = f.load()
    head = f.crop((0, 0, 53, 37))
    for y in range(37):
        for x in range(53):
            px[x, y] = (0, 0, 0, 0)
    f.alpha_composite(head, (dx, dy))


def working(t: int, leaf: bool) -> Image.Image:
    """役割の土台：ベースキャラの刻み t の絵で，目を閉じ，分身なら葉っぱを頭に固定したもの．

    尻尾の揺れ・耳のぴくっ・体の沈みは，ベースキャラのまま残す．
    """
    f = MAIN_BASE[t].copy()
    px, shut = f.load(), MAIN_BASE[0].load()
    dy = DY[t]
    for xs, ys in EYE_BOXES:   # 目は閉じた状態にそろえる（役割が開け閉めする）
        for y in ys:
            for x in xs:
                px[x, y + dy] = shut[x, y]
    if leaf:                   # 葉っぱは揺らさず，頭と一緒に動かす
        sub = SUB_BASE[0].load()
        for y in range(64):
            for x in range(64):
                if sub[x, y] != shut[x, y] and y + dy < 64:
                    px[x, y + dy] = sub[x, y]
    return f


WORKING = {(t, leaf): working(t, leaf)
           for t in range(N) for leaf in (False, True)}


def fox(
    t: int, leaf: bool, sl: Sleepiness,
    eyes: bool = True, dx: int = 0, head: Point = (0, 0),
) -> tuple[Image.Image, Pixels]:
    """作業中のキツネの絵と，そのドットの表を返す．役割はこの上に小道具と前足を描く．

    ベースキャラの待機アニメーション（尻尾・耳・体の沈み）をそのまま使い，目は役割に
    合わせて開け閉めする（eyes）．開いた目はベースキャラの開いた目をそのまま写す．葉っぱは分身
    （leaf=True）だけで，頭に固定する．dx：視線の左右．head：頭のずれ．
    sl に従って，目を閉じ，あくびの口を描き，頭を下げる．
    """
    f = WORKING[t, leaf].copy()
    px = f.load()
    dy = DY[t]
    if eyes and not sl.shut and sl.yawn is None:
        o = OPEN.load()
        for xs, ys in EYE_BOXES:
            for y in ys:
                for x in xs:
                    if px[x, y + dy] == EYE:
                        px[x, y + dy] = FUR
        for xs, ys in EYE_BOXES:
            for y in ys:
                for x in xs:
                    if o[x, y] in EYE_COLORS:
                        px[x + dx, y + dy] = o[x, y]
    if sl.yawn is not None:  # 大きく開けた口
        for x in range(29, 32):
            px[x, 35 + dy] = px[x, 39 + dy] = EDGE
        for y in (36, 37, 38):
            px[28, y + dy] = px[32, y + dy] = EDGE
            for x in range(29, 32):
                px[x, y + dy] = PINK
    head_shift(f, head[0], head[1] + sl.nod)
    return f, f.load()


def blinking(t: int, period: int, offset: int) -> bool:
    """period 刻みに1度のまばたきが，刻み t に当たるか．"""
    return (t + offset) % period == 0


# ── 役割 ────────────────────────────────────────────

def think(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """考える：ベースキャラの待機アニメーションそのまま（眠気は，段階3で頭が下がるだけ）．"""
    f = (SUB_BASE if leaf else MAIN_BASE)[t].copy()
    head_shift(f, 0, sl.nod)
    return f


WOOD_PAL = {"o": (90, 54, 28, 255), "w": (204, 152, 98, 255),
            "g": (184, 130, 80, 255), "h": (222, 174, 120, 255),
            "f": (150, 98, 56, 255), "F": (124, 78, 42, 255)}


def low_table(
    px: Pixels, top: int, depth: int, legs: Point = (8, 53),
) -> None:
    """木の座卓．上から少し見下ろした天板（木目つき）と，手前の縁，脚．"""
    wood, x0, x1 = WOOD_PAL, 5, 58
    for y in range(top, top + depth):          # 天板
        for x in range(x0, x1 + 1):
            grain = (x * 7 + (y - top) * 13) % 23 < 3
            key = "h" if y == top else "g" if grain else "w"
            px[x, y] = wood[key]
    for y in (top + depth, top + depth + 1):   # 手前の縁
        for x in range(x0, x1 + 1):
            px[x, y] = wood["f"] if y == top + depth else wood["F"]
    for x in range(x0, x1 + 1):
        px[x, top - 1] = px[x, top + depth + 2] = wood["o"]
    for y in range(top - 1, top + depth + 3):
        px[x0 - 1, y] = px[x1 + 1, y] = wood["o"]
    for lx in legs:                            # 脚
        for y in range(top + depth + 3, 62):
            px[lx - 1, y] = px[lx + 3, y] = wood["o"]
            for x in range(lx, lx + 3):
                px[x, y] = wood["f"] if x == lx else wood["F"]
        for x in range(lx - 1, lx + 4):
            px[x, 62] = wood["o"]


BOOK_PAL = {"o": (70, 26, 22, 255), "C": (150, 64, 52, 255),
            "c": (124, 50, 42, 255), "S": (110, 42, 36, 255),
            "G": (214, 172, 84, 255), "p": (246, 236, 212, 255),
            "q": (206, 192, 166, 255)}
BOOK_ROWS = [".pqpqpqpqpqp.....pqpqpqpqpqp.",   # ページの小口（上からのぞく）
             "ooooooooooooooooooooooooooooo",
             "oCCCCCCCCCCCoSSSoCCCCCCCCCCCo",
             "oCcccccccccCoSGSoCcccccccccCo",   # 表紙の縁の押し型と，背の金の帯
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcCCCCCCCcCoSSSoCcCCCCCCCcCo",
             "oCcccccccccCoSGSoCcccccccccCo",
             "oCCCCCCCCCCCoSSSoCCCCCCCCCCCo",
             "ooooooooooooooooooooooooooooo"]


def research(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """調べる：布張りの本を自分へ向けて開いて読む（見えるのは表紙・裏表紙と背，上にページの小口）．

    本がゆっくり上下し，視線が行を追う．ページをめくるときと，あくびのときは，
    本を大きく下げる．
    """
    gaze = [-1, -1, 0, 0, 1, 1][(t // 2) % 6]
    f, px = fox(t, leaf, sl, eyes=not blinking(t, 24, 5), dx=gaze)
    b = [0, 0, 1, 2, 2, 1][(t // 3) % 6]                       # ゆっくり上下
    b = {30: 2, 31: 4, 32: 5, 33: 5, 34: 5, 35: 5, 36: 4, 37: 2}.get(t, b)
    if sl.yawn is not None:
        b = min(7, 2 + sl.yawn) if sl.yawn < 8 else 7 - 2 * (sl.yawn - 8)
    top = 38 + b
    flip = {32: (33, 42, 29), 33: (29, 31, 25), 34: (18, 27, 29)}.get(t)
    if flip:  # めくれるページ
        x0, x1, y0 = flip
        rect(px, x0, y0, x1, top, PAPER, PAPER_D)
    stamp(px, 16, top - 1, BOOK_ROWS, BOOK_PAL)
    sparkle(px, t, 16, top - 1, BOOK_SPARKS)
    paw(px, 16, top + 9)
    paw(px, 44, top + 9)
    return f


INKWELL_PAL = {"o": (36, 40, 66, 255), "k": (96, 108, 140, 255),
               "i": (34, 40, 74, 255), "h": (176, 196, 226, 255),
               "c": (150, 98, 56, 255)}
INKWELL_ROWS = ["..ccc..",      # コルクの栓
                "..oko..",
                ".ooooo.",
                "oiiiiho",
                "oiiiiho",
                "oiiiiio",
                "oiiiiio",
                ".ooooo."]
PAPER_PAL = {"p": (248, 242, 226, 255), "e": (210, 200, 178, 255)}
QUILL_V, QUILL_S = (250, 248, 240, 255), (214, 210, 200, 255)
QUILL_E, NIB = (170, 164, 154, 255), (40, 40, 52, 255)


def quill(px: Pixels, nx: int, ny: int) -> None:
    """羽ペン．ペン先（nx, ny）から左上へ（持つ右の前足の肩の側へ），軸の右に羽根をつける．"""
    tx, ty = nx - 6, ny - 13
    n = 13
    pts = [(round(nx + (tx - nx) * i / n), round(ny + (ty - ny) * i / n))
           for i in range(n + 1)]
    for i, (x, y) in enumerate(pts):
        if i >= 4:                              # 羽根（根元と先は細く）
            w = 1 if i in (4, 5, n) else 2
            for k in range(1, w + 1):
                px[x + k, y] = QUILL_S if k == w else QUILL_V
            px[x + w + 1, y] = QUILL_E
    for i, (x, y) in enumerate(pts):            # 軸とペン先
        px[x, y] = NIB if i < 2 else QUILL_V if i >= 4 else QUILL_S


LINE = 18             # 「書く」で1行を書く刻み
LINE_ROWS = (47, 45)  # 書く行の高さ（キツネから見た1行目，2行目の順）
LINE_START = 37       # 行頭の字の位置（キツネから見た左端．見る人からは右端）
HAND_Y = 46           # 書く前足の高さ


def write(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """書く：座卓の和紙に，羽ペンを大きく走らせて2行書く．

    キツネはこちらを向いて座るので，字はキツネから見て左から右へ，行は向こうから手前へ
    書く（見る人からは，字は右から左へ，行は下から上へ進む）．羽ペンは右の前足（見る人から
    は左）で持ち，左の前足で紙を押さえる．頭も羽ペンを追って傾く．2行を書いたら，腕を大きく
    回してガラスのインク壺に浸し，新しい紙の行頭で構えて1周を終える．あくびの間は前足を
    止め，羽ペンを口の前からどける（その間は字も進まない）．
    """
    dip = [(17, 42), (13, 38), (11, 36), (11, 37),
           (13, 36), (19, 39), (26, 42), (32, 44)]
    dipped = 2 * LINE + len(dip)                # 浸し終える刻み．ここからは新しい紙
    written = []                                # 行ごとの，書き進めた刻みの数（あくびの間は数えない）
    if t < dipped:
        for row in range(len(LINE_ROWS)):
            begin = row * LINE
            written.append(sum(Sleepiness(u, sl.level).yawn is None
                               for u in range(begin, min(t, begin + LINE))))
    if sl.yawn is not None:                     # 前足を止め，羽ペンを左へどける
        hx, hy = 20, 45
    elif t < 2 * LINE:                          # 前足は，どちらの行でも同じ高さで走る
        s = written[t // LINE]
        hx, hy = LINE_START - 1 - s, HAND_Y - s % 2
    elif t < dipped:
        hx, hy = dip[t - 2 * LINE]
    else:                                       # 行頭で構える
        hx, hy = LINE_START - 1, HAND_Y
    lean = 0 if sl.yawn is not None else -1 if hx < 26 else 1 if hx > 34 else 0
    f, px = fox(t, leaf, sl, eyes=not blinking(t, 16, 9),
                dx=lean, head=(lean, 0))
    low_table(px, 44, 6, legs=(9, 50))
    rect(px, 17, 44, 41, 48, PAPER_PAL["p"])    # 和紙（天板の上に寝かせる）
    line(px, (17, 49), (41, 49), PAPER_PAL["e"])
    for y, s in zip(LINE_ROWS, written):        # 書いた字：1刻みに1ドット，行頭から伸びる
        for x in range(LINE_START + 1 - s, LINE_START + 1):
            if (LINE_START - x) // 2 % 3 != 2:  # 2ドットずつ，2つ書いて1つ空ける
                px[x, y] = INK
    stamp(px, 8, 37, INKWELL_ROWS, INKWELL_PAL)
    sparkle(px, t, 8, 37, INKWELL_SPARKS)
    paw(px, 40, 47)                             # 紙を押さえる左の前足
    quill(px, hx - 1, hy)
    paw(px, hx, hy)
    return f


LID_PAL = {"o": (62, 64, 74, 255), "L": (222, 224, 230, 255),
           "m": (184, 188, 196, 255), "d": (150, 154, 164, 255),
           "H": (88, 90, 100, 255), "B": (164, 168, 178, 255)}
LID_ROWS = ["..ooooooooooooooooooo..",
            ".oLLLLLLLLLLLLLLLLLLLo.",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "oLmmmmmmmmmmmmmmmmmmmdo",
            "odddddddddddddddddddddo",
            "oHHHHHHHHHHHHHHHHHHHHHo"]   # 23×13ドット（実物に近い縦横比）．下端は蝶番
BASE_ROWS = ["oBBBBBBBBBBBBBBBBBBBBBBBo",
             ".ooooooooooooooooooooooo."]


def laptop(px: Pixels) -> None:
    """座卓の上のノートパソコン．見えるのは銀色のふたの外側（肉球のシール）と，キーボード側の縁．"""
    low_table(px, 52, 3)
    for x in range(19, 43):                     # 天板に落ちる影
        px[x, 52] = WOOD_PAL["g"]
    stamp(px, 19, 37, LID_ROWS, LID_PAL)
    stamp(px, 18, 50, BASE_ROWS, LID_PAL)
    for x, y in ((26, 41), (29, 40), (32, 41)):   # 肉球のシール：指
        rect(px, x, y, x + 1, y + 1, METAL_D)
    rect(px, 28, 43, 31, 45, METAL_D)             # 肉球のシール：掌
    px[27, 44] = px[32, 44] = METAL_D


def run(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """実行する：前のノートパソコンを必死にカタカタ打つ．

    前足がふたの上へ交互に跳ね上がり（下りた前足はキーボードの上で，ふたに隠れる），
    打つたびに頭が揺れる．ときどき両方の前足をそろえて構え，Enter を押し込む
    （腕は伸ばさない）．あくびのときは打つのを止める．
    """
    k = t % 16
    enter = k >= 12
    bob = int(k == 14) if enter else t % 2        # 打つたびに頭が揺れる
    if sl.yawn is not None:                       # あくびの間は打たない
        bob = 0
    f, px = fox(t, leaf, sl, eyes=enter or not blinking(t, 16, 5),
                head=(0, bob))
    laptop(px)
    sparkle(px, t, 19, 37, LID_SPARKS)
    if sl.yawn is not None:
        return f
    if not enter:                                 # ふたの上へ交互に跳ね上がる
        paw(px, *((21, 35) if t % 2 else (39, 35)))
    elif k < 14:                                  # 両方の前足をそろえて構え…
        paw(px, 21, 34)
        paw(px, 39, 34)
    # 14・15：両方の前足で Enter を押し込む（前足はふたに隠れ，頭がこくんと揺れる）
    return f


CUP_PAL = {  # 湯呑み（灰緑の釉薬の焼き物．上から緑茶が見え，下は素焼きの高台）
    "o": (74, 86, 78, 255),      # 縁取り
    "t": (128, 160, 72, 255),    # 緑茶
    "T": (160, 188, 96, 255),    # 緑茶の光
    "r": (214, 222, 206, 255),   # 口縁の光
    "g": (158, 178, 150, 255),   # 釉薬
    "h": (196, 212, 188, 255),   # 釉薬の光
    "s": (122, 142, 116, 255),   # 釉薬の陰
    "b": (96, 112, 100, 255),    # 線の模様
    "c": (176, 124, 82, 255),    # 素焼きの高台
}
CUP_ROWS = [".ooooooooooo.",       # 13×11ドット．口縁を少し上から見て，緑茶が見える
            "orTttttttttro",
            "o.rrrrrrrrr.o",
            "ohhgggggggsso",
            "ohhgggggggsso",
            "obbbbbbbbbbbo",
            "ohhgggggggsso",
            ".ohggggggsso.",
            ".ohggggggsso.",
            "..occccccco..",
            "...ooooooo..."]


def cup(px: Pixels, x0: int, y0: int) -> None:
    """湯呑みを，左上を (x0, y0) にして置く．"""
    stamp(px, x0, y0, CUP_ROWS, CUP_PAL)
    px[x0 + 1, y0 + 2] = px[x0 + 11, y0 + 2] = CUP_PAL["o"]   # 口縁の下の左右


def watch(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """見守る：分身の働きを，湯呑みのお茶を飲みながら待つ．

    湯呑みを口まで大きく持ち上げて一口飲み，湯気がゆらゆら高く昇る．
    あくびのときは飲まない（持ち上げた湯呑みが口を覆うため）．
    """
    sip = {36: 3, 37: 6, 38: 9, 39: 9, 40: 9, 41: 9, 42: 6, 43: 3}
    lift = (t // 6) % 2
    if sl.yawn is None:
        lift = sip.get(t, lift)
    f, px = fox(t, leaf, sl, eyes=False)
    top = 42 - lift
    cup(px, 24, top)
    sparkle(px, t, 24, top, CUP_SPARKS)
    if lift <= 1:
        for k in range(3):
            h = (t + 5 * k) % 15
            x = 30 + [0, 1, 1, 0, -1, -1][(t // 2 + k) % 6]
            if top - 3 - h > 18:
                px[x, top - 2 - h] = px[x, top - 3 - h] = STEAM
    for x in (21, 36):   # 両方の前足で両脇から包むように持つ（湯呑みの縁取りにだけ重ねる）
        rect(px, x, top + 4, x + 3, top + 7, PAW, EDGE)
    return f


def call(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """呼ぶ：ユーザーの返事や許可を待ち，こちらを向いて，胸の前で前足を小さく振る．"""
    f, px = fox(t, leaf, sl, eyes=not blinking(t, 12, 7))
    arm(px, (40, 42), [(45, 33), (47, 32)][(t // 3) % 2])
    return f


def rest(t: int, leaf: bool, sl: Sleepiness) -> Image.Image:
    """眠る：働き終えて，頭を垂れて眠る．ゆっくり息をして頭が上下する．眠気は重ねない．"""
    f = WORKING[t, leaf].copy()
    head_shift(f, 0, 3 + (t // 12) % 2)
    return f


# ── 金のきらめき ────────────────────────────────────

ARM, CORE = 1, 2   # きらめきの腕と芯：元の色から，青をこの数だけずらして描く
SPARK = [0, 1, 1, 0]   # きらめきの1回：刻みごとの，十字の腕の長さ


def twin(color: tuple[int, ...], step: int) -> Color:
    """元の色と見分けのつかない色（青を step だけずらす）．金になったときだけ，別の色に替わる．"""
    return (color[0], color[1], color[2] + step, 255)


def sparkle(px: Pixels, t: int, x0: int, y0: int, spots: dict[int, Point]) -> None:
    """小道具（左上が x0, y0）の上に，十字のきらめきを置く．spots：始まる刻み → 小道具の中の位置．

    きらめきは4刻み（SPARK）：1ドットが光り，小さな十字に開いて，1ドットに戻る．十字は，先の
    1ドットが腕の色で，その内側が芯の色．1周の終わりにかかるきらめきは，次の周の頭へ
    続く．金にする色のドットだけを，元の色と見分けのつかない色に描き替えるので，
    ふだんの絵では見えず，金になったときだけ，描き替えた色が明るく替わる．
    小道具に重なるもの（前足など）より先に呼ぶ．
    """
    for start, (dx, dy) in spots.items():
        if (t - start) % N >= len(SPARK):
            continue
        x, y = x0 + dx, y0 + dy
        reach = SPARK[(t - start) % N]
        marks = [(x, y, CORE if reach else ARM)]
        marks += [(x + i * k, y + j * k, ARM if k == reach else CORE)
                  for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))
                  for k in range(1, reach + 1)]
        for i, j, step in marks:
            if px[i, j] in GILDED:
                px[i, j] = twin(px[i, j], step)


# きらめく刻みと位置（小道具の左上から）．小さなきらめきを，面のあちこちで次々に点す．
# 前足に隠れる所と，書き出す絵の刻み0（描く刻み START）には置かない．
BOOK_SPARKS = {6: (5, 4), 11: (22, 11), 17: (9, 10), 22: (20, 4),
               28: (4, 12), 33: (24, 6), 39: (8, 6), 44: (19, 12)}
INKWELL_SPARKS = {8: (2, 4), 20: (4, 5), 30: (3, 4), 44: (2, 5)}
LID_SPARKS = {6: (3, 3), 11: (19, 9), 17: (17, 2), 22: (4, 9),
              28: (20, 5), 33: (10, 10), 39: (2, 6), 44: (16, 7)}
CUP_SPARKS = {6: (3, 4), 14: (8, 7), 22: (6, 4), 30: (4, 7), 38: (9, 5), 45: (5, 6)}


# 役割の描き手：刻み・分身か・眠気 → 絵
Make = Callable[[int, bool, Sleepiness], Image.Image]

# 役割の名前（書き出すファイル名に使う）と描き手．
# 「眠る」（rest）は眠気の段階を持たないので別に扱う．
ROLES: dict[str, Make] = {"think": think, "research": research, "write": write,
                          "run": run, "watch": watch, "call": call}
LEVELS = range(4)   # 本体の眠気の段階


# 書き出す絵の刻み0に充てる，描く刻み．絵からアニメーションを外して描くときは，この刻みの姿が映るので，
# どの役割でも，眠気のどの段階でも，まばたき・あくび・船をこぐ動きに当たらない刻みを充てる（「考える」の描く刻み0は，目を閉じている）．
START = 4


def frames(make: Make, leaf: bool, level: int = 0) -> list[Image.Image]:
    """一つの役割の48刻みの絵（64×64，RGBA）．描く刻み START から始めて1周する．"""
    return [make(t % N, leaf, Sleepiness(t % N, level))
            for t in range(START, START + N)]


# ── 書き出すもの ────────────────────────────────────

ICON = MAIN_BASE[16]    # アイコンにする絵：目を開いた本体のベースキャラ（刻み16）

COVER = [BOOK_PAL[k] for k in "CcSo"]             # 個体ごとに変える色：本の表紙
COVER_HUES = [0, 0.58, 0.33, 0.12, 0.75, 0.47]   # 表紙の色相の回し方（1周を1とする）


def turn(color: Color, hue: float) -> tuple[int, ...]:
    """色相だけを回す．"""
    h, light, sat = colorsys.rgb_to_hls(*(v / 255 for v in color[:3]))
    rgb = colorsys.hls_to_rgb((h + hue) % 1, light, sat)
    return tuple(round(v * 255) for v in rgb)


# 個体ごとに置き換える色の組．先頭の組が元の色で，残りは色相だけを回したもの．表紙の上の
# きらめきの色も，回した色と見分けのつかない色へ置き換える（ふだんの絵で見えないように）．
VARIANTS = [[*cover, *(twin(color, step) for step in (ARM, CORE) for color in cover)]
            for cover in ([turn(c, hue) for c in COVER] for hue in COVER_HUES)]

# 金の濃淡：縁取り（K），深い陰（D），陰（S），地（M），明るい面（L），最も明るい面（H）と，
# きらめきの芯（W）．毛の橙より黄に寄せる．
GOLD_PAL = {"K": (100, 64, 14, 255), "D": (158, 108, 20, 255),
            "S": (202, 150, 30, 255), "M": (236, 192, 48, 255),
            "L": (248, 218, 96, 255), "H": (255, 240, 164, 255),
            "W": (255, 253, 240, 255)}


def gilt(pal: Palette, tones: dict[str, str]) -> dict[Color, Color]:
    """小道具の色（pal のキー）を，金の濃淡（GOLD_PAL のキー）へ置き換える表にする．"""
    return {pal[key]: GOLD_PAL[tone] for key, tone in tones.items()}


# 金にする小道具の色 → 金の濃淡．役割ごとに持つ（その役割の絵だけが，その色を使う）．
# 金にしないもの：羽ペン，座卓，和紙と字，インク壺のコルク栓，緑茶，湯気．
GILT: dict[str, dict[Color, Color]] = {
    # 本：表紙は地，押し型は深い陰，背は陰，背の帯は最も明るく．ページ（小口とめくれる1枚）は金の薄板
    "research": gilt(BOOK_PAL, {"o": "K", "C": "M", "c": "D", "S": "S",
                                "G": "H", "p": "L", "q": "S"})
    | {PAPER: GOLD_PAL["L"], PAPER_D: GOLD_PAL["S"]},
    # インク壺：胴は地，首は明るい面，ガラスの光だった所は最も明るく
    "write": gilt(INKWELL_PAL, {"o": "K", "i": "M", "k": "L", "h": "H"}),
    # ノートパソコン：ふたは地，上と左の縁は最も明るく，右と下の縁とキーボード側は陰，蝶番は深い陰．
    # 肉球のシールは，深い陰の型押しになる
    "run": gilt(LID_PAL, {"o": "K", "L": "H", "m": "M", "d": "S",
                          "H": "D", "B": "S"})
    | {METAL_D: GOLD_PAL["D"]},
    # 湯呑み：釉薬は地・明るい面・陰，口縁は最も明るく，線の模様は深い陰，高台は陰
    "watch": gilt(CUP_PAL, {"o": "K", "r": "H", "g": "M", "h": "L",
                            "s": "S", "b": "D", "c": "S"}),
}

GILDED = {was for swaps in GILT.values() for was in swaps}   # 金にする色

# まれな色変わり：役割が替わるたびに1%の確率で，持っている小道具が金になる．きらめきの腕は
# 最も明るい面の色に，芯はさらに明るい色になる．
RARES = [{"chance": 0.01,
          "swaps": {was: now for swaps in GILT.values()
                    for was, now in swaps.items()}
          | {twin(was, ARM): GOLD_PAL["H"] for was in GILDED}
          | {twin(was, CORE): GOLD_PAL["W"] for was in GILDED}}]
SPARKS = {twin(was, step): was for was in GILDED for step in (ARM, CORE)}   # きらめきの色 → 元の色


def sprites() -> dict[str, list[Image.Image]]:
    """書き出す絵：絵の名前 → 48刻みの絵．本体は眠気の段階ごと，「眠る」は段階なし．"""
    out = {}
    for role, make in ROLES.items():
        for level in LEVELS:
            out["main-%s-%d" % (role, level)] = frames(make, False, level)
        out["sub-%s" % role] = frames(make, True)
    out["main-rest"] = frames(rest, False)
    out["sub-rest"] = frames(rest, True)

    # パネルは，色の置き換えを，当たった演者のどの絵にも当てる．表紙の色を本以外の絵が，金にする色を
    # その小道具を持たない役割の絵が，使っていないことを確かめる．
    # きらめきの色は元の色に読み替えて確かめる．
    for key, pictures in out.items():
        used = {SPARKS.get(color, color)
                for im in pictures for _, color in im.getcolors(1 << 12)}
        assert "research" in key or not used & set(COVER), key
        for role, swaps in GILT.items():
            assert role in key or not used & set(swaps), (key, role)
    # 金にしないもの（キツネ・座卓・羽ペン・和紙と字・コルク栓・緑茶・湯気）の色が，金にする色とも
    # きらめきの色とも重ならないことを確かめる（同じ絵の中の金にしないものまで，金にならないように）．
    plain = {EDGE, FUR, PAW, EYE, PINK, INK, STEAM, QUILL_V, QUILL_S, QUILL_E, NIB,
             INKWELL_PAL["c"], CUP_PAL["t"], CUP_PAL["T"],
             *WOOD_PAL.values(), *PAPER_PAL.values(), *EYE_COLORS}
    plain |= {color for base in (MAIN_BASE, SUB_BASE) for im in base
              for _, color in im.getcolors(1 << 12)}
    assert not plain & (GILDED | set(SPARKS)), plain & (GILDED | set(SPARKS))
    # きらめきの色が，金にする色とも，互いとも重ならないことを確かめる．
    assert not GILDED & set(SPARKS) and len(SPARKS) == 2 * len(GILDED)
    # きらめきの色は青をずらして作るので，どの色の値も255を超えないことを確かめる．
    assert all(v <= 255 for color in [*SPARKS, *(c for group in VARIANTS for c in group)]
               for v in color)
    return out
