param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8502
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path $PSScriptRoot).Path
$PythonCandidates = @(
    (Join-Path $ProjectRoot '.venv\Scripts\python.exe'),
    (Join-Path $ProjectRoot 'venv\Scripts\python.exe')
)
$PythonPath = $PythonCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $PythonPath) {
    throw 'Python was not found in .venv or venv. Create a project virtual environment first.'
}

& $PythonPath -c 'import streamlit, oracledb, pandas, yaml, plotly'
if ($LASTEXITCODE -ne 0) {
    throw 'Required Python imports are unavailable in the selected environment.'
}

$Listener = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
if ($Listener) {
    throw "Port $Port is already occupied. Use check_dashboard.ps1 or stop the existing dashboard before starting this project."
}

$HashProvider = [System.Security.Cryptography.SHA256]::Create()
try {
    $ProjectHash = [BitConverter]::ToString($HashProvider.ComputeHash([Text.Encoding]::UTF8.GetBytes($ProjectRoot))).Replace('-', '').Substring(0, 12)
}
finally {
    $HashProvider.Dispose()
}
$PidFile = Join-Path $env:TEMP "oracle-monitoring-dashboard-$ProjectHash.json"
$Process = Start-Process -FilePath $PythonPath -ArgumentList @(
    '-m', 'streamlit', 'run', 'app.py',
    '--server.address=127.0.0.1',
    "--server.port=$Port"
) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru
[pscustomobject]@{
    ProcessId = $Process.Id
    PythonPath = $PythonPath
    ProjectRoot = $ProjectRoot
    Port = $Port
} | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8

$EdgeCandidates = @(
    (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
    (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
    (Join-Path $env:LOCALAPPDATA 'Microsoft\Edge\Application\msedge.exe')
)
$EdgePath = $EdgeCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $EdgePath) {
    $EdgeCommand = Get-Command 'msedge.exe' -ErrorAction SilentlyContinue
    if ($EdgeCommand) { $EdgePath = $EdgeCommand.Source }
}
$Url = "http://localhost:$Port"
if ($EdgePath) {
    Start-Process -FilePath $EdgePath -ArgumentList $Url
}
else {
    Write-Output 'Microsoft Edge was not found; open the dashboard URL manually.'
}
Write-Output "Dashboard process started (PID $($Process.Id))."
Write-Output "URL: $Url"