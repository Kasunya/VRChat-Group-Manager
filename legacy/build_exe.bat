@echo off
cd /d "%~dp0"
echo === VRChat Group Manager: EXE bauen ===
echo Arbeitsordner: %cd%

set "SCRIPT="
for /f "delims=" %%F in ('dir /b /o-d vrchat_group_manager*.py 2^>nul') do if not defined SCRIPT set "SCRIPT=%%F"
if not defined SCRIPT (
    echo FEHLER: Keine Datei vrchat_group_manager*.py in diesem Ordner gefunden.
    pause
    exit /b 1
)
echo Verwende Script: %SCRIPT%

echo Raeume alten Build auf ...
taskkill /f /im VRChatGroupManager.exe >nul 2>&1
if exist build rmdir /s /q build
if exist dist\VRChatGroupManager.exe del /f /q dist\VRChatGroupManager.exe

set PY=python
where python >nul 2>&1 || set PY=py

%PY% -m pip install customtkinter vrchatapi pyinstaller pillow
if errorlevel 1 (
    echo Installation fehlgeschlagen. Ist Python installiert?
    pause
    exit /b 1
)

%PY% -m PyInstaller --noconfirm --onefile --windowed --name VRChatGroupManager --collect-all customtkinter --collect-submodules vrchatapi "%SCRIPT%"
if errorlevel 1 (
    echo.
    echo Build fehlgeschlagen. Mach einen Screenshot der Meldung oben.
    pause
    exit /b 1
)

echo.
echo Fertig! Die Datei liegt hier: %cd%\dist\VRChatGroupManager.exe
pause
