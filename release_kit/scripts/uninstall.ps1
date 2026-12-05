param(
    [string]$GameDir = "",
    [switch]$Yes
)
# NINJA GAIDEN Σ 繁體中文化移除程式：依 NGS_TChinese\installed.json 刪除本模組檔案並還原備份。

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$KitRoot   = Split-Path -Parent $ScriptDir
$ExeName   = "NINJA GAIDEN SIGMA.exe"

function Test-Receipt([string]$d) { return ($d -and (Test-Path -LiteralPath (Join-Path $d "NGS_TChinese\installed.json"))) }

if (-not $GameDir) {
    foreach ($c in @($KitRoot, (Split-Path -Parent $KitRoot))) { if (Test-Receipt $c) { $GameDir = $c; break } }
}
if (-not (Test-Receipt $GameDir) -and -not $Yes) {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.OpenFileDialog
        $dlg.Title = "請選擇 $ExeName"
        $dlg.Filter = "$ExeName|$ExeName"
        if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { $GameDir = Split-Path -Parent $dlg.FileName }
    } catch {
        $GameDir = (Read-Host "請輸入遊戲資料夾完整路徑").Trim('"').Trim()
    }
}
if (-not (Test-Receipt $GameDir)) {
    Write-Host "找不到安裝紀錄 NGS_TChinese\installed.json，無法自動移除。" -ForegroundColor Red
    exit 1
}
if (Get-Process -Name "NINJA GAIDEN SIGMA", "Tmx_NgLoader" -ErrorAction SilentlyContinue) {
    Write-Host "遊戲正在執行中，請先關閉遊戲。" -ForegroundColor Red
    exit 1
}

$r = Get-Content -LiteralPath (Join-Path $GameDir "NGS_TChinese\installed.json") -Raw -Encoding UTF8 | ConvertFrom-Json
$bk = @($r.backups.PSObject.Properties)
Write-Host "遊戲資料夾：$GameDir"
Write-Host "將刪除本模組 $($r.files.Count) 個檔案與 NGS_TChinese\ 資料夾，並還原 $($bk.Count) 個備份檔。"
if (-not $Yes) {
    $ans = Read-Host "確認移除？[Y/n]"
    if ($ans -and $ans -notmatch '^[Yy]') { Write-Host "已取消。"; exit 0 }
}

foreach ($f in $r.files) {
    $p = Join-Path $GameDir $f
    if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
}
foreach ($b in $bk) {
    $src = Join-Path $GameDir $b.Value
    $dst = Join-Path $GameDir $b.Name
    if ((Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath $dst)) {
        Move-Item -LiteralPath $src -Destination $dst
        Write-Host "  已還原 $($b.Name)"
    }
}
Remove-Item -LiteralPath (Join-Path $GameDir "NGS_TChinese") -Recurse -Force
Write-Host "移除完成。" -ForegroundColor Green
