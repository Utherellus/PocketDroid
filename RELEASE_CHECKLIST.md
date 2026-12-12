# Before publishing

- [ ] Confirm ownership and license for original PocketDroid code; add LICENSE and retain upstream notices.
- [ ] Review exact dependency redistribution terms (especially ADB and FFmpeg); add all required notices/source offers to dist/PocketDroid/licenses.
- [ ] Freeze tested environment with `.venv\Scripts\python.exe -m pip freeze > requirements-lock.txt`.
- [ ] Rebuild and test on Windows, including Start/Stop and another PC without Python.
- [ ] Add sanitized gameplay screenshot or demo; avoid private notifications and game assets in source distribution.
- [ ] Add `REVIEW-COMPLETE.txt` to dist/PocketDroid/licenses only after review.
- [ ] Run `powershell -NoProfile -ExecutionPolicy Bypass -File Package.ps1`.
- [ ] Upload source to GitHub, then create v1.0.0 release with ZIP and SHA256SUMS.txt.
