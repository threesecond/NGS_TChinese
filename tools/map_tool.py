"""NGS 地圖中文化工具：擷取 6 語系地圖 → 偵測日文標註 → 去字重繪繁中 → 輸出替換項目（build/mods）。

地圖資源（2026-12-04 分析確認，見 AGENTS.md「地圖」）：
  databin 4879～5087（奇數）：英／日地圖交錯（順序不固定，對照見 MAPS）＋開發殘留圖 4973、4995、4997、4999；
  databin 5485～5883（奇數）：西、法、德、義各 50 張，第 k 張 = 5485 + 100*語系 + 2*k。
  每個項目前一號是 896 bytes 的 sprite 定義（不用改）。
  G1T 內 2 張貼圖：#0 = 256x1 RGBA 調色盤（BGRA）、#1 = fmt 0x72 512x512 8-bit 索引（未 swizzle，
  檔頭 byte7 = 0x10 表示有擴充檔頭，擴充檔頭長度在資料前 4 bytes＝0x0c）。

用法（在 NGS_TChinese/ 下）：
  uv run --with pillow --with numpy python tools/map_tool.py extract "<databin>"     # -> extracted/maps/*.png
  uv run --with pillow --with numpy --with opencv-python-headless python tools/map_tool.py detect [--only 0,5]
        # 自動偵測日文標註框 -> work/map_detect/（標框圖），未存在的圖號才寫入 translation/map_labels.json
  uv run --with pillow --with numpy --with opencv-python-headless python tools/map_tool.py build [--only ...]
        # -> build/maps/*.png、work/map_preview/*.png
  uv run --with pillow --with numpy python tools/map_tool.py pack "<databin>"        # -> build/mods/NNNNN.dat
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

EXTRACT_DIR = os.path.join(ROOT, "extracted", "maps")
LABELS_JSON = os.path.join(ROOT, "translation", "map_labels.json")
FONT_PATH = os.path.join(ROOT, "fonts", "LXGWWenKaiTC-Medium.ttf")
OUT_PNG = os.path.join(ROOT, "build", "maps")
OUT_MODS = os.path.join(ROOT, "build", "mods")
DETECT_DIR = os.path.join(ROOT, "work", "map_detect")
PREVIEW_DIR = os.path.join(ROOT, "work", "map_preview")

LANGS = ["en", "ja", "es", "fr", "de", "it"]  # 堆疊順序：索引 1 = 日文（與 NGB build_maps 相同）

# (英文項目, 日文項目)；第 k 列 = 地圖 k（以西語版順序為準）
MAPS = [
    (4879, 4881), (4883, 4885), (4887, 4889), (4891, 4893), (4895, 4897), (4899, 4901), (4903, 4905),
    (4907, 4909), (4911, 4913), (4917, 4915), (4919, 4921), (4923, 4925), (4927, 4937), (4929, 4939),
    (4931, 4941), (4933, 4943), (4935, 4945), (4949, 4947), (4953, 4955), (4957, 4959), (4961, 4963),
    (4965, 4981), (4967, 4983), (4969, 4985), (4971, 4987), (4975, 4989), (4977, 4991), (4979, 4993),
    (5001, 5003), (5005, 5007), (5015, 5009), (5017, 5011), (5019, 5013), (5021, 5023), (5025, 5027),
    (5029, 5031), (5033, 5035), (5043, 5041), (5037, 5045), (5039, 5047), (5049, 5051), (5053, 5055),
    (5057, 5059), (5061, 5063), (5065, 5067), (5069, 5071), (5073, 5075), (5077, 5083), (5079, 5085),
    (5081, 5087),
]
# 與日文地圖內容完全相同的重複項目（一併輸出，避免遊戲讀到另一份時仍是日文）
JP_DUPLICATES = {17: [4951]}


def items_of(k: int) -> list[int]:
    en, ja = MAPS[k]
    return [en, ja] + [5485 + 100 * i + 2 * k for i in range(4)]


# ---------------------------------------------------------------- G1T（調色盤地圖）

def g1t_tex_headers(g: bytes) -> list[int]:
    hoff, cnt = struct.unpack_from("<II", g, 12)
    return [hoff + struct.unpack_from("<I", g, hoff + i * 4)[0] for i in range(cnt)]


def p8_layout(g: bytes) -> tuple[int, int, int, int]:
    """回傳 (調色盤資料位移, 索引資料位移, 寬, 高)。"""
    t_pal, t_img = g1t_tex_headers(g)[:2]
    assert g[t_pal + 1] == 0x01 and g[t_pal + 2] == 0x08, "貼圖 #0 不是 256x1 調色盤"
    assert g[t_img + 1] == 0x72, "貼圖 #1 不是 fmt 0x72"
    w, h = 1 << (g[t_img + 2] & 15), 1 << (g[t_img + 2] >> 4)
    d = t_img + 8
    if g[t_img + 7] & 0x10:
        d += struct.unpack_from("<I", g, d)[0]
    return t_pal + 8, d, w, h


def p8_decode(g: bytes) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """回傳 (RGBA 影像 HxWx4, 索引 HxW, 調色盤 256x4 RGBA)。"""
    p, d, w, h = p8_layout(g)
    pal = np.frombuffer(g[p : p + 1024], np.uint8).reshape(256, 4)[:, [2, 1, 0, 3]].copy()
    idx = np.frombuffer(g[d : d + w * h], np.uint8).reshape(h, w).copy()
    return pal[idx], idx, pal


def p8_encode(g: bytes, rgba: np.ndarray) -> bytes:
    """把新影像寫回原 G1T：沿用原調色盤；與原圖相同的像素保留原索引，其餘取最近色。"""
    p, d, w, h = p8_layout(g)
    orig, idx, pal = p8_decode(g)
    idx = idx.copy()
    changed = np.any(orig != rgba, axis=-1)
    if changed.any():
        px = rgba[changed].astype(np.int32)
        pl = pal.astype(np.int32)
        # 加權距離：alpha 誤差加重，避免透明邊緣被換成不透明色
        best = np.empty(len(px), np.uint8)
        for s in range(0, len(px), 4096):
            diff = px[s : s + 4096, None, :] - pl[None, :, :]
            dist = (diff[..., :3] ** 2).sum(-1) + 4 * diff[..., 3] ** 2
            best[s : s + 4096] = dist.argmin(1)
        idx[changed] = best
    out = bytearray(g)
    out[d : d + w * h] = idx.tobytes()
    return bytes(out)


# ---------------------------------------------------------------- 擷取

def cmd_extract(databin: str) -> None:
    db = Databin(databin)
    os.makedirs(EXTRACT_DIR, exist_ok=True)
    for k in range(len(MAPS)):
        for lang, n in zip(LANGS, items_of(k)):
            Image.fromarray(p8_decode(db.read(n))[0], "RGBA").save(os.path.join(EXTRACT_DIR, f"{k:02d}_{lang}.png"))
    for k, dups in JP_DUPLICATES.items():
        ja = p8_decode(db.read(MAPS[k][1]))[0]
        for n in dups:
            assert (p8_decode(db.read(n))[0] == ja).all(), f"{n} 與日文地圖 {MAPS[k][1]} 不同"
    print(f"{len(MAPS)} 張地圖 x 6 語系 -> {EXTRACT_DIR}")


def load_stack(k: int) -> np.ndarray:
    return np.stack([np.asarray(Image.open(os.path.join(EXTRACT_DIR, f"{k:02d}_{lang}.png")).convert("RGBA"))
                     for lang in LANGS])


def lum_of(rgb: np.ndarray) -> np.ndarray:
    rgb = rgb.astype(np.float32)
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def jp_ink_mask(stack: np.ndarray, thresh: float = 22.0) -> tuple[np.ndarray, np.ndarray]:
    """日文墨水遮罩：比其他 5 語系中第 2 亮的像素暗 thresh 以上。回傳 (遮罩, 亮度差)。"""
    lum = lum_of(stack[..., :3])
    other = np.concatenate([lum[0:1], lum[2:]], axis=0)
    ref = np.sort(other, axis=0)[3]
    diff = ref - lum[1]
    return (diff > thresh) & (stack[1, ..., 3] > 128), diff


# ---------------------------------------------------------------- 偵測

def detect_boxes(stack: np.ndarray) -> list[list[int]]:
    import cv2

    mask, _ = jp_ink_mask(stack)
    m = mask.astype(np.uint8)
    n, lbl, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    clean = np.zeros_like(m)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] >= 3:
            clean[lbl == i] = 1
    merged = cv2.dilate(clean, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 7)))
    n, lbl, st, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    boxes = []
    for i in range(1, n):
        x, y, w, h, _a = st[i]
        ink = int(clean[y : y + h, x : x + w][lbl[y : y + h, x : x + w] == i].sum())
        if ink < 25:
            continue
        # 回縮到實際墨水範圍再外擴 3px
        sub = clean[y : y + h, x : x + w] * (lbl[y : y + h, x : x + w] == i)
        ys, xs = np.nonzero(sub)
        x0, y0, x1, y1 = x + xs.min() - 3, y + ys.min() - 3, x + xs.max() + 4, y + ys.max() + 4
        boxes.append([max(0, int(x0)), max(0, int(y0)), min(512, int(x1)), min(512, int(y1))])
    boxes.sort(key=lambda b: (b[1], b[0]))
    return boxes


def cmd_detect(only: set[int] | None, force: bool) -> None:
    labels = load_labels()
    os.makedirs(DETECT_DIR, exist_ok=True)
    fnt = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 11)
    for k in range(len(MAPS)):
        if only and k not in only:
            continue
        stack = load_stack(k)
        boxes = detect_boxes(stack)
        key = f"{k:02d}"
        if force or key not in labels:
            labels[key] = {"en_item": MAPS[k][0], "ja_item": MAPS[k][1], "labels": [
                {"jp": "", "zh": "", "erase": b} for b in boxes]}
        # 標框圖：左日文（框）、右英文
        im = Image.new("RGB", (1024, 512), (0, 0, 0))
        im.paste(Image.fromarray(stack[1]).convert("RGB"), (0, 0))
        im.paste(Image.fromarray(stack[0]).convert("RGB"), (512, 0))
        dr = ImageDraw.Draw(im)
        for i, lb in enumerate(labels[key]["labels"]):
            x0, y0, x1, y1 = lb["erase"]
            dr.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 0, 255))
            dr.text((x0 + 1, y0 - 11), str(i), fill=(255, 0, 255), font=fnt)
        im.save(os.path.join(DETECT_DIR, f"{key}.png"))
        print(f"地圖 {key}：偵測到 {len(boxes)} 個標註框")
    save_labels(labels)


def load_labels() -> dict:
    if os.path.exists(LABELS_JSON):
        with open(LABELS_JSON, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_labels(labels: dict) -> None:
    with open(LABELS_JSON, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(labels.items())), f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 建置

def clean_map(stack: np.ndarray, boxes: list[list[int]]) -> np.ndarray:
    """在每個擦除框內，把日文版與其他語系底圖不同的像素（日文墨水、米白描邊）換成乾淨底圖像素。

    6 語系地圖的底圖完全相同、只有文字不同。局部底色 = 其他 5 語系逐像素中位影像再做 11px 中值模糊
    （細筆畫被濾掉）；每個像素從其他 5 語系挑最接近局部底色的值當底圖，保留原紙紋。
    （英歐語字有深色字也有帶米白描邊的，取最亮／第 2 亮或投票都會撿到別語系的字；
    思路來自 NGB build_maps.clean_map_multilang。）候選都離底色太遠（多語系文字重疊）才用 Telea 修補。"""
    import cv2

    res = stack[1].copy()
    rgb = stack[..., :3].astype(np.float32)
    other_rgb = np.concatenate([rgb[0:1], rgb[2:]], axis=0)
    med = np.median(other_rgb, axis=0).astype(np.uint8)
    bg = cv2.medianBlur(med, 11).astype(np.float32)
    for x0, y0, x1, y1 in boxes:
        o_rgb = other_rgb[:, y0:y1, x0:x1]
        jp_rgb = rgb[1, y0:y1, x0:x1]
        dist = np.abs(o_rgb - bg[None, y0:y1, x0:x1]).max(-1)  # (5,h,w)
        best = dist.argmin(0)
        yy, xx = np.indices(best.shape)
        cons = o_rgb[best, yy, xx]
        d = np.abs(jp_rgb - cons).max(-1)
        c_dist = dist.min(0)
        j_dist = np.abs(jp_rgb - bg[y0:y1, x0:x1]).max(-1)
        # 只在日文像素比候選更偏離底色時才取代（避免把乾淨的日文底圖換成別語系的字）
        diff = (d > 14.0) & (j_dist > c_dist + 8.0)
        dil = cv2.dilate(diff.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        repl = diff | (dil & (d > 6.0) & (j_dist > c_dist))
        patch = jp_rgb.copy()
        patch[repl] = cons[repl]
        bad = (repl & (c_dist > 25.0)).astype(np.uint8) * 255
        if bad.any():
            patch = cv2.inpaint(np.clip(patch, 0, 255).astype(np.uint8), cv2.dilate(bad, np.ones((3, 3), np.uint8)),
                                3, cv2.INPAINT_TELEA).astype(np.float32)
        res[y0:y1, x0:x1, :3] = np.clip(patch, 0, 255).astype(np.uint8)
    return res


def clean_map_halo(stack: np.ndarray, boxes: list[list[int]]) -> np.ndarray:
    """黑字＋米黃光暈的導覽圖（地圖 39）：框內偵測日文黑字與光暈，取其他語系乾淨像素，否則 Telea 修補。
    （改寫自 NGB build_maps.clean_map50）"""
    import cv2

    res = stack[1].copy()
    rgb = stack[..., :3].astype(np.float32)
    lum = lum_of(rgb)
    yell = rgb[..., 0] - rgb[..., 2]
    o_rgb_all = np.concatenate([rgb[0:1], rgb[2:]], axis=0)
    o_lum_all = np.concatenate([lum[0:1], lum[2:]], axis=0)
    o_yel_all = np.concatenate([yell[0:1], yell[2:]], axis=0)
    for x0, y0, x1, y1 in boxes:
        px0, py0, px1, py1 = max(0, x0 - 8), max(0, y0 - 8), min(512, x1 + 8), min(512, y1 + 8)
        ix0, ix1, iy0, iy1 = x0 - px0, x1 - px0, y0 - py0, y1 - py0
        jp = rgb[1, y0:y1, x0:x1]
        jl = lum[1, y0:y1, x0:x1]
        jy = yell[1, y0:y1, x0:x1]
        o = o_rgb_all[:, y0:y1, x0:x1]
        ol = o_lum_all[:, y0:y1, x0:x1]
        oy = o_yel_all[:, y0:y1, x0:x1]
        allc = rgb[:, y0:y1, x0:x1]
        spread = allc.max(0).max(-1) - allc.min(0).min(-1)
        med = np.median(np.linalg.norm(o - jp[None], axis=-1), axis=0)
        dark = (jl < 78) & (ol.max(0) > jl + 18)
        halo = (jy > 72) & (jl > 155) & (oy.min(0) < jy - 10)
        mark = (med > 11) | dark | halo
        mark |= (cv2.dilate(mark.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & (spread > 14)
        patch = jp.copy()
        dirty = np.zeros(jl.shape, np.uint8)
        for ry, rx in zip(*np.nonzero(mark)):
            cl, cy_ = ol[:, ry, rx], oy[:, ry, rx]
            mx, mn = float(cl.max()), float(cy_.min())
            valid = [i for i in range(5) if not (cl[i] < 68 and mx > 95) and not (cy_[i] > 74 and cl[i] > 160 and cy_[i] > mn + 8)]
            if len(valid) >= 2:
                vc = o[valid, ry, rx]
                patch[ry, rx] = vc[int(np.linalg.norm(vc[:, None] - vc[None], axis=-1).sum(1).argmin())]
            elif valid:
                patch[ry, rx] = o[valid[0], ry, rx]
            else:
                dirty[ry, rx] = 255
        unm = ~mark & (spread > 18) & ((jl < 72) | ((jy > 80) & (jl > 175)))
        dirty[unm] = 255
        sub = res[py0:py1, px0:px1, :3].copy()
        sub[iy0:iy1, ix0:ix1] = np.clip(patch, 0, 255).astype(np.uint8)
        if dirty.any():
            m = np.zeros(sub.shape[:2], np.uint8)
            m[iy0:iy1, ix0:ix1] = cv2.dilate(dirty, np.ones((3, 3), np.uint8))
            sub = cv2.inpaint(sub, m, 4, cv2.INPAINT_TELEA)
        res[y0:y1, x0:x1, :3] = sub[iy0:iy1, ix0:ix1]
    return res


def text_bbox(stack: np.ndarray, box: list[int]) -> list[int]:
    """擦除框內日文墨水主團的外框（排除框內零星的美術差異）。"""
    import cv2

    x0, y0, x1, y1 = box
    mask, _ = jp_ink_mask(stack)
    sub = mask[y0:y1, x0:x1].astype(np.uint8)
    if not sub.any():
        return box
    n, lbl, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(sub, np.ones((7, 9), np.uint8)), connectivity=8)
    best = max(range(1, n), key=lambda i: int(sub[lbl == i].sum()))
    ys, xs = np.nonzero(sub * (lbl == best))
    return [x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()) + 1, y0 + int(ys.max()) + 1]


def sample_ink(stack: np.ndarray, boxes: list[list[int]]) -> tuple[int, int, int]:
    mask, diff = jp_ink_mask(stack, 28.0)
    pts = [stack[1, y0:y1, x0:x1, :3][mask[y0:y1, x0:x1]] for x0, y0, x1, y1 in boxes]
    pts = [p for p in pts if len(p)]
    if not pts:
        return (40, 26, 14)
    pts = np.concatenate(pts).astype(np.float32)
    pl = lum_of(pts)
    med = np.median(pts[pl <= np.percentile(pl, 20)], axis=0)
    return tuple(int(v) for v in med)


def sample_rim(stack: np.ndarray, boxes: list[list[int]]) -> tuple[int, int, int] | None:
    """日文字米白描邊的顏色；無明顯描邊時回傳 None。"""
    import cv2

    mask, _ = jp_ink_mask(stack, 28.0)
    lum = lum_of(stack[..., :3])
    other = np.concatenate([lum[0:1], lum[2:]], axis=0)
    med = np.sort(other, axis=0)[2]
    ring = (cv2.dilate(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & ~mask & (lum[1] - med > 12)
    pts = [stack[1, y0:y1, x0:x1, :3][ring[y0:y1, x0:x1]] for x0, y0, x1, y1 in boxes]
    pts = [p for p in pts if len(p)]
    n_ink = int(sum(mask[y0:y1, x0:x1].sum() for x0, y0, x1, y1 in boxes))
    if not pts or sum(len(p) for p in pts) < 0.15 * max(n_ink, 1):
        return None
    pts = np.concatenate(pts).astype(np.float32)
    pl = lum_of(pts)
    return tuple(int(v) for v in np.median(pts[pl >= np.percentile(pl, 50)], axis=0))


_font_cache: dict[int, ImageFont.FreeTypeFont] = {}


def render_label(text: str, size: int, color, slant: float, vertical: bool, alpha: int = 235,
                 halo: bool = False, underline: bool = False, rim=None) -> Image.Image:
    """繪製單筆標註（多行、微斜手寫傾角、底線、米黃光暈；vertical=True 時直書）。
    一般標註以 3 倍大小繪製（主字加 1px 描粗、米白描邊 4px）再縮小，筆畫粗細接近原版毛筆字。"""
    if not halo and not vertical:
        big = _render(text, size * 3, color, slant, False, alpha, False, underline, rim, bold=1, rim_w=4)
        return big.resize((max(1, big.width // 3), max(1, big.height // 3)), Image.Resampling.LANCZOS)
    return _render(text, size, color, slant, vertical, alpha, halo, underline, rim, bold=0, rim_w=1)


def _render(text: str, size: int, color, slant: float, vertical: bool, alpha: int, halo: bool, underline: bool,
            rim, bold: int, rim_w: int) -> Image.Image:
    if size not in _font_cache:
        _font_cache[size] = ImageFont.truetype(FONT_PATH, size)
    fnt = _font_cache[size]
    if vertical:
        cols = text.split("\n")
        gap = max(1, size // 10)
        col_w = size + gap
        h = max(len(c) for c in cols) * (size + gap)
        pad = 8
        cw, ch = col_w * len(cols) + pad * 2, h + pad * 2
        layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        dr = ImageDraw.Draw(layer)
        for ci, col in enumerate(cols):  # 直書由右至左
            x = cw - pad - (ci + 1) * col_w
            for ri, chh in enumerate(col):
                l, t, r, b = fnt.getbbox(chh)
                dr.text((x + (size - (r - l)) // 2 - l, pad + ri * (size + gap) + (size - (b - t)) // 2 - t), chh,
                        font=fnt, fill=(*color, alpha))
        return layer
    lines = text.split("\n")
    gap = max(2, int(size * 0.15))
    bbs = [fnt.getbbox(ln) for ln in lines]
    lw = [b[2] - b[0] for b in bbs]
    lh = [size for _ in bbs]
    max_w = max(lw)
    total_h = sum(lh) + gap * (len(lines) - 1) + (5 if underline else 0)
    pad = 8 + rim_w
    shear = int(abs(slant) * total_h) + 4
    cw, ch = max_w + pad * 2 + shear, total_h + pad * 2

    def draw(dr: ImageDraw.ImageDraw, fill, dx: int = 0, dy: int = 0, lw_add: int = 0, stroke: int = 0) -> None:
        y = pad + dy
        for ln, (l, t, r, b), w_ in zip(lines, bbs, lw):
            x = pad + shear // 2 + (max_w - w_) // 2 + dx
            # 以字身框（t..b）置中，避免假名／漢字基線差造成偏移
            dr.text((x - l, y + (size - (b - t)) // 2 - t), ln, font=fnt, fill=fill,
                    stroke_width=stroke, stroke_fill=fill)
            y += size + gap
        if underline:
            uy = pad + dy + sum(lh) + gap * (len(lines) - 1) + 3
            dr.line([(pad + shear // 2 - 2 + dx, uy), (pad + shear // 2 + max_w + 2 + dx, uy)], fill=fill,
                    width=max(1, size // 12) + lw_add)

    def shear_it(im: Image.Image) -> Image.Image:
        if not slant:
            return im
        return im.transform((cw, ch), Image.Transform.AFFINE, (1, slant, -slant * ch * 0.5, 0, 1, 0),
                            resample=Image.Resampling.BICUBIC)

    layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw(ImageDraw.Draw(layer), (*color, alpha), stroke=bold)
    layer = shear_it(layer)
    if rim is not None and not halo:
        rl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        draw(ImageDraw.Draw(rl), (*rim, 190), stroke=rim_w)
        rl = shear_it(rl)
        rl.alpha_composite(layer)
        layer = rl
    if halo:
        from PIL import ImageFilter

        hl = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hl)
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2):
                if ox * ox + oy * oy <= 5:
                    draw(hd, (248, 234, 178, 220), ox, oy, 1)
        hl = shear_it(hl).filter(ImageFilter.GaussianBlur(1.4))
        hl.alpha_composite(layer)
        return hl
    return layer


def build_one(k: int, spec: dict) -> tuple[np.ndarray, np.ndarray]:
    stack = load_stack(k)
    labels = [lb for lb in spec["labels"] if not lb.get("keep")]
    erase = []
    for lb in labels:
        x0, y0, x1, y1 = lb["erase"]
        erase.append([max(0, x0 - 2), max(0, y0 - 2), min(512, x1 + 2), min(512, y1 + 2)])
        erase.extend(lb.get("erase_extra", []))
    halo_mode = spec.get("mode") == "halo"
    cleaned = clean_map_halo(stack, erase) if halo_mode else clean_map(stack, erase)
    ink = tuple(spec["color"]) if "color" in spec else sample_ink(stack, erase)
    rim = None if halo_mode else (tuple(spec["rim"]) if "rim" in spec else sample_rim(stack, erase))
    canvas = Image.fromarray(cleaned, "RGBA")
    tbs = [text_bbox(stack, lb["erase"]) if not halo_mode else lb["erase"] for lb in labels]
    auto = [estimate_size(lb, tb, lb.get("vertical", False)) for lb, tb in zip(labels, tbs)]
    # 同一張圖的日文標註字級大致一致：自動估值不超過該圖中位數的 1.15 倍（明確指定 size 的不受限）
    cap = float(np.median(auto)) * 1.15 if auto else 99
    for lb, tb, a_size in zip(labels, tbs, auto):
        if not lb.get("zh"):
            continue
        x0, y0, x1, y1 = tb
        vertical = lb.get("vertical", False)
        size = lb.get("size") or spec.get("size") or int(round(min(a_size, cap, spec.get("max_size", 99))))
        layer = render_label(lb["zh"], size, tuple(lb.get("color", ink)),
                             lb.get("slant", 0.0 if vertical else (0.06 if halo_mode else 0.1)), vertical,
                             alpha=245 if lb.get("halo") else 240, halo=lb.get("halo", False),
                             underline=lb.get("underline", False), rim=rim)
        cx = lb.get("x", (x0 + x1) / 2)
        cy = lb.get("y", (y0 + y1) / 2 + (2 if lb.get("underline") else 0))
        px, py = cx - layer.width // 2, cy - layer.height // 2
        if lb.get("align") == "left":
            px = x0 - 8
        elif lb.get("align") == "right":
            px = x1 - layer.width + 8
        px = max(-6, min(512 - layer.width + 6, px))
        py = max(-6, min(512 - layer.height + 6, py))
        canvas.alpha_composite(layer, (int(px), int(py)))
    out = np.asarray(canvas).copy()
    out[..., 3] = stack[1, ..., 3]
    return stack[1], out


def estimate_size(lb: dict, tb: list[int], vertical: bool) -> int:
    """依日文字實際墨水範圍估字級，取兩者較小值（墨水框常被框內美術差異撐大）：
    - 高度：每行墨水高度（毛筆字含描邊，約等於字身）
    - 字距：最長一行的寬度 ÷ 字數 × 0.9（原版字距約為字身 1.1 倍）
    中文較長時再依寬度縮小（不超過日文寬 1.1 倍）。"""
    x0, y0, x1, y1 = tb
    jp_lines = lb["jp"].split("\n")
    zh_lines = lb["zh"].split("\n")
    n = len(jp_lines)
    span = (x1 - x0) if vertical else (y1 - y0)
    size = (span - (n - 1) * 2) / n
    if not vertical:
        jp_w = x1 - x0
        jp_chars = max(len(s) - 0.5 * sum(c in "ゃゅょっャュョッァィゥェォ・" for c in s) for s in jp_lines)
        size = min(size, jp_w / max(jp_chars, 1) * 0.9)
        zh_chars = max(len(s.replace(" ", "")) + 0.4 * s.count(" ") for s in zh_lines)
        size = min(size, jp_w * 1.1 / max(zh_chars, 1))
    return int(round(max(11, min(30, size))))


def cmd_build(only: set[int] | None) -> None:
    labels = load_labels()
    os.makedirs(OUT_PNG, exist_ok=True)
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    pairs = []
    for key, spec in labels.items():
        k = int(key)
        if only and k not in only:
            continue
        jp, zh = build_one(k, spec)
        Image.fromarray(zh, "RGBA").save(os.path.join(OUT_PNG, f"{key}_{MAPS[k][1]}.png"))
        pairs.append((k, jp, zh))
    ui = ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 14)
    for gi in range(0, len(pairs), 4):
        ch = pairs[gi : gi + 4]
        sheet = Image.new("RGB", (1024, 536 * len(ch)), (24, 24, 28))
        dr = ImageDraw.Draw(sheet)
        for i, (k, jp, zh) in enumerate(ch):
            y = i * 536
            dr.text((6, y + 3), f"#{k:02d} 日文原圖（{MAPS[k][1]}）", fill=(255, 230, 120), font=ui)
            dr.text((518, y + 3), f"#{k:02d} 繁中", fill=(140, 240, 180), font=ui)
            for x, a in ((0, jp), (512, zh)):
                im = Image.fromarray(a, "RGBA")
                sheet.paste(im, (x, y + 24), im)
        sheet.save(os.path.join(PREVIEW_DIR, f"preview_{ch[0][0]:02d}_{ch[-1][0]:02d}.png"))
    print(f"已建置 {len(pairs)} 張 -> {OUT_PNG}；預覽 -> {PREVIEW_DIR}")


# ---------------------------------------------------------------- 打包

def cmd_pack(databin: str) -> None:
    db = Databin(databin)
    labels = load_labels()
    os.makedirs(OUT_MODS, exist_ok=True)
    n_out = 0
    for key in labels:
        k = int(key)
        png = os.path.join(OUT_PNG, f"{key}_{MAPS[k][1]}.png")
        if not os.path.exists(png):
            raise SystemExit(f"缺少 {png}，請先 build")
        rgba = np.asarray(Image.open(png).convert("RGBA"))
        for n in [MAPS[k][1]] + JP_DUPLICATES.get(k, []):
            g = db.read(n)
            new = p8_encode(g, rgba)
            assert len(new) == len(g)
            with open(os.path.join(OUT_MODS, f"{n:05d}.dat"), "wb") as f:
                f.write(new)
            n_out += 1
    print(f"已輸出 {n_out} 個 mods 檔 -> {OUT_MODS}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "detect", "build", "pack"])
    ap.add_argument("databin", nargs="?")
    ap.add_argument("--only", help="只處理指定地圖編號，例如 0,5,17")
    ap.add_argument("--force", action="store_true", help="detect 時覆寫既有標註")
    a = ap.parse_args()
    only = {int(x) for x in a.only.split(",")} if a.only else None
    if a.cmd == "extract":
        cmd_extract(a.databin)
    elif a.cmd == "detect":
        cmd_detect(only, a.force)
    elif a.cmd == "build":
        cmd_build(only)
    else:
        cmd_pack(a.databin)


if __name__ == "__main__":
    main()
