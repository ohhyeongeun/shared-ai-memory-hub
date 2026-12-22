$ErrorActionPreference = "Stop"

$hubDir = (Get-Location).Path
$pyPath = (Get-Command python).Source
$dbPath = Join-Path $hubDir "shared_memory.db"
$mcpScript = Join-Path $hubDir "mcp_server.py"

$cfgDir = Join-Path $env:APPDATA "Claude"
New-Item -ItemType Directory -Force -Path $cfgDir | Out-Null
$cfgPath = Join-Path $cfgDir "claude_desktop_config.json"

$cfg = if (Test-Path $cfgPath) {
    (Get-Content $cfgPath -Raw -Encoding UTF8).TrimStart([char]0xFEFF) | ConvertFrom-Json
} else {
    [PSCustomObject]@{}
}

if (-not $cfg.PSObject.Properties["mcpServers"]) {
    $cfg | Add-Member -MemberType NoteProperty -Name "mcpServers" -Value ([PSCustomObject]@{})
}

$serverEntry = [PSCustomObject]@{
    command = $pyPath
    args    = @($mcpScript)
    env     = [PSCustomObject]@{
        SHARED_MEMORY_DB_PATH = $dbPath
    }
}

$cfg.mcpServers | Add-Member -Force -MemberType NoteProperty -Name "shared-ai-memory" -Value $serverEntry
# Windows PowerShell 5.1's "Set-Content -Encoding UTF8" adds a BOM, which can break
# claude_desktop_config.json. Write UTF-8 without BOM instead (works on PowerShell 5.1 and 7).
$json = $cfg | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText($cfgPath, $json, (New-Object System.Text.UTF8Encoding $false))

Write-Host "Claude Desktop MCP config updated: $cfgPath" -ForegroundColor Green
Get-Content $cfgPath -Raw
