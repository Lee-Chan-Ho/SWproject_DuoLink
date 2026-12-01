[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Comfy-Desktop/ComfyUI-Installs/ComfyUI'),
    [ValidateRange(1,65535)][int]$Port = 8188
)
$ErrorActionPreference = 'Stop'
$taskWorkspace = Split-Path -Parent $PSScriptRoot
$taskOutput = Join-Path $taskWorkspace '.local/generation-validation'
$taskPython = Join-Path $InstallRoot 'ComfyUI/.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { $taskPython = Join-Path $InstallRoot 'standalone-env/python.exe' }
$taskMain = Join-Path $InstallRoot 'ComfyUI/main.py'
if (-not (Test-Path -LiteralPath $taskPython) -or -not (Test-Path -LiteralPath $taskMain)) { throw 'Existing ComfyUI installation was not found.' }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    Write-Output "An existing listener is already using port $Port; no second process was started."
    return
}
$taskFolders = @('generation-comfy-output','generation-comfy-input','generation-comfy-user','generation-validation')
foreach ($taskFolder in $taskFolders) { New-Item -ItemType Directory -Force -Path (Join-Path $taskWorkspace ('.local/' + $taskFolder)) | Out-Null }
$taskArguments = @(('"'+$taskMain+'"'),'--listen','127.0.0.1','--port',"$Port",'--disable-dynamic-vram','--disable-auto-launch',
    '--extra-model-paths-config',('"' + (Join-Path $env:APPDATA 'Comfy Desktop/shared_model_paths.yaml') + '"'),
    '--output-directory',('"' + (Join-Path $taskWorkspace '.local/generation-comfy-output') + '"'),
    '--input-directory',('"' + (Join-Path $taskWorkspace '.local/generation-comfy-input') + '"'),
    '--user-directory',('"' + (Join-Path $taskWorkspace '.local/generation-comfy-user') + '"'))
$taskComfy = Start-Process -FilePath $taskPython -ArgumentList $taskArguments -WorkingDirectory (Join-Path $InstallRoot 'ComfyUI') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskOutput 'comfy.stdout.log') -RedirectStandardError (Join-Path $taskOutput 'comfy.stderr.log')
@{ComfyPid=$taskComfy.Id;Api="http://127.0.0.1:$Port";DynamicVram=$false;StartedAt=[DateTimeOffset]::UtcNow.ToString('o')} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskOutput 'comfy-process.json') -Encoding utf8
Write-Output "Started ComfyUI process $($taskComfy.Id); startup logs are in $taskOutput"
