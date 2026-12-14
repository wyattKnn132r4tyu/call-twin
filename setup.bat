@echo off
setlocal
cd /d "%~dp0"
echo === Call twin: one-time setup ===
echo Downloads about 12 GB. Takes 20-40 minutes. Leave it running.
echo.

where nvidia-smi >nul 2>&1
if errorlevel 1 (
  echo Couldn't find an NVIDIA graphics driver. Install it from nvidia.com/drivers, restart, and run this again.
  pause
  exit /b 1
)

where uv >nul 2>&1
if errorlevel 1 (
  echo Installing uv, a small tool that installs Python for us...
  powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
)
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>&1
if errorlevel 1 (
  echo uv didn't install. Close this window, open a new one, and run setup.bat again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  uv venv .venv --python 3.12 || goto :fail
)
set "PY=.venv\Scripts\python.exe"

echo.
echo Installing PyTorch...
uv pip install --python %PY% torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :fail
echo.
echo Installing the call software...
uv pip install --python %PY% -r requirements.txt || goto :fail

%PY% -c "import torch; assert torch.cuda.is_available(); print('GPU OK:', torch.cuda.get_device_name(0))"
if errorlevel 1 (
  echo PyTorch can't see your graphics card. Update your NVIDIA driver, restart, run this again.
  pause
  exit /b 1
)

if not exist "tools\cloudflared.exe" (
  echo.
  echo Downloading cloudflared ^(free tunnel so Twilio can reach this PC^)...
  if not exist tools mkdir tools
  curl -L --fail -o tools\cloudflared.exe https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe || goto :fail
)

if not exist ".env" (
  copy .env.example .env >nul
  echo Made your settings file: .env
)

echo.
echo Downloading the voice and speech-to-text models...
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
%PY% -c "from huggingface_hub import snapshot_download as d; [d(m) for m in ['Qwen/Qwen3-TTS-12Hz-0.6B-Base','Qwen/Qwen3-TTS-12Hz-1.7B-Base','deepdml/faster-whisper-large-v3-turbo-ct2']]" || goto :fail

echo.
echo === Setup done. Next steps are in SETUP.md ===
pause
exit /b 0

:fail
echo.
echo Something failed above. Screenshot this window and send it to Claude.
pause
exit /b 1
