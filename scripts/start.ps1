$ErrorActionPreference = 'Stop'
$studioRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $studioRoot
$studioPython = Join-Path $studioRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $studioPython)) {
    $studioPython = Join-Path $studioRoot '.tools\python\python.exe'
}
if (-not (Test-Path -LiteralPath $studioPython)) {
    $studioPython = (Get-Command python -ErrorAction Stop).Source
}
if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
    throw 'Build the UI first: cd frontend; npm ci; npm run build'
}
& $studioPython -m server.launch
exit $LASTEXITCODE
