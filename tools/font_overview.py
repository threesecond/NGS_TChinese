"""產生漢字字表總覽圖 screenshots/font_atlas_overview.png（README 用）。

讀 font_build.py 的產物（build/mods/02771.dat、build/NGS_TChinese/charset36.txt），
把 slot 36 漢字表（2048 格，每格 32x32）分成 8 張 256 格的面板排列；新增的中文用字以藍底標示。

用法：
  uv run --with pillow --with numpy python tools/font_overview.py
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
from font_build import CELL, COLS, FONT_FILE, ROOT, ROWS, SLOT, g1t_tex  # noqa: E402

PANEL = 256                      # 每張面板格數（16x16）
PCOLS = 4                        # 面板欄數
PAD, GAP, HEAD, TITLE = 24, 16, 34, 64
BG, PANEL_BG, NEW_BG = (13, 17, 26), (24, 29, 40), (30, 58, 104)
BORDER, TEXT, ACCENT = (60, 68, 84), (225, 228, 235), (240, 200, 90)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    g = open(os.path.join(ROOT, "build", "mods", "02771.dat"), "rb").read()
    off, w, h = g1t_tex(g, SLOT)
    tex = np.frombuffer(g[off: off + w * h * 4], np.uint8).reshape(h, w, 4)
    cs = open(os.path.join(ROOT, "build", "NGS_TChinese", "charset36.txt"), encoding="utf-8").read().split()
    cs = "".join(cs)
    assert len(cs) == COLS * ROWS
    charsets = json.load(open(os.path.join(ROOT, "extracted", "font", "charsets.json"), encoding="utf-8"))
    orig = next(f["chars"] for f in charsets if f["slot"] == SLOT)
    new = {i for i, (a, b) in enumerate(zip(orig, cs)) if a != b}

    n_panels = len(cs) // PANEL
    prows = -(-n_panels // PCOLS)
    pw, ph = 16 * CELL, 16 * CELL
    W = PAD * 2 + PCOLS * pw + (PCOLS - 1) * GAP
    H = PAD + TITLE + prows * (HEAD + ph) + (prows - 1) * GAP + PAD
    img = Image.new("RGBA", (W, H), BG + (255,))
    d = ImageDraw.Draw(img)
    f_title = ImageFont.truetype(FONT_FILE, 30)
    f_head = ImageFont.truetype(FONT_FILE, 20)

    d.text((PAD, PAD), "NINJA GAIDEN Σ 繁體中文化 — 漢字字表總覽（32×32 點陣 / 2048 格）", font=f_title, fill=TEXT)
    lx = W - PAD - 420
    d.rectangle((lx, PAD + 8, lx + 26, PAD + 34), fill=NEW_BG, outline=BORDER)
    d.text((lx + 36, PAD + 6), f"新增的繁體中文用字（{len(new)} 字）", font=f_head, fill=TEXT)

    for p in range(n_panels):
        pr, pc = divmod(p, PCOLS)
        x0 = PAD + pc * (pw + GAP)
        y0 = PAD + TITLE + pr * (HEAD + ph + GAP)
        k0 = p * PANEL
        cnt = sum(1 for i in range(k0, k0 + PANEL) if i in new)
        d.text((x0, y0 + 4), f"第 {k0 + 1}～{k0 + PANEL} 格", font=f_head, fill=ACCENT)
        d.text((x0 + 230, y0 + 4), f"新增 {cnt}", font=f_head, fill=TEXT)
        top = y0 + HEAD
        d.rectangle((x0 - 1, top - 1, x0 + pw, top + ph), fill=PANEL_BG, outline=BORDER)
        for k in range(PANEL):
            i = k0 + k
            r, c = divmod(i, COLS)
            cx, cy = x0 + (k % 16) * CELL, top + (k // 16) * CELL
            if i in new:
                d.rectangle((cx, cy, cx + CELL - 1, cy + CELL - 1), fill=NEW_BG)
            cell = Image.fromarray(np.ascontiguousarray(tex[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL]))
            img.alpha_composite(cell, (cx, cy))

    out = os.path.join(ROOT, "screenshots", "font_atlas_overview.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.convert("RGB").save(out, optimize=True)
    print(f"{out}（{W}x{H}，新增 {len(new)} 字）")


if __name__ == "__main__":
    main()
