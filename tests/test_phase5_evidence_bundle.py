"""Authentication, scope binding and empirical uncertainty regressions."""
import base64
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from backend.app.evidence_bundle import EmbedProofEngine

@pytest.mark.parametrize('samples',[[],[1,float('nan')],[1,float('inf')]])
def test_invalid_samples(samples):
    with pytest.raises(ValueError):EmbedProofEngine.screen_uncertainty('test',samples,2)

def test_no_calibration_claim_without_calibration_data():
    assert EmbedProofEngine.screen_uncertainty('test',[1,2,3],2).calibrated_interval is None
    with pytest.raises(ValueError,match='CALIBRATION_UNAVAILABLE'):
        EmbedProofEngine.screen_uncertainty('test',[1,2,3],2,compute_calibrated_interval=True)

def signed_bundle():
    key=Ed25519PrivateKey.generate()
    trust={'k':{'reviewer_id':'reviewer','role':'INDEPENDENT_AUDITOR','public_key':base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode()}}
    bundle=EmbedProofEngine.create_versioned_bundle('b','p','site',{'lat':1.0},None,{'quantity':1})
    EmbedProofEngine.sign_off_bundle(bundle,'reviewer','INDEPENDENT_AUDITOR','APPROVED','Verified source evidence.',private_key=key,key_id='k')
    return bundle,trust

def test_real_key_required_and_revocation_enforced():
    bundle,trust=signed_bundle()
    assert EmbedProofEngine.verify_reviewer_signature(bundle,trust)
    assert not EmbedProofEngine.verify_reviewer_signature(bundle)
    trust['k']['revoked']=True
    assert not EmbedProofEngine.verify_reviewer_signature(bundle,trust)
    with pytest.raises(ValueError,match='REGISTERED_SIGNING_KEY'):
        EmbedProofEngine.sign_off_bundle(bundle,'fake','INDEPENDENT_AUDITOR','APPROVED','role string alone is insufficient')

@pytest.mark.parametrize('field,value',[('project_id','changed'),('coordinates',{'lat':50.0}),('artifact_manifest',{'other':'hash'})])
def test_rehash_does_not_forge_authorization(field,value):
    bundle,trust=signed_bundle();setattr(bundle,field,value);bundle.bundle_digest=bundle.compute_digest()
    assert EmbedProofEngine.verify_bundle_digest(bundle)
    assert not EmbedProofEngine.verify_reviewer_signature(bundle,trust)

def test_changed_reason_or_new_version_requires_new_review():
    bundle,trust=signed_bundle();bundle.reviewer_approval.rationale='Different reason';bundle.bundle_digest=bundle.compute_digest()
    assert not EmbedProofEngine.verify_reviewer_signature(bundle,trust)
    EmbedProofEngine.append_version(bundle,{'quantity':2},'editor','Corrected measurement')
    assert bundle.reviewer_approval is None
    assert not EmbedProofEngine.verify_reviewer_signature(bundle,trust)
