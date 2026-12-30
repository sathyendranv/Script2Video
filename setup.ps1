<#
.SYNOPSIS
  One-time setup for script2video on Windows 11 (Intel Core Ultra / Arc GPU).

  1. Creates .venv and installs the OpenVINO + conversion stack
  2. Downloads OpenVINO Model Server (OVMS) for the chatbot LLM
  3. Optionally converts Wan2.2-TI2V-5B to OpenVINO IR (-ConvertModel)

.EXAMPLE
  .\setup.ps1                      # env + OVMS only
  .\setup.ps1 -ConvertModel        # also download + convert the video model (~25 GB, 15-40 min)
  .\setup.ps1 -Proxy http://proxy-dmz.intel.com:912
#>
param(
    [switch]$ConvertModel,
    [ValidateSet("FP16", "INT8", "INT4")] [string]$Precision = "INT4",
    [string]$ModelsDir = $env:S2V_MODELS_DIR,
    [string]$Proxy = $env:HTTPS_PROXY,
    [string]$OvmsVersion = "2026.5.1"
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

if ($Proxy) {
    $env:HTTPS_PROXY = $Proxy; $env:HTTP_PROXY = $Proxy
    Write-Host "Using proxy $Proxy"
}
if (-not $ModelsDir) {
    $ModelsDir = if ($Root -match 'OneDrive|Dropbox|Google Drive') { "$env:LOCALAPPDATA\script2video\models" } else { "$Root\models" }
}
$env:S2V_MODELS_DIR = $ModelsDir
New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null
Set-Content -Path "$Root\.models_dir" -Value $ModelsDir -NoNewline
Write-Host "Models directory: $ModelsDir  (saved in .models_dir; keep it outside cloud-synced folders)"

# ---- Python venv -----------------------------------------------------------
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "python not found on PATH. Install Python 3.10-3.12 from python.org and re-run." }
$ver = & python -c "import sys;print('%d.%d'%sys.version_info[:2])"
Write-Host "Python $ver"

if (-not (Test-Path "$Root\.venv")) {
    Write-Host "Creating virtual environment .venv"
    python -m venv "$Root\.venv"
}
$venvPy = "$Root\.venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip wheel | Out-Null
Write-Host "Installing torch (CPU build, used only for conversion)"
& $venvPy -m pip install "torch>=2.1,<2.16" --index-url https://download.pytorch.org/whl/cpu
Write-Host "Installing requirements"
& $venvPy -m pip install -r "$Root\requirements.txt"

# ---- OpenVINO GPU sanity check ----------------------------------------------
& $venvPy -c "import openvino as ov; c=ov.Core(); print('OpenVINO', ov.__version__); print('Devices:', c.available_devices); [print(' ', d, '->', c.get_property(d,'FULL_DEVICE_NAME')) for d in c.available_devices]"

# ---- OpenVINO Model Server (chatbot LLM) ------------------------------------
$ovmsDir = "$Root\ovms"
if (-not (Test-Path "$ovmsDir\ovms.exe")) {
    $zip = "$env:TEMP\ovms_windows.zip"
    $url = "https://github.com/openvinotoolkit/model_server/releases/download/v$OvmsVersion/ovms_windows.zip"
    Write-Host "Downloading OVMS $OvmsVersion ..."
    curl.exe -fL $url -o $zip
    if ($LASTEXITCODE -ne 0) { throw "OVMS download failed" }
    tar -xf $zip -C $Root
    Remove-Item $zip -Force
}
if (-not (Test-Path "$env:SystemRoot\System32\vcruntime140.dll")) {
    Write-Host "NOTE: OVMS needs the Microsoft Visual C++ Redistributable (x64): https://aka.ms/vs/17/release/VC_redist.x64.exe"
}
& "$ovmsDir\ovms.exe" --version

# ---- Video model conversion -------------------------------------------------
if ($ConvertModel) {
    Write-Host "Converting Wan2.2-TI2V-5B to OpenVINO IR ($Precision) into $ModelsDir. This needs ~32 GB RAM and 15-40 minutes."
    & $venvPy "$Root\convert_model.py" --precision $Precision
} else {
    Write-Host ""
    Write-Host "Skipped video model conversion. Run later with:  .\.venv\Scripts\python.exe convert_model.py"
}

Write-Host ""
Write-Host "Setup complete. Next: .\start.ps1   (starts OVMS and the Gradio studio)"
