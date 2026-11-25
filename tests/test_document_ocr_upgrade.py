"""Tests for Track 1 (Ingot++): grounded PDF/image/OCR extraction, copy detection, human corrections, and API upload."""
import base64
import io
import json
from PIL import Image, ImageDraw

from backend.app.document_ocr import extract_multimodal_document, parse_localized_number
from tests.test_remediation import AUTH, client


def _make_minimal_pdf(lines: list[str]) -> bytes:
    """Create a real valid single-page PDF with embedded Helvetica text (no external tools required)."""
    stream_cmds = ["BT", "/F1 12 Tf", "50 750 Td"]
    for i, ln in enumerate(lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if i > 0:
            stream_cmds.append("0 -18 Td")
        stream_cmds.append(f"({esc}) Tj")
    stream_cmds.append("ET")
    stream = "\n".join(stream_cmds).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(buf.tell())
        buf.write(o)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()


def test_localized_number_formats():
    assert parse_localized_number("1.234,56") == 1234.56
    assert parse_localized_number("1,234.56") == 1234.56
    assert parse_localized_number("1,23,456") == 123456.0
    assert parse_localized_number("12,5") == 12.5


def test_pdf_deterministic_extraction_approval_and_calculation_api(client):
    pdf_bytes = _make_minimal_pdf([
        "Mithi Desilting Work Sheet",
        "silt_depth: 2.5 m",
        "excavation_area: 1,200.0 m2",
        "haul_mass: 3,000 kg",
    ])
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    up = client.post(
        "/integrated/traceable/documents/upload-binary",
        headers=AUTH,
        json={"filename": "work_sheet.pdf", "content_base64": b64, "mode": "deterministic"},
    )
    assert up.status_code == 200, up.text
    doc = up.json()
    assert doc["extraction_method"].startswith("pdfplumber_")
    by_name = {r["field_name"]: r for r in doc["records"]}
    assert by_name["silt_depth"]["extracted_value"] == 2.5 and by_name["silt_depth"]["unit"] == "m"
    assert by_name["excavation_area"]["extracted_value"] == 1200.0 and by_name["excavation_area"]["unit"] == "m2"
    # 3000 kg normalized cleanly to 3.0 t
    assert by_name["haul_mass"]["extracted_value"] == 3.0 and by_name["haul_mass"]["unit"] == "t"

    # Correct excavation_area during review & compute traced volume = 2.5 * 1000 = 2500 m3
    rev = client.post(
        f"/integrated/traceable/documents/{doc['document_id']}/review",
        headers=AUTH,
        json={
            "expected_revision": doc["revision"],
            "decision": "APPROVED",
            "rationale": "Verified PDF engineering log against site measurements.",
            "corrected_values": {"excavation_area": 1000.0},
        },
    )
    assert rev.status_code == 200, rev.text
    calc = client.post(
        "/integrated/traceable/calculate",
        headers=AUTH,
        json={"document_id": doc["document_id"], "formula": "silt_depth * excavation_area", "unit": "m3"},
    )
    assert calc.status_code == 200, calc.text
    assert calc.json()["nodes"][0]["result_value"] == 2500.0


def test_ai_image_ocr_copy_detection_and_ungrounded_snippet_warning():
    img = Image.new("RGB", (64, 64), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 50, 50], outline=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    def fake_gemini(raw: bytes, mime: str, fname: str):
        assert mime == "image/png"
        return {
            "document_type": "invoice",
            "is_copy": True,
            "warnings": [],
            "lines": [
                {
                    "field_name": "natural_gas_energy",
                    "raw_value": "1.250,5",
                    "unit": "MWh",
                    "verbatim_snippet": "Natural Gas Delivered: 1.250,5 MWh (COPY)",
                    "page": 1,
                    "confidence": 0.96,
                }
            ],
        }

    out = extract_multimodal_document("scan_invoice.png", png_bytes, mode="ai", ai_extractor=fake_gemini)
    assert out["extraction_method"] == "gemini_multimodal_v1"
    assert out["is_copy"] is True
    assert any("COPY_STAMP_DETECTED" in w for w in out["warnings"])
    assert out["records"][0]["extracted_value"] == 1250500.0
    assert out["records"][0]["unit"] == "kWh"
    assert out["records"][0]["requires_human_review"] is True


def test_ai_ungrounded_snippet_flagged_when_local_pdf_text_differs():
    pdf_bytes = _make_minimal_pdf(["Actual verified pipe length: 120 m"])

    def hallucinating_gemini(raw: bytes, mime: str, fname: str):
        return {
            "is_copy": False,
            "lines": [
                {
                    "field_name": "pipe_length",
                    "raw_value": "9999",
                    "unit": "m",
                    "verbatim_snippet": "Fabricated length: 9999 m",
                    "confidence": 0.99,
                }
            ],
        }

    out = extract_multimodal_document("hallucination.pdf", pdf_bytes, mode="ai", ai_extractor=hallucinating_gemini)
    assert any("UNGROUNDED_ROW" in w for w in out["warnings"])
    assert out["records"][0]["confidence_score"] <= 0.45
    assert out["records"][0]["requires_human_review"] is True


def test_corrupt_image_bytes_rejected():
    import pytest
    with pytest.raises(ValueError, match="Invalid PNG"):
        extract_multimodal_document("fake.png", b"NOT_A_PNG_FILE")
