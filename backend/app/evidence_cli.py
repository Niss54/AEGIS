"""Local operator enrollment and independent verification of portable evidence.

python -m backend.app.evidence_cli enroll --directory runtime/reviewer --reviewer-id ID --role INDEPENDENT_AUDITOR
python -m backend.app.evidence_cli verify bundle.json --trust runtime/reviewer/public-trust.json
"""
import argparse
import base64
import getpass
import hashlib
import json
import secrets
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from backend.app.evidence_bundle import EmbedProofEngine, PortableEvidenceBundle, AUTHORIZED_REVIEWER_ROLES
from backend.app.portable_evidence import decrypt_bundle
from backend.app.traceable_accounting import SelectiveDisclosureEngine

def main():
    parser=argparse.ArgumentParser();commands=parser.add_subparsers(dest='cmd',required=True)
    enroll=commands.add_parser('enroll');enroll.add_argument('--directory',type=Path,required=True)
    enroll.add_argument('--reviewer-id',required=True);enroll.add_argument('--role',choices=sorted(AUTHORIZED_REVIEWER_ROLES),required=True)
    verify=commands.add_parser('verify');verify.add_argument('bundle',type=Path);verify.add_argument('--trust',type=Path,required=True)
    disclose=commands.add_parser('verify-disclosure');disclose.add_argument('proof',type=Path);disclose.add_argument('--trust',type=Path,required=True)
    args=parser.parse_args()
    if args.cmd=='enroll':
        directory=args.directory.resolve();directory.mkdir(parents=True,exist_ok=True)
        config=directory/'reviewers.json'
        if config.exists():
            raise SystemExit('Enrollment directory already contains identities. Use a new directory; do not overwrite keys.')
        key=Ed25519PrivateKey.generate();key_id=secrets.token_hex(16);token=secrets.token_urlsafe(32)
        private=directory/'reviewer-key.pem'
        private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        trust={key_id:{'reviewer_id':args.reviewer_id,'role':args.role,'revoked':False,
            'public_key':base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)).decode()}}
        (directory/'public-trust.json').write_text(json.dumps(trust,indent=2),encoding='utf-8')
        credentials={key_id:{**trust[key_id],'token_sha256':hashlib.sha256(token.encode()).hexdigest(),'private_key_path':str(private)}}
        config.write_text(json.dumps(credentials,indent=2),encoding='utf-8')
        (directory/'reviewer-token.txt').write_text(token,encoding='utf-8')
        print('Enrolled locally. Set AEGIS_REVIEWERS_FILE to '+str(config))
        print('Protect the directory with OS access controls. Token and private key were written to files, not printed.')
    elif args.cmd=='verify-disclosure':
        proof=json.loads(args.proof.read_text(encoding='utf-8'))
        trust=json.loads(args.trust.read_text(encoding='utf-8'))
        result=SelectiveDisclosureEngine.verify_attested_disclosure(proof,trust)
        print(json.dumps(result))
        raise SystemExit(0 if result['valid'] else 1)
    else:
        value=json.loads(args.bundle.read_text(encoding='utf-8'))
        if value.get('format')=='AEGIS-ENCRYPTED-BUNDLE-v1':
            value=decrypt_bundle(value,getpass.getpass('Bundle passphrase: '))
        if value.get('format')=='AEGIS-PORTABLE-v2':
            value=value['bundle']
        bundle=PortableEvidenceBundle.model_validate(value)
        trust=json.loads(args.trust.read_text(encoding='utf-8'))
        integrity=EmbedProofEngine.verify_bundle_digest(bundle)
        signature=EmbedProofEngine.verify_reviewer_signature(bundle,trust)
        print(json.dumps({'integrity_valid':integrity,'reviewer_signature_valid':signature,'decision':bundle.reviewer_approval.decision if bundle.reviewer_approval else None,'settlement_verified':False}))
        raise SystemExit(0 if integrity and signature else 1)

if __name__=='__main__':
    main()
