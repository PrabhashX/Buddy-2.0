@echo off
setlocal
cd /d "%~dp0"
set "buddy_action=panel"
if /I "%~1"=="demo" set "buddy_action=demo"
py -3 -c "import sys;sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
    py -3 -m buddy %buddy_action%
    goto finished
)
python -c "import sys;sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
    python -m buddy %buddy_action%
    goto finished
)
echo Install 64-bit Python from https://www.python.org/downloads/windows/ with Tcl/Tk enabled.
pause
exit /b 2
:finished
if errorlevel 1 (
    echo BUDDY could not start. Read the error above or use the offline demo in README.md.
    pause
    exit /b 1
)
exit /b 0
