"""確定済みの絵が変わっていないことを確かめる．draw が返す 64×64 の絵（ラベルを載せる前）の
ダイジェストを，控え（baseline.json）と比べる．`--save` を付けると，今の絵を控えに取る．

控えるのは，全個体の待機・あくび・眠気の段階（眠りと深い眠りを含む）・正面・役割（眠気の
段階0〜3）・役割のもう1つの絵（水浴び・頭かき・さえずり・水を飲む）の全刻み．
"""
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import draw

BASELINE = Path(__file__).parent / "baseline.json"
FLOCK = draw.FLOCK


def keys() -> list[str]:
    """控える絵の名前：「個体/絵」か「個体/絵/眠気の段階」．"""
    out = []
    for name in FLOCK:
        out += [f"{name}/idle", f"{name}/yawn", f"{name}/front", f"{name}/bath"]
        out += [f"{name}/drowsy/{s}" for s in range(1, 6)]
        out += [f"{name}/{r}/{s}" for r in draw.ROLES for s in range(4)]
        out += [f"{name}/bath/{s}" for s in range(1, 4)]
        out += [f"{name}/{r}/{s}" for r in draw.SCENES if r != "bath" for s in range(4)]
    return out


def frames(key: str):
    """名前の指す絵の，全刻み．"""
    name, kind, *rest = key.split("/")
    bird = FLOCK[name]
    stage = int(rest[0]) if rest else 0
    if kind == "front":
        return [draw.front(bird, draw.Pose(gape=g)) for g in (0, 0.5)]
    pose = {"idle": draw.idle, "yawn": draw.yawn,
            "drowsy": lambda t: draw.drowsy(t, stage)}.get(kind)
    if pose:
        return [draw.draw(bird, pose(t)) for t in range(draw.N)]
    return [draw.scene(bird, kind, t, stage) for t in range(draw.N)]


def digest(key: str) -> str:
    h = hashlib.sha256()
    for im in frames(key):
        h.update(im.tobytes())
    return h.hexdigest()


def main() -> int:
    names = keys()
    with ProcessPoolExecutor(max_workers=2) as pool:
        now = dict(zip(names, pool.map(digest, names)))
    if "--save" in sys.argv:
        BASELINE.write_text(json.dumps(now, indent=1) + "\n", encoding="utf-8")
        print(f"控えを取った：{len(now)} 件")
        return 0
    old = json.loads(BASELINE.read_text(encoding="utf-8"))
    changed = sorted(k for k in old if now.get(k) != old[k])
    added = sorted(set(now) - set(old))
    print(f"変わった絵：{len(changed)} 件／控えに無い絵：{len(added)} 件／同じ：{len(old) - len(changed)} 件")
    for k in changed:
        print(f"  変わった：{k}")
    for k in added:
        print(f"  控えに無い：{k}")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
