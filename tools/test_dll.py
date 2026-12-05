"""Offline check of dll/build/dinput8.dll without starting the game.

Maps a copy of the exe as an image (LoadLibraryExW + DONT_RESOLVE_DLL_REFERENCES: relocated, nothing in it
runs), calls the DLL's NGS_TChinese_SelfTest on it, then reads the GetText tables and font slot 36 charset
back through the relocated pointers and compares them with text.tsv / charset36.txt.

Usage (64-bit Python, Windows):
  uv run python tools/test_dll.py <exe> <test dir>
The test dir gets dinput8.dll, a copy of the exe, and NGS_TChinese\\ (text.tsv from build/NGS_TChinese,
plus charset36.txt from build/NGS_TChinese, or the original slot 36 charset reversed when that does not exist).
Writes nothing to the game folder.
"""
import ctypes
import os
import shutil
import struct
import sys
from ctypes import wintypes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(__file__))
from gettext_tsv import unesc  # noqa: E402

RVA_TABLE_PTRS, RVA_TABLE_COUNTS, RVA_CHARSET36 = 0xB9DB00, 0xB7B3E8, 0xB7B610
DONT_RESOLVE_DLL_REFERENCES = 0x1
JA_COL = [2, 2, 2, 2, 2, 2, 2, 2, 1, 2, 1, 1]  # column Japanese mode shows (= kJaCol in the DLL)


def main(exe: str, tdir: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    data = os.path.join(tdir, "NGS_TChinese")
    os.makedirs(data, exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "dll", "build", "dinput8.dll"), tdir)
    shutil.copy2(os.path.join(ROOT, "build", "NGS_TChinese", "text.tsv"), data)
    exe_copy = os.path.join(tdir, "ngs_copy.exe")
    if not os.path.exists(exe_copy) or os.path.getsize(exe_copy) != os.path.getsize(exe):
        shutil.copy2(exe, exe_copy)

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.LoadLibraryExW.restype = wintypes.HMODULE
    k32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
    base = k32.LoadLibraryExW(exe_copy, None, DONT_RESOLVE_DLL_REFERENCES)
    if not base:
        raise SystemExit(f"LoadLibraryExW failed: {ctypes.get_last_error()}")
    print(f"exe image mapped at 0x{base:x}")

    def mem(addr: int, n: int) -> bytes:
        return ctypes.string_at(addr, n)

    def cstr(addr: int) -> str:
        return ctypes.string_at(addr).decode("utf-8")

    orig_cs = mem(base + RVA_CHARSET36, 6144).decode("utf-8")
    real_cs = os.path.join(ROOT, "build", "NGS_TChinese", "charset36.txt")
    if os.path.exists(real_cs):  # font_build.py 的產物；沒有時用原字集反轉測試
        test_cs = open(real_cs, encoding="utf-8").read().replace("\n", "")
    else:
        test_cs = orig_cs[::-1]
    with open(os.path.join(data, "charset36.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(test_cs[i : i + 16] for i in range(0, 2048, 16)) + "\n")

    tables = struct.unpack("<12Q", mem(base + RVA_TABLE_PTRS, 96))
    counts = struct.unpack("<12H", mem(base + RVA_TABLE_COUNTS, 24))
    pe_off = struct.unpack("<I", mem(base + 0x3C, 4))[0]
    size_of_image = struct.unpack("<I", mem(base + pe_off + 24 + 56, 4))[0]
    assert all(base <= t < base + size_of_image for t in tables), "table pointers not relocated"
    before = {}
    for c in range(12):
        for i in range(counts[c]):
            rec = struct.unpack("<7Q", mem(tables[c] + i * 56, 56))
            before[c, i] = {1: cstr(rec[1]), 2: cstr(rec[2])}

    want, slots = {}, {}
    for line in open(os.path.join(data, "text.tsv"), encoding="utf-8"):
        line = line.rstrip("\n")
        if line and not line.startswith("#"):
            k, v = line.split("\t", 1)
            if k.startswith("*"):
                slots[int(k[1:], 16)] = unesc(v)
                continue
            k, _, col = k.partition("@")
            want[int(k, 16), int(col or 0)] = unesc(v)  # col 0 = column Japanese mode shows

    # Loading the DLL runs its DllMain against python.exe: it must log an exe mismatch and patch nothing.
    dll = ctypes.WinDLL(os.path.join(tdir, "dinput8.dll"))
    dll.NGS_TChinese_SelfTest.restype = ctypes.c_int
    dll.NGS_TChinese_SelfTest.argtypes = [ctypes.c_void_p, ctypes.c_int]
    assert hasattr(dll, "DirectInput8Create")
    ok = dll.NGS_TChinese_SelfTest(base, 1)
    print("SelfTest returned", ok)

    bad = replaced = marked = 0
    for c in range(12):
        for i in range(counts[c]):
            rec = struct.unpack("<7Q", mem(tables[c] + i * 56, 56))
            rid, j = rec[0], JA_COL[c]
            o = 3 - j  # the other of columns 1/2 must stay untouched
            checks = [(cstr(rec[j]), want[rid, 0] if (rid, 0) in want else "★" + before[c, i][j]),
                      (cstr(rec[o]), before[c, i][o])]
            for s, exp in checks:
                if s != exp:
                    bad += 1
                    if bad <= 5:
                        print(f"MISMATCH 0x{rid:05x}: {s!r} != {exp!r}")
            replaced += (rid, 0) in want
            marked += (rid, 0) not in want
    slot_bad = 0
    for rva, exp in slots.items():
        got = cstr(struct.unpack("<Q", mem(base + rva, 8))[0])
        if got != exp:
            slot_bad += 1
            if slot_bad <= 5:
                print(f"SLOT MISMATCH 0x{rva:06x}: {got[:30]!r} != {exp[:30]!r}")
    bad += slot_bad
    cs_ok = mem(base + RVA_CHARSET36, 6145) == test_cs.encode("utf-8") + b"\0"
    print(f"text: {replaced} replaced, {marked} marked; {len(slots) - slot_bad}/{len(slots)} pointer slots; "
          f"{bad} mismatches; charset36 replaced: {cs_ok}")
    for name in ("ngs_tchinese.log", "ngs_tchinese_selftest.log"):
        print(f"--- {name}")
        print(open(os.path.join(data, name), encoding="utf-8").read().strip())
    if bad or not ok or not cs_ok:
        raise SystemExit("FAILED")
    print("PASS")


if __name__ == "__main__":
    main(*sys.argv[1:3])
