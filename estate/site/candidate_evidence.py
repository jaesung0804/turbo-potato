"""Attach an immutable public display snapshot, without collecting or fitting.

The supplementary source universe is not the operating model universe or a
complete-market claim. Large display assets live in a pinned GitHub Release,
not Git history, model state, raw state, or the production database.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
from urllib.request import Request, urlopen
import zipfile

REFERENCE = Path('metadata/candidate_evidence_release.json')
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_EXPANDED_BYTES = 96 * 1024 * 1024
MAX_FILES = 400
MAX_FILE_BYTES = 2 * 1024 * 1024


def safe_path(name):
    p = PurePosixPath(name)
    if (not name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name
            or '?' in name or '#' in name or p.as_posix() != name):
        raise ValueError('Invalid evidence asset path')
    if name != 'manifest.json' and (p.parts[0] != 'data' or p.suffix != '.json'):
        raise ValueError('Only the evidence JSON manifest and data are allowed')
    return name


def read_reference(path=REFERENCE):
    r = json.loads(Path(path).read_text(encoding='utf-8'))
    if (r.get('schema_version') != 1 or not re.fullmatch(r'estate-evidence-[a-zA-Z0-9.-]+', r.get('release_tag', ''))
            or not re.fullmatch(r'candidate-evidence-[a-zA-Z0-9.-]+\.zip', r.get('asset_name', ''))):
        raise ValueError('Unsupported evidence release reference')
    for field in ('archive_sha256', 'manifest_sha256', 'data_version'):
        if not re.fullmatch('[a-f0-9]{64}', r.get(field, '')):
            raise ValueError('Evidence checksum required')
    if not 0 < r['archive_bytes'] <= MAX_ARCHIVE_BYTES or not 0 < r['uncompressed_bytes'] <= MAX_EXPANDED_BYTES or not 0 < r['file_count'] <= MAX_FILES:
        raise ValueError('Evidence release exceeds its explicit display budget')
    if r.get('raw_transaction_rows_in_archive') != 0 or r.get('operating_model_replacement') is not False:
        raise ValueError('Evidence cannot contain raw rows or replace a model')
    return r


def download(reference):
    url = ('https://github.com/jaesung0804/turbo-potato/releases/download/'
           + reference['release_tag'] + '/' + reference['asset_name'])
    with urlopen(Request(url, headers={'User-Agent': 'estate-public-evidence'}), timeout=60) as response:
        return response.read(MAX_ARCHIVE_BYTES + 1)


def validate_archive(body, reference):
    if len(body) != reference['archive_bytes'] or hashlib.sha256(body).hexdigest() != reference['archive_sha256']:
        raise ValueError('Evidence archive checksum or size mismatch')
    archive = zipfile.ZipFile(io.BytesIO(body))
    members = archive.infolist()
    if (len(members) != reference['file_count'] or len(members) > MAX_FILES
            or sum(m.file_size for m in members) != reference['uncompressed_bytes']
            or sum(m.file_size for m in members) > MAX_EXPANDED_BYTES
            or len({m.filename for m in members}) != len(members)):
        raise ValueError('Evidence archive inventory mismatch')
    for m in members:
        safe_path(m.filename)
        if m.is_dir() or m.file_size > MAX_FILE_BYTES or (m.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError('Only bounded regular JSON files are permitted')
    raw = archive.read('manifest.json')
    if hashlib.sha256(raw).hexdigest() != reference['manifest_sha256']:
        raise ValueError('Evidence manifest checksum mismatch')
    manifest = json.loads(raw)
    if manifest['schema_version'] != 1 or manifest['version'] != reference['data_version']:
        raise ValueError('Evidence schema/version mismatch')
    if manifest['counts']['areas'] != reference['full_groups'] or manifest['counts']['budget_rows'] != reference['budget_groups']:
        raise ValueError('Evidence denominator mismatch')
    if manifest['history_window'] != reference['recent_window']:
        raise ValueError('Evidence reference dates changed')
    metas = [manifest['summary'], manifest['research']]
    metas += [m for values in manifest['catalogs'].values() for m in values]
    metas += list(manifest['details'].values())
    if len({m['path'] for m in metas}) != len(metas) or {m.filename for m in members} != {'manifest.json', *(m['path'] for m in metas)}:
        raise ValueError('Unregistered or missing evidence files')
    hashes = {'manifest.json': reference['manifest_sha256']}
    for m in metas:
        safe_path(m['path'])
        if not m['path'].startswith('data/' + manifest['version'] + '/'):
            raise ValueError('Cross-version evidence path')
        data = archive.read(m['path'])
        if len(data) != m['bytes'] or hashlib.sha256(data).hexdigest() != m['sha256']:
            raise ValueError('Evidence file checksum mismatch: ' + m['path'])
        if json.loads(data).get('version') != manifest['version']:
            raise ValueError('Evidence payload version mismatch')
        hashes[m['path']] = m['sha256']
    return archive, manifest, hashes


def install(site, archive_path=None, reference_path=REFERENCE):
    reference = read_reference(reference_path)
    body = Path(archive_path).read_bytes() if archive_path else download(reference)
    archive, evidence, hashes = validate_archive(body, reference)
    site = Path(site)
    dashboard_path = site / 'data/dashboard_manifest.json'
    dashboard = json.loads(dashboard_path.read_text(encoding='utf-8'))
    # Full validation precedes writes. Existing operating assets/metadata are retained.
    for name, expected in hashes.items():
        target = site / 'evidence' / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            raise ValueError('Use a fresh release directory; evidence must not mix versions')
    for name in hashes:
        target = site / 'evidence' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(name))
    dashboard['ui_assets'].update({'evidence/' + p: sha for p, sha in hashes.items()})
    dashboard['candidate_evidence'] = {
        'url': 'evidence/manifest.json', 'sha256': reference['manifest_sha256'],
        'version': evidence['version'], 'groups': reference['full_groups'],
        'source_contract_max': reference['source_contract_max'],
        'complete_market_collection': False, 'operating_model_replacement': False,
        'raw_transaction_rows': 0, 'release_tag': reference['release_tag'],
        'archive_sha256': reference['archive_sha256'], 'files': len(hashes),
    }
    dashboard_path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return dashboard['candidate_evidence']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site', type=Path, default=Path('.work/site'))
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    print(json.dumps(install(args.site, args.archive), ensure_ascii=False))
