param(
  [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

if (-not (Test-Path "frontend\node_modules")) {
  if ($SkipInstall) { throw "frontend\node_modules 不存在；不要使用 -SkipInstall。" }
  Push-Location "frontend"
  try { npm ci } finally { Pop-Location }
}

Push-Location "frontend"
try { npm run build } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw "前端生产构建失败。" }

$BuildVenv = Join-Path $Root ".venv-build"
if (-not (Test-Path "$BuildVenv\Scripts\python.exe")) {
  py -3 -m venv $BuildVenv
}
$BuildPython = Join-Path $BuildVenv "Scripts\python.exe"
if (-not $SkipInstall) {
  & $BuildPython -m pip install --upgrade pip
  & $BuildPython -m pip install -e . "pyinstaller==6.11.1"
}

& $BuildPython -m PyInstaller --noconfirm --clean GestureScope.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败。" }

$Archive = Join-Path $Root "dist\GestureScope-windows-x64.zip"
if (Test-Path $Archive) { Remove-Item $Archive -Force }
Compress-Archive -Path "dist\GestureScope\*" -DestinationPath $Archive
Write-Host "构建完成：$Archive"
Write-Host "仍需在目标 Windows 电脑上完成 docs\WINDOWS_HARDWARE_ACCEPTANCE.md 的冒烟与硬件验收。"

