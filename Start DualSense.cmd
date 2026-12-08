@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "from importlib.util import find_spec; from importlib.metadata import version; raise SystemExit(not all(find_spec(m) for m in ('pygame', 'pynput', 'faster_whisper', 'sounddevice', 'av', 'wordfreq', 'hid', 'sentencepiece', 'PIL', 'websocket')) or int(version('av').split('.')[0]) >= 19)"
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
if "%~1"=="--voice" (
    start "" ".venv\Scripts\pythonw.exe" main.py --voice
) else (
    start "" ".venv\Scripts\pythonw.exe" main.py
)
exit /b

:failed
echo Could not set up CouchSense. Check the error above.
pause
exit /b 1
