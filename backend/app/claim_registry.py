"""Transactional local claim registry. Registration is not issuance or settlement."""
import hashlib
import json
import math
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path


class DuplicateClaimRegistry:
    def __init__(self, persistence_path=None):
        self._persistence_path = Path(persistence_path) if persistence_path else None
        if self._persistence_path:
            self._persistence_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self._persistence_path or ':memory:'), timeout=15, check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.executescript('''
            PRAGMA busy_timeout=15000;
            CREATE TABLE IF NOT EXISTS claims (id TEXT PRIMARY KEY, asset TEXT NOT NULL,
              kind TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, status TEXT NOT NULL, body TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS claim_scope ON claims(asset,kind,status);
            CREATE TABLE IF NOT EXISTS policies (asset TEXT NOT NULL, kind TEXT NOT NULL,
              units TEXT NOT NULL, cap REAL, PRIMARY KEY(asset,kind));
            CREATE TABLE IF NOT EXISTS fingerprints (hash TEXT PRIMARY KEY);
        ''')
        if self._persistence_path:
            self._db.close()
            self._db = None

    @contextmanager
    def _connection(self):
        db = self._db or sqlite3.connect(str(self._persistence_path),timeout=15,isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            if self._persistence_path:
                db.close()

    @contextmanager
    def _transaction(self):
        with self._lock, self._connection() as db:
            db.execute('BEGIN IMMEDIATE')
            try:
                yield db
                db.execute('COMMIT')
            except BaseException:
                db.execute('ROLLBACK')
                raise

    @staticmethod
    def derive_claim_id(asset_id, period_start, period_end, claim_type, units):
        # This identity format intentionally preserves existing v1 record identities.
        return hashlib.sha256(':'.join(x.strip() for x in (asset_id, str(period_start), str(period_end), claim_type, units)).encode()).hexdigest()

    def register_claim(self, claim_hash):
        """Legacy fingerprint deduplication only; never an environmental claim."""
        with self._transaction() as db:
            if db.execute('SELECT 1 FROM fingerprints WHERE hash=?', (claim_hash,)).fetchone():
                return False, 'DUPLICATE_CLAIM_REJECTED'
            db.execute('INSERT INTO fingerprints VALUES (?)', (claim_hash,))
        return True, 'FINGERPRINT_RECORDED_NOT_A_CLAIM'

    def register_semantic_claim(self, asset_id, period_start, period_end, claim_type, quantity, units, caller_reference=None, max_allowance=None):
        from backend.app.traceable_accounting import ClaimRecord
        asset_id, claim_type, units = asset_id.strip(), claim_type.strip(), units.strip()
        try:
            start, end = date.fromisoformat(str(period_start)), date.fromisoformat(str(period_end))
            if start > end or not asset_id or not claim_type or not units:
                raise ValueError()
            if not math.isfinite(quantity) or quantity <= 0:
                return False, 'INVALID_QUANTITY', ''
            if max_allowance is not None and (not math.isfinite(max_allowance) or max_allowance <= 0):
                return False, 'INVALID_ALLOWANCE', ''
        except (TypeError, ValueError):
            return False, 'INVALID_PERIOD_OR_SCOPE', ''
        start, end = start.isoformat(), end.isoformat()
        claim_id = self.derive_claim_id(asset_id, start, end, claim_type, units)
        with self._transaction() as db:
            if db.execute('SELECT 1 FROM claims WHERE id=?', (claim_id,)).fetchone():
                return False, 'DUPLICATE_CLAIM_REJECTED: identity already recorded; use explicit correction', claim_id
            if db.execute('SELECT 1 FROM claims WHERE asset=? AND kind=? AND status=? AND start<=? AND end>=?',
                          (asset_id, claim_type, 'ACTIVE', end, start)).fetchone():
                return False, 'OVERLAPPING_CLAIM_REJECTED', claim_id
            policy = db.execute('SELECT * FROM policies WHERE asset=? AND kind=?', (asset_id, claim_type)).fetchone()
            cap = max_allowance
            if policy:
                cap = policy['cap']
                if units != policy['units']:
                    return False, 'UNIT_MISMATCH: explicit conversion is required', claim_id
                if max_allowance is not None and cap != max_allowance:
                    return False, 'ALLOWANCE_POLICY_IMMUTABLE', claim_id
            active = [json.loads(r['body']) for r in db.execute('SELECT body FROM claims WHERE asset=? AND kind=? AND status=?', (asset_id, claim_type, 'ACTIVE'))]
            if cap is not None and sum(r['quantity'] for r in active) + quantity > cap:
                return False, 'OVER_ALLOCATION_REJECTED', claim_id
            if not policy:
                db.execute('INSERT INTO policies VALUES (?,?,?,?)', (asset_id, claim_type, units, cap))
            record = ClaimRecord(claim_id=claim_id, asset_id=asset_id, period_start=start, period_end=end,
                claim_type=claim_type, quantity=quantity, units=units, registered_at=datetime.now(timezone.utc).isoformat(),
                caller_reference=caller_reference, max_allowance=cap)
            db.execute('INSERT INTO claims VALUES (?,?,?,?,?,?,?)', (claim_id, asset_id, claim_type, start, end, 'ACTIVE', record.model_dump_json()))
        return True, 'CLAIM_REGISTERED_NOT_SETTLED', claim_id

    def revoke_claim(self, claim_id, reason, authorized_by):
        if not reason.strip() or not authorized_by.strip():
            return False, 'REVIEW_REQUIRED'
        with self._transaction() as db:
            row = db.execute('SELECT body FROM claims WHERE id=?', (claim_id,)).fetchone()
            if not row:
                return False, 'CLAIM_NOT_FOUND'
            rec = json.loads(row['body'])
            if rec['status'] != 'ACTIVE':
                return False, 'CLAIM_ALREADY_REVOKED'
            rec.update(status='REVOKED', revocation_reason=reason, revoked_by=authorized_by)
            rec['revision_history'].append({'action':'REVOKED','by':authorized_by,'reason':reason,'timestamp':datetime.now(timezone.utc).isoformat()})
            db.execute('UPDATE claims SET status=?,body=? WHERE id=?', ('REVOKED', json.dumps(rec, allow_nan=False), claim_id))
        return True, 'CLAIM_REVOKED'

    def correct_claim(self, original_claim_id, new_quantity, authorized_by, reason):
        if not math.isfinite(new_quantity) or new_quantity <= 0:
            return False, 'INVALID_QUANTITY', ''
        if not reason.strip() or not authorized_by.strip():
            return False, 'REVIEW_REQUIRED', ''
        with self._transaction() as db:
            row = db.execute('SELECT body FROM claims WHERE id=?', (original_claim_id,)).fetchone()
            if not row:
                return False, 'CLAIM_NOT_FOUND', ''
            rec = json.loads(row['body'])
            if rec['status'] != 'ACTIVE':
                return False, 'CANNOT_CORRECT_REVOKED_CLAIM', ''
            others = [json.loads(r['body']) for r in db.execute('SELECT body FROM claims WHERE asset=? AND kind=? AND status=? AND id!=?', (rec['asset_id'], rec['claim_type'], 'ACTIVE', original_claim_id))]
            if rec['max_allowance'] is not None and sum(r['quantity'] for r in others) + new_quantity > rec['max_allowance']:
                return False, 'OVER_ALLOCATION_REJECTED', ''
            rec['revision_history'].append({'prior_quantity':rec['quantity'],'authorized_by':authorized_by,'reason':reason,'timestamp':datetime.now(timezone.utc).isoformat()})
            rec['quantity'] = new_quantity
            db.execute('UPDATE claims SET body=? WHERE id=?', (json.dumps(rec, allow_nan=False), original_claim_id))
        return True, 'CLAIM_CORRECTED_SUCCESSFULLY', original_claim_id

    def is_claimed(self, claim_hash):
        with self._lock, self._connection() as db:
            row = db.execute('SELECT status FROM claims WHERE id=?', (claim_hash,)).fetchone()
            return row['status'] == 'ACTIVE' if row else bool(db.execute('SELECT 1 FROM fingerprints WHERE hash=?', (claim_hash,)).fetchone())

    def get_records_for_asset(self, asset_id):
        from backend.app.traceable_accounting import ClaimRecord
        with self._lock, self._connection() as db:
            return [ClaimRecord.model_validate_json(r['body']) for r in db.execute('SELECT body FROM claims WHERE asset=? ORDER BY start,id', (asset_id.strip(),))]

    def get_all_records(self, asset_id=None):
        if asset_id is not None:
            return self.get_records_for_asset(asset_id)
        from backend.app.traceable_accounting import ClaimRecord
        with self._lock, self._connection() as db:
            return [ClaimRecord.model_validate_json(r['body']) for r in db.execute('SELECT body FROM claims ORDER BY asset,start,id')]

    def get_allowance_summary(self, asset_id=None, configured_policies=None):
        configured = configured_policies or {}
        with self._lock, self._connection() as db:
            if asset_id is not None:
                asset_clean = asset_id.strip()
                rows = db.execute('SELECT asset, kind, units, cap FROM policies WHERE asset=?', (asset_clean,)).fetchall()
                claims = self.get_records_for_asset(asset_clean)
            else:
                rows = db.execute('SELECT asset, kind, units, cap FROM policies').fetchall()
                claims = self.get_all_records()
        summary = {}
        for r in rows:
            summary[(r['asset'], r['kind'])] = {
                'asset_id': r['asset'], 'claim_type': r['kind'], 'units': r['units'],
                'max_allowance': r['cap'], 'active_quantity': 0.0, 'active_claims': 0, 'revoked_claims': 0,
                'remaining_allowance': r['cap'],
            }
        for asset, kinds in configured.items():
            if asset_id is not None and asset != asset_id.strip():
                continue
            for kind, pol in kinds.items():
                key = (asset, kind)
                if key not in summary:
                    summary[key] = {
                        'asset_id': asset, 'claim_type': kind, 'units': pol.get('units'),
                        'max_allowance': pol.get('max_allowance'), 'active_quantity': 0.0,
                        'active_claims': 0, 'revoked_claims': 0, 'remaining_allowance': pol.get('max_allowance'),
                    }
        for c in claims:
            key = (c.asset_id, c.claim_type)
            entry = summary.setdefault(key, {
                'asset_id': c.asset_id, 'claim_type': c.claim_type, 'units': c.units,
                'max_allowance': c.max_allowance, 'active_quantity': 0.0,
                'active_claims': 0, 'revoked_claims': 0, 'remaining_allowance': c.max_allowance,
            })
            if c.status == 'ACTIVE':
                entry['active_quantity'] += c.quantity
                entry['active_claims'] += 1
            elif c.status == 'REVOKED':
                entry['revoked_claims'] += 1
        for entry in summary.values():
            cap = entry['max_allowance']
            entry['remaining_allowance'] = max(0.0, cap - entry['active_quantity']) if cap is not None else None
        return list(summary.values())
