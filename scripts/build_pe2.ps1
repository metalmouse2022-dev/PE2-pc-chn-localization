# 一键构建 pe2.exe（无需美版盘，snapshot 模式）。用法：powershell -File .\scripts\build_pe2.ps1
. .\env.ps1
Set-Location $env:PE2_REPO
$env:RUSTUP_DIST_SERVER = 'https://mirrors.ustc.edu.cn/rust-static'   # 官方源在本机会卡死
python tools\gen_units.py;  if ($LASTEXITCODE) { exit 1 }
python tools\build_game.py; if ($LASTEXITCODE) { exit 1 }
cargo --config "source.crates-io.replace-with='ustc'" `
      --config "source.ustc.registry='sparse+https://mirrors.ustc.edu.cn/crates.io-index/'" `
      build --release --target i686-pc-windows-msvc
if ($LASTEXITCODE) { exit 1 }
Write-Host "OK: $env:PE2_REPO\target\i686-pc-windows-msvc\release\pe2.exe"
