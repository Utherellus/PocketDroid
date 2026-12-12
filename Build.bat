@echo off
setlocal
cd /d "%~dp0"
set /p "DEV=Existing PocketDroid development folder [%USERPROFILE%\PocketDroid]: "
if not defined DEV set "DEV=%USERPROFILE%\PocketDroid"
set /p "SCR=Existing scrcpy 5.0.1 folder [%USERPROFILE%\Desktop\scrcpy-win64-v5.0.1]: "
if not defined SCR set "SCR=%USERPROFILE%\Desktop\scrcpy-win64-v5.0.1"
if not exist "%DEV%\.venv\Scripts\python.exe" goto fail
if not exist "%DEV%\PocketDroid.dll" goto fail
if not exist "%SCR%\scrcpy-server" goto fail
if not exist "%SCR%\adb.exe" goto fail
"%DEV%\.venv\Scripts\python.exe" -m pip install pyinstaller || goto fail
"%DEV%\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name PocketDroid --icon assets\icon.ico --collect-all av --collect-all sounddevice --collect-all _sounddevice_data --hidden-import win32gui --hidden-import win32con src\launcher.py || goto fail
copy /y "%DEV%\PocketDroid.dll" "dist\PocketDroid\PocketDroid.dll" || goto fail
mkdir "dist\PocketDroid\scrcpy" 2>nul
for %%F in (adb.exe AdbWinApi.dll AdbWinUsbApi.dll scrcpy-server) do (copy /y "%SCR%\%%F" "dist\PocketDroid\scrcpy\" || goto fail)
xcopy /e /i /y licenses "dist\PocketDroid\licenses" >nul
copy /y THIRD_PARTY_NOTICES.md "dist\PocketDroid\THIRD_PARTY_NOTICES.md" >nul
copy /y README.txt "dist\PocketDroid\README.txt" >nul
echo Build ready in dist\PocketDroid. Test before publishing.
pause
exit /b 0
:fail
echo Build failed. Check paths and errors above.
pause
exit /b 1
