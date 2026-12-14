"""Build dated capital-wide comparisons while preserving the older monthly P50s.

Only matching previously published identities can reuse an immutable estimate.
New unit types have an explicit mid-month vintage. The 90-day comparison uses
the latest eligible contract date. Annual medians cannot fill a missing price.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from estate.models.nowcast.floor_ledger import KST, SPEC, digest
from estate.models.nowcast.quantile_v1.model import attach_quantiles
from estate.models.nowcast.valuation import attach_current_comparisons, attach_recent_comparison_prices
from estate.site.monthly_results import public_asset


def supplied(path, manifest):
    def read(key):
        return json.loads(gzip.decompress(public_asset(path, manifest[key])))
    catalog, packed = read("catalog"), read("recommendations")
    rows = {}
    for idx, code, *values in packed["rows"]:
        unit = catalog["addresses"][idx]
        key = code, unit["key"]
        if key in rows:
            raise ValueError("Duplicate public unit identifier")
        rows[key] = dict(zip(packed["fields"], values), region_code=code, building_key=unit["key"])
    return rows


def number(x):
    return float(x) if np.isfinite(x) else None


def estimated(row, ledger, spec):
    if row is None:
        return {"status": "insufficient_history"}
    cut = pd.Timestamp(ledger["feature_cutoff"])
    value = dict(status="available", price_billion=row.p50/10000, raw_price_billion=row.p50/10000,
                 model_version=spec["version"], release_version=spec["version"],
                 month=ledger["origin"][:7], feature_cutoff=ledger["feature_cutoff"],
                 floor=number(row.floor), floor_basis="previous_observable_365_day_median",
                 floor_history_start=str((cut-pd.Timedelta(days=364)).date()),
                 floor_history_end=str(cut.date()), recent_trade_count=int(row.n90),
                 recent_history_start=str((cut-pd.Timedelta(days=90)).date()),
                 recent_history_end=str(cut.date()), last_trade_age_days=number(row.last_age),
                 effective_sample_size=number(row.eff90), active_trade_days=int(row.active_days90),
                 score_error_scale=spec["score_error_scale"], vintage="mid_month_extension",
                 sealed_at_kst=ledger["sealed_at_kst"])
    attach_quantiles(value, {k+"_price_oku": getattr(row, k)/10000 for k in ("p10","p50","p90")}, spec)
    return value


def evidence(r):
    return (r.get("valuation_comparison", {}).get("status") == "available"
            and r["current_valuation"]["recent_trade_count"] >= 3
            and r["recent_price_comparison"]["trade_count"] >= 3)


def counts(rows):
    result = {}
    for prefix in ["", "11", "41", "28"]:
        subset = [v for (code, _), v in rows.items() if code.startswith(prefix)]
        vals = [r for r in subset if r["current_valuation"].get("status") == "available"]
        scores = [r for r in subset if r["valuation_comparison"].get("status") == "available"]
        strong = [r for r in scores if evidence(r)]
        result[prefix or "all"] = dict(
            types=len(subset), districts=len(set(r["region_code"][:5] for r in subset)),
            valued=len(vals), scored=len(scores), evidence=len(strong),
            evidence_districts=len(set(r["region_code"][:5] for r in strong)),
            above70=sum(r["valuation_comparison"]["score"]>=70 for r in scores),
            sparse_above70=sum(r["valuation_comparison"]["score"]>=70 and not evidence(r) for r in scores))
    return result


def top(rows, n=100):
    return sorted((k for k,v in rows.items() if evidence(v)),
                  key=lambda k: (-rows[k]["valuation_comparison"]["score"], *k))[:n]


def diff(old, new):
    prior_top = set(top(old))
    keys = set(old) & set(new)
    return dict(before=counts(old), after=counts(new), common_types=len(keys),
                added_types=len(new.keys()-old.keys()), dropped_types=len(old.keys()-new.keys()),
                common_evidence=sum(evidence(old[k]) and evidence(new[k]) for k in keys),
                top100_overlap=len(prior_top & set(top(new))),
                lost_evidence=sum(k not in new or not evidence(new[k]) for k in prior_top),
                retained_p50=sum(old[k]["current_valuation"].get("status") == "available" and
                                 new[k]["current_valuation"].get("vintage")=="published_month_start"
                                 for k in keys))


def select(folder, verified, out):
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((verified/"data/dashboard_manifest.json").read_bytes())
    ledger = json.loads((folder/"ledger.json").read_bytes())
    source = json.loads((folder/"inputs.json").read_bytes())
    spec = json.loads(SPEC.read_bytes())
    if not (ledger["model_sha256"] == meta["model"]["nowcast"]["sha256"] == spec["sha256"]
            and meta["monthly_results"]["origin"] == ledger["origin"]
            and meta["monthly_results"]["feature_cutoff"] == ledger["feature_cutoff"]
            and digest(folder/"representative.parquet") == ledger["representative_sha256"]
            and source["source_sha256"] == ledger["source_sha256"]
            and digest(folder/"transactions.parquet") == source["parquet_sha256"]):
        raise ValueError("Forecast, source and frozen releases disagree")
    before = supplied(verified, meta)
    predictions = {(r.gu,r.key):r for r in pd.read_parquet(folder/"representative.parquet").itertuples()}
    cols = ["gu", "dong", "key", "complex", "area", "year", "price_oku", "date", "resolved"]
    d = pd.read_parquet(folder/"transactions.parquet", columns=cols)
    year = int(ledger["origin"][:4])
    annual = d.loc[d.year.eq(year)].drop_duplicates(["dong", "key"])
    model = dict(meta["model"], model_month=ledger["origin"][:7], recommendations=[])
    model["nowcast"] = dict(model["nowcast"], total_types=len(annual), extension_source=ledger["source_sha256"],
                            extension_sealed_at_kst=ledger["sealed_at_kst"])
    for r in annual.itertuples():
        key = r.dong, r.key
        prior = before.get(key, {}).get("current_valuation", {})
        if not r.resolved:
            v = {"status":"unresolved_parcel"}
        elif prior.get("status") == "available":
            v = dict(prior, vintage="published_month_start")
        else:
            v = estimated(predictions.get((r.gu,r.key)), ledger, spec)
        if v["status"] == "available":
            q = v["quantiles"]["prices_billion"]
            if not 0 < q["p10"] <= q["p50"] == v["price_billion"] <= q["p90"]:
                raise ValueError("Unexpected quantile ordering")
            v["uncertainty_ratio"] = round((q["p90"]-q["p10"])/q["p50"], 8)
        model["recommendations"].append(dict(region_code=r.dong, building_key=r.key, current_valuation=v))
    model["nowcast"]["available_types"] = sum(r["current_valuation"]["status"] == "available"
                                              for r in model["recommendations"])
    resolved = d[d.resolved]
    attach_recent_comparison_prices(model, resolved, source)
    attach_current_comparisons(model)
    new = {(r["region_code"], r["building_key"]):r for r in model["recommendations"]}
    if len(new) != len(annual):
        raise ValueError("Unit keys collide")
    change = diff(before, new)
    change["vintages"] = dict(Counter(v["current_valuation"].get("vintage", v["current_valuation"]["status"])
                                      for v in new.values()))
    for k, v in new.items():
        old = before.get(k, {})
        a = old.get("valuation_comparison", {})
        b = v["valuation_comparison"]
        if a.get("status") == b.get("status") == "available":
            df = np.log(b["neutral_price_billion"]/a["neutral_price_billion"])
            dp = np.log(b["comparison_price_billion"]/a["comparison_price_billion"])
            b["change"] = dict(old_score=a["score"], log_neutral=round(float(df), 8),
                               log_comparison=round(float(dp), 8), log_gap=round(float(df-dp), 8),
                               evidence_before=evidence(old), evidence_after=evidence(v))
    selected = top(new)
    # Fix the entire eligible peer pool at selection, including unobserved future outcomes.
    pool = []
    for k in sorted(new):
        r = new[k]
        if evidence(r):
            value = r["valuation_comparison"]
            pool.append([k[0][:5],k[1],int(round(value["comparison_price_billion"]*10000)),value["score"]])
    stamp = datetime.now(KST)
    cohort = dict(schema_version=1, selected_at_kst=stamp.isoformat(timespec="seconds"),
                  selection_day=stamp.date().isoformat(), source_sha256=source["source_sha256"],
                  origin=ledger["origin"], input_cutoff=ledger["feature_cutoff"],
                  comparison_through=model["recent_price_comparison"]["window_end"],
                  horizons=[3,6,12,24], window_days=90, min_transactions=3, min_other_complexes=5,
                  peer_area_m2=15, fields=["gu","key","entry_manwon","score"], pool=pool,
                  chosen=[[k[0][:5],k[1]] for k in selected],
                  rule="score DESC, full legal-dong code ASC, exact key ASC; top 100 with n90>=3 on both sides")
    if len(cohort["chosen"]) != 100 or len(set(tuple(x[:2]) for x in pool)) != len(pool):
        raise ValueError("Invalid prospective cohort")
    with (out/"selection.json").open("x", encoding="utf-8", newline="\n") as file:
        json.dump(cohort, file, ensure_ascii=False, separators=(",",":"), allow_nan=False)
    with (out/"model.json.gz").open("xb") as file:
        raw = json.dumps(model, ensure_ascii=False, separators=(",",":"), allow_nan=False).encode()
        file.write(gzip.compress(raw, compresslevel=5, mtime=0))
    change["selection_sha256"] = digest(out/"selection.json")
    change["model_file_sha256"] = digest(out/"model.json.gz")
    (out/"coverage.json").write_text(json.dumps(change, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(change, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ["folder", "verified", "out"]:
        parser.add_argument("--"+field, type=Path, required=True)
    select(**vars(parser.parse_args()))
