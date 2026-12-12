@echo off
setlocal
cd /d "%~dp0"
where cl >nul 2>nul || (echo Run from x64 Native Tools Command Prompt for Visual Studio. & exit /b 1)
if not exist minhook\include\MinHook.h (echo Clone https://github.com/TsudaKageyu/minhook into minhook first. & exit /b 1)
cl /c /O2 /I minhook\include minhook\src\buffer.c minhook\src\hook.c minhook\src\trampoline.c minhook\src\hde\hde64.c || exit /b 1
cl /LD /O2 /std:c++17 /EHsc /I minhook\include src\PocketDroid.cpp buffer.obj hook.obj trampoline.obj hde64.obj d3d12.lib user32.lib /link /OUT:PocketDroid.dll || exit /b 1
