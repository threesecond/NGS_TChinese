"""NGS 繁體中文化發布包打包工具（純差異補丁格式 NGSP v1）。

原理：
  build/mods/NNNNN.dat（中文化成品）逐一與原版 databin 的同編號項目比對，只保留異動位元組
  產生 NGSP v1 + gzip 差異補丁（不含任何原版遊戲資料），自驗套回後 SHA-256 一致，
  再與本專案自製檔案（dinput8.dll、text.tsv、charset36.txt、ini）、安裝／移除腳本、授權打包成 ZIP。
  玩家安裝時由 install.ps1 讀取自己的 databin，套用補丁並壓縮成 NGS_TChinese\\data\\NNNNN.z（NGSZ 格式），
  由 dinput8.dll 在檔案 I/O 層取代 databin 項目（不需要 NgLoader，不使用 mods\\）。

NGSZ：4B 'NGSZ' | u32 原始大小 | zlib 串流（遊戲以 zlib 1.2.3 解壓，必須真的壓縮：讀取緩衝區來自遊戲記憶體池）。

NGSP v1（little-endian）：
  4B 'NGSP' | u32 version=1 | u32 orig_size | u32 new_size | u32 run_count
  重複 run_count 次：u32 offset | u32 length | <length bytes>
  套用：輸出 = 原檔前 min(orig_size, new_size) bytes（不足補 0）至 new_size，再依序寫入各段。

用法（內部開發，先完成 build/ 與 dll/build/ 的建置）：
  uv run --with numpy python tools/build_release.py --version 1.0 [--databin <databin 路徑>]
輸出 release/NGS_TChinese_v<版本>.zip 與 .sha256.txt（GitHub 版，差異補丁）。
  uv run --with numpy python tools/build_release.py --version 1.0 --nexus
輸出 release/NGS_TChinese_Nexus_v<版本>.zip（Nexus 版，完整資料 data\\NNNNN.z，解壓到遊戲資料夾即可；說明檔 nexus/README.txt）。
"""
import argparse
import datetime
import gzip
import hashlib
import json
import os
import struct
import sys
import zipfile
import zlib

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from databin import Databin  # noqa: E402

DEFAULT_GAME = r"D:\SteamLibrary\steamapps\common\[NINJA GAIDEN Master Collection] NINJA GAIDEN Σ"
KIT_DIR = os.path.join(ROOT, "release_kit")
RELEASE_DIR = os.path.join(ROOT, "release")
BUILD_MODS = os.path.join(ROOT, "build", "mods")

# (來源, 發布包內路徑, 安裝到遊戲目錄的相對路徑)
OWN_FILES = [
    (os.path.join(ROOT, "dll", "build", "dinput8.dll"), "files/dinput8.dll", "dinput8.dll"),
    (os.path.join(ROOT, "build", "NGS_TChinese", "text.tsv"), "files/NGS_TChinese/text.tsv", r"NGS_TChinese\text.tsv"),
    (os.path.join(ROOT, "build", "NGS_TChinese", "charset36.txt"), "files/NGS_TChinese/charset36.txt",
     r"NGS_TChinese\charset36.txt"),
    (os.path.join(ROOT, "dll", "ngs_tchinese.ini"), "files/NGS_TChinese/ngs_tchinese.ini", r"NGS_TChinese\ngs_tchinese.ini"),
]
LICENSES = [
    (os.path.join(ROOT, "LICENSE"), "licenses/LICENSE.txt"),
    (os.path.join(ROOT, "fonts", "OFL.txt"), "licenses/FONTS_OFL_1.1.txt"),
]

# 支援的 exe 版本（與 dll/ngs_tchinese.c 的 kBuilds 一致），安裝程式只用來提示
EXE_BUILDS = [
    dict(timestamp=0x62EB2467, size_of_image=0x461E000),  # Steam 官方版（SteamStub DRM）
    dict(timestamp=0x62EB23FE, size_of_image=0x45EB000),  # 部分 mod（如 NGBR）附的無 DRM 版
]


def item_kind(item: int) -> str:
    """安裝程式校驗失敗時顯示的分類。"""
    if item == 2771:
        return "字型"
    if item in (2773, 2777):
        return "介面圖片"
    if item == 2784:
        return "資源文字"
    if 4879 <= item <= 5087:
        return "地圖"
    return "劇情文字"


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_ngsp(orig: bytes, new: bytes) -> tuple[bytes, int, int]:
    n = min(len(orig), len(new))
    a = np.frombuffer(orig, np.uint8, n)
    b = np.frombuffer(new, np.uint8, n)
    d = np.concatenate(([False], a != b, [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(d))
    starts, ends = edges[0::2], edges[1::2]
    runs = list(zip(starts.tolist(), ends.tolist()))
    if len(new) > len(orig):
        if runs and runs[-1][1] == n:
            runs[-1] = (runs[-1][0], len(new))
        else:
            runs.append((n, len(new)))
    out = [b"NGSP", struct.pack("<IIII", 1, len(orig), len(new), len(runs))]
    changed = 0
    for s, e in runs:
        out.append(struct.pack("<II", s, e - s))
        out.append(new[s:e])
        changed += e - s
    return b"".join(out), len(runs), changed


def apply_ngsp(orig: bytes, patch: bytes) -> bytes:
    assert patch[:4] == b"NGSP"
    ver, osize, nsize, cnt = struct.unpack_from("<IIII", patch, 4)
    assert ver == 1 and osize == len(orig)
    out = bytearray(nsize)
    k = min(osize, nsize)
    out[:k] = orig[:k]
    p = 20
    for _ in range(cnt):
        off, ln = struct.unpack_from("<II", patch, p)
        p += 8
        out[off:off + ln] = patch[p:p + ln]
        p += ln
    assert p == len(patch)
    return bytes(out)


def norm_text(path: str, data: bytes) -> bytes:
    """.ps1：UTF-8 BOM + CRLF；.bat／.txt／.md：CRLF（Windows 使用者用記事本開）。"""
    low = path.lower()
    if low.endswith((".ps1", ".bat", ".txt", ".md", ".ini")):
        t = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\n", "\r\n")
        data = t.encode("utf-8")
        if low.endswith(".ps1"):
            data = b"\xef\xbb\xbf" + data
    return data


def zadd(zf: zipfile.ZipFile, arc: str, data: bytes) -> None:
    zi = zipfile.ZipInfo(arc, datetime.datetime.now().timetuple()[:6])
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o100644 << 16
    zf.writestr(zi, data, compresslevel=9)


def ngsz(data: bytes) -> bytes:
    """dinput8.dll 讀取的 NGS_TChinese\\data\\NNNNN.z。"""
    return b"NGSZ" + struct.pack("<I", len(data)) + zlib.compress(data, 9)


def data_dest(fn: str) -> str:
    """build/mods 的 NNNNN.dat -> 遊戲目錄相對路徑。"""
    return rf"NGS_TChinese\data\{fn[:5]}.z"


def build_nexus(version: str, mods: list[str]) -> None:
    """Nexus 版：直接收完整資料（NGSZ，不用補丁）。ZIP 根目錄 = 遊戲資料夾，可手動解壓或用 Vortex 部署。"""
    pkg = f"NGS_TChinese_Nexus_v{version}"
    zip_path = os.path.join(RELEASE_DIR, pkg + ".zip")
    files = []
    with zipfile.ZipFile(zip_path + ".tmp", "w") as zf:
        for src, _arc, dst in OWN_FILES:
            arc = dst.replace("\\", "/")
            data = open(src, "rb").read()
            zadd(zf, arc, norm_text(arc, data) if arc.endswith(".ini") else data)
            files.append(dst)
        for i, fn in enumerate(mods, 1):
            zf.writestr(zipfile.ZipInfo(data_dest(fn).replace("\\", "/"), datetime.datetime.now().timetuple()[:6]),
                        ngsz(open(os.path.join(BUILD_MODS, fn), "rb").read()))  # 已是 zlib，ZIP 內不再壓縮
            if i % 50 == 0 or i == len(mods):
                print(f"  壓縮 {i}/{len(mods)}")
        for src, arc in LICENSES:
            zadd(zf, f"NGS_TChinese/{arc}", norm_text(arc, open(src, "rb").read()))
        zadd(zf, "NGS_TChinese/README.txt", norm_text("README.txt", open(os.path.join(ROOT, "nexus", "README.txt"), "rb").read()))
    os.replace(zip_path + ".tmp", zip_path)
    zsha = sha256(open(zip_path, "rb").read())
    with open(zip_path + ".sha256.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{zsha}  {pkg}.zip\n")
    print(f"Nexus 版：{len(mods)} 個資料檔 + {len(OWN_FILES)} 個檔案 -> {zip_path}"
          f"（{os.path.getsize(zip_path) / 1048576:.1f} MB）SHA-256 {zsha}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", default="1.0")
    ap.add_argument("--databin", default=os.path.join(os.environ.get("NGS_GAME_DIR", DEFAULT_GAME), "databin", "databin"))
    ap.add_argument("--nexus", action="store_true", help="改打包 Nexus 版（完整 .dat，不用補丁）")
    a = ap.parse_args()

    if a.nexus:
        mods = sorted(f for f in os.listdir(BUILD_MODS) if f.endswith(".dat"))
        if len(mods) != 269:
            raise SystemExit(f"build/mods 有 {len(mods)} 個 .dat，預期 269 個（可能有殘留或缺檔）")
        os.makedirs(RELEASE_DIR, exist_ok=True)
        build_nexus(a.version, mods)
        return

    db = Databin(a.databin)
    mods = sorted(f for f in os.listdir(BUILD_MODS) if f.endswith(".dat"))
    if not mods:
        raise SystemExit("build/mods 沒有成品，請先建置")
    pkg = f"NGS_TChinese_v{a.version}"
    os.makedirs(RELEASE_DIR, exist_ok=True)
    zip_path = os.path.join(RELEASE_DIR, pkg + ".zip")

    entries, tot_gz, tot_changed = [], 0, 0
    with zipfile.ZipFile(zip_path + ".tmp", "w") as zf:
        for i, fn in enumerate(mods, 1):
            item = int(fn[:5])
            orig = db.read(item)
            new = open(os.path.join(BUILD_MODS, fn), "rb").read()
            raw, runs, changed = build_ngsp(orig, new)
            if runs == 0:
                raise SystemExit(f"{fn} 與原版相同，build/mods 可能有殘留檔")
            if apply_ngsp(orig, raw) != new:
                raise SystemExit(f"{fn} 補丁自驗失敗")
            gz = gzip.compress(raw, 9, mtime=0)
            zadd(zf, f"{pkg}/patches/{fn}.ngsp.gz", gz)
            entries.append(dict(file=fn, item=item, kind=item_kind(item), patch=f"{fn}.ngsp.gz", dest=data_dest(fn),
                                orig_size=len(orig), orig_sha256=sha256(orig),
                                size=len(new), sha256=sha256(new),
                                patch_sha256=sha256(gz), runs=runs))
            tot_gz += len(gz)
            tot_changed += changed
            if i % 50 == 0 or i == len(mods):
                print(f"  補丁 {i}/{len(mods)}（累計 {tot_gz / 1048576:.1f} MB）")

        own = []
        for src, arc, dst in OWN_FILES:
            data = norm_text(arc, open(src, "rb").read()) if arc.endswith(".ini") else open(src, "rb").read()
            zadd(zf, f"{pkg}/{arc}", data)
            own.append(dict(file=arc, dest=dst, sha256=sha256(data)))
        for src, arc in LICENSES:
            zadd(zf, f"{pkg}/{arc}", norm_text(arc, open(src, "rb").read()))
        for dp, _, fns in os.walk(KIT_DIR):
            for f in sorted(fns):
                full = os.path.join(dp, f)
                rel = os.path.relpath(full, KIT_DIR).replace("\\", "/")
                zadd(zf, f"{pkg}/{rel}", norm_text(rel, open(full, "rb").read()))

        manifest = dict(
            name="NINJA GAIDEN Σ 繁體中文化模組", id="ngs-tchinese", version=a.version,
            build_date=datetime.date.today().isoformat(), patch_format="NGSP1-GZIP",
            exe_builds=EXE_BUILDS,
            mods=entries, files=own)
        zadd(zf, f"{pkg}/patches/manifest.json",
             (json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    os.replace(zip_path + ".tmp", zip_path)

    zsha = sha256(open(zip_path, "rb").read())
    with open(zip_path + ".sha256.txt", "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{zsha}  {pkg}.zip\n")
    print(f"mods 補丁 {len(entries)} 個：異動 {tot_changed / 1048576:.1f} MB -> gzip {tot_gz / 1048576:.1f} MB")
    print(f"發布包 {zip_path}（{os.path.getsize(zip_path) / 1048576:.1f} MB）SHA-256 {zsha}")


if __name__ == "__main__":
    main()
