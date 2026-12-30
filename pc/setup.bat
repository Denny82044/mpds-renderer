@echo off
cd /d "%~dp0"
py -m venv venv || goto failed
venv\Scripts\python -m pip install py-desmume==0.0.9 pillow imageio-ffmpeg || goto failed
echo.
echo Setup finished.
pause
exit /b
:failed
echo.
echo Setup failed. Open an issue on GitHub with a picture of the text above.
pause
