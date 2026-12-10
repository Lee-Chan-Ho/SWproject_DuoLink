function Resolve-DuoLinkPython {
    param([string]$PythonExe)
    if (-not $PythonExe) { $PythonExe=$env:DUOLINK_PYTHON }
    if (-not $PythonExe) { $PythonExe=Join-Path (Split-Path -Parent $PSScriptRoot) 'backend/.venv/Scripts/python.exe' }
    if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'Supply -PythonExe or DUOLINK_PYTHON for the frozen Python 3.13.2 environment.' }
    & $PythonExe -c 'import sys; sys.exit(0 if sys.version_info[:3] == (3,13,2) else 1)'
    if ($LASTEXITCODE -ne 0) { throw 'DuoLink requires the verified Python 3.13.2 environment.' }
    return (Resolve-Path -LiteralPath $PythonExe).Path
}