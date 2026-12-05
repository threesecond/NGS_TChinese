# Builds dll\build\dinput8.dll with zig cc (fetched by uv from PyPI "ziglang"; no system install needed).
# Usage: pwsh -NoProfile -File dll\build.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$out = Join-Path $here 'build'
New-Item -ItemType Directory -Force $out | Out-Null

uv run --with ziglang python -m ziglang cc `
    -target x86_64-windows-gnu -shared -O2 -Wall -Wextra `
    -o (Join-Path $out 'dinput8.dll') (Join-Path $here 'ngs_tchinese.c') `
    -lkernel32
if ($LASTEXITCODE -ne 0) { throw "zig cc failed ($LASTEXITCODE)" }
Remove-Item (Join-Path $out 'dinput8.pdb'), (Join-Path $out 'dinput8.lib') -ErrorAction SilentlyContinue
Get-Item (Join-Path $out 'dinput8.dll') | Select-Object Name, Length, LastWriteTime
