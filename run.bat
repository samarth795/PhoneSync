@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3"
) else (
  set "PY=python"
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating PhoneSync virtual environment...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)

".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail

if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul
  if %errorlevel%==0 (
    echo Building PhoneSync interface ^(first run only^)...
    pushd frontend
    call npm install --no-audit --no-fund
    call npm run build
    popd
  )
)

echo.
echo PhoneSync is starting at http://127.0.0.1:8765
echo Plug in your iPhone, unlock it, and tap Trust if asked.
echo Press Ctrl+C to stop.
echo.
".venv\Scripts\python.exe" -m backend.app
exit /b %errorlevel%

:fail
echo.
echo PhoneSync setup failed. Check that Python 3.11+ is installed and on PATH.
pause
exit /b 1
