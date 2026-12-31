# Run in a fresh Windows account or CI runner. Never replace a user's existing install.
param([string]$Dist = (Join-Path $PSScriptRoot '..\dist'))
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\Digital Film'
$start = Join-Path ([Environment]::GetFolderPath('Programs')) 'Digital Film.lnk'
$reg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\DigitalFilm'
if ((Test-Path $root) -or (Test-Path $reg) -or (Test-Path $start)) {
    throw 'Run this test in a fresh account without Digital Film installed.'
}
$files = @(Get-ChildItem -LiteralPath $Dist -Filter 'Digital-Film-Setup-*-x64.exe')
if ($files.Count -ne 1) { throw 'Expected one installer in dist.' }
$setup = $files[0].FullName
$expected = (Get-Content -LiteralPath "$setup.sha256" -Raw).Split(' ')[0]
if ((Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash -ne $expected) {
    throw 'Incorrect installer checksum.'
}
$process = Start-Process -FilePath $setup -ArgumentList '/S' -Wait -PassThru
if ($process.ExitCode -ne 0) { throw "Setup failed with exit code $($process.ExitCode)." }
foreach ($item in @($start, $reg, "$root\DigitalFilm.exe", "$root\Uninstall.exe", "$root\app\index.html")) {
    if (-not (Test-Path -LiteralPath $item)) { throw "Missing install item $item" }
}
$version = ((Get-Content (Join-Path $PSScriptRoot 'version.nsh') -Raw) -split '"')[1]
if ((Get-ItemProperty -LiteralPath $reg).DisplayVersion -ne $version -or
    $files[0].Name -ne "Digital-Film-Setup-$version-x64.exe") {
    throw 'Installer version mismatch.'
}
& "$root\runtime\python.exe" -B -c 'import sys; sys.path.insert(0, sys.argv[1]); import app; sys.exit(0 if app.VERSION == sys.argv[2] else 1)' "$root\app" $version
if ($LASTEXITCODE -ne 0) { throw 'Installed editor version mismatch.' }
& "$root\runtime\python.exe" -B "$root\app\desktop.py" --self-test
if ($LASTEXITCODE -ne 0) { throw 'Installed image processor self-test failed.' }
$runTests = 'import sys, unittest; sys.path.insert(0, sys.argv[1]); suite=unittest.defaultTestLoader.discover(sys.argv[2]); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())'
# Run the repository tests from outside the installed application directory.
$tests = Join-Path ([IO.Path]::GetTempPath()) ('DigitalFilmTests-' + [Guid]::NewGuid())
if (Test-Path $tests) { throw 'Expected a clean test directory.' }
New-Item -ItemType Directory -Path $tests | Out-Null
Copy-Item (Join-Path $PSScriptRoot '..\test_*.py') -Destination $tests
& "$root\runtime\python.exe" -B -c $runTests "$root\app" $tests
if ($LASTEXITCODE -ne 0) { throw 'Installed renderer tests failed.' }
Remove-Item -Path (Join-Path $tests 'test_*.py')
[IO.Directory]::Delete($tests, $false)
$marker = Join-Path $root 'unrelated-test-file.txt'
Set-Content -LiteralPath $marker -Value 'Keep'
$uninstall = Start-Process -FilePath "$root\Uninstall.exe" -ArgumentList '/S' -Wait -PassThru
if ($uninstall.ExitCode -ne 0) { throw "Uninstaller exited with $($uninstall.ExitCode)." }
for ($count = 0; $count -lt 45 -and (Test-Path "$root\Uninstall.exe"); $count++) {
    Start-Sleep -Seconds 1
}
foreach ($item in @($start, $reg, "$root\DigitalFilm.exe", "$root\Uninstall.exe", "$root\app", "$root\runtime")) {
    if (Test-Path -LiteralPath $item) { throw "Uninstall left $item" }
}
if ((Get-Content $marker) -ne 'Keep') { throw 'An unrelated file was removed.' }
Remove-Item -LiteralPath $marker
[IO.Directory]::Delete($root, $false)
Write-Host 'Installation, rendering and clean removal passed.'
