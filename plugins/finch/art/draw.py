"""キンカチョウを描く．

1羽の形を，模様の有無と色の組（個体）と姿勢（Pose）から描く．時間の刻みは100ms，
1周48刻み（4.8秒）．
"""
import math
from dataclasses import dataclass, replace

from PIL import Image

Color = tuple[int, int, int, int]
N = 48


def rgb(r: int, g: int, b: int) -> Color:
    return (r, g, b, 255)


def shade(c: Color, k: float) -> Color:
    return (*(min(255, round(v * k)) for v in c[:3]), 255)


# ── 個体 ────────────────────────────────────────────

@dataclass(frozen=True)
class Bird:
    """個体：色の組と，模様の有無．"""

    pal: dict[str, Color]
    cheek: bool = True      # 頬の斑
    zebra: bool = True      # 喉から胸の縞と，黒い胸帯
    flank: bool = True      # 脇の栗色と白い点
    patch: bool = True      # 涙の線とくちばしの間の白い斑
    tear: bool = True       # 涙の線と，くちばしの付け根の線
    tuck: bool = False      # 眠るとき首を後ろへ回す（偽なら頭を少し前に倒す）
    bib: bool = True        # 縞の無い個体で，頭の色が胸まで及ぶ（偽なら喉から腹まで白い）


COMMON = {
    "black": rgb(36, 34, 40),
    "eye": rgb(28, 22, 26),
    "glint": rgb(255, 255, 255),
    "leg": rgb(238, 140, 92),
    "leg_d": rgb(204, 106, 66),
    "tail_w": rgb(244, 242, 236),
    "dot": rgb(250, 248, 240),
}
GREY = {
    **COMMON,
    "head": rgb(140, 142, 150), "head_l": rgb(160, 162, 170),
    "head_d": rgb(118, 120, 130),
    "wing": rgb(122, 116, 114), "wing_l": rgb(140, 134, 132),
    "wing_d": rgb(96, 90, 92),
    "belly": rgb(250, 247, 240), "belly_d": rgb(226, 220, 210),
    "bar_l": rgb(200, 202, 208), "bar_d": rgb(96, 96, 108),
    "white": rgb(246, 244, 240),
    "beak": rgb(230, 70, 48), "beak_l": rgb(250, 122, 92),
    "beak_d": rgb(176, 40, 34),
}
JELLY = Bird(tuck=True, pal={
    **GREY,
    "cheek": rgb(40, 38, 44), "cheek_l": rgb(50, 48, 56),
    "flank": rgb(96, 62, 48), "flank_d": rgb(70, 44, 38),
})
SHELLY = Bird(tuck=True, pal={
    **GREY,
    "head": rgb(146, 144, 146), "head_l": rgb(166, 164, 164),
    "head_d": rgb(122, 120, 124),
    "wing": rgb(134, 122, 110), "wing_l": rgb(152, 140, 126),
    "wing_d": rgb(106, 96, 88),
    "cheek": rgb(232, 178, 120), "cheek_l": rgb(242, 200, 150),
    "flank": rgb(212, 140, 84), "flank_d": rgb(178, 106, 62),
})
CHERRY = Bird({
    **COMMON,
    "head": rgb(96, 90, 92), "head_l": rgb(114, 108, 108),
    "head_d": rgb(76, 70, 74),
    "wing": rgb(82, 76, 78), "wing_l": rgb(98, 92, 92),
    "wing_d": rgb(62, 56, 60),
    "belly": rgb(216, 200, 178), "belly_d": rgb(186, 170, 150),
    "white": rgb(172, 164, 160),
    "beak": rgb(244, 150, 70), "beak_l": rgb(255, 190, 120),
    "beak_d": rgb(204, 104, 44),
}, cheek=False, zebra=False, flank=False)
SNOW = Bird({       # 白：三羽のどれでもない個体
    **COMMON,
    "head": rgb(246, 244, 238), "head_l": rgb(255, 255, 252),
    "head_d": rgb(222, 218, 212),
    "wing": rgb(234, 230, 224), "wing_l": rgb(246, 244, 238),
    "wing_d": rgb(206, 202, 196),
    "belly": rgb(250, 248, 244), "belly_d": rgb(224, 220, 214),
    "white": rgb(250, 248, 244),
    "beak": rgb(236, 92, 60), "beak_l": rgb(252, 142, 106),
    "beak_d": rgb(186, 56, 40),
    "black": rgb(214, 210, 204), "tail_w": rgb(250, 248, 244),
}, cheek=False, zebra=False, flank=False, patch=False, tear=False)
# 本体になれる三羽．先頭の個体が，アイコンと README のプレビューになる
LEADS = {"jelly": JELLY, "shelly": SHELLY, "cherry": CHERRY}

# 四体目以降の個体（キンカチョウの色変わり）．この順に割り当て，使い切ったら繰り返す．
# 三羽とも互いとも，体の色・頬・胸の3つで見分けがつくように選ぶ
FAWN = Bird({       # フォーン：灰色が茶に変わり，頬は脇より明るい橙
    **GREY,
    "head": rgb(176, 138, 100), "head_l": rgb(196, 160, 122),
    "head_d": rgb(148, 112, 78),
    "wing": rgb(158, 118, 80), "wing_l": rgb(178, 138, 98),
    "wing_d": rgb(126, 90, 58),
    "belly": rgb(248, 238, 220), "belly_d": rgb(226, 210, 186),
    "bar_l": rgb(214, 196, 174), "bar_d": rgb(128, 96, 72),
    "black": rgb(84, 58, 44),
    "cheek": rgb(222, 140, 76), "cheek_l": rgb(236, 162, 98),
    "flank": rgb(170, 84, 48), "flank_d": rgb(136, 62, 36),
})
PENGUIN = Bird({    # ペンギン（メス型）：濃い灰色の背に，頬から腹まで白く，涙の線も縞も胸帯も脇の栗色も無い
    **GREY,
    "head": rgb(104, 110, 124), "head_l": rgb(124, 130, 144),
    "head_d": rgb(84, 90, 104),
    "wing": rgb(94, 98, 110), "wing_l": rgb(112, 116, 128),
    "wing_d": rgb(72, 76, 88),
    "cheek": rgb(250, 248, 242), "cheek_l": rgb(255, 255, 252),
}, zebra=False, flank=False, patch=False, tear=False, bib=False)
EXTRAS = {"snow": SNOW, "fawn": FAWN, "penguin": PENGUIN}
FLOCK = {**LEADS, **EXTRAS}                         # 全ての個体


# ── 姿勢 ────────────────────────────────────────────

@dataclass(frozen=True)
class Pose:
    """刻みごとの姿勢．"""

    hx: int = 0        # 頭の左右
    hy: int = 0        # 頭の上下（下が正）
    gape: float = 0    # くちばしの開き（0 閉じる〜1 最大）
    eye: int = 0       # 目：0 開く，1 細める，2 閉じる
    tail: int = 0      # 尾の先の上下（上が負）
    puff: int = 0      # 体のふくらみ（息）
    pitch: int = 0     # くちばしの先の上下（上が負）
    fluff: float = 0   # 眠気：0 起きている，1〜3 眠気の段階，4 眠る（間は連続に変わる）
    shake: int = 0     # 身震い：羽毛が逆立って震える刻み（0 震えない）
    roll: float = 0    # 首をかしげる角度（度．くちばしの先と目が上へ回るのが正）
    turn: bool = False # 頭を後ろへ回す（もう片方の目で見る・背を毛繕いする）
    lean: float = 0    # 体を前へ傾ける角度（度．足の付け根を軸に，頭が下がる）
    lift: int = 0      # 跳ねて浮く高さ（ドット）
    deep: bool = False # 深い眠り：どの個体も首を後ろへ回し，tuck の個体は嘴を背の羽に埋める
    scratch: int = 0   # 頭をかく前の足：0 床に立つ，1 上げる途中，2・3 指が頭に届き小刻みに動く
    gulp: bool = False # 水を吸う喉：喉がふくらみ，縞が半分ずれる
    flap: int = 0      # はためく翼：0 たたむ，1 背の上へ上げる，2 開いて下へ打ち下ろす
    air: bool = False  # 宙に浮く：すねが後ろへ流れ，指が床を離れて垂れる


def ell(x: float, y: float, cx: float, cy: float,
        rx: float, ry: float) -> float:
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2


def noise(x: int, y: int) -> float:
    """ドットごとに決まる 0〜1 の乱れ（羽毛の不ぞろい）．"""
    n = (x * 73856093) ^ (y * 19349663) ^ ((x + y) * 83492791)
    return (n % 1009) / 1009


Poly = list[tuple[float, float]]

# くちばしの形．付け根を原点に，(先への距離, 上への高さ) で持つ
# 上下とも先は1点に尖り，上の先がわずかに長い．下は付け根から先へ細る
UPPER: Poly = [(0, 0), (6.8, 0), (3.6, 3.3), (1.4, 4.4), (0, 4.7)]
LOWER: Poly = [(0, 0), (6.6, -0.3), (3.4, -1.9), (0, -2.8)]
# 最大に開いたとき，上くちばしが上がる角度と，下くちばしが下がる角度
GAPE = (14, 30)

# 羽毛の面（筋を散らす）と，硬い部位（縁取りを濃くしない）
FEATHER = {"head", "head_l", "head_d", "wing", "wing_l", "wing_d",
           "belly", "belly_d", "cheek", "cheek_l", "flank", "flank_d"}
HARD = {"beak", "beak_l", "beak_d", "leg", "leg_d"}

# 眠気の段階（0 起きている，1〜3 眠気，4 眠る）ごとの形
# 体は横長のまま，羽毛でふくらんで底が下がり，見える足が短くなる．3 で足は隠れ床につく
SINK = (0, 0, 1, 2, 4)                  # 首が肩に沈む（頭が下がる）
HEAD = (1, 1, 1.02, 1.04, 1.04)         # 頭の羽毛のふくらみ
TOP = (31.5, 31.2, 30.6, 30, 30)        # 体の上
BOTTOM = (56.5, 57, 57.8, 59.9, 59.9)   # 体の底
BRX = (19, 19.3, 19.6, 19.8, 19.8)         # 体の横の半径
TUCK = (0, 0, 0.6, 1, 1)                # 脇の羽が翼の下の縁を覆う
FLAT = (2, 2, 2.1, 2.3, 2.3)            # 体の下半分の平らさ（2 で楕円）
DROP = 2                                # 翼の下の縁を下げる量
# 嘴を埋める頭：中心の右・下へのずれ，覆う羽のふくらみの中心（頭の中心から）と半径
BURY = (8, 5, 11, 2, 8.5, 6.5)


def at(table: tuple[float, ...], f: float) -> float:
    """段階の表を，f の位置で直線に補う．"""
    i = min(int(f), len(table) - 2)
    return table[i] + (table[i + 1] - table[i]) * (f - i)


def turned(poly: Poly, hinge: tuple[float, float], deg: float) -> Poly:
    """くちばしの形を，付け根を軸に deg 度だけ上へ回して，絵の座標にする（左向き）．"""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(hinge[0] - a * c + h * s, hinge[1] - a * s - h * c)
            for a, h in poly]


def fill(g: dict[tuple[int, int], str], poly: Poly,
         key: str) -> set[tuple[int, int]]:
    """凸な多角形を塗り，塗ったドットを返す．ドットを4×4に分けて，半分以上が内にあれば塗る
    （細い先が太らず，尖ったまま残る）．"""
    edges = list(zip(poly, poly[1:] + poly[:1]))

    def inside(x: float, y: float) -> bool:
        turns = [(bx - ax) * (y - ay) - (by - ay) * (x - ax)
                 for (ax, ay), (bx, by) in edges]
        return all(t >= 0 for t in turns) or all(t <= 0 for t in turns)

    done = set()
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    sub = [(i - 1.5) / 4 for i in range(4)]
    for x in range(math.floor(min(xs)), math.ceil(max(xs)) + 1):
        for y in range(math.floor(min(ys)), math.ceil(max(ys)) + 1):
            if sum(inside(x + u, y + v) for u in sub for v in sub) >= 8:
                g[x, y] = key
                done.add((x, y))
    return done


def rot(a: float, b: float, deg: float) -> tuple[float, float]:
    """(a, b) を deg 度だけ回す．左を向いた絵で，正なら左の先が上がる（y は下が正）．"""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return a * c - b * s, b * c + a * s


HIP = (37, 55)      # 体を前へ傾けるときの軸（足の付け根）
THIGH = (33, 55)    # 頭をかく足が，腹の羽毛から出る位置
DROOP = (0, 2, 4, 4)        # 頭をかくとき翼を下げる量（Pose.scratch ごと）
# はためく翼の形（Pose.flap ごと）：付け根の前・後ろ，先の後ろ・前
FLAP: tuple[Poly, ...] = ([(32, 39), (47, 39), (58, 30), (52, 26)],
                          [(32, 41), (44, 39), (57, 50), (49, 57)])
CLAW = ((4, -3), (5, -4))   # 頭をかく指の先（頭の中の位置．目の後ろ，頬の斑の上）．2つを行き来する


def draw(bird: Bird, p: Pose) -> Image.Image:
    return sketch(bird, p)[0]


def sketch(bird: Bird, p: Pose) -> tuple[Image.Image, tuple[int, int]]:
    """1羽を64×64ドットに描き，くちばしの先の位置と共に返す．左を向いた斜め前からの姿．

    体は横に長く，頭は体の半分ほどの幅で，背は頭より低い．頭と体は首のくびれなく
    つながる．翼は背と同じ色の面で，下の縁と先の風切だけを濃く描く．
    眠気（fluff）が増すと，羽毛がふくらんでボワボワし，体は横長のまま下へ伸びて，見える
    足が短くなる．首は肩に沈み，翼の先は脇の羽にしまわれ，3 で足は隠れて腹が床につく
    （鏡餅）．眠ると，tuck の個体は首を後ろへ回してくちばしを背にのせ（頭の模様は左右が
    返る），ほかは首を縮めて頭を少し前に倒す．
    """
    g: dict[tuple[int, int], str] = {}
    puff, f = p.puff, p.fluff
    sleep = f > 3.5 and (bird.tuck or p.deep)      # 首を後ろへ回して眠る
    bury = sleep and bird.tuck and p.deep          # 嘴を背の羽に深く埋め，顔の大半を隠す
    back = sleep or p.turn                         # 頭が後ろを向く
    face = -1 if back else 1                       # 顔の向き（1 左，-1 右）
    cx = 22 + p.hx + (BURY[0] if bury else 6 if sleep else 2 if back else 0)    # 頭の中心
    cy = 32 + p.hy - puff + (BURY[1] if bury else 4 if sleep else round(at(SINK, f)))

    rise = 0                                       # 傾けた体を持ち上げる量（place が使う）

    def place(a: float, b: float) -> tuple[float, float]:
        """頭の中の位置（左を向き，かしげない頭の中心から）を，絵の位置にする．"""
        a, b = rot(a, b, p.roll)
        x, y = cx + face * a, cy + b
        if p.lean:
            u, v = rot(x - HIP[0], y - HIP[1], -p.lean)
            x, y = HIP[0] + u, HIP[1] + v - rise
        return x, y

    hs = at(HEAD, f)                                           # 頭の大きさ
    top, bottom = at(TOP, f) - puff, at(BOTTOM, f)             # 体の上と底（息は上だけ）
    bcx, bcy = 37, (top + bottom) / 2                          # 体の中心
    brx, bry = at(BRX, f) + puff / 2, (bottom - top) / 2
    tx, ty = 22 + min(p.hx, 0) - 5, 32 + p.hy - puff + 5
    # 喉：縞が輪になって広がる中心（首を回しても，頭を後ろへ引いても，胸は動かない）
    loose = min(1.0, f / 2)                        # 房の大きさ

    def mass(x: int, y: int) -> bool:
        """頭と体をなめらかにつないだ塊の内か．眠いと縁が房で出入りする．"""
        a = (math.sqrt(ell(x, y, cx, cy, 10 * hs, 9.3 * hs)) - 1) * 9.6 * hs
        m = at(FLAT, f) if y > bcy else 2          # 眠いと底が平らになる
        b = ((abs(x - bcx) / brx) ** m + (abs(y - bcy) / bry) ** m) ** (1 / m) - 1
        b *= 15
        s = -3 * math.log(math.exp(-a / 3) + math.exp(-b / 3))
        tuft = 0.0
        if f and b < a and y < 56:                 # 房：腹・尻・背は大きく，胸の前は小さく
            ang = math.atan2(y - bcy, x - bcx)
            k = int(noise(int(ang * 7), 3 + 5 * p.shake) * 4)
            wide = ang > 0.15 or ang < -0.9
            tuft = ((1.3, 0.0, -0.5, 0.6) if wide else (0.6, 0.0, 0.0, 0.0))[k] * loose
            tuft *= 1.6 if p.shake else 1          # 身震いでは房が大きく逆立つ
        if f > 2.5 and a < b and y < cy - 8 and x in (cx - 1, cx + 2):
            tuft = 1.5                             # 頭のてっぺんの羽が少し立つ
        if p.gulp and math.hypot(x - tx, y - ty) < 6:
            tuft = max(tuft, 1.0)                  # 水を吸う喉がふくらむ
        return s <= tuft

    def wing_edge(x: int) -> float:
        """翼の下の縁の高さ：肩から尾の付け根へ，ゆるく下へふくらんで伸びる．"""
        return bcy - 2 + DROP - at(TUCK, f) + (x - 27) * 0.1 + 1.6 * math.sin(
            math.pi * min(1.0, max(0.0, (x - 27) / 29)))

    # 塊：体の色
    tone: dict[tuple[int, int], float] = {}        # 翼の濃淡
    droop = DROOP[p.scratch]                       # 頭をかく足を回すために，翼を下げる
    for x in range(6, 62):
        for y in range(8, 60):
            side = wing_edge(x)                             # 脇の面は動かない
            edge = side + droop * min(1.0, max(0.0, (x - 29) / 8))
            tip = ((f < 1.5 or droop) and 52 <= x <= 57    # 翼の先（眠いと脇にしまう）
                   and edge - 4 + (x - 52) * 0.8 <= y <= edge)
            if not (mass(x, y) or tip):
                continue
            n = noise(x - round(bcx), y - int(bcy))
            r = math.hypot(x - tx, (y - ty) * 1.08) + p.gulp * 0.5    # 喉からの距離
            front = math.atan2(y - ty, x - tx) > 0.55       # 喉より下（胸と腹の側）
            low = ell(x, y, bcx, bcy, brx, bry) > 0.70 + n * 0.2 and y > 50
            key = "belly_d" if low else "belly"
            if bird.zebra and front:
                if r <= 11.5:
                    key = "bar_d" if int(r + 0.5) % 2 else "bar_l"
                elif r <= 14.3 + n * 1.2:
                    key = "black"
            elif bird.bib and front and r <= 13.5 + n * 1.5:    # 縞の無い個体は胸まで頭の色
                key = "head_d" if r > 11.5 + n * 1.5 else "head"
            deep = 6.8 * max(0.0, 1 - ((x - 41) / 10.5) ** 2) ** 0.5   # 脇の面の深さ
            if bird.flank and deep and side - 1 < y <= side + deep + (n - 0.5) * 0.4:
                key = "flank_d" if y > side + deep - 1.3 else "flank"
                if (x + 2 * y) % 5 == 0 and (x + y) % 2 == 0:
                    key = "dot"
            if tip or y <= edge + (n - 0.5) * 0.8 and (x >= 27 or not front):
                key = "wing"                                # 背と翼は一つの面
                # 風切：翼の下半分を，先へすぼまる細長い羽が重なって走る．
                # 羽の境は淡い筋，先の束（初列）は一段濃く，その縁だけ明るい
                d = (edge - y) / (1 - max(0, x - 46) * 0.04)    # 下の縁からの高さ
                band = int(d) // 2                              # 下から何枚目の羽か
                seam = int(d) % 2 == 0 and 1 <= band <= 4 and x >= 44 - band * 3
                if d < 1 and x >= 31 + n * 4:
                    tone[x, y] = 0.76                           # 翼の下の縁の影
                elif x >= 47 and d < 6:
                    tone[x, y] = 1.06 if seam else 0.74
                elif seam:
                    tone[x, y] = 0.8
                elif int(d) == 9 and 33 <= x <= 43 and (x + 1) % 3:
                    tone[x, y] = 0.86                           # 雨覆の下の縁
            g[x, y] = key

    if p.flap:                                     # はためく翼：付け根から先へ羽の筋が走り，先は濃い
        (ax, ay), (bx, by), (qx, qy), (px, py) = FLAP[p.flap - 1]
        ox, oy = (ax + bx) / 2, (ay + by) / 2
        ux, uy = (px + qx) / 2 - ox, (py + qy) / 2 - oy
        span = math.hypot(ux, uy)
        for x, y in fill(g, FLAP[p.flap - 1], "wing"):
            along = ((x - ox) * ux + (y - oy) * uy) / span ** 2
            seam = int(((x - ox) * uy - (y - oy) * ux) / span + 20) % 2 == 0
            tone.pop((x, y), None)
            if along > 0.55:
                tone[x, y] = 1.06 if seam else 0.74
            elif seam:
                tone[x, y] = 0.8

    side = ("flank", "flank_d", "dot")             # 脇の下の縁から1点だけ垂れるドットは腹に戻す
    for (x, y), key in list(g.items()):
        if key in side and all(g.get(q) not in side
                               for q in ((x - 1, y), (x + 1, y), (x, y + 1))):
            g[x, y] = "belly"

    # 頭
    for x in range(cx - 12, cx + 12):
        for y in range(cy - 11, cy + 11):
            a, b = rot((x - cx) * face, y - cy, -p.roll)   # 頭の中の位置（顔の側が負）
            d = ell(a, b, 0, 0, 10 * hs, 9.5 * hs)
            dx, dy = round(a), round(b)
            n = noise(dx, dy)
            nape = dx > 0 and dy > 0                        # 後ろ頭は背へ溶け込む
            if (x, y) not in g or d > (1 + (n - 0.5) * 0.3 if nape else 1.4):
                continue
            if dx < -8 and dy >= 4 and not back:            # 付け根の線より前のあごは描かない
                del g[x, y]
                continue
            key = "head"
            if ell(a, b, -2, -4, 5.5, 3.5) <= 1 - n * 0.3:
                key = "head_l"
            elif d > 0.66 + n * 0.2 and dx + dy > 4:
                key = "head_d"
            r = math.hypot(x - tx, (y - ty) * 1.08) + p.gulp * 0.5
            if (bird.zebra and dy >= 5 and dx <= 7 and d > 0.3 and not sleep
                    and p.roll > -30):              # あごの下から縞（うつむいた頭では隠れる）
                key = "bar_d" if int(r + 0.5) % 2 else "bar_l"
            if bird.cheek and dx >= -3 and ell(
                    a, b, 2, 3, 5.4, 4.9) <= 1 + (n - 0.5) * 0.3:
                key = "cheek_l" if n > 0.8 else "cheek"
            if bird.patch and -7 <= dx <= -5 and 0 <= dy <= 7:
                key = "white"                               # 涙の線とくちばしの間の斑
            if bird.tear and dx == -4 and 0 <= dy <= 7:
                key = "black"                               # 涙の線
            if bird.tear and dx == -8 and -3 <= dy <= 6:
                key = "black"                               # くちばしの付け根の線
            g[x, y] = key

    # 羽毛の筋：広い面に，1段だけ暗い点を散らす（頭の点は頭と共に動く）
    marks: dict[tuple[int, int], float] = {}
    for (x, y), key in g.items():
        if key in FEATHER:
            n = noise(x - cx + 7, y - cy + 3) if y < cy + 9 else noise(x, y)
            if n < 0.06:
                marks[x, y] = 0.94
            lx, ly = x - 37, y - int(bcy)                   # うろこ：重なる羽の下の縁
            row = ly // 3
            col = (lx + row % 2 * 2) % 4
            body = key in ("belly", "belly_d", "wing") or (
                key in ("head", "head_d") and y >= cy + 9)
            if f >= 1.5 and body and noise(lx - col, row * 7) < 0.6 and (
                    (ly % 3 == 2 and col in (1, 2))
                    or (ly % 3 == 1 and col in (0, 3))):
                marks[x, y] = 0.87

    shades = marks | tone
    if p.lean:                             # 前へ傾ける：足の付け根を軸に，塊を回す．
        g, shades = leaned(g, p.lean), leaned(shades, p.lean)
        rise = max(0, max(y for _, y in g) - 59)   # 腹は床へ沈めない（縁取りが床の上の段）
        g = {(x, y - rise): k for (x, y), k in g.items()}
        shades = {(x, y - rise): k for (x, y), k in shades.items()}

    # 尾：後ろへ，やや下がって伸びる．黒と白の横縞．付け根は細って腹の後ろに重なり，翼の先の
    # 下から出る（体の内から生える）．体を傾けても縞が崩れないよう，回さずに向きを変えて描く
    c, s = math.cos(math.radians(p.lean)), math.sin(math.radians(p.lean))
    cu, su = 0.9 * c + 0.43 * s, 0.43 * c - 0.9 * s     # 尾の向き
    u0, v0 = rot(53 - HIP[0], 47 - HIP[1], -p.lean)
    rx, ry = HIP[0] + u0, HIP[1] + v0 - rise              # 尾の付け根
    for x in range(round(rx) - 7, round(rx) + 15):
        for y in range(round(ry) - 12, round(ry) + 15):
            lift = p.tail * (x - rx) / 9
            u = (x - rx) * cu + (y - ry - lift) * su
            v = -(x - rx) * su + (y - ry - lift) * cu
            wide = 2.9 - max(0.0, u - 11) * 0.7 - max(0.0, -9 - u) * 0.8
            if -12 <= u <= 13 and abs(v) <= wide and g.get((x, y)) in (None, "belly", "belly_d"):
                white = 0 <= u and int(u) % 4 == 0 and abs(v) < 2.4
                g[x, y] = "tail_w" if white else "black"

    # 足：細く短い．付け根は腹の羽毛が隠す．3 からは羽毛に隠れる
    for lx in (32, 40) if f <= 2.5 else ():
        if p.scratch and lx == 32:
            continue                               # 前の足は頭をかきに上げている
        if p.air:                                  # 宙：すねは後ろへ流れ，指は床を離れて垂れる
            for i in range(5):
                g.setdefault((lx + (i + 1) // 2, 54 + i), "leg")
            g.setdefault((lx + 1, 59), "leg")
            g.setdefault((lx, 60), "leg_d")
            g.setdefault((lx + 3, 59), "leg_d")
            continue
        for y in range(54, 60):
            g.setdefault((lx, y), "leg")
        for x in range(lx - 3, lx + 3):            # 前の3本と後ろの1本．爪の先は濃く
            g.setdefault((x, 60), "leg_d" if x in (lx - 3, lx + 2) else "leg")

    # 頭をかく足：翼を下げ，腹の羽毛から出た足を翼の手前へ回して，指を頭に当てる．
    # 上げる途中の足は，腹の羽毛と下げた翼に隠れる
    if p.scratch > 1:
        u, v = rot(THIGH[0] - HIP[0], THIGH[1] - HIP[1], -p.lean)
        root = (round(HIP[0] + u), round(HIP[1] + v - rise))
        toe = tuple(round(v) for v in place(*CLAW[p.scratch - 2]))
        n = max(abs(toe[0] - root[0]), abs(toe[1] - root[1]))
        for i in range(n + 1):                     # すねは2ドットの太さ：手前を明るく，奥を暗く
            x = round(root[0] + (toe[0] - root[0]) * i / n)
            y = round(root[1] + (toe[1] - root[1]) * i / n)
            g[x, y], g[x + 1, y] = "leg", "leg_d"
        for dx, dy in ((-1, 1), (-2, 0), (-1, -1), (0, -2)):   # 指：3本を開いて頭に当てる
            g[toe[0] + dx, toe[1] + dy] = "leg" if (dx, dy) == (-1, -1) else "leg_d"

    # 目
    ex, ey = (round(v) - 1 for v in place(-4, -3))
    if p.eye == 0:
        for x in range(ex, ex + 3):
            for y in range(ey, ey + 3):
                g[x, y] = "eye"
        g[ex + 1, ey] = "glint"
    elif p.eye == 1:                                        # 細める
        for x in range(ex, ex + 3):
            g[x, ey + 1] = g[x, ey + 2] = "eye"
    elif p.eye == 2:                                        # 閉じる（弧）
        g[ex - 1, ey + 2] = g[ex, ey + 1] = g[ex + 1, ey + 1] = "eye"
        g[ex + 2, ey + 1] = g[ex + 3, ey + 2] = "eye"
    else:                                                   # 眠る：淡いまぶたに細い線
        for x in range(ex, ex + 3):
            g[x, ey + 1] = "lid"
            g[x, ey + 2] = "lid_d"
        g[ex + 1, ey] = "lid"

    # くちばし：太く短い円錐．開いた上下の間には何も描かない（縁取りも置かない）
    # 首を回して眠るときは，右を向いて背にのせ，下の半分は背の羽に埋める
    hinge = (-8, 2.5)                      # 頭の中の位置で形を作り，place で絵へ移す
    up, down = GAPE[0] * p.gape, GAPE[1] * p.gape
    tilt = -7 * p.pitch if not sleep else -24              # 先が上を向く角度
    upper = [place(*q) for q in turned(UPPER, hinge, tilt + up)]
    lower = [place(*q) for q in turned(LOWER, hinge, tilt - down)]
    # 開いた上下の間は透明（後ろを向いた頭や，うつむいて胸に当てた嘴なら，間から体が見える）
    over = back or p.roll <= -30
    gap = fill({}, [upper[0], upper[1], lower[1]], "") if p.gape and not over else set()
    for q in gap:                          # 開いた上下の間に覗く頭も描かない
        g.pop(q, None)
    whole = set()
    if not p.gape and not sleep:           # 閉じた上下の合わせ目に隙間を残さない
        whole = fill(g, upper[:1] + lower[:0:-1] + upper[1:], "beak")
    top = fill(g, upper, "beak")
    tip = (max if back else min)(top | whole)   # 上の縁を明るく．先の1点は地の色のまま
    for x, y in top:
        if (x, y - 1) not in top and (x, y) != tip:
            g[x, y] = "beak_l"
    cells = set() if sleep else fill(g, lower, "beak") | (whole - top)
    for x, y in cells - {tip}:             # 下の縁を暗く（合わせ目の埋めも含める）
        if (x, y + 1) not in cells | top:
            g[x, y] = "beak_d"

    x, y = min(top | cells | whole, key=lambda q: math.dist(q, upper[1]))  # 描いた先
    if bury:                               # 背の羽が，顔の前の側と嘴を覆う．縁は不ぞろいに
        for (qx, qy) in list(g):
            n = noise(qx, qy)
            d = 1 - math.sqrt(ell(qx, qy, cx + BURY[2], cy + BURY[3], BURY[4], BURY[5]))
            d = d * BURY[4] + (n - 0.5) * 1.2                   # 覆いの縁からの深さ
            if d >= 0 and g[qx, qy] != "wing":                  # 背の面はそのまま続く
                g[qx, qy] = "wing"
                shades.pop((qx, qy), None)
                if d < 1 and qx < cx + BURY[2]:
                    shades[qx, qy] = 1.12                       # 覆う羽の縁は明るい
                elif n < 0.3:
                    shades[qx, qy] = 0.87
    end = (x - 3, y - p.lift)
    return paint(bird, g, shades, gap, -3, -p.lift), end


def leaned(m: dict[tuple[int, int], object], deg: float) -> dict:
    """地図を，足の付け根を軸に deg 度だけ前へ傾ける（頭が下がる）．"""
    out = {}
    for x in range(-8, 80):
        for y in range(0, 64):
            u, v = rot(x - HIP[0], y - HIP[1], deg)
            q = (round(HIP[0] + u), round(HIP[1] + v))
            if q in m:
                out[x, y] = m[q]
    return out


def paint(bird: Bird, g: dict[tuple[int, int], str], shades: dict[tuple[int, int], float],
          gap: set[tuple[int, int]], dx: int, dy: int = 0) -> Image.Image:
    """部位の地図に色を付け，縁取って，dx・dy だけずらした絵にする．gap は開いたくちばしの
    間で，縁取りも穴埋めもしない．"""
    # 輪郭：外側の1ドットを，隣の色を暗くした色で縁取る（羽毛の縁を硬くしない）
    pal = {**bird.pal, "lid": shade(bird.pal["head_l"], 1.2),
           "lid_d": shade(bird.pal["head_d"], 0.7)}
    colors = {q: pal[key] for q, key in g.items()}
    for q, k in shades.items():
        if g.get(q) in FEATHER:                             # 陰の位置に体が無ければ付けない
            colors[q] = shade(colors[q], k)
    out = dict(colors)
    for (x, y), c in colors.items():
        if g[x, y] in ("leg", "leg_d"):
            continue                                        # 足は細いまま，縁取らない
        rim = shade(c, 0.62 if g[x, y] in HARD else 0.5)
        for q in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if q not in colors and q not in gap and (
                    q not in out or sum(rim) < sum(out[q])):
                out[q] = rim

    for q in [q for q in out if q not in colors]:          # 1点だけ飛び出す縁取りは置かない
        x, y = q                                            # （下の足の指は，支えに数えない）
        toe = g.get((x, y + 1)) in ("leg", "leg_d")
        if sum(n in out for n in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))) - toe <= 1:
            del out[q]

    spurs = True                                   # 1点だけ飛び出すドットは置かない（足は除く）
    while spurs:
        spurs = False
        for x, y in [q for q in out if g.get(q) not in ("leg", "leg_d")]:
            if sum(n in out for n in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))) <= 1:
                del out[x, y]
                spurs = True

    holes = True                                   # 輪郭の内の穴は縁で埋める（足に触れる穴は除く）
    while holes:
        holes = False
        for x, y in [(x, y) for x in range(-8, 80) for y in range(64)]:
            around = ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            near = [out[n] for n in around if n in out]
            if (x, y) not in out and (x, y) not in gap and len(near) >= 3 and all(
                    g.get(n) not in ("leg", "leg_d") for n in around):
                out[x, y] = min(near, key=sum)
                holes = True

    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    px = im.load()
    for (x, y), c in out.items():
        if 0 <= x + dx < 64 and 0 <= y + dy < 64:
            px[x + dx, y + dy] = c
    return im


def front(bird: Bird, p: Pose) -> Image.Image:
    """1羽を正面から描く．横からの姿と同じ背丈で，肩と胸が広く，腹は下へすぼまる．

    頭は球として，顔の模様を角度で置く：くちばしを中心に，白い斑・涙の線・目・頬の斑が
    左右に並ぶ．
    喉の縞は弧になって胸帯へ続き，白い腹の両脇に栗色の脇がのぞく．足は左右に開いて立つ．
    眠気（fluff）は横からの姿と同じ表で，首が沈み，腹が下へ広がって足が短くなり，縁が房で
    出入りする．3 で足は隠れて腹が床につく．
    """
    g: dict[tuple[int, int], str] = {}
    f = p.fluff
    hs = at(HEAD, f)
    R, RY = 8.3 * hs, 8.8 * hs                      # 頭の横と縦の半径
    cx, cy = 32 + p.hx, 32 + p.hy - p.puff + round(at(SINK, f))   # 頭の中心
    tx, ty = cx, 32 + p.hy - p.puff + 1             # 喉：縞の輪の中心（頭が沈んでも動かない）
    w = p.puff / 2
    low = at(BOTTOM, f) - BOTTOM[0]                 # 腹の底が下がる量
    wide = (at(BRX, f) - BRX[0]) * 2                # 羽毛で横へふくらむ量
    loose = min(1.0, f / 2)                         # 房の大きさ
    plain = not bird.zebra and not bird.bib         # 喉から腹まで白い個体

    def mass(x: int, y: int) -> bool:
        """頭・胸・腹の3つの楕円をなめらかにつないだ塊の内か．眠いと縁が房で出入りする．"""
        a = (math.sqrt(ell(x, y, cx, cy, R, RY)) - 1) * R
        parts = [a,
                 (math.sqrt(ell(x, y, 32, 43 - p.puff + low * 0.3,
                                14 + w + wide, 9.5 + w + low * 0.3)) - 1) * 11,
                 (math.sqrt(ell(x, y, 32, 49 + low * 0.5,
                                10.5 + wide + low, 8 + low * 0.5)) - 1) * 9]
        s = -2.5 * math.log(sum(math.exp(-v / 2.5) for v in parts))
        tuft = 0.0
        if f and a > 1 and y < 57:                  # 房：脇と腹は大きく，胸の上は小さく
            ang = math.atan2(y - 45, x - 32)
            k = int(noise(int(ang * 7), 3 + 5 * p.shake) * 4)
            tuft = ((1.3, 0.0, -0.5, 0.6) if y > 44 else (0.6, 0.0, 0.0, 0.0))[k] * loose
            tuft *= 1.6 if p.shake else 1
        if f > 2.5 and a < 1 and y < cy - 7 and x in (cx - 1, cx + 1):
            tuft = 1.5                              # 頭のてっぺんの羽が少し立つ
        return s <= tuft

    def angle(x: int) -> float:
        """頭の上の x が，顔の中心から何度の位置か（見る人の右が正）．"""
        return math.degrees(math.asin(max(-1.0, min(1.0, (x - cx) / R))))

    # 足：左右に開いて立つ．前の指はこちらへ向くので，短く横に広がって見える
    for lx, out in ((29, -1), (35, 1)) if f <= 2.5 else ():
        for y in range(54, 60):
            g[lx + out * ((y - 54) // 3), y] = "leg"
        fx_ = lx + out * 2
        for x in range(fx_ - 2, fx_ + 3):
            g[x, 60] = "leg_d" if abs(x - fx_) == 2 else "leg"

    for x in range(12, 53):
        for y in range(18, 60):
            if not mass(x, y):
                continue
            n = noise(x - 32, y - 45)
            dy = y - cy
            r = math.hypot(x - tx, (y - ty) * 1.15)
            side = abs(x - 32)
            low = y > 51 and ell(x, y, 32, 49, 10.5, 8) > 0.6 + n * 0.25
            key = "belly_d" if low else "belly"
            if y < cy + 5 or side > 9.5 and y < 44:         # 頭と首の脇
                key = "head"
            if plain:                                       # 白い胸は丸く抜け，肩の色が脇へ回り込む
                chest = ell(x, y, 32, cy + 13, 11, 13) <= 1 + (n - 0.5) * 0.2
                if chest and y >= cy + 5:
                    key = "belly_d" if low else "belly"
                elif y < 44 + (side - 9) * 0.9:
                    key = "head"
            if bird.zebra and dy >= 4 and r <= 11.5 and side <= 9.5:
                key = "bar_d" if int(r + 0.5) % 2 else "bar_l"
            elif bird.zebra and y - ty >= 7 and 11.5 < r <= 14.3 + n * 1.2 and side <= 11.5:
                key = "black"                               # 胸帯：縞の下を横に渡る（喉の脇へは上がらない）
            elif not bird.zebra and bird.bib and dy >= 4 and r <= 13.5 + n * 1.5:
                key = "head_d" if r > 11.5 + n * 1.5 else "head"
            flank = side >= 8 + max(0, y - 48) * 0.35 and 41 <= y <= 52 + n
            if bird.flank and flank and key in ("belly", "belly_d", "head"):
                key = "flank_d" if y > 51 else "flank"
                if (x + 2 * y) % 5 == 0 and (x + y) % 2 == 0:
                    key = "dot"
            g[x, y] = key

    # 顔：頭の上の模様を，顔の中心からの角度で置く
    for x in range(cx - 11, cx + 12):
        for y in range(cy - 10, cy + 8):
            if (x, y) not in g or y >= cy + 5 and abs(x - cx) < 9:
                continue
            dy = y - cy
            a = angle(x)
            n = noise(x - cx, dy)
            d = ell(x, y, cx, cy, R, RY)
            if d > (1.3 if bird.cheek and abs(a) > 45 else 1.05):
                continue
            key = "head"
            if ell(x, y, cx, cy - 5, 5, 3) <= 1 - n * 0.3:
                key = "head_l"
            elif d > 0.7 + n * 0.2 and dy > 0:
                key = "head_d"
            if plain:                               # 白い頬は丸く，喉の白へ続く
                round_ = ell(abs(x - cx), dy, 6.3, 2.2, 4.8, 4.4) <= 1 + (n - 0.5) * 0.3
            else:
                round_ = ((abs(a) - 72) / 24) ** 2 + ((dy - 2.2) / 4) ** 2 <= 1 + (n - 0.5) * 0.3
            if bird.cheek and round_:
                key = "cheek_l" if n > 0.8 else "cheek"
            if bird.patch and 22 <= abs(a) < 36 and -1 <= dy <= 5:
                key = "white"                       # 涙の線とくちばしの間の斑
            if bird.tear and 36 <= abs(a) < 46 and -2 <= dy <= 6:
                key = "black"                       # 涙の線
            g[x, y] = key

    # 目：頭の両脇に，横からの姿より小さく
    for s in (-1, 1):
        ex = round(cx + R * math.sin(math.radians(38 * s)))
        cols = [ex, ex + s]
        if p.eye == 0:
            for x in cols:
                g[x, cy - 4] = g[x, cy - 3] = "eye"
            g[ex, cy - 4] = "glint"
        elif p.eye in (1, 2):
            for x in cols:
                g[x, cy - 3] = "eye"

    # くちばし：こちらを向いた円錐．上は先へ細ってこちらへ尖り，下はその後ろから
    # 両脇と下にのぞく．開くと下が下がり，上下の間は透明
    k = round(p.gape * 4)                               # 下が下がる量
    upper = {-3: 2, -2: 3, -1: 3, 0: 3, 1: 2, 2: 1}      # 行ごとの半幅
    lower = {1: 3, 2: 3, 3: 2, 4: 1}

    def span(half: dict[int, int], dy: int) -> range:
        return range(cx - half[dy], cx + half[dy] + 1)

    top = {(x, cy + dy) for dy in upper for x in span(upper, dy)}
    low = {(x, cy + dy + k) for dy in lower for x in span(lower, dy)}
    gap = {(x, y) for x, y in low for y in range(y - k, y)} - top - low
    for q in gap:
        g.pop(q, None)
    for x, y in low:
        dy = y - k - cy
        g[x, y] = "beak_d" if dy == 4 or abs(x - cx) == lower[dy] else "beak"
    for x, y in top:
        dy = y - cy
        edge = abs(x - cx) == upper[dy] and dy > -1 or dy == 2
        g[x, y] = "beak_l" if dy == -3 or x == cx and dy < 1 else (
            "beak_d" if edge else "beak")
    return paint(bird, g, {}, gap, 0, -p.lift)


# ── 動き ────────────────────────────────────────────

def idle(t: int) -> Pose:
    """待機：息でふくらみ，まばたきし，首をくいっと動かし，尾を振る．"""
    p = Pose(puff=1 if t % 16 >= 8 else 0)
    if t in (20, 21):
        p = replace(p, eye=2)
    if 10 <= t < 18:                                # 左を見る
        p = replace(p, hx=-1)
    if 30 <= t < 38:                                # 見上げる
        p = replace(p, hy=-1, pitch=-1)
    if t in (24, 25, 42, 43):
        p = replace(p, tail=-2)
    return p


# あくびの経過（100ms ごと）：頭と体は止め，くちばしと目だけを動かす．
# 初めはゆっくり開き，中ほどで速め，最大の手前で緩め，最後にもう少しだけ開く．
# 一刻みで閉じ，間をおいて小さく2回パクパクする．
# (開き, 目)
YAWN = [(0.08, 1), (0.22, 1), (0.5, 2), (0.78, 2), (0.92, 2), (0.95, 2),
        (0.97, 2), (1, 2), (0, 2), (0, 2), (0, 1),
        (0.3, 1), (0, 1), (0.3, 1), (0, 1)]


def yawn(t: int, start: int = 18) -> Pose:
    """待機に，あくびを重ねる．"""
    k = t - start
    if not 0 <= k < len(YAWN):
        return idle(t)
    gape, eye = YAWN[k]
    return Pose(gape=gape, eye=eye)


def drowsy(t: int, stage: int) -> Pose:
    """眠気の段階（1〜3）と眠り（4）の1周．尾は息で動かさず，息は胸のふくらみだけで表す．

    1：まばたきがゆっくり．2：ときどき目を細め，あくびが出る．3：鏡餅．目はぱっちり
    開け，あくびとパクパクをし，身震いして羽を締め直す．4：目を閉じて眠る．
    """
    slow = stage >= 2                                   # 眠くなるほど息がゆっくり
    p = Pose(fluff=stage, puff=1 if t % (24 if slow else 16) >= (12 if slow else 8) else 0)
    if stage == 4:
        return replace(p, eye=3, pitch=3)
    if stage == 5:                                      # 深い眠り：息は1周に1回
        return Pose(fluff=4, deep=True, eye=3, pitch=3, puff=1 if t >= 24 else 0)
    blink = {1: (20, 6), 2: (42, 5), 3: (40, 4)}[stage]    # ゆっくりのまばたき
    if blink[0] <= t < blink[0] + blink[1]:
        k = t - blink[0]
        p = replace(p, eye=1 if k in (0, blink[1] - 1) else 2)
    if stage == 1 and t in (32, 33):
        p = replace(p, tail=-2)
    if stage == 2 and t < 10:                           # 目を細める
        p = replace(p, eye=1)
    yawn_at = {2: 16, 3: 4}.get(stage)
    if yawn_at is not None and 0 <= t - yawn_at < len(YAWN):
        gape, eye = YAWN[t - yawn_at]
        p = replace(p, gape=gape, eye=eye)
    if stage == 3 and 26 <= t < 30:                     # 身震い：体と足は動かず，羽毛だけ震える
        p = replace(p, shake=t - 25)
    if stage == 3 and 30 <= t < 34:                     # 羽を締め直し，またふくらむ
        p = replace(p, fluff=(2.6, 2.6, 2.7, 2.85)[t - 30])
    return p


# ── 役割 ────────────────────────────────────────────
# 役割ごとの1周（48刻み）．刻み0は止まる姿で，その役割と一目で分かる姿にする．
# 眠気の段階（stage 0〜3）では，体の形を眠気の絵と同じにし，息をゆっくりにして，まばたきを
# ゆっくりにする．2・3 では役割の合間にあくびを，3 では身震いを挟む

def breath(t: int, stage: int) -> int:
    """息：眠くなるほどゆっくり．"""
    return 1 if t % 24 >= 12 else 0 if stage >= 2 else 1 if t % 16 >= 8 else 0


def drowse(pose, stage: int, yawn_at: int | None = None, shake_at: int | None = None):
    """役割の動き pose(t) に眠気の段階を重ねる．yawn_at（段階2・3）にあくびを，
    shake_at（段階3）に身震いと羽の締め直しを挟む．"""
    def at_t(t: int) -> Pose:
        p = replace(pose(t), puff=breath(t, stage))
        p = replace(p, fluff=max(p.fluff, stage))
        if stage and p.eye == 0 and 2 in (pose((t - 1) % N).eye, pose((t + 1) % N).eye):
            p = replace(p, eye=1)                   # まばたきの前後に目を細める
        if stage >= 2 and yawn_at is not None and 0 <= t - yawn_at < len(YAWN):
            gape, eye = YAWN[t - yawn_at]
            p = replace(p, gape=gape, eye=eye)
        if stage == 3 and shake_at is not None and 0 <= t - shake_at < 8:
            k = t - shake_at
            p = replace(p, shake=k + 1) if k < 4 else replace(
                p, fluff=(2.6, 2.6, 2.7, 2.85)[k - 4])
        return p
    return at_t


def think(t: int) -> Pose:
    """考える：首をかしげて片目で見上げ，戻して，頭を後ろへ回してもう片方の目で見上げる．"""
    p = Pose(puff=breath(t, 0))
    if t <= 11:
        p = replace(p, roll=28)
    elif t in (12, 47):
        p = replace(p, roll=14)
    elif 20 <= t <= 32:
        p = replace(p, turn=True, roll=(0, 14, *[28] * 10, 12)[t - 20])
    if t in (8, 27):
        p = replace(p, eye=2)
    if 15 <= t < 19:
        p = replace(p, hx=-1)
    if t in (40, 41):
        p = replace(p, tail=-2)
    return p


PECK = Pose(lean=34, hy=2, hx=5, pitch=6)        # 巣材の山へ嘴を入れる
FEED = Pose(lean=26, hy=1, hx=5, pitch=4)        # エサ入れの種をついばむ（体ごと前へ傾ける）
RIM = Pose(lean=26, hx=2, pitch=4)               # 首を伸ばして，くちばしをエサ入れの奥の縁で拭う（FEED と交互）
DIP = Pose(lean=13, hx=2, pitch=2)               # 頭を下げる途中


def research(t: int, stage: int = 0) -> tuple[Pose, bool]:
    """調べる：エサ入れの種をついばみ，くわえて殻をむき，2粒食べたら，くちばしをエサ入れの縁で拭う．
    眠い（段階2から）と1粒で止め，その間にあくびをする．姿勢と，種をくわえているかを返す．"""
    p = Pose()
    for s in (0, 14) if stage < 2 else (0,):
        k = t - s
        if k in (-1, 2):
            return DIP, k == 2
        if k in (0, 1):
            return FEED, False
        if 3 <= k <= 9:                            # くちばしを小さく動かして殻をむく
            return replace(p, gape=0.15 if k % 2 == 0 else 0, pitch=1), True
    if t in (27, 38):
        return DIP, False
    if 28 <= t <= 37:
        return (FEED if t // 2 % 2 else RIM), False
    if t == 43:
        p = replace(p, eye=2)
    return p, False


def husks(t: int, stage: int = 0) -> list[tuple[int, int]]:
    """むいた殻：くちばしの先から落ちる．くちばしの先からのずれを返す．"""
    fall = (1, 3, 6, 10, 15, 21)
    out = []
    for s in (5, 8, 19, 22) if stage < 2 else (5, 8):
        k = t - s
        if 0 <= k < len(fall):
            out.append((-(k // 2), fall[k]))
    return out


# くわえる木くず：くちばしの先からのずれと色．短い欠片，細長い1本，平たい削りくず（お気に入り）
CHIPS = (
    (((-1, 0), (-2, 0), (-1, 1), (-2, 1), (-2, 2)), "d"),
    (((-1, 0), (-1, 1), (-1, 2), (-2, 2), (-2, 3), (-2, 4), (-3, 4), (-3, 5), (-3, 6)), "s"),
    (((-1, 0), (-2, 0), (-1, 1), (-2, 1), (-3, 1), (-2, 2), (-3, 2), (-3, 3)), "l"),
)
FAVORITE = 2
DROPS = {21: 0, 33: 1}                              # 落とす刻みと，落とす木くず
FALL = ((2, 0), (9, 1), (18, 2))                    # 落ちる木くずの，刻みごとの (下, 右) へのずれ
# 山に残る木くず：落とした2つは落ちた所に，お気に入りは置いた所に横たわる．次にくわえ上げるまで見える
RESTS = (
    ((6, 53), (7, 53), (6, 54), (7, 54), (5, 54)),
    ((0, 57), (1, 57), (1, 56), (2, 56), (2, 55), (3, 55), (3, 54), (4, 54), (4, 53)),
    ((10, 55), (11, 55), (9, 56), (10, 56), (11, 56), (9, 57), (10, 57), (9, 58)),
)
PICKS = (14, 26, 38)                                # 木くずをくわえ上げる刻み
LANDS = (24, 36, 7)                                 # 木くずが山に落ち着く刻み


def resting(t: int, stage: int = 0) -> list[int]:
    """刻み t に山に横たわっている木くず．眠い（段階2から）と，探すのはお気に入りだけで，
    ほかの2つは山に置いたまま．"""
    out = []
    for i, (pick, land) in enumerate(zip(PICKS, LANDS)):
        if stage >= 2 and i != FAVORITE:
            out.append(i)
        elif land <= t < pick if land < pick else t >= land or t < pick:
            out.append(i)
    return out


def write(t: int, stage: int = 0) -> tuple[Pose, int | None]:
    """書く：巣材の山から木くずを1つずつくわえ上げ，首をかしげて確かめ，気に入らなければ
    落として次を探す．3つ目のお気に入りはくわえたまま持ち，山に置いて，また探す．
    眠い（段階2から）と，探すのは1つだけ．姿勢と，くわえた木くず（無ければ None）を返す．"""
    p = Pose()
    if t <= 5:                                      # お気に入りをくわえて持つ
        return replace(p, hy=-1 if t in (2, 3) else 0), FAVORITE
    if t == 6:
        return DIP, FAVORITE
    if t == 7:
        return replace(PECK, gape=0.3), None        # 山に置く
    if t == 8:
        return DIP, None
    for s, i in ((11, 0), (23, 1), (35, 2)) if stage < 2 else ((35, 2),):
        k = t - s
        if k in (0, 3):
            return DIP, i if k == 3 else None
        if k in (1, 2):
            return PECK, None                       # 山を探る
        if 4 <= k <= (12 if i == FAVORITE else 9):  # くわえ上げ，首をかしげて確かめる
            tilt = 14 if 6 <= k <= 8 and i != FAVORITE else 0
            return replace(p, roll=tilt, hy=-1 if i == FAVORITE and k in (6, 7) else 0), i
        if k == 10 and i != FAVORITE:
            return replace(p, gape=0.3), None       # 落とす
    if t == 9 and stage < 2:
        p = replace(p, eye=2)
    return p, None


# 跳ねる：(始まりの刻み, 長さ, 高さ, 降りたあとの向き, 横へ進む量)．間合いも高さも不ぞろいにする
# 絵の幅いっぱいに描くので，左向きは左へ，右向きは右へだけ寄れる
HOPS = ((0, 4, 5, "L", -1), (6, 3, 3, "L", -2), (13, 4, 5, "R", 3), (19, 3, 2, "R", 1),
        (23, 3, 3, "R", 2), (35, 4, 5, "L", -3), (41, 3, 3, "L", 0))
HOPS_DROWSY = ((0, 4, 5, "L", -1), (6, 3, 3, "L", -2), (13, 4, 5, "R", 3),
               (35, 4, 5, "L", 0), (41, 3, 3, "L", 0))
# 眠気3：足の隠れた姿が宙に高く浮かないよう低く跳ね，最後の跳ねの代わりに身震いする
HOPS_SLEEPY = ((0, 4, 2, "L", -1), (6, 3, 1, "L", -2), (13, 4, 2, "R", 3), (35, 4, 2, "L", 0))
APEX = Pose(air=True)                               # 跳ねの頂点：足が床を離れて垂れる
UP, DOWN = Pose(roll=18), Pose(pitch=2, hy=1)       # 斜め上を見る，斜め下を見る
GAZE = {4: UP, 5: UP, 9: DOWN, 10: DOWN, 11: DOWN, 12: DOWN, 17: UP, 18: UP,
        **{t: replace(UP, roll=22) for t in range(26, 30)},
        31: DOWN, 32: DOWN, 33: DOWN, 39: UP, 40: UP}


def run(t: int, stage: int = 0) -> tuple[Pose, tuple[str, int]]:
    """実行する：不ぞろいな間合いでぴょんぴょん跳ね，宙で向きを変え，降りるたびに斜め上や
    斜め下を見る．宙の頂点では，足が床を離れて垂れる．眠い（段階2から）と，右を向いたあと跳ねずに
    あくびをする．段階3では低く跳ねる．刻み0は，最初の跳ねの頂点（止まる姿）．
    姿勢と，（向き L・R，横の位置）を返す．"""
    t = (t + 1) % N                                 # 跳ねの表（HOPS・GAZE）は，踏み切りの刻みから数える
    face, x = "L", 0
    for start, n, high, to, dx in (HOPS, HOPS, HOPS_DROWSY, HOPS_SLEEPY)[stage]:
        k = t - start
        if k < 0:
            break
        if k < n:                                   # 宙：半ばで向きを変える
            lift = (round(high * 0.6), high, high, round(high * 0.4))[k if n == 4 else k + 1]
            return (replace(APEX, lift=lift) if lift == high else Pose(lift=lift),
                    (face if k < n / 2 else to, x + round(dx * (k + 1) / n)))
        face, x = to, x + dx
    p = GAZE.get(t, Pose()) if stage < 2 or not 19 <= t <= 34 else Pose()
    if t == 46:
        p = replace(p, eye=2)
    return p, (face, x)


def watch(t: int, stage: int = 0) -> Pose:
    """見守る：頭を後ろへ回して背の羽を繕い，戻して，首を伸ばし真下を向いて胸を繕い，最後に身震いして羽を整える．
    眠い（段階2から）と，胸を繕う前にあくびをし，胸は短く繕う．"""
    p = Pose()
    chest = range(22, 34) if stage < 2 else range(30, 36)
    if t <= 13:
        k = t % 4
        return replace(p, turn=True, hx=4, hy=2 + (k == 1), pitch=3 + (k == 1),
                       gape=0.2 if k == 1 else 0)
    if t in (14, 47):
        return replace(p, pitch=1)
    if t in (chest.start - 1, chest.stop):          # 首を伸ばしてうつむく途中・戻す途中
        return replace(p, hy=-2, hx=-1, roll=-36)
    if t in chest:
        k = t % 3                                   # 首を伸ばして真下を向き，くちばしを胸に当てる
        return replace(p, hy=-5 + (k == 1), hx=-1, roll=-70 + 6 * (k == 1),
                       gape=0.2 if k == 1 else 0)
    if 38 <= t <= 41:                              # 身震い
        return replace(p, fluff=max(0.8, stage), shake=t - 37)
    if t == 19 and stage < 2:
        p = replace(p, eye=2)
    if t in (44, 45):
        p = replace(p, tail=-2)
    return p


def call(t: int, stage: int = 0) -> Pose:
    """呼ぶ：正面を向き，短く2回ずつ鳴く（正面の姿で描く）．眠い（段階2から）と，
    2組目の前にあくびをはさむ．"""
    p = Pose()
    for s in (0, 5, 22, 27) if stage < 2 else (0, 5, 32, 37):
        if t - s in (0, 1):
            return replace(p, gape=(0.8, 0.5)[t - s], hy=-1)
    if t in (14, 44) if stage >= 2 else t in (14, 38):
        p = replace(p, eye=2)
    return p


ITCH = Pose(lean=6, hy=4, hx=2, roll=10, eye=2)    # 頭を下げて傾け，足を迎える


def scratch(t: int, stage: int = 0) -> Pose:
    """頭かき：片足で立ち，下げた頭にもう片方の足を上げて，指で小刻みにかく．足を下ろして
    ひと息おき，もう一度短くかく．眠い（段階2から）と，かくのは1回で，そのあとあくびをする．"""
    p = Pose()
    again = stage < 2
    if t <= 11 or again and 24 <= t <= 31:
        return replace(ITCH, scratch=2 + t % 2)
    if t in (12, 47) or again and t in (23, 32):   # 足を上げる・下ろす途中
        return replace(p, lean=5, hy=3, hx=1, scratch=1)
    if t == 17 and again:
        p = replace(p, eye=2)
    if 14 <= t < 19:
        p = replace(p, hx=-1)
    if t in (40, 41):
        p = replace(p, tail=-2)
    return p


# さえずりの口の開き：短い前置きの音を3つ，続けて同じ節を2回
INTRO = (0.5, 0.5, 0, 0.5, 0.5, 0, 0.5, 0)
MOTIF = (0.4, 0.8, 0.2, 0.7, 0.9, 0.3, 0, 0.6, 0.9, 0.5, 0.2, 0)
SONG = INTRO + MOTIF + MOTIF
SINGERS = ("jelly", "shelly")                       # さえずるのはオスの2羽だけ


def sing(t: int, stage: int = 0) -> Pose:
    """さえずり：横を向いて胸を起こし，嘴を少し上へ向けて，節に合わせて嘴を細かく開け閉め
    しながら頭を左右に振る．眠い（段階2から）と，節は1回で，そのあとあくびをする．"""
    p = Pose()
    n = len(SONG) if stage < 2 else len(INTRO) + len(MOTIF)
    if t < n:
        return replace(p, lean=-6, hy=-1, pitch=-1, gape=SONG[t], hx=(0, -1, 0, 1)[t // 4 % 4])
    if t in (n, 47):                                # 胸を起こす・戻す途中
        return replace(p, lean=-3)
    if t in (38, 39) if stage < 2 else t == 44:
        p = replace(p, eye=2)
    if t in (42, 43) and stage < 2:
        p = replace(p, tail=-2)
    return p


SIP = replace(FEED)                                  # 嘴の先を水につける
DRIP = (1, 3, 6, 10, 15, 21, 28)                     # 嘴の先のしずくが落ちる量（刻みごと）


def drink(t: int, stage: int = 0) -> tuple[Pose, int | None]:
    """水を飲む：器の水に嘴の先をつけ，頭を下げたまま喉を細かく動かして長く吸い，それから
    頭を上げる（飲み下すために頭を上げ直さない）．嘴の先のしずくが水面へ落ちる．眠い
    （段階2から）と，短く飲んで，そのあとあくびをする．姿勢と，水の様子（0 嘴が水の中，1〜
    嘴の先からしずくが落ちる刻み，None 何も無い）を返す．"""
    p = Pose()
    last = 25 if stage < 2 else 13                  # 吸い終わる刻み
    if t <= last:
        return replace(SIP, gulp=t // 2 % 2 == 1), 0
    if t in (last + 1, 47):
        return DIP, None
    if t in (39, 40):
        p = replace(p, eye=2)
    if t in (43, 44):
        p = replace(p, tail=-2)
    k = t - last - 1
    return p, k if stage < 2 and k <= len(DRIP) else None


# 役割ごとの，あくびと身震いを挟む刻み（段階2・3）
DROWSE = {"think": (33, 13), "research": (13, 39), "write": (10, 26), "run": (19, 39),
          "watch": (15, None), "call": (12, None), "bath": (24, None),
          "scratch": (33, 13), "sing": (22, 38), "drink": (17, 33)}


# 小道具の色（個体によらない）
SEED, SEED_D, HUSK = rgb(226, 196, 120), rgb(170, 136, 74), rgb(240, 228, 192)
STRAW, STRAW_D, STRAW_L = rgb(212, 188, 122), rgb(160, 134, 80), rgb(236, 220, 166)
FLOOR = 61                                          # 床（足の指の下）
WOOD, WOOD_L, WOOD_D = rgb(112, 76, 50), rgb(146, 104, 70), rgb(78, 52, 36)
WATER, WATER_L, WATER_D = rgb(136, 190, 220), rgb(206, 232, 244), rgb(98, 156, 196)
SHEER = 216                                         # 鳥の手前の水の濃さ（下の体が透ける）
# エサ入れと水入れ：木の器．行ごとの (左, 右)．縁は明るく，底と右は暗い
BOWL = {52: (0, 16), 53: (0, 16), 54: (0, 16), 55: (1, 15), 56: (1, 15), 57: (2, 14),
        58: (2, 14), 59: (3, 13), 60: (4, 12)}
SURFACE = min(BOWL)                                 # 器の縁の行．水入れでは水面の行


def wood(x: int, y: int) -> Color:
    """木の面：短い木目の筋が，ところどころ一段暗く走る．"""
    return shade(WOOD, 0.9) if noise(x // 3, y * 5) < 0.3 else WOOD


def ripple(x: int, y: int, t: int) -> bool:
    """水面のきらめき：短い明るい筋が行ごとにずれて並び，ゆっくり流れる．"""
    return (x + 4 * y + t // 6) % 9 < 2


def dish() -> dict[tuple[int, int], Color]:
    """床に置いた木の器（エサ入れと水入れの形）．"""
    return {(x, y): WOOD_L if y == SURFACE else WOOD_D if y == 60 or x >= b - 1 else wood(x, y)
            for y, (a, b) in BOWL.items() for x in range(a, b + 1)}


def bowl() -> dict[tuple[int, int], Color]:
    """床に置いたエサ入れと，縁の上に盛り上がる種．"""
    out = dish()
    for y, (a, b) in ((SURFACE - 1, (2, 14)), (SURFACE - 2, (5, 11))):
        for x in range(a, b + 1):
            out[x, y] = SEED_D if (x * 3 + y) % 4 == 0 else SEED
    return out


# 水浴びの器：鳥が中に立つ，浅く広い木の器を少し上から見る．奥の縁，水面，手前の壁の順に並ぶ．
# 行ごとの (左, 右)
POOL = {54: (8, 56), 55: (7, 57), 56: (6, 58), 57: (6, 58)}         # 水面
WALL = {58: (5, 59), 59: (6, 58), 60: (7, 57)}                      # 手前の壁
WADE = 56                                           # この行から下の水は，鳥の手前に重なる
POOL_TOP = 53                                       # 器の奥の縁の行．しぶきはここへ落ちて消える


def tray(t: int) -> tuple[dict[tuple[int, int], Color], dict[tuple[int, int], Color]]:
    """水浴びの器の，鳥の後ろ（奥の縁と奥の水面）と手前（手前の水面と壁）．手前の水は
    透けて，浸かった腹と足が見える．水面は手前の縁の陰で一段深い色になる．"""
    back = {(x, 53): WOOD for x in range(8, 57)}
    over: dict[tuple[int, int], Color] = {}
    for y, (a, b) in POOL.items():
        dots = back if y < WADE else over
        for x in range(a, b + 1):
            c = WATER_L if ripple(x, y, t) else WATER_D if y == 57 else WATER
            dots[x, y] = c if y < WADE else (*c[:3], SHEER)
        dots[a - 1, y] = dots[b + 1, y] = WOOD
    over.update({(x, y): WOOD_L if y == 58 else WOOD_D if y == 60 else wood(x, y)
                 for y, (a, b) in WALL.items() for x in range(a, b + 1)})
    return back, over


# しぶきの出方ごとの，粒の数・飛び出す向きの幅（π の倍数．1 が左，1.5 が真上，2 が右）・速さ
SPRAY = ((3, 1.45, 1.95, 3.4),      # 翼が水面を打つ：後ろ寄りの上へ
         (4, 1.1, 1.9, 4.2),        # 体を起こして水を背へ掛ける：頭と背の上へ大きく
         (3, 1.1, 1.9, 3.2))        # 立って翼と尾を震わせる：体のまわりへ


def splash(t: int, stage: int = 0) -> dict[tuple[int, int], Color]:
    """水浴びのしぶき：体の縁のそばから外へ飛び出し，弧を描いて落ちる．1粒は生まれてから
    5刻み見え，刻みごとに軌跡がつながる．眠気3では粒が少ない．"""
    out = {}
    for age in range(5):
        born = (t - age) % N
        kind = bath(born, stage)[1]
        if not kind:
            continue
        count, lo, hi, speed = SPRAY[kind - 1]
        for i in range(count - (stage == 3)):
            u, v = noise(i * 7 + 1, born), noise(i * 3 + 2, born + 11)
            ang = math.pi * (lo + (hi - lo) * u)
            c, s = math.cos(ang), math.sin(ang)
            go = speed * (0.8 + 0.4 * v) * age
            q = round(33 + 21 * c + go * c), round(46 + 15 * s + go * s + 0.5 * age * age)
            if q[1] < POOL_TOP:
                out[q] = WATER_L if i % 2 else WATER
    return out


def basin(t: int | None) -> dict[tuple[int, int], Color]:
    """床に置いた水入れ：エサ入れと同じ木の器に水が張ってあり，奥の縁の手前に水面が見える．
    嘴が水の中にある刻み t では，水面のきらめきが揺れる．"""
    out = dish()
    out.update({(x, SURFACE - 1): WOOD for x in range(1, 16)})
    k = 0 if t is None else t // 2
    for x in range(1, 16):
        out[x, SURFACE] = (WATER_L if (x + k * 3) % 6 < 2 else WATER_D if x in (1, 15) else WATER)
    return out


DUNK = 36                                           # 頭と胸を水へ沈めるときの，体の傾き


def bath(t: int, stage: int = 0) -> tuple[Pose, int]:
    """水浴び：器の水に立ち，羽をふくらませてかがみ，翼を水面で素早くはためかせ，頭と胸を
    水に沈め，体を起こして翼をはためかせ水を背へ掛ける．2回くり返し，最後に立って翼と尾を
    震わせ水を切る（しぶきは，刻み0までに落ち切るよう，震えの終わりの2刻みには出さない）．姿勢と，しぶきの出方（0 無し，1 翼が水面を打つ，2 水を背へ掛ける，
    3 立って水を切る）を返す．眠い（段階2から）と，浴びるのは1回で，2回目の代わりに水の中で
    あくびをする．段階3では短く浴びる．"""
    p = Pose(fluff=1)
    for start in (2, 20) if stage < 2 else (2,):
        k = t - start
        beat, sink, rise = (4, 3, 3) if stage == 3 else (6 if start == 2 else 4, 3, 4)
        if k in (0, 1):                             # かがむ
            return replace(p, fluff=2, lean=8, hy=3), 0
        k -= 2
        if 0 <= k < beat:                           # 翼を水面ではためかせる
            return replace(p, fluff=2.6, lean=8, hy=3, eye=1, shake=1 + k % 2,
                           flap=1 + k % 2), 1
        k -= beat
        if 0 <= k < sink:                           # 頭と胸を水へ沈める
            return replace(p, fluff=2.6, lean=DUNK, hx=6, pitch=3, eye=2), 0
        k -= sink
        if 0 <= k < rise:                           # 体を起こし，翼をはためかせて水を背へ掛ける
            return replace(p, fluff=2.6, lean=-4, hy=-1, eye=2, shake=1 + k % 2,
                           flap=1 + k % 2), 2
        if k == rise:
            return replace(p, fluff=2, eye=1), 0
    if 40 <= t <= 45:                               # 立って翼と尾を震わせ，水を切る
        k = t - 40
        return replace(p, fluff=1.5, shake=1 + k % 4, eye=2, flap=2 * (k % 2 == 0),
                       tail=-2 * (k % 2)), 3 if k < 4 else 0
    if t in (36, 37):
        p = replace(p, hx=-1)
    return p, 0


# 巣材の山：床に低く広がる木くず．(x0, y0, x1, y1, 色) の短い欠片を重ねる
STICKS = ((0, 60, 17, 60, "s"), (1, 59, 15, 59, "d"), (2, 58, 14, 58, "s"),
          (4, 57, 12, 57, "d"), (-1, 59, 3, 57, "l"), (2, 59, 8, 55, "l"),
          (6, 60, 12, 55, "s"), (7, 56, 15, 60, "d"), (3, 56, 9, 58, "l"),
          (4, 54, 9, 57, "s"), (9, 56, 13, 58, "l"), (10, 54, 12, 57, "d"),
          (2, 57, 4, 53, "s"), (12, 58, 18, 56, "l"), (7, 55, 9, 52, "l"),
          (13, 57, 15, 54, "s"), (20, 60, 22, 60, "d"))


def layer(dots: dict[tuple[int, int], Color]) -> Image.Image:
    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    px = im.load()
    for (x, y), c in dots.items():
        if 0 <= x < 64 and 0 <= y < 64:
            px[x, y] = c
    return im


def tint(key: str) -> Color:
    return {"s": STRAW, "d": STRAW_D, "l": STRAW_L}[key]


def nest() -> dict[tuple[int, int], Color]:
    """床に置いた巣材の山：向きの違う短い木くずが重なり，縁から先が突き出る．"""
    out = {}
    for x0, y0, x1, y1, key in STICKS:
        n = max(abs(x1 - x0), abs(y1 - y0))
        for i in range(n + 1):
            out[round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n)] = tint(key)
    return out


def shifted(im: Image.Image, dx: int) -> Image.Image:
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.alpha_composite(im, (max(0, dx), 0), (max(0, -dx), 0))
    return out


def scene(bird: Bird, role: str, t: int, stage: int = 0) -> Image.Image:
    """役割の，眠気の段階 stage での1刻みの絵．小道具は鳥の後ろに置き，くわえた物は
    くちばしの先に描く．role には，役割（ROLES）のほか，役割のもう1つの絵（SCENES）も渡せる．"""
    extra = {"think": lambda t: (think(t), None),
             "research": lambda t: research(t, stage),
             "write": lambda t: write(t, stage),
             "run": lambda t: run(t, stage),
             "watch": lambda t: (watch(t, stage), None),
             "call": lambda t: (call(t, stage), None),
             "bath": lambda t: bath(t, stage),
             "scratch": lambda t: (scratch(t, stage), None),
             "sing": lambda t: (sing(t, stage), None),
             "drink": lambda t: drink(t, stage)}[role]
    p = drowse(lambda t: extra(t)[0], stage, *DROWSE[role])(t)
    held = extra(t)[1]
    if role == "call":
        return front(bird, p)
    if role == "run":                               # 跳ねる絵は刻みごとに位置が変わって SVG が長くなる
        face, dx = held                             # ので，息のふくらみは重ねない
        im = draw(bird, replace(p, puff=0))
        return shifted(im.transpose(Image.FLIP_LEFT_RIGHT) if face == "R" else im, dx)
    if role in ("think", "watch", "scratch", "sing"):
        return draw(bird, p)

    im, (x, y) = sketch(bird, p)
    aim = None                                      # 嘴の先を合わせる行：水を吸う水面と，拭う縁の上．
    if role == "drink" and held == 0:               # 息や眠気で頭の高さが変わっても届かせる
        aim = SURFACE
    elif role == "research" and p.lean == FEED.lean:    # ついばむ種の行と，拭う縁の上
        aim = SURFACE - 1
    elif role == "bath" and p.lean == DUNK:          # 沈めた頭は，嘴の先が水面の下に届く
        aim = WADE
    for _ in range(4):
        if aim is not None and y != aim:
            p = replace(p, hy=p.hy + aim - y)
            im, (x, y) = sketch(bird, p)
    back: dict[tuple[int, int], Color] = {}
    over: dict[tuple[int, int], Color] = {}
    if role == "research":
        over.update(bowl())                         # エサ入れ：嘴は種の山の中へ入る
        if held:                                    # くわえた種
            over[x - 1, y] = SEED
            over[x - 1, y + 1] = SEED_D
        for dx, dy in husks(t, stage):
            if y + dy < FLOOR:
                back.setdefault((x + dx, y + dy), HUSK)     # 殻はエサ入れの向こうへ落ちる
    elif role == "drink":
        over.update(basin(t if held == 0 else None))    # 水入れ：嘴の先は水の中へ入る
        back.update({q: over.pop(q) for q in list(over) if q[1] < SURFACE})    # 奥の縁は鳥の後ろ
        if held and y + DRIP[held - 1] < SURFACE:
            over[x, y + DRIP[held - 1]] = WATER_L       # 嘴の先から落ちるしずく
        elif held and (held == 1 or y + DRIP[held - 2] < SURFACE):
            over[x - 1, SURFACE] = over[x + 1, SURFACE] = WATER_L    # 水面に落ちて輪が立つ
            over[x, SURFACE] = WATER_D
    elif role == "bath":                            # 水浴び：器の手前の壁が足を隠す
        back, over = tray(t)
        back.update({q: (*c[:3], 255) for q, c in over.items()})   # 鳥に重ならない水は透かさない
        px = im.load()                              # しぶきは鳥の外を飛ぶ：体に重なる粒は描かない
        over.update({q: c for q, c in splash(t, stage).items()
                     if not (0 <= q[0] < 64 and 0 <= q[1] < 64 and px[q][3])})
    else:                                           # write
        over.update(nest())                         # 巣材の山：嘴は山の中へ入る
        for i in resting(t, stage):                 # 山に残る木くず
            over.update({q: tint(CHIPS[i][1]) for q in RESTS[i]})
        if held is not None:                        # くわえた木くず
            dots, key = CHIPS[held]
            over.update({(x + dx, y + dy): tint(key) for dx, dy in dots})
        for at_t, i in DROPS.items() if stage < 2 else ():
            k = t - at_t                            # 落とした木くずは山へ落ちる
            if 0 <= k < len(FALL):
                x0, y0 = sketch(bird, Pose(fluff=stage))[1]
                dots, key = CHIPS[i]
                down, right = FALL[k]
                right *= i == 0                     # 短い欠片は，少し前へ転がって落ちる
                over.update({(x0 + dx + right, y0 + dy + down): tint(key)
                             for dx, dy in dots if y0 + dy + down < FLOOR})
    out = layer(back)
    out.alpha_composite(im)
    out.alpha_composite(layer(over))
    return out


ROLES = ("think", "research", "write", "run", "watch", "call")
# 役割のもう1つの絵と，その役割
SCENES = {"scratch": "think", "drink": "research", "bath": "watch", "sing": "call"}


# ── 書き出すもの ────────────────────────────────────

LEVELS = range(4)                                   # 本体の眠気の段階
ICON = draw(JELLY, idle(0))                         # アイコンにする絵：待機するジェリー


def sprites() -> dict[str, list[Image.Image]]:
    """書き出す絵：<個体>/<絵の名前> → 48刻みの絵．

    三羽は，役割とそのもう1つの絵を眠気の段階ごとに持つ．四体目以降の個体は本体に
    ならないので，段階0だけを持つ．さえずるのは SINGERS だけ．眠る絵と深い眠りの絵は，
    どの個体も1枚ずつ持つ．分身だけの絵は作らない（分身は，本体の段階0の絵で映る）．
    """
    out = {}
    for name, bird in FLOCK.items():
        for role in (*ROLES, *SCENES):
            if role == "sing" and name not in SINGERS:
                continue
            stem = "%s-%s" % (SCENES[role], role) if role in SCENES else role
            for level in LEVELS if name in LEADS else LEVELS[:1]:
                out["%s/main-%s-%d" % (name, stem, level)] = [
                    scene(bird, role, t, level) for t in range(N)]
        for stem, stage in (("rest", 4), ("deep", 5)):
            out["%s/main-%s" % (name, stem)] = [
                draw(bird, drowsy(t, stage)) for t in range(N)]
    return out
