$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip update failed.' }
    python -m pip install pyinstaller pillow
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller or Pillow install failed.' }

    python generate_icon.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed.' }

    python -m compileall -q leadfinder.py leadfinder_gui.py global_search.py leadfinder_global.py leadfinder_global_gui.py branding.py generate_icon.py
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
