"""Manual follow-up of immutable selections; no imputation of unobserved sales."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
import json
import math
from pathlib import Path
from statistics import median

import pandas as pd

from estate.models.nowcast.floor_ledger import KST, digest
from estate.models.nowcast.interval_audit import compare


def rates(selected, outcomes):
    observed = len(outcomes)
    hits = sum(value > 0 for value in outcomes)
    if observed > selected or not all(math.isfinite(x) for x in outcomes):
        raise ValueError("Outcomes must be finite and cannot outnumber selected rows")
    return dict(selected=selected, observed=observed, missing=selected-observed,
                hits=hits if observed else None,
                observation_pct=round(100*observed/selected, 3) if selected else None,
                hit_pct=round(100*hits/observed, 3) if observed else None,
                median_excess_pct=round(100*math.expm1(median(outcomes)), 4) if observed else None)


def identity(gu, key, width):
    building, area = key.rsplit(" | ", 1)
    if not area.endswith("㎡") or Decimal(area[:-1]) <= 0:
        raise ValueError("Missing exact area")
    return (gu, int(Decimal(area[:-1])//width)), building


def horizon(cohort, d, as_of, months, lag=31):
    if months not in cohort["horizons"] or lag not in (31, 61):
        raise ValueError("Use a declared horizon and reporting assumption")
    decision = pd.Timestamp(cohort["selection_day"])
    end = decision + pd.DateOffset(months=months)
    start = max(decision + pd.Timedelta(days=1), end-pd.Timedelta(days=cohort["window_days"]-1))
    mature = end + pd.Timedelta(days=lag)
    pool = {(gu,k): price for gu,k,price,_ in cohort["pool"]}
    chosen = [tuple(r) for r in cohort["chosen"]]
    if (len(pool) != len(cohort["pool"]) or len(chosen) != len(set(chosen)) or
            not set(chosen) <= pool.keys() or any(p<=0 for p in pool.values())):
        raise ValueError("Mismatched or repeated selection identities")
    base = dict(months=months, start=str(start.date()), end=str(end.date()), lag_days=lag,
                earliest_review=str(mature.date()), as_of=as_of)
    if pd.Timestamp(as_of) < mature:
        return dict(base, status="not_mature", **rates(len(chosen), []),
                    reasons={"not_mature":len(chosen)})
    eligible = d[d.resolved & d.date.between(start, end)]
    exits = eligible.groupby(["gu","key"]).price_oku.agg(["median","count"])
    growth = {}
    peers = defaultdict(lambda: defaultdict(list))
    for p, row in exits.iterrows():
        if p not in pool or row["count"] < cohort["min_transactions"]:
            continue
        group, name = identity(*p, cohort["peer_area_m2"])
        growth[p] = math.log(row["median"]*10000/pool[p])
        peers[group][name].append(growth[p])
    reasons, observed = Counter(), []
    for k in chosen:
        if k not in growth:
            reasons["insufficient_sales"] += 1
            continue
        group, name = identity(*k, cohort["peer_area_m2"])
        others = [median(values) for building, values in peers[group].items() if building != name]
        if len(others) < cohort["min_other_complexes"]:
            reasons["insufficient_peers"] += 1
            continue
        observed.append(growth[k]-median(others))
    return dict(base, status="reviewable", **rates(len(chosen), observed), reasons=dict(reasons))


def evaluate_prices(cohort, d, as_of):
    if pd.Timestamp(as_of) < pd.Timestamp(cohort["selection_day"]):
        raise ValueError("Observation predates selection")
    return [horizon(cohort, d, as_of, h, lag) for lag in (31,61) for h in cohort["horizons"]]


def evaluate_floors(ledger, prices, d, as_of, cfg, representatives=None):
    """Count all eligible contracts, including those that fail an identity or floor join."""
    sealed = datetime.fromisoformat(ledger["sealed_at_kst"])
    start, end = pd.Timestamp(ledger["evaluate_from"]), pd.Timestamp(ledger["evaluate_through"])
    if sealed.tzinfo is None or start.date() <= sealed.astimezone(KST).date() or start > end:
        raise ValueError("No backdating of a sealed ledger")
    if prices.duplicated(["gu","key","floor"]).any() or len(prices) != ledger["floor_keys"]:
        raise ValueError("Forecast inventory changed")
    maturity = end + pd.Timedelta(days=31)
    status = "not_started" if pd.Timestamp(as_of)<start else (
        "provisional" if pd.Timestamp(as_of)<maturity else "reviewable")
    frame = d.loc[d.date.between(start, min(end, pd.Timestamp(as_of)))].copy()
    merged = frame.loc[frame.resolved].merge(prices, on=["gu","key","floor"], how="left", validate="many_to_one")
    scored = merged[merged.p50.notna()].copy()
    scored["actual"] = (scored.price_oku*10000).round().astype(int)
    scored["month"] = ledger["origin"][:7]
    scored["match_group"] = "all_floors"
    if representatives is not None:
        scored = scored.merge(representatives[["gu","key","floor"]].rename(columns={"floor":"ref_floor"}),
                              on=["gu","key"], how="left", validate="many_to_one")
        scored["match_group"] = scored.floor.eq(scored.ref_floor).map({True:"representative", False:"additional"})
    missing = merged[merged.p50.isna()]
    known = pd.MultiIndex.from_frame(missing[["gu","key"]]).isin(pd.MultiIndex.from_frame(prices[["gu","key"]]))
    reasons = dict(unresolved=int((~frame.resolved).sum()), no_prior_type=int((~known).sum()),
                   floor_unseen=int(known.sum()))
    if len(scored) + sum(reasons.values()) != len(frame):
        raise ValueError("Unmatched reason accounting failed")
    return dict(status=status, first_review=str(maturity.date()), eligible=len(frame), matched=len(scored),
                match_pct=round(100*len(scored)/len(frame), 3) if len(frame) else None,
                reasons=reasons, comparison=compare(scored,cfg) if len(scored) else None)


def follow(source, cohort_path, ledger_folder, calibration_path, receipt_path, out, previous_source=None):
    receipt = json.loads(receipt_path.read_bytes())
    source_info = json.loads(source.with_suffix(".manifest.json").read_bytes())
    if not source_info["complete"] or digest(source)!=source_info["sha256"]:
        raise ValueError("Require a complete, verified local snapshot")
    if digest(cohort_path)!=receipt["selection_sha256"] or digest(calibration_path)!=receipt["audit_sha256"]:
        raise ValueError("Use the originally locked cohort and correction factors")
    meta = json.loads((ledger_folder/"ledger.json").read_bytes())
    if (digest(ledger_folder/"ledger.json")!=receipt["ledger_sha256"] or
            digest(ledger_folder/"floors.parquet")!=meta["parquet_sha256"] or
            digest(ledger_folder/"representative.parquet")!=meta["representative_sha256"]):
        raise ValueError("Forecast ledger does not match the sealed vintage")
    from estate.models.nowcast.floor_ledger import cache_transactions
    cohort = json.loads(cohort_path.read_bytes())
    as_of = source_info["cutoff"]
    observed = datetime.fromisoformat(source_info["fetched_at"])
    if (observed.tzinfo is None or observed > datetime.now(KST) or
            observed.astimezone(KST).date().isoformat() < as_of):
        raise ValueError("Cannot report from a future observation")
    cache = ledger_folder if meta["source_sha256"] == source_info["sha256"] else (
        out.parent / ("followup-"+source_info["sha256"][:16]))
    frame = cache_transactions(source, cache)
    calibration = json.loads(calibration_path.read_bytes())["calibrated"]
    report = dict(as_of=as_of, source_sha256=source_info["sha256"],
                  cohort=receipt["selection_sha256"], evaluated_at_kst=datetime.now(KST).isoformat(),
                  tracking=evaluate_prices(cohort, frame, as_of),
                  forecasts=evaluate_floors(meta,pd.read_parquet(ledger_folder/"floors.parquet"),
                                            frame,as_of,calibration,
                                            pd.read_parquet(ledger_folder/"representative.parquet")))
    # Cancellations cannot be inferred from differences in counts between vintages.
    cancellations = pd.read_csv(source, usecols=["CTRT_DAY","RTRCN_DAY"], dtype=str, keep_default_na=False)
    days = pd.to_datetime(cancellations.CTRT_DAY, format="%Y%m%d")
    mark = ~cancellations.RTRCN_DAY.str.strip().isin(["","-","--"])
    report["forecasts"]["cancelled_in_vintage"] = int((mark & days.between(meta["evaluate_from"],
                                                                          meta["evaluate_through"])).sum())
    if previous_source is not None:
        from estate.research.price.cancellation_audit import compare_versions
        report["forecasts"]["cancellation_review"] = compare_versions(
            previous_source, source, meta["evaluate_from"], meta["evaluate_through"])
    with out.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["source","cohort_path","ledger_folder","calibration_path","receipt_path","out"]:
        parser.add_argument("--"+name.replace("_","-"), type=Path, required=True)
    parser.add_argument("--previous-source", type=Path)
    follow(**vars(parser.parse_args()))
