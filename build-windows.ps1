$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m pip install pyinstaller pillow google-auth-oauthlib requests
    if ($LASTEXITCODE -ne 0) { throw 'Dependencies failed.' }
    python generate_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon failed.' }
    $buildSha = $env:GITHUB_SHA
    if (-not $buildSha) {
        try { $buildSha = (git rev-parse HEAD 2>$null).Trim() } catch { $buildSha = '' }
    }
    if ($buildSha -notmatch '^[0-9a-fA-F]{40}$') { $buildSha = '' }
    Set-Content -Path build_info.py -Value "BUILD_SHA = '$buildSha'" -Encoding utf8
    python -m compileall -q leadfinder.py leadfinder_gui.py global_search.py leadfinder_global.py leadfinder_global_gui.py branding.py updates.py build_info.py generate_icon.py morpheus_search.py morpheus_mailer.py morpheus_secure_settings.py morpheus_google_oauth.py morpheus_autopilot.py business_activity.py updater_v1.py
    if ($LASTEXITCODE -ne 0) { throw 'Compilation failed.' }
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    python -m PyInstaller --noconfirm --clean --onefile --windowed --name "Morpheus" --icon "assets/morpheus.ico" --add-data "assets;assets" --collect-submodules google_auth_oauthlib --collect-submodules google.auth --collect-submodules google.oauth2 leadfinder_global_gui.py
    if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
    if (-not (Test-Path 'dist/Morpheus.exe')) { throw 'Missing EXE.' }
    Write-Host 'Built dist/Morpheus.exe'
} finally {
    Pop-Location
}
