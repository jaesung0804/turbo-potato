"""Re-run seven frozen v2 origins and simple comparators on both lag assumptions.

The 2026-12-01 rankings are read from the original verified edition. Historical
fits never use the outcome of the decision being evaluated.
"""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path

from lightgbm import LGBMRegressor
import numpy as np
import pandas as pd

from estate.models.potential.v1.experiment import CASES, COLS
from estate.models.potential.v2.horizons import finite
from estate.research.price.followup import rates

DATES = [str(t.date()) for t in pd.date_range("2021-07-01","2024-07-01",freq="6MS")]
LAGS = ["historical_policy","uniform61"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summarize(f):
    observed = f[f.target.notna()]
    by_building = observed.groupby("complex").target.median()
    excess = 100*np.expm1(by_building.median()) if len(by_building) >= 20 else None
    result = rates(len(f), observed.target.to_list())
    # Preserve counts for small groups but withhold point estimates for comparison headlines.
    if len(by_building)<20:
        result["median_excess_pct"] = None
    return dict(result, observed_complexes=len(by_building), balanced_excess_pct=excess)


def one(frame, origin):
    train = frame[(frame.label_available <= origin) & frame.target.notna() & ~frame.complex.isin(CASES)]
    test = frame[frame.origin.eq(origin)].copy()
    if (len(train)<500 or train.origin.nunique()<3 or test.empty or train.origin.max()>=origin
            or test.key.duplicated().any() or test.entry_n.min()<3 or not test.horizon_months.eq(24).all()):
        raise ValueError("Evaluation scope changed")
    regressor = LGBMRegressor(objective="regression_l1", n_estimators=120, num_leaves=7,
                              min_child_samples=100, reg_lambda=20, learning_rate=.04, n_jobs=3,
                              verbosity=-1, random_state=20260908)
    regressor.fit(train[COLS], train.target)
    test["v2"] = regressor.predict(test[COLS])
    test["low_relative_price"] = -test.relative_level
    test["volume"] = test.n180
    measured = test[test.target.notna()]
    count = len(test)//10
    scores = {}
    for method in ["v2","low_relative_price","volume"]:
        if test[method].isna().any():
            raise ValueError("Missing a baseline prediction")
        selected = test.sort_values([method,"key"],ascending=[False,True]).head(count)
        scores[method] = dict(summarize(selected),spearman=measured[method].corr(measured.target,method="spearman"))
    selected = test.sort_values(["v2","key"],ascending=[False,True]).head(count)
    result = dict(origin=origin, eligible=len(test), observed=len(measured),
                  training_n=len(train), last_label=train.label_available.max(),
                  v2_mae_log=float((measured.v2-measured.target).abs().mean()),
                  zero_mae_log=float(measured.target.abs().mean()), methods=scores)
    return result, selected.set_index("key")


def stability(a,b):
    both = a.index.intersection(b.index)
    return dict(primary=len(a), alternate=len(b), overlap=len(both), retained_pct=100*len(both)/len(a),
                both_primary=summarize(a.loc[both]),both_alternate=summarize(b.loc[both]),
                primary_only=summarize(a.loc[a.index.difference(b.index)]),
                alternate_only=summarize(b.loc[b.index.difference(a.index)]))


def live_groups(payload):
    rows = payload["rows"]
    if payload["origin"]!="2026-12-01" or payload["new_cohort_observed_outcomes"] != 0:
        raise ValueError("Use the original December research cohort")
    k, alternate = len(rows)//10, payload["lag_sensitivity"]["cohort_size"]//10
    top = rows[:k]
    common = sum(1 for r in top if r["lag_sensitivity"]["both_top_decile"])
    excluded = sum(1 for r in top if not r["lag_sensitivity"]["alternate_eligible"])
    if common != sum(1 for r in top if (r["lag_sensitivity"].get("alternate_rank") or alternate+1)<=alternate):
        raise ValueError("Cross-lag rank mismatch")
    return dict(origin=payload["origin"], feature_cutoff=payload["feature_cutoff"],
                alternate_cutoff=payload["lag_sensitivity"]["feature_cutoff"],
                cohort=len(rows), alternate_cohort=payload["lag_sensitivity"]["cohort_size"],
                top=k,alternate_top=alternate,both=common, primary_only=k-common,
                alternate_only=alternate-common, not_top=k-common-excluded, ineligible=excluded,
                retained_pct=100*common/k,outcome_start=payload["outcome_start"],
                outcome_end=payload["outcome_end"],label_maturity=payload["label_maturity"],
                alternate_maturity=str((pd.Timestamp(payload["outcome_end"])+pd.Timedelta(days=61)).date()),
                observed=0,hit_pct=None)


def run(cache, public, saved, out):
    metadata = json.loads((cache/"training/manifest.json").read_bytes())
    if (digest(cache/"features/manifest.json")!=metadata["feature_manifest_sha256"]
            or metadata["features"]!=COLS):
        raise ValueError("Training archive mismatch")
    payload = json.loads(gzip.decompress(public.read_bytes()))
    ref = json.loads(saved.read_bytes())["rank"]
    if digest(public)!=ref["sha256"] or ref["model_sha256"]!=payload["fixed_model_sha256"]:
        raise ValueError("Wrong publication")
    results, top, inputs = {}, {}, {}
    for regime in LAGS:
        source = cache/"features"/f"features_{regime}.parquet"
        inputs[regime] = digest(source)
        frame = pd.read_parquet(source)
        manifest = metadata["regimes"][regime]["files"]
        if (not all(digest(cache/"training"/item["path"]) == item["sha256"] for item in manifest)
                or manifest[0]["sha256"] != ref["model_sha256"][regime]):
            raise ValueError("Wrong saved weights or training data")
        # Verify the labelled subset, and keep unlabelled units for the selection denominator.
        known = frame[(frame.label_available<=metadata["origin"]) & frame.target.notna() & ~frame.complex.isin(CASES)]
        trained = pd.read_parquet(cache/"training"/manifest[1]["path"])
        pd.testing.assert_frame_equal(known.reset_index(drop=True),trained.reset_index(drop=True),check_dtype=False)
        if not frame.availability_regime.eq(regime).all() or not frame.gu.str.match(r"^(?:11\d{3}|41210)$").all():
            raise ValueError("Outside potential scope")
        evaluated = [one(frame, o) for o in DATES]
        top[regime] = [r[1] for r in evaluated]
        by_date = [r[0] for r in evaluated]
        def avg(key):
            vals = [key(row) for row in by_date]
            available = [x for x in vals if x is not None and np.isfinite(x)]
            return float(np.mean(available)) if available else None
        means = {name:dict(spearman=avg(lambda r:r["methods"][name]["spearman"]),
                           observation_pct=avg(lambda r:r["methods"][name]["observation_pct"]),
                           hit_pct=avg(lambda r:r["methods"][name]["hit_pct"]))
                 for name in ("v2","low_relative_price","volume")}
        results[regime] = dict(by_date=by_date, epoch_means=means,
                               v2_mae_log=avg(lambda r:r["v2_mae_log"]),
                               zero_mae_log=avg(lambda r:r["zero_mae_log"]))
        print(regime, means, flush=True)
    cross = [dict(origin=date,**stability(a,b)) for date,a,b in zip(DATES,*[top[r] for r in LAGS])]
    result = finite(dict(kind="historical_reused_walk_forward", years=DATES, inputs=inputs,
                         publication_sha256=digest(public), current=live_groups(payload),
                         results=results, lag_comparison=cross))
    out.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2),"utf-8")
    print(result["current"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["cache","public","saved","out"]:
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
