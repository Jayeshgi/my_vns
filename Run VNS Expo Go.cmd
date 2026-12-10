@echo off
setlocal
cd /d "%~dp0"
set "VNS_PYTHON=%LOCALAPPDATA%\vns-onnx-plates\.venv\Scripts\python.exe"
if not exist "%VNS_PYTHON%" (
  echo Scanner environment missing. See frontend\mobile\README.md for setup.
  pause
  exit /b 1
)
"%VNS_PYTHON%" -m scripts.start_expo
if errorlevel 1 pause
