"""Assemble the December 14 capital-area release from verified, offline inputs.

The catalog and annual statistics move together. December's already published
predictions and the November potential comparison keep their native references.
The installer never fetches, schedules, selects, refits or backdates a model.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

from estate.core.io import write_json
from estate.data.collection.households import apply_verified_households
from estate.models.nowcast.selection import counts, top
from estate.models.nowcast.valuation import attach_transaction_replay
from estate.research.reporting.model_review import publish_review
from estate.site.bundle import asset, build_bundle
from estate.site.local_access import apply, digest
from estate.site.monthly_results import (CATALOG, CUTOFF, ORIGIN, PINNED, PRICE_WEIGHTS,
                                         previous_assets, public_asset, require, store_bundle)
from estate.site.status import attach_release_status
from estate.site.ui import copy_ui


def read(p):
    return json.loads(p.read_bytes())


def inflate(p):
    with gzip.open(p,"rt",encoding="utf8") as stream:
        return json.load(stream)


def prior_snapshot(base, manifest, old, site):
    require(base["catalog"]["sha256"]==CATALOG and base["potential"]["sha256"]==PINNED["rank"]
            and base["model"]["nowcast"]["sha256"]==PRICE_WEIGHTS
            and base["model"]["recent_price_comparison"]["window_end"]=="2026-11-27",
            "Unexpected price or potential baseline")
    previous = {k:base[k] for k in ["recommendations","catalog","history","periods","transaction_valuation",
                "model","generated_at","built_at","collection","data_quality","release_status","amenities",
                "coverage","filters","years","default_year","source"]}
    previous["potential"] = base["monthly_results"]["previous"]["potential"]
    manifest["potential"] = base["potential"]
    manifest["monthly_results"] = dict(
        origin=ORIGIN,feature_cutoff=CUTOFF,published_as_of="2026-11-30",manual_snapshot="2026-12-14",
        rank_applied=True, price_applied=True,previous=previous,
        release_tag=base["monthly_results"]["release_tag"],
        component_status={"price":"verified_prior_and_dated_extension","rank":"verified_applied"},
        applied_refs={k:manifest[k] for k in ("recommendations","potential")})
    for item in previous_assets(manifest)+[manifest["potential"]]:
        body = public_asset(old,item)
        (site/item["url"]).write_bytes(body)


def prepare_model(folder, summary, receipt, selection, change, ledger):
    model_file = folder/"current/model.json.gz"
    require(digest(model_file)==change["model_file_sha256"], "Model bundle changed")
    model = inflate(model_file)
    active_year = model["target_year"]
    by_type = {(r["code"],b["key"]):b for r in summary["regions"]
               for b in r["years"].get(active_year,{}).get("addresses",[])}
    recs = {(r["region_code"],r["building_key"]):r for r in model["recommendations"]}
    require(len(recs)==len(model["recommendations"]) and recs.keys()==by_type.keys() and
            counts(recs)==change["after"] and
            [[k[0][:5],k[1]] for k in top(recs)]==selection["chosen"],"Catalog and frozen cohort diverged")
    ranks = {tuple(k):n for n,k in enumerate(selection["chosen"],1)}
    for key,rec in recs.items():
        b = by_type[key]
        rec.update({k:b["metrics"][k]["avg"] for k in ("price_billion","price_per_pyeong","area_pyeong")})
        rec["trade_count"] = b["count"]
        rank = ranks.get((key[0][:5],key[1]))
        if rank:
            rec["valuation_comparison"]["tracked_rank"] = rank
        q = rec["current_valuation"]
        if q["status"]=="available":
            p = q["quantiles"]["prices_billion"]
            require(0<p["p10"]<=p["p50"]==q["price_billion"]<=p["p90"] and
                    abs((p["p90"]-p["p10"])/p["p50"]-q["uncertainty_ratio"])<1e-7,"Price or U changed")
    replay = inflate(folder/"replay.json.gz")
    require(model["nowcast"]["sha256"]==ledger["model_sha256"] and
            model["recent_price_comparison"]["source_sha256"]==receipt["source_sha256"] and
            model["nowcast"]["inference_source"]["input_cutoff"]==CUTOFF and
            replay["metadata"]["source_sha256"]==receipt["source_sha256"],"Inconsistent replay vintage")
    attach_transaction_replay(model,replay)
    model["archived_reference"] = {k:model[k] for k in ("generated_at","data_as_of","created_at","model_version")}
    model.update(generated_at=receipt["selection_day"],data_as_of=summary["data_through"],
                 score_note="현재 가격 비교점수는 동일 단지·면적의 최근 90일 중앙가와 P50의 로그 차이로 계산합니다. 거래량 조건은 별도입니다.",
                 interval_note="P10~P90은 목표 80% 범위입니다. U는 구간 폭을 P50으로 나눈 값입니다.")
    model["nowcast"]["vintages"] = change["vintages"]
    model["nowcast"]["extension_source"] = dict(sha256=receipt["source_sha256"],input_cutoff=CUTOFF,
                observed_at=ledger["observed_at"],sealed_at_kst=ledger["sealed_at_kst"],
                latest_observed_contract_date=summary["data_through"],historical_publication_time_verified=False)
    return model


def assemble(folder,site,sha):
    require(re.fullmatch("[a-f0-9]{40}",sha) and (not site.exists() or not any(site.iterdir())),
            "Supply a reviewed commit and an empty output folder")
    old = folder/"verified"
    base = read(folder/"dashboard_manifest.json")
    raw = folder/"normalized/capital_area_apt_trade_transactions.csv"
    collection = read(raw.with_suffix(".manifest.json"))
    source = read(folder/"source/manifest.json")
    ledger = read(Path("metadata/forward_ledger_20261214.json"))
    receipt = read(Path("metadata/followup_20261214.json"))
    selection = read(folder/"current/selection.json")
    change = read(folder/"current/coverage.json")
    followup = read(folder/"followup.json")
    cancellations = read(folder/"cancellations.json")
    require(cancellations["before"]["sha256"]==collection["history_sha256"] and
            cancellations["after"]["sha256"]==collection["sha256"] and
            (cancellations["first"], cancellations["last"])==("2026-08-01","2026-09-30") and
            sum(cancellations[k] for k in ("newly_marked","no_longer_marked","unchanged_active",
                "unchanged_cancelled"))==cancellations["common_unique"], "Unverified cancellation comparison")
    potential = read(folder/"potential-audit.json")
    interval = read(folder/"calibration-verified/audit.json")
    floorfile = folder/"ledger/floor-prices.json.gz"
    require(digest(raw)==collection["sha256"]==ledger["source_sha256"]==receipt["source_sha256"]==
            selection["source_sha256"]==interval["source_sha256"]==followup["source_sha256"] and
            collection["normalizer_version"]==2 and collection["complete"] and
            collection["cutoff"]==selection["selection_day"]==followup["as_of"]=="2026-12-14" and
            digest(floorfile)==ledger["floor_sha256"] and
            digest(folder/"ledger/ledger.json")==receipt["ledger_sha256"] and
            digest(folder/"current/selection.json")==receipt["selection_sha256"]==followup["cohort"] and
            digest(folder/"calibration-verified/audit.json")==receipt["audit_sha256"] and
            potential["publication_sha256"]==PINNED["rank"],"Source or sealed reference changed")
    summary = read(folder/"summary.json")
    require(collection["rows"]==summary["total_rows"] and
            summary["data_through"]==receipt["comparison_through"],"Summary scope changed")
    summary["source"] = "data/capital_area_apt_trade_transactions.csv"
    access = apply(summary,folder/"access.json.gz",digest(folder/"summary.json"))
    access["verified_households"] = apply_verified_households(summary)
    model = prepare_model(folder,summary,receipt,selection,change,ledger)
    root = site/"data/bundle"
    manifest = build_bundle(summary,model,root,json.loads(gzip.decompress(public_asset(old,base["map"]))))
    del summary
    require(all(v["complete"] for v in manifest["coverage"].values()) and
            len(model["recommendations"])==manifest["coverage"][model["target_year"]]["available_types"],
            "Truncated dashboard")
    manifest["transaction_valuation"] = asset(root,"transaction-valuation",dict(
        schema_version=1,metadata=model["transaction_valuation"],
        by_key={r["region_code"]+"|"+r["building_key"]:r["transaction_valuation"]
                for r in model["recommendations"] if r["transaction_valuation"]["status"]=="available"}))
    manifest["floor_predictions"] = store_bundle(site,"floor-prices",floorfile.read_bytes())
    manifest["audit"] = asset(root,"december-audit",dict(schema_version=1,as_of=receipt["selection_day"],
        ledger=ledger,followup=followup,selection={k:v for k,v in receipt.items() if k!="calibration_offset"},
        coverage=change,interval=interval,potential=potential,access=access,cancellations=cancellations))
    manifest["collection"] = {k:collection[k] for k in ("complete","normalizer_version","start","end","rows",
        "partition_count","region_count","fetched_at","sha256","source","refresh_method","refreshed_contract_months",
        "history_sha256","history_rows","cutoff")}
    manifest.update(code_commit=sha,data_code_commit=sha,local_build_commit=sha,release_id="manual-20261214",
                    amenities=access,floor_ledger=ledger)
    for k in ("map_note","market_context","market_research","retraining_research","access_confidence_research",
              "model_comparison","model_importance","sibling_comparison"):
        if k in base:
            manifest[k] = base[k]
    prior_snapshot(base,manifest,old,site)
    validation = site/"data/model_validation.json"
    write_json(validation,manifest["model"],indent=2)
    manifest["ui_assets"] = copy_ui(site)
    manifest["ui_assets"]["data/model_validation.json"] = digest(validation)
    review = manifest["model_review"] = publish_review(site)
    manifest["ui_assets"][review["url"]] = review["sha256"]
    attach_release_status(manifest,environ={"ESTATE_REFRESH_STATUS":"completed",
                          "ESTATE_REFRESH_ATTEMPTED_AT":source["created_at"]})
    total = sum(path.stat().st_size for path in root.iterdir())+validation.stat().st_size
    print("Refresh bytes",total,"coverage",manifest["coverage"][model["target_year"]],flush=True)
    require(total<=64*1024**2,"Cannot refresh the result within the existing public limit")
    write_json(site/"data/dashboard_manifest.json",manifest,indent=2)
    return manifest


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder",type=Path,required=True)
    p.add_argument("--site",type=Path,required=True)
    p.add_argument("--sha",required=True)
    assemble(**vars(p.parse_args()))
