# Démarre l'atelier dans Docker avec la clé de l'agent du compte Windows (ADR 0033).
# Usage, depuis le dossier du projet :  powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1 [-Demo | -Secours]
# La clé n'est ni affichée ni écrite : elle passe seulement à `docker compose` le temps du lancement.
param([switch]$Demo, [switch]$Secours)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
if (-not $env:ANTHROPIC_API_KEY) {
    $env:ANTHROPIC_API_KEY = [Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User')
}
if (-not $env:ANTHROPIC_API_KEY) {
    Write-Host "Aucune clé ANTHROPIC_API_KEY dans Windows : l'atelier démarre sans agent (plan à la main)."
}
$files = @('-f', 'compose.yaml')
if ($Secours) { $files += @('-f', 'compose.secours.yaml') }
elseif ($Demo) { $files += @('-f', 'compose.demo.yaml') }
try {
    docker compose @files up -d --build --wait
} finally {
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
}
Start-Process 'http://localhost:8000'
