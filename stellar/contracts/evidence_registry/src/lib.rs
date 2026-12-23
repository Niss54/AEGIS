#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, Address, Bytes, BytesN, Env,
};

const INSTANCE_LIFETIME_THRESHOLD: u32 = 120_960;
const INSTANCE_BUMP_AMOUNT: u32 = 518_400;
const PERSISTENT_LIFETIME_THRESHOLD: u32 = 518_400;
const PERSISTENT_BUMP_AMOUNT: u32 = 3_110_400;

/// Data origin classifications enforced across the AEGIS settlement gate:
/// 0 = Observed (real sensor / telemetry)
/// 1 = Modeled (physical / ML estimate)
/// 2 = Synthetic (simulated / demo — NEVER eligible for real relief settlement)
pub const ORIGIN_OBSERVED: u32 = 0;
pub const ORIGIN_MODELED: u32 = 1;
pub const ORIGIN_SYNTHETIC: u32 = 2;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum Error {
    AlreadyInitialized = 1,
    NotInitialized = 2,
    UnauthorizedIssuer = 3,
    InvalidSchemaVersion = 4,
    InvalidDataOrigin = 5,
    DigestAlreadyAnchored = 6,
    EvidenceNotFound = 7,
    CounterOverflow = 8,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EvidenceRecord {
    pub digest: BytesN<32>,
    pub report_ref: BytesN<32>,
    pub claim_key: BytesN<32>,
    pub schema_version: u32,
    pub data_origin: u32,
    pub issuer: Address,
    pub ledger_ts: u64,
}

#[contracttype]
#[derive(Clone)]
pub enum DataKey {
    Admin,
    TotalAnchored,
    AuthorizedIssuer(Address),
    Evidence(BytesN<32>),
}

#[contractevent(topics = ["evidence", "anchored"])]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EvidenceAnchoredEvent {
    #[topic]
    pub digest: BytesN<32>,
    pub claim_key: BytesN<32>,
    pub report_ref: BytesN<32>,
    pub schema_version: u32,
    pub data_origin: u32,
    pub issuer: Address,
    pub ledger_ts: u64,
}

#[contractevent(topics = ["issuer", "updated"])]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct IssuerUpdatedEvent {
    #[topic]
    pub issuer: Address,
    pub authorized: bool,
}

#[contract]
pub struct EvidenceRegistry;

#[contractimpl]
impl EvidenceRegistry {
    /// Initializes the registry with a single admin address.
    /// Least-privilege: issuers must be explicitly authorized via `set_issuer`.
    pub fn initialize(env: Env, admin: Address) -> Result<(), Error> {
        let inst = env.storage().instance();
        if inst.has(&DataKey::Admin) {
            return Err(Error::AlreadyInitialized);
        }
        inst.set(&DataKey::Admin, &admin);
        inst.set(&DataKey::TotalAnchored, &0u64);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);
        Ok(())
    }

    /// Authorizes or revokes an evidence issuer address. Admin signature required.
    pub fn set_issuer(env: Env, issuer: Address, authorized: bool) -> Result<(), Error> {
        let inst = env.storage().instance();
        let admin: Address = inst.get(&DataKey::Admin).ok_or(Error::NotInitialized)?;
        admin.require_auth();

        let key = DataKey::AuthorizedIssuer(issuer.clone());
        env.storage().persistent().set(&key, &authorized);
        env.storage()
            .persistent()
            .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);

        IssuerUpdatedEvent { issuer, authorized }.publish(&env);
        Ok(())
    }

    /// Returns whether an address is currently authorized to anchor evidence.
    pub fn is_issuer(env: Env, issuer: Address) -> bool {
        let key = DataKey::AuthorizedIssuer(issuer);
        let authorized: bool = env.storage().persistent().get(&key).unwrap_or(false);
        if authorized {
            env.storage()
                .persistent()
                .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        }
        authorized
    }

    /// Returns the admin address if initialized.
    pub fn get_admin(env: Env) -> Result<Address, Error> {
        env.storage()
            .instance()
            .get(&DataKey::Admin)
            .ok_or(Error::NotInitialized)
    }

    /// Anchors a canonical v2 SHA-256 evidence digest with claim_key and origin flag.
    /// Rejects unauthorized issuers, schema_version == 0, data_origin > 2, and duplicate digests.
    pub fn anchor_evidence(
        env: Env,
        issuer: Address,
        digest: BytesN<32>,
        report_ref: BytesN<32>,
        claim_key: BytesN<32>,
        schema_version: u32,
        data_origin: u32,
    ) -> Result<(), Error> {
        issuer.require_auth();

        let inst = env.storage().instance();
        if !inst.has(&DataKey::Admin) {
            return Err(Error::NotInitialized);
        }

        let issuer_key = DataKey::AuthorizedIssuer(issuer.clone());
        let authorized: bool = env.storage().persistent().get(&issuer_key).unwrap_or(false);
        if !authorized {
            return Err(Error::UnauthorizedIssuer);
        }
        if schema_version == 0 {
            return Err(Error::InvalidSchemaVersion);
        }
        if data_origin > ORIGIN_SYNTHETIC {
            return Err(Error::InvalidDataOrigin);
        }

        let evidence_key = DataKey::Evidence(digest.clone());
        if env.storage().persistent().has(&evidence_key) {
            return Err(Error::DigestAlreadyAnchored);
        }

        let ledger_ts = env.ledger().timestamp();
        let record = EvidenceRecord {
            digest: digest.clone(),
            report_ref: report_ref.clone(),
            claim_key: claim_key.clone(),
            schema_version,
            data_origin,
            issuer: issuer.clone(),
            ledger_ts,
        };

        env.storage().persistent().set(&evidence_key, &record);
        env.storage().persistent().extend_ttl(
            &evidence_key,
            PERSISTENT_LIFETIME_THRESHOLD,
            PERSISTENT_BUMP_AMOUNT,
        );
        env.storage().persistent().extend_ttl(
            &issuer_key,
            PERSISTENT_LIFETIME_THRESHOLD,
            PERSISTENT_BUMP_AMOUNT,
        );

        let total: u64 = inst.get(&DataKey::TotalAnchored).unwrap_or(0u64);
        let next_total = total.checked_add(1).ok_or(Error::CounterOverflow)?;
        inst.set(&DataKey::TotalAnchored, &next_total);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);

        EvidenceAnchoredEvent {
            digest,
            claim_key,
            report_ref,
            schema_version,
            data_origin,
            issuer,
            ledger_ts,
        }
        .publish(&env);

        Ok(())
    }

    /// Returns true if the given evidence digest has been anchored.
    pub fn is_anchored(env: Env, digest: BytesN<32>) -> bool {
        let key = DataKey::Evidence(digest);
        let exists = env.storage().persistent().has(&key);
        if exists {
            env.storage()
                .persistent()
                .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        }
        exists
    }

    /// Retrieves an anchored evidence record or returns `Error::EvidenceNotFound`.
    pub fn get_record(env: Env, digest: BytesN<32>) -> Result<EvidenceRecord, Error> {
        let key = DataKey::Evidence(digest);
        let record: EvidenceRecord = env
            .storage()
            .persistent()
            .get(&key)
            .ok_or(Error::EvidenceNotFound)?;
        env.storage()
            .persistent()
            .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        Ok(record)
    }

    /// Returns the total number of anchored evidence records.
    pub fn total_anchored(env: Env) -> u64 {
        env.storage()
            .instance()
            .get(&DataKey::TotalAnchored)
            .unwrap_or(0u64)
    }

    /// Convenience helper using native Soroban SHA-256 to compute a claim key or digest on-chain.
    pub fn hash_sha256(env: Env, payload: Bytes) -> BytesN<32> {
        env.crypto().sha256(&payload).into()
    }
}

#[cfg(test)]
mod test;
