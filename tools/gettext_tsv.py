"""exe GetText table translations: build the translation table, and produce text.tsv for the DLL.

GetText tables (2026-12-04, see AGENTS.md): .data RVA 0xb9db00 = uint64[12] table VAs,
RVA 0xb7b3e8 = uint16[12] counts; records uint64[7] = {id, EN, JA, FR, DE, IT, ES}.
The DLL (dll/ngs_tchinese.c) replaces the JA strings, so play with the game language set to Japanese.

Usage:
  uv run --with pefile python tools/gettext_tsv.py seed  <exe> [translation/ngs_gettext.tsv]
      Write the translation table (one row per record). zh is pre-filled from the NGB dictionary by exact
      Japanese match. If the file already exists, its zh / status / note columns are kept (merge).
  uv run python tools/gettext_tsv.py build [translation/ngs_gettext.tsv] [build/NGS_TChinese]
      Write text.tsv (rows with zh only) for the DLL, and check that control codes match the Japanese.

Translation table columns (UTF-8 TSV; newlines and tabs written as \\n \\t, backslash as \\\\):
  id  cat  index  en  ja  zh  status  note
"""
import csv
import os
import re
import struct
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_TSV = os.path.join(ROOT, "translation", "ngs_gettext.tsv")
DEFAULT_OUT = os.path.join(ROOT, "build", "NGS_TChinese")
NGB_TABLE = os.path.join(ROOT, "translation", "ngb_reference", "text_table.csv")

RVA_TABLE_PTRS = 0xB9DB00
RVA_TABLE_COUNTS = 0xB7B3E8
NUM_CATS = 12
FIELDS = ["id", "cat", "index", "en", "ja", "zh", "status", "note"]
CTRL = re.compile(r"@B[A-Z]")
# In these tables the EN and JA columns are swapped (column 1 holds Japanese, column 2 English; FR..ES are normal).
# Japanese mode shows column 1 for them (confirmed in NINJA GAIDEN Black, which has the same table layout).
# The translation table stores them un-swapped; the DLL writes a plain "id" to the column Japanese mode shows.
SWAPPED_CATS = {8, 10, 11}


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\t", "\\t").replace("\r", "").replace("\n", "\\n")


def unesc(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def read_tsv(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    for r in rows:
        for k in FIELDS:
            r[k] = unesc(r.get(k) or "")
    return rows


def write_tsv(path: str, rows: list[dict]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(FIELDS) + "\n")
        for r in rows:
            f.write("\t".join(esc(str(r.get(k, ""))) for k in FIELDS) + "\n")


def gettext_records(exe: str) -> list[dict]:
    import pefile

    pe = pefile.PE(exe, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    data = bytes(pe.__data__)

    def at(va_or_rva: int, size: int, is_rva=False) -> bytes:
        rva = va_or_rva if is_rva else va_or_rva - base
        off = pe.get_offset_from_rva(rva)
        return data[off : off + size]

    def cstr(va: int) -> str:
        off = pe.get_offset_from_rva(va - base)
        return data[off : data.index(b"\0", off)].decode("utf-8")

    tables = struct.unpack("<12Q", at(RVA_TABLE_PTRS, 96, True))
    counts = struct.unpack("<12H", at(RVA_TABLE_COUNTS, 24, True))
    rows = []
    for c in range(NUM_CATS):
        for i in range(counts[c]):
            rid, en, ja, *_ = struct.unpack("<7Q", at(tables[c] + i * 56, 56))
            if c in SWAPPED_CATS:
                en, ja = ja, en
            rows.append({"id": f"0x{rid:05x}", "cat": c, "index": i, "en": cstr(en), "ja": cstr(ja)})
    return rows


def ngb_dictionary() -> dict[str, str]:
    """NGB Japanese -> Chinese (rows that have Chinese). For duplicate Japanese, the first row wins."""
    d: dict[str, str] = {}
    with open(NGB_TABLE, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            ja, zh = r["日文"], r["中文"]
            if ja and zh and r["狀態"] != "日文欄是英文":
                d.setdefault(ja, zh)
    return d


def seed(exe: str, path: str = DEFAULT_TSV) -> None:
    rows = gettext_records(exe)
    old = {r["id"]: r for r in read_tsv(path)} if os.path.exists(path) else {}
    ngb = ngb_dictionary()
    kept = filled = 0
    for r in rows:
        o = old.get(r["id"])
        if o and o["zh"]:
            r.update(zh=o["zh"], status=o["status"], note=o["note"])
            kept += 1
        elif r["ja"] in ngb:
            r.update(zh=ngb[r["ja"]], status="NGB", note="")
            filled += 1
        else:
            r.update(zh="", status="", note=o["note"] if o else "")
    seen = set()
    for r in rows:  # GetText searches linearly: only the first record of a duplicated id is ever returned
        if r["id"] in seen and not r["note"]:
            r["note"] = "重複 id：GetText 只會回傳前一筆，此筆不會顯示"
        seen.add(r["id"])
    write_tsv(path, rows)
    print(f"{len(rows)} records -> {path}  (kept {kept}, filled from NGB {filled}, empty {len(rows) - kept - filled})")


def build(path: str = DEFAULT_TSV, outdir: str = DEFAULT_OUT) -> None:
    rows, seen = [], set()
    for r in read_tsv(path):  # first record of a duplicated id only (the one GetText returns)
        if r["zh"] and r["id"] not in seen:
            rows.append(r)
        seen.add(r["id"])
    warn = 0
    for r in rows:
        if Counter(CTRL.findall(r["ja"])) != Counter(CTRL.findall(r["zh"])):
            print(f"warning {r['id']}: control codes differ  ja={CTRL.findall(r['ja'])} zh={CTRL.findall(r['zh'])}")
            warn += 1
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "text.tsv")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("# NGS_TChinese GetText replacements: id<TAB>text  (generated by tools/gettext_tsv.py build)\n")
        for r in rows:
            f.write(f"{r['id']}\t{esc(r['zh'])}\n")
    print(f"{len(rows)} entries -> {out}  ({warn} warnings)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "seed" and args:
        seed(*args)
    elif cmd == "build":
        build(*args)
    else:
        raise SystemExit(__doc__)
