"""Apply separately verified public monthly price and ranking results to their frozen native inputs."""
import argparse
from datetime import date
import gzip
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.error import URLError

from estate.site.trade_release import fetch


REFERENCE = Path("metadata/monthly_results_release.json")
TAG = "estate-model-results-20261130-v1"
AS_OF, ORIGIN, CUTOFF = "2026-11-30", "2026-12-01", "2026-10-31"
BASE_SOURCE = "836e73065290f67defc8bc0edd55427a37be378e69ab32cbe1458612e8048e20"
CATALOG = "98b8683856145a0d70bdd3310bbcc20c4e8ea9ac7b0c993d433e83826849664b"
BASE_RECS = "b8f330ed20b88aa04ae1b71b67ba9dd045bb214ebcd4288635d661b3d42fc4b0"
# Full native JSON from the independently verified Nov 23 and Nov 29 releases.
BASE_RECS_CANONICAL = "72a82c046a09052882b8b3ba0e1883dbae44a0dc263c37bca23a8bcb382a0366"
BASE_RANK = "bff2022f36f7da44929d2d50b72612c209e2c48b0914ae2bdf8a0f1d78e47b02"
BASE_RANK_CANONICAL = "ceae04af11024ea066a789474bf3836356dfb12f4d715a50e97997e0f9dd3463"
RANK_SUPPLEMENTS = {"capital_retraining","path_validation","refresh","household_register"}
PRICE_WEIGHTS = "1eefac2f334a5b162c217ca6f15ea87411aaf754509931f07ff9a1b26a3359c2"
NAMES = {"price": "price-overlay.json.gz", "rank": "potential-december.json.gz"}
PINNED = {"price": "aafe069a1f5949b4ef710b6f29a1ffc62b8e12d5de9dc95db1d6efe11395a84c",
          "rank": "6d4db7bc5b719bd6bbb877de1c98aebd7802f3c97823ecd793a033e693ff5bd9"}
# Dec 15 retrospective rerank. The original December publication remains
# in monthly_results.applied_refs and is the ONLY target of the sealed audit.
SEOUL_GYEONGGI = {
    "edition": "seoul-gyeonggi-20261215",
    "source_sha256": "06b95be1c02855e48cc4bab006dcaeeb4eb5f02254a0a8a030cb89845ccf89cf",
    "sha256": "b28c331c36301a6dd0e0e1674f5990925f2957b100265c3e5a257a972c27fe4e",
}
SECTIONS = ("nowcast", "recent_price_comparison", "valuation")
PRICE_FIELDS = ["current_valuation", "valuation_comparison", "recent_price_comparison"]
TARGETS = 34240


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(body):
    return sha256(body).hexdigest()


def decode(body):
    with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
        raw = stream.read(160 * 1024**2 + 1)
    require(len(raw) <= 160 * 1024**2, "expanded_file_too_large")
    return json.loads(raw)


def public_asset(site, ref):
    name = ref["url"]
    require(re.fullmatch(r"data/bundle/[a-z0-9-]+\.[0-9a-f]{16}\.json\.gz", name)
            and ref["sha256"][:16] == name.split(".")[-3], "invalid_bundle_reference")
    path = site/name
    require(path.stat().st_size == ref["bytes"] <= 16 * 1024**2, "base_size_changed")
    body = path.read_bytes()
    require(digest(body) == ref["sha256"], "base_checksum_changed")
    return body


def component_bytes(ref, kind, directory):
    spec = ref[kind]
    require(isinstance(spec, dict) and spec["name"] == NAMES[kind] and spec["sha256"] == PINNED[kind]
            and type(spec["bytes"]) is int and 0 < spec["bytes"] <= 16 * 1024**2, "missing_or_unverified_release_asset")
    if directory is None:
        body = fetch(f"https://github.com/jaesung0804/turbo-potato/releases/download/{TAG}/{spec['name']}", spec["bytes"])
    else:
        path = directory/spec["name"]
        require(path.stat().st_size == spec["bytes"], "release_size_mismatch")
        body = path.read_bytes()
    require(len(body) == spec["bytes"] and digest(body) == spec["sha256"], "release_checksum_mismatch")
    return body


def previous_assets(manifest):
    previous = manifest.get("monthly_results", {}).get("previous", {})
    assets = [previous[k] for k in ("recommendations", "potential", "catalog", "history", "transaction_valuation")
              if previous.get(k)]
    assets.extend(previous.get("periods", {}).values())
    if "potential_release" in manifest:
        assets.append(manifest["monthly_results"]["applied_refs"]["potential"])
    return assets


def december_publication(manifest):
    """Allow the independent geography release only on its exact source and archive."""
    current = manifest["potential"]
    if "potential_release" not in manifest:
        return current
    monthly = manifest["monthly_results"]
    require(manifest["potential_release"] == SEOUL_GYEONGGI and
            current["sha256"] == SEOUL_GYEONGGI["sha256"] and
            manifest["collection"]["sha256"] == SEOUL_GYEONGGI["source_sha256"] and
            monthly["previous"]["potential"]["sha256"] == BASE_RANK and
            manifest["audit"]["sha256"] == "3530e08a32457a9d5c92e3df955b4ed5ad32efc40c28b914865de6e71ce52277",
            "geography_release_mismatch")
    return monthly["applied_refs"]["potential"]


def model_sections(model):
    return {key: model[key] for key in SECTIONS}


def canonical_digest(value):
    return digest(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),
                             allow_nan=False).encode("utf8"))


def recommendation_digest(base):
    metadata = base["metadata"]
    day = metadata["generated_at"]
    require(date.fromisoformat(day).isoformat() == day, "invalid_recommendation_generation_date")
    normalized = dict(base,metadata=dict(metadata,generated_at="2026-11-29"))
    return canonical_digest(normalized)


def rank_digest(base):
    # Source, model, origin, all scores and ranks, and original validation remain in this checksum.
    return canonical_digest({k:v for k,v in base.items() if k not in RANK_SUPPLEMENTS})


def store_bundle(site, key, body):
    h = digest(body)
    ref = {"url": f"data/bundle/{key}.{h[:16]}.json.gz", "bytes": len(body), "sha256": h}
    path = site / ref["url"]
    if path.exists():
        public_asset(site, ref)
    else:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stream.write(body)
        os.replace(stream.name, path)
    return ref


def merge_price(base, overlay, original_model, catalog_sha):
    meta = overlay["metadata"]
    require(overlay["fields"] == PRICE_FIELDS and base["encoding"] == "catalog-v1"
            and set(overlay) == {"schema_version", "encoding", "metadata", "fields", "rows"}
            and overlay["schema_version"] == 1, "price_schema_changed")
    require(meta["frozen_catalog_sha256"] == catalog_sha and meta["frozen_base_recommendations_sha256"] == BASE_RECS
            and meta["model_sha256"] == PRICE_WEIGHTS and meta["target_month"] == ORIGIN[:7]
            and meta["forecast_origin_kst"] == ORIGIN+"T00:00:00+09:00" and meta["feature_cutoff"] == CUTOFF,
            "price_origin_or_identity_changed")
    old, current = original_model["nowcast"], meta["nowcast"]
    require(old["sha256"] == PRICE_WEIGHTS and old["month"] < ORIGIN[:7]
            and current["month"] == ORIGIN[:7] and current["inference_source"]["input_cutoff"] == CUTOFF,
            "incompatible_price_weights_or_origin")
    changing = {"month","available_types","total_types","status","inference_source"}
    require({k:v for k,v in old.items() if k not in changing} == {k:v for k,v in current.items() if k not in changing},
            "price_model_contract_changed")
    require(model_sections(base["metadata"]) == model_sections(original_model), "native_price_metadata_disagrees")
    require(len(base["rows"]) == len(overlay["rows"]) == meta["public_target_count"] == TARGETS
            and current["total_types"] == TARGETS, "price_population_changed")
    indices = [2 + base["fields"].index(k) for k in PRICE_FIELDS]
    seen = set()
    valued = scored = evidence = 0
    for original, row in zip(base["rows"], overlay["rows"]):
        pair = tuple(original[:2])
        require(len(row) == 5 and tuple(row[:2]) == pair and pair not in seen, "price_row_identity_changed")
        seen.add(pair)
        value, score, recent = row[2:]
        require(recent["window_end"] == meta["data_max_contract_date"], "recent_window_changed")
        if value["status"] == "available":
            valued += 1
            p = value["quantiles"]["prices_billion"]
            require(value["month"] == ORIGIN[:7] and value["feature_cutoff"] == CUTOFF and
                    0 < p["p10"] <= p["p50"] == value["price_billion"] <= p["p90"] and
                    math.floor(value["raw_price_billion"]*10000+.5)/10000 == p["p50"], "invalid_price_quantiles")
            if recent["status"] == "available":
                ref_price = recent["median_price_billion"]
                x = 50 + 40*math.tanh(math.log(p["p50"]/ref_price)/value["score_error_scale"])
                require(score["status"] == "available" and score["score"] == math.floor(x*10+.5)/10
                        and score["neutral_price_billion"] == p["p50"] and score["comparison_price_billion"] == ref_price,
                        "invalid_price_score")
                scored += 1
                evidence += int(value["recent_trade_count"] >= 3 and recent["trade_count"] >= 3)
            else:
                require(score["status"] == "no_recent_transactions" and "score" not in score, "missing_score_inconsistent")
        else:
            require("price_billion" not in value and "quantiles" not in value and "score" not in score,
                    "pending_price_exposes_score")
        for index, item in zip(indices,row[2:]):
            original[index] = item
    require((valued,scored,evidence) == (current["available_types"],meta["valuation"]["available_types"],
            meta["valuation"]["recent_evidence_types"]), "price_summary_count_mismatch")
    sections = model_sections(meta)
    base["metadata"].update(sections)
    return sections


def verify_rank(prior, new, spec):
    rows, n = new["rows"], new["cohort_size"]
    require(prior["origin"] < ORIGIN and new["origin"] == ORIGIN and new["feature_cutoff"] == CUTOFF
            and new["new_fits"] == new["new_cohort_observed_outcomes"] == 0 and new["validation"] == []
            and new["latest_training_label_available"] <= new["model_training_origin"] < new["origin"],
            "rank_origin_or_outcomes_changed")
    require(all(prior[k] == new[k] for k in ("model","features","scope","weighting")) and
            new["past_validation_provenance"]["archived_public_payload_sha256"] == BASE_RANK and
            new["fixed_model_sha256"] == spec["model_sha256"] and set(spec["model_sha256"]) == {"historical_policy","uniform61"},
            "rank_model_contract_changed")
    require(len(rows) == n >= 2 and len({r["key"] for r in rows}) == n, "rank_population_changed")
    shape = set(prior["rows"][0])
    prev = math.inf
    for rank,row in enumerate(rows,1):
        score = row["predicted_relative_change_pct"]
        require(set(row) == shape and row["research_rank"] == rank and math.isfinite(score) and score <= prev and
                row["entry_reference_oku"] > 0 and row["area"] > 0 and row["entry_n"] == row["n180"] >= 3 and
                row["top_percent"] == round(100*rank/n,4), "invalid_rank_order_or_schema")
        prev = score


def install(site, reference, directory=None):
    site = Path(site)
    raw_ref = json.loads(Path(reference).read_bytes())
    require(raw_ref["schema_version"] == 1 and raw_ref["release_tag"] == TAG and
            (raw_ref["published_as_of"],raw_ref["origin"],raw_ref["catalog_sha256"],raw_ref["base_source_sha256"]) ==
            (AS_OF,ORIGIN,CATALOG,BASE_SOURCE), "unrecognized_monthly_reference")
    path = site/"data/dashboard_manifest.json"
    manifest = json.loads(path.read_bytes())
    prior_run = manifest.get("monthly_results", {})
    if prior_run.get("manual_snapshot") == "2026-12-14":
        # A separately assembled December refresh has a new catalog and new reference
        # prices. Never overlay the Nov 30 positional result on those new IDs.
        publication = december_publication(manifest)
        require(prior_run["origin"] == ORIGIN and prior_run["feature_cutoff"] == CUTOFF and
                manifest["model"]["nowcast"]["sha256"] == PRICE_WEIGHTS and
                manifest["model"]["recent_price_comparison"]["source_sha256"] == manifest["collection"]["sha256"] and
                publication["sha256"] == PINNED["rank"] and
                prior_run["previous"]["catalog"]["sha256"] == CATALOG and
                prior_run["price_applied"] and prior_run["rank_applied"] and
                prior_run["applied_refs"]["potential"] == publication and
                prior_run["applied_refs"]["recommendations"] == manifest["recommendations"],
                "manual_snapshot_provenance_changed")
        for ref in [manifest[k] for k in ("recommendations","potential","floor_predictions","catalog","audit")]+previous_assets(manifest):
            public_asset(site,ref)
        return prior_run
    if prior_run.get("origin","") > ORIGIN:
        return prior_run
    current_model = manifest.get("model", {})
    current_nowcast = current_model.get("nowcast") or {}
    previous = {"recommendations":manifest["recommendations"], "potential":manifest.get("potential"),
                "model":{key:current_model.get(key) for key in SECTIONS}}
    status = {"origin":ORIGIN,"feature_cutoff":CUTOFF,"published_as_of":AS_OF,"release_tag":TAG,
              "previous":previous,"applied_refs":{},"component_status":{}}
    compatible = manifest.get("collection",{}).get("sha256") == BASE_SOURCE and manifest["catalog"]["sha256"] == CATALOG
    if compatible:
        public_asset(site, manifest["catalog"])
    for kind, key in (("price","recommendations"),("rank","potential")):
        flag = kind+"_applied"
        active = (compatible and prior_run.get("origin") == ORIGIN and prior_run.get(flag) is True and
                  prior_run.get("applied_refs",{}).get(key) == manifest.get(key))
        if kind == "price" and (current_nowcast.get("month","") > ORIGIN[:7] or
                                current_nowcast.get("sha256") != PRICE_WEIGHTS):
            status[flag] = False
            status["component_status"][kind] = "current_price_origin_or_weights_changed"
            continue
        status[flag] = active
        if active:
            public_asset(site, manifest[key])
            status["applied_refs"][key] = manifest[key]
            previous[key] = prior_run["previous"][key]
            if kind == "price":
                previous["model"] = prior_run["previous"]["model"]
        base_ref = previous[key]
        if not compatible or not base_ref:
            status["component_status"][kind] = "current_source_or_native_asset_changed"
            continue
        try:
            base = decode(public_asset(site,base_ref))
            if kind == "price" and base_ref["sha256"] != BASE_RECS and recommendation_digest(base) != BASE_RECS_CANONICAL:
                status["component_status"][kind] = "native_recommendation_content_changed"
                continue
            if kind == "rank" and base_ref["sha256"] != BASE_RANK and rank_digest(base) != BASE_RANK_CANONICAL:
                status["component_status"][kind] = "native_rank_content_or_origin_changed"
                continue
            candidate_bytes = component_bytes(raw_ref,kind,Path(directory) if directory else None)
            candidate = decode(candidate_bytes)
            if kind == "price":
                sections = merge_price(base,candidate,previous["model"],CATALOG)
                raw = json.dumps(base,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
                new_ref = store_bundle(site,key,gzip.compress(raw,mtime=0))
                del raw
                manifest["model"].update(sections)
            else:
                verify_rank(base,candidate,raw_ref[kind])
                new_ref = store_bundle(site,key,candidate_bytes)
            manifest[key] = status["applied_refs"][key] = new_ref
            status[flag] = True
            status["component_status"][kind] = "verified_applied"
        except (KeyError, TypeError, ValueError, IndexError, OSError, URLError, EOFError, ArithmeticError) as error:
            # Preserve the last served component and report the failed attempt in the public manifest.
            status["component_status"][kind] = "kept_existing_verification_failed"
            print(f"Monthly {kind} kept existing component: {type(error).__name__} ({str(error)[:120]})")
    manifest["monthly_results"] = status
    with NamedTemporaryFile(mode="w",encoding="utf8",dir=path.parent,delete=False) as stream:
        json.dump(manifest,stream,ensure_ascii=False,indent=2,allow_nan=False)
        stream.write("\n")
    os.replace(stream.name,path)
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site",type=Path,default=Path(".work/site"))
    parser.add_argument("--reference",type=Path,default=REFERENCE)
    parser.add_argument("--assets",type=Path,help="Directory of the two named public release files for an offline build")
    args = parser.parse_args()
    result = install(args.site,args.reference,args.assets)
    print(json.dumps({"origin":result.get("origin"),"price_applied":result.get("price_applied"),
                      "rank_applied":result.get("rank_applied"),"status":result.get("component_status")}))
