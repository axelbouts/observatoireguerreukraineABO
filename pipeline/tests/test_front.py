import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest
import yaml

from pipeline.collectors.front_deepstate import DeepStateCollector, build_snapshot, pick_daily_snapshots, prune_daily
from pipeline.collectors.front_isw import IswCollector
from pipeline.core import Context
from pipeline.geo.normalize import classify_deepstate

FIX = Path(__file__).parent / "fixtures"
SCHEMAS = Path(__file__).parents[1] / "schemas"
RULES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text())["deepstate"]["classify"]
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


def label(name, fill):
    return classify_deepstate({"name": name, "fill": fill}, RULES)


def test_classify_legacy_eras():
    # 2022 (noms ukrainiens) et 2022-2024 (noms anglais) : couleur + noms spéciaux
    assert label("Окуповано", "#a52714") == "occupied"
    assert label("Рубіжне. Території зайняті ворогом", "#a52714") == "occupied"
    assert label("Крим", "#000000") == "occupied"
    assert label("ОРДЛО", "#000000") == "occupied"
    assert label("Окупований Крим /// Occupied Crimea", "#880e4f") == "occupied"
    assert label("Під питанням", "#bcaaa4") == "contested"
    assert label("Звільнено 25.03", "#0288d1") == "ua_counteroffensive"
    assert label("Liberated", "#0f9d58") == "ua_counteroffensive"
    assert label("Придністров'я", "#880e4f") is None
    assert label("Окупована Абхазія. /// Occupied Abkhazia.", "#ff5252") is None
    # ère actuelle : le jeton prime sur la couleur
    assert label("x /// geoJSON.territories.abkhazia", "#a52714") is None


def test_legacy_fixture_has_occupied_and_handles_geometry_collections(tmp_path):
    fc = json.loads((FIX / "deepstate_legacy.geojson").read_text())
    for era in ("ua-2022", "en-2022"):
        raw = {"type": "FeatureCollection", "features": [f for f in fc["features"] if f["properties"]["_era"] == era]}
        snap = build_snapshot(raw, DS_SRC, date(2022, 4, 3))
        assert {f["properties"]["layer"] for f in snap["features"]} >= {"occupied", "ua_counteroffensive"}


def test_bad_snapshot_skipped_others_written(tmp_path):
    snap = (FIX / "deepstate_snapshot.geojson").read_bytes()
    routes = {DS_SRC["urls"]["history"]: json.dumps(hist((6, "2026-12-04T09:00:00.000Z"),
                                                         (7, "2026-12-05T09:00:00.000Z"))).encode(),
              "https://deepstatemap.live/api/history/6/geojson": b'{"type":"FeatureCollection","features":[]}',
              "https://deepstatemap.live/api/history/7/geojson": snap}
    DeepStateCollector().collect(ctx(tmp_path, routes, {"deepstate": DS_SRC}))
    assert json.loads((tmp_path / "front/index.json").read_text())["days"] == ["2026-12-05"]


def test_one_snapshot_per_day_latest_wins():
    h = hist((1, "2026-12-04T08:00:00.000Z"), (2, "2026-12-04T18:00:00.000Z"), (3, "2026-12-05T09:00:00.000Z"))
    picked = pick_daily_snapshots(h, have={}, today=date(2026, 12, 5))
    assert picked == {date(2026, 12, 4): 2, date(2026, 12, 5): 3}


def test_backfill_one_per_week_before_60_days():
    h = hist((1, "2026-01-05T08:00:00.000Z"), (2, "2026-01-07T08:00:00.000Z"), (3, "2026-01-13T08:00:00.000Z"))
    picked = pick_daily_snapshots(h, have={}, today=date(2026, 12, 5))
    assert picked == {date(2026, 1, 7): 2, date(2026, 1, 13): 3}


def test_already_stored_days_skipped():
    h = hist((1, "2026-12-04T08:00:00.000Z"), (3, "2026-12-05T09:00:00.000Z"))
    assert pick_daily_snapshots(h, have={date(2026, 12, 4): 1}, today=date(2026, 12, 5)) == {date(2026, 12, 5): 3}


def test_later_snapshot_same_day_replaces_stored_file():
    h = hist((3, "2026-12-05T04:00:00.000Z"), (4, "2026-12-05T16:00:00.000Z"))
    assert pick_daily_snapshots(h, have={date(2026, 12, 5): 3}, today=date(2026, 12, 6)) == {date(2026, 12, 5): 4}
    assert pick_daily_snapshots(h, have={date(2026, 12, 5): 4}, today=date(2026, 12, 6)) == {}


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
    assert json.loads((tmp_path / "front/index.json").read_text()) == {"days": ["2026-12-05"], "ids": {"2026-12-05": 7}}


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
    isw = IswCollector()
    files = isw.collect(ctx(tmp_path, routes, {"isw": src}))
    assert isw.data_date.startswith("2026-")  # date d'édition de la source, pas de la collecte
    fc = json.loads((tmp_path / "front/isw.geojson").read_text())
    assert files == [tmp_path / "front/isw.geojson"]
    assert {f["properties"]["layer"] for f in fc["features"]} == {"claimed", "infiltration"}
    assert all(f["properties"]["source_updated"].startswith("2026-") for f in fc["features"])
    jsonschema.validate(fc, json.loads((SCHEMAS / "front_snapshot.schema.json").read_text()))
