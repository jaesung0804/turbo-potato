"""Manually join public amenities to exact parcels. Display-only, no model inputs."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

import numpy as np
import pandas as pd
from sklearn.neighbors import BallTree

RADIUS = 6_371_008.8
SHOP = {"G20405": "convenience", "G20404": "market", "G21501": "pharmacy", "Q10201": "clinic"}
BANDS = {"5분이내":5, "5~10분이내":10, "10~15분이내":15, "15~20분이내":20, "20분초과":None}
RESET = ("latitude", "longitude", "nearest_elementary_name", "nearest_elementary_m",
         "elementary_500m", "subway_station", "subway_distance_m", "bus_stop_distance_m",
         "education_facilities", "education_facility_count", "households")


def digest(file):
    with file.open("rb") as stream:
        h = sha256()
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
        return h.hexdigest()


def name(value):
    text = unicodedata.normalize("NFKC",value or "").casefold()
    return re.sub(r"[\s.·(),_]", "", text).removesuffix("아파트")


def integer(v):
    return int(v) if re.fullmatch(r"[0-9]{1,6}", str(v)) else None


def parking(row, detail):
    total = integer(row.get("totprk_ecct"))
    ground, underground = integer(row.get("grnd_prkg_ecct")), integer(row.get("undgr_prkg_ecct"))
    if total and ground is not None and underground is not None and ground + underground != total:
        return dict(parking_status="conflicting_total")
    if detail:
        a,b = integer(detail.get("kaptdPcnt")),integer(detail.get("kaptdPcntu"))
        # The alternate record does not have a verified date. Never replace a known
        # total by a contradictory sum or infer a missing half of the car park.
        if a is not None and b is not None and a+b:
            if total and total != a+b:
                return dict(parking_status="conflicting_sources")
            return dict(parking_status="two_sources" if total else "kapt",
                        parking_spaces=a+b, underground_spaces=b)
    if total:
        return dict(parking_status="master",parking_spaces=total,
                    underground_spaces=underground if ground is not None and underground is not None else None)
    return {}


def transit(detail):
    if not detail:
        return {}
    station = str(detail.get("subwayStation") or "").strip(" ,-/")
    lines = [v.strip() for v in (detail.get("subwayLine") or "").split(",")
             if re.fullmatch(r"[가-힣A-Za-z0-9]{2,18}",v.strip())]
    out = {}
    bus = detail.get("kaptdWtimebus")
    if bus in BANDS:
        out["bus_band"] = bus
    if (not station or not re.fullmatch(r"[가-힣a-zA-Z0-9 ,./·()_-]{2,50}",station)
            or re.search("예정|없음|해당없|미정|계획|공사|개통|미개|미상",station)):
        return out
    out.update(subway_station=station,subway_lines=lines)
    band = detail.get("kaptdWtimesub")
    if band in BANDS:
        out.update(subway_band=band,subway_max_minutes=BANDS[band])
    return out


def locate(r, b):
    prefix = f"{r['gu_name']} {r['dong_name']} "
    suffix = " "+b["building_name"]
    key = b["complex_key"]
    if not key.startswith(prefix) or not key.endswith(suffix):
        return None
    number = key[len(prefix):-len(suffix)]
    if not re.fullmatch(r"[1-9]\d*(?:-[1-9]\d*)?",number):
        return None
    return str(r["gu_code"]), " ".join(r["dong_name"].split()), number


def read_masters(paths):
    plots, peers, details, aliases = defaultdict(list), Counter(), defaultdict(list), defaultdict(list)
    with paths["official"].open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            pnu = row["필지고유번호"]
            if not re.fullmatch(r"(11|28|41)\d{8}1\d{8}",pnu):
                continue
            lot = str(int(pnu[11:15])) + ("-"+str(int(pnu[15:])) if int(pnu[15:]) else "")
            labels = {name(row[k]) for k in row if k.startswith("단지명_")} - {""}
            if labels:
                aliases[pnu[:10], lot].append((labels,integer(row["사용승인일"][:4]),integer(row["세대수"])))
    with paths["master"].open(encoding="cp949",newline="") as f:
        for row in csv.DictReader(f):
            code = row["legaldong_cd"]
            n = name(row["apt_nm"])
            if not n or not re.fullmatch(r"(11|28|41)\d{8}",code):
                continue
            peers[code,n] += 1
            address = row["lnno_adres"]
            # Retain 읍/면 as part of a 리. Two villages in the same county can
            # share both the last word of their legal name and the lot number.
            lot = re.search(r"((?:\S+(?:읍|면)\s+\S+리)|\S+(?:동|가|읍|면))\s+"
                            r"([1-9]\d*(?:-[1-9]\d*)?)(?:번지)?(?:\s|$)", address)
            if not lot:
                continue
            block = code[:5], " ".join(lot[1].split()), lot[2]
            # Synonyms require a single matching PNU record and the very same
            # name, unit count and approval year in both source registers.
            actual = {n}
            matching = [labels for labels, year, count in aliases[code,lot[2]]
                        if n in labels and year and year==integer(row["use_aprv_yr"])
                        and count and count==integer(row["nmhsh"])]
            if len(matching)==1:
                actual |= matching[0]
            plots[block].append((row,actual))
    with paths["kapt"].open(encoding="utf-8-sig",newline="") as f:
        for row in csv.DictReader(f):
            d = json.loads(row["raw_json"])
            if (d.get("useYn")=="Y" and d.get("kaptCode")==row["apt_cd"]
                    and name(d.get("kaptName"))==name(row["apt_nm"])):
                details[row["bjd_code"],name(row["apt_nm"])].append(d)
    return plots,peers,details


def match(source, parcel, building):
    plots,peers,details = source
    label,year = name(building["building_name"]),building.get("built_year")
    if not parcel or not label or not year:
        return {"access_status":"incomplete_key"}
    records = [r for r,labels in plots.get(parcel,()) if label in labels]
    if len(records)!=1:
        return {"access_status":"ambiguous" if records else "unmatched"}
    row = records[0]
    if integer(row["use_aprv_yr"])!=year:
        return {"access_status":"year_conflict"}
    k = row["legaldong_cd"],name(row["apt_nm"])
    detail = details[k][0] if peers[k]==1 and len(details.get(k,[]))==1 else None
    fields = dict(access_status="parcel_name_year",households=integer(row["nmhsh"]) or None,
                  households_verified=False,household_scope="parcel_register",household_use_for_model=False,
                  **parking(row,detail),**transit(detail))
    try:
        lat,lon = float(row["la"]),float(row["lo"])
        if 36.8<=lat<=38.4 and 124.5<=lon<=127.95:
            fields.update(latitude=round(lat,6),longitude=round(lon,6))
    except (ValueError,TypeError):
        pass
    return fields


def attach_places(entries,paths):
    coords = [t for t in entries if t.get("latitude") is not None]
    if not coords:
        raise ValueError("No geocoded complexes")
    xy = np.radians([[r["latitude"],r["longitude"]] for r in coords])
    schools = pd.read_csv(paths["school"],encoding="cp949")
    schools = schools[(schools["운영상태"]=="운영") & (schools["학교급구분"]=="초등학교")]
    schools = schools[schools["위도"].between(33,39) & schools["경도"].between(124,132)]
    if schools["학교ID"].duplicated().any() or set(schools["데이터기준일자"])!={"2026-03-20"}:
        raise ValueError("School baseline changed")
    tree = BallTree(np.radians(schools[["위도","경도"]].values),metric="haversine")
    distance,index = tree.query(xy,k=1)
    school_names = schools["학교명"].values
    for record,delta,idx in zip(coords,distance[:,0],index[:,0]):
        meters = float(delta*RADIUS)
        record.update(nearest_elementary_m=round(meters,1),nearest_elementary_name=school_names[idx],
                      elementary_500m=meters<=500)
    shops = []
    code = "상권업종소분류코드"
    for area in ["서울","인천","경기"]:
        for frame in pd.read_csv(paths[area],encoding="utf-8-sig",chunksize=40000,
                                 usecols=["상가업소번호",code,"위도","경도"]):
            shops.append(frame[frame[code].isin(SHOP) & frame["위도"].between(36.7,38.45)
                               & frame["경도"].between(124.5,128.1)])
    places = pd.concat(shops,ignore_index=True)
    if places["상가업소번호"].duplicated().any():
        raise ValueError("Duplicate public shop IDs")
    totals = {}
    for kind,field in SHOP.items():
        subset = places.loc[places[code].eq(kind),["위도","경도"]]
        totals[field] = len(subset)
        tree = BallTree(np.radians(subset.values),metric="haversine")
        counts = tree.query_radius(xy,500/RADIUS,count_only=True)
        for record,n in zip(coords,counts):
            record.setdefault("places_500m",{})[field] = int(n)
    return {"schools":len(schools),"shops":totals}


def identity(r,b):
    return json.dumps([r["code"],b["complex_key"],b.get("built_year")],ensure_ascii=False,separators=(",",":"))


def coverage(items):
    return dict(complexes=len(items),status=dict(Counter(t["access_status"] for t in items)),
                geocoded=sum("places_500m" in t for t in items),
                elementary_500m=sum(t.get("elementary_500m") is True for t in items),
                parking=sum(bool(t.get("parking_spaces")) for t in items),
                conflicts=sum(t.get("parking_status","").startswith("conflict") for t in items),
                subway_band=sum(bool(t.get("subway_band")) for t in items),
                bus_band=sum(bool(t.get("bus_band")) for t in items))


def run(summary,data,output):
    paths = dict(official=data/"한국부동산원_공동주택 단지 식별정보_기본정보_20250918.csv",
                 master=data/"apt_mst_info_202410.csv",kapt=data/"apt_basis_detail_info.csv",
                 school=data/"전국초중등학교위치표준데이터.csv")
    for area in ["서울","인천","경기"]:
        paths[area] = data/f"소상공인시장진흥공단_상가(상권)정보_{area}_202603.csv"
    inputs = {k:digest(p) for k,p in paths.items()}
    source = read_masters(paths)
    items,active = {},set()
    for region in json.loads(summary.read_bytes())["regions"]:
        for yr,bucket in [("all",region["all"]),*region["years"].items()]:
            for b in bucket["addresses"]:
                key = identity(region,b)
                if key not in items:
                    items[key] = match(source,locate(region,b),b)
                if yr=="2026":
                    active.add(key)
    print("Joined",coverage(items.values()),flush=True)
    places = attach_places(items.values(),paths)
    meta = dict(source_sha256=inputs,summary_sha256=digest(summary),samples=places,
                active_year="2026",active=coverage([items[k] for k in active]),all=coverage(items.values()),
                master="2024-10",aliases="2025-09-18",kapt=None,school="2026-03-20",shops="2026-03",
                note="지번·단지명·승인연도 일치. 운영 초등학교 및 상가까지 직선거리. K-apt 도보 구간은 자료일 미상. 학군·배정·통근 실측은 확인 전.")
    output.write_bytes(gzip.compress(json.dumps(dict(meta=meta,items=items),ensure_ascii=False,
                                               allow_nan=False,separators=(",",":")).encode(),mtime=0))
    print(meta)


def apply(summary,source,summary_digest):
    data = json.loads(gzip.decompress(source.read_bytes()))
    if data["meta"]["summary_sha256"]!=summary_digest:
        raise ValueError("Amenity catalogue mismatch")
    for region in summary["regions"]:
        for bucket in [region["all"],*region["years"].values()]:
            for b in bucket["addresses"]:
                record = data["items"][identity(region,b)]
                b.update(dict.fromkeys(RESET))
                b["subway_lines"] = []
                b.update(record)
    return data["meta"]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=Path("data"))
    parser.add_argument("--summary",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    run(**vars(parser.parse_args()))
