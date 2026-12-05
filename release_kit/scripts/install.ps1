param(
    [string]$GameDir = "",
    [switch]$Yes
)
# NINJA GAIDEN Σ 繁體中文化安裝程式（相容 PowerShell 5.1 與 7）
# 讀取玩家自己的 databin，套用 NGSP 差異補丁並壓縮成 NGS_TChinese\data\NNNNN.z，再放入 dinput8.dll 與 NGS_TChinese\。
# 不修改 databin，也不使用 mods\ 資料夾（不需要 NgLoader）。

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$KitRoot   = Split-Path -Parent $ScriptDir
$PatchDir  = Join-Path $KitRoot "patches"
$ExeName   = "NINJA GAIDEN SIGMA.exe"
$DataBase  = 0x4601C

function Write-Info([string]$m) { Write-Host $m -ForegroundColor Cyan }
function Write-Ok([string]$m)   { Write-Host $m -ForegroundColor Green }
function Write-Warn([string]$m) { Write-Host $m -ForegroundColor Yellow }
function Write-Err([string]$m)  { Write-Host $m -ForegroundColor Red }

function Get-Sha256([byte[]]$Data) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Data))).Replace("-", "").ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Read-Gzip([string]$Path) {
    $fs = [IO.File]::OpenRead($Path)
    try {
        $gz = New-Object IO.Compression.GZipStream($fs, [IO.Compression.CompressionMode]::Decompress)
        $ms = New-Object IO.MemoryStream
        $gz.CopyTo($ms); $gz.Dispose()
        return ,$ms.ToArray()
    } finally { $fs.Dispose() }
}

# ---- databin 讀取（結構見專案 tools/databin.py）----
function Open-Databin([string]$Path) {
    $fs = New-Object IO.FileStream($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $br = New-Object IO.BinaryReader($fs)
    $fs.Position = 0x20
    $count = $br.ReadUInt32()
    $fs.Position = 0x30
    $offs = New-Object 'uint32[]' $count
    for ($i = 0; $i -lt $count; $i++) { $offs[$i] = $br.ReadUInt32() }
    return @{ Stream = $fs; Reader = $br; Offs = $offs }
}

function Read-DatabinItem($Db, [int]$Item) {
    $fs = $Db.Stream; $br = $Db.Reader
    $fs.Position = $Db.Offs[$Item + 1]
    $off = $br.ReadUInt64(); $usize = $br.ReadUInt32(); $csize = $br.ReadUInt32()
    # 單一 zlib 串流：略過 2 bytes 檔頭，以 Deflate 解壓
    $fs.Position = $DataBase + [int64]$off + 2
    $comp = $br.ReadBytes([int]$csize - 2)
    $ms = New-Object IO.MemoryStream(, $comp)
    $ds = New-Object IO.Compression.DeflateStream($ms, [IO.Compression.CompressionMode]::Decompress)
    $out = New-Object byte[] $usize
    $got = 0
    while ($got -lt $usize) {
        $n = $ds.Read($out, $got, $usize - $got)
        if ($n -le 0) { break }
        $got += $n
    }
    $ds.Dispose()
    if ($got -ne $usize) { throw "databin 項目 $Item 解壓大小不符（$got != $usize）" }
    return ,$out
}

# NGSP v1 套用（字型補丁有數百萬段，用 C# 處理；格式見專案 tools/build_release.py）
Add-Type -TypeDefinition @"
using System;
public static class NgspPatcher {
    public static byte[] Apply(byte[] orig, byte[] patch) {
        if (patch.Length < 20 || patch[0] != 0x4E || patch[1] != 0x47 || patch[2] != 0x53 || patch[3] != 0x50)
            throw new Exception("invalid NGSP patch");
        uint ver = BitConverter.ToUInt32(patch, 4), osize = BitConverter.ToUInt32(patch, 8);
        uint nsize = BitConverter.ToUInt32(patch, 12), cnt = BitConverter.ToUInt32(patch, 16);
        if (ver != 1) throw new Exception("unsupported NGSP version " + ver);
        if (orig.Length != osize) throw new Exception("original size mismatch");
        byte[] o = new byte[nsize];
        Buffer.BlockCopy(orig, 0, o, 0, (int)Math.Min(osize, nsize));
        int p = 20;
        for (uint i = 0; i < cnt; i++) {
            int off = BitConverter.ToInt32(patch, p), len = BitConverter.ToInt32(patch, p + 4);
            p += 8;
            Buffer.BlockCopy(patch, p, o, off, len);
            p += len;
        }
        if (p != patch.Length) throw new Exception("patch trailing data");
        return o;
    }

    // NGSZ: 'NGSZ' | u32 usize | zlib stream (0x78 0xDA | deflate | adler32 big-endian); read by dinput8.dll
    public static byte[] Ngsz(byte[] data) {
        var ms = new System.IO.MemoryStream();
        ms.Write(new byte[] { 0x4E, 0x47, 0x53, 0x5A }, 0, 4);
        ms.Write(BitConverter.GetBytes((uint)data.Length), 0, 4);
        ms.WriteByte(0x78); ms.WriteByte(0xDA);
        using (var ds = new System.IO.Compression.DeflateStream(ms, System.IO.Compression.CompressionLevel.Optimal, true))
            ds.Write(data, 0, data.Length);
        uint a = 1, b = 0;
        for (int i = 0; i < data.Length; ) {
            int n = Math.Min(5552, data.Length - i);
            for (int k = 0; k < n; k++) { a += data[i + k]; b += a; }
            a %= 65521; b %= 65521; i += n;
        }
        uint ad = (b << 16) | a;
        ms.WriteByte((byte)(ad >> 24)); ms.WriteByte((byte)(ad >> 16)); ms.WriteByte((byte)(ad >> 8)); ms.WriteByte((byte)ad);
        return ms.ToArray();
    }
}
"@

function Apply-Ngsp([byte[]]$Orig, [byte[]]$Patch) {
    return ,([NgspPatcher]::Apply($Orig, $Patch))
}

function Test-GameDir([string]$d) {
    return ($d -and (Test-Path -LiteralPath (Join-Path $d $ExeName)) -and (Test-Path -LiteralPath (Join-Path $d "databin\databin")))
}

function Find-GameDir {
    $cands = @($KitRoot, (Split-Path -Parent $KitRoot))
    $steamRoots = @()
    foreach ($k in @("HKCU:\Software\Valve\Steam", "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam")) {
        try {
            $p = Get-ItemProperty -Path $k -ErrorAction Stop
            if ($p.SteamPath) { $steamRoots += $p.SteamPath }
            if ($p.InstallPath) { $steamRoots += $p.InstallPath }
        } catch {}
    }
    $libs = @()
    foreach ($r in $steamRoots) {
        $libs += $r
        $vdf = Join-Path $r "steamapps\libraryfolders.vdf"
        if (Test-Path -LiteralPath $vdf) {
            foreach ($m in [regex]::Matches((Get-Content -LiteralPath $vdf -Raw), '"path"\s+"([^"]+)"')) {
                $libs += $m.Groups[1].Value.Replace("\\", "\")
            }
        }
    }
    foreach ($l in $libs) { $cands += (Join-Path $l "steamapps\common\[NINJA GAIDEN Master Collection] NINJA GAIDEN Σ") }
    foreach ($c in $cands) { if (Test-GameDir $c) { return (Resolve-Path -LiteralPath $c).Path } }
    return ""
}

function Select-GameDirInteractive {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.OpenFileDialog
        $dlg.Title = "請選擇 $ExeName"
        $dlg.Filter = "$ExeName|$ExeName|執行檔 (*.exe)|*.exe"
        if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { return (Split-Path -Parent $dlg.FileName) }
        return ""
    } catch {
        return (Read-Host "請輸入遊戲資料夾完整路徑（含 $ExeName）").Trim('"').Trim()
    }
}

function Get-PeVersion([string]$Path) {
    $b = New-Object byte[] 4096
    $fs = [IO.File]::OpenRead($Path)
    try { [void]$fs.Read($b, 0, 4096) } finally { $fs.Dispose() }
    $pe = [BitConverter]::ToInt32($b, 0x3C)
    return @{ Timestamp = [BitConverter]::ToUInt32($b, $pe + 8); SizeOfImage = [BitConverter]::ToUInt32($b, $pe + 24 + 56) }
}

# ==================== 主流程 ====================
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  NINJA GAIDEN Σ 繁體中文化安裝程式" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan

$manifest = Get-Content -LiteralPath (Join-Path $PatchDir "manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
Write-Info "模組版本：v$($manifest.version)（建置日期 $($manifest.build_date)）"

if (Get-Process -Name "NINJA GAIDEN SIGMA", "Tmx_NgLoader" -ErrorAction SilentlyContinue) {
    Write-Err "遊戲正在執行中，請先關閉遊戲再安裝。"
    exit 1
}

if (-not $GameDir) { $GameDir = Find-GameDir }
if (-not (Test-GameDir $GameDir)) {
    if ($Yes) { Write-Err "找不到遊戲資料夾，請以 -GameDir 指定。"; exit 1 }
    Write-Warn "未自動偵測到遊戲資料夾，請選擇 $ExeName ..."
    $GameDir = Select-GameDirInteractive
    if (-not (Test-GameDir $GameDir)) { Write-Err "所選資料夾內找不到 $ExeName 或 databin\databin。"; exit 1 }
}

$ngsDir   = Join-Path $GameDir "NGS_TChinese"
$modsDir  = Join-Path $GameDir "mods"
$receiptPath = Join-Path $ngsDir "installed.json"
$prev = $null
if (Test-Path -LiteralPath $receiptPath) {
    $prev = Get-Content -LiteralPath $receiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
}
$prevFiles = @{}
$backups = [ordered]@{}
if ($prev) {
    foreach ($f in $prev.files) { $prevFiles[$f] = $true }
    foreach ($p in $prev.backups.PSObject.Properties) { $backups[$p.Name] = $p.Value }
}

# 檢查主程式版本
$ver = Get-PeVersion (Join-Path $GameDir $ExeName)
$exeOk = $false
foreach ($b in $manifest.exe_builds) {
    if ($ver.Timestamp -eq [uint32]$b.timestamp -and $ver.SizeOfImage -eq [uint32]$b.size_of_image) { $exeOk = $true }
}

# v1.0 曾把替換檔放在 mods\（交給 NgLoader）；升級時刪除這些舊檔並還原當時備份的其他 Mod 檔案
$legacy = @($prevFiles.Keys | Where-Object { $_ -like "mods\*" })

# 衝突檢查
$dllPath = Join-Path $GameDir "dinput8.dll"
if ((Test-Path -LiteralPath $dllPath) -and -not $prevFiles.ContainsKey("dinput8.dll")) {
    $txt = [Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($dllPath))
    if ($txt.IndexOf("NGS_TChinese") -lt 0) {
        Write-Err "遊戲資料夾已有其他 Mod 的 dinput8.dll，與本模組衝突，無法安裝。"
        Write-Err "  $dllPath"
        exit 1
    }
}

Write-Host ""
Write-Host "遊戲資料夾：$GameDir"

# 先整批校驗原版資料，不符就在寫入任何檔案前中止
Write-Host "正在校驗原版 databin（$($manifest.mods.Count) 個項目）..."
$mismatch = @()
$db = Open-Databin (Join-Path $GameDir "databin\databin")
try {
    foreach ($e in $manifest.mods) {
        $ok = $false
        try { $ok = ((Get-Sha256 (Read-DatabinItem $db ([int]$e.item))) -eq $e.orig_sha256) } catch {}
        if (-not $ok) { $mismatch += $e }
    }
} finally { $db.Stream.Dispose() }
if ($mismatch.Count -gt 0) {
    Write-Err ""
    Write-Err "無法安裝：databin 內有 $($mismatch.Count) 個項目與原版不同，本模組只支援未修改的 Steam 原版遊戲。"
    $groups = $mismatch | Group-Object { $_.kind }
    foreach ($g in $groups) {
        $ids = ($g.Group | Select-Object -First 8 | ForEach-Object { "{0:d5}" -f [int]$_.item }) -join "、"
        if ($g.Count -gt 8) { $ids += " …" }
        Write-Err ("  {0}：{1} 個（{2}）" -f $g.Name, $g.Count, $ids)
    }
    Write-Host ""
    Write-Warn "可能原因：安裝過會直接改寫原版檔案的 Mod（例如 NINJA GAIDEN Black 風格整合 Mod），或遊戲已更新。"
    Write-Warn "解決方式："
    Write-Warn "  1. 移除會改寫原版 databin／主程式的 Mod。"
    Write-Warn "  2. 在 Steam 對 NINJA GAIDEN: Master Collection 執行「內容 → 已安裝檔案 → 驗證遊戲檔案完整性」。"
    Write-Warn "  3. 重新執行 install.bat。若驗證後仍不符，可能是遊戲已更新，請至本模組頁面回報。"
    exit 1
}
Write-Ok "原版資料校驗通過。"

if (-not $exeOk) {
    Write-Warn ("注意：主程式版本與本模組不符（TimeDateStamp 0x{0:x8}）。可能是遊戲已更新，" -f $ver.Timestamp)
    Write-Warn "      安裝後主程式文字不會中文化（遊戲仍可正常啟動），請等待本模組更新。"
}
Write-Host ""
Write-Host "安裝將執行以下動作：" -ForegroundColor Yellow
Write-Host "  1. 讀取原版 databin，套用差異補丁產生 $($manifest.mods.Count) 個 NGS_TChinese\data\NNNNN.z（不修改 databin）"
Write-Host "  2. 放入 dinput8.dll 與 NGS_TChinese\ 資料夾（不需要 NgLoader）"
if ($legacy.Count -gt 0) {
    Write-Host "  3. 移除舊版（v1.0）放在 mods\ 的 $($legacy.Count) 個替換檔"
}
Write-Host ""
if (-not $Yes) {
    $ans = Read-Host "確認開始安裝？[Y/n]"
    if ($ans -and $ans -notmatch '^[Yy]') { Write-Warn "已取消。"; exit 0 }
}

$dataDir = Join-Path $ngsDir "data"
New-Item -ItemType Directory -Force -Path $ngsDir, $dataDir | Out-Null
$installed = New-Object System.Collections.Generic.List[string]

foreach ($rel in $legacy) {
    $path = Join-Path $GameDir $rel
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
    if ($backups.Contains($rel)) {
        $bak = Join-Path $GameDir $backups[$rel]
        if (Test-Path -LiteralPath $bak) { Move-Item -LiteralPath $bak -Destination $path -Force }
        $backups.Remove($rel)
    }
}
if ((Test-Path -LiteralPath $modsDir) -and -not (Get-ChildItem -LiteralPath $modsDir -Force | Select-Object -First 1)) {
    Remove-Item -LiteralPath $modsDir -Force
}

function Write-Receipt {
    $r = [ordered]@{
        mod_id = $manifest.id; version = $manifest.version; installed_at = (Get-Date).ToString("o")
        files = $installed.ToArray(); backups = $backups
    }
    [IO.File]::WriteAllText($receiptPath, ($r | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
}

$sw = [Diagnostics.Stopwatch]::StartNew()
$db = Open-Databin (Join-Path $GameDir "databin\databin")
try {
    $i = 0
    foreach ($e in $manifest.mods) {
        $i++
        $rel = $e.dest
        $pf = Join-Path $PatchDir $e.patch
        $gzRaw = [IO.File]::ReadAllBytes($pf)
        if ((Get-Sha256 $gzRaw) -ne $e.patch_sha256) { throw "補丁檔損毀：$($e.patch)" }
        $orig = Read-DatabinItem $db ([int]$e.item)
        if ((Get-Sha256 $orig) -ne $e.orig_sha256) { throw "databin 項目 $($e.item) 與原版不同" }
        $new = Apply-Ngsp $orig (Read-Gzip $pf)
        if ((Get-Sha256 $new) -ne $e.sha256) { throw "$($e.file) 修補後校驗失敗" }
        $dst = Join-Path $GameDir $rel
        [IO.File]::WriteAllBytes($dst + ".ngs_tmp", [NgspPatcher]::Ngsz($new))
        Move-Item -LiteralPath ($dst + ".ngs_tmp") -Destination $dst -Force
        $installed.Add($rel)
        if ($i % 25 -eq 0 -or $i -eq $manifest.mods.Count) {
            Write-Host ("  [{0,3}/{1}] 資料檔已產生" -f $i, $manifest.mods.Count)
        }
    }
} catch {
    Write-Err "安裝失敗：$($_.Exception.Message)"
    Write-Receipt
    Write-Err "已產生的檔案記錄在 $receiptPath，可執行 uninstall.bat 清除。"
    exit 1
} finally {
    $db.Stream.Dispose()
}

foreach ($f in $manifest.files) {
    $src = Join-Path $KitRoot ($f.file.Replace("/", "\"))
    $dst = Join-Path $GameDir $f.dest
    if ($f.dest -like "*.ini" -and (Test-Path -LiteralPath $dst)) { $installed.Add($f.dest); continue }  # 保留使用者設定
    if ((Get-Sha256 ([IO.File]::ReadAllBytes($src))) -ne $f.sha256) { Write-Err "發布包檔案損毀：$($f.file)"; exit 1 }
    Copy-Item -LiteralPath $src -Destination $dst -Force
    $installed.Add($f.dest)
}
Write-Receipt

$sw.Stop()
Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Ok ("安裝完成！耗時 {0:N1} 秒。" -f $sw.Elapsed.TotalSeconds)
Write-Host "請在遊戲選項中將文字語言設為「日文」，即會顯示繁體中文。" -ForegroundColor Yellow
Write-Host "移除：執行 uninstall.bat。" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan
