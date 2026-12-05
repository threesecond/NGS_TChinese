"""databin 劇情文字：stry_dat（場景互動）、btl_dat（任務模式場景文字）、rtm_dat（即時演算過場字幕）。

格式（2026-12-04 分析；與 NGB 的 .sty／.rtm 同構，但字串是 UTF-8）：
  共通檔頭：0x00 魔術字（8 bytes）、0x0c 檔案大小、0x10 區段數 n、0x20 起 n 個 uint32 區段位移。
  stry_dat／btl_dat：文字是多語區塊 `日文\\x0c英文\\x0c法\\x0c德\\x0c義\\x0c西\\0`（少數 2 或 7 段），
      16 位元組對齊、後面補 0。腳本以 `0x82000120 <位移>` 等指令引用（位移相對區段 0），
      但不少區塊找不到直接引用，所以一律原地改寫：中文區塊放進「原區塊＋對齊補 0」的空間。
      放不下時：若找得到引用就把整個區塊搬到檔尾並改指標；否則捨棄法德義西（保留英文）。
  rtm_dat：字幕事件 `21 00 00 00 1f 00 00 00 <rel u32> <float 1.0> <float 1.0> <is_jp u32>`，
      字串在「最後一個區段 + rel」。日文事件 is_jp = 1。放不下的中文寫到檔尾並改 rel。
  檔案變長時更新 0x0c 檔案大小。輸出 build/mods\\NNNNN.dat（未壓縮整個項目），打包時壓成 data\\NNNNN.z。

項目清單（掃全部 databin 檔頭）快取在 extracted/story_items.json。
"""
import json
import os
import re
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(__file__))
from databin import DATA_BASE, Databin  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "extracted", "story_items.json")
KINDS = {b"stry_dat": "場景互動", b"btl_dat\0": "任務場景文字", b"rtm_dat\0": "過場字幕"}
RTM_EVENT = b"\x21\x00\x00\x00\x1f\x00\x00\x00"
JPC = re.compile(r"[ぁ-ヺ一-鿿]")


def story_items(db: Databin) -> dict[int, str]:
    """{項目編號: 類別}；只含真的有日文字串的項目。"""
    if os.path.exists(CACHE):
        return {int(k): v for k, v in json.load(open(CACHE, encoding="utf-8")).items()}
    out = {}
    for n in range(db.count - 1):
        off, usize, csize = db.record(n)
        db.f.seek(DATA_BASE + off)
        head = zlib.decompressobj().decompress(db.f.read(min(csize, 8192)), 16)
        kind = next((v for k, v in KINDS.items() if head.startswith(k)), None)
        if kind and entries(db.read(n)):
            out[n] = kind
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(out, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return out


def _sections(b: bytes) -> list[int]:
    n = struct.unpack_from("<I", b, 0x10)[0]
    if not 0 < n <= 64 or 0x20 + 4 * n > len(b):
        return []  # 少數同魔術字但檔頭不同的項目（如大端序），不處理
    return list(struct.unpack_from(f"<{n}I", b, 0x20))


def _jp(raw: bytes) -> str | None:
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not JPC.search(s) or any(ord(c) < 0x20 and c not in "\n\t" for c in s):
        return None
    return s


def entries(b: bytes) -> list[dict]:
    """回傳 [{start, end, room, jp, en, parts|ev}]。stry/btl 每個區塊一筆；rtm 每個不同字串位址一筆（ev = 引用它的事件）。"""
    if not _sections(b):
        return []
    if b.startswith(b"rtm_dat"):
        return _rtm_entries(b)
    if b.startswith((b"stry_dat", b"btl_dat")):
        return _block_entries(b)
    return []


def _block_entries(b: bytes) -> list[dict]:
    base = _sections(b)[0]
    out = []
    for m in re.finditer(rb"[^\0]*\x0c[^\0]*\0", b[base:]):
        s, e = base + m.start(), base + m.end() - 1
        parts = b[s:e].split(b"\x0c")
        jp = _jp(parts[0])
        if jp is None or len(parts) not in (2, 6, 7):
            continue
        room = e + 1
        lim = (room + 15) // 16 * 16
        while room < min(lim, len(b)) and b[room] == 0:
            room += 1
        en = parts[1].decode("utf-8", "replace")
        out.append({"start": s, "end": e, "room": room, "jp": jp, "en": en, "parts": parts})
    return out


def _rtm_entries(b: bytes) -> list[dict]:
    secs = _sections(b)
    sb = secs[-1]
    by_addr: dict[int, dict] = {}
    en_by_tag = {}
    p = sb
    while (p := b.find(RTM_EVENT, p)) != -1:
        if p % 4 == 0 and p + 24 <= len(b):
            rel, sx, sy, is_jp = struct.unpack_from("<IffI", b, p + 8)
            a = sb + rel
            if abs(sx - 1) < 0.01 and abs(sy - 1) < 0.01 and sb <= a < len(b):
                e = b.find(b"\0", a)
                if is_jp == 1:
                    jp = _jp(b[a:e])
                    if jp is not None:
                        d = by_addr.setdefault(a, {"start": a, "end": e, "room": e, "jp": jp, "en": "", "ev": []})
                        d["ev"].append(p)
                        d.setdefault("_prev_en", en_by_tag.get("last"))
                elif struct.unpack_from("<H", b, p - 14)[0] in (0x13, 0x47):
                    en_by_tag["last"] = b[a:e].decode("utf-8", "replace")
        p += 4
    out = sorted(by_addr.values(), key=lambda d: d["start"])
    for d in out:  # 英文：日文事件之前最近的英文字幕（同一句話的英文版），僅供參考
        d["en"] = d.pop("_prev_en") or ""
    return out


def patch(b: bytes, mapping: dict[str, str]) -> tuple[bytes, dict]:
    """把日文換成中文（mapping: 日文 -> 中文）。回傳 (新檔, 統計)。"""
    buf = bytearray(b)
    st = {"inplace": 0, "moved": 0, "dropped_euro": 0, "skipped": 0}
    checks = []  # (讀取方式, 位置, 期望中文)：verify 用
    ents = entries(b)
    if b.startswith(b"rtm_dat"):
        sb = _sections(b)[-1]
        for d in ents:
            zh = mapping.get(d["jp"])
            if not zh:
                continue
            zb = zh.encode("utf-8")
            if len(zb) <= d["end"] - d["start"]:
                buf[d["start"]:d["end"]] = zb + b"\0" * (d["end"] - d["start"] - len(zb))
                st["inplace"] += 1
                checks += [("rtm", ev, zh) for ev in d["ev"]]
            else:
                while len(buf) % 4:
                    buf.append(0)
                new = len(buf)
                buf += zb + b"\0"
                for ev in d["ev"]:
                    struct.pack_into("<I", buf, ev + 8, new - sb)
                st["moved"] += 1
                checks += [("rtm", ev, zh) for ev in d["ev"]]
    else:
        base = _sections(b)[0]
        refs: dict[int, list[int]] = {}
        for p in range(base + 4, len(b) - 4, 4):
            if b[p - 1] == 0x82 and b[p - 4:p - 2] != b"\0\0":
                refs.setdefault(struct.unpack_from("<I", b, p)[0], []).append(p)
        for d in ents:
            zh = mapping.get(d["jp"])
            if not zh:
                continue
            parts = d["parts"]
            zb = zh.encode("utf-8")
            room = d["room"] - d["start"]
            blk = zb + b"\x0c" + b"\x0c".join(parts[1:])
            r = refs.get(d["start"] - base, [])
            if len(blk) <= room:
                st["inplace"] += 1
            elif r:
                while len(buf) % 16:
                    buf.append(0)
                new = len(buf)
                buf += blk + b"\0"
                for p in r:
                    struct.pack_into("<I", buf, p, new - base)
                    checks.append(("ref", p, zh))
                blk = b""  # 原位置保留日文（已不再被引用）
                st["moved"] += 1
            else:
                blk = zb + b"\x0c" + parts[1] + b"\x0c" * (len(parts) - 2)
                if len(blk) > room:
                    st["skipped"] += 1
                    continue
                st["dropped_euro"] += 1
            if blk:
                buf[d["start"]:d["room"]] = blk + b"\0" * (room - len(blk))
                checks.append(("blk", d["start"], zh))
    if len(buf) != len(b):
        struct.pack_into("<I", buf, 0x0C, len(buf))
    st["checks"] = checks
    return bytes(buf), st


def verify(new: bytes, checks: list) -> list[str]:
    """依 patch 記錄的驗證點從新檔讀回字串，比對中文。回傳錯誤訊息。"""
    errs = []
    secs = _sections(new)
    for how, pos, zh in checks:
        if how == "rtm":
            a = secs[-1] + struct.unpack_from("<I", new, pos + 8)[0]
        elif how == "ref":
            a = secs[0] + struct.unpack_from("<I", new, pos)[0]
        else:
            a = pos
        e = min(x for x in (new.find(b"\0", a), new.find(b"\x0c", a)) if x != -1)
        got = new[a:e].decode("utf-8", "replace")
        if got != zh:
            errs.append(f"{how} {pos:#x}: {got[:20]!r} != {zh[:20]!r}")
    return errs
