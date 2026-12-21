@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ===================================================
echo [Voice Extractor ^& Transcriber WebUI] GGUF Engine Setup
echo (Optional: installs llama-cpp-python for .gguf models)
echo ===================================================

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Dedicated .venv was not found.
    echo         Please run setup_venv.bat first.
    pause
    exit /b 1
)

if not exist ".cache\pip" mkdir ".cache\pip"
if not exist ".cache\temp" mkdir ".cache\temp"
if not exist ".cache\tmp" mkdir ".cache\tmp"
if not exist "models\translator" mkdir "models\translator"

set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "TEMP=%~dp0.cache\temp"
set "TMP=%~dp0.cache\tmp"
set "XDG_CACHE_HOME=%~dp0.cache"

echo.
echo [INFO] Checking Python and PyTorch CUDA environment ...
".venv\Scripts\python.exe" -c "import sys, torch; cu = getattr(torch.version, 'cuda', None) or 'cpu'; name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'No CUDA GPU'; print(f'[INFO] Python {sys.version.split()[0]} / PyTorch {torch.__version__} / CUDA: {cu} / GPU: {name}'); code = 24 if (torch.cuda.is_available() and cu.startswith('12.')) else 0; sys.exit(code)"
set "TARGET_CODE=%ERRORLEVEL%"

if "%TARGET_CODE%"=="24" (
    echo.
    echo [INFO] Installing prebuilt CUDA 12.4 wheel for llama-cpp-python ...
    ".venv\Scripts\python.exe" -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 "llama-cpp-python==0.3.4"
    if errorlevel 1 (
        echo.
        echo [WARNING] Prebuilt cu124 wheel 0.3.4 failed for this Python/OS.
        echo           Trying latest prebuilt cu124 wheel ...
        ".venv\Scripts\python.exe" -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 "llama-cpp-python"
    )
    if errorlevel 1 (
        echo.
        echo [WARNING] CUDA prebuilt wheel installation failed.
        set /p "USE_CPU=Install CPU-only prebuilt wheel instead? (Y/N): "
        if /I "!USE_CPU!"=="Y" (
            ".venv\Scripts\python.exe" -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu "llama-cpp-python"
        ) else (
            echo [INFO] Cancelled by user.
            pause
            exit /b 1
        )
    )
) else (
    echo.
    echo [INFO] CUDA 12.x GPU not detected. Installing CPU-only prebuilt wheel for llama-cpp-python ...
    ".venv\Scripts\python.exe" -m pip install --only-binary=llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu "llama-cpp-python"
)

if errorlevel 1 (
    echo.
    echo [ERROR] Failed to install llama-cpp-python.
    echo         Note: NLLB-200-distilled-600M (CT2) works without llama-cpp-python.
    pause
    exit /b 1
)

echo.
echo [INFO] Verifying llama_cpp import ...
".venv\Scripts\python.exe" -c "import llama_cpp; print('[INFO] llama-cpp-python version:', getattr(llama_cpp, '__version__', 'ok'))"
if errorlevel 1 (
    echo [ERROR] Failed to import llama_cpp after installation.
    pause
    exit /b 1
)

echo.
echo [DONE] GGUF engine setup completed.
echo        You can now select .gguf models in the WebUI translator dropdown.
echo        (If WebUI is already running and still shows an error, restart run_webui.bat.)
pause
exit /b 0
