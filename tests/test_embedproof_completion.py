"""EmbedProof uncertainty screening benchmark, versioned amendments, pagination, and portable verification acceptance tests."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_remediation import AUTH, client, water
from backend.app.evidence_bundle import EmbedProofEngine, PortableEvidenceBundle
from backend.app.portable_evidence import decrypt_bundle


def test_screening_catches_skewed_and_high_variance_risk_vs_naive_mean_baseline():
    # Controlled synthetic screening benchmark against a naive mean-only baseline (not field calibration).
    scenarios = [
        # (name, samples, threshold, expected_verdict, naive_mean_passes)
        ("tight_above_target", [32.0, 33.5, 34.0, 35.0, 36.0, 37.5], 25.0, "SCREEN_PASSED", True),
        ("skewed_tail_risk", [5.0, 6.0, 30.0, 35.0, 40.0, 42.0], 25.0, "BORDERLINE_NEEDS_REVIEW", True),
        ("wide_variance_uncertainty", [10.0, 20.0, 30.0, 40.0, 50.0, 60.0], 25.0, "BORDERLINE_NEEDS_REVIEW", True),
        ("sub_target_mean_below", [10.0, 12.0, 14.0, 16.0, 18.0, 20.0], 25.0, "REJECTED", False),
    ]
    summary = []
    for name, samples, threshold, expected, naive_pass in scenarios:
        res = EmbedProofEngine.screen_uncertainty(name, samples, threshold, max_uncertainty_ratio=0.40)
        assert res.screening_verdict == expected, name
        assert res.calibrated_interval is None
        mean_pass = (sum(samples) / len(samples)) >= threshold
        assert mean_pass is naive_pass
        summary.append({
            "scenario": name,
            "naive_mean_pass": mean_pass,
            "aegis_verdict": res.screening_verdict,
            "p10": res.p10,
            "p50": res.p50,
            "p90": res.p90,
            "uncertainty_ratio": res.uncertainty_ratio,
        })
    # Skewed/wide scenarios pass naive mean check yet are correctly flagged BORDERLINE_NEEDS_REVIEW.
    assert summary[1]["naive_mean_pass"] is True and summary[1]["aegis_verdict"] == "BORDERLINE_NEEDS_REVIEW"
    assert summary[2]["naive_mean_pass"] is True and summary[2]["aegis_verdict"] == "BORDERLINE_NEEDS_REVIEW"

    with pytest.raises(ValueError, match="INVALID_SAMPLE_DATA"):
        EmbedProofEngine.screen_uncertainty("bools", [True, False, 1.0], 0.5)


def test_assessment_amendments_history_pagination_and_scope_lock(client):
    # Create two assessments to verify paginated listing
    w1 = water()
    r1 = client.post("/integrated/workflow/execute", headers=AUTH, json={"asset_id": "tank", "location_name": "Ward A", "water_report": w1}).json()
    r2 = client.post("/integrated/workflow/execute", headers=AUTH, json={"asset_id": "tank", "location_name": "Ward B", "water_report": w1}).json()
    bid = r1["workflow_id"]

    page1 = client.get("/integrated/audit/reviews?limit=1&offset=0", headers=AUTH).json()
    page2 = client.get("/integrated/audit/reviews?limit=1&offset=1", headers=AUTH).json()
    page3 = client.get("/integrated/audit/reviews?limit=1&offset=2", headers=AUTH).json()
    assert len(page1) == 1 and len(page2) == 1 and page3 == []
    assert {page1[0]["bundle_id"], page2[0]["bundle_id"]} == {r1["workflow_id"], r2["workflow_id"]}

    # Approve v1, then amend to v2, then amend to v3
    entry = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    assert client.post(
        f"/integrated/audit/reviews/{bid}/decision",
        headers=AUTH,
        json={"expected_revision": entry["revision"], "decision": "APPROVED", "rationale": "Initial baseline review approved."},
    ).status_code == 200

    entry = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    v2 = client.post(
        f"/integrated/audit/reviews/{bid}/amend",
        headers=AUTH,
        json={
            "expected_revision": entry["revision"],
            "rationale": "Clarify ward location name in evidence bundle.",
            "inputs": {"asset_id": "tank", "location_name": "Ward A Revised", "water_report": w1},
        },
    )
    assert v2.status_code == 200, v2.text
    assert v2.json()["bundle"]["active_version"]["version_id"] == 2
    assert v2.json()["bundle"]["reviewer_approval"] is None

    # Scope change during amendment must be rejected (409), even with a valid signed/recomputed report for another day
    from backend.app.routes.integrated_audit import WaterReportRequest, water_document
    inputs_other_day = w1["payload"]["inputs"]
    w_day2 = water_document(
        WaterReportRequest(
            asset_id="tank",
            operating_day="2025-01-02",
            source_id=inputs_other_day["source_id"],
            plan=inputs_other_day["plan"],
            **inputs_other_day["policy"],
        )
    )
    assert client.post(
        f"/integrated/audit/reviews/{bid}/amend",
        headers=AUTH,
        json={"expected_revision": v2.json()["revision"], "rationale": "Attempt period scope change.", "inputs": {"asset_id": "tank", "water_report": w_day2}},
    ).status_code == 409

    # History holds prior v1 (pending + approved) snapshots and supports pagination
    hist_all = client.get(f"/integrated/audit/reviews/{bid}/history", headers=AUTH).json()
    assert len(hist_all) == 2
    hist_p1 = client.get(f"/integrated/audit/reviews/{bid}/history?limit=1&offset=0", headers=AUTH).json()
    hist_p2 = client.get(f"/integrated/audit/reviews/{bid}/history?limit=1&offset=1", headers=AUTH).json()
    assert len(hist_p1) == 1 and len(hist_p2) == 1 and hist_p1[0] != hist_p2[0]


def test_portable_encrypted_export_and_independent_python_node_verifiers(client, tmp_path):
    res = client.post("/integrated/workflow/execute", headers=AUTH, json={"asset_id": "tank", "location_name": "Kurla", "water_report": water()}).json()
    bid = res["workflow_id"]
    entry = client.get(f"/integrated/audit/reviews/{bid}", headers=AUTH).json()
    client.post(
        f"/integrated/audit/reviews/{bid}/decision",
        headers=AUTH,
        json={"expected_revision": entry["revision"], "decision": "CHANGES_REQUESTED", "rationale": "Needs meter certificate attachment."},
    )

    portable = client.get(f"/integrated/audit/reviews/{bid}/portable-export", headers=AUTH).json()
    assert portable["format"] == "AEGIS-PORTABLE-v2"

    encrypted = client.post(
        f"/integrated/audit/reviews/{bid}/encrypted-export",
        headers=AUTH,
        json={"passphrase": "aegis-strong-passphrase-16plus"},
    ).json()
    decrypted = decrypt_bundle(encrypted, "aegis-strong-passphrase-16plus")
    assert decrypted == portable

    reviewers = json.loads(Path(os.environ["AEGIS_REVIEWERS_FILE"]).read_text(encoding="utf-8"))
    trust = {k: {kk: vv for kk, vv in v.items() if kk not in ("token_sha256", "private_key_path")} for k, v in reviewers.items()}

    pkg_path = tmp_path / "portable.json"
    trust_path = tmp_path / "trust.json"
    pkg_path.write_text(json.dumps(portable, ensure_ascii=False), encoding="utf-8")
    trust_path.write_text(json.dumps(trust), encoding="utf-8")

    # Python CLI verifier passes
    py_ok = subprocess.run(
        [sys.executable, "-m", "backend.app.evidence_cli", "verify", str(pkg_path), "--trust", str(trust_path)],
        capture_output=True,
        text=True,
    )
    assert py_ok.returncode == 0, py_ok.stdout + py_ok.stderr
    assert json.loads(py_ok.stdout)["decision"] == "CHANGES_REQUESTED"

    # Node verifier passes
    node_script = Path(__file__).resolve().parents[1] / "scripts/verify-portable.mjs"
    node_ok = subprocess.run(["node", str(node_script), str(pkg_path), str(trust_path)], capture_output=True, text=True)
    assert node_ok.returncode == 0, node_ok.stdout + node_ok.stderr
    assert json.loads(node_ok.stdout)["reviewer_signature_valid"] is True

    # Revoked or expired key fails both Python and Node verifiers
    expired_trust = {k: {**v, "not_after": time.time() - 120} for k, v in trust.items()}
    expired_path = tmp_path / "expired-trust.json"
    expired_path.write_text(json.dumps(expired_trust), encoding="utf-8")
    assert subprocess.run([sys.executable, "-m", "backend.app.evidence_cli", "verify", str(pkg_path), "--trust", str(expired_path)], capture_output=True).returncode == 1
    assert subprocess.run(["node", str(node_script), str(pkg_path), str(expired_path)], capture_output=True).returncode == 1

    # Tampered rationale fails even if bundle_digest is recomputed
    tampered = json.loads(pkg_path.read_text(encoding="utf-8"))
    b = PortableEvidenceBundle.model_validate(tampered["bundle"])
    b.reviewer_approval.rationale = "Rewritten rationale"
    b.bundle_digest = b.compute_digest()
    tampered["bundle"] = b.model_dump(mode="json")
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert subprocess.run([sys.executable, "-m", "backend.app.evidence_cli", "verify", str(tampered_path), "--trust", str(trust_path)], capture_output=True).returncode == 1
    assert subprocess.run(["node", str(node_script), str(tampered_path), str(trust_path)], capture_output=True).returncode == 1
