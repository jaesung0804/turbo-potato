import json
from pathlib import Path

import pytest

from estate.site import trade_release as release


def display(tmp_path, extra_column=False):
    source = tmp_path / "display"
    snapshot = "molit-20261130-aaaaaaaaaaaa"
    manifest = {"schema_version": 1, "snapshot_id": snapshot, "max_contract_date": "2026-11-27",
                "detail_kind": "complex_exact_area_floor_aggregate", "observed_at": "2026-11-29T16:00:00Z",
                "detail_period": {"days": 180, "start": "2026-06-01", "end": "2026-11-27"}, "regions": []}
    for region, prefix in release.REGION_CODES.items():
        code = prefix + "110"
        row = dict(dong="가동", complex="아파트", parcel="1", area_m2=84.0, floor=1,
                   reported_count=2, cancelled_count=1, latest_contract_date="2026-11-27",
                   min_price_manwon=14000, max_price_manwon=16000)
        if extra_column:
            row["contract_date"] = "2026-11-20"
        body = release.json_bytes({"schema_version": 1, "snapshot_id": snapshot, "region_id": region,
                                   "district_id": code, "rows": [row]})
        rel = f"shards/{snapshot}/{code}-180d-0.json"
        output = source / rel
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(body)
        manifest["regions"].append({"id": region, "status": "complete", "row_count": 5, "cancelled_count": 2,
                                    "max_contract_date": "2026-11-27", "summary_rows": 1,
                                    "window_transactions": 4, "unassigned_window_transactions": 1,
                                    "districts": [{"id": code, "shards": [{"path": rel, "sha256": release.digest(body),
                                                                          "bytes": len(body), "rows": 1}]}]})
    (source / "manifest.json").write_bytes(release.json_bytes(manifest))
    return source


def pack(tmp_path, source):
    archive, reference = tmp_path / "trades-20261130.zip", tmp_path / "ref.json"
    release.pack(source, archive, reference, "estate-trades-20261130-v1")
    return archive, reference


def test_install_and_verify_same_public_snapshot(tmp_path, monkeypatch):
    source = display(tmp_path)
    archive, ref = pack(tmp_path, source)
    site = tmp_path / "site"
    (site / "data").mkdir(parents=True)
    original = {"generated_at": "2026-10-06", "model": {"sha256": "frozen"}, "ui_assets": {"index.html": "x"}}
    dashboard = site / "data/dashboard_manifest.json"
    dashboard.write_bytes(release.json_bytes(original))
    first = release.install(site, archive, ref)
    assert release.install(site, archive, ref) == first
    assert json.loads(dashboard.read_bytes()) == dict(original, recent_trades=first)
    monkeypatch.setattr(release, "fetch", lambda url, limit: (site / url.split("?")[0]).read_bytes())
    assert release.verify_public("", first) == 4
    next((site / release.PREFIX).rglob("*180d*.json")).write_text("{}")
    with pytest.raises(ValueError, match="Published trade bytes"):
        release.verify_public("", first)
    with pytest.raises(ValueError, match="fresh build"):
        release.install(site, archive, ref)


def test_refuse_individual_transaction_field_before_archive_creation(tmp_path):
    with pytest.raises(ValueError, match="grouped fields"):
        pack(tmp_path, display(tmp_path, extra_column=True))
    assert not (tmp_path/"ref.json").exists() and not (tmp_path/"trades-20261130.zip").exists()


def test_refuse_files_outside_declared_inventory(tmp_path):
    source = display(tmp_path)
    (source / "extra.json").write_text("{}")
    with pytest.raises(ValueError, match="Unlisted"):
        pack(tmp_path, source)


def test_monthly_transaction_archive_cannot_be_treated_as_summary(tmp_path):
    source = display(tmp_path)
    path = source / "manifest.json"
    manifest = json.loads(path.read_bytes())
    entry = manifest["regions"][0]["districts"][0]["shards"][0]
    entry["path"] = entry["path"].replace("180d", "2026-11")
    path.write_bytes(release.json_bytes(manifest))
    with pytest.raises(ValueError, match="shard path"):
        pack(tmp_path, source)
