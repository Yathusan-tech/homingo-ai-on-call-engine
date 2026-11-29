<#
.SYNOPSIS
    Optional PowerShell wrapper around `backend/run_server.py`.

.NOTE
    If PowerShell blocks `.ps1` scripts via ExecutionPolicy, run the Python launcher directly:
        .\.venv\Scripts\python.exe backend\run_server.py start
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "stop", "restart", "status", "logs", "serve")]
    [string]$Action = "status",

    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000,
    [int]$Tail = 40
)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$Runner = Join-Path $PSScriptRoot "run_server.py"

& $PythonExe $Runner $Action --host $BindHost --port $Port --tail $Tail
exit $LASTEXITCODE
