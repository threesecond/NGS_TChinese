"""databin 封存檔讀取工具，以及 MESSTR 文字資源解析。

databin 結構（2026-12-04 分析確認）：
  0x20  uint32 項目數（6516）
  0x30  uint32[項目數] 記錄位移表；記錄 32 bytes：
          uint64 data_offset, uint32 uncompressed_size, uint32 compressed_size, ...
  資料：檔案位移 0x4601c + data_offset，單一 zlib 串流。
  編號：遊戲內部的項目編號 N（也就是 build/mods\\NNNNN.dat、data\\NNNNN.z 的 N）= 位移表第 N+1 筆。

MESSTR（遊戲項目 2784 = 0xae0，GetText 分類 0x0c..0x1b 的文字）：
  "MESSTR\\0\\0"；+0x0c 總大小；+0x10 表格數；+0x18 表格位移陣列的位移；+0x1c 筆數陣列的位移（載入時才填）。
  表格 T：記錄 7 個 uint32 [id, EN, JA, FR, DE, IT, ES]，緊接排列；
  檔案中的字串欄位 = 相對 T 的位移（0 表示無）。筆數 = 第一筆 EN 欄位 / 0x1c。

用法：
  uv run python tools/databin.py extract <databin> <N> <out.bin>
  uv run python tools/databin.py messtr  <databin> <out.csv>      # 擷取項目 2784 的文字
"""
import csv
import struct
import sys
import zlib

DATA_BASE = 0x4601C
MESSTR_ITEM = 2784
LANGS = ["en", "ja", "fr", "de", "it", "es"]


class Databin:
    def __init__(self, path: str):
        self.f = open(path, "rb")
        head = self.f.read(0x30)
        self.count = struct.unpack_from("<I", head, 0x20)[0]
        self.f.seek(0x30)
        self.rec_offs = struct.unpack(f"<{self.count}I", self.f.read(4 * self.count))

    def record(self, n: int) -> tuple[int, int, int]:
        """遊戲項目編號 n（= 替換檔檔名編號）的 (data_offset, usize, csize)。"""
        self.f.seek(self.rec_offs[n + 1])
        off, usize, csize = struct.unpack("<QII", self.f.read(16))
        return off, usize, csize

    def read(self, n: int) -> bytes:
        off, usize, csize = self.record(n)
        self.f.seek(DATA_BASE + off)
        data = zlib.decompress(self.f.read(csize))
        if len(data) != usize:
            raise ValueError(f"item {n}: size {len(data)} != {usize}")
        return data


def parse_messtr(b: bytes) -> list[dict]:
    if b[:6] != b"MESSTR":
        raise ValueError("not MESSTR")
    ntab = struct.unpack_from("<I", b, 0x10)[0]
    tab_arr = struct.unpack_from("<I", b, 0x18)[0]
    rows = []
    for c in range(ntab):
        t = struct.unpack_from("<I", b, tab_arr + c * 4)[0]
        if not t:
            continue
        n = struct.unpack_from("<I", b, t + 4)[0] // 0x1C
        for k in range(n):
            r = t + k * 0x1C
            rid, *fields = struct.unpack_from("<7I", b, r)
            row = {"id": f"0x{rid:05x}", "table": c + 0x0C, "index": k}
            for lang, v in zip(LANGS, fields):
                if v:
                    p = t + v
                    row[lang] = b[p : b.index(b"\0", p)].decode("utf-8")
                else:
                    row[lang] = ""
            rows.append(row)
    return rows


def main() -> None:
    cmd = sys.argv[1]
    db = Databin(sys.argv[2])
    if cmd == "extract":
        open(sys.argv[4], "wb").write(db.read(int(sys.argv[3])))
    elif cmd == "messtr":
        rows = parse_messtr(db.read(MESSTR_ITEM))
        with open(sys.argv[3], "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "table", "index"] + LANGS)
            w.writeheader()
            w.writerows(rows)
        print(f"{len(rows)} entries -> {sys.argv[3]}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
