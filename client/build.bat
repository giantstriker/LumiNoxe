@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Building LumiNoxe-Setup.exe (Zero external installer compilers) ===
python build_installer.py
if errorlevel 1 (
    echo [FAILED] Build exited with error.
    exit /b 1
)
echo === Output: dist\LumiNoxe-Setup.exe ===
