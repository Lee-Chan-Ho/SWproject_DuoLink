param(
    [switch]$Execute,
    [string]$ExtendRun,
    [ValidateSet(15, 20)][int]$ToEpoch = 15,
    [switch]$Supplemental
)

$ErrorActionPreference = 'Stop'
if (-not $Execute) { throw 'Pass -Execute to run the formal GPU experiments.' }
if ($Supplemental -and (-not $ExtendRun -or $ToEpoch -ne 15)) {
    throw 'A supplemental extension requires a run and ends at epoch 15.'
}
$frontend = Split-Path -Parent $PSScriptRoot
$lab = (Resolve-Path (Join-Path $frontend '.local/voice-lab')).Path
$root = Join-Path $lab 'v1-formal-screen'
$inputs = Join-Path $root 'evaluation-inputs'
$cache = Join-Path $lab 'v1-followup-runtime'
$logs = Join-Path $root 'logs'
$evaluations = Join-Path $root 'validation'
if ($Supplemental) {
    $supplement = Join-Path $root 'supplemental-15'
    $logs = Join-Path $supplement 'logs'
    $evaluations = Join-Path $supplement 'validation'
}
$engine = Join-Path $frontend 'voice-engine'
$python = 'C:/AI/Qwen3-TTS/.venv/Scripts/python.exe'
$model = 'C:/AI/Qwen3-TTS/models/Qwen3-TTS-12Hz-0.6B-Base'
$env:NUMBA_CACHE_DIR = Join-Path $cache 'numba'
$env:TEMP = Join-Path $cache 'temp'
$env:TMP = $env:TEMP
$env:PYTHONUNBUFFERED = '1'

$plan = Get-Content -LiteralPath (Join-Path $root 'preflight.json') -Raw | ConvertFrom-Json
$frozen = Get-Content -LiteralPath (Join-Path $inputs 'frozen.json') -Raw | ConvertFrom-Json
if ($plan.common_epochs -ne 10 -or $plan.runs.Count -ne 6) { throw 'Invalid common comparison plan.' }
foreach ($split in 'validation','test') {
    $path = Join-Path $inputs "$split-pairs.json"
    if ((Get-FileHash -LiteralPath $path).Hash -ne $frozen.splits.$split.sha256) {
        throw "Frozen $split pairs differ from the recorded digest."
    }
}
New-Item -ItemType Directory -Path $logs -Force | Out-Null

function Invoke-EvaluationStage([string]$Stage, [string[]]$Arguments) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    & $python -X utf8 -B @Arguments 2>&1 | Tee-Object -FilePath (Join-Path $logs "$Stage-$stamp.log")
    if ($LASTEXITCODE -ne 0) { throw "Evaluation failed for $Stage with exit code $LASTEXITCODE." }
}

foreach ($trial in $plan.runs) {
    if ($ExtendRun) { break }
    $progressPath = Join-Path $trial.output 'progress.json'
    $checkpoint = Join-Path $trial.output 'latest-state.pt'
    $progress = if (Test-Path -LiteralPath $progressPath) {
        Get-Content -LiteralPath $progressPath -Raw | ConvertFrom-Json
    }
    if ($progress.epoch -eq 10 -and $progress.status -eq 'completed') { continue }
    $command = @{ Run = $trial.run; Epochs = 10 }
    if (Test-Path -LiteralPath $checkpoint) { $command.Resume = $true }
    & (Join-Path $PSScriptRoot 'run_v1_formal_screen.ps1') @command
    $progress = Get-Content -LiteralPath $progressPath -Raw | ConvertFrom-Json
    if ($progress.status -eq 'interrupted') { return }
    if ($progress.status -ne 'completed' -or $progress.epoch -ne 10) {
        throw "Incomplete training for $($trial.run)."
    }
}

function Invoke-Validation([string]$Label, [string]$Adapter) {
    $dir = Join-Path $evaluations $Label
    $report = Join-Path $dir 'comparison.json'
    if (Test-Path -LiteralPath $dir) {
        if (-not (Test-Path -LiteralPath $report) -or
            (Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json).status -ne 'generated') {
            throw "Partial synthesis at $dir. Keep its evidence in a separate folder before retrying."
        }
    } else {
        $arguments = @((Join-Path $engine 'evaluate_voice_adapters.py'), '--model', $model,
            '--pool', (Join-Path $lab 'aihub542-qwen-pool'), '--manifest', (Join-Path $lab 'aihub542-v1-splits/validation.jsonl'),
            '--split', 'validation', '--frozen-pairs', (Join-Path $inputs 'validation-pairs.json'),
            '--max-new-tokens', [string]$frozen.max_new_tokens, '--loss-per-speaker', '0', '--output', $dir)
        if ($Adapter) { $arguments += @('--skip-base', '--adapter', 'V1', $Adapter) }
        Invoke-EvaluationStage "$Label-synthesis" $arguments
    }
    $speaker = Join-Path $dir 'speaker-similarity.json'
    if (-not (Test-Path -LiteralPath $speaker)) {
        Invoke-EvaluationStage "$Label-speakers" @((Join-Path $engine 'score_v1_speakers.py'),
            '--model', (Join-Path $cache 'voxceleb_resnet34_LM.onnx'), '--report', $report, '--output', $speaker)
    }
    $cer = Join-Path $dir 'cer.json'
    if (-not (Test-Path -LiteralPath $cer)) {
        Invoke-EvaluationStage "$Label-cer" @((Join-Path $engine 'score_voice_transcripts.py'),
            '--model', (Join-Path $cache 'whisper-base-e37978b'), '--report', $report, '--output', $cer)
    }
}

if ($ExtendRun) {
    $selected = @($plan.runs | Where-Object run -eq $ExtendRun)
    if ($selected.Count -ne 1) { throw "Unknown grid combination: $ExtendRun." }
    $trial = $selected[0]
    $target = $trial.output
    if ($Supplemental) {
        $target = Join-Path $supplement $trial.run
        $snapshot = Join-Path $target 'source-state.sha256'
        if (-not (Test-Path -LiteralPath $snapshot)) {
            $original = Get-Content -LiteralPath (Join-Path $trial.output 'progress.json') -Raw | ConvertFrom-Json
            if ($original.epoch -ne 10 -or $original.status -ne 'completed' -or $original.next_pair -ne 0) {
                throw 'The source run must have a completed epoch-10 checkpoint.'
            }
            New-Item -ItemType Directory -Path $target -Force | Out-Null
            foreach ($file in 'plan.json','progress.json','latest-state.pt','epoch-010.safetensors',
                 'train-selection.jsonl','validation-selection.jsonl','best.json') {
                $source = Join-Path $trial.output $file
                Copy-Item -LiteralPath $source -Destination (Join-Path $target $file)
                if ((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath (Join-Path $target $file)).Hash) {
                    throw "The copied $file differs from the epoch-10 source."
                }
            }
            (Get-FileHash -LiteralPath (Join-Path $trial.output 'latest-state.pt')).Hash.ToLowerInvariant() |
                Set-Content -LiteralPath $snapshot -Encoding utf8NoBOM
        }
    }
    & (Join-Path $PSScriptRoot 'run_v1_formal_screen.ps1') -Run $ExtendRun -Resume -Epochs $ToEpoch -Supplemental:$Supplemental
    $progress = Get-Content -LiteralPath (Join-Path $target 'progress.json') -Raw | ConvertFrom-Json
    if ($progress.status -eq 'interrupted') { return }
    if ($progress.status -ne 'completed' -or $progress.epoch -ne $ToEpoch) {
        throw "Incomplete extension for $ExtendRun."
    }
    foreach ($epoch in ($ToEpoch - 4)..$ToEpoch) {
        $name = 'epoch-{0:D3}' -f $epoch
        Invoke-Validation "$($trial.run)-$name" (Join-Path $target "$name.safetensors")
    }
    if ($Supplemental) {
        Invoke-EvaluationStage "$ExtendRun-supplemental-summary" @((Join-Path $engine 'summarize_v1_formal_grid.py'),
            '--grid', $root, '--supplemental', $ExtendRun)
    }
    Write-Output "Extension and validation through epoch $ToEpoch are complete for $ExtendRun."
} else {
    Invoke-Validation 'base'
    foreach ($trial in $plan.runs) {
        foreach ($epoch in 1..10) {
            $name = 'epoch-{0:D3}' -f $epoch
            Invoke-Validation "$($trial.run)-$name" (Join-Path $trial.output "$name.safetensors")
        }
    }
    Write-Output 'All six runs and common validation are complete.'
}
