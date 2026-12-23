use super::*;
use aegis_evidence_registry::{EvidenceRegistry, EvidenceRegistryClient};
use soroban_sdk::{
    testutils::Address as _,
    token::{Client as TokenClient, StellarAssetClient},
    Address, BytesN, Env,
};

const TRANCHE: i128 = 50_000_000; // 5 XLM in stroops (7 decimals)
const FUND_AMOUNT: i128 = 200_000_000; // 20 XLM in stroops
const THRESHOLD_CM: u32 = 50;

struct Fixture {
    env: Env,
    _admin: Address,
    issuer: Address,
    agent: Address,
    beneficiary: Address,
    token_client: TokenClient<'static>,
    registry: EvidenceRegistryClient<'static>,
    pool: SettlementPoolClient<'static>,
}

fn setup(allow_modeled: bool, fund: i128) -> Fixture {
    let env = Env::default();
    env.mock_all_auths();

    let admin = Address::generate(&env);
    let issuer = Address::generate(&env);
    let agent = Address::generate(&env);
    let donor = Address::generate(&env);
    let beneficiary = Address::generate(&env);

    // Deploy test SAC token and mint to donor
    let sac = env.register_stellar_asset_contract_v2(admin.clone());
    let token_addr = sac.address();
    let token_admin = StellarAssetClient::new(&env, &token_addr);
    let token_client = TokenClient::new(&env, &token_addr);
    if fund > 0 {
        token_admin.mint(&donor, &fund);
    }

    // Deploy real EvidenceRegistry contract
    let registry_id = env.register(EvidenceRegistry, ());
    let registry = EvidenceRegistryClient::new(&env, &registry_id);
    registry.initialize(&admin);
    registry.set_issuer(&issuer, &true);

    // Deploy SettlementPool contract linked to registry and token
    let pool_id = env.register(SettlementPool, ());
    let pool = SettlementPoolClient::new(&env, &pool_id);
    pool.initialize(
        &admin,
        &token_addr,
        &registry_id,
        &THRESHOLD_CM,
        &TRANCHE,
        &allow_modeled,
    );
    pool.set_agent(&agent, &true);

    if fund > 0 {
        pool.fund_pool(&donor, &fund);
    }

    Fixture {
        env,
        _admin: admin,
        issuer,
        agent,
        beneficiary,
        token_client,
        registry,
        pool,
    }
}

fn hash32(env: &Env, byte: u8) -> BytesN<32> {
    BytesN::from_array(env, &[byte; 32])
}

#[test]
fn test_happy_path_observed_settlement() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0x11);
    let r = hash32(&f.env, 0x22);
    let c = hash32(&f.env, 0x33);

    f.registry
        .anchor_evidence(&f.issuer, &d, &r, &c, &2u32, &ORIGIN_OBSERVED);

    let before_pool = f.pool.get_pool_balance();
    let before_ben = f.token_client.balance(&f.beneficiary);
    assert_eq!(before_pool, FUND_AMOUNT);
    assert_eq!(before_ben, 0);

    let paid = f.pool.settle_relief(&f.agent, &d, &72u32, &f.beneficiary);
    assert_eq!(paid, TRANCHE);
    assert_eq!(f.pool.get_pool_balance(), FUND_AMOUNT - TRANCHE);
    assert_eq!(f.token_client.balance(&f.beneficiary), TRANCHE);
    assert!(f.pool.is_digest_settled(&d));
    assert!(f.pool.is_claim_settled(&c));
    assert_eq!(f.pool.total_settled_amount(), TRANCHE);
    assert_eq!(f.pool.total_settlement_events(), 1);
}

#[test]
fn test_unanchored_digest_rejected() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0x99);
    let res = f.pool.try_settle_relief(&f.agent, &d, &75u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::EvidenceNotAnchored)));
    assert_eq!(f.token_client.balance(&f.beneficiary), 0);
}

#[test]
fn test_synthetic_evidence_rejected_even_when_modeled_allowed() {
    let f = setup(true, FUND_AMOUNT);
    let d = hash32(&f.env, 0x41);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0x42),
        &hash32(&f.env, 0x43),
        &2u32,
        &ORIGIN_SYNTHETIC,
    );
    let res = f.pool.try_settle_relief(&f.agent, &d, &80u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::SyntheticEvidenceRejected)));
    assert_eq!(f.token_client.balance(&f.beneficiary), 0);
}

#[test]
fn test_modeled_evidence_rejected_when_disallowed() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0x51);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0x52),
        &hash32(&f.env, 0x53),
        &2u32,
        &ORIGIN_MODELED,
    );
    let res = f.pool.try_settle_relief(&f.agent, &d, &80u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::ModeledEvidenceRejected)));
}

#[test]
fn test_depth_below_threshold_rejected() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0x61);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0x62),
        &hash32(&f.env, 0x63),
        &2u32,
        &ORIGIN_OBSERVED,
    );
    let res = f.pool.try_settle_relief(&f.agent, &d, &49u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::DepthBelowThreshold)));
    assert_eq!(f.pool.is_digest_settled(&d), false);
}

#[test]
fn test_duplicate_digest_rejected() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0x71);
    let c = hash32(&f.env, 0x73);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0x72),
        &c,
        &2u32,
        &ORIGIN_OBSERVED,
    );
    f.pool.settle_relief(&f.agent, &d, &70u32, &f.beneficiary);

    let res = f.pool.try_settle_relief(&f.agent, &d, &70u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::DigestAlreadySettled)));
    assert_eq!(f.token_client.balance(&f.beneficiary), TRANCHE);
}

#[test]
fn test_different_digest_same_claim_key_rejected() {
    let f = setup(false, FUND_AMOUNT);
    let shared_claim = hash32(&f.env, 0xaa);
    let d1 = hash32(&f.env, 0x81);
    let d2 = hash32(&f.env, 0x82);

    f.registry.anchor_evidence(
        &f.issuer,
        &d1,
        &hash32(&f.env, 0x91),
        &shared_claim,
        &2u32,
        &ORIGIN_OBSERVED,
    );
    f.registry.anchor_evidence(
        &f.issuer,
        &d2,
        &hash32(&f.env, 0x92),
        &shared_claim,
        &2u32,
        &ORIGIN_OBSERVED,
    );

    f.pool.settle_relief(&f.agent, &d1, &70u32, &f.beneficiary);

    // Replay attack: brand new digest (e.g. modified timestamp), SAME claim_key!
    let res = f.pool.try_settle_relief(&f.agent, &d2, &70u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::ClaimPeriodAlreadySettled)));
    assert_eq!(f.token_client.balance(&f.beneficiary), TRANCHE);
    assert_eq!(f.pool.total_settlement_events(), 1);
}

#[test]
fn test_unauthorized_agent_rejected() {
    let f = setup(false, FUND_AMOUNT);
    let d = hash32(&f.env, 0xb1);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0xb2),
        &hash32(&f.env, 0xb3),
        &2u32,
        &ORIGIN_OBSERVED,
    );
    let rogue = Address::generate(&f.env);
    let res = f.pool.try_settle_relief(&rogue, &d, &70u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::UnauthorizedAgent)));
}

#[test]
fn test_insufficient_liquidity_rejected() {
    let f = setup(false, TRANCHE - 1);
    let d = hash32(&f.env, 0xc1);
    f.registry.anchor_evidence(
        &f.issuer,
        &d,
        &hash32(&f.env, 0xc2),
        &hash32(&f.env, 0xc3),
        &2u32,
        &ORIGIN_OBSERVED,
    );
    let res = f.pool.try_settle_relief(&f.agent, &d, &70u32, &f.beneficiary);
    assert_eq!(res, Err(Ok(Error::InsufficientLiquidity)));
    assert!(!f.pool.is_digest_settled(&d));
}
