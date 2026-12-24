# Démarre l'atelier dans Docker avec la clé de l'agent du compte Windows (ADR 0033).
# Usage, depuis le dossier du projet :  powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1
# La clé n'est ni affichée ni écrite : elle passe seulement à `docker compose` le temps du lancement.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
if (-not $env:ANTHROPIC_API_KEY) {
    $env:ANTHROPIC_API_KEY = [Environment]::GetEnvironmentVariable('ANTHROPIC_API_KEY', 'User')
}
if (-not $env:ANTHROPIC_API_KEY) {
    Write-Host "Aucune clé ANTHROPIC_API_KEY dans Windows : l'atelier démarre sans agent (plan à la main)."
}
try {
    docker compose up -d --build --wait
} finally {
    Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
}
Start-Process 'http://localhost:8000'
