param([int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Run setup.ps1 first to create the Python environment.'
}
Write-Host "Zhiye workspace: http://127.0.0.1:$Port" -ForegroundColor Green
& $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
