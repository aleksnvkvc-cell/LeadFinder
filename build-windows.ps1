$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    python -m PyInstaller --onefile --name LeadFinder leadfinder.py
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller build failed.' }
    python -m PyInstaller --onefile --windowed --name LeadFinder-GUI leadfinder_gui.py
    if ($LASTEXITCODE -ne 0) { throw 'LeadFinder GUI build failed.' }
} finally {
    Pop-Location
}
