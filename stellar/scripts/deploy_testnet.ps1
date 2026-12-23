# ==============================================================================
# AEGIS -> Stellar Hacks: Full Orbit
# Build, deploy, initialize, fund, and run all 6 proof transactions on Testnet.
# ZERO private keys are written to git; keys stay in stellar-cli local keystore.
# ==============================================================================
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$StellarDir = Split-Path -Parent $ScriptDir
$DeployDir = Join-Path $StellarDir "deployments"
New-Item -ItemType Directory -Force -Path $DeployDir | Out-Null

# Ensure cargo/stellar bin is on PATH in this session
if (Test-Path "$env:USERPROFILE\.cargo\bin") {
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
}

$NETWORK = "testnet"
$RPC_URL = "https://soroban-testnet.stellar.org"
$PASSPHRASE = "Test SDF Network ; September 2015"
$THRESHOLD_DEPTH_CM = 50
$STANDARD_TRANCHE = 50000000      # 5 XLM (7 decimals / stroops)
$POOL_FUND_AMOUNT = 200000000     # 20 XLM (7 decimals / stroops)

Write-Host "[1/6] Ensuring Testnet keys exist and are funded via Friendbot..."
foreach ($name in @("aegis-admin", "aegis-issuer", "aegis-agent", "aegis-beneficiary")) {
    $exists = $false
    try {
        $null = stellar keys address $name 2>$null
        if ($LASTEXITCODE -eq 0) { $exists = $true }
    } catch { $exists = $false }

    if (-not $exists) {
        Write-Host "  Generating & funding key: $name"
        stellar keys generate $name --network $NETWORK --fund
        if ($LASTEXITCODE -ne 0) { throw "Failed to generate/fund $name" }
    } else {
        Write-Host "  Reusing key: $name"
        try { stellar keys fund $name --network $NETWORK | Out-Null } catch {}
    }
}

$ADMIN_ADDR = (stellar keys address aegis-admin).Trim()
$ISSUER_ADDR = (stellar keys address aegis-issuer).Trim()
$AGENT_ADDR = (stellar keys address aegis-agent).Trim()
$BEN_ADDR = (stellar keys address aegis-beneficiary).Trim()

Write-Host "  Admin       : $ADMIN_ADDR"
Write-Host "  Issuer      : $ISSUER_ADDR"
Write-Host "  Agent       : $AGENT_ADDR"
Write-Host "  Beneficiary : $BEN_ADDR"

Write-Host "[2/6] Building optimized Soroban WASM contracts..."
Push-Location $StellarDir
try {
    stellar contract build
    if ($LASTEXITCODE -ne 0) { throw "stellar contract build failed" }
} finally {
    Pop-Location
}

$REG_WASM = Join-Path $StellarDir "target\wasm32v1-none\release\aegis_evidence_registry.wasm"
$POOL_WASM = Join-Path $StellarDir "target\wasm32v1-none\release\aegis_settlement_pool.wasm"
if (-not (Test-Path $REG_WASM)) { throw "Missing $REG_WASM" }
if (-not (Test-Path $POOL_WASM)) { throw "Missing $POOL_WASM" }

Write-Host "[3/6] Computing WASM hashes and deploying native XLM SAC wrapper..."
$NATIVE_SAC_ID = (stellar contract id asset --asset native --network $NETWORK).Trim()
if ($LASTEXITCODE -ne 0 -or -not $NATIVE_SAC_ID) {
    Write-Host "  Deploying native XLM Stellar Asset Contract..."
    $NATIVE_SAC_ID = (stellar contract asset deploy --asset native --source-account aegis-admin --network $NETWORK).Trim()
}
Write-Host "  Native XLM SAC ID: $NATIVE_SAC_ID"

Write-Host "[4/6] Deploying aegis_evidence_registry & aegis_settlement_pool..."
$REG_ID = (stellar contract deploy --wasm $REG_WASM --source-account aegis-admin --network $NETWORK).Trim()
if ($LASTEXITCODE -ne 0 -or -not $REG_ID) { throw "Registry deploy failed" }
Write-Host "  EvidenceRegistry ID: $REG_ID"

$POOL_ID = (stellar contract deploy --wasm $POOL_WASM --source-account aegis-admin --network $NETWORK).Trim()
if ($LASTEXITCODE -ne 0 -or -not $POOL_ID) { throw "SettlementPool deploy failed" }
Write-Host "  SettlementPool ID  : $POOL_ID"

$REG_WASM_SHA = (Get-FileHash $REG_WASM -Algorithm SHA256).Hash.ToLower()
$POOL_WASM_SHA = (Get-FileHash $POOL_WASM -Algorithm SHA256).Hash.ToLower()

Write-Host "[5/6] Initializing contracts and authorizing issuer + agent..."
stellar contract invoke --id $REG_ID --source-account aegis-admin --network $NETWORK -- initialize --admin $ADMIN_ADDR
if ($LASTEXITCODE -ne 0) { throw "Registry initialize failed" }

stellar contract invoke --id $REG_ID --source-account aegis-admin --network $NETWORK -- set_issuer --issuer $ISSUER_ADDR --authorized true
if ($LASTEXITCODE -ne 0) { throw "Registry set_issuer failed" }

stellar contract invoke --id $POOL_ID --source-account aegis-admin --network $NETWORK -- initialize `
    --admin $ADMIN_ADDR `
    --token $NATIVE_SAC_ID `
    --evidence_registry $REG_ID `
    --threshold_depth_cm $THRESHOLD_DEPTH_CM `
    --standard_tranche $STANDARD_TRANCHE `
    --allow_modeled false
if ($LASTEXITCODE -ne 0) { throw "Pool initialize failed" }

stellar contract invoke --id $POOL_ID --source-account aegis-admin --network $NETWORK -- set_agent --agent $AGENT_ADDR --authorized true
if ($LASTEXITCODE -ne 0) { throw "Pool set_agent failed" }

Write-Host "[6/6] Saving public deployment manifest (zero secrets)..."
$Manifest = [ordered]@{
    schema_version = "2.0.0"
    network = "testnet"
    network_passphrase = $PASSPHRASE
    rpc_url = $RPC_URL
    deployed_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    contracts = [ordered]@{
        evidence_registry = [ordered]@{
            contract_id = $REG_ID
            wasm_sha256 = $REG_WASM_SHA
            explorer_url = "https://stellar.expert/explorer/testnet/contract/$REG_ID"
        }
        settlement_pool = [ordered]@{
            contract_id = $POOL_ID
            wasm_sha256 = $POOL_WASM_SHA
            explorer_url = "https://stellar.expert/explorer/testnet/contract/$POOL_ID"
        }
        token_sac = [ordered]@{
            asset = "native (XLM)"
            contract_id = $NATIVE_SAC_ID
            explorer_url = "https://stellar.expert/explorer/testnet/contract/$NATIVE_SAC_ID"
        }
    }
    parameters = [ordered]@{
        threshold_depth_cm = $THRESHOLD_DEPTH_CM
        standard_tranche_stroops = $STANDARD_TRANCHE
        standard_tranche_xlm = ($STANDARD_TRANCHE / 10000000)
        allow_modeled = $false
        pool_fund_amount_stroops = $POOL_FUND_AMOUNT
    }
    public_accounts = [ordered]@{
        admin = $ADMIN_ADDR
        issuer = $ISSUER_ADDR
        agent = $AGENT_ADDR
        beneficiary = $BEN_ADDR
    }
    proofs = [ordered]@{}
}

$OutPath = Join-Path $DeployDir "testnet.json"
$Manifest | ConvertTo-Json -Depth 6 | Set-Content -Path $OutPath -Encoding UTF8
Write-Host "Deployment manifest saved to $OutPath"
