@echo off
chcp 65001 >nul
title SmartEdu - exe жинау
cd /d "%~dp0"
echo SmartEdu.exe жиналып жатыр. Интернет қажет, 2-5 минут кетеді...
py -3 -m pip install --upgrade pyinstaller pywebview openai python-dotenv
if errorlevel 1 goto fail
py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name SmartEdu --icon SmartEdu\desktop\icon.ico --paths SmartEdu --add-data "SmartEdu\web:web" SmartEdu\desktop.py
if errorlevel 1 goto fail
echo.
echo ДАЙЫН: dist\SmartEdu.exe
start "" explorer "%~dp0dist"
pause
exit /b 0
:fail
echo.
echo [ҚАТЕ] exe жиналмады. Жоғарыдағы хабарламаның суретін жіберіңіз.
pause
exit /b 1
