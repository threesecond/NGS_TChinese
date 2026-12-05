"""從 NINJA GAIDEN SIGMA.exe 擷取內嵌的多語系文字表。

結構（2026-12-04 分析確認）：
  .data 區段內有連續記錄，每筆 7 個 little-endian uint64：
    [id, EN, JA, FR, DE, IT, ES]
  後 6 欄是指向 .rdata 的絕對 VA（ImageBase 0x140000000），字串為 UTF-8、以 \\0 結尾。
  沒有該語言的欄位會指向空字串。

用法：
  uv run --with pefile python tools/extract_text.py <exe> <out.csv>
"""
import csv
import struct
import sys

import pefile

LANGS = ["en", "ja", "fr", "de", "it", "es"]


def main(exe: str, out_csv: str) -> None:
    pe = pefile.PE(exe, fast_load=True)
    d = pe.__data__
    base = pe.OPTIONAL_HEADER.ImageBase
    sec = {s.Name.rstrip(b"\0").decode(): s for s in pe.sections}
    rdata, data = sec[".rdata"], sec[".data"]
    r_lo = base + rdata.VirtualAddress
    r_hi = r_lo + rdata.Misc_VirtualSize

    def is_rptr(v: int) -> bool:
        return r_lo <= v < r_hi

    def cstr(v: int) -> tuple[str, int]:
        off = pe.get_offset_from_rva(v - base)
        end = d.find(b"\0", off)
        raw = d[off:end]
        return raw.decode("utf-8", "replace"), len(raw)

    d_off = data.PointerToRawData
    d_end = d_off + data.SizeOfRawData
    rows = []
    off = d_off
    while off + 56 <= d_end:
        q = struct.unpack_from("<7Q", d, off)
        rid = q[0]
        if rid < 0x1000000 and all(is_rptr(p) for p in q[1:]):
            row = {"id": f"0x{rid:05x}", "exe_offset": f"0x{off:x}"}
            for lang, p in zip(LANGS, q[1:]):
                s, n = cstr(p)
                row[lang] = s
                row[f"{lang}_bytes"] = n
                row[f"{lang}_va"] = f"0x{p:x}"
            rows.append(row)
            off += 56
        else:
            off += 8

    fields = ["id", "exe_offset"] + LANGS + [f"{l}_bytes" for l in LANGS] + [f"{l}_va" for l in LANGS]
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} entries -> {out_csv}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
