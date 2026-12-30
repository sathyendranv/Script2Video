<#
.SYNOPSIS
  Starts the LLM server and local Gradio application:
    - OpenVINO Model Server serving the chatbot LLM (OpenAI API on http://localhost:8000/v3)
    - Gradio chat and video studio (http://127.0.0.1:7860)

.EXAMPLE
  .\start.ps1
  .\start.ps1 -LlmModel OpenVINO/Qwen2.5-3B-Instruct-int4-ov -LlmDevice GPU
  .\start.ps1 -NoLlm        # use an already-running LLM server
#>
param(
    [string]$LlmModel = "OpenVINO/Qwen2.5-7B-Instruct-int4-ov",
    [string]$LlmDevice = "GPU",
    [int]$LlmPort = 8000,
    [int]$LlmCacheGB = 2,
    [string]$VideoDevice = "GPU",
    [int]$UiPort = 7860,
    [switch]$NoLlm,
    [switch]$NoVideo
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$venvPy = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { throw "Run .\setup.ps1 first." }
if (-not $env:S2V_MODELS_DIR) {
    $env:S2V_MODELS_DIR = if (Test-Path "$Root\.models_dir") { (Get-Content "$Root\.models_dir" -Raw).Trim() } else { "$Root\models" }
}
$ModelsDir = $env:S2V_MODELS_DIR
New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null
Write-Host "Models directory: $ModelsDir"

if (-not $NoLlm) {
    $ovms = "$Root\ovms\ovms.exe"
    if (-not (Test-Path $ovms)) { throw "OVMS not found. Run .\setup.ps1 first." }
    $ovmsArgs = @(
        "--source_model", $LlmModel,
        "--model_repository_path", "`"$ModelsDir`"",
        "--task", "text_generation",
        "--target_device", $LlmDevice,
        "--cache_size", $LlmCacheGB,
        "--rest_port", $LlmPort,
        "--rest_bind_address", "127.0.0.1",
        "--log_level", "INFO"
    )
    $existing = $null
    try { $existing = Invoke-RestMethod -Uri "http://127.0.0.1:$LlmPort/v1/config" -Proxy $null -TimeoutSec 3 }
    catch { Write-Host "No responsive OVMS found on port $LlmPort; starting one." }
    if ($existing) {
        if (-not $existing.PSObject.Properties[$LlmModel]) { throw "OVMS is running but does not serve $LlmModel." }
        Write-Host "Using existing OVMS on port $LlmPort."
    } else {
        Write-Host "Starting OVMS: $LlmModel on $LlmDevice -> http://localhost:$LlmPort/v3"
        Start-Process -FilePath $ovms -ArgumentList $ovmsArgs -WorkingDirectory "$Root\ovms" -WindowStyle Minimized
    }
}

if (-not $NoVideo) {
    $env:S2V_DEVICE = $VideoDevice
    $env:S2V_LLM_URL = "http://127.0.0.1:$LlmPort/v3"
    $env:S2V_LLM_MODEL = $LlmModel
    $env:S2V_UI_PORT = "$UiPort"
    Write-Host "Starting Gradio -> http://127.0.0.1:$UiPort"
    Start-Process -FilePath $venvPy -ArgumentList @("-m", "script2video.app") -WorkingDirectory $Root -WindowStyle Minimized
}

Write-Host "Open http://127.0.0.1:$UiPort once the app has started."
Write-Host "Check LLM readiness: http://localhost:$LlmPort/v1/config"
