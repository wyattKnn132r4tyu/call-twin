@echo off
cd /d "%~dp0"
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Run 1-setup.bat first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe voice_test.py %*
echo.
pause
