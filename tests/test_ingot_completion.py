"""Ingot traceable calculation DAG, CSV review, selective disclosure, CLI, and claim invalidation acceptance tests."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_remediation import AUTH, client, water
from backend.app.calculation import evaluate_formula
from backend.app.traceable_accounting import (
    CalculationInput,
    SelectiveDisclosureEngine,
    TraceableCalculationDAG,
)


def _upload_and_approve(client, filename, csv_text):
    up = client.post("/integrated/traceable/documents", headers=AUTH, json={"filename": filename, "content": csv_text})
    assert up.status_code == 200, up.text
    doc = up.json()
    rev = client.post(
        f"/integrated/traceable/documents/{doc['document_id']}/review",
        headers=AUTH,
        json={"expected_revision": doc["revision"], "decision": "APPROVED", "rationale": "Verified CSV quantities against source."},
    )
    assert rev.status_code == 200, rev.text
    return rev.json()


def test_ingot_donor_marmara_quantities_traceable_dag_and_units(client):
    # Quantities drawn directly from Ingot-main/lib/samples/marmara.ts (Q3 totals for 2026-07..09)
    csv_text = (
        "field,value,unit\n"
        "crude_steel_t,180200,t\n"
        "hot_rolled_t,171200,t\n"
        "electricity_mwh,97590,kWh\n"
        "specific_direct_ef,0.35366,tCO2e\n"
    )
    doc = _upload_and_approve(client, "marmara_q3.csv", csv_text)
    calc = client.post(
        "/integrated/traceable/calculate",
        headers=AUTH,
        json={"document_id": doc["document_id"], "formula": "hot_rolled_t / crude_steel_t", "unit": "1"},
    )
    assert calc.status_code == 200, calc.text
    yield_ratio = calc.json()["nodes"][0]["result_value"]
    assert yield_ratio == pytest.approx(171200 / 180200, rel=1e-6)

    # Multi-step dependency DAG parity check
    dag = TraceableCalculationDAG()
    n1 = dag.add_node(
        "net_volume",
        "Retention basin net volume",
        "length_m * width_m * depth_m",
        [
            CalculationInput(name="length_m", value=50.0, unit="m"),
            CalculationInput(name="width_m", value=20.0, unit="m"),
            CalculationInput(name="depth_m", value=1.5, unit="m"),
        ],
        1500.0,
        "m3",
    )
    n2 = dag.add_node(
        "excavation_cost",
        "Excavation cost",
        "net_volume * unit_rate",
        [CalculationInput(name="unit_rate", value=45.0, unit="USD/m3")],
        67500.0,
        "USD",
        dependencies=[n1.node_id],
    )
    assert n2.result_value == 67500.0
    assert dag.verify_dag_integrity() is True
    with pytest.raises(ValueError, match="UNIT_MISMATCH"):
        evaluate_formula("a + b", [("a", 10.0, "m3"), ("b", 20.0, "USD")], [], "USD")


def test_selective_disclosure_rejects_empty_and_forged_proofs_and_cli_verifies(client, tmp_path, monkeypatch):
    doc = _upload_and_approve(client, "ops.csv", "field,value,unit\ndepth,2,m\narea,3,m2\nrate,500,USD\n")
    proof = client.post(
        f"/integrated/traceable/documents/{doc['document_id']}/disclose",
        headers=AUTH,
        json={"fields": ["depth", "area"]},
    ).json()
    assert "rate" not in proof["revealed_fields"]

    # Empty revealed_fields must not verify
    empty_proof = {**proof, "revealed_fields": {}}
    assert SelectiveDisclosureEngine.verify_disclosure(empty_proof) is False
    assert client.post("/integrated/traceable/selective-disclosure/verify", json={"proof": empty_proof}).json()["valid"] is False

    # Forged value on attested root fails both API and offline CLI
    forged = SelectiveDisclosureEngine.generate_proof(
        SelectiveDisclosureEngine.create_record(doc["document_id"], {"depth": {"value": 999, "unit": "m", "source_sha256": doc["source_sha256"]}}),
        ["depth"],
    )
    forged["attestation"] = proof["attestation"]
    assert client.post("/integrated/traceable/selective-disclosure/verify", json={"proof": forged}).json()["valid"] is False

    # Exported proof passes offline CLI verification against public-trust.json
    import os
    reviewers = json.loads(Path(os.environ["AEGIS_REVIEWERS_FILE"]).read_text(encoding="utf-8"))
    trust = {k: {kk: vv for kk, vv in v.items() if kk not in ("token_sha256", "private_key_path")} for k, v in reviewers.items()}
    trust_path = tmp_path / "public-trust.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    proof_path = tmp_path / "proof.json"
    proof_path.write_text(json.dumps(proof), encoding="utf-8")
    forged_path = tmp_path / "forged.json"
    forged_path.write_text(json.dumps(forged), encoding="utf-8")

    ok_run = subprocess.run(
        [sys.executable, "-m", "backend.app.evidence_cli", "verify-disclosure", str(proof_path), "--trust", str(trust_path)],
        capture_output=True,
        text=True,
    )
    assert ok_run.returncode == 0, ok_run.stdout + ok_run.stderr
    assert json.loads(ok_run.stdout)["valid"] is True

    bad_run = subprocess.run(
        [sys.executable, "-m", "backend.app.evidence_cli", "verify-disclosure", str(forged_path), "--trust", str(trust_path)],
        capture_output=True,
        text=True,
    )
    assert bad_run.returncode == 1


def test_public_claim_status_and_allowance_reflect_document_and_assessment_revocation(client, tmp_path, monkeypatch):
    doc = _upload_and_approve(client, "work.csv", "field,value,unit\ndepth,2,m\narea,3,m2\n")
    w = water()
    res = client.post(
        "/integrated/workflow/execute",
        headers=AUTH,
        json={"asset_id": "tank", "water_report": w, "document_calculations": [{"document_id": doc["document_id"], "formula": "depth * area", "unit": "m3"}]},
    )
    assert res.status_code == 200, res.text
    bid = res.json()["workflow_id"]
    scope = res.json()["bundle"]["active_version"]["metrics"]["scope"]
    policy_path = tmp_path / "policies.json"
    cap = 1_000_000_000.0
    policy_path.write_text(json.dumps({"tank": {scope["claim_type"]: {"units": "gCO2", "max_allowance": cap}}}), encoding="utf-8")
    monkeypatch.setenv("AEGIS_CLAIM_POLICIES_FILE", str(policy_path))

    entry = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    assert entry["document_bindings_valid"] is True
    assert client.post(
        f"/integrated/audit/reviews/{bid}/decision",
        headers=AUTH,
        json={"expected_revision": entry["revision"], "decision": "APPROVED", "rationale": "Approved water and bound CSV calculation."},
    ).status_code == 200

    assert client.post(f"/integrated/traceable/claims/from-assessment/{bid}", headers=AUTH).status_code == 200
    status_before = client.get("/integrated/traceable/claims?asset_id=tank").json()
    assert status_before["claims"][0]["status"] == "ACTIVE"
    qty = status_before["claims"][0]["quantity"]
    assert status_before["allowances"][0]["active_quantity"] == qty
    assert status_before["allowances"][0]["remaining_allowance"] == cap - qty

    # Withdraw source document approval -> linked claim must revoke and allowance must restore
    fresh_doc = client.get(f"/integrated/traceable/documents/{doc['document_id']}", headers=AUTH).json()
    assert client.post(
        f"/integrated/traceable/documents/{doc['document_id']}/review",
        headers=AUTH,
        json={"expected_revision": fresh_doc["revision"], "decision": "REJECTED", "rationale": "Measurement sheet withdrawn by auditor."},
    ).status_code == 200

    status_after = client.get("/integrated/traceable/claims?asset_id=tank").json()
    assert status_after["claims"][0]["status"] == "REVOKED"
    assert status_after["allowances"][0]["active_quantity"] == 0.0
    assert status_after["allowances"][0]["remaining_allowance"] == cap

    review_after = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    assert review_after["document_bindings_valid"] is False
    assert review_after["authorization_current"] is False
    assert review_after["linked_claims"][0]["status"] == "REVOKED"


@pytest.mark.parametrize(
    "filename,content",
    [
        ("report.pdf", "field,value,unit\ndepth,2,m\n"),
        ("bad_header.csv", "name,amount,unit\ndepth,2,m\n"),
        ("nan.csv", "field,value,unit\ndepth,nan,m\n"),
        ("bad_unit.csv", "field,value,unit\ndepth,2,hogsheads\n"),
        ("dup_field.csv", "field,value,unit\ndepth,2,m\ndepth,4,m\n"),
    ],
)
def test_csv_extraction_rejects_unsupported_and_ambiguous_inputs(client, filename, content):
    resp = client.post("/integrated/traceable/documents", headers=AUTH, json={"filename": filename, "content": content})
    assert resp.status_code == 422

