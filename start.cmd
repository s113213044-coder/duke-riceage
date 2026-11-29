@echo off
setlocal
cd /d "%~dp0"
if exist "%ProgramFiles%\nodejs\node.exe" set "PATH=%ProgramFiles%\nodejs;%PATH%"
set "FRIDGE_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "FRIDGE_PYTHON=.venv\Scripts\python.exe"
"%FRIDGE_PYTHON%" -c "import flask, PIL, tzdata" >nul 2>&1
if errorlevel 1 (
    "%FRIDGE_PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
node -e "require('zxing-wasm/reader'); require('tesseract.js')" >nul 2>&1
if errorlevel 1 (
    call npm ci --ignore-scripts
    if errorlevel 1 goto failed
)
"%FRIDGE_PYTHON%" serve.py
if "%ERRORLEVEL%"=="2" (
    pause
    exit /b 0
)
if errorlevel 1 goto failed
exit /b 0

:failed
echo Startup failed. Check the error above.
pause
exit /b 1
