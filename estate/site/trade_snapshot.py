"""Aggregate a locally verified YTD snapshot to the approved 180-day public schema."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

from estate.data.collection.transactions import REGIONS
from estate.site.trade_release import REGION_CODES, digest, inventory, pack, require


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def parcel_of(row):
    """Refuse provisional, missing and zero parcels for exact-building links."""
    main = row["MNO"].strip()
    sub = row["SNO"].strip() or "0"
    if not re.fullmatch("산?[1-9][0-9]*", main) or not sub.isdigit():
        return None
    return main + ("-" + str(int(sub)) if int(sub) else "")


def increment(groups, row, day, cancelled):
    parcel = parcel_of(row)
    if not parcel:
        return False
    floor = int(row["FLR"]) if row["FLR"] else None
    area = float(row["ARCH_AREA"])
    fields = (row["STDG_NM"], row["BLDG_NM"], parcel, area, floor)
    item = groups[row["CGG_CD"]].setdefault(fields, dict(
        dong=fields[0], complex=fields[1], parcel=parcel, area_m2=area, floor=floor,
        reported_count=0, cancelled_count=0, latest_contract_date=None,
        min_price_manwon=None, max_price_manwon=None))
    if cancelled:
        item["cancelled_count"] += 1
    else:
        price = int(row["THING_AMT"])
        item["reported_count"] += 1
        item["latest_contract_date"] = max(item["latest_contract_date"] or day, day)
        item["min_price_manwon"] = min(item["min_price_manwon"] or price, price)
        item["max_price_manwon"] = max(item["max_price_manwon"] or price, price)
    return True


def write_districts(folder, groups, sid, region):
    districts = []
    prefix = REGION_CODES[region]
    for code, entry in sorted(REGIONS.items()):
        if code[:2] != prefix:
            continue
        rows = sorted(groups.get(code, {}).values(),
                      key=lambda r: (r["latest_contract_date"] or "", r["dong"], r["complex"],
                                     r["area_m2"], r["floor"] or 0), reverse=True)
        shards = []
        for i in range(0, len(rows), 1200):
            subset = rows[i:i+1200]
            raw = encode(dict(schema_version=1, snapshot_id=sid, region_id=region,
                              district_id=code, rows=subset))
            name = f"shards/{sid}/{code}-180d-{i//1200}.json"
            target = folder/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            shards.append(dict(path=name, rows=len(subset), bytes=len(raw), sha256=digest(raw)))
        districts.append(dict(id=code, label=entry.sgg, shards=shards))
    return districts


def build(source, previous, folder):
    meta = json.loads(source.with_suffix(".manifest.json").read_bytes())
    require(meta["complete"] and sha256(source.read_bytes()).hexdigest() == meta["sha256"],
            "Verify the local source before aggregating")
    prior = json.loads(previous.read_bytes())
    inventory(prior)
    current = meta["provincial_receipts"]
    cutoff = meta["cutoff"]
    last = max(item["maximum_contract_date"] for item in current.values())
    first = (date.fromisoformat(last) - timedelta(days=179)).isoformat()
    sid = "molit-" + cutoff.replace("-", "") + "-" + meta["sha256"][:12]
    require(first[:4] == cutoff[:4] == prior["period"]["start"][:4] and
            prior["period"]["end"] < cutoff, "YTD coverage or previous date mismatch")
    groups, totals = defaultdict(dict), defaultdict(Counter)
    months, marked = defaultdict(Counter), defaultdict(Counter)
    old_last = prior["max_contract_date"]
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if not row["CTRT_DAY"].startswith(cutoff[:4]):
                continue
            day = date.fromisoformat(row["CTRT_DAY"]).isoformat()
            require(day <= last, "Contract outside receipt")
            prefix = row["CGG_CD"][:2]
            c = totals[prefix]
            cancelled = row["RTRCN_DAY"].strip() not in ("", "-", "--")
            months[prefix][day[:7]] += 1
            marked[prefix][day[:7]] += int(cancelled)
            if day <= old_last:
                c["old_window"] += 1
                c["old_cancelled"] += int(cancelled)
            if day >= first:
                c["window"] += 1
                if not increment(groups, row, day, cancelled):
                    c["unassigned"] += 1
    regions = []
    for old in prior["regions"]:
        key = old["id"]
        prefix = REGION_CODES[key]
        r, c = current[key.lower()], totals[prefix]
        require(sum(months[prefix].values()) == r["row_count"] and
                sum(marked[prefix].values()) == r["cancellation_marked_rows"], "Provincial totals differ")
        districts = write_districts(folder, groups, sid, key)
        summary_rows = sum(s["rows"] for d in districts for s in d["shards"])
        regions.append(dict(id=key, label=old["label"], source=prior["source"], status="complete",
            observed_at=r["downloaded_at"], max_contract_date=r["maximum_contract_date"],
            expected_partitions=1, successful_partitions=1, missing_partitions=[],
            row_count=r["row_count"], cancelled_count=r["cancellation_marked_rows"],
            comparison=dict(period_start=prior["period"]["start"], period_end=old_last,
                            old_count=old["row_count"], new_count=c["old_window"],
                            net_change=c["old_window"]-old["row_count"],
                            old_cancelled=old["cancelled_count"], new_cancelled=c["old_cancelled"],
                            confirmed_corrections=None, previous_snapshot=prior["snapshot_id"]),
            monthly_count=months[prefix], monthly_cancelled=marked[prefix], districts=districts,
            summary_rows=summary_rows, window_transactions=c["window"],
            unassigned_window_transactions=c["unassigned"]))
    before, after = [sum(r["row_count"] for r in data) for data in (prior["regions"], regions)]
    c0, c1 = [sum(r["cancelled_count"] for r in data) for data in (prior["regions"], regions)]
    manifest = dict(schema_version=1, snapshot_id=sid, observed_at=meta["fetched_at"],
                    max_contract_date=last, source=prior["source"],
                    period=dict(start=cutoff[:4]+"-01-01", end=cutoff),
                    provisional_month=cutoff[:7], regions=regions,
                    detail_period=dict(start=first, end=last, days=180),
                    detail_kind="complex_exact_area_floor_aggregate",
                    detail_missing_parcel_policy=prior["detail_missing_parcel_policy"],
                    detail_price_basis=prior["detail_price_basis"],
                    published_year_comparison=dict(old_as_of=old_last, old_count=before,
                        new_count=after, net_change=after-before, old_cancelled=c0, new_cancelled=c1,
                        net_cancelled_change=c1-c0, confirmed_corrections=None))
    (folder/"manifest.json").write_bytes(encode(manifest))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("source", "previous", "out"):
        parser.add_argument("--"+k, type=Path, required=True)
    parser.add_argument("--version", type=int, default=1)
    args = parser.parse_args()
    out = args.out
    folder = out / "display"
    folder.mkdir(parents=True)
    manifest = build(args.source, args.previous, folder)
    ymd = manifest["period"]["end"].replace("-", "")
    print(manifest["published_year_comparison"])
    print(pack(folder, out/f"trades-{ymd}.zip", out/"trade_release.json",
               f"estate-trades-{ymd}-v{args.version}"))
