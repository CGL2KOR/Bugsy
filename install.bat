@echo off
rem Installs what Bugsy needs, then each optional extra on its own.
cd /d "%~dp0"
python -m pip install --upgrade -r requirements.txt
if errorlevel 1 (
    echo.
    echo Could not install the required packages - see the messages above.
    pause
    exit /b 1
)
echo.
echo Installing optional extras (a "skipped" one just means that feature stays off):
for %%P in (onnxruntime trimesh pywin32) do (
    python -m pip install --upgrade %%P >nul 2>nul && (echo   %%P  installed) || (echo   %%P  skipped - not available for this Python version)
)
echo.
echo All set. Start Bugsy with run.bat
pause
