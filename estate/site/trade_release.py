"""Package and attach a verified public transaction snapshot to the Pages build."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


REFERENCE = Path("metadata/trade_release.json")
PREFIX = "data/trades/"
GITHUB_RELEASES = "https://github.com/jaesung0804/turbo-potato/releases/download/"
REGION_CODES = {"Seoul": "11", "Gyeonggi": "41", "Incheon": "28"}
PUBLIC_COLUMNS = {"dong", "complex", "parcel", "area_m2", "floor", "reported_count",
                  "cancelled_count", "latest_contract_date", "min_price_manwon", "max_price_manwon"}
SHARD_LIMIT = 2 * 1024**2
MANIFEST_LIMIT = 4 * 1024**2
ARCHIVE_LIMIT = 48 * 1024**2
EXPANDED_LIMIT = 200 * 1024**2
SHA = re.compile(r"[0-9a-f]{64}")
TAG = re.compile(r"estate-trades-([0-9]{8})-v[1-9][0-9]*")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(body):
    return sha256(body).hexdigest()


def bounded_read(stream, limit):
    body = stream.read(limit + 1)
    require(len(body) <= limit, "Public file exceeds size limit")
    return body


def read_file(path, limit):
    with Path(path).open("rb") as stream:
        return bounded_read(stream, limit)


def fetch(url, limit):
    with urlopen(Request(url, headers={"User-Agent": "estate-trade-release"}), timeout=45) as response:
        return bounded_read(response, limit)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf8")


def inventory(manifest):
    """Allow only the published 180-day summaries in their named district shards."""
    snapshot = manifest["snapshot_id"]
    require(manifest["schema_version"] == 1 and re.fullmatch(r"molit-[0-9]{8}-[0-9a-f]{12}", snapshot),
            "Invalid trade snapshot identity")
    period = manifest["detail_period"]
    require(manifest["detail_kind"] == "complex_exact_area_floor_aggregate" and period["days"] == 180
            and period["end"] == manifest["max_contract_date"]
            and date.fromisoformat(period["end"]) - date.fromisoformat(period["start"]) == timedelta(days=179),
            "Only frozen 180-day group summaries may be released")
    regions = manifest["regions"]
    require(len(regions) == len(REGION_CODES) and {r["id"] for r in regions} == REGION_CODES.keys(),
            "Unrecognized, duplicate or missing regional coverage record")
    shards = {}
    for region in regions:
        for district in region["districts"]:
            code = district["id"]
            require(re.fullmatch(REGION_CODES[region["id"]] + r"[0-9]{3}", code),
                    "District outside its region")
            for shard in district["shards"]:
                path = shard["path"]
                pattern = rf"shards/{snapshot}/{code}-180d-(0|[1-9][0-9]*)\.json"
                require(re.fullmatch(pattern, path) and path not in shards, "Invalid or duplicate shard path")
                require(SHA.fullmatch(shard["sha256"]) and 0 < shard["bytes"] <= SHARD_LIMIT
                        and 0 < shard["rows"] <= 1200, "Invalid shard receipt")
                shards[path] = (region["id"], code, shard)
    require(shards and sum(shard["bytes"] for _, _, shard in shards.values()) <= EXPANDED_LIMIT,
            "Invalid public release size or empty transaction inventory")
    return shards


def validate_data(manifest, shards, reader, writer=None):
    counts = Counter()
    grouped_transactions = Counter()
    latest = {}
    for path, (region, code, shard) in sorted(shards.items()):
        body = reader(path, shard["bytes"])
        require(len(body) == shard["bytes"] and digest(body) == shard["sha256"], "Shard checksum mismatch: " + path)
        data = json.loads(body)
        require(set(data) == {"schema_version","snapshot_id","region_id","district_id","rows"}
                and data["schema_version"] == 1 and data["snapshot_id"] == manifest["snapshot_id"]
                and data["district_id"] == code and data["region_id"] == region, "Shard identity mismatch")
        require(len(data["rows"]) == shard["rows"], "Public record count mismatch")
        for row in data["rows"]:
            require(set(row) == PUBLIC_COLUMNS, "Only the approved grouped fields are public")
            reported, cancelled = row["reported_count"], row["cancelled_count"]
            require(type(reported) is int and type(cancelled) is int and min(reported, cancelled) >= 0
                    and reported + cancelled > 0, "Invalid summary counts")
            day, low, high = row["latest_contract_date"], row["min_price_manwon"], row["max_price_manwon"]
            if reported:
                require(isinstance(day, str) and date.fromisoformat(day).isoformat() == day
                        and manifest["detail_period"]["start"] <= day <= manifest["detail_period"]["end"] and type(low) is int
                        and type(high) is int and 0 < low <= high, "Invalid reported summary")
                latest[region] = max(latest.get(region, day), day)
            else:
                require(day is None and low is None and high is None, "Cancelled-only summary exposes a price or date")
            counts[region] += 1
            grouped_transactions[region] += reported + cancelled
        if writer:
            writer(path, body)
    for region in manifest["regions"]:
        key = region["id"]
        if key not in counts and region["status"] != "complete":
            require(region["row_count"] is None and region["cancelled_count"] is None
                    and region["max_contract_date"] is None, "Unknown region shown as measured")
            continue
        require(counts[key] == region["summary_rows"] and latest.get(key, "") <= region["max_contract_date"]
                and grouped_transactions[key] + region["unassigned_window_transactions"] == region["window_transactions"]
                and region["cancelled_count"] <= region["row_count"], "Regional summary totals disagree")
    require(max(r["max_contract_date"] for r in manifest["regions"] if r.get("max_contract_date"))
            == manifest["max_contract_date"], "Latest contract date disagrees")


def pack(source, archive_path, reference_path, tag):
    match = TAG.fullmatch(tag)
    require(match and archive_path.name == f"trades-{match[1]}.zip", "Unexpected release tag or asset name")
    require(not archive_path.exists() and not reference_path.exists(), "Use fresh output files")
    raw = read_file(source / "manifest.json", MANIFEST_LIMIT)
    manifest = json.loads(raw)
    shards = inventory(manifest)
    require(manifest["snapshot_id"].startswith(f"molit-{match[1]}-"), "Tag and snapshot date differ")
    # A dedicated display directory also prevents accidentally packaging unrelated files.
    listed = {p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()}
    require(listed == {"manifest.json", *shards}, "Unlisted or missing public files")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    reference_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=archive_path.parent) as tmp:
        pending = Path(tmp) / archive_path.name
        with ZipFile(pending, "x", compression=ZIP_DEFLATED) as archive:
            def put(path, body):
                info = ZipInfo(path, date_time=(2000,1,1,0,0,0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, body, compress_type=ZIP_DEFLATED, compresslevel=6)
            put("manifest.json", raw)
            validate_data(manifest, shards, lambda path, size: read_file(source / path, size), put)
        body = read_file(pending, ARCHIVE_LIMIT)
        reference = {"schema_version": 1, "release_tag": tag, "asset_name": archive_path.name,
                     "kind": "district_180_day_grouped_display",
                     "snapshot_id": manifest["snapshot_id"], "archive_bytes": len(body),
                     "archive_sha256": digest(body), "manifest_sha256": digest(raw),
                     "file_count": 1 + len(shards)}
        # Validate the exact ZIP that would be published, using the same routine as Pages.
        unpack(body, reference)
        pending.rename(archive_path)
    with reference_path.open("xb") as stream:
        stream.write(json_bytes(reference))
    return reference


def read_reference(path):
    ref = json.loads(read_file(path, 16384))
    match = TAG.fullmatch(ref["release_tag"])
    require(ref["schema_version"] == 1 and ref["kind"] == "district_180_day_grouped_display"
            and match and ref["asset_name"] == f"trades-{match[1]}.zip"
            and SHA.fullmatch(ref["archive_sha256"]) and SHA.fullmatch(ref["manifest_sha256"])
            and 0 < ref["archive_bytes"] <= ARCHIVE_LIMIT, "Unrecognized trade release reference")
    return ref


def unpack(body, ref, dest=None):
    require(len(body) == ref["archive_bytes"] and digest(body) == ref["archive_sha256"],
            "Trade release archive checksum mismatch")
    with ZipFile(BytesIO(body)) as archive:
        infos = archive.infolist()
        require(len(infos) == ref["file_count"] == len(set(archive.namelist())),
                "Trade archive file count mismatch")
        require(archive.getinfo("manifest.json").file_size <= MANIFEST_LIMIT, "Oversized manifest")
        require(sum(i.file_size for i in infos) <= EXPANDED_LIMIT + MANIFEST_LIMIT, "Oversized display release")
        raw = archive.read("manifest.json")
        require(digest(raw) == ref["manifest_sha256"], "Trade manifest checksum mismatch")
        manifest = json.loads(raw)
        require(manifest["snapshot_id"] == ref["snapshot_id"], "Release snapshot mismatch")
        shards = inventory(manifest)
        require(set(archive.namelist()) == {"manifest.json", *shards}, "Unregistered ZIP entries")

        def read_member(name, size):
            info = archive.getinfo(name)
            require(info.file_size == size and not info.is_dir(), "Trade member size mismatch")
            with archive.open(info) as stream:
                return bounded_read(stream, size)

        def put(name, data):
            file = dest / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        validate_data(manifest, shards, read_member, put if dest else None)
        if dest:
            put("manifest.json", raw)
    return manifest


def install(site, archive_path, reference_path):
    ref = read_reference(reference_path)
    body = (read_file(archive_path, ARCHIVE_LIMIT) if archive_path else
            fetch(GITHUB_RELEASES + ref["release_tag"] + "/" + ref["asset_name"], ref["archive_bytes"]))
    target = site / PREFIX
    dashboard = site / "data/dashboard_manifest.json"
    saved = json.loads(dashboard.read_bytes())
    with TemporaryDirectory(dir=target.parent) as tmp:
        staging = Path(tmp) / "trades"
        manifest = unpack(body, ref, staging)
        record = {"url": PREFIX+"manifest.json", "sha256": ref["manifest_sha256"],
                  "archive_sha256": ref["archive_sha256"], "release_tag": ref["release_tag"],
                  "snapshot_id": ref["snapshot_id"], "observed_at": manifest["observed_at"],
                  "max_contract_date": manifest["max_contract_date"], "file_count": ref["file_count"]}
        if target.exists():
            # Reruns can finish a previously staged snapshot or detect mixed versions.
            actual = {p.relative_to(target) for p in target.rglob("*") if p.is_file()}
            require(actual == {p.relative_to(staging) for p in staging.rglob("*") if p.is_file()}
                    and all((target / p).read_bytes() == (staging / p).read_bytes() for p in actual),
                    "Use a fresh build directory to replace a staged trade snapshot")
        else:
            staging.rename(target)
        saved["recent_trades"] = record
        pending = Path(tmp) / "dashboard_manifest.json"
        pending.write_bytes(json_bytes(saved))
        pending.replace(dashboard)
    return record


def verify_public(base, expected):
    """Verify the live manifest and every shard with bounded parallel HTTP GETs."""
    raw = fetch(base + expected["url"] + "?verify=" + expected["sha256"], MANIFEST_LIMIT)
    require(digest(raw) == expected["sha256"], "Published trade manifest checksum mismatch")
    manifest = json.loads(raw)
    require(manifest["snapshot_id"] == expected["snapshot_id"], "Published a different trade snapshot")
    shards = inventory(manifest)

    def check(item):
        path, (_, _, shard) = item
        body = fetch(base + PREFIX + path, shard["bytes"])
        require(len(body) == shard["bytes"] and digest(body) == shard["sha256"],
                "Published trade bytes mismatch: " + path)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for _ in pool.map(check, shards.items()):
            pass
    return 1 + len(shards)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    package = commands.add_parser("pack")
    package.add_argument("--source", type=Path, required=True)
    package.add_argument("--archive", type=Path, required=True)
    package.add_argument("--reference", type=Path, default=REFERENCE)
    package.add_argument("--release-tag", required=True)
    stage = commands.add_parser("install")
    stage.add_argument("--site", type=Path, default=Path(".work/site"))
    stage.add_argument("--reference", type=Path, default=REFERENCE)
    stage.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.command == "pack":
        result = pack(args.source, args.archive, args.reference, args.release_tag)
    else:
        result = install(args.site, args.archive, args.reference)
    print(json.dumps(result, ensure_ascii=False))
