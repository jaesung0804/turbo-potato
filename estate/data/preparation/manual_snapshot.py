"""Offline, additive release from an intact local baseline and three verified YTD exports.

The 2026 download replaces the whole calendar year, not the history before it.
No network calls, backend writes, imputed reports or mutable production caches.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from estate.data.collection.molit_api import DASHBOARD_FIELDNAMES
from estate.data.collection.molit_csv import (
    ExportRequest, REGIONS as PROVINCES, ORIGIN, PAGE_PATH, _verify_cached, iter_csv_records,
)
from estate.data.collection.transactions import REGIONS, month_range
from estate.data.preparation.refresh_public_csv import AddressRegistry, normalize_export_row, verify_baseline

KST = timezone(timedelta(hours=9))
FILENAME = "capital_area_apt_trade_transactions.csv"


def checked_exports(folder, cutoff):
    receipt = json.loads((folder / "manifest.json").read_bytes())
    expected = [ExportRequest(name, "sale", cutoff.replace(month=1, day=1), cutoff)
                for name in PROVINCES]
    if (receipt["status"] != "complete" or receipt["source"] != ORIGIN + PAGE_PATH
            or receipt["data_cutoff"] != cutoff.isoformat()
            or set(receipt["entries"]) != {r.key for r in expected}):
        raise ValueError("A complete year-to-date three-region sale snapshot is required")
    sources = {}
    for req in expected:
        item = receipt["entries"][req.key]
        stamp = datetime.fromisoformat(item["downloaded_at"])
        if (item["status"] != "complete" or not item["row_count"]
                or item["row_count"] != item["expected_count"]
                or stamp.tzinfo is None or stamp.astimezone(KST).date() < cutoff):
            raise ValueError("Incomplete or inconsistent provincial receipt")
        _verify_cached(folder, req, item)
        sources[req.region] = item
    return sources


def assemble(baseline, exports, cutoff, out):
    if out.exists():
        raise FileExistsError("Use a new snapshot directory")
    history = verify_baseline(baseline)
    first = f"{cutoff.year}01"
    if history["end"] < str(cutoff.year-1) + "12" or history["start"] >= first:
        raise ValueError("Historical baseline leaves a gap")
    sources = checked_exports(exports, cutoff)
    registry = AddressRegistry()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp) / "verified"
        stage.mkdir()
        dest = stage / FILENAME
        old, kept = 0, 0
        with dest.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=DASHBOARD_FIELDNAMES)
            writer.writeheader()
            with (baseline / "data" / FILENAME).open(encoding="utf-8-sig", newline="") as original:
                for row in csv.DictReader(original):
                    old += 1
                    if row["CTRT_DAY"][:6] < first:
                        writer.writerow(row)
                        kept += 1
            if old != history["rows"]:
                raise ValueError("Historical source count changed")
            for name, src in sources.items():
                info = dict(src["query"], source_id=src["file"], sido=PROVINCES[name],
                            sha256=src["raw_sha256"], observed_at=src["downloaded_at"])
                raw = gzip.decompress((exports / src["file"]).read_bytes())
                if sha256(raw).hexdigest() != src["raw_sha256"]:
                    raise ValueError("Export changed after initial verification")
                count = 0
                for count, record in enumerate(iter_csv_records(raw), 1):
                    row, issue = normalize_export_row(record, info, count, registry)
                    if issue or row["CGG_CD"] not in REGIONS or REGIONS[row["CGG_CD"]].sido != PROVINCES[name]:
                        raise ValueError(f"{name} row {count} cannot be reconciled: {issue}")
                    writer.writerow(row)
                if count != src["row_count"]:
                    raise ValueError("Source count mismatch")
        end = cutoff.strftime("%Y%m")
        meta = dict(schema_version=1, normalizer_version=2, complete=True, start=history["start"],
                    end=end, region_count=len(REGIONS),
                    partition_count=len(month_range(history["start"], end))*len(REGIONS),
                    sha256=sha256(dest.read_bytes()).hexdigest(),
                    rows=kept+sum(s["row_count"] for s in sources.values()),
                    source=ORIGIN+PAGE_PATH, refresh_method="verified_local_history_and_official_ytd",
                    refreshed_contract_months=month_range(first, end),
                    fetched_at=max(s["downloaded_at"] for s in sources.values()),
                    history_sha256=history["sha256"], history_rows=kept, cutoff=cutoff.isoformat(),
                    provincial_receipts={name: {k: r[k] for k in (
                        "query", "expected_count", "row_count", "cancellation_marked_rows",
                        "maximum_contract_date", "downloaded_at", "raw_sha256", "gzip_sha256")}
                        for name, r in sources.items()})
        dest.with_suffix(".manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        # A Windows scanner may hold the staged directory open. Publish the
        # checksum receipt last so an interrupted file copy cannot look complete.
        out.mkdir()
        shutil.copyfile(dest, out/FILENAME)
        if sha256((out/FILENAME).read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("Copied file hash mismatch")
        shutil.copyfile(dest.with_suffix(".manifest.json"), (out/FILENAME).with_suffix(".manifest.json"))
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("baseline", "exports", "out"):
        parser.add_argument("--"+field, type=Path, required=True)
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    print(json.dumps(assemble(**vars(args)), ensure_ascii=False))
