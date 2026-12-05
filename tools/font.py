"""匯出遊戲字型：exe 內的字集字串 + databin 2771 的字型貼圖（G1T）。

字型結構（2026-12-04 分析確認，見 AGENTS.md「字型」）：
  每個字型 = 一張 16 欄的格子貼圖（每格 32x32）+ exe .data 裡一串依格子順序排列的 UTF-8 字元。
  字型 ID 低位元組 = 貼圖槽 = databin 2771 G1T 內的貼圖編號。

用法：
  uv run --with pefile --with pillow python tools/font.py <exe> <databin> <輸出資料夾>
輸出：
  charsets.json   每個字型的 slot / 列數 / 字集
  tex<slot>.png   字型貼圖（RGBA）
"""
import json
import os
import struct
import sys

import pefile
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from databin import Databin  # noqa: E402

FONT_TEX_ITEM = 2771

# (字型 ID, 字集字串 VA, 列數)；來源：FUN_140022d10 / FUN_140022f00 呼叫 FUN_1406c2050 的參數
FONTS = [
    (0x1000001, 0x140B78AE0, 6), (0x1000002, 0x140B78500, 2), (0x1000001, 0x140B783D0, 6),
    (0x1000021, 0x140B7D410, 4), (0x1000003, 0x140B78560, 11), (0x1000004, 0x140B787B0, 16),
    (0x1000007, 0x140B78BA0, 16), (0x100000B, 0x140B79750, 16), (0x100000C, 0x140B799F0, 16),
    (0x100000D, 0x140B79B10, 16), (0x100000E, 0x140B79D20, 16), (0x1000011, 0x140B7A4A0, 16),
    (0x1000013, 0x140B7A7D0, 16), (0x1000008, 0x140B78E70, 16), (0x1000009, 0x140B791B0, 16),
    (0x100000F, 0x140B79F60, 16), (0x1000010, 0x140B7A290, 10), (0x1000015, 0x140B7AB00, 16),
    (0x1000016, 0x140B7AD10, 16), (0x1000017, 0x140B7AE40, 16), (0x1000018, 0x140B7AFA0, 16),
    (0x1000019, 0x140B7B0A0, 16), (0x100001A, 0x140B7B1A0, 16), (0x100001B, 0x140B7B210, 16),
    (0x100001C, 0x140B7B2B0, 16), (0x100001D, 0x140B7B320, 16), (0x100001E, 0x140B7B400, 16),
    (0x100001F, 0x140B7B470, 16), (0x1000014, 0x140B7D120, 16), (0x1000012, 0x140B7A6B0, 16),
    (0x100000A, 0x140B79430, 16), (0x1000023, 0x140B7B540, 16), (0x1000024, 0x140B7B610, 128),
    (0x1000025, 0x140B7CE20, 16), (0x1000020, 0x140B7D220, 10),
]


def g1t_textures(g: bytes):
    """回傳 [(w, h, rgba_bytes)]。目前只處理本檔用到的格式：fmt 0x01 未壓縮 32bpp、8 bytes 檔頭。"""
    hoff, cnt = struct.unpack_from("<II", g, 12)
    out = []
    for i in range(cnt):
        t = hoff + struct.unpack_from("<I", g, hoff + i * 4)[0]
        fmt, dm = g[t + 1], g[t + 2]
        w, h = 1 << (dm & 15), 1 << (dm >> 4)
        out.append((fmt, w, h, g[t + 8 : t + 8 + w * h * 4] if fmt == 0x01 else None))
    return out


def main(exe: str, databin: str, outdir: str) -> None:
    os.makedirs(outdir, exist_ok=True)
    pe = pefile.PE(exe, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    data = bytes(pe.__data__)

    charsets = []
    for fid, va, rows in FONTS:
        off = pe.get_offset_from_rva(va - base)
        s = data[off : data.index(b"\0", off)].decode("utf-8")
        charsets.append({"font_id": f"0x{fid:07x}", "slot": fid & 0xFF, "rows": rows,
                         "string_va": f"0x{va:x}", "utf8_bytes": len(s.encode()), "chars": s})
    with open(os.path.join(outdir, "charsets.json"), "w", encoding="utf-8") as f:
        json.dump(charsets, f, ensure_ascii=False, indent=1)

    texs = g1t_textures(Databin(databin).read(FONT_TEX_ITEM))
    for slot in sorted({c["slot"] for c in charsets}):
        fmt, w, h, px = texs[slot]
        if px is None:
            print(f"slot {slot}: fmt 0x{fmt:02x} 未支援")
            continue
        Image.frombytes("RGBA", (w, h), px).save(os.path.join(outdir, f"tex{slot:02d}.png"))
    print(f"{len(charsets)} fonts -> {outdir}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
