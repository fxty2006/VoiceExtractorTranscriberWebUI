@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ===================================================
echo [Voice Extractor ^& Transcriber WebUI] Updater
echo ===================================================

if not exist ".git" (
    echo [ERROR] .git folder was not found in "%~dp0".
    echo         This updater requires a Git-cloned repository.
    echo         If you downloaded a ZIP archive, please download the latest release manually
    echo         or re-install via "git clone".
    pause
    exit /b 1
)

where git >nul 2>&1
if errorlevel 1 (
    echo [ERROR] "git" command was not found in PATH.
    echo         Please install Git for Windows first.
    pause
    exit /b 1
)

echo [INFO] Pulling latest updates from remote repository ...
git pull
if errorlevel 1 (
    echo [ERROR] "git pull" failed.
    echo         Please check your network connection or resolve any local file changes.
    pause
    exit /b 1
)

if exist ".venv\Scripts\python.exe" (
    echo.
    echo [INFO] Syncing Python packages in .venv ...
    if not exist ".cache\pip" mkdir ".cache\pip"
    if not exist ".cache\temp" mkdir ".cache\temp"
    if not exist ".cache\tmp" mkdir ".cache\tmp"
    if not exist ".cache\torch" mkdir ".cache\torch"
    if not exist ".cache\huggingface" mkdir ".cache\huggingface"

    set "PIP_CACHE_DIR=%~dp0.cache\pip"
    set "TEMP=%~dp0.cache\temp"
    set "TMP=%~dp0.cache\tmp"
    set "TORCH_HOME=%~dp0.cache\torch"
    set "HF_HOME=%~dp0.cache\huggingface"
    set "XDG_CACHE_HOME=%~dp0.cache"

    ".venv\Scripts\python.exe" -c "import shutil, subprocess, sys; smi = shutil.which('nvidia-smi'); r = subprocess.run([smi, '--query-gpu=compute_cap,name', '--format=csv,noheader'], capture_output=True, text=True) if smi else None; lines = [x.strip() for x in (r.stdout if r and r.returncode == 0 else '').splitlines() if ',' in x]; caps = [int(x.split(',')[0].strip().split('.')[0]) for x in lines if x.split(',')[0].strip().split('.')[0].isdigit()]; names = ', '.join(x.split(',', 1)[1].strip() for x in lines) or 'No NVIDIA GPU'; code = (24 if min(caps) == 6 else (28 if min(caps) >= 7 else 0)) if caps else 0; label = 'cu124 (Pascal sm_6x)' if code == 24 else ('cu128' if code == 28 else 'cpu'); print(f'[INFO] GPU check: {names} -> PyTorch target: {label}'); sys.exit(code)"
    set "GPU_EXIT=!ERRORLEVEL!"

    if "!GPU_EXIT!"=="28" (
        ".venv\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cu128 "torch>=2.6.0" "torchaudio>=2.6.0" torchvision
    ) else if "!GPU_EXIT!"=="24" (
        ".venv\Scripts\python.exe" -m pip install --index-url https://download.pytorch.org/whl/cu124 torch==2.6.0+cu124 torchaudio==2.6.0+cu124 torchvision==0.21.0+cu124
    ) else (
        ".venv\Scripts\python.exe" -m pip install "torch>=2.6.0" "torchaudio>=2.6.0" torchvision
    )

    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [WARNING] Package sync encountered an error. You may retry setup_venv.bat if needed.
    ) else (
        ".venv\Scripts\python.exe" -c "import pathlib, shutil; sp = pathlib.Path(r'.venv\Lib\site-packages'); tlib = sp / 'torch' / 'lib'; ct2 = sp / 'ctranslate2'; (ct2 / 'nvblas64_12.dll').unlink(missing_ok=True) if ct2.exists() else None; copied = [str(shutil.copy2(tlib / n, ct2 / n)) for n in ('cublas64_12.dll', 'cublasLt64_12.dll', 'cudart64_12.dll') if (tlib / n).exists() and ct2.exists()]; print(f'[INFO] Synced {len(copied)} CUDA runtime DLL(s) from torch/lib to ctranslate2.')"
        call :CheckStaticFfmpeg
    )
) else (
    echo.
    echo [INFO] .venv was not found yet. Run setup_venv.bat to build the environment.
)

echo.
echo [DONE] Update completed.
pause
exit /b 0

:CheckStaticFfmpeg
where ffmpeg >nul 2>&1
if not errorlevel 1 exit /b 0
".venv\Scripts\python.exe" -c "import os, pathlib; root = pathlib.Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft' / 'WinGet' / 'Packages'; raise SystemExit(0 if (root.exists() and any(root.rglob('ffmpeg.exe'))) else 1)" >nul 2>&1
if not errorlevel 1 exit /b 0

echo [INFO] System FFmpeg not found. Checking static-ffmpeg binaries in .venv ...
".venv\Scripts\python.exe" -c "from static_ffmpeg import run as sf_run; sf_run.get_or_fetch_platform_executables_else_raise()"
if errorlevel 1 (
    echo [WARNING] Could not fetch static-ffmpeg automatically. Please install FFmpeg or check network access.
)
exit /b 0
