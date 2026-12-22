$ErrorActionPreference = "Stop"

$apiKey = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
$env:SHARED_MEMORY_API_KEY = $apiKey

Write-Host "=====================================================" -ForegroundColor DarkCyan
Write-Host "ChatGPT Custom GPT Actions Bearer Token:" -ForegroundColor Cyan
Write-Host "  $apiKey" -ForegroundColor Yellow
Write-Host "Run in a second terminal:" -ForegroundColor Cyan
Write-Host "  cloudflared tunnel --url http://127.0.0.1:8000" -ForegroundColor White
Write-Host "=====================================================" -ForegroundColor DarkCyan

python server.py
