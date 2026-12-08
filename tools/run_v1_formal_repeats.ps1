param([Parameter(Mandatory)][string]$Selection)

$ErrorActionPreference = 'Stop'
$frontend = Split-Path -Parent $PSScriptRoot
$lab = (Resolve-Path (Join-Path $frontend '.local/voice-lab')).Path
$root = Join-Path $lab 'v1-formal-screen'
$inputs = Join-Path $root 'evaluation-inputs'
$cache = Join-Path $lab 'v1-followup-runtime'
$engine = Join-Path $frontend 'voice-engine'
$logs = Join-Path $root 'logs'
$python = 'C:/AI/Qwen3-TTS/.venv/Scripts/python.exe'
$model = 'C:/AI/Qwen3-TTS/models/Qwen3-TTS-12Hz-0.6B-Base'
$pool = Join-Path $lab 'aihub542-qwen-pool'
$splits = Join-Path $lab 'aihub542-v1-splits'
$env:NUMBA_CACHE_DIR = Join-Path $cache 'numba'
$env:TEMP = Join-Path $cache 'temp'
$env:TMP = $env:TEMP
$env:PYTHONUNBUFFERED = '1'

$plan = Get-Content -LiteralPath (Join-Path $root 'preflight.json') -Raw | ConvertFrom-Json
$selectionData = Get-Content -LiteralPath $Selection -Raw -Encoding UTF8 | ConvertFrom-Json
$frozen = Get-Content -LiteralPath (Join-Path $inputs 'frozen.json') -Raw | ConvertFrom-Json
$pairs = Join-Path $inputs 'validation-pairs.json'
if ((Get-FileHash -LiteralPath $pairs).Hash -ne $frozen.splits.validation.sha256) { throw 'Validation pairs changed.' }
if ($selectionData.candidates.Count -ne 2 -or @($selectionData.candidates.run | Select-Object -Unique).Count -ne 2) {
    throw 'Select two distinct configurations.'
}

function Invoke-Stage([string]$Name, [string[]]$Arguments) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    & $python -X utf8 -B @Arguments 2>&1 | Tee-Object -FilePath (Join-Path $logs "$Name-$stamp.log")
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE." }
}

foreach ($candidate in $selectionData.candidates) {
    $spec = @($plan.runs | Where-Object run -eq $candidate.run)
    $epoch = [int]$candidate.epoch
    if ($spec.Count -ne 1 -or $epoch -lt 1 -or $epoch -gt 20) { throw 'Invalid selected checkpoint.' }
    $source = $spec[0].output
    if (-not (Test-Path -LiteralPath (Join-Path $source ('epoch-{0:D3}.safetensors' -f $epoch)))) {
        throw "Selected checkpoint is missing: $($candidate.run)."
    }
    $rate = ([double]$spec[0].plan.lr).ToString('R',[CultureInfo]::InvariantCulture)
    $batch = if ($spec[0].plan.effective_batch_size) { [string]$spec[0].plan.effective_batch_size } else { '1' }
    foreach ($seed in 543,544) {
        $label = "$($candidate.run)-seed$seed"
        $dir = Join-Path $root "reproduction/$label"
        $training = @((Join-Path $engine 'train_v1.py'), '--model',$model,'--pool',$pool,'--splits',$splits,
            '--output',$dir,'--epochs',[string]$epoch,'--seed','542','--training-seed',[string]$seed,
            '--train-per-speaker','64','--validation-per-speaker','8','--lr',$rate,'--gradient-accumulation-steps',$batch)
        $state = Join-Path $dir 'progress.json'
        $progress = if (Test-Path -LiteralPath $state) { Get-Content -LiteralPath $state -Raw | ConvertFrom-Json }
        if ($progress.status -ne 'completed' -or $progress.epoch -ne $epoch) {
            if (Test-Path -LiteralPath (Join-Path $dir 'latest-state.pt')) { $training += '--resume' }
            Invoke-Stage "$label-train" $training
        }
        foreach ($name in 'train-selection.jsonl','validation-selection.jsonl') {
            if ((Get-FileHash -LiteralPath (Join-Path $source $name)).Hash -ne
                (Get-FileHash -LiteralPath (Join-Path $dir $name)).Hash) { throw "$label changed $name." }
        }
        $adapter = Join-Path $dir ('epoch-{0:D3}.safetensors' -f $epoch)
        $eval = Join-Path $dir 'validation'
        $report = Join-Path $eval 'comparison.json'
        if (-not (Test-Path -LiteralPath $eval)) {
            Invoke-Stage "$label-synthesis" @((Join-Path $engine 'evaluate_voice_adapters.py'), '--model',$model,
                '--pool',$pool,'--manifest',(Join-Path $splits 'validation.jsonl'),'--split','validation',
                '--frozen-pairs',$pairs,'--max-new-tokens',[string]$frozen.max_new_tokens,'--loss-per-speaker','0',
                '--skip-base','--adapter','V1',$adapter,'--output',$eval)
        }
        $speaker = Join-Path $eval 'speaker-similarity.json'
        if (-not (Test-Path -LiteralPath $speaker)) {
            Invoke-Stage "$label-speakers" @((Join-Path $engine 'score_v1_speakers.py'),
                '--model',(Join-Path $cache 'voxceleb_resnet34_LM.onnx'),'--report',$report,'--output',$speaker)
        }
        $cer = Join-Path $eval 'cer.json'
        if (-not (Test-Path -LiteralPath $cer)) {
            Invoke-Stage "$label-cer" @((Join-Path $engine 'score_voice_transcripts.py'),
                '--model',(Join-Path $cache 'whisper-base-e37978b'),'--report',$report,'--output',$cer)
        }
    }
}
