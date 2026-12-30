<#
.SYNOPSIS
  Installs the script2video MCP server entry into AnythingLLM Desktop's plugins folder (merges with existing config).
#>
param([string]$Storage = "$env:APPDATA\anythingllm-desktop\storage")

$ErrorActionPreference = "Stop"
$src = Join-Path $PSScriptRoot "..\anythingllm\anythingllm_mcp_servers.json"
$pluginsDir = Join-Path $Storage "plugins"
$dst = Join-Path $pluginsDir "anythingllm_mcp_servers.json"

if (-not (Test-Path $Storage)) { throw "AnythingLLM storage not found at $Storage. Launch AnythingLLM once, then re-run." }
New-Item -ItemType Directory -Force -Path $pluginsDir | Out-Null

$ours = Get-Content $src -Raw | ConvertFrom-Json
if (Test-Path $dst) {
    $existing = Get-Content $dst -Raw | ConvertFrom-Json
    if (-not $existing.mcpServers) { $existing | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
    $existing.mcpServers | Add-Member -NotePropertyName script2video -NotePropertyValue $ours.mcpServers.script2video -Force
    $existing | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 $dst
    Write-Host "Merged script2video into $dst"
} else {
    Copy-Item $src $dst
    Write-Host "Installed $dst"
}
Write-Host "Now in AnythingLLM: Settings -> Agent Skills -> MCP Servers -> Refresh"
