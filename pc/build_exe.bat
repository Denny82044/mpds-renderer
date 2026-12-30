@echo off
cd /d "%~dp0"
if not exist venv\Scripts\python.exe echo Run setup.bat first. & goto failed
if not exist desmume.dll echo desmume.dll is missing from this folder. & goto failed
venv\Scripts\python -m pip install --upgrade pyinstaller || goto failed
venv\Scripts\python -m PyInstaller --onefile --clean --noconfirm --name MPDS-Renderer ^
  --add-binary "desmume.dll;." --add-binary "SDL2.dll;." ^
  --hidden-import mpds_menu --hidden-import mpds_ftpd --hidden-import tkinter.filedialog ^
  --collect-all desmume --collect-all imageio_ffmpeg mpds_render.py || goto failed
echo.
echo Done: your program is dist\MPDS-Renderer.exe
pause
exit /b
:failed
echo.
echo Build failed. Open an issue on GitHub with a picture of the text above.
pause
