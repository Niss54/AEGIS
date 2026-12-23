#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STELLAR_DIR="$(dirname "$SCRIPT_DIR")"
DEPLOY_DIR="$STELLAR_DIR/deployments"
mkdir -p "$DEPLOY_DIR"

NETWORK="testnet"
RPC_URL="https://soroban-testnet.stellar.org"
PASSPHRASE="Test SDF Network ; September 2015"
THRESHOLD_DEPTH_CM=50
STANDARD_TRANCHE=50000000

echo "[1/5] Ensuring Testnet keys exist and are funded..."
for name in aegis-admin aegis-issuer aegis-agent aegis-beneficiary; do
  if ! stellar keys address "$name" >/dev/null 2>&1; then
    stellar keys generate "$name" --network "$NETWORK" --fund
  fi
done

ADMIN_ADDR="$(stellar keys address aegis-admin)"
ISSUER_ADDR="$(stellar keys address aegis-issuer)"
AGENT_ADDR="$(stellar keys address aegis-agent)"
BEN_ADDR="$(stellar keys address aegis-beneficiary)"

echo "[2/5] Building Soroban WASM contracts..."
(cd "$STELLAR_DIR" && stellar contract build)

REG_WASM="$STELLAR_DIR/target/wasm32v1-none/release/aegis_evidence_registry.wasm"
POOL_WASM="$STELLAR_DIR/target/wasm32v1-none/release/aegis_settlement_pool.wasm"

echo "[3/5] Resolving native XLM SAC wrapper..."
NATIVE_SAC_ID="$(stellar contract id asset --asset native --network "$NETWORK")"

echo "[4/5] Deploying contracts..."
REG_ID="$(stellar contract deploy --wasm "$REG_WASM" --source-account aegis-admin --network "$NETWORK")"
POOL_ID="$(stellar contract deploy --wasm "$POOL_WASM" --source-account aegis-admin --network "$NETWORK")"

echo "[5/5] Initializing contracts and authorizing roles..."
stellar contract invoke --id "$REG_ID" --source-account aegis-admin --network "$NETWORK" -- \
  initialize --admin "$ADMIN_ADDR"
stellar contract invoke --id "$REG_ID" --source-account aegis-admin --network "$NETWORK" -- \
  set_issuer --issuer "$ISSUER_ADDR" --authorized true

stellar contract invoke --id "$POOL_ID" --source-account aegis-admin --network "$NETWORK" -- \
  initialize \
  --admin "$ADMIN_ADDR" \
  --token "$NATIVE_SAC_ID" \
  --evidence_registry "$REG_ID" \
  --threshold_depth_cm "$THRESHOLD_DEPTH_CM" \
  --standard_tranche "$STANDARD_TRANCHE" \
  --allow_modeled false
stellar contract invoke --id "$POOL_ID" --source-account aegis-admin --network "$NETWORK" -- \
  set_agent --agent "$AGENT_ADDR" --authorized true

cat > "$DEPLOY_DIR/testnet.json" <<EOF
{
  "schema_version": "2.0.0",
  "network": "testnet",
  "network_passphrase": "$PASSPHRASE",
  "rpc_url": "$RPC_URL",
  "contracts": {
    "evidence_registry": {
      "contract_id": "$REG_ID",
      "explorer_url": "https://stellar.expert/explorer/testnet/contract/$REG_ID"
    },
    "settlement_pool": {
      "contract_id": "$POOL_ID",
      "explorer_url": "https://stellar.expert/explorer/testnet/contract/$POOL_ID"
    },
    "token_sac": {
      "asset": "native (XLM)",
      "contract_id": "$NATIVE_SAC_ID",
      "explorer_url": "https://stellar.expert/explorer/testnet/contract/$NATIVE_SAC_ID"
    }
  },
  "public_accounts": {
    "admin": "$ADMIN_ADDR",
    "issuer": "$ISSUER_ADDR",
    "agent": "$AGENT_ADDR",
    "beneficiary": "$BEN_ADDR"
  }
}
EOF

echo "Saved $DEPLOY_DIR/testnet.json"
