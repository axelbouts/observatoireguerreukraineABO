import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest

from pipeline.collectors.front_deepstate import DeepStateCollector, pick_daily_snapshots, prune_daily
from pipeline.collectors.front_isw import IswCollector
from pipeline.core import Context
from pipeline.geo.normalize import classify_deepstate

FIX = Path(__file__).parent / "fixtures"
SCHEMAS = Path(__file__).parents[1] / "schemas"
RULES = {
    "occupied": ["geoJSON.status.occupied", "geoJSON.territories.crimea", "geoJSON.territories.ordlo",
                 "geoJSON.territories.tuzla"],
    "contested": ["geoJSON.status.unknown"],
    "ua_counteroffensive": ["geoJSON.status.dismissed"],
}
DS_SRC = {"name": "DeepStateMap", "declared_by": "independent", "classify": RULES, "hosts": ["deepstatemap.live"],
          "urls": {"site": "https://deepstatemap.live", "history": "https://deepstatemap.live/api/history/public",
                   "snapshot": "https://deepstatemap.live/api/history/{id}/geojson"}}


def ctx(tmp_path, routes, sources, today=date(2026, 12, 5)):
    calls = []

    def fetch(url):
        calls.append(url)
        return routes[url]
    c = Context(data_dir=tmp_path, today=today, sources=sources, fetch=fetch)
    c.calls = calls
    return c


def hist(*items):
    return [{"id": i, "createdAt": t, "description": "", "status": True} for i, t in items]


def test_classify_deepstate_from_fixture():
    fc = json.loads((FIX / "deepstate_snapshot.geojson").read_text())
    layers = [classify_deepstate(f["properties"], RULES) for f in fc["features"]]
    assert "occupied" in layers and "contested" in layers and "ua_counteroffensive" in layers
    points = [lay for f, lay in zip(fc["features"], layers, strict=True) if f["geometry"]["type"] == "Point"]
    assert all(lay is None for lay in points) or points == []
    assert classify_deepstate({"name": "x /// geoJSON.territories.transnistria"}, RULES) is None
    assert classify_deepstate({"name": "x /// geoJSON.status.dismissed_at {{at:02.07}}"}, RULES) == "ua_counteroffensive"


def test_one_snapshot_per_day_latest_wins():
    h = hist((1, "2026-12-04T08:00:00.000Z"), (2, "2026-12-04T18:00:00.000Z"), (3, "2026-12-05T09:00:00.000Z"))
    picked = pick_daily_snapshots(h, have=set(), today=date(2026, 12, 5))
    assert picked == {date(2026, 12, 4): 2, date(2026, 12, 5): 3}


def test_backfill_one_per_week_before_60_days():
    h = hist((1, "2026-01-05T08:00:00.000Z"), (2, "2026-01-07T08:00:00.000Z"), (3, "2026-01-13T08:00:00.000Z"))
    picked = pick_daily_snapshots(h, have=set(), today=date(2026, 12, 5))
    assert picked == {date(2026, 1, 7): 2, date(2026, 1, 13): 3}


def test_already_stored_days_skipped():
    h = hist((1, "2026-12-04T08:00:00.000Z"), (3, "2026-12-05T09:00:00.000Z"))
    assert pick_daily_snapshots(h, have={date(2026, 12, 4)}, today=date(2026, 12, 5)) == {date(2026, 12, 5): 3}


def test_collect_writes_daily_and_index_valid_schema(tmp_path):
    snap = (FIX / "deepstate_snapshot.geojson").read_bytes()
    routes = {DS_SRC["urls"]["history"]: json.dumps(hist((7, "2026-12-05T09:00:00.000Z"))).encode(),
              "https://deepstatemap.live/api/history/7/geojson": snap}
    c = ctx(tmp_path, routes, {"deepstate": DS_SRC})
    files = DeepStateCollector().collect(c)
    daily = tmp_path / "front/daily/2026-12-05.geojson"
    assert daily in files
    fc = json.loads(daily.read_text())
    schema = json.loads((SCHEMAS / "front_snapshot.schema.json").read_text())
    jsonschema.validate(fc, schema)
    layers = {f["properties"]["layer"] for f in fc["features"]}
    assert layers == {"occupied", "contested", "ua_counteroffensive"}
    assert len(fc["features"]) == 3  # une géométrie fusionnée par couche
    assert json.loads((tmp_path / "front/index.json").read_text()) == {"days": ["2026-12-05"]}


def test_parse_rejects_unexpected_shape(tmp_path):
    routes = {DS_SRC["urls"]["history"]: json.dumps(hist((7, "2026-12-05T09:00:00.000Z"))).encode(),
              "https://deepstatemap.live/api/history/7/geojson": b'{"type":"Nope"}'}
    with pytest.raises(ValueError):
        DeepStateCollector().collect(ctx(tmp_path, routes, {"deepstate": DS_SRC}))
    assert not (tmp_path / "front/daily/2026-12-05.geojson").exists()


def test_prune_keeps_one_per_week_after_365_days(tmp_path):
    d = tmp_path / "daily"
    d.mkdir()
    for day in ["2025-01-06", "2025-01-08", "2025-01-10", "2026-11-30", "2026-12-01"]:
        (d / f"{day}.geojson").write_text("{}")
    prune_daily(d, date(2026, 12, 5))
    assert sorted(p.stem for p in d.iterdir()) == ["2025-01-10", "2026-11-30", "2026-12-01"]


def test_isw_writes_layers_with_source_date(tmp_path):
    base = "https://services5.arcgis.com/S/arcgis/rest/services"
    src = {"name": "ISW", "declared_by": "independent", "hosts": ["services5.arcgis.com"],
           "urls": {"site": "https://understandingwar.org",
                    "layers": {"claimed": f"{base}/C/FeatureServer/0", "infiltration": f"{base}/I/FeatureServer/0"}}}
    q = "/query?where=1%3D1&outFields=OBJECTID&outSR=4326&f=geojson"
    routes = {f"{base}/C/FeatureServer/0?f=json": (FIX / "isw_claimed_layer.json").read_bytes(),
              f"{base}/I/FeatureServer/0?f=json": (FIX / "isw_claimed_layer.json").read_bytes(),
              f"{base}/C/FeatureServer/0{q}": (FIX / "isw_claimed.geojson").read_bytes(),
              f"{base}/I/FeatureServer/0{q}": (FIX / "isw_infiltration.geojson").read_bytes()}
    files = IswCollector().collect(ctx(tmp_path, routes, {"isw": src}))
    fc = json.loads((tmp_path / "front/isw.geojson").read_text())
    assert files == [tmp_path / "front/isw.geojson"]
    assert {f["properties"]["layer"] for f in fc["features"]} == {"claimed", "infiltration"}
    assert all(f["properties"]["source_updated"].startswith("2026-") for f in fc["features"])
    jsonschema.validate(fc, json.loads((SCHEMAS / "front_snapshot.schema.json").read_text()))
