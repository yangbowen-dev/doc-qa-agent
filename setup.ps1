param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
& $Python -c "import sys; assert (3,11) <= sys.version_info[:2] <= (3,13), 'Use Python 3.11-3.13'"
if ($LASTEXITCODE -ne 0) { throw 'Please provide Python 3.11-3.13 using -Python.' }
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { & $Python -m venv .venv }
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
Write-Host 'Set DEEPSEEK_API_KEY in .env, then run .\start.ps1' -ForegroundColor Green
