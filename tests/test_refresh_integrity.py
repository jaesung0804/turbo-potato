"""Small synthetic cases only. No external service, local data or estimation required."""
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from estate.models.potential.v2.lag_audit import live_groups, stability, summarize
from estate.site import local_access as access, monthly_results as monthly, ui


def test_parcels_keep_the_whole_legal_dong_and_exact_lot():
    district = dict(gu_name="가상군", gu_code="41999", dong_name="첫면 중앙리")
    addr = dict(complex_key="가상군 첫면 중앙리 99-3 한강", building_name="한강")
    assert access.locate(district, addr) == ("41999", "첫면 중앙리", "99-3")
    assert access.locate(dict(district, dong_name="다른면 중앙리"), addr) is None
    assert access.locate(district, dict(addr, complex_key="가상군 첫면 중앙리 99-0 한강")) is None
    assert access.locate(district, dict(addr, complex_key="가상군 첫면 중앙리 산99 한강")) is None


def test_parking_total_and_components_must_agree():
    base = dict(totprk_ecct="60", grnd_prkg_ecct="10", undgr_prkg_ecct="50")
    detail = dict(kaptdPcnt="10", kaptdPcntu="50")
    assert access.parking(base, detail)["parking_status"] == "two_sources"
    assert access.parking(base, dict(detail, kaptdPcntu="49")) == dict(parking_status="conflicting_sources")
    assert access.parking(dict(base, totprk_ecct="65"), detail) == dict(parking_status="conflicting_total")
    assert access.parking({}, dict(kaptdPcntu="50")) == {}
    assert access.parking({}, {}) == {}


def test_source_joins_reject_duplicates_and_wrong_approval_year():
    k = ("4199910100", "한강")
    parcel = ("41999", "가상동", "1")
    record = dict(legaldong_cd=k[0], apt_nm="한강아파트", use_aprv_yr="2012", nmhsh="145",
                  la="37.46", lo="126.7")
    row = record, {k[1]}
    extra = dict(subwayStation="가상역", kaptdWtimesub="10~15분이내", kaptdWtimebus="20분초과")
    item = dict(building_name="한강", built_year=2012)
    src = {parcel: [row]}, Counter({k:1}), {k:[extra]}
    matched = access.match(src, parcel, item)
    assert matched["subway_max_minutes"] == 15
    assert "subway_distance_m" not in matched and matched["bus_band"] == "20분초과"
    assert not matched["households_verified"] and not matched["household_use_for_model"]
    assert access.match(src, parcel, dict(item, built_year=2011)) == dict(access_status="year_conflict")
    src[1][k] += 1
    assert "subway_band" not in access.match(src, parcel, item)
    src[0][parcel].append(row)
    assert access.match(src, parcel, item) == dict(access_status="ambiguous")
    assert "subway_station" not in access.transit(dict(extra, subwayStation="개통 예정"))
    assert access.transit(dict(extra, kaptdWtimesub="20분초과"))["subway_max_minutes"] is None


def test_current_lag_cohort_and_small_historical_groups():
    rows = [dict(lag_sensitivity=dict(both_top_decile=i==0, alternate_eligible=i!=1,
                alternate_rank=None if i==1 else i+1)) for i in range(20)]
    payload = dict(rows=rows, origin="2026-12-01", feature_cutoff="2026-10-31",
                   new_cohort_observed_outcomes=0, lag_sensitivity=dict(cohort_size=20, feature_cutoff="2026-10-01"),
                   outcome_start="2028-06-01", outcome_end="2028-12-01", label_maturity="2029-01-01")
    group = live_groups(payload)
    assert (group["top"], group["both"], group["ineligible"]) == (2,1,1)
    assert group["observed"] == 0 and group["hit_pct"] is None
    assert group["alternate_maturity"] == "2029-01-31"
    rows[0]["lag_sensitivity"]["alternate_rank"] = 3
    with pytest.raises(ValueError, match="rank mismatch"):
        live_groups(payload)
    frame = pd.DataFrame(dict(complex=["a","b","c"], target=[0.1,np.nan,-0.1]))
    result = summarize(frame)
    assert result["selected"] == 3 and result["observed"] == 2 and result["hit_pct"] == 50
    assert result["balanced_excess_pct"] is None and result["median_excess_pct"] is None
    counts = stability(frame.iloc[:2], frame.iloc[1:])
    assert counts["overlap"] == 1 and counts["both_primary"]["hit_pct"] is None
    assert counts["primary_only"]["hit_pct"] == 100 and counts["alternate_only"]["hit_pct"] == 0


def test_do_not_mix_new_catalog_with_legacy_model(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    snapshot = dict(manual_snapshot="2026-12-14", origin=monthly.ORIGIN, feature_cutoff=monthly.CUTOFF,
                    price_applied=True, rank_applied=True,
                    previous={"catalog":{"sha256": monthly.CATALOG}}, applied_refs={})
    manifest = dict(monthly_results=snapshot, model=dict(nowcast=dict(sha256=monthly.PRICE_WEIGHTS),
                    recent_price_comparison=dict(source_sha256="original")), collection=dict(sha256="different"),
                    potential=dict(sha256=monthly.PINNED["rank"]))
    path = root/"dashboard_manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf8")
    before = path.read_bytes()
    with pytest.raises(ValueError, match="manual_snapshot_provenance_changed"):
        monthly.install(tmp_path, monthly.REFERENCE)
    assert path.read_bytes() == before


def test_distributed_helper_preserves_the_new_sheet_and_has_exact_file_allowlist(tmp_path, monkeypatch):
    import shutil
    origin = Path("web").resolve()
    shutil.copytree("excel_helper", tmp_path/"excel_helper")
    (tmp_path/"excel_helper"/"private.txt").write_text("not distributable", encoding="utf8")
    monkeypatch.chdir(tmp_path)
    ui.copy_ui(tmp_path/"site", source=origin)
    with ZipFile(tmp_path/"site/downloads/estate-excel-helper.zip") as z:
        assert set(z.namelist()) == set(ui.HELPER_FILES)
        assert all(x.create_system == 3 for x in z.infolist())
        assert b'\r\n' not in z.read('requirements.txt')
        content = z.read("fill_workbook.py").decode("utf8")
        assert "전용별 호가" in content and "wb.worksheets[:2]" in content
        compile(content, "fill_workbook.py", "exec")
    assert all(b'\r\n' not in p.read_bytes() for p in (tmp_path/"site/evidence").glob("*.mjs"))
    with pytest.raises(ValueError):
        ui.compatible_helper(b"unsupported sheet contract")


def test_duplicate_prices_do_not_become_fabricated_cancellations():
    from estate.research.price.cancellation_audit import summarize
    info = dict(sha256="same test", fetched_at="example")
    first = info, None, Counter(a=1, b=2, c=1, d=1), Counter(e=1), Counter(active=1)
    last = info, None, Counter(b=1, d=1, e=1), Counter(a=1, b=1, f=1), Counter()
    changes = summarize(first, last)
    assert changes["common_unique"] == 3
    assert changes["newly_marked"] == changes["no_longer_marked"] == 1
    assert changes["ambiguous_keys"] == 1 and changes["unchanged_active"] == 1
    assert changes["before_only_rows"] == changes["after_only_rows"] == 1
    assert changes["before"]["incomplete"] == 1
