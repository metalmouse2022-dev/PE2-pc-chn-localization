# 复制为 env.ps1 并按本机工具链实际路径修改后执行：. .\env.ps1
$env:PE2_ROOT     = (Get-Location).Path
$env:PE2_REPO     = "$env:PE2_ROOT\work\pe2-pc-port"
$env:PE2_SNAPSHOT = "1"  # 使用上游 snapshot/ 无盘编译
# 将 LLVM（clang/llvm-lib/llvm-nm/llvm-objdump）与可选 chdman 加入 PATH
# $env:PATH = "C:\Program Files\LLVM\bin;$env:PATH"
# 从 vcvarsall x86 导入 MSVC/WinSDK INCLUDE & LIB（沙箱或非 Developer Shell 必须）
# $vc = "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat"
# & C:\Windows\System32\cmd.exe /c "`"$vc`" x86 >nul && set" | ForEach-Object {
#     if ($_ -match '^(INCLUDE|LIB|LIBPATH)=(.*)$') { Set-Item "env:$($Matches[1])" $Matches[2] }
# }
