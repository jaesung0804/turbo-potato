import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

from estate.site.candidate_evidence import install, read_reference, safe_path, validate_archive


def fixture(tmp_path):
    version = 'a' * 64
    files = {}
    def asset(name):
        body = json.dumps({'version': version, 'value': name}).encode()
        path = 'data/' + version + '/' + name + '.json'
        files[path] = body
        return {'path': path, 'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body)}
    manifest = {'schema_version': 1, 'version': version, 'counts': {'areas': 2, 'budget_rows': 1},
                'history_window': ['2026-04-10', '2026-10-06'], 'summary': asset('summary'),
                'research': asset('research'), 'catalogs': {'Seoul': [asset('catalog')]},
                'details': {'ab': asset('detail')}}
    files['manifest.json'] = json.dumps(manifest).encode()
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    body = output.getvalue()
    ref = {'schema_version': 1, 'release_tag': 'estate-evidence-test-v1',
           'asset_name': 'candidate-evidence-test.zip', 'archive_bytes': len(body),
           'archive_sha256': hashlib.sha256(body).hexdigest(),
           'manifest_sha256': hashlib.sha256(files['manifest.json']).hexdigest(),
           'uncompressed_bytes': sum(map(len, files.values())), 'file_count': len(files),
           'data_version': version, 'full_groups': 2, 'budget_groups': 1,
           'recent_window': manifest['history_window'], 'source_contract_max': '2026-10-06',
           'raw_transaction_rows_in_archive': 0, 'operating_model_replacement': False}
    path = tmp_path / 'reference.json'; path.write_text(json.dumps(ref))
    archive_path = tmp_path / 'evidence.zip'; archive_path.write_bytes(body)
    return body, ref, path, archive_path


def test_validated_install_retains_operating_data(tmp_path):
    body, ref, reference_path, archive_path = fixture(tmp_path)
    assert read_reference(reference_path) == ref
    site = tmp_path / 'site'; (site / 'data').mkdir(parents=True)
    original = {'ui_assets': {'index.html': 'old-ui-hash'}, 'model': {'sha256': 'frozen-model'},
                'generated_at': '2026-10-06', 'collection': {'complete': True},
                'coverage': {'2026': {'complete': True}}, 'potential': {'sha256': 'frozen-ranking'}}
    (site / 'data/dashboard_manifest.json').write_text(json.dumps(original))
    result = install(site, archive_path, reference_path)
    current = json.loads((site / 'data/dashboard_manifest.json').read_text())
    for key in ('model', 'potential', 'coverage', 'generated_at', 'collection'):
        assert current[key] == original[key]
    assert current['ui_assets']['index.html'] == 'old-ui-hash'
    assert result['operating_model_replacement'] is False
    assert len(list((site / 'evidence').rglob('*.json'))) == ref['file_count']
    # An identical retry is safe, a mixed snapshot is rejected.
    install(site, archive_path, reference_path)
    (site / 'evidence/manifest.json').write_text('{}')
    with pytest.raises(ValueError, match='mix versions'):
        install(site, archive_path, reference_path)


@pytest.mark.parametrize('name', ['../x.json', '/data/x.json', 'data\\x.json', 'data/a:b.json',
                                  'data/a.json?x', 'data/a/../x.json', 'secrets.env', 'data//a.json'])
def test_paths_fail_closed(name):
    with pytest.raises(ValueError):
        safe_path(name)


def test_archive_and_date_identity(tmp_path):
    body, ref, _, _ = fixture(tmp_path)
    with pytest.raises(ValueError, match='checksum'):
        validate_archive(body + b'x', ref)
    for field, value in [('file_count', ref['file_count'] + 1), ('full_groups', 3),
                         ('recent_window', ['2026-04-11', '2026-10-06']), ('data_version', 'b' * 64)]:
        with pytest.raises(ValueError):
            validate_archive(body, {**ref, field: value})


def test_extra_file_cannot_enter_deployment(tmp_path):
    body, ref, _, _ = fixture(tmp_path)
    buf = io.BytesIO(body)
    with zipfile.ZipFile(buf, 'a') as archive:
        archive.writestr('data/unregistered.json', '{}')
    changed = buf.getvalue()
    changed_ref = {**ref, 'archive_bytes': len(changed), 'archive_sha256': hashlib.sha256(changed).hexdigest(),
                   'file_count': ref['file_count'] + 1, 'uncompressed_bytes': ref['uncompressed_bytes'] + 2}
    with pytest.raises(ValueError, match='Unregistered'):
        validate_archive(changed, changed_ref)


def test_committed_reference_scope():
    ref = read_reference()
    assert (ref['full_groups'], ref['model_policy_groups'], ref['excluded_groups']) == (57444, 55394, 2050)
    assert (ref['school_groups'], ref['station_groups'], ref['conflict_groups'], ref['unresolved_groups']) == (39827, 39724, 103, 17617)
    assert ref['budget_groups'] == 1608 and ref['raw_transaction_rows_in_archive'] == 0
    assert not ref['complete_market_collection']
    for page in ('index.html', 'potential.html', 'research.html', 'model.html'):
        assert 'href="evidence/"' in (Path('web') / page).read_text(encoding='utf-8')
