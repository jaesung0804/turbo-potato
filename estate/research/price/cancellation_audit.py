"""Compare two manually collected versions. Only publish aggregate transitions.

There is no persistent public transaction identifier. A change is attributed
only to an otherwise identical, single-row key in both releases. Ambiguous
duplicates and additions remain separate, even when the price is identical.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import pandas as pd

from estate.models.nowcast.floor_ledger import digest

FIELDS = ("CGG_CD", "STDG_NM", "MNO", "SNO", "BLDG_NM", "ARCH_AREA",
          "FLR", "CTRT_DAY", "THING_AMT", "DCLR_SE", "ARCH_YR")


def inventory(source, first, last):
    info = json.loads(source.with_suffix(".manifest.json").read_bytes())
    if (not info["complete"] or info["normalizer_version"] != 2 or digest(source) != info["sha256"]):
        raise ValueError("Use a complete, verified source")
    stamp = datetime.fromisoformat(info["fetched_at"])
    if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
        raise ValueError("Invalid collection timestamp")
    months = [m.strftime("%Y%m") for m in pd.period_range(first, last, freq="M")]
    if not months or not set(months).issubset(info["refreshed_contract_months"]):
        raise ValueError("Recollect the comparison window in both sources")
    start, stop = first.replace("-", ""), last.replace("-", "")
    active, cancelled, incomplete = Counter(), Counter(), Counter()
    with source.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if not set((*FIELDS,"RTRCN_DAY")) <= set(rows.fieldnames or ()):
            raise ValueError("The public fields have changed")
        total = 0
        for row in rows:
            total += 1
            if not start <= row["CTRT_DAY"] <= stop:
                continue
            marked = row["RTRCN_DAY"].strip() not in ("", "-", "--")
            if (not re.fullmatch(r"산?[1-9]\d*", row["MNO"]) or not re.fullmatch(r"\d*", row["SNO"])
                    or not re.fullmatch(r"-?[1-9]\d*",row["FLR"]) or
                    any(not row[name].strip() for name in ("CGG_CD","STDG_NM","BLDG_NM","ARCH_AREA","THING_AMT"))):
                incomplete["cancelled" if marked else "active"] += 1
                continue
            key = tuple(row[name].strip() for name in FIELDS)
            (cancelled if marked else active)[key] += 1
    if total != info["rows"]:
        raise ValueError("Raw count mismatch")
    return info, stamp, active, cancelled, incomplete


def summarize(left, right):
    a, b, c, d = left[2], left[3], right[2], right[3]
    common = (a.keys() | b.keys()) & (c.keys() | d.keys())
    unique = {k for k in common if a[k]+b[k] == c[k]+d[k] == 1}
    def totals(data):
        info, _, active, cancelled, incomplete = data
        return dict(sha256=info["sha256"], fetched_at=info["fetched_at"],
                    active=active.total()+incomplete["active"],
                    cancelled=cancelled.total()+incomplete["cancelled"], incomplete=incomplete.total())
    return dict(before=totals(left), after=totals(right), common_unique=len(unique),
                ambiguous_keys=len(common)-len(unique),
                newly_marked=sum(a[k] and d[k] for k in unique),
                no_longer_marked=sum(b[k] and c[k] for k in unique),
                unchanged_cancelled=sum(b[k] and d[k] for k in unique),
                unchanged_active=sum(a[k] and c[k] for k in unique),
                before_only_rows=sum((a[k]+b[k]) for k in (a.keys()|b.keys()) - common),
                after_only_rows=sum((c[k]+d[k]) for k in (c.keys()|d.keys()) - common))


def compare_versions(previous, current, first, last):
    if any(pd.Timestamp(s).date().isoformat()!=s for s in [first,last]) or first>last:
        raise ValueError("Expected a closed calendar date interval")
    a, b = inventory(previous, first, last), inventory(current, first, last)
    if a[1]>=b[1]:
        raise ValueError("The second collection must be later")
    return dict(first=first, last=last, **summarize(a,b),
                note="동일한 공개 항목이 양쪽에 각각 한 건인 경우만 해제 표시 변화를 대조한다. 거래 식별자와 실제 신고 시각은 미확인이다.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for field in ("previous","current","out"):
        p.add_argument("--"+field, type=Path, required=True)
    for field in ("first","last"):
        p.add_argument("--"+field, required=True)
    args=p.parse_args()
    result=compare_versions(args.previous,args.current,args.first,args.last)
    with args.out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2)
    print(result)
