"""NGS translation table (translation/text_table.csv, same format as NGB_TChinese's text_table.csv).

Sources (2026-12-04 analysis, see AGENTS.md):
  EXE-0xNNNNN       exe GetText tables (12 tables, records uint64 {id, EN, JA, FR, DE, IT, ES}).
                    Tables 8/10/11 store the JA and EN pointers the other way round; the table keeps the raw order
                    (日文 = what is in the JA pointer, 英文 = the EN pointer). Japanese mode shows column 1 there, so for
                    those rows the Japanese text is in 英文 and the Chinese goes to column 1 (the DLL does that).
  EXE-PTR-0xRVA     other Japanese string pointers in exe .data outside the GetText tables (move lists, PC-port system
                    messages, map hints...). id = RVA of the pointer slot holding the Japanese string.
  MES-TT-0xNNNN     MESSTR (databin item 2784), table TT = MESSTR table - 0x0c.
  STY-NNNNN-0xOFF   databin story text (tools/story.py): stry_dat scene messages, btl_dat mission-mode scene text,
                    rtm_dat cutscene subtitles. One row per distinct Japanese text; key = first occurrence
                    (item NNNNN, offset). build rewrites every item that contains it -> build/mods/NNNNN.dat.

Usage:
  uv run --with pefile python tools/text_table.py extract <exe> <databin>
      Create / merge translation/text_table.csv. Existing 中文/狀態/備註 are kept (matched by 鍵值). Empty 中文 is filled
      from the NGB dictionary by exact Japanese match (status 沿用NGB), or from translation/machine_translation.tsv
      (status 機翻).
  uv run python tools/text_table.py build [<databin>]
      Write build/NGS_TChinese/text.tsv (DLL) and, with <databin>, build/mods/02784.dat (MESSTR item).
  uv run python tools/text_table.py todo
      Write work/mt_todo.tsv: distinct Japanese source texts that still have no Chinese (input for machine translation).
"""
import csv
import math
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
from databin import MESSTR_ITEM, Databin  # noqa: E402
import story  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLE = os.path.join(ROOT, "translation", "text_table.csv")
MT = os.path.join(ROOT, "translation", "machine_translation.tsv")
LEGACY = os.path.join(ROOT, "translation", "ngs_gettext.tsv")
NGB_DIR = os.path.join(ROOT, "translation", "ngb_reference")
OUT_DLL = os.path.join(ROOT, "build", "NGS_TChinese")
OUT_MODS = os.path.join(ROOT, "build", "mods")
WORK = os.path.join(ROOT, "work")

COLUMNS = ["鍵值", "來源", "類別", "序號", "id", "日文", "英文", "中文", "狀態",
           "中文上限_每行字數", "中文上限_行數", "日文_總寬", "日文_最長行寬", "日文_行數", "日文_位元組",
           "日文_XBE原地上限位元組", "英文_字元數", "英文_最長行", "英文_行數", "英文_位元組",
           "英文_XBE原地上限位元組", "控制碼", "備註"]

EXE_NAME = "NINJA GAIDEN SIGMA.exe"
MES_NAME = "databin 2784 (MESSTR)"
RVA_TABLE_PTRS, RVA_TABLE_COUNTS = 0xB9DB00, 0xB7B3E8
SWAPPED_CATS = {8, 10, 11}  # = kJaCol in dll/ngs_tchinese.c
MOVE_RANGE = (0xB7C000, 0xB8D000)
GETTEXT_CATS = ["0 系統訊息與確認", "1 招式條件", "2 選項", "3 商人對話", "4 Xbox Live", "5 系統錯誤",
                "6 影片字幕", "7 古書", "8 任務模式", "9 主選單與難度", "10 街機操作說明", "11 生存模式"]
MES_CATS = ["0 物品名稱", "1 物品說明", "2 魔神文獻", "3 章節名稱", "4 章節導言", "5 提示", "6 區域樓層名",
            "7 地點名", "8 曲名", "9 國家", "10 秘傳書", "11 製作名單", "12 取得訊息", "13 服裝名稱",
            "14 服裝說明", "15 角色名"]
SWAP_NOTE = "原始資料英日指標相反：日文模式顯示第 1 個指標（本表「英文」欄），中文寫入第 1 個指標"

JP = re.compile(r"[\u3041-\u30fa\u30fc-\u30ff\u4e00-\u9fff]")
CTRL = re.compile(r"@[AB][A-Za-z]|@b[a-z]+|@c\d|@-?\d+|%[0-9]*[ds]")
NO_TRANSLATE = re.compile(r"^(battle\d*|PHASE|Level|[?？]+|\s*)$")


# ---------------------------------------------------------------- text helpers
def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\r", "").replace("\n", "\\n")


def unesc(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def is_jp(s: str) -> bool:
    """Japanese text: has kana/kanji, and not just a few mojibake kanji inside Latin text (FR/ES strings with
    Shift-JIS-mangled accents such as 'r駸ultats')."""
    j = len(JP.findall(s))
    return j > 0 and j * 3 >= len(re.findall(r"[A-Za-z]", s))


def width(line: str) -> float:
    """NGB rule: full-width 1, half-width 0.5, button icons / %d 1, @-1 0."""
    w = 0.0
    for tok in re.split(r"(@[AB][A-Za-z]|@b[a-z]+|@c\d|@-?\d+|%[0-9]*[ds])", line):
        if not tok:
            continue
        if CTRL.fullmatch(tok):
            w += 0 if re.fullmatch(r"@-?\d+|@c\d", tok) else 1
        else:
            w += sum(0.5 if ord(ch) < 0x100 or 0xFF61 <= ord(ch) <= 0xFF9F else 1 for ch in tok)
    return w


def fmt(x: float) -> str:
    return str(int(x)) if x == int(x) else f"{x:g}"


def measures(display_ja: str, ja: str, en: str) -> dict:
    jl, el = ja.split("\n"), en.split("\n")
    jw = [width(l) for l in jl]
    dl = display_ja.split("\n")
    if is_jp(display_ja):
        per, lines = math.ceil(max(width(l) for l in dl)), len(dl)
    else:
        per, lines = math.ceil(max(len(l) for l in dl) / 2), len(dl)
    return {
        "中文上限_每行字數": str(per), "中文上限_行數": str(lines),
        "日文_總寬": fmt(sum(jw)), "日文_最長行寬": fmt(max(jw)), "日文_行數": str(len(jl)),
        "日文_位元組": str(len(ja.encode())), "日文_XBE原地上限位元組": "",
        "英文_字元數": str(len(en)), "英文_最長行": str(max(len(l) for l in el)), "英文_行數": str(len(el)),
        "英文_位元組": str(len(en.encode())), "英文_XBE原地上限位元組": "",
        "控制碼": " ".join(sorted(set(CTRL.findall(display_ja + en)))),
    }


def display_text(row: dict) -> str:
    """The text Japanese mode shows (the translation source)."""
    return row["英文"] if SWAP_NOTE in row["備註"] else row["日文"]


# ---------------------------------------------------------------- extraction
def exe_rows(exe: str) -> list[dict]:
    import pefile

    pe = pefile.PE(exe, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    d = bytes(pe.__data__)
    sec = {s.Name.rstrip(b"\0").decode(): s for s in pe.sections}
    rdata, data = sec[".rdata"], sec[".data"]
    r_lo, r_hi = base + rdata.VirtualAddress, base + rdata.VirtualAddress + rdata.Misc_VirtualSize

    def q(rva: int) -> int:
        return struct.unpack_from("<Q", d, pe.get_offset_from_rva(rva))[0]

    def cstr(va: int) -> str | None:
        if not r_lo <= va < r_hi:
            return None
        o = pe.get_offset_from_rva(va - base)
        try:
            return d[o:d.index(b"\0", o)].decode("utf-8")
        except UnicodeDecodeError:
            return None

    rows, gt_ranges = [], []
    tables = [q(RVA_TABLE_PTRS + 8 * c) for c in range(12)]
    counts = struct.unpack_from("<12H", d, pe.get_offset_from_rva(RVA_TABLE_COUNTS))
    seen_id = set()
    for c in range(12):
        t = tables[c] - base
        gt_ranges.append((t, t + counts[c] * 56))
        for i in range(counts[c]):
            rid = q(t + i * 56)
            en, ja = cstr(q(t + i * 56 + 8)), cstr(q(t + i * 56 + 16))
            key = f"EXE-0x{rid:05x}"
            note = SWAP_NOTE if c in SWAPPED_CATS else ""
            if key in seen_id:
                key += f"#{c}-{i}"
                note = (note + "；" if note else "") + "重複 id：GetText 只會回傳前一筆，此筆不會顯示"
            seen_id.add(key)
            rows.append({"鍵值": key, "來源": EXE_NAME, "類別": GETTEXT_CATS[c], "序號": str(i),
                         "id": f"0x{rid:05x}", "日文": ja, "英文": en, "備註": note})

    # other Japanese string pointers in .data
    lo, hi = data.VirtualAddress, data.VirtualAddress + data.SizeOfRawData
    seen = set()
    for rva in range(lo, hi - 8, 8):
        if any(a <= rva < b for a, b in gt_ranges):
            continue
        s = cstr(q(rva))
        if not s or not is_jp(s):
            continue
        nb = [(r, cstr(q(r))) for r in (rva - 8, rva + 8) if lo <= r < hi]
        latin = [(r, t) for r, t in nb if t and not is_jp(t) and re.search("[A-Za-z]", t)]
        if not latin:
            continue
        # move tables are {.., EN, JA, FR..}: English is the slot before; elsewhere {JA, EN, ..}: the slot after
        move = MOVE_RANGE[0] <= rva < MOVE_RANGE[1]
        pref = [t for r, t in latin if r == (rva - 8 if move else rva + 8)]
        en = pref[0] if pref else latin[0][1]
        rows.append({"鍵值": f"EXE-PTR-0x{rva:06x}", "來源": EXE_NAME, "類別": "招式表" if move else "表外字串",
                     "序號": "", "id": f"0x{rva:06x}", "日文": s, "英文": en, "備註": ""})
    return rows


def messtr_rows(databin: str) -> list[dict]:
    b = Databin(databin).read(MESSTR_ITEM)
    rows = []
    for t, (off, recs) in enumerate(messtr_tables(b)):
        for i, rec in enumerate(recs):
            rid, fields = rec[0], rec[1:]
            s = [messtr_str(b, off, v) for v in fields]
            key = f"MES-{t:02d}-0x{rid & 0xFFFF:04x}"
            if any(r["鍵值"] == key for r in rows[-i - 1:] if i):
                key += f"#{i}"
            rows.append({"鍵值": key, "來源": MES_NAME, "類別": MES_CATS[t], "序號": str(i),
                         "id": f"0x{rid & 0xFFFF:04x}", "日文": s[1], "英文": s[0], "備註": ""})
    return rows


def story_rows(databin: str) -> list[dict]:
    db = Databin(databin)
    rows, seen = [], set()
    for n, kind in sorted(story.story_items(db).items()):
        b = db.read(n)
        for d in story.entries(b):
            if d["jp"] in seen:
                continue
            seen.add(d["jp"])
            rows.append({"鍵值": f"STY-{n:05d}-0x{d['start']:x}", "來源": f"databin {b[:7].decode()}",
                         "類別": kind, "序號": str(len(rows)), "id": str(n), "日文": d["jp"], "英文": d["en"],
                         "備註": ""})
    return rows


def messtr_tables(b: bytes) -> list[tuple[int, list[tuple]]]:
    ntab, tab_arr = struct.unpack_from("<I", b, 0x10)[0], struct.unpack_from("<I", b, 0x18)[0]
    out = []
    for c in range(ntab):
        t = struct.unpack_from("<I", b, tab_arr + 4 * c)[0]
        n = struct.unpack_from("<I", b, t + 4)[0] // 0x1C
        out.append((t, [struct.unpack_from("<7I", b, t + k * 0x1C) for k in range(n)]))
    return out


def messtr_str(b: bytes, t: int, v: int) -> str:
    return b[t + v:b.index(b"\0", t + v)].decode("utf-8") if v else ""


def ngb_dictionary() -> dict[str, tuple[str, str]]:
    d: dict[str, tuple[str, str]] = {}
    with open(os.path.join(NGB_DIR, "text_table.csv"), encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["日文"] and r["中文"] and r["狀態"] not in ("日文欄是英文", "參考"):
                d.setdefault(r["日文"], (r["中文"], f"NGB {r['鍵值']}（{r['狀態']}）"))
    with open(os.path.join(NGB_DIR, "glossary.csv"), encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["日文"] and r["中文"]:
                d.setdefault(r["日文"], (r["中文"], f"NGB 術語表（{r['狀態']}）"))
    return d


def read_table(path: str = TABLE) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_table(rows: list[dict], path: str = TABLE) -> None:
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def read_mt() -> dict[str, str]:
    if not os.path.exists(MT):
        return {}
    out = {}
    for line in open(MT, encoding="utf-8-sig"):
        line = line.rstrip("\n")
        if line and not line.startswith("#") and "\t" in line:
            ja, zh = line.split("\t", 1)
            if zh:
                out[unesc(ja)] = unesc(zh)
    return out


def extract(exe: str, databin: str) -> None:
    rows = exe_rows(exe) + messtr_rows(databin) + story_rows(databin)
    old = {r["鍵值"]: r for r in read_table()} if os.path.exists(TABLE) else {}
    legacy = {}
    if os.path.exists(LEGACY):  # earlier per-id translations (translation/ngs_gettext.tsv)
        with open(LEGACY, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                if r["zh"]:
                    legacy.setdefault(f"EXE-{r['id']}", unesc(r["zh"]))
    ngb, mt = ngb_dictionary(), read_mt()
    stat = {}
    for r in rows:
        src = display_text(r)
        r.update(measures(src, r["日文"], r["英文"]))
        o = old.get(r["鍵值"])
        if o and o["中文"]:
            r.update(中文=o["中文"], 狀態=o["狀態"], 備註=o["備註"] or r["備註"])
        elif NO_TRANSLATE.match(src) or not src.strip():
            r.update(中文="", 狀態="不翻")
        elif src in ngb:
            zh, how = ngb[src]
            r.update(中文=zh, 狀態="沿用NGB", 備註="；".join(x for x in (r["備註"], how) if x))
        elif r["鍵值"] in legacy and not legacy[r["鍵值"]].startswith("\u2605"):
            r.update(中文=legacy[r["鍵值"]], 狀態="機翻")
        elif src in mt and mt[src] == "=":
            r.update(中文="", 狀態="不翻")
        elif src in mt:
            r.update(中文=mt[src], 狀態="機翻")
        else:
            r.update(中文="", 狀態="待譯")
        stat[r["狀態"]] = stat.get(r["狀態"], 0) + 1
    write_table(rows)
    print(f"{len(rows)} rows -> {TABLE}  {stat}")


def todo() -> None:
    rows = read_table()
    seen, out = set(), []
    for r in rows:
        src = display_text(r)
        if r["狀態"] == "待譯" and src not in seen:
            seen.add(src)
            out.append((r["鍵值"], r["類別"], src, r["英文"] if src == r["日文"] else r["日文"]))
    os.makedirs(WORK, exist_ok=True)
    p = os.path.join(WORK, "mt_todo.tsv")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for k, c, ja, en in out:
            f.write(f"{k}\t{c}\t{esc(ja)}\t{esc(en)}\n")
    print(f"{len(out)} distinct texts -> {p}")


# ---------------------------------------------------------------- build
def build(databin: str | None = None) -> None:
    rows = read_table()
    os.makedirs(OUT_DLL, exist_ok=True)
    n_exe = n_ptr = 0
    with open(os.path.join(OUT_DLL, "text.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# NGS_TChinese text: id<TAB>text (GetText) / *RVA<TAB>text (pointer slot); tools/text_table.py build\n")
        for r in rows:
            if not r["中文"] or "#" in r["鍵值"]:
                continue
            warn_ctrl(r)
            if r["鍵值"].startswith("EXE-PTR-"):
                f.write(f"*{r['id']}\t{esc(r['中文'])}\n")
                n_ptr += 1
            elif r["鍵值"].startswith("EXE-"):
                f.write(f"{r['id']}\t{esc(r['中文'])}\n")
                n_exe += 1
    print(f"text.tsv: {n_exe} GetText + {n_ptr} pointer entries -> {OUT_DLL}")
    if databin:
        build_messtr(databin, {r["序號"] + "|" + r["類別"]: r["中文"] for r in rows
                               if r["來源"] == MES_NAME and r["中文"]})
        build_story(databin, {r["日文"]: r["中文"] for r in rows if r["鍵值"].startswith("STY-") and r["中文"]})


def build_story(databin: str, mapping: dict[str, str]) -> None:
    """Rewrite every story item (stry/btl/rtm) that contains a translated string -> build/mods/NNNNN.dat."""
    db = Databin(databin)
    os.makedirs(OUT_MODS, exist_ok=True)
    tot, nfile, errs = {}, 0, []
    for n in sorted(story.story_items(db)):
        old = db.read(n)
        new, st = story.patch(old, mapping)
        checks = st.pop("checks")
        for k, v in st.items():
            tot[k] = tot.get(k, 0) + v
        if new == old:
            continue
        errs += [f"{n:05d}: {e}" for e in story.verify(new, checks)]
        with open(os.path.join(OUT_MODS, f"{n:05d}.dat"), "wb") as f:
            f.write(new)
        nfile += 1
    for e in errs:
        print("error", e)
    print(f"story: {nfile} items -> {OUT_MODS}  {tot}")
    if errs:
        raise SystemExit(f"{len(errs)} story verify errors")


def warn_ctrl(r: dict) -> None:
    a, b = sorted(CTRL.findall(display_text(r))), sorted(CTRL.findall(r["中文"]))
    if a != b:
        print(f"warning {r['鍵值']}: control codes differ {a} -> {b}")


def build_messtr(databin: str, zh: dict[str, str]) -> None:
    """Rebuild MESSTR with the JA strings replaced. Layout as the original: header 0x20, count array 0x20 (filled
    by the game), table-offset array 0x40, tables 0x20-aligned; records then 4-aligned strings, and the first
    record's EN string first (the game derives the record count from that offset)."""
    b = Databin(databin).read(MESSTR_ITEM)
    tabs = messtr_tables(b)
    ntab = len(tabs)
    tab_arr = struct.unpack_from("<I", b, 0x18)[0]
    out = bytearray(b[:tabs[0][0]])
    replaced = 0
    for t, (off, recs) in enumerate(tabs):
        while len(out) % 0x20:
            out.append(0)
        start = len(out)
        struct.pack_into("<I", out, tab_arr + 4 * t, start)
        n = len(recs)
        body = bytearray(n * 0x1C)
        strings = bytearray()
        pool: dict[bytes, int] = {}

        def put(s: bytes) -> int:
            if s in pool:
                return pool[s]
            pos = len(body) + len(strings)
            strings.extend(s + b"\0")
            while (len(body) + len(strings)) % 4:
                strings.append(0)
            pool[s] = pos
            return pos

        order = [(0, 1)] + [(k, f) for k in range(n) for f in range(1, 7) if (k, f) != (0, 1)]
        new = [list(r) for r in recs]
        for k, f in order:
            v = recs[k][f]
            if not v:
                continue
            s = messtr_str(b, off, v).encode()
            if f == 2:
                z = zh.get(f"{k}|{MES_CATS[t]}")
                if z:
                    s = z.encode()
                    replaced += 1
            new[k][f] = put(s)
        for k in range(n):
            struct.pack_into("<7I", body, k * 0x1C, *new[k])
        assert new[0][1] // 0x1C == n, f"table {t}: count check failed"
        out += body + strings
    while len(out) % 0x20:
        out.append(0)
    struct.pack_into("<I", out, 0x0C, len(out))  # header (incl. the zero area at 0x20) is copied from the original
    os.makedirs(OUT_MODS, exist_ok=True)
    p = os.path.join(OUT_MODS, f"{MESSTR_ITEM:05d}.dat")
    open(p, "wb").write(out)
    print(f"MESSTR: {replaced} JA strings replaced, {len(out)} bytes -> {p}")


# ---------------------------------------------------------------- workbook
XLSX = os.path.join(ROOT, "translation", "ngs_zh_tw_translation.xlsx")
NOTES = [
    "說明",
    "翻譯稿：NINJA GAIDEN SIGMA.exe 的 GetText 文字表（EXE-）、exe 內其他日文字串指標（EXE-PTR-：招式表、PC 版系統訊息等）"
    "與 databin 2784 MESSTR（MES-）的全部字串，一列一筆。只填「中文」欄，其他欄位不要改。",
    "中文顯示在日文模式（遊戲文字語言設為日文）。日文、英文欄保留原始資料順序：分類「8 任務模式」「10 街機操作說明」"
    "「11 生存模式」的英日指標是對調的，日文模式顯示的是「英文」欄那一格，備註欄有標示，翻譯請以那一格為準。",
    "狀態：沿用NGB＝日文與 NGB 中文化完全相同，直接套用其譯文（備註記錄 NGB 鍵值與原狀態）；"
    "機翻＝新字串的自動翻譯，待人工判斷；不翻＝空字串、開發用佔位字串、純控制碼或保留原文的專有名詞。",
    "中文上限_每行字數／行數：日文模式顯示的是日文時＝日文最長一行的寬度與行數；是英文時＝英文最長一行 ÷ 2。中文每字算 1 格。",
    "日文寬度：全形字 1、半形字 0.5；按鍵圖示 @BX／@BA 等算 1、%d 算 1、@-1 算 0（排版控制）。",
    "XBE原地上限位元組：沿用 NGB 格式的欄位。NGS 由 DLL 換指標、MESSTR 整檔重建，不受原字串長度限制，所以留空。",
    "控制碼要原樣保留：\\n 換行、@BX/@BA/@BB/@BY/@BD/@BC 等按鍵圖示、@b 開頭的小按鍵圖示、@c7/@c0 顏色、%d。",
    "字型：中文字形以思源黑體繁中 Bold 重繪日文漢字字型（slot 36，2048 字），整份譯文用到的漢字要放得進字型。",
    "術語表：沿用 NGB 中文化的術語表（translation/ngb_reference/glossary.csv）。",
    "主檔是 translation/text_table.csv。改完本工作簿後執行 tools/text_table.py import-xlsx 把中文／狀態／備註寫回 CSV，"
    "再執行 build 產生 DLL 的 text.tsv 與 mods\\02784.dat。",
]


def officecli(*args: str) -> None:
    import subprocess

    r = subprocess.run(["officecli", *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"officecli {' '.join(args[:2])} failed: {r.stdout}{r.stderr}")


def xlsx() -> None:
    os.makedirs(WORK, exist_ok=True)
    notes = os.path.join(WORK, "notes.csv")
    with open(notes, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([[n] for n in NOTES])
    officecli("close", XLSX) if os.path.exists(XLSX) else None
    if os.path.exists(XLSX):
        os.remove(XLSX)
    officecli("create", XLSX)
    officecli("set", XLSX, "/Sheet1", "--prop", "name=翻譯稿")
    officecli("import", XLSX, "/翻譯稿", TABLE, "--header")
    officecli("add", XLSX, "/", "--type", "sheet", "--prop", "name=術語表")
    officecli("import", XLSX, "/術語表", os.path.join(NGB_DIR, "glossary.csv"), "--header")
    officecli("add", XLSX, "/", "--type", "sheet", "--prop", "name=說明")
    officecli("import", XLSX, "/說明", notes)
    officecli("close", XLSX)
    officecli("validate", XLSX)
    print(f"workbook -> {XLSX}")


def import_xlsx() -> None:
    """Write 中文/狀態/備註 edited in the workbook back to text_table.csv (matched by 鍵值)."""
    from openpyxl import load_workbook

    ws = load_workbook(XLSX, read_only=True)["翻譯稿"]
    it = ws.iter_rows(values_only=True)
    head = list(next(it))
    edited = {r[0]: tuple(r) + (None,) * (len(head) - len(r)) for r in it if r and r[0]}  # rows lose trailing blanks
    rows, n = read_table(), 0
    ws_chars = " \n"
    for r in rows:
        e = edited.get(r["鍵值"])
        if not e:
            continue
        for col in ("中文", "狀態", "備註"):
            v = e[head.index(col)]
            v = "" if v is None else str(v)
            old = r[col]
            if col == "中文" and old and v:
                # Spreadsheet editing tends to trim leading/trailing spaces and line breaks, which are layout
                # (button bar indent, blank first line of the lore books, trailing \n of dialogs): keep the old ones.
                lead = old[:len(old) - len(old.lstrip(ws_chars))]
                trail = old[len(old.rstrip(ws_chars)):]
                if v.strip(ws_chars) == old.strip(ws_chars):
                    v = old
                else:
                    if v == v.lstrip(ws_chars):
                        v = lead + v
                    if v == v.rstrip(ws_chars):
                        v = v + trail
            if v != r[col]:
                r[col] = v
                n += 1
    write_table(rows)
    print(f"{n} cells updated -> {TABLE}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "extract" and len(args) == 2:
        extract(*args)
    elif cmd == "build":
        build(*args)
    elif cmd == "todo":
        todo()
    elif cmd == "xlsx":
        xlsx()
    elif cmd == "import-xlsx":
        import_xlsx()
    else:
        raise SystemExit(__doc__)
