@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv
.venv\Scripts\python -c "import fastapi, uvicorn, multipart, yt_dlp, deno, imageio_ffmpeg, PIL" >nul 2>&1 || .venv\Scripts\python -m pip install -r requirements.txt
rem Keep the video reader up to date, since Facebook and YouTube change often. Skipped when offline.
echo Checking for video reader updates...
.venv\Scripts\python -m pip install -q -U --retries 0 --timeout 5 "yt-dlp[default]" >nul 2>&1
.venv\Scripts\python app.py
pause
