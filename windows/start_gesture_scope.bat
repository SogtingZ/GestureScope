@echo off
setlocal
set "ROOT=%~dp0.."
if not exist "%ROOT%\.venv\Scripts\python.exe" (
  echo 尚未安装依赖，请先运行 windows\install_windows.bat。
  exit /b 1
)
set "PYTHONPATH=%ROOT%\backend;%PYTHONPATH%"
cd /d "%ROOT%"
".venv\Scripts\python.exe" -m gesture_scope %*
endlocal

