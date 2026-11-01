"""Deterministic CSV extraction with retained source bytes and explicit review."""
import csv
import hashlib
import io
from backend.app.traceable_accounting import ExtractedDocumentQuantity

def extract_quantities(filename, content):
    raw = content.encode('utf-8')
    if not filename.lower().endswith('.csv') or not 0 < len(raw) <= 1_000_000:
        raise ValueError('Upload a UTF-8 CSV of at most 1 MB with field,value,unit columns. PDF/OCR is not supported.')
    source_hash = hashlib.sha256(raw).hexdigest()
    reader = csv.DictReader(io.StringIO(content))
    if reader.fieldnames != ['field','value','unit']:
        raise ValueError('CSV header must be exactly field,value,unit')
    records = []
    for index,row in enumerate(reader,2):
        if index>1001 or None in row or any(v is None for v in row.values()):
            raise ValueError('Invalid row or too many quantity rows')
        try:
            value = float(row['value'])
        except ValueError as exc:
            raise ValueError(f'Row {index}: ambiguous numeric value; correct the source CSV') from exc
        record = ExtractedDocumentQuantity(extraction_id=f'{source_hash}:{index}',document_id=source_hash,
            document_name=filename,sha256_checksum=source_hash,raw_text_snippet=f'CSV row {index}: '+str(row),
            field_name=row['field'].strip(),extracted_value=value,unit=row['unit'].strip(),confidence_score=1,
            extraction_method='rule_based_csv_v1',requires_human_review=True)
        # Parse confidence is not source authenticity. Every uploaded row awaits review.
        if not record.field_name.isidentifier() or not record.validate_and_gate(supported_units={'m','m2','m3','L','litres','t','tonnes','USD','tCO2e','gCO2','kWh'}):
            raise ValueError(f'Row {index}: invalid field, value or unit; correct the source CSV')
        records.append(record.model_dump())
    if not records or len({r['field_name'] for r in records}) != len(records):
        raise ValueError('Supply unique named quantity rows')
    return {'document_id':source_hash,'filename':filename,'source_sha256':source_hash,'source_text':content,
            'extraction_method':'rule_based_csv_v1','records':records,'status':'PENDING_REVIEW'}


def extract_document_bytes(filename, raw_bytes, mode='auto', ai_extractor=None):
    """Unified dispatcher for deterministic CSV, selectable/scanned PDF, and image OCR."""
    from backend.app.document_ocr import extract_multimodal_document
    return extract_multimodal_document(filename, raw_bytes, mode=mode, ai_extractor=ai_extractor)
