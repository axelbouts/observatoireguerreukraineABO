import json
from datetime import date

from pipeline.collectors.battles import BattlesCollector, circle, tempo
from pipeline.core import Context
from pipeline.geo.weekly import km2
from pipeline.validate import validate_files


def square(lon, lat, d):
    return {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d],
                                                [lon - d, lat + d], [lon - d, lat - d]]]}


def snapshot(path, occupied, contested=None):
    feats = [{"type": "Feature", "properties": {"layer": "occupied"}, "geometry": occupied}]
    if contested:
        feats.append({"type": "Feature", "properties": {"layer": "contested"}, "geometry": contested})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def test_circle_area():
    assert abs(km2(circle(37.0, 48.0, 10)) - 314.2) < 2


def test_tempo():
    s = [{"occupied_km2": v} for v in (100, 104, 108, 110, 120)]
    assert tempo(s) == 5.0 and tempo(s[:3]) is None


def test_collector_tracks_localities(tmp_path):
    (tmp_path / "front" / "daily").mkdir(parents=True)
    (tmp_path / "battles").mkdir()
    daily = tmp_path / "front" / "daily"
    snapshot(daily / "2026-11-22.geojson", square(38.2, 48.5, 0.1))
    snapshot(daily / "2026-11-29.geojson", square(38.2, 48.5, 0.1), contested=square(38.0, 48.5, 0.05))
    snapshot(daily / "2026-12-04.geojson", square(38.1, 48.5, 0.15))
    (tmp_path / "battles" / "battles.yaml").write_text("""items:
  - {id: test, name: Test, since: "2026-11-01", center: [38.0, 48.5], radius_km: 20, summary: s,
     localities: [{name: Ville, lon: 38.0, lat: 48.5}, {name: Loin, lon: 37.5, lat: 48.5}]}
""")
    paths = BattlesCollector().collect(Context(data_dir=tmp_path, today=date(2026, 12, 5), sources={}, fetch=None))
    b = json.loads(paths[0].read_text())["battles"][0]
    ville = b["localities"][0]
    assert [h["status"] for h in ville["history"]] == ["ukrainienne", "contestée", "occupée"]
    assert ville["status"] == "occupée" and b["localities"][1]["status"] == "ukrainienne"
    assert len(b["series"]) == 3 and b["series"][-1]["occupied_km2"] > b["series"][0]["occupied_km2"]
    assert validate_files(tmp_path, ["battles/battles.json"]) == []
