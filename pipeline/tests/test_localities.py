import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors import localities
from pipeline.collectors.localities import LocalitiesCollector, parse_ofm_tiles, parse_overpass
from pipeline.core import Context
from pipeline.geo.mvt import tile_points, tiles_for_bbox
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parents[2]
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))


def square(lon, lat, d):
    return {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d],
                                                [lon - d, lat + d], [lon - d, lat - d]]]}


def snap(path, occupied, contested=None):
    feats = [{"type": "Feature", "properties": {"layer": "occupied"}, "geometry": occupied}]
    if contested:
        feats.append({"type": "Feature", "properties": {"layer": "contested"}, "geometry": contested})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def test_parse_overpass():
    items = parse_overpass((FIX / "overpass_places.json").read_bytes())
    assert [i["id"] for i in items] == [1, 2, 3]
    assert items[0] == {"id": 1, "name": "Костянтинівка", "name_en": "Kostiantynivka", "place": "city",
                        "lat": 48.53, "lon": 37.71, "population": 67000}
    assert items[2]["population"] is None
    with pytest.raises(ValueError):
        parse_overpass(b'{"remark": "runtime error"}')


def test_weekly_changes_and_cache(tmp_path):
    daily = tmp_path / "front" / "daily"
    daily.mkdir(parents=True)
    (tmp_path / "forces").mkdir()
    (tmp_path / "forces" / "sectors.geojson").write_text((ROOT / "data/forces/sectors.geojson").read_text())
    snap(daily / "2026-11-15.geojson", square(38.2, 48.5, 0.1))  # Вілла (38.0) hors zone
    snap(daily / "2026-11-22.geojson", square(38.1, 48.5, 0.15))  # Вілла occupée
    snap(daily / "2026-11-29.geojson", square(38.1, 48.5, 0.15), contested=square(37.71, 48.53, 0.02))
    snap(daily / "2026-12-04.geojson", square(38.1, 48.5, 0.15))  # Kostiantynivka redevient ukrainienne
    calls = []

    def fetch(url):
        calls.append(url)
        return (FIX / "overpass_places.json").read_bytes()
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    LocalitiesCollector().collect(ctx)
    paths = LocalitiesCollector().collect(ctx)
    assert len(calls) == 1 and "overpass-api.de" in calls[0]  # répertoire mis en cache
    out = json.loads(paths[0].read_text())
    w = {x["week"]: x for x in out["weeks"]}
    assert [c["name"] for c in w["2026-W47"]["changes"]] == ["Вілла"] and w["2026-W47"]["ru_gained"] == 1
    k = w["2026-W48"]["changes"][0]
    assert (k["name"], k["from"], k["to"], k["reverted"]) == ("Костянтинівка", "ukrainienne", "contestée", False)
    back = w["2026-W49"]["changes"][0]
    assert back["to"] == "ukrainienne" and back["reverted"] is True
    assert out["current"] == {"ukrainienne": 2, "contestée": 0, "occupée": 1}
    assert out["weeks"][0]["week"] == "2026-W49"
    assert validate_files(tmp_path, ["front/localities.json", "geo/settlements.json"]) == []


OFM_TILE = FIX / "ofm_place_12_2476_1415.pbf"  # tuile OpenFreeMap réelle (z12) autour de Kostiantynivka
ONE_TILE = (48.46, 37.62, 48.515, 37.70)  # sud, ouest, nord, est : dans la seule tuile 12/2476/1415


def test_mvt_points_from_real_tile():
    pts = tile_points(OFM_TILE.read_bytes(), "place", 12, 2476, 1415)
    k = next(p for p in pts if p.get("name:en") == "Kostiantynivka")
    assert k["class"] == "town" and abs(k["lon"] - 37.69) < 0.01 and abs(k["lat"] - 48.535) < 0.01
    assert tiles_for_bbox(*ONE_TILE, 12) == [(2476, 1415)]
    assert tiles_for_bbox(48.47, 37.6, 48.5, 37.72, 12) == [(2475, 1415), (2476, 1415), (2477, 1415)]


def test_gazetteer_falls_back_to_openfreemap_tiles(tmp_path, monkeypatch):
    """Overpass injoignable (cas de l'environnement de collecte) : répertoire tiré des tuiles OpenFreeMap, et
    front/localities.json est bien écrit là où la scène le lit."""
    daily = tmp_path / "front" / "daily"
    daily.mkdir(parents=True)
    (tmp_path / "forces").mkdir()
    (tmp_path / "forces" / "sectors.geojson").write_text((ROOT / "data/forces/sectors.geojson").read_text())
    snap(daily / "2026-11-22.geojson", square(39.0, 48.0, 0.1))
    snap(daily / "2026-11-29.geojson", square(37.66, 48.49, 0.02))  # Illinivka occupée
    tilejson = SOURCES["openfreemap_places"]["urls"]["tilejson"]
    calls = []

    def fetch(url):
        calls.append(url)
        if "overpass" in url:
            raise RuntimeError("403 Forbidden")
        if url == tilejson:
            return json.dumps({"tiles": ["https://tiles.openfreemap.org/planet/v/{z}/{x}/{y}.pbf"]}).encode()
        assert url == "https://tiles.openfreemap.org/planet/v/12/2476/1415.pbf"
        return OFM_TILE.read_bytes()

    items = parse_ofm_tiles(fetch, tilejson, ONE_TILE, 12)
    assert {i["place"] for i in items} <= {"city", "town", "village"}
    assert any(i["name"] == "Іллінівка" and i["name_en"] == "Illinivka" for i in items)
    assert all(37.62 <= i["lon"] <= 37.70 for i in items)  # Kostiantynivka, dans la marge de la tuile, est écartée
    assert all(i["id"] < 10**10 for i in items)  # identifiant OSM (celui de la tuile vaut OSM × 10 + type)

    monkeypatch.setattr(localities, "OFM_ZOOM", 12)
    monkeypatch.setattr(localities, "BBOX", ONE_TILE)
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources=SOURCES, fetch=fetch)
    paths = LocalitiesCollector().collect(ctx)
    assert any("overpass" in c for c in calls)
    assert paths[0] == tmp_path / "front" / "localities.json"
    out = json.loads(paths[0].read_text())
    moved = {c["name_en"] for c in out["weeks"][0]["changes"] if c["to"] == "occupée"}
    assert moved == {"Illinivka"}
    assert validate_files(tmp_path, ["front/localities.json", "geo/settlements.json"]) == []


def test_without_any_gazetteer_source_the_error_is_explicit(tmp_path):
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=None)
    with pytest.raises(RuntimeError, match="aucune source"):
        LocalitiesCollector()._gazetteer(ctx)
