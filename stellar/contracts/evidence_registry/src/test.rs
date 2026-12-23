use super::*;
use soroban_sdk::{testutils::Address as _, Bytes, BytesN, Env};

fn setup() -> (Env, Address, Address, EvidenceRegistryClient<'static>) {
    let env = Env::default();
    env.mock_all_auths();
    let contract_id = env.register(EvidenceRegistry, ());
    let client = EvidenceRegistryClient::new(&env, &contract_id);
    let admin = Address::generate(&env);
    let issuer = Address::generate(&env);
    client.initialize(&admin);
    client.set_issuer(&issuer, &true);
    (env, admin, issuer, client)
}

fn digest(env: &Env, byte: u8) -> BytesN<32> {
    BytesN::from_array(env, &[byte; 32])
}

#[test]
fn test_anchor_and_read_back() {
    let (env, admin, issuer, client) = setup();
    let d = digest(&env, 0x11);
    let r = digest(&env, 0x22);
    let c = digest(&env, 0x33);

    assert_eq!(client.get_admin(), admin);
    assert!(client.is_issuer(&issuer));
    assert!(!client.is_anchored(&d));
    assert_eq!(client.total_anchored(), 0);

    client.anchor_evidence(&issuer, &d, &r, &c, &2u32, &ORIGIN_OBSERVED);

    assert!(client.is_anchored(&d));
    assert_eq!(client.total_anchored(), 1);
    let rec = client.get_record(&d);
    assert_eq!(rec.digest, d);
    assert_eq!(rec.report_ref, r);
    assert_eq!(rec.claim_key, c);
    assert_eq!(rec.schema_version, 2);
    assert_eq!(rec.data_origin, ORIGIN_OBSERVED);
    assert_eq!(rec.issuer, issuer);
}

#[test]
fn test_double_initialize_rejected() {
    let (env, _admin, _issuer, client) = setup();
    let other_admin = Address::generate(&env);
    let res = client.try_initialize(&other_admin);
    assert_eq!(res, Err(Ok(Error::AlreadyInitialized)));
}

#[test]
fn test_unauthorized_issuer_rejected() {
    let (env, _admin, _issuer, client) = setup();
    let rogue = Address::generate(&env);
    let res = client.try_anchor_evidence(
        &rogue,
        &digest(&env, 0x01),
        &digest(&env, 0x02),
        &digest(&env, 0x03),
        &2u32,
        &ORIGIN_OBSERVED,
    );
    assert_eq!(res, Err(Ok(Error::UnauthorizedIssuer)));
}

#[test]
fn test_revoked_issuer_rejected() {
    let (env, _admin, issuer, client) = setup();
    client.set_issuer(&issuer, &false);
    assert!(!client.is_issuer(&issuer));
    let res = client.try_anchor_evidence(
        &issuer,
        &digest(&env, 0x05),
        &digest(&env, 0x06),
        &digest(&env, 0x07),
        &2u32,
        &ORIGIN_OBSERVED,
    );
    assert_eq!(res, Err(Ok(Error::UnauthorizedIssuer)));
}

#[test]
fn test_duplicate_digest_rejected() {
    let (env, _admin, issuer, client) = setup();
    let d = digest(&env, 0xaa);
    let r = digest(&env, 0xbb);
    let c = digest(&env, 0xcc);

    client.anchor_evidence(&issuer, &d, &r, &c, &2u32, &ORIGIN_OBSERVED);
    let res = client.try_anchor_evidence(&issuer, &d, &r, &c, &2u32, &ORIGIN_OBSERVED);
    assert_eq!(res, Err(Ok(Error::DigestAlreadyAnchored)));
}

#[test]
fn test_invalid_schema_version_rejected() {
    let (env, _admin, issuer, client) = setup();
    let res = client.try_anchor_evidence(
        &issuer,
        &digest(&env, 0x10),
        &digest(&env, 0x20),
        &digest(&env, 0x30),
        &0u32,
        &ORIGIN_OBSERVED,
    );
    assert_eq!(res, Err(Ok(Error::InvalidSchemaVersion)));
}

#[test]
fn test_invalid_data_origin_rejected() {
    let (env, _admin, issuer, client) = setup();
    let res = client.try_anchor_evidence(
        &issuer,
        &digest(&env, 0x41),
        &digest(&env, 0x42),
        &digest(&env, 0x43),
        &2u32,
        &3u32,
    );
    assert_eq!(res, Err(Ok(Error::InvalidDataOrigin)));
}

#[test]
fn test_missing_record_returns_not_found() {
    let (env, _admin, _issuer, client) = setup();
    let res = client.try_get_record(&digest(&env, 0xfe));
    assert_eq!(res, Err(Ok(Error::EvidenceNotFound)));
}

#[test]
fn test_native_sha256_helper() {
    let (env, _admin, _issuer, client) = setup();
    let data = Bytes::from_slice(&env, b"aegis-stellar-claim");
    let h1 = client.hash_sha256(&data);
    let h2 = client.hash_sha256(&data);
    assert_eq!(h1, h2);
    assert_ne!(h1, digest(&env, 0x00));
}
