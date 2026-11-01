"""Grounded multimodal PDF, Image OCR, and table extractor for traceable quantities.

Extends deterministic CSV extraction to PDFs (selectable text + scanned images)
and raster images (PNG/JPEG/WebP), verifying AI extractions against extracted text,
converting locale-formatted numbers safely, and flagging copy watermarks or
ungrounded rows for human review.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend.app.traceable_accounting import ExtractedDocumentQuantity

SUPPORTED_AEGIS_UNITS = {"m", "m2", "m3", "L", "litres", "t", "tonnes", "USD", "tCO2e", "gCO2", "kWh", "1"}

UNIT_ALIASES: Dict[str, Tuple[str, float]] = {
    "m": ("m", 1.0),
    "meter": ("m", 1.0),
    "meters": ("m", 1.0),
    "metre": ("m", 1.0),
    "metres": ("m", 1.0),
    "m2": ("m2", 1.0),
    "m^2": ("m2", 1.0),
    "m²": ("m2", 1.0),
    "sqm": ("m2", 1.0),
    "sq.m": ("m2", 1.0),
    "sq m": ("m2", 1.0),
    "m3": ("m3", 1.0),
    "m^3": ("m3", 1.0),
    "m³": ("m3", 1.0),
    "cum": ("m3", 1.0),
    "cu.m": ("m3", 1.0),
    "cu m": ("m3", 1.0),
    "l": ("L", 1.0),
    "litre": ("L", 1.0),
    "litres": ("L", 1.0),
    "liter": ("L", 1.0),
    "liters": ("L", 1.0),
    "t": ("t", 1.0),
    "ton": ("t", 1.0),
    "tons": ("t", 1.0),
    "tonne": ("t", 1.0),
    "tonnes": ("t", 1.0),
    "metric ton": ("t", 1.0),
    "metric tons": ("t", 1.0),
    "kg": ("t", 0.001),
    "kilogram": ("t", 0.001),
    "kilograms": ("t", 0.001),
    "usd": ("USD", 1.0),
    "$": ("USD", 1.0),
    "dollar": ("USD", 1.0),
    "dollars": ("USD", 1.0),
    "kwh": ("kWh", 1.0),
    "mwh": ("kWh", 1000.0),
    "tco2e": ("tCO2e", 1.0),
    "tco2": ("tCO2e", 1.0),
    "gco2": ("gCO2", 1.0),
    "kgco2": ("gCO2", 1000.0),
}

COPY_PATTERNS = re.compile(r"\b(COPY|KOPYA|SURET|DUPLICATE|SPECIMEN|DRAFT\s+ONLY)\b", re.I)


def parse_localized_number(raw: Any) -> float:
    """Parse US (1,234.56), Turkish/EU (1.234,56), or Indian (1,23,456.78) numbers safely."""
    if isinstance(raw, bool):
        raise ValueError("Boolean is not a valid quantity")
    if isinstance(raw, (int, float)):
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError("Non-finite quantity")
        return val
    text = str(raw or "").strip().replace(" ", "")
    if not text:
        raise ValueError("Empty numeric value")
    # Remove leading +
    if text.startswith("+"):
        text = text[1:]
    if not re.fullmatch(r"-?[\d.,]+", text):
        raise ValueError(f"Non-numeric characters in '{raw}'")

    if "," in text and "." in text:
        # Whichever separator appears last is decimal
        if text.rfind(",") > text.rfind("."):
            norm = text.replace(".", "").replace(",", ".")
        else:
            norm = text.replace(",", "")
    elif "," in text:
        # Either thousands groups (1,234 or 1,23,456) or EU decimal (12,50)
        parts = text.split(",")
        if len(parts[-1]) in (1, 2) and len(parts) == 2:
            norm = text.replace(",", ".")
        elif all(len(p) == 3 for p in parts[1:]) or (len(parts) >= 3 and len(parts[-1]) == 3):
            norm = text.replace(",", "")
        else:
            raise ValueError(f"Ambiguous comma number format '{raw}'")
    elif "." in text:
        parts = text.split(".")
        if len(parts) > 2:
            # EU thousands e.g. 1.234.567
            if all(len(p) == 3 for p in parts[1:]):
                norm = text.replace(".", "")
            else:
                raise ValueError(f"Ambiguous dot number format '{raw}'")
        else:
            norm = text
    else:
        norm = text
    val = float(norm)
    if not math.isfinite(val):
        raise ValueError("Non-finite parsed value")
    return val


def normalize_unit(raw_unit: str) -> Tuple[str, float]:
    key = re.sub(r"\s+", " ", (raw_unit or "").strip().lower())
    if key not in UNIT_ALIASES:
        raise ValueError(f"Unsupported unit '{raw_unit}'")
    return UNIT_ALIASES[key]


def _slug_field_name(name: str, seen: set[str]) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", (name or "").strip().lower()).strip("_")
    if not cleaned:
        cleaned = "quantity"
    if cleaned[0].isdigit():
        cleaned = "q_" + cleaned
    base = cleaned
    idx = 2
    while cleaned in seen:
        cleaned = f"{base}_{idx}"
        idx += 1
    seen.add(cleaned)
    return cleaned


def _extract_pdf_local(raw_bytes: bytes) -> Tuple[str, List[Dict[str, Any]]]:
    import pdfplumber

    texts: List[str] = []
    table_rows: List[Dict[str, Any]] = []
    with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                texts.append(f"[Page {page_num}]\n{page_text}")
            for tbl in (page.extract_tables() or []):
                if not tbl or len(tbl) < 2:
                    continue
                header = [str(c or "").strip().lower() for c in tbl[0]]
                for r_idx, row in enumerate(tbl[1:], start=2):
                    cells = [str(c or "").strip() for c in row]
                    if not any(cells):
                        continue
                    # Support field,value,unit tables or general 3+ column item tables
                    if "field" in header and "value" in header and "unit" in header:
                        fi, vi, ui = header.index("field"), header.index("value"), header.index("unit")
                        if max(fi, vi, ui) < len(cells):
                            table_rows.append({
                                "field": cells[fi],
                                "value": cells[vi],
                                "unit": cells[ui],
                                "page": page_num,
                                "snippet": f"PDF p.{page_num} table row {r_idx}: " + " | ".join(cells),
                            })
                    elif len(cells) >= 3 and re.search(r"\d", cells[1]):
                        table_rows.append({
                            "field": cells[0],
                            "value": cells[1],
                            "unit": cells[2],
                            "page": page_num,
                            "snippet": f"PDF p.{page_num} row {r_idx}: " + " | ".join(cells),
                        })
    return "\n\n".join(texts), table_rows


def _extract_deterministic_lines(text: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    # Match structured lines like:
    # "excavation_depth: 2.5 m" or "silt_volume = 1,250.5 m3" or "concrete_mass 12,500 kg"
    unit_pat = "|".join(sorted((re.escape(k) for k in UNIT_ALIASES), key=len, reverse=True))
    line_re = re.compile(
        rf"^\s*(?P<field>[A-Za-z][A-Za-z0-9 _\-/]{{1,48}}?)\s*[:=\t|]+\s*"
        rf"(?P<val>-?[\d.,]+)\s*(?P<unit>{unit_pat})\b.*$",
        re.I,
    )
    space_re = re.compile(
        rf"^\s*(?P<field>[a-zA-Z][a-zA-Z0-9_]{{1,40}})\s+(?P<val>-?[\d.,]+)\s+(?P<unit>{unit_pat})\s*$",
        re.I,
    )
    for idx, line in enumerate(text.splitlines(), start=1):
        clean = line.strip()
        if not clean or clean.startswith(("#", "[Page", "field,value,unit")):
            continue
        m = line_re.match(clean) or space_re.match(clean)
        if m:
            rows.append({
                "field": m.group("field").strip(),
                "value": m.group("val").strip(),
                "unit": m.group("unit").strip(),
                "snippet": f"Line {idx}: {clean}",
            })
    return rows


def _extract_tesseract_ocr(raw_bytes: bytes) -> str:
    if not shutil.which("tesseract"):
        return ""
    import pytesseract
    from PIL import Image

    with Image.open(io.BytesIO(raw_bytes)) as img:
        return (pytesseract.image_to_string(img) or "").strip()


def _default_gemini_extract(raw_bytes: bytes, mime_type: str, filename: str) -> Dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        from backend.app.config import settings
        api_key = (settings.GEMINI_API_KEY or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = (
        "Extract every physical, dimensional, mass, volume, energy, currency, or emissions quantity row "
        f"from this uploaded document ('{filename}'). Return strict JSON with schema:\n"
        '{"document_type":"invoice|delivery_note|engineering_log|other","is_copy":false,"warnings":[],'
        '"lines":[{"field_name":"snake_case_name","raw_value":"exact number string","unit":"unit string",'
        '"verbatim_snippet":"exact source quote containing the number","page":1,"confidence":0.95}]}\n'
        "Rules: Never estimate or invent missing numbers. Convert nothing silently; copy verbatim_snippet."
    )
    model_name = os.environ.get("GEMINI_OCR_MODEL", "gemini-2.5-flash")
    resp = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=raw_bytes, mime_type=mime_type),
            prompt,
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.0,
        ),
    )
    return json.loads(resp.text)


def _ground_ai_rows(
    ai_payload: Dict[str, Any],
    source_hash: str,
    filename: str,
    local_text: str,
    method: str,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings = list(ai_payload.get("warnings") or [])
    is_copy = bool(ai_payload.get("is_copy")) or bool(COPY_PATTERNS.search(local_text))
    if is_copy:
        warnings.append("COPY_STAMP_DETECTED: Document contains duplicate/copy watermark; verify original record before approval.")

    normalized_text = re.sub(r"\s+", " ", local_text).lower()
    digits_text = re.sub(r"[^0-9]", "", local_text)
    seen: set[str] = set()
    records: List[Dict[str, Any]] = []

    for idx, line in enumerate(ai_payload.get("lines") or [], start=1):
        field = _slug_field_name(str(line.get("field_name") or line.get("field") or f"item_{idx}"), seen)
        raw_val = line.get("raw_value", line.get("value"))
        raw_unit = str(line.get("unit") or "").strip()
        snippet = str(line.get("verbatim_snippet") or line.get("snippet") or "").strip()
        conf = float(line.get("confidence", 0.85))
        conf = max(0.0, min(1.0, conf))

        val = parse_localized_number(raw_val)
        unit, scale = normalize_unit(raw_unit)
        scaled_val = round(val * scale, 9)
        if scale != 1.0:
            snippet = f"{snippet} [normalized {val} {raw_unit} -> {scaled_val} {unit}]".strip()

        # Grounding verification against extracted local text when available
        grounded = True
        if local_text:
            raw_digits = re.sub(r"[^0-9]", "", str(raw_val))
            snip_clean = re.sub(r"\s+", " ", snippet.split("[normalized")[0]).strip().lower()
            has_snip = bool(snip_clean and snip_clean in normalized_text)
            has_digits = bool(raw_digits and raw_digits in digits_text)
            if not has_snip and not has_digits:
                grounded = False
                conf = min(conf, 0.45)
                warnings.append(f"UNGROUNDED_ROW '{field}': value '{raw_val}' could not be matched verbatim in local text layer.")

        rec = ExtractedDocumentQuantity(
            extraction_id=f"{source_hash}:{idx}",
            document_id=source_hash,
            document_name=filename,
            sha256_checksum=source_hash,
            raw_text_snippet=snippet or f"{method} row {idx}: {field}={raw_val} {raw_unit}",
            field_name=field,
            extracted_value=scaled_val,
            unit=unit,
            confidence_score=conf,
            extraction_method=method,
            requires_human_review=True,
        )
        valid_gates = rec.validate_and_gate(min_confidence=0.80, supported_units=SUPPORTED_AEGIS_UNITS)
        if not valid_gates or not grounded or is_copy:
            rec.requires_human_review = True
        records.append(rec.model_dump())

    return records, warnings


def extract_multimodal_document(
    filename: str,
    raw_bytes: bytes,
    *,
    mode: str = "auto",
    ai_extractor: Optional[Callable[[bytes, str, str], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Extract source-linked quantities from CSV, selectable/scanned PDF, or PNG/JPG/WebP."""
    if not raw_bytes or len(raw_bytes) > 5_000_000:
        raise ValueError("Upload a non-empty file at most 5 MB")

    lower = filename.lower()
    source_hash = hashlib.sha256(raw_bytes).hexdigest()

    if lower.endswith(".csv"):
        from backend.app.document_quantities import extract_quantities
        return extract_quantities(filename, raw_bytes.decode("utf-8"))

    ext_to_mime = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    ext = Path(lower).suffix
    if ext not in ext_to_mime:
        raise ValueError("Unsupported file format. Supply UTF-8 CSV, PDF, PNG, JPG, or WebP.")
    mime = ext_to_mime[ext]

    # Magic byte header verification
    if ext == ".pdf" and not raw_bytes.lstrip().startswith(b"%PDF-"):
        raise ValueError("Invalid PDF header bytes")
    if ext == ".png" and not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Invalid PNG header bytes")
    if ext in (".jpg", ".jpeg") and not raw_bytes.startswith(b"\xff\xd8"):
        raise ValueError("Invalid JPEG header bytes")

    local_text = ""
    table_rows: List[Dict[str, Any]] = []
    if ext == ".pdf":
        local_text, table_rows = _extract_pdf_local(raw_bytes)
    else:
        local_text = _extract_tesseract_ocr(raw_bytes)

    is_copy = bool(COPY_PATTERNS.search(local_text))
    ai_fn = ai_extractor or _default_gemini_extract

    # Try local deterministic table/line parsing first unless mode='ai' or empty scanned text
    if mode in ("auto", "deterministic") and ext == ".pdf":
        det_rows = table_rows or _extract_deterministic_lines(local_text)
        if det_rows:
            seen: set[str] = set()
            records: List[Dict[str, Any]] = []
            warnings = ["COPY_STAMP_DETECTED: Document contains copy watermark."] if is_copy else []
            for idx, r in enumerate(det_rows, start=1):
                field = _slug_field_name(r["field"], seen)
                val = parse_localized_number(r["value"])
                unit, scale = normalize_unit(r["unit"])
                scaled_val = round(val * scale, 9)
                snippet = r["snippet"] + (f" [normalized {val} {r['unit']} -> {scaled_val} {unit}]" if scale != 1.0 else "")
                rec = ExtractedDocumentQuantity(
                    extraction_id=f"{source_hash}:{idx}",
                    document_id=source_hash,
                    document_name=filename,
                    sha256_checksum=source_hash,
                    raw_text_snippet=snippet,
                    field_name=field,
                    extracted_value=scaled_val,
                    unit=unit,
                    confidence_score=0.98 if table_rows else 0.92,
                    extraction_method="pdfplumber_table_v1" if table_rows else "pdfplumber_text_v1",
                    requires_human_review=True,
                )
                if not rec.validate_and_gate(supported_units=SUPPORTED_AEGIS_UNITS):
                    raise ValueError(f"PDF quantity '{field}' failed positive finite/unit validation")
                rec.requires_human_review = True
                records.append(rec.model_dump())

            return {
                "document_id": source_hash,
                "filename": filename,
                "source_sha256": source_hash,
                "source_text": local_text[:100_000],
                "extraction_method": records[0]["extraction_method"],
                "warnings": warnings,
                "is_copy": is_copy,
                "records": records,
                "status": "PENDING_REVIEW",
            }

    if mode in ("auto", "deterministic") and ext != ".pdf" and local_text:
        det_rows = _extract_deterministic_lines(local_text)
        if det_rows and mode == "deterministic":
            seen = set()
            records = []
            for idx, r in enumerate(det_rows, start=1):
                field = _slug_field_name(r["field"], seen)
                val = parse_localized_number(r["value"])
                unit, scale = normalize_unit(r["unit"])
                rec = ExtractedDocumentQuantity(
                    extraction_id=f"{source_hash}:{idx}",
                    document_id=source_hash,
                    document_name=filename,
                    sha256_checksum=source_hash,
                    raw_text_snippet=r["snippet"],
                    field_name=field,
                    extracted_value=round(val * scale, 9),
                    unit=unit,
                    confidence_score=0.88,
                    extraction_method="tesseract_ocr_v1",
                    requires_human_review=True,
                )
                rec.validate_and_gate(supported_units=SUPPORTED_AEGIS_UNITS)
                rec.requires_human_review = True
                records.append(rec.model_dump())
            return {
                "document_id": source_hash,
                "filename": filename,
                "source_sha256": source_hash,
                "source_text": local_text[:100_000],
                "extraction_method": "tesseract_ocr_v1",
                "warnings": ["OCR extraction awaiting human verification."],
                "is_copy": is_copy,
                "records": records,
                "status": "PENDING_REVIEW",
            }

    # Multimodal Gemini Vision / PDF path (or AI mode)
    if mode != "deterministic":
        try:
            ai_out = ai_fn(raw_bytes, mime, filename)
            records, warnings = _ground_ai_rows(ai_out, source_hash, filename, local_text, "gemini_multimodal_v1")
            if records:
                source_preview = local_text or "\n".join(r["raw_text_snippet"] for r in records)
                return {
                    "document_id": source_hash,
                    "filename": filename,
                    "source_sha256": source_hash,
                    "source_text": source_preview[:100_000],
                    "extraction_method": "gemini_multimodal_v1",
                    "warnings": warnings,
                    "is_copy": bool(ai_out.get("is_copy")) or is_copy,
                    "records": records,
                    "status": "PENDING_REVIEW",
                }
        except Exception as exc:
            if not local_text:
                raise ValueError(
                    f"AI multimodal/OCR extraction unavailable ({exc}). Supply GEMINI_API_KEY in .env for scanned PDFs/images, "
                    "or upload a selectable-text PDF or UTF-8 CSV."
                ) from exc

    raise ValueError("No valid field/value/unit quantity rows could be extracted from the uploaded file.")
