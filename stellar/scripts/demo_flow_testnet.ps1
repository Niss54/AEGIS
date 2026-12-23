# ==============================================================================
# AEGIS -> Stellar Hacks: Full Orbit
# Runs the end-to-end 6-step verifiable Testnet proof sequence against the
# deployed contracts in stellar/deployments/testnet.json (zero fake hashes!).
# ==============================================================================
$ErrorActionPreference = "Continue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$StellarDir = Split-Path -Parent $ScriptDir
$RepoDir = Split-Path -Parent $StellarDir
$ManifestPath = Join-Path $StellarDir "deployments\testnet.json"

if (-not (Test-Path $ManifestPath)) {
    throw "Missing $ManifestPath. Run deploy_testnet.ps1 first."
}

if (Test-Path "$env:USERPROFILE\.cargo\bin") {
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
}

$m = Get-Content $ManifestPath -Raw | ConvertFrom-Json
$REG_ID = $m.contracts.evidence_registry.contract_id
$POOL_ID = $m.contracts.settlement_pool.contract_id
$ADMIN_ADDR = $m.public_accounts.admin
$ISSUER_ADDR = $m.public_accounts.issuer
$AGENT_ADDR = $m.public_accounts.agent
$BEN_ADDR = $m.public_accounts.beneficiary
$NETWORK = "testnet"

Write-Host "Using Registry : $REG_ID"
Write-Host "Using Pool     : $POOL_ID"

# Use Python 3.12 to derive deterministic canonical v2 SHA-256 digests and claim_key
$Py = "C:\Users\nisha\AppData\Local\Programs\Python\Python312\python.exe"
$HashesJson = & $Py -c @"
import hashlib, json
def sha256(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
claim_key = sha256('mumbai-mithi|geom-v1-mithi-core|2026-12-23T00:00:00Z|2026-12-24T00:00:00Z|v2.0.0')
obs_digest = sha256(json.dumps({'domain':'AEGIS_V2','network':'stellar-testnet','contract_id':'$POOL_ID','origin':'observed','depth_cm':72,'claim_key':claim_key}, sort_keys=True, separators=(',',':')))
syn_digest = sha256(json.dumps({'domain':'AEGIS_V2','network':'stellar-testnet','contract_id':'$POOL_ID','origin':'synthetic','depth_cm':85,'claim_key':claim_key}, sort_keys=True, separators=(',',':')))
replay_digest = sha256(json.dumps({'domain':'AEGIS_V2','network':'stellar-testnet','contract_id':'$POOL_ID','origin':'observed','depth_cm':74,'replayed_ts':'2026-12-23T18:00:00Z','claim_key':claim_key}, sort_keys=True, separators=(',',':')))
unanchored = sha256('aegis-never-anchored-digest-demo')
print(json.dumps({
  'claim_key': claim_key,
  'obs_digest': obs_digest,
  'obs_ref': sha256('report-obs-001'),
  'syn_digest': syn_digest,
  'syn_ref': sha256('report-syn-001'),
  'replay_digest': replay_digest,
  'replay_ref': sha256('report-obs-replay-002'),
  'unanchored_digest': unanchored
}))
"@
$h = $HashesJson | ConvertFrom-Json

Write-Host "`n[TX 1] Funding SettlementPool with 20 XLM (200000000 stroops)..."
stellar contract invoke --id $POOL_ID --source-account aegis-admin --network $NETWORK -- fund_pool --donor $ADMIN_ADDR --amount 200000000

Write-Host "`n[TX 2] Anchoring OBSERVED evidence (origin=0)..."
stellar contract invoke --id $REG_ID --source-account aegis-issuer --network $NETWORK -- anchor_evidence `
    --issuer $ISSUER_ADDR --digest $h.obs_digest --report_ref $h.obs_ref --claim_key $h.claim_key `
    --schema_version 2 --data_origin 0

Write-Host "`n[PROOF 3] Attempting settle_relief on UNANCHORED digest (expect Error(Contract, #5) EvidenceNotAnchored)..."
stellar contract invoke --id $POOL_ID --source-account aegis-agent --network $NETWORK --send=no -- settle_relief `
    --agent $AGENT_ADDR --evidence_digest $h.unanchored_digest --depth_cm 75 --beneficiary $BEN_ADDR

Write-Host "`n[TX 4a] Anchoring SYNTHETIC evidence (origin=2)..."
stellar contract invoke --id $REG_ID --source-account aegis-issuer --network $NETWORK -- anchor_evidence `
    --issuer $ISSUER_ADDR --digest $h.syn_digest --report_ref $h.syn_ref --claim_key $h.claim_key `
    --schema_version 2 --data_origin 2

Write-Host "`n[PROOF 4b] Attempting settle_relief on SYNTHETIC evidence (expect Error(Contract, #6) SyntheticEvidenceRejected)..."
stellar contract invoke --id $POOL_ID --source-account aegis-agent --network $NETWORK --send=no -- settle_relief `
    --agent $AGENT_ADDR --evidence_digest $h.syn_digest --depth_cm 85 --beneficiary $BEN_ADDR

Write-Host "`n[TX 5] Executing VALID settle_relief on OBSERVED evidence (expect 50000000 stroops = 5 XLM paid)..."
stellar contract invoke --id $POOL_ID --source-account aegis-agent --network $NETWORK -- settle_relief `
    --agent $AGENT_ADDR --evidence_digest $h.obs_digest --depth_cm 72 --beneficiary $BEN_ADDR

Write-Host "`n[TX 6a] Anchoring SECOND distinct digest with SAME claim_key..."
stellar contract invoke --id $REG_ID --source-account aegis-issuer --network $NETWORK -- anchor_evidence `
    --issuer $ISSUER_ADDR --digest $h.replay_digest --report_ref $h.replay_ref --claim_key $h.claim_key `
    --schema_version 2 --data_origin 0

Write-Host "`n[PROOF 6b] Attempting period double-count settle_relief (expect Error(Contract, #10) ClaimPeriodAlreadySettled)..."
stellar contract invoke --id $POOL_ID --source-account aegis-agent --network $NETWORK --send=no -- settle_relief `
    --agent $AGENT_ADDR --evidence_digest $h.replay_digest --depth_cm 74 --beneficiary $BEN_ADDR

Write-Host "`nDone! Pool balance now:"
stellar contract invoke --id $POOL_ID --source-account aegis-admin --network $NETWORK -- get_pool_balance
