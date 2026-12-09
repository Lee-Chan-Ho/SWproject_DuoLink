param(
    [Parameter(Mandatory)][ValidateSet('Common','Extend','Repeat','Test')][string]$Stage,
    [Parameter(Mandatory)][ValidateSet('aihub542_0841','aihub542_0874','aihub542_0902')][string]$Speaker
)

$ErrorActionPreference = 'Stop'
$frontend = Split-Path -Parent $PSScriptRoot
$lab = (Resolve-Path (Join-Path $frontend '.local/voice-lab')).Path
$root = Join-Path $lab 'v2-formal-screen'
$data = Join-Path $lab "v1-v2-completion-20261205/v2/data/$Speaker"
$formalV1 = Join-Path $lab 'v1-formal-screen/final-model'
$v1 = Join-Path $formalV1 'adapter.safetensors'
$v1Plan = Get-Content -LiteralPath (Join-Path $formalV1 'model.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $v1).Hash -ne $v1Plan.adapter_sha256) { throw 'V1 adapter digest has changed.' }
$inputs = Join-Path $root 'evaluation-inputs'
$fixed = Get-Content -LiteralPath (Join-Path $inputs 'frozen.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$pairs = Join-Path $inputs "$Speaker-validation.json"
$referenceId = $fixed.speakers.$Speaker.reference_id
if ((Get-FileHash -LiteralPath $pairs).Hash -ne $fixed.speakers.$Speaker.validation.sha256) {
    throw 'Specialized validation digest has changed.'
}
$cache = Join-Path $lab 'v1-followup-runtime'
$engine = Join-Path $frontend 'voice-engine'
$logs = Join-Path $root 'logs'
$python = 'C:/AI/Qwen3-TTS/.venv/Scripts/python.exe'
$pool = Join-Path $lab 'aihub542-qwen-pool'
$env:NUMBA_CACHE_DIR = Join-Path $cache 'numba'
$env:TEMP = Join-Path $cache 'temp'
$env:TMP = $env:TEMP
$env:PYTHONUNBUFFERED = '1'

function Invoke-Stage([string]$Label, [string[]]$Arguments) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    & $python -X utf8 -B @Arguments 2>&1 | Tee-Object -FilePath (Join-Path $logs "$Label-$stamp.log")
    if ($LASTEXITCODE -ne 0) { throw "$Label failed with exit code $LASTEXITCODE." }
}

function Invoke-Comparison([string]$Label, [string]$Directory, [string[]]$Arguments) {
    $dir = Join-Path $root $Directory
    $report = Join-Path $dir 'comparison.json'
    if (-not (Test-Path -LiteralPath $dir)) {
        $command = @((Join-Path $engine 'evaluate_voice_adapters.py'), '--model', $v1Plan.base, '--pool', $pool)
        $command += $Arguments + @('--output', $dir)
        Invoke-Stage "$Label-synthesis" $command
    }
    if ((Get-Content -LiteralPath $report -Raw -Encoding UTF8 | ConvertFrom-Json).status -ne 'generated') {
        throw "Comparison output is partial: $dir. Preserve it separately before retrying."
    }
    $voice = Join-Path $dir 'speaker-similarity.json'
    if (-not (Test-Path -LiteralPath $voice)) {
        Invoke-Stage "$Label-speakers" @((Join-Path $engine 'score_v1_speakers.py'),
            '--model',(Join-Path $cache 'voxceleb_resnet34_LM.onnx'),'--report',$report,'--output',$voice)
    }
    $cer = Join-Path $dir 'cer.json'
    if (-not (Test-Path -LiteralPath $cer)) {
        Invoke-Stage "$Label-cer" @((Join-Path $engine 'score_voice_transcripts.py'),
            '--model',(Join-Path $cache 'whisper-base-e37978b'),'--report',$report,'--output',$cer)
    }
}

function Invoke-Validation([string]$Label, [string]$Tag, [string]$Adapter) {
    Invoke-Comparison $Label "validation/$Label" @('--manifest',(Join-Path $data 'validation.jsonl'),
        '--train-reference',(Join-Path $data 'train.jsonl'), '--split','validation','--frozen-pairs',$pairs,
        '--max-new-tokens',[string]$fixed.max_new_tokens,'--loss-per-speaker','0','--skip-base','--adapter',$Tag,$Adapter)
}

if ($Stage -eq 'Test') {
    $selection = Get-Content -LiteralPath (Join-Path $root 'final-selection.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $speakerSelection = Get-Content -LiteralPath (Join-Path $root 'speaker-selection.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $selection.selected -or $Speaker -ne $speakerSelection.speaker) { throw 'No confirmed V2 selection for this speaker.' }
    $adapter = $selection.selected.adapter
    if ((Get-FileHash -LiteralPath $adapter).Hash -ne $selection.selected.sha256) { throw 'V2 adapter digest has changed.' }
    $speakerPairs = Join-Path $inputs "$Speaker-test.json"
    $speakerManifest = Join-Path $data 'test.jsonl'
    $referenceManifest = Join-Path $data 'train.jsonl'
    $v1Root = Split-Path -Parent $formalV1
    $generalPairs = Join-Path $v1Root 'evaluation-inputs/test-pairs.json'
    $generalManifest = Join-Path $lab 'aihub542-v1-splits/test.jsonl'
    $frozenV1 = Get-Content -LiteralPath (Join-Path $v1Root 'evaluation-inputs/frozen.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $v1Test = Get-Content -LiteralPath (Join-Path $v1Root 'independent-test/comparison.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $preserved = Join-Path $root 'preserved-evaluation'
    if ($Speaker -eq 'aihub542_0841' -and (Test-Path -LiteralPath (Join-Path $preserved 'inventory.json') -PathType Leaf)) {
        $pool = Join-Path $preserved 'pool'
        $speakerPairs = Join-Path $preserved 'heroine-test-pairs.json'
        $speakerManifest = Join-Path $preserved 'heroine-test-manifest.jsonl'
        $referenceManifest = Join-Path $preserved 'heroine-train-reference-manifest.jsonl'
        $generalPairs = Join-Path $preserved 'general-test-pairs.json'
        $generalManifest = Join-Path $preserved 'general-test-manifest.jsonl'
    }
    if ((Get-FileHash -LiteralPath $speakerPairs).Hash -ne $fixed.speakers.$Speaker.test.sha256) {
        throw 'Specialized test digest has changed.'
    }
    if ((Get-FileHash -LiteralPath $generalPairs).Hash -ne $v1Test.frozen_pairs_sha256 -or
        (Get-FileHash -LiteralPath $generalManifest).Hash -ne $frozenV1.splits.test.manifest_sha256) {
        throw 'General test inputs differ from the V1 benchmark.'
    }
    Invoke-Comparison 'speaker-test' 'speaker-test' @('--manifest',$speakerManifest,
        '--train-reference',$referenceManifest,'--split','test','--frozen-pairs',$speakerPairs,
        '--loss-on-frozen-pairs','--max-new-tokens',[string]$fixed.max_new_tokens,'--adapter','V1',$v1,'--adapter','V2',$adapter)
    Invoke-Comparison 'general-test' 'general-test' @('--manifest',$generalManifest,'--split','test',
        '--frozen-pairs',$generalPairs,'--loss-on-frozen-pairs','--seed',[string]$v1Test.seed,
        '--max-new-tokens',[string]$v1Test.generation.max_new_tokens,'--skip-base','--adapter','V2',$adapter)
    Invoke-Stage 'test-report' @((Join-Path $engine 'report_v2_formal_test.py'), '--root',$root,'--v1-root',$v1Root)
    Write-Output "V2 $Stage complete for $Speaker."
    return
}

$matrix = @(foreach ($rate in '2.5e-6','5e-6','1e-5') {
    foreach ($batch in 1,4) { @{ name="lr$rate-b$batch"; rate=$rate; batch=$batch } }
})
$jobs = switch ($Stage) {
    'Common' { foreach ($cell in $matrix) { @{ trial=$cell; target=2; first=1; seed=542 } } }
    'Extend' {
        $selection = Get-Content -LiteralPath (Join-Path $root 'common-summary.json') -Raw | ConvertFrom-Json
        foreach ($name in $selection.shortlist) {
            $cell = $matrix | Where-Object { $_.name -eq $name }
            @{ trial=$cell; target=5; first=3; seed=542 }
        }
    }
    'Repeat' {
        $selection = Get-Content -LiteralPath (Join-Path $root 'reproduction-selection.json') -Raw | ConvertFrom-Json
        foreach ($item in $selection.candidates) {
            $cell = $matrix | Where-Object { $_.name -eq $item.run }
            foreach ($seed in 543,544) { @{ trial=$cell; target=[int]$item.epoch; first=[int]$item.epoch; seed=$seed } }
        }
    }
}

if ($Stage -eq 'Common') { Invoke-Validation 'v1' 'V1' $v1 }
foreach ($job in $jobs) {
    $name = $job.trial.name
    $folder = Join-Path $root "training/$name"
    if ($job.seed -ne 542) {
        $name = "$name-seed$($job.seed)"
        $folder = Join-Path $root "reproduction/$name"
    }
    $progressFile = Join-Path $folder 'progress.json'
    $progress = if (Test-Path -LiteralPath $progressFile) { Get-Content -LiteralPath $progressFile -Raw | ConvertFrom-Json }
    if ($progress.status -ne 'completed' -or $progress.epoch -lt $job.target) {
        $arguments = @((Join-Path $engine 'train_v1.py'), '--model',$v1Plan.base,'--pool',$pool,'--splits',$data,
            '--output',$folder,'--profile','v2','--init-adapter',$v1,'--training-reference-id',$referenceId,
            '--train-per-speaker','1024','--validation-per-speaker','32','--epochs',[string]$job.target,
            '--lr',$job.trial.rate,'--gradient-accumulation-steps',[string]$job.trial.batch,
            '--seed','542','--training-seed',[string]$job.seed)
        if (Test-Path -LiteralPath (Join-Path $folder 'latest-state.pt')) { $arguments += '--resume' }
        Invoke-Stage "$name-train" $arguments
        $progress = Get-Content -LiteralPath $progressFile -Raw | ConvertFrom-Json
        if ($progress.status -eq 'interrupted') { return }
        if ($progress.status -ne 'completed' -or $progress.epoch -ne $job.target) { throw "Incomplete $name." }
    }
    foreach ($epoch in $job.first..$job.target) {
        $epochName = 'epoch-{0:D3}' -f $epoch
        Invoke-Validation "$name-$epochName" 'V2' (Join-Path $folder "$epochName.safetensors")
    }
}
Write-Output "V2 $Stage complete for $Speaker."
