@echo off
setlocal
cd /d "%~dp0"
set "SCANNER_PYTHON=%LOCALAPPDATA%\vns-onnx-plates\.venv\Scripts\python.exe"
if not exist "%SCANNER_PYTHON%" (
  echo Scanner environment missing. See frontend\mobile\README.md for setup.
  pause
  exit /b 1
)
if not exist "frontend\mobile\dist\web-pc\index.html" (
  echo Building the PC interface...
  pushd frontend\mobile
  set "EXPO_PUBLIC_SCANNER_URL=http://127.0.0.1:8766"
  call npx.cmd --no-install expo export --platform web --output-dir dist/web-pc
  if errorlevel 1 (
    popd
    echo Build failed. Check the output above.
    pause
    exit /b 1
  )
  popd
)
echo Open http://127.0.0.1:8766/ in your browser.
echo Keep this window open while scanning. Press Ctrl+C to stop.
"%SCANNER_PYTHON%" -m uvicorn desktop_api:app --app-dir plate_recognition --host 127.0.0.1 --port 8766 --no-access-log
if errorlevel 1 pause
