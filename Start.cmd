@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 mizanPlotter.py
) else (
    python mizanPlotter.py
)
if errorlevel 1 pause
