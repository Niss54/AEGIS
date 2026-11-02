"""Offline integrity verifier for portable vegetation packages. Never extracts ZIP paths."""
import argparse
import hashlib
import json
import re
import zipfile
from backend.app.forest import check_report


def verify_package(path):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(entries)>40 or len(set(names))!=len(names) or sum(e.file_size for e in entries)>200_000_000:
            raise ValueError('Oversized package or duplicate ZIP entries')
        if 'report.json' not in names or archive.getinfo('report.json').file_size>2_000_000:
            raise ValueError('Missing or oversized report')
        report = json.loads(archive.read('report.json'))
        if not isinstance(report, dict):
            raise ValueError('Report must be a JSON object')
        images = report.get('evidence')
        if not isinstance(images, dict) or not images:
            raise ValueError('Image manifest must be a nonempty object')
        for name, metadata in images.items():
            if not re.fullmatch(r'[a-zA-Z0-9_-]+\.png', name):
                raise ValueError('Unsafe image name')
            if (not isinstance(metadata, dict)
                    or not isinstance(metadata.get('sha256'), str)
                    or not re.fullmatch(r'[0-9a-f]{64}', metadata['sha256'])):
                raise ValueError('Invalid image digest metadata')
        checks = check_report(report)
        if not checks['hash_valid'] or not checks['attestation_valid']:
            raise ValueError('Report integrity failed')
        images = report.get('evidence',{})
        expected = {'report.json','README.txt','SOURCE_LICENSE.txt',*images}
        if set(names)!=expected or not images:
            raise ValueError('Package manifest differs from the report')
        for name, metadata in images.items():
            if not re.fullmatch(r'[a-zA-Z0-9_-]+\.png',name):
                raise ValueError('Unsafe image name')
            if hashlib.sha256(archive.read(name)).hexdigest()!=metadata['sha256']:
                raise ValueError('Image integrity failed: '+name)
        return {'report_hash':report['reportHash'],'integrity_valid':True,'images_verified':len(images),
                'scientifically_reproduced':False,'source_authenticity_verified':False,'settlement_verified':False}


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('package');args=parser.parse_args()
    try:
        print(json.dumps(verify_package(args.package)))
    except (ValueError,KeyError,zipfile.BadZipFile) as exc:
        parser.exit(1, 'Package rejected: '+str(exc)+'\n')
