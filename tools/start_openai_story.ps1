param(
    [string]$Runtime,
    [string]$PythonExe,
    [string]$NodeExe,
    [string]$Dependencies,
    [string]$Model = $env:DUOLINK_OPENAI_MODEL,
    [string]$ReasoningEffort = $env:DUOLINK_OPENAI_REASONING_EFFORT,
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [switch]$DebugTurns
)
$ErrorActionPreference = 'Stop'
if (-not $Model) { $Model = 'gpt-6.1-terra' }
if (-not $ReasoningEffort) { $ReasoningEffort = 'low' }
$source = Split-Path -Parent $PSScriptRoot
$siblings = Split-Path -Parent $source
# Read existing installations only. Never install or update an environment.
if (-not $PythonExe -and -not $env:DUOLINK_PYTHON) {
    $sharedPython = Join-Path $siblings 'SWproject_DuoLink_compatibility/.venv/Scripts/python.exe'
    if (Test-Path -LiteralPath $sharedPython) { $PythonExe = $sharedPython }
}
if (-not $NodeExe -and -not $env:DUOLINK_NODE) {
    $sharedNode = Join-Path $siblings 'SWproject_DuoLink_integration/.local/node-runtime/node-v24.15.0-win-x64/node.exe'
    if (Test-Path -LiteralPath $sharedNode) { $NodeExe = $sharedNode }
}
if (-not $Dependencies) {
    $Dependencies = Join-Path $source 'frontend/node_modules'
    if (-not (Test-Path -LiteralPath $Dependencies)) {
        $Dependencies = Join-Path $siblings 'SWproject_DuoLink_integration/frontend/node_modules'
    }
}
. (Join-Path $PSScriptRoot 'resolve_python.ps1')
. (Join-Path $PSScriptRoot 'resolve_node.ps1')
$PythonExe = Resolve-DuoLinkPython $PythonExe
$NodeExe = Resolve-DuoLinkNode $NodeExe
if (-not $Runtime) {
    $Runtime = Join-Path $siblings ('DuoLink-play/openai-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0,8))
}
$previousKey = $env:OPENAI_API_KEY
$secureKey = $null
$pointer = [IntPtr]::Zero
try {
    if (-not $env:OPENAI_API_KEY) {
        $secureKey = Read-Host 'OpenAI API key (hidden; not saved)' -AsSecureString
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
        $env:OPENAI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    $extra = @()
    if ($DebugTurns) { $extra += '--debug-turns' }
    & $PythonExe -B (Join-Path $PSScriptRoot 'openai_play.py') --runtime $Runtime --node $NodeExe --dependencies $Dependencies --model $Model --reasoning-effort $ReasoningEffort --backend-port $BackendPort --frontend-port $FrontendPort @extra
    if ($LASTEXITCODE -ne 0) { throw 'OpenAI play launcher stopped. Check the runtime logs; no dependencies were changed.' }
} finally {
    $env:OPENAI_API_KEY = $previousKey
    if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($secureKey) { $secureKey.Dispose() }
}
