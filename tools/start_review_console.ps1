[CmdletBinding()]
param([string]$Database,[string]$Assets,[int]$Port=8766,[switch]$Open,[switch]$Standalone,[string]$PythonExe)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
if (-not $Database) { $Database=Join-Path $taskRoot '.local/app-dev/media.sqlite' }
if (-not $Assets) { $Assets=Join-Path $taskRoot '.local/app-dev/assets' }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) { throw "Port $Port is already in use; stop the previous console before creating a fresh session." }
$taskLogs=Join-Path $taskRoot '.local/review-console'
New-Item -ItemType Directory -Force -Path $taskLogs | Out-Null
$taskArgs=@(('"'+(Join-Path $taskRoot 'tools/serve_review.py')+'"'),'--database',('"'+$Database+'"'),'--assets',('"'+$Assets+'"'),'--port',"$Port")
if ($Open -and -not $Standalone) { throw '-Open is only available with -Standalone for the isolated developer console.' }
if ($Standalone) { $taskArgs+='--standalone' }
if ($Open) { $taskArgs+='--open' }
. (Join-Path $PSScriptRoot 'resolve_python.ps1')
$taskPython=Resolve-DuoLinkPython -PythonExe $PythonExe
$taskProcess=Start-Process -FilePath $taskPython -ArgumentList $taskArgs -WorkingDirectory $taskRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskLogs 'stdout.log') -RedirectStandardError (Join-Path $taskLogs 'stderr.log')
$taskLaunchPath=if ($Standalone) { '/review' } else { '/docs' }
@{Pid=$taskProcess.Id;Url="http://127.0.0.1:$Port$taskLaunchPath"} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskLogs 'process.json') -Encoding utf8
Write-Output "Started review API/development-console process $($taskProcess.Id); GPU workers remain stopped."
