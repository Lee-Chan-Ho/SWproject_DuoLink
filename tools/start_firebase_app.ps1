[CmdletBinding()]
param([string]$KeyPath,[string]$Project='duolink-jun',[int]$WebPort=5181,[int]$ApiPort=8010,[string]$RuntimeDirectory,[string]$PythonPath,[switch]$VoiceApi,[ValidateSet('signup-ko-v2')][string]$SignupPolicyVersion)
$ErrorActionPreference='Stop'
$taskRoot=Split-Path -Parent $PSScriptRoot
$taskFolder=if ($RuntimeDirectory) { [IO.Path]::GetFullPath($RuntimeDirectory) } else { Join-Path $taskRoot '.local/firebase' }
New-Item -ItemType Directory -Force -Path $taskFolder | Out-Null
$taskConfig=Join-Path $taskFolder 'connection.json'
if (-not $KeyPath -and (Test-Path -LiteralPath $taskConfig)) { $KeyPath=(Get-Content -LiteralPath $taskConfig -Raw | ConvertFrom-Json).key_path }
if (-not $KeyPath -or -not (Test-Path -LiteralPath $KeyPath)) { throw 'Supply the existing service-account file path with -KeyPath.' }
foreach ($taskPort in @($WebPort,$ApiPort)) { if (Get-NetTCPConnection -State Listen -LocalPort $taskPort -ErrorAction SilentlyContinue) { throw "Port $taskPort is occupied; existing processes were left unchanged." } }
@{project_id=$Project;key_path=$KeyPath} | ConvertTo-Json | Set-Content -LiteralPath $taskConfig -Encoding utf8
$env:GOOGLE_APPLICATION_CREDENTIALS=$KeyPath
$env:DUOLINK_FIREBASE_AUTH='1';$env:DUOLINK_FIREBASE_PROJECT_ID=$Project
$env:DUOLINK_DATABASE_PATH=(Join-Path $taskFolder 'media.sqlite');$env:DUOLINK_ASSET_DIRECTORY=(Join-Path $taskFolder 'assets')
$env:DUOLINK_GENERATION='1';$env:DUOLINK_DEV_OLLAMA='0';$env:DUOLINK_STORAGE='disabled'
$env:DUOLINK_RUNTIME_DIRECTORY=$taskFolder
$env:DUOLINK_VOICE=if ($VoiceApi) { '1' } else { '0' }
$env:DUOLINK_VOICE_ENGINE_CONFIGURED='0';$env:DUOLINK_VOICE_DIRECTORY=(Join-Path $taskFolder 'voice')
if ($SignupPolicyVersion) { $env:DUOLINK_FIREBASE_SIGNUP_POLICY=$SignupPolicyVersion } else { Remove-Item Env:DUOLINK_FIREBASE_SIGNUP_POLICY -ErrorAction SilentlyContinue }
$taskPython=if ($PythonPath) { [IO.Path]::GetFullPath($PythonPath) } else { Join-Path $taskRoot 'backend/.venv/Scripts/python.exe' }
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Supply an existing backend interpreter with -PythonPath. No environment is installed automatically.' }
$taskApi=Start-Process -FilePath $taskPython -ArgumentList @(('"'+(Join-Path $taskRoot 'tools/serve_firebase.py')+'"'),'--port',"$ApiPort") -WorkingDirectory $taskRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskFolder 'api.stdout.log') -RedirectStandardError (Join-Path $taskFolder 'api.stderr.log')
Remove-Item Env:GOOGLE_APPLICATION_CREDENTIALS
$env:VITE_AUTH_MODE='firebase';$env:VITE_GAME_API_MODE='mock';$env:DUOLINK_API_TARGET="http://127.0.0.1:$ApiPort"
$taskWeb=Start-Process -FilePath (Get-Command node).Source -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',"$WebPort") -WorkingDirectory (Join-Path $taskRoot 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $taskFolder 'web.stdout.log') -RedirectStandardError (Join-Path $taskFolder 'web.stderr.log')
@{WebPid=$taskWeb.Id;ApiLauncherPid=$taskApi.Id;Web="http://127.0.0.1:$WebPort/login";Api="http://127.0.0.1:$ApiPort"} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskFolder 'processes.json') -Encoding utf8
Write-Output "Started Firebase login web on $WebPort and API on $ApiPort. GPU workers/Storage/Analytics remain disabled."
