@echo off
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"
where py >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python 启动器 py。请先安装 Python 3.10 或更新版本，并勾选 Add Python to PATH。
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
echo.
echo 安装完成。请运行 start_gesture_scope.bat。
endlocal

