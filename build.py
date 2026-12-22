"""
Build the public district-offices map.

Downloads two files from https://github.com/unitedstates/congress-legislators,
joins offices to members, and writes:
    site/offices.geojson   the data (committed to git, so you get a history of changes)
    site/meta.json         when this ran (not committed; shows "Updated" on the page)

Run locally:
    pip install -r requirements.txt
    python build.py
    python -m http.server 8000 -d site      then open http://localhost:8000
"""
import json
import pathlib
import sys
from datetime import datetime, timezone

import requests
import yaml

BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/"
SITE = pathlib.Path(__file__).resolve().parent / "site"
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
    (SITE / "meta.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}))
    print(f"Wrote {len(feats)} offices for {len({f['properties']['name'] for f in feats})} members")
    return 0


if __name__ == "__main__":
    sys.exit(main())
