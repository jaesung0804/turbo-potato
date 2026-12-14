"""Chronological tail calibration and exact-floor coverage on a later, corrected vintage.

July/August are fitting data. October/November and provisional December are
retrospective diagnostics only. No promotion or change to a released median.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from estate.models.nowcast.floor_ledger import (
    artifact, digest, monthly_features, predict_manwon, save_parquet, templates,
)

AXES = ["region_id", "band", "history"]
JOINS = ["gu", "key", "floor"]
CALIBRATION_MONTHS = ("2026-07", "2026-08")
REPLAY_MONTHS = ("2026-10", "2026-11", "2026-12")


def strata(f):
    d = f.copy()
    d["region_id"] = d.gu.str[:2]
    d["band"] = np.select([d.p50 < 60000, d.p50 < 90000, d.p50 < 120000],
                          ["lt6", "6to9", "9to12"], default="ge12")
    d["history"] = np.select([d.n90.eq(0), d.n90.lt(3)], ["zero", "1to2"], default="3plus")
    return d


def tails(d):
    if (d[["actual", "p10", "p50", "p90"]] <= 0).any().any():
        raise ValueError("Positive prices required; never discard by observed price")
    return [float(np.quantile(np.log(d.actual/d[col]), p))
            for col, p in [("p10", .10), ("p90", .90)]]


def fit(d):
    if set(d.month) != set(CALIBRATION_MONTHS):
        raise ValueError("Fit only the declared July and August calibration months")
    result = {"months": list(CALIBRATION_MONTHS), "n": len(d), "minimum_n": 100,
              "shrinkage_n": 100, "global": tails(d), "cells": {}}
    d = strata(d)
    for cols in [AXES[:1], AXES[:2], AXES]:
        for key, group in d.groupby(cols, sort=True):
            path = "/".join(key if isinstance(key, tuple) else [key])
            parent = result["cells"].get(path.rpartition("/")[0], {}).get("offset", result["global"])
            n = len(group)
            weight = n/(n+result["shrinkage_n"]) if n >= result["minimum_n"] else 0
            offset = [(1-weight)*b+weight*a for a,b in zip(tails(group), parent)]
            result["cells"][path] = {"n": n, "offset": offset, "weight": weight}
    return result


def calibrate(d, calibration):
    for m in d.month.unique():
        if pd.Timestamp(str(m)+"-01") - pd.Timedelta(days=31) < pd.Period(max(calibration["months"])).end_time.normalize():
            raise ValueError("Calibration labels would not have been available")
    f = strata(d)
    for key, idx in f.groupby(AXES, sort=False).groups.items():
        path = "/".join(key)
        while path and path not in calibration["cells"]:
            path = path.rpartition("/")[0]
        lo, hi = calibration["cells"][path]["offset"] if path else calibration["global"]
        block = f.loc[idx]
        f.loc[idx, "p10"] = np.minimum(block.p50, np.floor(block.p10*math.exp(lo)+.5)).astype(int)
        f.loc[idx, "p90"] = np.maximum(block.p50, np.floor(block.p90*math.exp(hi)+.5)).astype(int)
    return f


def metrics(d):
    if not len(d):
        return {"n": 0, "mae": None, "below": None, "above": None, "coverage": None,
                "width": None, "u_median": None, "pinball": None}
    q = d[["p10","p50","p90"]].to_numpy(float)
    y = d.actual.to_numpy(float)[:, None]
    if not np.isfinite(q).all() or not np.isfinite(y).all() or (np.diff(q, axis=1)<0).any():
        raise ValueError("Invalid evaluation rows")
    levels = np.array([.1, .5, .9])
    err = y-q
    loss = np.maximum(levels*err, (levels-1)*err).mean(axis=0)
    return dict(n=len(d), mae=round(float(np.abs(err[:,1]).mean()), 3),
                below=round(100*float((err[:,0]<0).mean()), 4),
                above=round(100*float((err[:,2]>0).mean()), 4),
                coverage=round(100*float(((err[:,0]>=0)&(err[:,2]<=0)).mean()), 4),
                width=round(float((q[:,2]-q[:,0]).mean()), 3),
                u_median=round(float(np.median((q[:,2]-q[:,0])/q[:,1])), 6),
                pinball=[round(float(x), 3) for x in loss])


def compare(d, calibration):
    d = strata(d.reset_index(drop=True))
    updated = calibrate(d, calibration)
    if not np.array_equal(updated.p50, d.p50):
        raise ValueError("Unexpected median shift")
    def result(group):
        return {"base": metrics(group), "candidate": metrics(updated.loc[group.index])}
    output = {"all": result(d)}
    for field in AXES+["month", "match_group"]:
        for key, group in d.groupby(field):
            output[field+"/"+key] = result(group)
    for key, group in d.groupby(AXES):
        output["cell/"+"/".join(key)] = result(group)
    return output


def monthly_replay(d, month, model, spec):
    lag = spec["assumed_reporting_lag_days"]
    target = d.loc[d.month.eq(month), JOINS+["price_oku", "resolved", "date"]].copy()
    target["actual"] = np.floor(target.price_oku*10000+.5).astype(int)
    target["month"] = month
    hist, chosen, seen = templates(d, month, lag)
    exact = target.loc[target.resolved].merge(seen, on=JOINS, how="inner", validate="many_to_one")
    # The keys limit computation only. No future transaction values, floor grids
    # or labels enter past features. Historical pools remain unchanged.
    prior_keys = set(chosen.key)
    chosen = chosen[chosen.key.isin(exact.key)]
    f = monthly_features(pd.concat([hist, chosen], ignore_index=True), month, month,
                         policy=False, uniform_lag=lag, legacy_order=True)
    f = f.loc[f.anchor.notna()].copy()
    f["hist90"] = f.floor - f.floor_delta
    f.rename(columns={"floor": "reference_floor"}, inplace=True)
    pred = exact.merge(f.drop(columns=["actual", "price_oku", "month"]), on=["gu", "key"],
                       how="inner", validate="many_to_one")
    pred["floor_delta"] = pred.floor-pred.hist90
    pred["low_floor"] = pred.floor.le(2).astype(float)
    pred[["p10", "p50", "p90"]] = predict_manwon(model, pred)
    pred["match_group"] = np.where(pred.floor.eq(pred.reference_floor), "representative", "additional")
    rows = {}
    for region in ["11", "41", "28"]:
        all_rows = target[target.gu.str.startswith(region)]
        valid = all_rows[all_rows.resolved]
        known = valid[valid.key.isin(prior_keys)]
        floors = exact[exact.gu.str.startswith(region)]
        observed = pred[pred.gu.str.startswith(region)]
        reasons = dict(unresolved=len(all_rows)-len(valid), no_prior_type=len(valid)-len(known),
                       floor_unseen=len(known)-len(floors), no_anchor=len(floors)-len(observed))
        if len(observed)+sum(reasons.values()) != len(all_rows) or min(reasons.values()) < 0:
            raise ValueError("Unmatched count did not reconcile")
        rows[region] = dict(eligible=len(all_rows), matched=len(observed), reasons=reasons,
                            representative=metrics(observed[observed.match_group.eq("representative")]),
                            additional=metrics(observed[observed.match_group.eq("additional")]),
                            all=metrics(observed))
    return pred[JOINS+["month","actual","p10","p50","p90","n90","match_group"]], rows


def run(folder, out):
    out.mkdir(parents=True, exist_ok=True)
    inputs = json.loads((folder/"inputs.json").read_bytes())
    if digest(folder/"transactions.parquet") != inputs["parquet_sha256"]:
        raise ValueError("Invalid checked transaction cache")
    model, spec = artifact()
    d = pd.read_parquet(folder/"transactions.parquet")
    coverage, tables = {}, {}
    for month in CALIBRATION_MONTHS+REPLAY_MONTHS:
        table, log = out/f"{month}.parquet", out/f"{month}.json"
        if log.exists():
            meta = json.loads(log.read_bytes())
            if (meta["input"] != inputs["parquet_sha256"] or meta["weights"] != spec["sha256"]
                    or meta["parquet"] != digest(table) or meta["algorithm"] != digest(Path(__file__))):
                raise ValueError("Replay cache belongs to different inputs")
            f, summary = pd.read_parquet(table), meta["summary"]
        else:
            f, summary = monthly_replay(d, month, model, spec)
            save_parquet(f, table)
            meta = dict(input=inputs["parquet_sha256"], weights=spec["sha256"],
                        algorithm=digest(Path(__file__)), parquet=digest(table), summary=summary)
            log.write_text(json.dumps(meta, allow_nan=False, indent=2), "utf-8")
        tables[month] = f
        coverage[month] = summary
        print(month, len(f), "of", sum(v["eligible"] for v in summary.values()), flush=True)
    cfg = fit(pd.concat([tables[x] for x in CALIBRATION_MONTHS], ignore_index=True))
    evaluation = compare(pd.concat([tables[x] for x in REPLAY_MONTHS], ignore_index=True), cfg)
    result = dict(schema_version=1, kind="corrected_vintage_replay", source_sha256=inputs["source_sha256"],
                  model_sha256=spec["sha256"], calibrated=cfg, coverage=coverage, comparison=evaluation,
                  provisional=["2026-11","2026-12"], adopted=False)
    (out/"audit.json").write_text(json.dumps(result, allow_nan=False, indent=2), "utf-8")
    print(evaluation["all"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    run(**vars(parser.parse_args()))
