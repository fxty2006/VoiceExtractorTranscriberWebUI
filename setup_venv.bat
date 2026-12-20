@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ===================================================
echo [Voice Extractor ^& Transcriber WebUI] Dedicated venv Setup
echo ===================================================

set "PYTHON_BIN="
if exist "D:\Python312\python.exe" (
    set "PYTHON_BIN=D:\Python312\python.exe"
)
if not defined PYTHON_BIN (
    for /f "delims=" %%i in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PYTHON_BIN if exist "%%i" set "PYTHON_BIN=%%i"
    )
)
if not defined PYTHON_BIN (
    for /f "delims=" %%i in ('py -3.11 -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PYTHON_BIN if exist "%%i" set "PYTHON_BIN=%%i"
    )
)
if not defined PYTHON_BIN (
    for /f "delims=" %%i in ('py -3.10 -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PYTHON_BIN if exist "%%i" set "PYTHON_BIN=%%i"
    )
)
if not defined PYTHON_BIN (
    for /f "delims=" %%i in ('python -c "import sys; print(sys.executable)" 2^>nul') do (
        if not defined PYTHON_BIN if exist "%%i" set "PYTHON_BIN=%%i"
    )
)

if not defined PYTHON_BIN (
    echo [ERROR] Compatible Python ^(3.10 - 3.12, 64-bit^) was not found.
    echo         Recommended: Please install Python 3.12 ^(64-bit^) from:
    echo           https://www.python.org/downloads/
    echo         Note: Check "Add python.exe to PATH" during installation.
    pause
    exit /b 1
)

echo [INFO] Using Python: %PYTHON_BIN%
"%PYTHON_BIN%" -c "import sys, struct; v = sys.version_info[:2]; b = struct.calcsize('P') * 8; print(f'[INFO] Detected Python {sys.version.split()[0]} ({b}-bit)'); raise SystemExit(0 if ((3, 10) <= v <= (3, 12) and b == 64) else 1)"
if errorlevel 1 (
    echo [ERROR] Unsupported Python version or architecture: "%PYTHON_BIN%"
    echo         This tool requires Python 3.10 - 3.12 ^(64-bit^).
    echo         ^(Python 3.9 or older, Python 3.13 or newer, and 32-bit Python are not supported.^)
    echo         Recommended: Please install Python 3.12 ^(64-bit^) from:
    echo           https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".cache\pip" mkdir ".cache\pip"
if not exist ".cache\temp" mkdir ".cache\temp"
if not exist ".cache\tmp" mkdir ".cache\tmp"
if not exist ".cache\torch" mkdir ".cache\torch"
if not exist ".cache\huggingface" mkdir ".cache\huggingface"
if not exist "models" mkdir "models"
if not exist "models\mdx_net" mkdir "models\mdx_net"
if not exist "temp_preview" mkdir "temp_preview"
if not exist "outputs" mkdir "outputs"

set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "TEMP=%~dp0.cache\temp"
set "TMP=%~dp0.cache\tmp"
set "TORCH_HOME=%~dp0.cache\torch"
set "HF_HOME=%~dp0.cache\huggingface"
set "XDG_CACHE_HOME=%~dp0.cache"

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating dedicated virtual environment in "%~dp0.venv" ...
    "%PYTHON_BIN%" -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment .venv.
        pause
        exit /b 1
    )
) else (
    echo [INFO] Existing .venv found. Skipping creation.
)

echo.
echo [INFO] Upgrading pip and detecting GPU architecture ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -c "import shutil, subprocess, sys; smi = shutil.which('nvidia-smi'); r = subprocess.run([smi, '--query-gpu=compute_cap,name', '--format=csv,noheader'], capture_output=True, text=True) if smi else None; lines = [x.strip() for x in (r.stdout if r and r.returncode == 0 else '').splitlines() if ',' in x]; caps = [int(x.split(',')[0].strip().split('.')[0]) for x in lines if x.split(',')[0].strip().split('.')[0].isdigit()]; names = ', '.join(x.split(',', 1)[1].strip() for x in lines) or 'No NVIDIA GPU'; code = (24 if min(caps) == 6 else (28 if min(caps) >= 7 else 0)) if caps else 0; label = 'cu124 (Pascal sm_6x)' if code == 24 else ('cu128' if code == 28 else 'cpu'); print(f'[INFO] GPU check: {names} -> PyTorch target: {label}'); sys.exit(code)"
set "GPU_EXIT=%ERRORLEVEL%"

if "%GPU_EXIT%"=="28" (
    ".venv\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cu128 "torch>=2.6.0" "torchaudio>=2.6.0" torchvision
) else if "%GPU_EXIT%"=="24" (
    ".venv\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cu124 torch==2.6.0+cu124 torchaudio==2.6.0+cu124 torchvision==0.21.0+cu124
) else (
    ".venv\Scripts\python.exe" -m pip install "torch>=2.6.0" "torchaudio>=2.6.0" torchvision
)
if errorlevel 1 (
    echo [ERROR] Failed to install PyTorch packages.
    pause
    exit /b 1
)

echo.
echo [INFO] Installing remaining dependencies from requirements.txt ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install packages from requirements.txt.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import pathlib, shutil; sp = pathlib.Path(r'.venv\Lib\site-packages'); tlib = sp / 'torch' / 'lib'; ct2 = sp / 'ctranslate2'; (ct2 / 'nvblas64_12.dll').unlink(missing_ok=True) if ct2.exists() else None; copied = [str(shutil.copy2(tlib / n, ct2 / n)) for n in ('cublas64_12.dll', 'cublasLt64_12.dll', 'cudart64_12.dll') if (tlib / n).exists() and ct2.exists()]; print(f'[INFO] Synced {len(copied)} CUDA runtime DLL(s) from torch/lib to ctranslate2.')"

echo.
call :EnsureFfmpeg

echo.
set "MDX_MODEL_PATH=models\mdx_net\UVR-MDX-NET-Inst_HQ_5.onnx"
set "MDX_MODEL_PART=models\mdx_net\UVR-MDX-NET-Inst_HQ_5.onnx.part"
set "MDX_MODEL_URL=https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_5.onnx"

if exist "%MDX_MODEL_PATH%" (
    echo [INFO] MDX-Net model already exists: %MDX_MODEL_PATH%
) else (
    echo [INFO] Downloading UVR-MDX-NET-Inst_HQ_5.onnx to %MDX_MODEL_PATH% ...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%MDX_MODEL_URL%' -OutFile '%MDX_MODEL_PART%' -UseBasicParsing; if ((Get-Item '%MDX_MODEL_PART%').Length -lt 1000000) { throw 'Downloaded file is too small.' }; Move-Item -Force '%MDX_MODEL_PART%' '%MDX_MODEL_PATH%'; exit 0 } catch { if (Test-Path '%MDX_MODEL_PART%') { Remove-Item -Force '%MDX_MODEL_PART%' }; Write-Host $_.Exception.Message; exit 1 }"
    if errorlevel 1 (
        echo [WARNING] Failed to download UVR-MDX-NET-Inst_HQ_5.onnx automatically.
        echo           The official download URL may have changed or network access is unavailable.
        echo           Please place the model manually at:
        echo             %~dp0models\mdx_net\UVR-MDX-NET-Inst_HQ_5.onnx
        echo           See README.md for manual setup details, or use the built-in "hdemucs_high" model.
    ) else (
        echo [INFO] MDX-Net model downloaded successfully.
    )
)

echo.
echo [DONE] Setup completed. Run run_webui.bat to launch.
pause
exit /b 0

:EnsureFfmpeg
where ffmpeg >nul 2>&1
if not errorlevel 1 (
    echo [INFO] System FFmpeg detected in PATH. Skipping static-ffmpeg download.
    exit /b 0
)
".venv\Scripts\python.exe" -c "import os, pathlib; root = pathlib.Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'WinGet' / 'Packages'; raise SystemExit(0 if (root.exists() and any(root.rglob('ffmpeg.exe'))) else 1)" >nul 2>&1
if not errorlevel 1 (
    echo [INFO] WinGet FFmpeg detected. Skipping static-ffmpeg download.
    exit /b 0
)
echo [INFO] System FFmpeg not found. Preparing FFmpeg inside .venv via static-ffmpeg ...
".venv\Scripts\python.exe" -c "from static_ffmpeg import run as sf_run; sf_run.get_or_fetch_platform_executables_else_raise()"
if errorlevel 1 (
    echo [WARNING] Failed to prepare static-ffmpeg automatically.
    echo           Please install FFmpeg manually ^(e.g. winget install Gyan.FFmpeg^).
) else (
    echo [INFO] static-ffmpeg binaries are ready inside .venv.
)
exit /b 0