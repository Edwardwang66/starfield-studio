# Combined-artifact run (B -> N -> I) on the 12 test frames, then reports. Uses uv.
#   run_chain.ps1 -Frames IMG_4144   # one-frame check
#   run_chain.ps1                    # full run
#   run_chain.ps1 -ReportsOnly       # rescore an existing run
# -Workers: CPU processes   -Dml: DirectML GPU index   -Run: output name
param([string]$Frames = "", [int]$Workers = 4, [int]$Dml = 0, [string]$Run = "chain", [switch]$ReportsOnly)
$ErrorActionPreference = "Continue"  # exit codes are checked instead
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force "logs" | Out-Null
$tag = if ($Frames) { "$Run`_smoke" } else { $Run }
Remove-Item "logs\$tag`_DONE.txt", "logs\$tag`_FAILED.txt" -ErrorAction SilentlyContinue
trap { "$_" | Out-File -Encoding utf8 "logs\$tag`_FAILED.txt"; Write-Host "FAILED: $_" -ForegroundColor Red; exit 1 }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv not found on PATH" }

$env:SKYBG_DATA = "D:\ece253\photo_aligned"
$env:SYSEVAL_OUT = "$PSScriptRoot\out"
$env:SYSEVAL_DML_DEVICE = "$Dml"
$env:PYTHONIOENCODING = "utf-8"
if (Test-Path "D:\ece253\repro\skybg\core.py") {
    $env:SKYBG_REPRO = "D:\ece253\repro"
    Write-Host "skybg: original (D:\ece253\repro)"
} else {
    $env:SKYBG_REPRO = "$PSScriptRoot\skybg_fallback"
    Write-Host "skybg: original not found -> fallback re-implementation of P+R (skybg_fallback)"
}

function Step($name, [string[]]$cmd) {
    Write-Host "`n=== $name ===" -ForegroundColor Cyan
    & uv run python -W ignore @cmd 2>&1 | Tee-Object -FilePath "logs\$Run`_$name.log"
    if ($LASTEXITCODE -ne 0) { throw "$name failed (see logs\$Run`_$name.log)" }
}

Write-Host "=== uv sync ===" -ForegroundColor Cyan
uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }

if ($ReportsOnly) {
    Step "report_paper" @("..\noise_denoise\team_eval\report_n.py", "--run", $Run, "--split", "test")
    Step "report_negsym" @("..\noise_denoise\team_eval\report_n.py", "--run", $Run, "--split", "test", "--fa", "negsym")
    Step "e2_paper" @("..\noise_denoise\team_eval\e2_n.py", "--run", $Run, "--fa", "paper")
    Step "e2_negsym" @("..\noise_denoise\team_eval\e2_n.py", "--run", $Run, "--fa", "negsym")
    "done" | Out-File -Encoding utf8 "logs\$tag`_reports_DONE.txt"
    exit 0
}

Write-Host "`n=== model ===" -ForegroundColor Cyan
& uv run python -W ignore get_gx_model.py 2>&1 | Tee-Object -FilePath "logs\$Run`_model.log"
if ($LASTEXITCODE -ne 0) {
    # run GraXpert once to download the model
    Step "gx_probe" @("make_gx_probe.py")
    Write-Host "`n=== graxpert (download deconv-stellar 1.0.0) ===" -ForegroundColor Cyan
    & uvx --python 3.12 --prerelease allow --from "graxpert[directml]" graxpert "out\gx_probe.fits" -cli -cmd deconv-stellar -ai_version 1.0.0 -output "out\gx_probe_deconv" 2>&1 | Tee-Object -FilePath "logs\$Run`_graxpert.log"
    Step "model" @("get_gx_model.py")
}

if ($Frames) {
    Step "smoke" @("run_chain.py", "--frames", $Frames, "--run", "$Run`_smoke", "--workers", "1")
    "done" | Out-File -Encoding utf8 "logs\$tag`_DONE.txt"
    Write-Host "`nOne-frame check finished. Outputs: out\runs\$Run`_smoke\frames\$Frames" -ForegroundColor Green
    exit 0
}

if (-not (Test-Path "out\canon\summary.json")) { Step "canon_truth" @("analysis\canon_truth.py") }
Step "run" @("run_chain.py", "--split", "test", "--run", $Run, "--workers", "$Workers")
Step "report_paper" @("..\noise_denoise\team_eval\report_n.py", "--run", $Run, "--split", "test")
Step "report_negsym" @("..\noise_denoise\team_eval\report_n.py", "--run", $Run, "--split", "test", "--fa", "negsym")
Step "e2_paper" @("..\noise_denoise\team_eval\e2_n.py", "--run", $Run, "--fa", "paper")
Step "e2_negsym" @("..\noise_denoise\team_eval\e2_n.py", "--run", $Run, "--fa", "negsym")
"done" | Out-File -Encoding utf8 "logs\$tag`_DONE.txt"
Write-Host "`nDone. Reports: out\runs\$Run\REPORT*.md  E2: logs\$Run`_e2_*.log" -ForegroundColor Green
