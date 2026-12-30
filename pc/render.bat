@echo off
cd /d "%~dp0"
if "%~1"=="" goto usage
venv\Scripts\python mpds_render.py ROM.nds %*
echo.
pause
exit /b
:usage
echo Drag a score folder, a session folder or gtlo onto this file.
pause
