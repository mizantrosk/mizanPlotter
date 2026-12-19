@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python -m pip install pyserial==3.5) else (py -3 -m pip install pyserial==3.5)
pause
