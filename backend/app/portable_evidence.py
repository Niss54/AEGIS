"""Authenticated encryption for portable bundles. Passphrases never enter reports."""
import base64
import json
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from backend.app.verification_contract import canonical_v1

DOMAIN = b'AEGIS-ENCRYPTED-BUNDLE-v1'

def portable_package(bundle):
    """Carry exact serialized preimages so other languages need not emulate Python floats."""
    from backend.app.evidence_bundle import _review_payload
    from backend.app.verification_contract import canonical_v2
    return {'format':'AEGIS-PORTABLE-v2','bundle':bundle.model_dump(mode='json'),
        'canonical_bundle':canonical_v2(bundle.model_dump(exclude={'bundle_digest'})).decode(),
        'canonical_evidence':canonical_v2(bundle.model_dump(exclude={'bundle_digest','reviewer_approval'})).decode(),
        'canonical_approval':_review_payload(bundle).decode() if bundle.reviewer_approval else None}

def encrypt_bundle(bundle, passphrase):
    if len(passphrase) < 16:
        raise ValueError('Use a passphrase of at least 16 characters')
    salt,nonce = os.urandom(16),os.urandom(12)
    key = Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode())
    ciphertext = AESGCM(key).encrypt(nonce,canonical_v1(bundle),DOMAIN)
    return {'format':DOMAIN.decode(),'salt':base64.b64encode(salt).decode(),
            'nonce':base64.b64encode(nonce).decode(),'ciphertext':base64.b64encode(ciphertext).decode()}

def decrypt_bundle(package, passphrase):
    if package.get('format') != DOMAIN.decode():
        raise ValueError('Unsupported encrypted bundle format')
    salt,nonce,ciphertext = [base64.b64decode(package[k],validate=True) for k in ('salt','nonce','ciphertext')]
    if len(salt)!=16 or len(nonce)!=12 or len(ciphertext)>5_000_000:
        raise ValueError('Invalid encrypted package')
    key = Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode())
    return json.loads(AESGCM(key).decrypt(nonce,ciphertext,DOMAIN))
