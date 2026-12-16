@echo off
cd /d "%~dp0"
where py >nul 2>nul || (
  echo Python 3 is needed first: https://www.python.org/downloads/
  pause
  exit /b 1
)
echo Installing requirements...
py -3 -m pip install --quiet --disable-pip-version-check -r requirements.txt || (pause & exit /b 1)
py -3 setup_presence.py
pause
