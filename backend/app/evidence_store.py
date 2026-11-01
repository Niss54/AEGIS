"""Durable assessment records and explicitly enrolled reviewer identities."""
import base64
import hashlib
import hmac
import json
import os
import sqlite3
import time
from functools import wraps
from contextlib import contextmanager
from pathlib import Path
from fastapi import Header, HTTPException
from cryptography.hazmat.primitives import serialization
from backend.app.verification_contract import canonical_v1


def runtime_path(name):
    root = Path(os.environ.get('AEGIS_AUDIT_STORAGE', Path(__file__).resolve().parents[2] / 'runtime' / 'audit'))
    root.mkdir(parents=True, exist_ok=True)
    return root / name


def serialized_evidence_mutation(function):
    """Cross-process admission lock for dependent evidence/claim mutations."""
    @wraps(function)
    def guarded(*args, **kwargs):
        db=sqlite3.connect(str(runtime_path('mutation-lock.sqlite3')),timeout=30)
        try:
            db.execute('BEGIN IMMEDIATE')
            return function(*args, **kwargs)
        finally:
            db.rollback()
            db.close()
    return guarded


class EvidenceStore:
    def __init__(self, path=None):
        self.path = path or runtime_path('evidence.sqlite3')
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS evidence (id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS admission (id TEXT PRIMARY KEY, pool TEXT NOT NULL, asset_id TEXT NOT NULL DEFAULT \'\', fingerprint TEXT NOT NULL DEFAULT \'\', created_at REAL NOT NULL DEFAULT 0)')
            db.execute('CREATE TABLE IF NOT EXISTS archived_evidence (id TEXT PRIMARY KEY, kind TEXT NOT NULL, pool TEXT NOT NULL, asset_id TEXT NOT NULL, body TEXT NOT NULL, archived_at REAL NOT NULL)')
            cols = {r[1] for r in db.execute('PRAGMA table_info(admission)').fetchall()}
            for col, ddl in (('asset_id', "TEXT NOT NULL DEFAULT ''"), ('fingerprint', "TEXT NOT NULL DEFAULT ''"), ('created_at', 'REAL NOT NULL DEFAULT 0')):
                if col not in cols:
                    db.execute(f'ALTER TABLE admission ADD COLUMN {col} {ddl}')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def find_guest_by_fingerprint(self, kind, fingerprint):
        if not fingerprint:
            return None
        with self.connect() as db:
            row = db.execute(
                "SELECT e.body FROM evidence e JOIN admission a ON e.id=a.id WHERE e.kind=? AND a.pool='guest' AND a.fingerprint=? ORDER BY e.rowid DESC LIMIT 1",
                (kind, fingerprint),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key, kind, value, expected_digest=None, admission='trusted', asset_id='', fingerprint=''):
        if admission not in ('trusted','guest'):
            raise ValueError('Unknown admission pool')
        if admission == 'guest' and kind != 'assessment':
            raise ValueError('Guest admission is restricted to assessments')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            old = db.execute('SELECT body FROM evidence WHERE id=?', (key,)).fetchone()
            if old:
                if not expected_digest or hashlib.sha256(old[0].encode()).hexdigest() != expected_digest:
                    raise ValueError('STALE_OR_DUPLICATE_RECORD: reload the latest assessment')
                # Keep exact prior versions for independent review.
                db.execute('INSERT OR IGNORE INTO evidence VALUES (?,?,?)', (key+':'+expected_digest, 'history', old[0]))
                db.execute('UPDATE evidence SET body=? WHERE id=?', (canonical_v1(value).decode(), key))
            else:
                if expected_digest:
                    raise ValueError('UNKNOWN_RECORD')
                count=db.execute("SELECT COUNT(*) FROM evidence e LEFT JOIN admission a ON e.id=a.id WHERE e.kind=? AND COALESCE(a.pool,'trusted')=?",(kind,admission)).fetchone()[0]
                if count >= (100 if admission=='guest' else 1000):
                    raise ValueError('Evidence storage capacity reached; archive records before adding more')
                if admission == 'guest' and asset_id:
                    asset_quota = max(1, int(os.environ.get('AEGIS_GUEST_ASSET_QUOTA', '20')))
                    asset_count = db.execute(
                        "SELECT COUNT(*) FROM evidence e JOIN admission a ON e.id=a.id WHERE e.kind=? AND a.pool='guest' AND a.asset_id=?",
                        (kind, asset_id),
                    ).fetchone()[0]
                    if asset_count >= asset_quota:
                        raise ValueError(f"Guest per-asset quota ({asset_quota}) reached for '{asset_id}'; authenticate or archive older guest drafts.")
                db.execute('INSERT INTO evidence VALUES (?,?,?)', (key, kind, canonical_v1(value).decode()))
                db.execute('INSERT INTO admission (id, pool, asset_id, fingerprint, created_at) VALUES (?,?,?,?,?)',
                           (key, admission, asset_id, fingerprint, time.time()))

    def archive_records(self, kind='assessment', admission='guest', keep_latest=50):
        if admission not in ('guest', 'trusted') or kind not in ('assessment', 'document') or keep_latest < 0:
            raise ValueError('Invalid archival parameters')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            rows = db.execute(
                "SELECT e.id, e.kind, COALESCE(a.pool,'trusted') AS pool, COALESCE(a.asset_id,'') AS asset_id, e.body "
                "FROM evidence e LEFT JOIN admission a ON e.id=a.id "
                "WHERE e.kind=? AND COALESCE(a.pool,'trusted')=? ORDER BY e.rowid DESC",
                (kind, admission),
            ).fetchall()
            to_archive = rows[keep_latest:]
            now = time.time()
            archived_count = 0
            protected_count = 0
            for row_id, r_kind, r_pool, r_asset, r_body in to_archive:
                value = json.loads(r_body)
                # Approved sources must remain reachable for rejection, amendment,
                # disclosure validation and dependent-claim revocation.
                approved = (value.get('status') == 'APPROVED' if r_kind == 'document'
                            else (value.get('reviewer_approval') or {}).get('decision') == 'APPROVED')
                if approved:
                    protected_count += 1
                    continue
                db.execute(
                    'INSERT OR REPLACE INTO archived_evidence (id, kind, pool, asset_id, body, archived_at) VALUES (?,?,?,?,?,?)',
                    (row_id, r_kind, r_pool, r_asset, r_body, now),
                )
                db.execute('DELETE FROM evidence WHERE id=?', (row_id,))
                db.execute('DELETE FROM admission WHERE id=?', (row_id,))
                archived_count += 1
            return {'archived_count': archived_count, 'remaining_count': len(rows) - archived_count,
                    'protected_count': protected_count}

    def get(self, key):
        with self.connect() as db:
            row = db.execute('SELECT body FROM evidence WHERE id=?', (key,)).fetchone()
        if not row:
            raise ValueError('UNKNOWN_RECORD')
        return json.loads(row[0])

    def list(self, kind, limit=100, offset=0):
        if not 1<=limit<=100 or offset<0:
            raise ValueError('Invalid pagination')
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT body FROM evidence WHERE kind=? ORDER BY rowid DESC LIMIT ? OFFSET ?', (kind,limit,offset))]

    def history(self, key, limit=100, offset=0):
        with self.connect() as db:
            rows=db.execute("SELECT body FROM evidence WHERE kind='history' AND substr(id,1,?)=? ORDER BY rowid DESC LIMIT ? OFFSET ?",
                            (len(key)+1,key+':',limit,offset)).fetchall()
        return [json.loads(row[0]) for row in rows]

    @staticmethod
    def revision(value):
        return hashlib.sha256(canonical_v1(value)).hexdigest()


def reviewer_config():
    name = os.environ.get('AEGIS_REVIEWERS_FILE')
    if not name:
        return {}
    # Configuration errors fail closed. Never fall back to demo accounts.
    return json.loads(Path(name).read_text(encoding='utf-8'))


def trusted_keys():
    return {key:{k:v for k,v in record.items() if k not in ('token_sha256','private_key_path')}
            for key,record in reviewer_config().items()}


def require_reviewer(authorization: str = Header(default='')):
    from backend.app.evidence_bundle import AUTHORIZED_REVIEWER_ROLES
    if not authorization.startswith('Bearer ') or len(authorization) > 1000:
        raise HTTPException(401, 'Reviewer bearer token required')
    fingerprint = hashlib.sha256(authorization[7:].encode()).hexdigest()
    for key, record in reviewer_config().items():
        if (not record.get('revoked') and record.get('role') in AUTHORIZED_REVIEWER_ROLES
                and record.get('not_before',0) <= time.time() <= record.get('not_after',float('inf'))
                and hmac.compare_digest(fingerprint, record.get('token_sha256',''))):
            return {'key_id':key, **record}
    raise HTTPException(403, 'Unknown or revoked reviewer credential')


def signing_key(reviewer):
    raw = Path(reviewer['private_key_path']).read_bytes()
    key = serialization.load_pem_private_key(raw, password=None)
    public = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    if public != reviewer['public_key']:
        raise ValueError('SIGNING_KEY_CONFIGURATION_MISMATCH')
    return key
