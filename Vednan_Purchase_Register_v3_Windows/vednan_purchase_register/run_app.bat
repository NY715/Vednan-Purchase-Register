@echo off
cd /d "%~dp0"
python vednan_purchase_register.py
if errorlevel 1 pause
