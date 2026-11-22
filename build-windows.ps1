$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip update failed.' }
    python -m pip install pyinstaller pillow
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller or Pillow install failed.' }

    python generate_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed.' }

    # Embed the exact source commit in the executable for update comparisons.
    $buildSha = $env:GITHUB_SHA
    if (-not $buildSha) {
        try { $buildSha = (git rev-parse HEAD 2>$null).Trim() } catch { $buildSha = '' }
    }
    if ($buildSha -notmatch '^[0-9a-fA-F]{40}
    if ($LASTEXITCODE -ne 0) { throw 'Python compilation failed.' }
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed.' }

    python -m PyInstaller --noconfirm --clean --onefile --windowed --name "LeadFinder-AI" --icon "assets/leadfinder.ico" --add-data "assets;assets" leadfinder_gui.py
    if ($LASTEXITCODE -ne 0) { throw 'LeadFinder AI Windows build failed.' }
    if (-not (Test-Path 'dist/LeadFinder-AI.exe')) { throw 'EXE is missing from dist.' }

    Write-Host 'Successfully created dist/LeadFinder-AI.exe'
} finally {
    Pop-Location
}
) { $buildSha = '' }
    Set-Content -Path build_info.py -Value "BUILD_SHA = '$buildSha'" -Encoding utf8

    python -m compileall -q leadfinder.py leadfinder_gui.py global_search.py leadfinder_global.py leadfinder_global_gui.py branding.py updates.py build_info.py generate_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Python compilation failed.' }
    python -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Python tests failed.' }

    python -m PyInstaller --noconfirm --clean --onefile --windowed --name "LeadFinder-AI" --icon "assets/leadfinder.ico" --add-data "assets;assets" leadfinder_gui.py
    if ($LASTEXITCODE -ne 0) { throw 'LeadFinder AI Windows build failed.' }
    if (-not (Test-Path 'dist/LeadFinder-AI.exe')) { throw 'EXE is missing from dist.' }

    Write-Host 'Successfully created dist/LeadFinder-AI.exe'
} finally {
    Pop-Location
}
