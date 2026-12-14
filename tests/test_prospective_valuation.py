from datetime import datetime
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from estate.models.nowcast.floor_ledger import templates
from estate.models.nowcast.interval_audit import calibrate, fit, metrics, strata
from estate.research.price.followup import horizon, rates, evaluate_floors
from estate.site.trade_snapshot import increment, parcel_of
from collections import defaultdict


def test_midmonth_lock_date_and_coverage():
    root = Path(__file__).parents[1]/"metadata"
    r = json.loads((root/"forward_ledger_20261214.json").read_bytes())
    assert r["sealed_at_kst"][:10] < r["evaluate_from"] <= r["evaluate_through"]
    assert set(r["regions"]) == {"11","41","28"}
    assert sum(a["floors"] for a in r["regions"].values()) == r["floor_keys"]
    s = json.loads((root/"followup_20261214.json").read_bytes())
    assert s["source_sha256"] == r["source_sha256"]
    assert s["selection_size"] == sum(s["region_counts"].values()) == 100
    assert s["horizons"] == [3,6,12,24] and s["pool_size"] >= 100


def test_templates_disallow_later_or_unconfirmed_floors():
    d = pd.DataFrame(dict(date=pd.to_datetime(["2026-10-31","2026-11-01","2026-10-31","2026-10-20"]),
                          resolved=[True,True,False,True],gu=["28125"]*4,key=["x"]*4,
                          day=[1,2,1,0],floor=[1,5,6,3]))
    hist, chosen, floors = templates(d,"2026-12",31)
    assert len(hist)==2 and set(floors.floor)=={1,3} and chosen.floor.item()==2
    assert chosen.price_oku.isna().all() and chosen.log_price.isna().all()


def test_calibration_is_time_ordered_and_preserves_p50():
    d = pd.DataFrame(dict(month=["2026-07","2026-08"]*75,gu=["28125"]*150,n90=[0,1,3]*50,
                          p10=[40000]*150,p50=[60000]*150,p90=[91000]*150,
                          actual=list(range(32000,107000,500))))
    cfg = fit(d)
    assert set(strata(d).band)=={"6to9"} and cfg["n"]==150
    with pytest.raises(ValueError):
        calibrate(d, cfg)
    scored = d.assign(month="2026-10")
    adjusted = calibrate(scored, cfg)
    assert adjusted.p50.equals(scored.p50)
    assert (adjusted.p10 <= adjusted.p50).all() and (adjusted.p50<=adjusted.p90).all()
    assert metrics(scored)["mae"] == metrics(adjusted)["mae"]
    assert metrics(d.iloc[:0])["coverage"] is None


def cohort_and_prices():
    pool = [["28125",f"단지{i} | 59.95㎡",10000,87] for i in range(7)]
    # A second area in the same complex must not be treated as a separate peer.
    pool.append(["28125","단지1 | 58.1㎡",10000,73])
    c = dict(selection_day="2026-12-14",pool=pool,chosen=[pool[0][:2],pool[6][:2]],
             horizons=[3,6,12,24],min_transactions=3,min_other_complexes=5,peer_area_m2=15,window_days=90)
    rows = [(p[0],p[1],pd.Timestamp("2027-03-14"),True,1.25 if i==0 else 1.1)
            for i,p in enumerate(pool) for _ in range(2 if i==6 else 3)]
    return c, pd.DataFrame(rows,columns=["gu","key","date","resolved","price_oku"])


def test_outcome_requires_maturity_and_trade_count_and_other_complexes():
    c,d = cohort_and_prices()
    pending = horizon(c,d,"2027-04-13",3,31)
    assert pending["observation_pct"] == 0 and pending["hit_pct"] is None
    assert horizon(c,d,"2027-04-14",3,61)["status"]=="not_mature"
    r = horizon(c,d,"2027-04-14",3)
    assert r["selected"]==2 and r["observed"]==1 and r["hit_pct"]==100
    assert r["observation_pct"]==50 and r["reasons"]=={"insufficient_sales":1}
    few = horizon(c,d[~d.key.str.startswith("단지5")],"2027-04-14",3)
    assert few["hit_pct"] is None and few["reasons"]["insufficient_peers"]==1
    assert rates(3,[0,-.1,.1])["hits"]==1


def test_floor_audit_does_not_grade_preseal_rows():
    q = dict(sealed_at_kst="2026-12-14T23:00:00+09:00", evaluate_from="2026-12-15",
             evaluate_through="2026-12-31",origin="2026-12-01",floor_keys=1)
    d = pd.DataFrame(dict(gu=["28125"]*5,key=["A","A","A","B","C"],floor=[1,1,3,1,1],
                          price_oku=[2,1,1,1,1],resolved=[True]*4+[False],
                          date=pd.to_datetime(["2026-12-14"]+["2026-12-15"]*4)))
    prices = pd.DataFrame([["28125","A",1,9000,10000,11000,3]],
                          columns=["gu","key","floor","p10","p50","p90","n90"])
    cfg = {"months":["2026-07","2026-08"],"cells":{},"global":[0,0]}
    pending = evaluate_floors(q,prices,d,"2026-12-14",cfg)
    assert pending["status"]=="not_started" and pending["match_pct"] is None
    report = evaluate_floors(q,prices,d,"2026-12-16",cfg)
    assert report["eligible"]==4 and report["matched"]==1
    assert report["comparison"]["all"]["base"]["mae"]==0
    assert set(report["reasons"].values())=={1}
    q["evaluate_from"]="2026-12-14"
    with pytest.raises(ValueError):
        evaluate_floors(q,prices,d,"2026-12-16",cfg)


def test_public_summary_keeps_multiplicity_and_withholds_cancelled_prices():
    d = defaultdict(dict)
    row=dict(MNO="산2",SNO="1",CGG_CD="28125",STDG_NM="동",BLDG_NM="예시",ARCH_AREA="59.95",
             FLR="3",THING_AMT="50000")
    assert parcel_of(dict(row,MNO="BL")) is None
    assert increment(d,row,"2026-12-11",True)
    summary=next(iter(d["28125"].values()))
    assert summary["latest_contract_date"] is None and summary["min_price_manwon"] is None
    for _ in range(2):
        increment(d,row,"2026-12-10",False)
    assert summary["reported_count"]==2 and summary["cancelled_count"]==1
    assert summary["latest_contract_date"]=="2026-12-10"
