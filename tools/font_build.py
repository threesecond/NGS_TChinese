"""產生中文字型：font slot 36（漢字表，512x4096、16x128 格、每格 32x32）換入中文字，並統一所有漢字字形。

做法（未翻譯的日文照常顯示）：
  1. 需要的字 = text_table.csv「中文」欄用到、且其他 34 個字型的字集都沒有的 CJK 字。
  2. slot 36 原有的字裡，凡是遊戲日文（本表日文／英文欄全部）都沒用到的，可讓出格子給新字。
  3. 所有字型 slot 的漢字格（slot 36 全部、其他 slot 的漢字）都用思源黑體繁中 Bold 重繪成原字型的樣式
     （白字、約 1px 黑框、4-bit alpha）；假名、英數、符號保留原字形。
字集字串不必排序（遊戲載入時自己排序；DLL 的 PatchCharset 會整串換掉，長度必須仍是 2048 字）。

用法：
  uv run --with pillow --with numpy python tools/font_build.py "<遊戲目錄>\\databin\\databin" [--preview]
一律以原版 databin 的 item 2771 為底（不讀 mods\\ 內任何其他 mod 的檔案），只改字型貼圖，其餘貼圖與原版相同。
輸出：
  build/mods/02771.dat              原版 2771 換掉字型貼圖
  build/NGS_TChinese/charset36.txt  新字集（每行 16 字、共 128 行）
  work/font36_preview.png           （--preview）新字格子放大檢查圖
"""
import collections
import csv
import json
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(__file__))

SLOT, CELL, COLS, ROWS = 36, 32, 16, 128
FONT_FILE = os.path.join(ROOT, "fonts", "NotoSansCJKtc-Bold.otf")
EM = 29            # 字身大小（px）：與原版字形的覆蓋率／白色面積最接近（2026-12-04 比對 tex04）
OUTLINE = 1        # 黑框寬（px）
SS = 4             # 超取樣倍率


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0x3400 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x2FFFF


def g1t_tex(g: bytes, slot: int):
    """回傳 (像素起點 offset, w, h)；只接受 fmt 0x01（未壓縮 RGBA、8 bytes 檔頭）。"""
    hoff, cnt = struct.unpack_from("<II", g, 12)
    t = hoff + struct.unpack_from("<I", g, hoff + slot * 4)[0]
    fmt, dm = g[t + 1], g[t + 2]
    if fmt != 0x01:
        raise SystemExit(f"貼圖 {slot} 格式 0x{fmt:02x} 非預期")
    return t + 8, 1 << (dm & 15), 1 << (dm >> 4)


def render_glyph(font: ImageFont.FreeTypeFont, ch: str) -> np.ndarray:
    """回傳 32x32x4 uint8 RGBA。"""
    n = CELL * SS
    img = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(img)
    l, t, r, b = d.textbbox((0, 0), ch, font=font)
    d.text(((n - (r - l)) / 2 - l, (n - (b - t)) / 2 - t), ch, fill=255, font=font)
    glyph = np.asarray(img.resize((CELL, CELL), Image.LANCZOS), dtype=np.float32) / 255
    # 黑框：glyph alpha 的圓形膨脹
    out = glyph.copy()
    R = int(np.ceil(OUTLINE)) + 1
    pad = np.pad(glyph, R)
    for dy in range(-R, R + 1):
        for dx in range(-R, R + 1):
            dist = (dx * dx + dy * dy) ** 0.5
            w = max(0.0, min(1.0, OUTLINE + 1 - dist))
            if w > 0:
                sh = pad[R + dy: R + dy + CELL, R + dx: R + dx + CELL]
                out = np.maximum(out, sh * w)
    alpha = out
    lum = np.where(alpha > 0, glyph / np.maximum(alpha, 1e-6), 0)  # 白字疊黑框
    q = lambda v: (np.round(np.clip(v, 0, 1) * 15) * 17).astype(np.uint8)  # 4-bit 量化（同原字型）
    rgba = np.zeros((CELL, CELL, 4), np.uint8)
    rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = q(lum)
    rgba[..., 3] = q(alpha)
    return rgba


def main(base_path: str, preview: bool = False) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    charsets = json.load(open(os.path.join(ROOT, "extracted", "font", "charsets.json"), encoding="utf-8"))
    orig = next(f["chars"] for f in charsets if f["slot"] == SLOT)
    assert len(orig) == COLS * ROWS
    other = set().union(*(set(f["chars"]) for f in charsets if f["slot"] != SLOT))

    rows = list(csv.DictReader(open(os.path.join(ROOT, "translation", "text_table.csv"), encoding="utf-8-sig")))
    zh = collections.Counter(ch for r in rows for ch in r["中文"] if is_cjk(ch))
    jp = set(ch for r in rows for ch in r["日文"] + r["英文"])
    need = [ch for ch, _ in zh.most_common() if ch not in other]
    new = [ch for ch in need if ch not in orig]
    free = [i for i, ch in enumerate(orig) if ch not in jp and ch not in zh]
    print(f"中文用字 {len(zh)}；其他字型沒有 {len(need)}，其中 slot 36 已有 {len(need) - len(new)}，"
          f"需新增 {len(new)}；slot 36 可讓出 {len(free)} 格")
    if len(new) > len(free):
        raise SystemExit(f"格子不夠：差 {len(new) - len(free)} 格")

    from databin import Databin
    g = bytearray(Databin(base_path).read(2771))
    off, w, h = g1t_tex(g, SLOT)
    assert (w, h) == (COLS * CELL, ROWS * CELL), (w, h)
    tex = np.frombuffer(bytes(g[off: off + w * h * 4]), np.uint8).reshape(h, w, 4).copy()

    font = ImageFont.truetype(FONT_FILE, EM * SS)
    cache = {}

    def glyph(ch):
        if ch not in cache:
            cache[ch] = render_glyph(font, ch)
        return cache[ch]

    cs = list(orig)
    placed = []
    for ch, i in zip(new, free):
        cs[i] = ch
        placed.append(i)
    # slot 36 全部 2048 格重繪（新字＋原有漢字），字形統一為思源黑體
    for i, ch in enumerate(cs):
        r, c = divmod(i, COLS)
        tex[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL] = glyph(ch)
    g[off: off + w * h * 4] = tex.tobytes()

    # 其他字型 slot（4～35、37）裡的漢字格也重繪；假名、英數、符號保留原字形
    redrawn = 0
    for f in charsets:  # slot 1 由兩個字型共用，但都沒有漢字
        slot, chars = f["slot"], f["chars"]
        cells = [(i, ch) for i, ch in enumerate(chars) if is_cjk(ch)] if slot != SLOT else []
        if not cells:
            continue
        o2, w2, h2 = g1t_tex(g, slot)
        assert w2 == COLS * CELL and h2 >= -(-len(chars) // COLS) * CELL, (slot, w2, h2)
        t2 = np.frombuffer(bytes(g[o2: o2 + w2 * h2 * 4]), np.uint8).reshape(h2, w2, 4).copy()
        for i, ch in cells:
            r, c = divmod(i, COLS)
            t2[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL] = glyph(ch)
        g[o2: o2 + w2 * h2 * 4] = t2.tobytes()
        redrawn += len(cells)
    print(f"其他 slot 重繪漢字 {redrawn} 格")

    os.makedirs(os.path.join(ROOT, "build", "mods"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "build", "NGS_TChinese"), exist_ok=True)
    with open(os.path.join(ROOT, "build", "mods", "02771.dat"), "wb") as f:
        f.write(g)
    cs = "".join(cs)
    assert len(cs) == 2048 and len(set(cs)) == 2048 and all(len(ch.encode()) == 3 for ch in cs)
    with open(os.path.join(ROOT, "build", "NGS_TChinese", "charset36.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(cs[i:i + COLS] for i in range(0, len(cs), COLS)) + "\n")
    print(f"新增 {len(placed)} 字 -> build/mods/02771.dat（{len(g):,} bytes）、build/NGS_TChinese/charset36.txt")

    if preview:
        # 上半新增字、下半重繪的原有漢字
        show = placed[:128]
        keep = [i for i in range(2048) if i not in set(placed)][:128]
        sheet = Image.new("RGBA", (COLS * CELL, 16 * CELL), (60, 90, 140, 255))
        for k, i in enumerate(show + keep):
            r, c = divmod(i, COLS)
            cell = Image.fromarray(tex[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL])
            sheet.alpha_composite(cell, ((k % COLS) * CELL, (k // COLS) * CELL))
        os.makedirs(os.path.join(ROOT, "work"), exist_ok=True)
        sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(
            os.path.join(ROOT, "work", "font36_preview.png"))
        print("預覽 -> work/font36_preview.png（上 8 列新增字、下 8 列重繪的原有漢字）")


if __name__ == "__main__":
    main(sys.argv[1], "--preview" in sys.argv[2:])
