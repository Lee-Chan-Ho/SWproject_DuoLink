function Resolve-DuoLinkNode {
    param([string]$NodeExe)
    if (-not $NodeExe) { $NodeExe=$env:DUOLINK_NODE }
    $taskPortable=Join-Path (Split-Path -Parent $PSScriptRoot) '.local/node-runtime/node-v24.15.0-win-x64/node.exe'
    if (-not $NodeExe -and (Test-Path -LiteralPath $taskPortable)) { $NodeExe=$taskPortable }
    if (-not $NodeExe) { $NodeExe=(Get-Command node.exe -ErrorAction Stop).Source }
    if (-not (Test-Path -LiteralPath $NodeExe)) { throw 'Supply -NodeExe or DUOLINK_NODE for Node >=24.15.0 <25.' }
    & $NodeExe -e 'const [major,minor]=process.versions.node.split(/[.]/).map(Number);process.exit(major===24&&minor>=15?0:1)'
    if ($LASTEXITCODE -ne 0) { throw 'Frontend requires Node >=24.15.0 <25; the existing Node installation was not changed.' }
    return (Resolve-Path -LiteralPath $NodeExe).Path
}