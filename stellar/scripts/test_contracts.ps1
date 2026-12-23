# Helper to run Soroban unit tests on Windows GNU toolchains where linking a
# Windows .dll cdylib exceeds PE's 65,535 export ordinal limit.
# Temporarily swaps crate-type to ["rlib"], runs `cargo test`, then restores it.
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$StellarDir = Split-Path -Parent $ScriptDir

if (Test-Path "$env:USERPROFILE\.cargo\bin") {
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
}
if (Test-Path "C:\msys64\ucrt64\bin") {
    $env:PATH = "C:\msys64\ucrt64\bin;$env:PATH"
}

$evToml = Join-Path $StellarDir "contracts\evidence_registry\Cargo.toml"
$plToml = Join-Path $StellarDir "contracts\settlement_pool\Cargo.toml"
$evOrig = Get-Content $evToml -Raw
$plOrig = Get-Content $plToml -Raw

Push-Location $StellarDir
try {
    ($evOrig -replace '\["cdylib",\s*"rlib"\]', '["rlib"]') | Set-Content $evToml -NoNewline
    ($plOrig -replace '\["cdylib",\s*"rlib"\]', '["rlib"]') | Set-Content $plToml -NoNewline
    cargo test --workspace
    $rc = $LASTEXITCODE
} finally {
    $evOrig | Set-Content $evToml -NoNewline
    $plOrig | Set-Content $plToml -NoNewline
    Pop-Location
}
exit $rc
