@echo off
setlocal
rem Run relative to this file, even when launched from another folder.
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%~dp0scripts\build.py" --desktop-shortcut
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo Python was not found. Install Python 3.12 or later with Tcl/Tk support.
        echo Enable the Python launcher or add Python to PATH during installation.
        pause
        exit /b 1
    )
    python "%~dp0scripts\build.py" --desktop-shortcut
)
set "build_result=%errorlevel%"
echo.
pause
exit /b %build_result%
