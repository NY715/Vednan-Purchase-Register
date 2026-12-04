@echo off
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m PyInstaller --noconfirm --clean --windowed --name "Vednan Purchase Register" vednan_purchase_register.py
if errorlevel 1 (
  echo Build failed. Review the error above.
  pause
  exit /b 1
)
echo.
echo Build complete. Your application is in the dist folder.
echo Copy the entire "Vednan Purchase Register" folder from dist to the target computer.
pause
