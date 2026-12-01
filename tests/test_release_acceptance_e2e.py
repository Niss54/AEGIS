"""End-to-end release acceptance: full 5-donor journey, admission controls, Docker gates, and notice consistency."""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from tests.test_remediation import AUTH, client, water
from backend.app.planning_intent import compile_constraints
from backend.app.portable_evidence import decrypt_bundle
from backend.app.routes.analyze import HISTORICAL_EVENTS


def test_complete_end_to_end_combined_journey(client, tmp_path, monkeypatch):
    # 1. Server risk event
    snapshot = {"event_id": "risk-e2e-01", "lat": 19.0415, "lon": 72.8515, "agent2": {"waterlogging_depth_cm": 78}}
    monkeypatch.setitem(HISTORICAL_EVENTS, "risk-e2e-01", SimpleNamespace(model_dump=lambda **kw: snapshot))

    # 2. Eco-Planner intent compilation + risk-bound spatial planning
    compiled = compile_constraints("Flood protection under 50k USD without trees", 100000.0)
    assert compiled.budget_usd == 50000.0
    spatial = {
        "site_id": "tank",
        "coordinate_system": "EPSG:4326",
        "constraints_source_id": "ward-cadastre-v1",
        "aoi_polygon": {"type": "Polygon", "coordinates": [[[72.85, 19.04], [72.853, 19.04], [72.853, 19.043], [72.85, 19.043], [72.85, 19.04]]]},
        "protected_buildings": [{"type": "Polygon", "coordinates": [[[72.851, 19.041], [72.852, 19.041], [72.852, 19.042], [72.851, 19.042], [72.851, 19.041]]]}],
        "protected_roads": [],
        "budget_usd": compiled.budget_usd,
        "planner_intent": compiled.goal,
        "excluded_interventions": [x.value for x in compiled.excluded_interventions],
    }
    plan_res = client.post("/integrated/planning/from-risk/risk-e2e-01", json=spatial)
    assert plan_res.status_code == 200, plan_res.text

    # 3. Ingot CSV upload, approval, calculation, and selective disclosure
    doc_up = client.post("/integrated/traceable/documents", headers=AUTH, json={"filename": "culvert.csv", "content": "field,value,unit\ndepth,2,m\narea,10,m2\nrate,200,USD\n"}).json()
    doc = client.post(
        f"/integrated/traceable/documents/{doc_up['document_id']}/review",
        headers=AUTH,
        json={"expected_revision": doc_up["revision"], "decision": "APPROVED", "rationale": "Checked field measurement sheet."},
    ).json()
    proof = client.post(f"/integrated/traceable/documents/{doc['document_id']}/disclose", headers=AUTH, json={"fields": ["depth", "area"]}).json()
    assert "rate" not in proof["revealed_fields"]
    assert client.post("/integrated/traceable/selective-disclosure/verify", json={"proof": proof}).json()["valid"] is True

    # 4. Combined workflow execute (Tomorrow's Reserve water + Eco-Planner risk/plan + Ingot calc + EmbedProof uncertainty)
    payload = {
        "asset_id": "tank",
        "location_name": "Ward Kurla",
        "coordinates": {"lat": 19.0415, "lon": 72.8515},
        "water_report": water(),
        "risk_event_id": "risk-e2e-01",
        "spatial_input": spatial,
        "simulation_samples": [30.0, 32.0, 34.0, 35.0, 36.0],
        "target_threshold": 25.0,
        "document_calculations": [{"document_id": doc["document_id"], "formula": "depth * area", "unit": "m3"}],
    }
    created = client.post("/integrated/workflow/execute", headers=AUTH, json=payload)
    assert created.status_code == 200, created.text
    bid = created.json()["workflow_id"]

    # 5. Amend + review + portable/encrypted export + independent CLI & Node verification
    entry = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    amended = client.post(
        f"/integrated/audit/reviews/{bid}/amend",
        headers=AUTH,
        json={"expected_revision": entry["revision"], "rationale": "Refine ward location label.", "inputs": {**payload, "location_name": "Ward Kurla North"}},
    )
    assert amended.status_code == 200, amended.text
    rev2 = amended.json()["revision"]

    signed = client.post(
        f"/integrated/audit/reviews/{bid}/decision",
        headers=AUTH,
        json={"expected_revision": rev2, "decision": "APPROVED", "rationale": "All physical, spatial, and document checks verified."},
    )
    assert signed.status_code == 200, signed.text
    assert signed.json()["settlement_eligible"] is False

    portable = client.get(f"/integrated/audit/reviews/{bid}/portable-export", headers=AUTH).json()
    encrypted = client.post(f"/integrated/audit/reviews/{bid}/encrypted-export", headers=AUTH, json={"passphrase": "release-passphrase-16plus"}).json()
    assert decrypt_bundle(encrypted, "release-passphrase-16plus") == portable

    reviewers = json.loads(Path(os.environ["AEGIS_REVIEWERS_FILE"]).read_text(encoding="utf-8"))
    trust = {k: {kk: vv for kk, vv in v.items() if kk not in ("token_sha256", "private_key_path")} for k, v in reviewers.items()}
    pkg_file = tmp_path / "pkg.json"
    trust_file = tmp_path / "trust.json"
    pkg_file.write_text(json.dumps(portable, ensure_ascii=False), encoding="utf-8")
    trust_file.write_text(json.dumps(trust), encoding="utf-8")
    assert subprocess.run([sys.executable, "-m", "backend.app.evidence_cli", "verify", str(pkg_file), "--trust", str(trust_file)], check=False).returncode == 0
    node_script = Path(__file__).resolve().parents[1] / "scripts/verify-portable.mjs"
    assert subprocess.run(["node", str(node_script), str(pkg_file), str(trust_file)], check=False).returncode == 0

    # 6. Register accounting claim, check public status, withdraw approval -> revoked claim & restored allowance
    scope = signed.json()["bundle"]["active_version"]["metrics"]["scope"]
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps({"tank": {scope["claim_type"]: {"units": "gCO2", "max_allowance": 1_000_000_000}}}), encoding="utf-8")
    monkeypatch.setenv("AEGIS_CLAIM_POLICIES_FILE", str(policy_path))
    assert client.post(f"/integrated/traceable/claims/from-assessment/{bid}", headers=AUTH).status_code == 200
    assert client.get("/integrated/traceable/claims?asset_id=tank").json()["claims"][0]["status"] == "ACTIVE"

    latest = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    assert client.post(
        f"/integrated/audit/reviews/{bid}/decision",
        headers=AUTH,
        json={"expected_revision": latest["revision"], "decision": "REJECTED", "rationale": "Withdrawing approval after post-review audit."},
    ).status_code == 200
    after = client.get("/integrated/traceable/claims?asset_id=tank").json()
    assert after["claims"][0]["status"] == "REVOKED"
    assert after["allowances"][0]["active_quantity"] == 0.0
    assert after["allowances"][0]["remaining_allowance"] == 1_000_000_000.0


def test_guest_deduplication_quota_rate_limit_and_archival(client, monkeypatch):
    monkeypatch.setenv("AEGIS_GUEST_ASSET_QUOTA", "2")
    monkeypatch.setenv("AEGIS_GUEST_RATE_LIMIT", "4")
    w = water()

    # Identical unauthenticated submission deduplicates instead of consuming storage slots
    a1 = client.post("/integrated/workflow/execute", json={"asset_id": "tank", "location_name": "One", "water_report": w})
    a2 = client.post("/integrated/workflow/execute", json={"asset_id": "tank", "location_name": "One", "water_report": w})
    assert a1.status_code == 200 and a2.status_code == 200
    assert a2.json()["workflow_id"] == a1.json()["workflow_id"]
    assert a2.json().get("deduplicated") is True

    # Distinct guest submissions consume quota up to per-asset cap (2), then reject without blocking authenticated documents
    b1 = client.post("/integrated/workflow/execute", json={"asset_id": "tank", "location_name": "Two", "water_report": w})
    assert b1.status_code == 200
    b2 = client.post("/integrated/workflow/execute", json={"asset_id": "tank", "location_name": "Three", "water_report": w})
    assert b2.status_code == 422
    assert "quota" in b2.json()["detail"].lower()

    # Burst past guest rate limit hits 429; authenticated document workflow remains completely unblocked
    burst = client.post("/integrated/workflow/execute", json={"asset_id": "tank", "location_name": "Four", "water_report": w})
    assert burst.status_code == 429
    doc = client.post("/integrated/traceable/documents", headers=AUTH, json={"filename": "trusted.csv", "content": "field,value,unit\ndepth,2,m\n"})
    assert doc.status_code == 200

    # Authenticated archival reclaims old guest records
    archived = client.post("/integrated/audit/archive", headers=AUTH, json={"kind": "assessment", "admission": "guest", "keep_latest": 0})
    assert archived.status_code == 200
    assert archived.json()["archived_count"] == 2
    assert archived.json()["remaining_count"] == 0


def test_dockerfile_gates_and_reconciled_notices():
    root = Path(__file__).resolve().parents[1]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert "|| mkdir -p dist" not in dockerfile
    assert "|| npm install" not in dockerfile
    assert "npm run build && test -f /build/dist/index.html" in dockerfile
    assert "test -f /app/frontend/dist/index.html" in dockerfile

    notices = (root / "NOTICES.md").read_text(encoding="utf-8")
    third_party = (root / "docs/THIRD_PARTY_INTEGRATIONS.md").read_text(encoding="utf-8")
    for text in (notices, third_party):
        assert "2026 Aryan Mashalkar" in text
        assert "2026 Andrea Jane Williams" in text
        assert "2026 ZNLong2203" in text
        assert "2026 Bhavya Dhoot" in text
        assert "Eco-Planner" in text and "AGPL-3.0" in text
        assert "Copernicus Sentinel-2" in text

