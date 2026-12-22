"""
Build the public district-offices map.

Downloads two files from https://github.com/unitedstates/congress-legislators,
joins offices to members, and writes:
    site/offices.geojson   the data (committed to git, so you get a history of changes)
    site/districts.geojson 119th Congress district boundaries with each district's current representative
    site/meta.json         when this ran (not committed; shows "Updated" on the page)

District shapes come from the Census Bureau's 2024 cartographic boundary file. They're downloaded
once, simplified, and cached in data/cd119.geojson; delete that file to download them again.

Run locally:
    pip install -r requirements.txt
    python build.py
    python -m http.server 8000 -d site      then open http://localhost:8000
"""
import io
import json
import pathlib
import sys
import zipfile
from datetime import datetime, timezone

import requests
import shapefile                      # pyshp: reads the Census shapefile
import yaml
from shapely import set_precision
from shapely.geometry import mapping, shape

BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/"
ROOT = pathlib.Path(__file__).resolve().parent
SITE = ROOT / "site"
DISTRICT_CACHE = ROOT / "data" / "cd119.geojson"
DISTRICTS_URL = "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_cd119_500k.zip"

# Census state FIPS code -> postal code, for joining districts to members
FIPS = {"01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE",
        "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA",
        "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
        "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM",
        "36": "NY", "37": "NC", "38": "ND", "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI",
        "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
        "54": "WV", "55": "WI", "56": "WY", "60": "AS", "66": "GU", "69": "MP", "72": "PR", "78": "VI"}
Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def fetch_yaml(name: str):
    resp = requests.get(BASE + name, timeout=60)
    resp.raise_for_status()
    return yaml.load(resp.text, Loader=Loader)


def members_by_id(data) -> dict:
    """bioguide id -> name, party, chamber, state, district from each member's latest term."""
    out = {}
    for m in data:
        t = m["terms"][-1]
        out[m["id"]["bioguide"]] = {
            "name": m["name"].get("official_full") or f'{m["name"]["first"]} {m["name"]["last"]}',
            "party": t.get("party"),
            "chamber": "Senate" if t["type"] == "sen" else "House",
            "state": t.get("state"),
            "district": t.get("district"),
        }
    return out


def features(offices, members) -> list[dict]:
    rows = []
    for entry in offices:
        who = members.get(entry["id"]["bioguide"])
        if not who:
            continue
        for o in entry.get("offices", []):
            if o.get("latitude") is None or o.get("longitude") is None:
                continue
            rows.append({
                "type": "Feature",
                "id": o["id"],
                "geometry": {"type": "Point", "coordinates": [o["longitude"], o["latitude"]]},
                "properties": {
                    **who,
                    "address": o.get("address"), "suite": o.get("suite"), "building": o.get("building"),
                    "city": o.get("city"), "zip": str(o.get("zip") or "") or None, "phone": o.get("phone"),
                },
            })
    return sorted(rows, key=lambda f: f["id"])   # stable order = clean git diffs


def district_shapes() -> list[dict]:
    """119th Congress district polygons, simplified. Downloaded from the Census Bureau once, then cached."""
    if DISTRICT_CACHE.exists():
        return json.loads(DISTRICT_CACHE.read_text(encoding="utf-8"))["features"]

    print("Downloading district boundaries from the Census Bureau (one time)...")
    resp = requests.get(DISTRICTS_URL, timeout=120, headers={"User-Agent": "congress-offices-build"})
    resp.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    base = next(n[:-4] for n in z.namelist() if n.endswith(".shp"))
    reader = shapefile.Reader(shp=io.BytesIO(z.read(base + ".shp")), dbf=io.BytesIO(z.read(base + ".dbf")),
                              shx=io.BytesIO(z.read(base + ".shx")))
    fields = [f[0] for f in reader.fields[1:]]

    feats = []
    for rec in reader.iterShapeRecords():
        attrs = dict(zip(fields, rec.record))
        state = FIPS.get(attrs["STATEFP"])
        cd = str(attrs.get("CD119FP", ""))
        if not state or not cd.isdigit():      # "ZZ" = no district defined (water areas)
            continue
        district = 0 if cd in ("00", "98") else int(cd)   # 00 = at-large, 98 = non-voting delegate
        # ~300 m simplification and 4-decimal coordinates: plenty for a web map, a fraction of the size
        geom = set_precision(shape(rec.shape.__geo_interface__).simplify(0.003, preserve_topology=True), 0.0001)
        feats.append({"type": "Feature", "id": f"{state}-{district}",
                      "properties": {"state": state, "district": district}, "geometry": mapping(geom)})
    feats.sort(key=lambda f: f["id"])

    DISTRICT_CACHE.parent.mkdir(exist_ok=True)
    write_geojson(DISTRICT_CACHE, feats)
    print(f"Cached {len(feats)} districts in {DISTRICT_CACHE.relative_to(ROOT)}")
    return feats


def districts_with_reps(shapes: list[dict], members: dict) -> list[dict]:
    """Attach the current House member (or vacancy) to each district shape."""
    rep = {(m["state"], m["district"]): m for m in members.values() if m["chamber"] == "House"}
    out = []
    for f in shapes:
        p = f["properties"]
        m = rep.get((p["state"], p["district"]))
        out.append({**f, "properties": {**p, "name": m["name"] if m else None, "party": m["party"] if m else None}})
    return out


def write_geojson(path: pathlib.Path, feats: list[dict]) -> None:
    """One feature per line, so `git diff` shows exactly which offices changed."""
    lines = [json.dumps(f, separators=(",", ":"), ensure_ascii=False) for f in feats]
    path.write_text('{"type":"FeatureCollection","features":[\n' + ",\n".join(lines) + "\n]}\n", encoding="utf-8")


def main() -> int:
    members = members_by_id(fetch_yaml("legislators-current.yaml"))
    feats = features(fetch_yaml("legislators-district-offices.yaml"), members)

    # guard against a bad upstream download wiping the map
    if len(feats) < 500:
        print(f"Only {len(feats)} offices downloaded; keeping the existing data", file=sys.stderr)
        return 1

    SITE.mkdir(exist_ok=True)
    write_geojson(SITE / "offices.geojson", feats)
    try:
        districts = districts_with_reps(district_shapes(), members)
        write_geojson(SITE / "districts.geojson", districts)
    except Exception as exc:   # boundaries are optional: never let them block the office update
        print(f"Skipping district boundaries: {exc}", file=sys.stderr)
        districts = []
    (SITE / "meta.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    print(f"Wrote {len(feats)} offices for {len({f['properties']['name'] for f in feats})} members, "
          f"{len(districts)} districts ({sum(1 for d in districts if not d['properties']['name'])} vacant)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
