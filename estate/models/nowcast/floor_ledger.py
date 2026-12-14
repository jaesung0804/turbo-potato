"""Manual, write-once forecast ledger. Monthly feature dates and actual seal time differ.

Use only floors observed for that exact unit type in the eligible, dated history.
A mid-month seal is for subsequent contracts only. Never backdate a ledger.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from estate.models.nowcast.regional_v2.features import monthly_features, save_parquet
from estate.models.nowcast.v1.model import load_transactions


SPEC = Path("metadata/nowcast_quantiles_2026.json")
KST = timezone(timedelta(hours=9))
LEDGER_FIELDS = ["gu", "key", "floor", "p10", "p50", "p90", "n90"]
INPUTS = ["key", "complex", "peer", "region", "gu", "dong", "area", "built",
          "floor", "date", "log_price", "price_oku", "day", "month", "year", "MNO", "SNO"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def artifact():
    spec = json.loads(SPEC.read_bytes())
    path = Path(spec["artifact"])
    if (digest(path) != spec["sha256"] or spec["quantiles"]["validation_passed"] is not True
            or spec["feature_engine"] != "array_equivalent_legacy_ties_v1"):
        raise ValueError("Use the validated, checksum-pinned v1 quantile weights")
    model = joblib.load(path)
    if model["trained_through"] != spec["trained_through"] or model["quantile_levels"] != [.1, .5, .9]:
        raise ValueError("Unexpected training window or quantiles")
    return model, spec


def cache_transactions(source, folder):
    info = json.loads(source.with_suffix(".manifest.json").read_bytes())
    if not info["complete"] or info["normalizer_version"] != 2 or digest(source) != info["sha256"]:
        raise ValueError("Invalid source")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "transactions.parquet"
    meta = folder / "inputs.json"
    if meta.exists():
        previous = json.loads(meta.read_bytes())
        if previous["source_sha256"] != info["sha256"] or digest(path) != previous["parquet_sha256"]:
            raise ValueError("Inputs changed, use another output directory")
        return pd.read_parquet(path)
    frame, quality = load_transactions(source)
    if quality["raw_rows"] != info["rows"] or quality["max_date"] > info["cutoff"]:
        raise ValueError("Unreconciled source counts or dates")
    d = frame[INPUTS].copy()
    del frame
    d["resolved"] = (d.MNO.str.fullmatch(r"산?[1-9][0-9]*")
                     & d.SNO.str.fullmatch(r"[0-9]*") & d.gu.str.fullmatch(r"(11|28|41)[0-9]{3}"))
    # A plain name/area string is never enough when two different districts use the same label.
    d["resolved"] &= d.groupby("key", sort=False).gu.transform("nunique").eq(1)
    save_parquet(d, path)
    meta.write_text(json.dumps(dict(quality, parquet_sha256=digest(path)), indent=2), "utf-8")
    print(quality, flush=True)
    return d


def predict_manwon(model, features):
    q = model["model"].predict_quantiles(features[model["columns"]])
    amounts = np.exp(q+features.anchor.to_numpy()[:, None])*features.area.to_numpy()[:, None]
    values = np.floor(amounts + .5)
    if not (np.isfinite(values).all() and (values > 0).all() and (np.diff(values, axis=1) >= 0).all()):
        raise ValueError("Invalid published quantiles")
    return values.astype("int64")


def templates(d, month, lag):
    origin = pd.Timestamp(month+"-01")
    cutoff = origin - pd.Timedelta(days=lag)
    hist = d.loc[d.date.le(cutoff) & d.resolved].copy()
    if hist.empty:
        raise ValueError("No verified history")
    floors = hist.loc[hist.floor.notna() & hist.floor.mod(1).eq(0) & hist.floor.ne(0),
                      ["gu", "key", "floor"]].drop_duplicates()
    floors["floor"] = floors.floor.astype(int)
    chosen = hist.sort_values("day", kind="stable").drop_duplicates("key", keep="last").copy()
    latest = hist.loc[hist.date.gt(cutoff-pd.Timedelta(days=365))].groupby("key").floor.median()
    chosen["floor"] = chosen.key.map(latest)
    chosen["date"], chosen["month"], chosen["year"] = origin, month, origin.year
    chosen["day"] = int(origin.to_datetime64().astype("datetime64[D]").astype(int))
    chosen["log_price"] = chosen["price_oku"] = np.nan
    return hist, chosen, floors


def build(d, month, model, spec, folder):
    if (month[:4] != spec["prediction_year"] or month < spec["available_from_month"]
            or int(month[5:]) < 3 or pd.Timestamp(month+"-01") <= pd.Timestamp(spec["trained_through"])):
        raise ValueError("Unsupported month; do not extrapolate a new model year")
    lag = spec["assumed_reporting_lag_days"]
    hist, chosen, floors = templates(d, month, lag)
    print("Templates", len(chosen), "observed unit floors", len(floors), flush=True)
    block = monthly_features(pd.concat([hist, chosen], ignore_index=True), month, month,
                             policy=False, uniform_lag=lag, legacy_order=True)
    if block.key.duplicated().any() or len(block) != len(chosen) or block.actual.notna().any():
        raise ValueError("Unexpected prediction labels or templates")
    features = block.loc[block.anchor.notna()].copy()
    features[["p10", "p50", "p90"]] = predict_manwon(model, features)
    keep = ["gu", "key", "floor", "p10", "p50", "p90", "n90", "last_age", "eff90", "active_days90"]
    save_parquet(features[keep], folder / "representative.parquet")
    # Recalculate only the three floor-dependent inputs. Every other input is as of the same cutoff.
    by_type = features.set_index("key", drop=False)
    pieces = []
    valid = floors.loc[floors.key.isin(by_type.index)].sort_values(["gu", "key", "floor"])
    for start in range(0, len(valid), 50000):
        part = valid.iloc[start:start+50000]
        f = by_type.loc[part.key].copy()
        history = f.floor - f.floor_delta
        f["floor"] = part.floor.to_numpy()
        f["floor_delta"] = f.floor - history
        f["low_floor"] = f.floor.le(2).astype(float)
        f[["p10", "p50", "p90"]] = predict_manwon(model, f)
        pieces.append(f[LEDGER_FIELDS].reset_index(drop=True))
        print("Predicted", start+len(f), flush=True)
    result = pd.concat(pieces, ignore_index=True)
    if result.duplicated(["gu", "key", "floor"]).any() or len(result) != len(valid):
        raise ValueError("Invalid floor identity")
    save_parquet(result, folder / "floors.parquet")
    return result, len(floors), len(features)


def seal(source, folder, month):
    folder.mkdir(parents=True, exist_ok=True)
    lock = folder/"ledger.json"
    if lock.exists():
        raise FileExistsError("This forecast vintage was sealed. Use a separate origin and folder.")
    model, spec = artifact()
    d = cache_transactions(source, folder)
    data = json.loads(source.with_suffix(".manifest.json").read_bytes())
    ledger, possible, representatives = build(d, month, model, spec, folder)
    origin = pd.Timestamp(month+"-01")
    cutoff = origin - pd.Timedelta(days=spec["assumed_reporting_lag_days"])
    # Use catalog-independent exact identities. No source contract amounts or private inputs are exported.
    rows = [[str(r.gu), r.key, int(r.floor), int(r.p10), int(r.p50), int(r.p90), int(r.n90)]
            for r in ledger.itertuples(index=False)]
    body = gzip.compress(json.dumps(dict(schema_version=1, fields=LEDGER_FIELDS, rows=rows),
                                    ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(),
                         compresslevel=6, mtime=0)
    with (folder/"floor-prices.json.gz").open("xb") as stream:
        stream.write(body)
    now = datetime.now(KST)
    first = max(origin.date(), now.date()+timedelta(days=1))
    end = (origin+pd.offsets.MonthEnd(0)).date()
    observed = datetime.fromisoformat(data["fetched_at"])
    if (observed > now or cutoff.date() > observed.astimezone(KST).date() or first > end):
        raise ValueError("No forward window or unobserved input cutoff")
    meta = dict(schema_version=1, origin=str(origin.date()), feature_cutoff=str(cutoff.date()),
                observed_at=data["fetched_at"], sealed_at_kst=now.isoformat(timespec="seconds"),
                evaluate_from=first.isoformat(), evaluate_through=end.isoformat(),
                forecast_kind="partial_month" if first > origin.date() else "month_start",
                source_sha256=data["sha256"], model_sha256=spec["sha256"],
                floor_sha256=sha256(body).hexdigest(), floor_bytes=len(body),
                floor_keys=len(rows), observed_floor_keys=possible, representatives=representatives,
                parquet_sha256=digest(folder/"floors.parquet"),
                representative_sha256=digest(folder/"representative.parquet"),
                regions={region: dict(floors=len(f), types=int(f.key.nunique()), districts=int(f.gu.nunique()))
                         for region, f in ledger.groupby(ledger.gu.str[:2])})
    with lock.open("x", encoding="utf-8") as stream:
        json.dump(meta, stream, ensure_ascii=False, indent=2)
    print(json.dumps(meta, ensure_ascii=False), flush=True)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--month", required=True)
    seal(**vars(parser.parse_args()))
