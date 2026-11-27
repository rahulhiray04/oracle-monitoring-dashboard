$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path $PSScriptRoot).Path
$HashProvider = [System.Security.Cryptography.SHA256]::Create()
try {
    $ProjectHash = [BitConverter]::ToString($HashProvider.ComputeHash([Text.Encoding]::UTF8.GetBytes($ProjectRoot))).Replace('-', '').Substring(0, 12)
}
finally {
    $HashProvider.Dispose()
}
$PidFile = Join-Path $env:TEMP "oracle-monitoring-dashboard-$ProjectHash.json"
$ProcessId = $null
$IsRunning = $false
$Port = 8501
if (Test-Path $PidFile) {
    $Marker = Get-Content -Path $PidFile -Raw | ConvertFrom-Json
    $RootId = [int]$Marker.ProcessId
    if ($Marker.Port) { $Port = [int]$Marker.Port }
    $Processes = @(Get-CimInstance Win32_Process)
    $Root = $Processes | Where-Object { $_.ProcessId -eq $RootId } | Select-Object -First 1
    if ($Root) {
        $ExpectedPython = [IO.Path]::GetFullPath([string]$Marker.PythonPath)
        $RootExecutable = if ($Root.ExecutablePath) { [IO.Path]::GetFullPath([string]$Root.ExecutablePath) } else { '' }
        $RootCommand = [string]$Root.CommandLine
        if ($RootExecutable -ieq $ExpectedPython -and
            $RootCommand -match 'streamlit\s+run\s+app\.py' -and
            $RootCommand -match "--server\.port=$Port") {
            $IsRunning = $true
            $ProcessId = $RootId
            foreach ($Process in $Processes) {
                if ($Process.ParentProcessId -eq $RootId -and
                    [string]$Process.CommandLine -match [regex]::Escape($ExpectedPython) -and
                    [string]$Process.CommandLine -match 'streamlit\s+run\s+app\.py' -and
                    [string]$Process.CommandLine -match "--server\.port=$Port") {
                    $IsRunning = $true
                    if ($ProcessId -eq $RootId) { $ProcessId = [int]$Process.ProcessId }
                }
            }
        }
    }
}
$Listener = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue | Select-Object -First 1
[pscustomobject]@{
    ProjectProcessRunning = $IsRunning
    ProcessId = if ($IsRunning) { $ProcessId } else { $null }
    PortListening = [bool]$Listener
    Port = $Port
    DashboardUrl = "http://localhost:$Port"
} | Format-List