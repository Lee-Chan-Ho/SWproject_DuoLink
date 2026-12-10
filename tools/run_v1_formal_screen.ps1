param(
    [ValidateSet('lr5e-6-b1','lr5e-6-b4','lr1e-5-b1','lr1e-5-b4','lr2e-5-b1','lr2e-5-b4')]
    [string]$Run,
    [switch]$Resume,
    [ValidateSet(10, 15, 20)]
    [int]$Epochs = 10,
    [switch]$Supplemental
)

$ErrorActionPreference = 'Stop'
if ($Resume -and -not $Run) { throw 'Specify a run to resume.' }
if ($Epochs -gt 10 -and -not $Resume) {
    throw 'Extending to 15 or 20 epochs requires -Run and -Resume.'
}
if ($Supplemental -and (-not $Resume -or $Epochs -ne 15)) {
    throw 'The supplemental run resumes a copy of an epoch-10 checkpoint through epoch 15.'
}

$frontend = Split-Path -Parent $PSScriptRoot
$lab = (Resolve-Path (Join-Path $frontend '.local/voice-lab')).Path
$trainer = Join-Path $frontend 'voice-engine/train_v1.py'
$python = 'C:/AI/Qwen3-TTS/.venv/Scripts/python.exe'
$model = 'C:/AI/Qwen3-TTS/models/Qwen3-TTS-12Hz-0.6B-Base'
$cache = Join-Path $lab 'v1-followup-runtime'
$output = Join-Path $lab 'v1-formal-screen'
if ($Supplemental) { $output = Join-Path $output 'supplemental-15' }
$env:NUMBA_CACHE_DIR = Join-Path $cache 'numba'
$env:TEMP = Join-Path $cache 'temp'
$env:TMP = $env:TEMP
$env:PYTHONUNBUFFERED = '1'

$matrix = foreach ($rate in '5e-6', '1e-5', '2e-5') {
    foreach ($batch in 1, 4) {
        [ordered]@{ name = "lr$rate-b$batch"; lr = $rate; batch = $batch }
    }
}

$common = @($trainer, '--model', $model, '--pool', (Join-Path $lab 'aihub542-qwen-pool'),
    '--splits', (Join-Path $lab 'aihub542-v1-splits'), '--epochs', [string]$Epochs, '--seed', '542',
    '--train-per-speaker', '64', '--validation-per-speaker', '8', '--max-seconds', '8')

if ($Run) {
    $matrix = @($matrix | Where-Object { $_.name -eq $Run })
}

$plans = foreach ($trial in $matrix) {
    $target = Join-Path $output $trial.name
    $arguments = $common + @('--output', $target, '--lr', $trial.lr,
        '--gradient-accumulation-steps', [string]$trial.batch)
    if ($Run) {
        if ($Resume) {
            $statePath = Join-Path $target 'latest-state.pt'
            $progressPath = Join-Path $target 'progress.json'
            if (-not (Test-Path -LiteralPath $statePath -PathType Leaf) -or
                -not (Test-Path -LiteralPath $progressPath -PathType Leaf)) {
                throw "No saved training state for $Run."
            }
            $progress = Get-Content -LiteralPath $progressPath -Raw | ConvertFrom-Json
            if ($Epochs -gt 10 -and $progress.epoch -lt ($Epochs - 5)) {
                throw "Complete epoch $($Epochs - 5) before extending $Run to $Epochs."
            }
            if ($progress.epoch -gt $Epochs) {
                throw "The requested epoch is behind the saved progress for $Run."
            }
            $arguments += '--resume'
        }
        $logDir = Join-Path $output 'logs'
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
        & $python -X utf8 -B @arguments 2>&1 | Tee-Object -FilePath (Join-Path $logDir "$Run-epochs$Epochs-$stamp.log")
        if ($LASTEXITCODE -ne 0) { throw "Training failed for $Run with exit code $LASTEXITCODE." }
        return
    }

    $json = & $python -X utf8 -B @arguments --plan-only
    if ($LASTEXITCODE -ne 0) { throw "CPU preflight failed for $($trial.name)." }
    $plan = $json | ConvertFrom-Json
    $batch = if ($plan.gradient_accumulation_steps) { $plan.gradient_accumulation_steps } else { 1 }
    if ($plan.objective -ne 'aligned-subcodebooks' -or $plan.train.targets -ne 3328 -or
        $plan.validation.targets -ne 56 -or $plan.batch_size -ne 1 -or $batch -ne $trial.batch) {
        throw "Unexpected preflight plan for $($trial.name)."
    }
    [ordered]@{
        run = $trial.name; output = $target; epochs = $Epochs
        optimizer_updates_per_epoch = [int][Math]::Ceiling(3328 / $batch)
        plan = $plan
    }
}

$plans = @($plans)
if ($plans.Count -ne 6 -or @($plans.plan.train_sha256 | Sort-Object -Unique).Count -ne 1 -or
    @($plans.plan.validation_sha256 | Sort-Object -Unique).Count -ne 1 -or
    @($plans.plan.objective_sha256 | Sort-Object -Unique).Count -ne 1) {
    throw 'The plans must share the same data and objective.'
}
New-Item -ItemType Directory -Path $output -Force | Out-Null
$report = Join-Path $output 'preflight.json'
[ordered]@{ mode = 'cpu-preflight'; training_started = $false; common_epochs = $Epochs
    extension_epochs = @(15, 20); runs = $plans } |
    ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $report -Encoding UTF8
Write-Output "Prepared $($plans.Count) runs without loading the model. $report"
