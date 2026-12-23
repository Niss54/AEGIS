#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, token, vec, Address, BytesN,
    Env, IntoVal, Symbol,
};

const INSTANCE_LIFETIME_THRESHOLD: u32 = 120_960;
const INSTANCE_BUMP_AMOUNT: u32 = 518_400;
const PERSISTENT_LIFETIME_THRESHOLD: u32 = 518_400;
const PERSISTENT_BUMP_AMOUNT: u32 = 3_110_400;

pub const ORIGIN_OBSERVED: u32 = 0;
pub const ORIGIN_MODELED: u32 = 1;
pub const ORIGIN_SYNTHETIC: u32 = 2;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum Error {
    AlreadyInitialized = 1,
    NotInitialized = 2,
    UnauthorizedAgent = 3,
    InvalidAmount = 4,
    EvidenceNotAnchored = 5,
    SyntheticEvidenceRejected = 6,
    ModeledEvidenceRejected = 7,
    InvalidDataOrigin = 8,
    DigestAlreadySettled = 9,
    ClaimPeriodAlreadySettled = 10,
    DepthBelowThreshold = 11,
    InsufficientLiquidity = 12,
    ArithmeticOverflow = 13,
}

/// Mirror of `aegis_evidence_registry::EvidenceRecord` for zero-coupling cross-contract decoding.
/// Field names and types must match exactly for Soroban XDR map deserialization.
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
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PoolConfig {
    pub admin: Address,
    pub token: Address,
    pub evidence_registry: Address,
    pub threshold_depth_cm: u32,
    pub standard_tranche: i128,
    pub allow_modeled: bool,
}

#[contracttype]
#[derive(Clone)]
pub enum DataKey {
    Config,
    TotalSettledAmount,
    TotalSettlementEvents,
    AuthorizedAgent(Address),
    SettledDigest(BytesN<32>),
    SettledClaimKey(BytesN<32>),
}

#[contractevent(topics = ["pool", "funded"])]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PoolFundedEvent {
    #[topic]
    pub donor: Address,
    pub amount: i128,
    pub new_balance: i128,
}

#[contractevent(topics = ["relief", "settled"])]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ReliefSettledEvent {
    #[topic]
    pub digest: BytesN<32>,
    #[topic]
    pub beneficiary: Address,
    pub claim_key: BytesN<32>,
    pub agent: Address,
    pub depth_cm: u32,
    pub data_origin: u32,
    pub amount: i128,
    pub ledger_ts: u64,
}

#[contractevent(topics = ["agent", "updated"])]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AgentUpdatedEvent {
    #[topic]
    pub agent: Address,
    pub authorized: bool,
}

#[contract]
pub struct SettlementPool;

#[contractimpl]
impl SettlementPool {
    /// Initializes the parametric relief pool linked to a SAC token and evidence registry.
    pub fn initialize(
        env: Env,
        admin: Address,
        token: Address,
        evidence_registry: Address,
        threshold_depth_cm: u32,
        standard_tranche: i128,
        allow_modeled: bool,
    ) -> Result<(), Error> {
        let inst = env.storage().instance();
        if inst.has(&DataKey::Config) {
            return Err(Error::AlreadyInitialized);
        }
        if standard_tranche <= 0 {
            return Err(Error::InvalidAmount);
        }

        let cfg = PoolConfig {
            admin,
            token,
            evidence_registry,
            threshold_depth_cm,
            standard_tranche,
            allow_modeled,
        };
        inst.set(&DataKey::Config, &cfg);
        inst.set(&DataKey::TotalSettledAmount, &0i128);
        inst.set(&DataKey::TotalSettlementEvents, &0u64);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);
        Ok(())
    }

    /// Authorizes or revokes a settlement agent address. Admin signature required.
    pub fn set_agent(env: Env, agent: Address, authorized: bool) -> Result<(), Error> {
        let inst = env.storage().instance();
        let cfg: PoolConfig = inst.get(&DataKey::Config).ok_or(Error::NotInitialized)?;
        cfg.admin.require_auth();

        let key = DataKey::AuthorizedAgent(agent.clone());
        env.storage().persistent().set(&key, &authorized);
        env.storage()
            .persistent()
            .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);

        AgentUpdatedEvent { agent, authorized }.publish(&env);
        Ok(())
    }

    /// Updates flood-depth threshold and tranche payout size. Admin signature required.
    pub fn set_thresholds(env: Env, depth_cm: u32, tranche: i128) -> Result<(), Error> {
        let inst = env.storage().instance();
        let mut cfg: PoolConfig = inst.get(&DataKey::Config).ok_or(Error::NotInitialized)?;
        cfg.admin.require_auth();
        if tranche <= 0 {
            return Err(Error::InvalidAmount);
        }
        cfg.threshold_depth_cm = depth_cm;
        cfg.standard_tranche = tranche;
        inst.set(&DataKey::Config, &cfg);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);
        Ok(())
    }

    /// Funds the relief pool with real SAC tokens (e.g., native Testnet XLM SAC or Testnet USDC).
    pub fn fund_pool(env: Env, donor: Address, amount: i128) -> Result<i128, Error> {
        donor.require_auth();
        if amount <= 0 {
            return Err(Error::InvalidAmount);
        }
        let inst = env.storage().instance();
        let cfg: PoolConfig = inst.get(&DataKey::Config).ok_or(Error::NotInitialized)?;

        let self_addr = env.current_contract_address();
        let token_client = token::Client::new(&env, &cfg.token);
        token_client.transfer(&donor, &self_addr, &amount);

        let new_balance = token_client.balance(&self_addr);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);

        PoolFundedEvent {
            donor,
            amount,
            new_balance,
        }
        .publish(&env);

        Ok(new_balance)
    }

    /// Evidence-gated parametric flood relief settlement (fail-closed order):
    /// 1. Verify agent auth and authorization flag.
    /// 2. Cross-contract verify `evidence_digest` exists in `aegis_evidence_registry`.
    /// 3. Reject Synthetic (origin=2) evidence unconditionally; reject Modeled unless enabled.
    /// 4. Reject already-settled digest (exact replay).
    /// 5. Reject already-settled `claim_key` (period double-counting even with a new digest).
    /// 6. Verify `depth_cm >= threshold_depth_cm`.
    /// 7. Verify pool liquidity >= `standard_tranche`.
    /// 8. Record digest + claim_key settled (effects before interaction).
    /// 9. Transfer real SAC tokens to `beneficiary`.
    /// 10. Publish `ReliefSettledEvent`.
    pub fn settle_relief(
        env: Env,
        agent: Address,
        evidence_digest: BytesN<32>,
        depth_cm: u32,
        beneficiary: Address,
    ) -> Result<i128, Error> {
        agent.require_auth();

        let inst = env.storage().instance();
        let cfg: PoolConfig = inst.get(&DataKey::Config).ok_or(Error::NotInitialized)?;

        // 1. Authorized agent check
        let agent_key = DataKey::AuthorizedAgent(agent.clone());
        let authorized: bool = env.storage().persistent().get(&agent_key).unwrap_or(false);
        if !authorized {
            return Err(Error::UnauthorizedAgent);
        }

        // 2. Cross-contract call to EvidenceRegistry::get_record(evidence_digest)
        let record: EvidenceRecord = match env.try_invoke_contract::<EvidenceRecord, soroban_sdk::Error>(
            &cfg.evidence_registry,
            &Symbol::new(&env, "get_record"),
            vec![&env, evidence_digest.clone().into_val(&env)],
        ) {
            Ok(Ok(rec)) => rec,
            _ => return Err(Error::EvidenceNotAnchored),
        };

        // 3. Enforce data origin gating
        if record.data_origin == ORIGIN_SYNTHETIC {
            return Err(Error::SyntheticEvidenceRejected);
        }
        if record.data_origin == ORIGIN_MODELED && !cfg.allow_modeled {
            return Err(Error::ModeledEvidenceRejected);
        }
        if record.data_origin > ORIGIN_SYNTHETIC {
            return Err(Error::InvalidDataOrigin);
        }

        // 4. Reject exact digest replay
        let digest_key = DataKey::SettledDigest(evidence_digest.clone());
        if env.storage().persistent().has(&digest_key) {
            return Err(Error::DigestAlreadySettled);
        }

        // 5. Reject period double-counting across distinct digests sharing the same claim_key
        let claim_key = DataKey::SettledClaimKey(record.claim_key.clone());
        if env.storage().persistent().has(&claim_key) {
            return Err(Error::ClaimPeriodAlreadySettled);
        }

        // 6. Enforce flood depth threshold
        if depth_cm < cfg.threshold_depth_cm {
            return Err(Error::DepthBelowThreshold);
        }

        // 7. Enforce liquidity check
        let self_addr = env.current_contract_address();
        let token_client = token::Client::new(&env, &cfg.token);
        if token_client.balance(&self_addr) < cfg.standard_tranche {
            return Err(Error::InsufficientLiquidity);
        }

        // 8. Checks-effects-interactions: mark digest + claim_key settled before transfer
        env.storage().persistent().set(&digest_key, &true);
        env.storage().persistent().set(&claim_key, &true);
        env.storage().persistent().extend_ttl(
            &digest_key,
            PERSISTENT_LIFETIME_THRESHOLD,
            PERSISTENT_BUMP_AMOUNT,
        );
        env.storage().persistent().extend_ttl(
            &claim_key,
            PERSISTENT_LIFETIME_THRESHOLD,
            PERSISTENT_BUMP_AMOUNT,
        );
        env.storage().persistent().extend_ttl(
            &agent_key,
            PERSISTENT_LIFETIME_THRESHOLD,
            PERSISTENT_BUMP_AMOUNT,
        );

        let total_amt: i128 = inst.get(&DataKey::TotalSettledAmount).unwrap_or(0i128);
        let next_amt = total_amt
            .checked_add(cfg.standard_tranche)
            .ok_or(Error::ArithmeticOverflow)?;
        let total_events: u64 = inst.get(&DataKey::TotalSettlementEvents).unwrap_or(0u64);
        let next_events = total_events
            .checked_add(1)
            .ok_or(Error::ArithmeticOverflow)?;

        inst.set(&DataKey::TotalSettledAmount, &next_amt);
        inst.set(&DataKey::TotalSettlementEvents, &next_events);
        inst.extend_ttl(INSTANCE_LIFETIME_THRESHOLD, INSTANCE_BUMP_AMOUNT);

        // 9. Transfer real SAC tokens to beneficiary
        token_client.transfer(&self_addr, &beneficiary, &cfg.standard_tranche);

        // 10. Publish structured settlement event
        let ledger_ts = env.ledger().timestamp();
        ReliefSettledEvent {
            digest: evidence_digest,
            beneficiary,
            claim_key: record.claim_key,
            agent,
            depth_cm,
            data_origin: record.data_origin,
            amount: cfg.standard_tranche,
            ledger_ts,
        }
        .publish(&env);

        Ok(cfg.standard_tranche)
    }

    pub fn get_config(env: Env) -> Result<PoolConfig, Error> {
        env.storage()
            .instance()
            .get(&DataKey::Config)
            .ok_or(Error::NotInitialized)
    }

    pub fn is_agent(env: Env, agent: Address) -> bool {
        let key = DataKey::AuthorizedAgent(agent);
        let authorized: bool = env.storage().persistent().get(&key).unwrap_or(false);
        if authorized {
            env.storage()
                .persistent()
                .extend_ttl(&key, PERSISTENT_LIFETIME_THRESHOLD, PERSISTENT_BUMP_AMOUNT);
        }
        authorized
    }

    pub fn get_pool_balance(env: Env) -> Result<i128, Error> {
        let cfg: PoolConfig = env
            .storage()
            .instance()
            .get(&DataKey::Config)
            .ok_or(Error::NotInitialized)?;
        let token_client = token::Client::new(&env, &cfg.token);
        Ok(token_client.balance(&env.current_contract_address()))
    }

    pub fn is_digest_settled(env: Env, digest: BytesN<32>) -> bool {
        let key = DataKey::SettledDigest(digest);
        env.storage().persistent().has(&key)
    }

    pub fn is_claim_settled(env: Env, claim_key: BytesN<32>) -> bool {
        let key = DataKey::SettledClaimKey(claim_key);
        env.storage().persistent().has(&key)
    }

    pub fn total_settled_amount(env: Env) -> i128 {
        env.storage()
            .instance()
            .get(&DataKey::TotalSettledAmount)
            .unwrap_or(0i128)
    }

    pub fn total_settlement_events(env: Env) -> u64 {
        env.storage()
            .instance()
            .get(&DataKey::TotalSettlementEvents)
            .unwrap_or(0u64)
    }
}

#[cfg(test)]
mod test;
