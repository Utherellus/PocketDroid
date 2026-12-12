$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$src = 'dist\PocketDroid'
foreach ($f in @('PocketDroid.exe','PocketDroid.dll','scrcpy\adb.exe','scrcpy\scrcpy-server','_internal','licenses')) { if (!(Test-Path (Join-Path $src $f))) { throw "Missing $f" } }
if (!(Test-Path 'dist\PocketDroid\licenses\REVIEW-COMPLETE.txt')) { throw 'Complete dependency license review and add REVIEW-COMPLETE.txt to dist\PocketDroid\licenses before packaging.' }
New-Item -ItemType Directory -Force release | Out-Null
$zip = 'release\PocketDroid_v1.0.0_win64.zip'
Compress-Archive -Path $src -DestinationPath $zip -Force
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash  PocketDroid_v1.0.0_win64.zip" | Set-Content release\SHA256SUMS.txt -Encoding ascii
Write-Host "Created $zip"
