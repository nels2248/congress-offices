"""
Nightly load of congressional district offices into Azure SQL.

Source: https://github.com/unitedstates/congress-legislators
  - legislators-district-offices.yaml  (offices, with lat/long)
  - legislators-current.yaml           (name, party, chamber, state, district for the popup)

Drop this file next to your function_app.py and register it there:

    from district_offices import bp as district_offices_bp
    app.register_functions(district_offices_bp)

App settings needed:
    SQL_CONNECTION_STRING   ODBC connection string to your Azure SQL database
    PUBLIC_SITE_ACCOUNT_URL https://<account>.blob.core.windows.net  (storage account with static website on)
                            Leave unset to skip publishing the public page.

requirements.txt needs:
    azure-functions
    requests
    pyyaml
    pyodbc
    azure-identity
    azure-storage-blob
"""
import json
import logging
import os
import pathlib
from datetime import datetime, timezone

import azure.functions as func
import pyodbc
import requests
import yaml
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings

bp = func.Blueprint()

BASE = "https://raw.githubusercontent.com/unitedstates/congress-legislators/main/"
Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def fetch_yaml(name: str):
    resp = requests.get(BASE + name, timeout=60)
    resp.raise_for_status()
    return yaml.load(resp.text, Loader=Loader)


def flatten_offices(data) -> list[tuple]:
    """One row per office. Same shape as dbo.DistrictOffice."""
    rows = []
    for member in data:
        bioguide = member["id"]["bioguide"]
        for o in member.get("offices", []):
            rows.append((
                o["id"], bioguide,
                o.get("address"), o.get("suite"), o.get("building"),
                o.get("city"), o.get("state"), str(o.get("zip") or "") or None,
                o.get("phone"), o.get("fax"),
                o.get("latitude"), o.get("longitude"),
            ))
    return rows


def flatten_members(data) -> list[tuple]:
    """One row per current member, using their latest term. Same shape as dbo.LegislatorCurrent."""
    rows = []
    for m in data:
        t = m["terms"][-1]
        name = m["name"].get("official_full") or f'{m["name"]["first"]} {m["name"]["last"]}'
        rows.append((
            m["id"]["bioguide"], name, t.get("party"),
            "Senate" if t["type"] == "sen" else "House",
            t.get("state"), t.get("district"), t.get("url"),
        ))
    return rows


def load(cursor, stage: str, target_sql: str, cols: int, rows: list[tuple]) -> None:
    """Empty the stage table, bulk insert the rows, then run the MERGE proc."""
    cursor.execute(f"truncate table {stage}")
    cursor.fast_executemany = True
    cursor.executemany(f"insert into {stage} values ({', '.join('?' * cols)})", rows)
    cursor.execute(target_sql)


def to_geojson(offices: list[tuple], members: list[tuple], loaded_at: datetime) -> dict:
    """Join offices to members in memory and shape them as GeoJSON for Leaflet."""
    who = {m[0]: m for m in members}
    features = []
    for o in offices:
        m = who.get(o[1])
        if not m or o[10] is None or o[11] is None:
            continue
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [o[11], o[10]]},   # GeoJSON is [lon, lat]
            "properties": {
                "name": m[1], "party": m[2], "chamber": m[3], "state": m[4], "district": m[5],
                "address": o[2], "suite": o[3], "building": o[4], "city": o[5], "zip": o[7], "phone": o[8],
            },
        })
    return {"type": "FeatureCollection", "updated": loaded_at.isoformat(timespec="seconds"), "features": features}


def publish_public_site(geojson: dict) -> None:
    """Write the data file and the page to the storage account's $web container (the static website)."""
    account_url = os.environ.get("PUBLIC_SITE_ACCOUNT_URL")
    if not account_url:
        logging.info("PUBLIC_SITE_ACCOUNT_URL not set; skipping public page")
        return
    web = BlobServiceClient(account_url, credential=DefaultAzureCredential()).get_container_client("$web")
    web.upload_blob("offices.geojson", json.dumps(geojson, separators=(",", ":")), overwrite=True,
                    content_settings=ContentSettings(content_type="application/geo+json", cache_control="public, max-age=3600"))
    page = pathlib.Path(__file__).with_name("site") / "index.html"      # ships with the function code
    web.upload_blob("index.html", page.read_bytes(), overwrite=True,
                    content_settings=ContentSettings(content_type="text/html; charset=utf-8", cache_control="public, max-age=300"))
    logging.info("Published %d offices to the public site", len(geojson["features"]))


@bp.timer_trigger(arg_name="timer", schedule="0 0 8 * * *", run_on_startup=False, use_monitor=True)
def load_district_offices(timer: func.TimerRequest) -> None:
    # 08:00 UTC daily = 2 AM Central (3 AM during daylight time). Six fields: sec min hour day month weekday.
    started = datetime.now(timezone.utc)

    offices = flatten_offices(fetch_yaml("legislators-district-offices.yaml"))
    members = flatten_members(fetch_yaml("legislators-current.yaml"))
    logging.info("Downloaded %d offices for %d members", len(offices), len(members))

    # A tiny or empty download means something went wrong upstream: don't wipe the table.
    if len(offices) < 500 or len(members) < 500:
        raise RuntimeError(f"Download looks incomplete ({len(offices)} offices, {len(members)} members); not loading")

    with pyodbc.connect(os.environ["SQL_CONNECTION_STRING"], autocommit=False) as conn:
        cur = conn.cursor()
        load(cur, "dbo.LegislatorCurrent_Stage", "exec dbo.usp_MergeLegislatorCurrent", 7, members)
        load(cur, "dbo.DistrictOffice_Stage", "exec dbo.usp_MergeDistrictOffice", 12, offices)
        conn.commit()

    publish_public_site(to_geojson(offices, members, started))

    logging.info("District offices loaded in %.1fs", (datetime.now(timezone.utc) - started).total_seconds())
