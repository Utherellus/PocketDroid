<p align="center"><img src="assets/icon.png" width="100" alt="PocketDroid logo"></p>

# PocketDroid

**Your real phone. Inside the game.**

PocketDroid connects a physical Android smartphone to the in-game phone in a compatible VODKA environment. It is an independent, unofficial experimental project, not affiliated with Rockstar Games, Take-Two, Google or the upstream projects.

## Features

- Headless low-latency Android video, up to 60 FPS
- Stereo audio forwarding and full-screen stretching
- Virtual touchscreen, taps, swipes and long presses
- Portable Windows launcher with device selection and mod management

## Requirements and installation

Windows x64, a compatible VODKA installation supplied by the user, and an Android device with USB debugging enabled. Audio capture generally requires Android 11 or newer; some apps block capture. Compatibility beyond the developer's tested setup is not yet established.

1. Extract the complete release archive; keep `_internal` beside the EXE.
2. Connect the phone and authorize USB debugging on the device.
3. Run `PocketDroid.exe`, select the folder containing `vodka.exe`, and click **Install mod** with the game closed.
4. Select your device, click **Start bridge**, and launch the game separately.
5. Open the in-game phone and press 7.

| Control | Action |
|---|---|
| 7 | Toggle display |
| 8 | Toggle touch mode |
| 9 | Android Home (touch mode) |
| Middle mouse | Tap / hold / drag |
| Right mouse | Android Back (touch mode) |

Stop ends the bridge; Uninstall removes only the installed PocketDroid DLL. Close the game before uninstalling. If display toggles become unsynchronized, restart both bridge and game. Logs are available via View log. Disable USB debugging when finished if not needed. Avoid exposing private phone content while recording or streaming.

## Build from source

Use Windows x64, Python 3.11, Visual Studio C++ x64 tools and a recent Windows SDK. Clone MinHook into `minhook` and run `BuildNative.bat` in the x64 Native Tools prompt. Create `.venv` using `py -3.11 -m venv .venv`, then `.venv\Scripts\python.exe -m pip install -r requirements.txt`. Run `Build.bat`, providing the folder containing the compiled DLL and venv, and a compatible scrcpy 5.0.1 folder. The result is `dist/PocketDroid`. Existing developers can reuse their known-working DLL and venv. Unpinned dependencies should be locked to the tested environment before release.

## Credits and licensing

Inspired by [Pocket-iOS-GTA6](https://github.com/FaZeBuns/Pocket-iOS-GTA6). Thanks to VODKA, scrcpy and MinHook developers. See [third-party notices](THIRD_PARTY_NOTICES.md). This source preparation kit is pending final license selection and redistribution review. No game files are included.
