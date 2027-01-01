# Démarre l'atelier dans Docker avec les clés de l'agent du compte Windows (ADR 0033 et 0063).
# Usage, depuis le dossier du projet :  powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1
# Les clés ne sont ni affichées ni écrites : elles passent seulement à `docker compose` le temps du lancement.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$keys = 'ANTHROPIC_API_KEY', 'ATELIER_GEMINI_API_KEY', 'ATELIER_OPENROUTER_API_KEY', 'ATELIER_NVIDIA_API_KEY'
foreach ($key in $keys) {
    if (-not [Environment]::GetEnvironmentVariable($key)) {
        $value = [Environment]::GetEnvironmentVariable($key, 'User')
        if ($value) { [Environment]::SetEnvironmentVariable($key, $value) }
    }
}
if (-not $env:ANTHROPIC_API_KEY) {
    Write-Host "Aucune clé ANTHROPIC_API_KEY dans Windows : l'atelier démarre sans Claude."
}
try {
    docker compose up -d --build --wait
} finally {
    foreach ($key in $keys) { Remove-Item "Env:$key" -ErrorAction SilentlyContinue }
}
Start-Process 'http://localhost:8000'
