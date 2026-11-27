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
if (-not (Test-Path $PidFile)) {
    Write-Output 'No project dashboard PID file was found.'
    exit 0
}

$Marker = Get-Content -Path $PidFile -Raw | ConvertFrom-Json
$RootId = [int]$Marker.ProcessId
$Port = if ($Marker.Port) { [int]$Marker.Port } else { 8501 }
$Processes = @(Get-CimInstance Win32_Process)
$Root = $Processes | Where-Object { $_.ProcessId -eq $RootId } | Select-Object -First 1
if (-not $Root) {
    Remove-Item -Path $PidFile -Force
    Write-Output 'The recorded dashboard process is no longer running.'
    exit 0
}

$ExpectedPython = [IO.Path]::GetFullPath([string]$Marker.PythonPath)
$RootExecutable = if ($Root.ExecutablePath) { [IO.Path]::GetFullPath([string]$Root.ExecutablePath) } else { '' }
$RootCommand = [string]$Root.CommandLine
if ($RootExecutable -ine $ExpectedPython -or $RootCommand -notmatch 'streamlit\s+run\s+app\.py' -or $RootCommand -notmatch "--server\.port=$Port") {
    throw "The recorded PID no longer matches this project's Streamlit process. It was not stopped."
}

$Owned = @($Root)
$Queue = [System.Collections.Generic.Queue[int]]::new()
$Queue.Enqueue($RootId)
while ($Queue.Count -gt 0) {
    $ParentId = $Queue.Dequeue()
    foreach ($Child in ($Processes | Where-Object { $_.ParentProcessId -eq $ParentId })) {
        $ChildCommand = [string]$Child.CommandLine
        if ($ChildCommand -match [regex]::Escape($ExpectedPython) -and
            $ChildCommand -match 'streamlit\s+run\s+app\.py' -and
            $ChildCommand -match "--server\.port=$Port") {
            $Owned += $Child
            $Queue.Enqueue([int]$Child.ProcessId)
        }
    }
}

foreach ($OwnedProcess in ($Owned | Sort-Object { $_.ParentProcessId -eq $RootId })) {
    Stop-Process -Id ([int]$OwnedProcess.ProcessId) -Force -ErrorAction SilentlyContinue
}
Remove-Item -Path $PidFile -Force
Write-Output "Stopped this project's dashboard process tree on port $Port."