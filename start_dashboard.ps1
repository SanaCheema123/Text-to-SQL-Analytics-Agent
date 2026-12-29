# Starts the Ask Your Database dashboard again. Keep this window open while you use it. Ctrl+C stops it.
$Desktop   = [Environment]::GetFolderPath("Desktop")
$Downloads = Join-Path $env:USERPROFILE "Downloads"
$Project   = Join-Path $Desktop "ask-your-database"
$Python    = Join-Path $env:LOCALAPPDATA "ask-your-database\venv\Scripts\python.exe"
$Port      = 8100

function Green($Text) { Write-Host "GREEN  $Text" -ForegroundColor Green }
function Red($Text)   { Write-Host "RED    $Text" -ForegroundColor Red; exit 1 }

if (-not (Test-Path -LiteralPath (Join-Path $Project "run.py"))) { Red "ask-your-database is not on the Desktop. Run Database_setup.ps1 first" }
if (-not (Test-Path -LiteralPath $Python)) { Red "the Python environment is missing. Run Database_setup.ps1 first" }
Set-Location -LiteralPath $Project

# Keep one copy of this script in the project and remove old downloads of it
$Keep = Join-Path $Project "start_dashboard.ps1"
if ($PSCommandPath -and $PSCommandPath -ne $Keep) { Copy-Item -LiteralPath $PSCommandPath -Destination $Keep -Force }
Get-ChildItem -LiteralPath $Downloads -File -Filter "Database_start*.ps1" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue

# Stop an older dashboard that still holds the port
$Old = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($Old) { $Old | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Seconds 2; Green "old dashboard stopped" }

# Quick check that the libraries still load (nothing is downloaded)
& $Python -c "import flask, waitress, requests" 2>$null
if ($LASTEXITCODE -ne 0) { Red "the libraries do not load. Run Database_setup.ps1 again" }
Green "libraries ready"

$Server = Start-Process $Python -ArgumentList "run.py dashboard --port $Port" -WorkingDirectory $Project -NoNewWindow -PassThru
try {
    $Up = $false
    for ($i = 0; $i -lt 30 -and -not $Up; $i++) {
        Start-Sleep -Seconds 1
        try { Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Port/api/status" -TimeoutSec 5 | Out-Null; $Up = $true } catch { }
        if ($Server.HasExited) { Red "the dashboard stopped while starting. Send the lines above in the chat" }
    }
    if (-not $Up) { Red "the dashboard did not answer on port $Port" }
    Green "dashboard is ready at http://127.0.0.1:$Port"
    Start-Process "http://127.0.0.1:$Port"
    Write-Host "Keep this window open. Press Ctrl+C to stop the dashboard."
    Wait-Process -Id $Server.Id
}
finally { if (-not $Server.HasExited) { Stop-Process -Id $Server.Id -Force } }
