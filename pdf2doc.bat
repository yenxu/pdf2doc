@echo off
rem Double-click to open the app. Close the window to stop it.
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed. See https://docs.astral.sh/uv/
  pause
  exit /b 1
)
uv run pdf2doc app
rem Keep the window open after a failure, so the message can be read.
if errorlevel 1 pause
