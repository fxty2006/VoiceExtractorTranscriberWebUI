@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ===================================================
echo [Voice Extractor ^& Transcriber WebUI] ASR Aux Setup
echo (Optional: SenseVoice / Audio-LLM .safetensors)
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
if not exist "models\asr_aux" mkdir "models\asr_aux"

set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "TEMP=%~dp0.cache\temp"
set "TMP=%~dp0.cache\tmp"
set "XDG_CACHE_HOME=%~dp0.cache"

echo.
echo Select optional packages to install into .venv:
echo   [1] SenseVoice support only   (funasr)
echo   [2] Audio LLM support only    (transformers, accelerate, librosa)
echo   [3] Both SenseVoice + Audio LLM
echo   [Q] Cancel
echo.
set /p "CHOICE=Enter choice [1/2/3/Q]: "

if /I "%CHOICE%"=="Q" (
    echo [INFO] Cancelled by user.
    pause
    exit /b 0
)

if "%CHOICE%"=="1" (
    echo.
    echo [INFO] Installing funasr ...
    ".venv\Scripts\python.exe" -m pip install "funasr"
    goto VERIFY_SENSEVOICE
)

if "%CHOICE%"=="2" (
    echo.
    echo [INFO] Installing transformers, accelerate, librosa ...
    ".venv\Scripts\python.exe" -m pip install "transformers" "accelerate" "librosa"
    goto VERIFY_AUDIO_LLM
)

if "%CHOICE%"=="3" (
    echo.
    echo [INFO] Installing funasr, transformers, accelerate, librosa ...
    ".venv\Scripts\python.exe" -m pip install "funasr" "transformers" "accelerate" "librosa"
    if errorlevel 1 goto FAIL
    ".venv\Scripts\python.exe" -c "import funasr, transformers, accelerate; print('[INFO] Installed OK')"
    if errorlevel 1 goto FAIL
    goto DONE
)

echo [ERROR] Invalid selection: %CHOICE%
pause
exit /b 1

:VERIFY_SENSEVOICE
if errorlevel 1 goto FAIL
".venv\Scripts\python.exe" -c "import funasr; print('[INFO] funasr version:', getattr(funasr, '__version__', 'ok'))"
if errorlevel 1 goto FAIL
goto DONE

:VERIFY_AUDIO_LLM
if errorlevel 1 goto FAIL
".venv\Scripts\python.exe" -c "import transformers, accelerate; print('[INFO] transformers version:', getattr(transformers, '__version__', 'ok'))"
if errorlevel 1 goto FAIL
goto DONE

:FAIL
echo.
echo [ERROR] Optional package installation failed.
echo         Note: Standard faster-whisper transcription works without these packages.
pause
exit /b 1

:DONE
echo.
echo [DONE] ASR Aux optional setup completed.
echo        Place models under models\asr_aux\ or download via the WebUI Guide/Search modal.
echo        (Restart run_webui.bat if WebUI is already running.)
pause
exit /b 0
