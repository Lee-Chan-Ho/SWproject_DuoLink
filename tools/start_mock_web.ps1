[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port=5180,[string]$NodeExe)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    try {
        $taskPage=Invoke-WebRequest -Uri "http://127.0.0.1:$Port/src/PreviewApp.tsx" -TimeoutSec 3
        if ($taskPage.Content.Contains('/src/pages/AccountPage.tsx') -and $taskPage.Content.Contains('/src/pages/AdminPage.tsx')) {
            Write-Output "Existing DUOLINK preview is available: http://127.0.0.1:$Port/login";return
        }
    } catch {}
    throw "Port $Port is already in use. That process was left unchanged. Choose another -Port."
}
$taskLogs=Join-Path $taskRoot '.local/mock-web'
New-Item -ItemType Directory -Force -Path $taskLogs | Out-Null
$env:VITE_GAME_API_MODE='mock'
. (Join-Path $PSScriptRoot 'resolve_node.ps1')
$taskNode=Resolve-DuoLinkNode -NodeExe $NodeExe
$taskProcess=Start-Process -FilePath $taskNode -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',"$Port") -WorkingDirectory (Join-Path $taskRoot 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskLogs 'stdout.log') -RedirectStandardError (Join-Path $taskLogs 'stderr.log')
@{Pid=$taskProcess.Id;Url="http://127.0.0.1:$Port/login";Mode='mock'} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskLogs 'process.json') -Encoding utf8
for ($taskAttempt=0;$taskAttempt -lt 30;$taskAttempt++) {
    if ($taskProcess.HasExited) { throw 'Preview process exited. See .local/mock-web/stderr.log.' }
    try {
        $taskPage=Invoke-WebRequest -Uri "http://127.0.0.1:$Port/login" -TimeoutSec 1
        if ($taskPage.StatusCode -eq 200) { Write-Output "Started DUOLINK mock preview: http://127.0.0.1:$Port/login (PID $($taskProcess.Id))";return }
    } catch {}
    Start-Sleep -Milliseconds 200
}
throw 'Preview readiness was not confirmed. See .local/mock-web logs.'
