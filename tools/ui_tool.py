"""非地圖 UI 圖片（含日文字的 G1T 貼圖）中文化。

用法（內部開發）：
  uv run --with pillow --with numpy python tools/ui_tool.py build "<遊戲目錄>"

讀 translation/ui_images.json，對每個 item（一律以原版 databin 為底，不讀 mods\\ 內其他 mod 的檔案）：
- copy_from：把同檔另一張貼圖的像素整張複製過來（尺寸、格式須相同）。
- zh：以 Noto Sans CJK TC Bold 重新繪製白字黑框文字；style "dim" 為未選取（亮度 50%）。
只支援格式 0x01（未壓縮 BGRA）、單一 mip 的貼圖；輸出 build/mods/NNNNN.dat 與預覽 work/ui_preview/。
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from databin import Databin  # noqa: E402

SPEC = os.path.join(ROOT, "translation", "ui_images.json")
OUT_MODS = os.path.join(ROOT, "build", "mods")
OUT_PREVIEW = os.path.join(ROOT, "work", "ui_preview")
FONT = os.path.join(ROOT, "fonts", "NotoSansCJKtc-Bold.otf")


def textures(g: bytes) -> list[dict]:
    hoff, cnt = struct.unpack_from("<II", g, 12)
    out = []
    for i in range(cnt):
        t = hoff + struct.unpack_from("<I", g, hoff + i * 4)[0]
        fmt = g[t + 1]
        w, h = 1 << (g[t + 2] & 15), 1 << (g[t + 2] >> 4)
        p = t + 8
        if g[t + 7] & 0x10:  # 擴充表頭
            p += struct.unpack_from("<I", g, p)[0]
        out.append(dict(i=i, fmt=fmt, w=w, h=h, mips=g[t] >> 4, data=p))
    return out


def get_rgba(g: bytes, tx: dict) -> np.ndarray:
    n = tx["w"] * tx["h"] * 4
    a = np.frombuffer(g, np.uint8, n, tx["data"]).reshape(tx["h"], tx["w"], 4)
    return a[..., [2, 1, 0, 3]].copy()  # BGRA -> RGBA


def put_rgba(buf: bytearray, tx: dict, rgba: np.ndarray) -> None:
    b = np.ascontiguousarray(rgba[..., [2, 1, 0, 3]].astype(np.uint8)).tobytes()
    buf[tx["data"]:tx["data"] + len(b)] = b


def render_text(text: str, w: int, h: int, ref: np.ndarray, dim: bool) -> np.ndarray:
    """依原圖墨水範圍（靠左上）重繪：白字、1px 深色描邊；dim 版 RGB 減半。"""
    ys, xs = np.nonzero(ref[..., 3] > 40)
    ih = ys.max() - ys.min() + 1
    size = int(ih * 0.95)
    fnt = ImageFont.truetype(FONT, size)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bx = d.textbbox((0, 0), text, font=fnt, stroke_width=1)
    while bx[2] - bx[0] > w - 2 and size > 8:
        size -= 1
        fnt = ImageFont.truetype(FONT, size)
        bx = d.textbbox((0, 0), text, font=fnt, stroke_width=1)
    ox = xs.min() - bx[0]
    oy = ys.min() + (ih - (bx[3] - bx[1])) // 2 - bx[1]
    d.text((ox, oy), text, font=fnt, fill=(255, 255, 255, 255),
           stroke_width=1, stroke_fill=(24, 24, 24, 255))
    a = np.asarray(img).copy()
    if dim:
        a[..., :3] = (a[..., :3].astype(int) * 127 // 255).astype(np.uint8)
    return a


def cmd_build(game: str) -> None:
    spec = json.load(open(SPEC, encoding="utf-8"))
    os.makedirs(OUT_MODS, exist_ok=True)
    os.makedirs(OUT_PREVIEW, exist_ok=True)
    db = Databin(os.path.join(game, "databin", "databin"))
    for item, ent in spec.items():
        if item.startswith("_"):
            continue
        g, src = db.read(int(item)), "databin"
        txs = textures(g)
        buf = bytearray(g)
        for t in ent["textures"]:
            tx = txs[t["tex"]]
            assert tx["fmt"] == 0x01 and tx["mips"] == 1, f"{item}#{t['tex']} 格式不支援"
            ref = get_rgba(g, tx)
            if "copy_from" in t:
                sx = txs[t["copy_from"]]
                assert (sx["w"], sx["h"], sx["fmt"]) == (tx["w"], tx["h"], tx["fmt"])
                new = get_rgba(g, sx)
            else:
                new = render_text(t["zh"], tx["w"], tx["h"], ref, t.get("style") == "dim")
            put_rgba(buf, tx, new)
            pv = np.concatenate([ref, new], axis=1)
            im = Image.fromarray(pv, "RGBA")
            bg = Image.new("RGBA", im.size, (90, 30, 90, 255))
            bg.alpha_composite(im)
            scale = max(1, 512 // im.width)
            bg.resize((im.width * scale, im.height * scale), Image.NEAREST).convert("RGB").save(
                os.path.join(OUT_PREVIEW, f"{item}_{t['tex']:03d}.png"))
        assert len(buf) == len(g)
        with open(os.path.join(OUT_MODS, f"{item}.dat"), "wb") as f:
            f.write(buf)
        print(f"{item}: base={src}，替換 {len(ent['textures'])} 張 -> build/mods/{item}.dat")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build"])
    ap.add_argument("game", help="遊戲安裝目錄")
    a = ap.parse_args()
    cmd_build(a.game)


if __name__ == "__main__":
    main()
