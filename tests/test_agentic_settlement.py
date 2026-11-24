"""
AEGIS-CLIMATE — Phase 4: Autonomous Stablecoin Settlement & Micro-Disaster Bond Liquidity Layer Test Suite
Validates:
1. Programmatic USDC emergency relief settlement for AI agents
2. UNDP Double-Counting Defense (duplicate digest prevention)
3. Parametric flood depth thresholding (min 50cm)
4. Programmatic carbon offset retirement (CarbonFloodCredit / Toucan Protocol)
5. REST API endpoints & blockchain stats telemetry
"""
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.blockchain.chain_client import chain_client

client = TestClient(app)


def test_chain_client_stats_includes_settlement_pool():
    """Verify blockchain stats include AgenticSettlementPool contract and telemetry."""
    stats = chain_client.get_stats()
    assert "contracts" in stats
    assert "AgenticSettlementPool" in stats["contracts"]
    assert "ClimateEvidenceRegistry" in stats["contracts"]
    assert "settlement_events" in stats
    assert "total_settled_usdc" in stats


def test_chain_client_settle_relief_success():
    # No reviewed transaction adapter exists; neither first nor repeated calls may fabricate receipts.
    for _ in range(2):
        with pytest.raises(ValueError,match='ACTION_NOT_AUTHORIZED'):
            chain_client.settle_emergency_relief('0x'+'a'*64,75,'0x'+'1'*40)


def test_chain_client_undp_double_counting_prevention():
    # No reviewed transaction adapter exists; neither first nor repeated calls may fabricate receipts.
    for _ in range(2):
        with pytest.raises(ValueError,match='ACTION_NOT_AUTHORIZED'):
            chain_client.settle_emergency_relief('0x'+'b'*64,80,'0x'+'1'*40)


def test_chain_client_depth_threshold_rejection():
    """Verify rejection when flood depth is below 50cm trigger threshold."""
    digest = "0x" + "c" * 64
    beneficiary = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"

    with pytest.raises(ValueError, match="below the 50cm trigger threshold"):
        chain_client.settle_emergency_relief(digest, 30, beneficiary)


def test_chain_client_retire_offset_resilience():
    # No reviewed transaction adapter exists; neither first nor repeated calls may fabricate receipts.
    for _ in range(2):
        with pytest.raises(ValueError,match='ACTION_NOT_AUTHORIZED'):
            chain_client.retire_offset_for_flood_resilience(100,'0x'+'d'*64,'QA refusal')


def test_rest_api_settle_relief_endpoint():
    response=client.post('/api/v2/blockchain/settle-relief',json={'evidence_digest': '0xeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee', 'flood_depth_cm': 68, 'municipal_beneficiary': '0x1111111111111111111111111111111111111111'})
    assert response.status_code==409
    assert 'ACTION_NOT_AUTHORIZED' in response.json()['detail']


def test_rest_api_retire_offset_resilience_endpoint():
    response=client.post('/api/v2/blockchain/cfmc/retire-resilience',json={'amount': 75, 'evidence_digest': '0xffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff', 'memo': 'QA'})
    assert response.status_code==409
    assert 'ACTION_NOT_AUTHORIZED' in response.json()['detail']
