import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors.localities import LocalitiesCollector, parse_overpass
from pipeline.core import Context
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
