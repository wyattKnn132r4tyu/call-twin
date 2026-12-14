@echo off
setlocal
cd /d "%~dp0"
echo === Call twin voice test: one-time setup ===
echo This downloads about 10 GB. Leave it running; it can take 20-40 minutes.
echo.

where nvidia-smi >nul 2>&1
if errorlevel 1 (
  echo Couldn't find an NVIDIA graphics driver. Install the latest from nvidia.com/drivers, restart, and run this again.
  pause
  exit /b 1
)
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
echo.

where uv >nul 2>&1
if errorlevel 1 (
  echo Installing uv, a small tool that installs Python for us...
  powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
)
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>&1
if errorlevel 1 (
  echo uv didn't install. Close this window, open a new one, and run 1-setup.bat again.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  uv venv .venv --python 3.12 || goto :fail
)
set "PY=.venv\Scripts\python.exe"

echo.
echo Installing PyTorch (the big one)...
uv pip install --python %PY% torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto :fail
echo.
echo Installing the voice and speech-to-text tools...
uv pip install --python %PY% faster-qwen3-tts "transformers==5.15.1" "av<16" faster-whisper sounddevice scipy psutil || goto :fail

echo.
%PY% -c "import torch; assert torch.cuda.is_available(); print('GPU OK:', torch.cuda.get_device_name(0))"
if errorlevel 1 (
  echo.
  echo PyTorch can't see your graphics card. Update your NVIDIA driver ^(NVIDIA App, or nvidia.com/drivers^), restart, run this again.
  pause
  exit /b 1
)

echo.
echo Downloading the two voice models...
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
%PY% -c "from huggingface_hub import snapshot_download as d; [d('Qwen/'+m) for m in ['Qwen3-TTS-12Hz-0.6B-Base','Qwen3-TTS-12Hz-1.7B-Base']]" || goto :fail

echo.
echo === Setup done. Now record your voice (see README), then double-click 2-run-test.bat ===
pause
exit /b 0

:fail
echo.
echo Something failed above. Take a screenshot of this window and send it to Claude.
pause
exit /b 1
