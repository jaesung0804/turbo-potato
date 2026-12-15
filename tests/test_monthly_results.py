import copy
import gzip
import json

import pytest

from estate.site import monthly_results as monthly


def test_geography_is_independent_of_the_sealed_publication():
    december = {"sha256": monthly.PINNED["rank"]}
    october = {"sha256": monthly.BASE_RANK}
    m = {
        "potential_release": dict(monthly.SEOUL_GYEONGGI),
        "potential": {"sha256": monthly.SEOUL_GYEONGGI["sha256"]},
        "collection": {"sha256": monthly.SEOUL_GYEONGGI["source_sha256"]},
        "audit": {"sha256": "3530e08a32457a9d5c92e3df955b4ed5ad32efc40c28b914865de6e71ce52277"},
        "monthly_results": {"previous": {"potential": october}, "applied_refs": {"potential": december}},
    }
    assert monthly.december_publication(m) == december
    assert monthly.previous_assets(m) == [october, december]
    for key in ("collection", "audit", "potential", "potential_release"):
        modified = copy.deepcopy(m)
        modified[key]["sha256"] = "0" * 64
        with pytest.raises(ValueError, match="geography_release_mismatch"):
            monthly.december_publication(modified)
    del m["potential_release"]
    assert monthly.december_publication(m) == m["potential"]
    assert monthly.previous_assets(m) == [october]


def packed(value):
    return gzip.compress(json.dumps(value).encode(),mtime=0)


def test_only_native_generated_date_can_vary():
    native = {"metadata":{"generated_at":"2026-11-23","model_month":"2026-11"},"rows":[[4,"abc",123.4]]}
    control = monthly.recommendation_digest(native)
    native["metadata"]["generated_at"] = "2026-11-29"
    assert monthly.recommendation_digest(native) == control
    native["rows"][0][-1] = 123.3
    assert monthly.recommendation_digest(native) != control
    native["rows"][0][-1] = 123.4
    native["metadata"]["model_month"] = "2026-12"
    assert monthly.recommendation_digest(native) != control
    native["metadata"]["generated_at"] = "not a date"
    with pytest.raises(ValueError):
        monthly.recommendation_digest(native)


def test_supplemental_rank_note_does_not_change_frozen_scores_or_origin():
    doc = {"rows":[{"research_rank":1,"score":6.1}],"origin":"2026-10-01","model":"frozen","validation":[]}
    h = monthly.rank_digest(doc)
    doc["capital_retraining"] = {"status":"separate_research"}
    assert monthly.rank_digest(doc) == h
    doc["rows"][0]["score"] = 6.2
    assert monthly.rank_digest(doc) != h
    doc["rows"][0]["score"] = 6.1
    doc["origin"] = "2027-01-01"
    assert monthly.rank_digest(doc) != h


@pytest.fixture
def release(tmp_path,monkeypatch):
    site = tmp_path/"site"
    (site/"data/bundle").mkdir(parents=True)
    assets = tmp_path/"assets"
    assets.mkdir()
    catalog = monthly.store_bundle(site,"catalog",packed({"addresses":[]}))
    prior_model = {"nowcast":{"month":"2026-11","sha256":monthly.PRICE_WEIGHTS},
                   "recent_price_comparison":{},"valuation":{}}
    native = {"metadata":{"generated_at":"2026-11-23",**prior_model},"rows":[]}
    rec = monthly.store_bundle(site,"recommendations",packed(native))
    old = monthly.store_bundle(site,"potential",packed({"origin":"2026-10-01"}))
    monkeypatch.setattr(monthly,"CATALOG",catalog["sha256"])
    monkeypatch.setattr(monthly,"BASE_RECS",rec["sha256"])
    monkeypatch.setattr(monthly,"BASE_RANK",old["sha256"])
    monkeypatch.setattr(monthly,"BASE_RECS_CANONICAL",monthly.recommendation_digest(native))
    manifest = {"catalog":catalog, "collection":{"sha256":monthly.BASE_SOURCE}, "recommendations":rec,
                "potential":old,"model":copy.deepcopy(prior_model)}
    path = site/"data/dashboard_manifest.json"
    path.write_text(json.dumps(manifest),"utf8")
    spec = {"schema_version":1,"release_tag":monthly.TAG,"origin":monthly.ORIGIN,"published_as_of":monthly.AS_OF,
            "base_source_sha256":monthly.BASE_SOURCE,"catalog_sha256":catalog["sha256"]}
    hashes = {}
    for kind,name in monthly.NAMES.items():
        body = packed({"kind":kind,"origin":monthly.ORIGIN})
        hashes[kind] = monthly.digest(body)
        spec[kind] = {"name":name,"bytes":len(body),"sha256":hashes[kind]}
        (assets/name).write_bytes(body)
    monkeypatch.setattr(monthly,"PINNED",hashes)

    def merge(base,_data,model,_catalog):
        updated = {**model, "nowcast":{**model["nowcast"], "month":"2026-12"}}
        base["metadata"].update(updated)
        return updated

    monkeypatch.setattr(monthly,"merge_price",merge)
    monkeypatch.setattr(monthly,"verify_rank",lambda prior,new,spec: None)
    ref = tmp_path/"ref.json"
    ref.write_text(json.dumps(spec),"utf8")
    return site,path,assets,ref,manifest


def test_install_restore_repeat_and_cached_fallback(release):
    site,path,assets,ref,original = release
    first = monthly.install(site,ref,assets)
    assert first["price_applied"] and first["rank_applied"]
    assert first["previous"] == {k:original[k] for k in ("recommendations","potential","model")}
    first_bytes = path.read_bytes()
    assert monthly.install(site,ref,assets) == first
    assert path.read_bytes() == first_bytes
    (assets/monthly.NAMES["price"]).write_bytes(b"invalid")
    state = monthly.install(site,ref,assets)
    assert state["price_applied"] and state["rank_applied"]
    assert state["component_status"]["price"] == "kept_existing_verification_failed"
    assert state["applied_refs"] == first["applied_refs"]
    assert monthly.previous_assets(json.loads(path.read_bytes())) == [original["recommendations"],original["potential"]]


def test_missing_asset_keeps_only_affected_native_component(release):
    site,path,assets,ref,original = release
    (assets/monthly.NAMES["rank"]).unlink()
    state = monthly.install(site,ref,assets)
    assert state["price_applied"] and not state["rank_applied"]
    assert json.loads(path.read_bytes())["potential"] == original["potential"]


def test_changed_source_and_newer_rank_remain_available(release):
    site,path,assets,ref,original = release
    changed = copy.deepcopy(original)
    changed["collection"]["sha256"] = "c"*64
    path.write_text(json.dumps(changed),"utf8")
    state = monthly.install(site,ref,assets)
    assert not state["price_applied"] and not state["rank_applied"]
    assert json.loads(path.read_bytes())["recommendations"] == original["recommendations"]
    original["potential"] = monthly.store_bundle(site,"potential",packed({"origin":"2027-01-01"}))
    path.write_text(json.dumps(original),"utf8")
    state = monthly.install(site,ref,assets)
    assert state["price_applied"] and not state["rank_applied"]
    assert json.loads(path.read_bytes())["potential"] == original["potential"]
