"""確かめ用の絵を作る：静止・正面・役割の一覧と拡大（PNG），待機・あくび・眠気・役割の GIF．

使い方：python preview.py <出力先のディレクトリ>

どの画像にも，個体・役割・眠気の段階のラベルを日本語で付ける．絵が変わって
いないことは，ラベルを載せる前の絵を比べる check.py で確かめる．出力先は，リポジトリに
入れない場所にする．
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import draw

if len(sys.argv) != 2:
    sys.exit(__doc__)
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
DARK = (30, 30, 30, 255)
LIGHT = (245, 245, 245, 255)
FONT = ImageFont.truetype("meiryo.ttc", 18)
PAD = 10                    # ラベルの周りの余白
LINE = 26                   # ラベル1行の高さ

BIRD = {"jelly": "ジェリー", "shelly": "シェリー", "cherry": "チェリー",
        "snow": "白", "fawn": "フォーン", "penguin": "ペンギン"}
ROLE = {"think": "考える", "research": "調べる", "write": "書く", "run": "実行する",
        "watch": "見守る", "call": "呼ぶ", "bath": "水浴び", "scratch": "頭かき",
        "sing": "さえずり", "drink": "水を飲む"}
STAGE = ("眠気0（起きている）", "眠気1", "眠気2", "眠気3", "眠り", "深い眠り")

FLOCK = draw.FLOCK
NAMES = list(FLOCK)
TRIO = list(draw.LEADS)
YAWN = range(18, 33)        # あくびの経過の刻み


def sheet(title: str, heads: list[str], rows: list[str], cells: list[Image.Image],
          zoom: int, bg: tuple[int, int, int, int] = DARK) -> Image.Image:
    """64×64 の絵を，列の見出し heads と行の見出し rows の表に並べて zoom 倍に拡大し，
    上に題 title を載せる．絵は行ごとに左から並べて渡す．"""
    cols, size = len(heads), 64 * zoom
    ink = (225, 225, 225, 255) if bg == DARK else (40, 40, 40, 255)
    left = PAD * 2 + max(int(FONT.getlength(r)) for r in rows)
    top = PAD + LINE * 2
    im = Image.new("RGBA", (left + cols * size, top + len(rows) * size), bg)
    for i, c in enumerate(cells):
        big = c.resize((size, size), Image.NEAREST)
        im.alpha_composite(big, (left + (i % cols) * size, top + (i // cols) * size))
    pen = ImageDraw.Draw(im)
    pen.text((PAD, PAD), title, font=FONT, fill=ink)
    for i, h in enumerate(heads):
        pen.text((left + i * size + size // 2, PAD + LINE), h, font=FONT, fill=ink, anchor="ma")
    for i, r in enumerate(rows):
        pen.text((PAD, top + i * size + size // 2), r, font=FONT, fill=ink, anchor="lm")
    return im


def gif(path: Path, title: str, heads: list[str], rows: list[str], cells, zoom: int) -> None:
    """1周を GIF にする．cells は刻みから，その刻みの絵の並びを返す．"""
    frames = [sheet(title, heads, rows, cells(t), zoom).convert("RGB") for t in range(draw.N)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)


def cell(name: str, pose: draw.Pose) -> Image.Image:
    return draw.draw(FLOCK[name], pose)


def birds(names: list[str]) -> list[str]:
    return [BIRD[n] for n in names]


def roles() -> list[str]:
    return [ROLE[r] for r in draw.ROLES]


# 静止：各個体の待機（刻み0）を，暗い地と明るい地で
still = [cell(n, draw.idle(0)) for n in NAMES]
sheet("待機（刻み0）", birds(NAMES), ["待機"], still, 6).save(OUT / "still.png")
sheet("待機（刻み0）・明るい地", birds(NAMES), ["待機"], still, 6, LIGHT).save(OUT / "still-light.png")

# あくびの経過：三羽を1行ずつ
sheet("あくびの経過（刻みごと）", [f"刻み{t}" for t in YAWN], birds(TRIO),
      [cell(n, draw.yawn(t)) for n in TRIO for t in YAWN], 4).save(OUT / "yawn.png")

# 眠気の段階：三羽を1行ずつ，起きている姿から深い眠りまで
sheet("眠気の段階（刻み0）", list(STAGE), birds(TRIO),
      [cell(n, draw.drowsy(0, s) if s else draw.idle(0)) for n in TRIO for s in range(len(STAGE))],
      5).save(OUT / "drowsy.png")

# 正面：各個体の，閉じたくちばしと鳴く口
sheet("正面", birds(NAMES), ["閉じた嘴", "鳴く口"],
      [draw.front(FLOCK[n], draw.Pose(gape=g)) for g in (0, 0.5) for n in NAMES],
      6).save(OUT / "front.png")

# 拡大：三羽の待機・あくびの最大・鏡餅・深い眠り
poses = (draw.idle(0), draw.yawn(22), draw.drowsy(0, 3), draw.drowsy(0, 5))
sheet("拡大", birds(TRIO), ["待機", "あくびの最大", "眠気3", "深い眠り"],
      [cell(n, p) for p in poses for n in TRIO], 8).save(OUT / "zoom.png")

gif(OUT / "idle.gif", "待機の1周", birds(NAMES), ["待機"],
    lambda t: [cell(n, draw.idle(t)) for n in NAMES], 4)
gif(OUT / "yawn.gif", "あくびの1周", birds(NAMES), ["あくび"],
    lambda t: [cell(n, draw.yawn(t)) for n in NAMES], 4)

# 眠気の1周：段階1〜3と眠り・深い眠りを1行ずつ，三羽を並べる
gif(OUT / "drowsy.gif", "眠気の1周", birds(TRIO), list(STAGE[1:]),
    lambda t: [cell(n, draw.drowsy(t, s)) for s in range(1, len(STAGE)) for n in TRIO], 3)

# 役割：止まる姿（刻み0）を，三羽を1行ずつ，6つの役割を並べる
sheet("役割（刻み0・眠気0）", roles(), birds(TRIO),
      [draw.scene(FLOCK[n], r, 0) for n in TRIO for r in draw.ROLES], 4).save(OUT / "roles.png")

# 役割の1周：三羽を1行ずつ
gif(OUT / "roles.gif", "役割の1周（眠気0）", roles(), birds(TRIO),
    lambda t: [draw.scene(FLOCK[n], r, t) for n in TRIO for r in draw.ROLES], 3)

# 役割と眠気：ジェリーの，眠気の段階0〜3を1行ずつ
gif(OUT / "roles-drowsy.gif", "役割と眠気の段階（ジェリー）", roles(), list(STAGE[:4]),
    lambda t: [draw.scene(draw.JELLY, r, t, s) for s in range(4) for r in draw.ROLES], 3)

# 四体目以降の個体：三羽と並べて，横と正面を，暗い地と明るい地で
flock = NAMES
extras = ([cell(n, draw.idle(0)) for n in flock]
          + [draw.front(FLOCK[n], draw.Pose()) for n in flock])
sheet("個体の一覧（右の3つが四体目以降）", birds(flock), ["横", "正面"], extras,
      4).save(OUT / "extras.png")
sheet("個体の一覧（右の3つが四体目以降）・明るい地", birds(flock), ["横", "正面"], extras,
      4, LIGHT).save(OUT / "extras-light.png")

# 眠りと深い眠り：全個体
sheet("眠りと深い眠り（刻み0）", birds(flock), list(STAGE[4:]),
      [cell(n, draw.drowsy(0, s)) for s in (4, 5) for n in flock], 5).save(OUT / "sleep.png")

# 水浴び（見守るのもう1つの絵）：三羽の1周を，眠気の段階0〜3を1行ずつ
gif(OUT / "bath.gif", "水浴び（見守るのもう1つの絵）の1周", birds(TRIO), list(STAGE[:4]),
    lambda t: [draw.scene(FLOCK[n], "bath", t, s) for s in range(4) for n in TRIO], 3)

# 役割のもう1つの絵：頭かき（考える）・水を飲む（調べる）・さえずり（呼ぶ）．
# さえずるのはオスの2羽だけで，チェリーの欄は空ける
NEW = [r for r in draw.SCENES if r != "bath"]
BLANK = Image.new("RGBA", (64, 64), (0, 0, 0, 0))


def another(name: str, role: str, t: int, stage: int = 0) -> Image.Image:
    if role == "sing" and name not in draw.SINGERS:
        return BLANK
    return draw.scene(FLOCK[name], role, t, stage)


heads = [f"{ROLE[r]}（{ROLE[draw.SCENES[r]]}）" for r in NEW]
sheet("役割のもう1つの絵（刻み0・眠気0）", heads, birds(TRIO),
      [another(n, r, 0) for n in TRIO for r in NEW], 5).save(OUT / "scenes.png")
gif(OUT / "scenes.gif", "役割のもう1つの絵の1周（眠気0）", heads, birds(TRIO),
    lambda t: [another(n, r, t) for n in TRIO for r in NEW], 4)
gif(OUT / "scenes-drowsy.gif", "役割のもう1つの絵と眠気の段階（ジェリー）", heads, list(STAGE[:4]),
    lambda t: [another("jelly", r, t, s) for s in range(4) for r in NEW], 3)
