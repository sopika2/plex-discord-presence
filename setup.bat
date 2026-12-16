@echo off
cd /d "%~dp0"
where py >nul 2>nul || (
  echo Python 3 is needed first: https://www.python.org/downloads/
  pause
  exit /b 1
)
rem Files from a downloaded zip are marked "from the internet"; without this
rem Windows shows a security warning every time the launcher opens Plex.
powershell -NoProfile -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse | Unblock-File"
echo Installing requirements...
py -3 -m pip install --quiet --disable-pip-version-check -r requirements.txt || (pause & exit /b 1)
py -3 setup_presence.py
pause
