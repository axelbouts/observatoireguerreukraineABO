import json
from datetime import date

from shapely.geometry import shape

from pipeline.collectors.battles import circle
from pipeline.collectors.front_frames import FrontFramesCollector
from pipeline.core import Context
from pipeline.geo.weekly import km2
from pipeline.validate import validate_files


def square(lon, lat, d):
    return {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d],
                                                [lon - d, lat + d], [lon - d, lat - d]]]}


def snap(path, occupied, contested=None):
    feats = [{"type": "Feature", "properties": {"layer": "occupied"}, "geometry": g} for g in occupied]
    if contested:
        feats.append({"type": "Feature", "properties": {"layer": "contested"}, "geometry": contested})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


BIG = square(37.9, 48.5, 0.8)          # couvre toute la zone de Kostiantynivka
GAIN = square(39.5, 48.5, 0.018)        # ≈ 10,6 km², disjoint de BIG


def run(tmp_path):
    daily = tmp_path / "front" / "daily"
    daily.mkdir(parents=True)
    (tmp_path / "battles").mkdir()
    snap(daily / "2024-01-07.geojson", [BIG])
    snap(daily / "2026-11-29.geojson", [BIG], contested=square(37.6, 48.6, 0.05))
    snap(daily / "2026-12-06.geojson", [BIG, GAIN])
    (tmp_path / "battles" / "battles.yaml").write_text("""items:
  - {id: kostiantynivka, name: K, since: "2024-10-01", center: [37.68, 48.53], radius_km: 16, summary: s,
     localities: []}
""")
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources={}, fetch=None)
    return FrontFramesCollector().collect(ctx)


def mp(coords):
    return shape({"type": "MultiPolygon", "coordinates": coords})


def flat(x):
    if isinstance(x, list):
        for y in x:
            yield from flat(y)
    else:
        yield x


def test_overview_frame_is_compact_and_rounded(tmp_path):
    run(tmp_path)
    p = tmp_path / "front/frames/w/2026-11-29.json"
    f = json.loads(p.read_text())
    assert f["date"] == "2026-11-29"
    assert set(f["layers"]) == {"occupied", "contested", "gained", "lost"}
    assert all(round(v, 3) == v for v in flat(f["layers"]["occupied"]))
    assert f["layers"]["contested"] and p.stat().st_size < 60_000


def test_gained_is_difference_between_weeks(tmp_path):
    run(tmp_path)
    f = json.loads((tmp_path / "front/frames/w/2026-12-06.json").read_text())
    assert 8 < km2(mp(f["layers"]["gained"])) < 12
    assert f["layers"]["lost"] == []
    first = json.loads((tmp_path / "front/frames/w/2024-01-07.json").read_text())
    assert first["layers"]["gained"] == [] and first["layers"]["lost"] == []


def test_battle_file_clipped_to_twice_radius(tmp_path):
    run(tmp_path)
    b = json.loads((tmp_path / "front/frames/b/kostiantynivka.json").read_text())
    assert [fr["date"] for fr in b["frames"]] == ["2026-11-29", "2026-12-06"]  # 2024-01-07 < since − 26 semaines
    zone = circle(37.68, 48.53, 32.5)
    for fr in b["frames"]:
        assert mp(fr["occupied"]).within(zone)
    assert 2900 < km2(mp(b["frames"][0]["occupied"])) < 3300   # disque de 32 km ≈ 3217 km²
    w, s, e, n = b["bbox"]
    assert w < 37.68 < e and s < 48.53 < n


def test_index_lists_dates_and_battles(tmp_path):
    run(tmp_path)
    idx = json.loads((tmp_path / "front/frames/index.json").read_text())
    assert idx["dates"] == ["2024-01-07", "2026-11-29", "2026-12-06"]
    entry = idx["battles"]["kostiantynivka"]
    assert entry["file"] == "front/frames/b/kostiantynivka.json"
    assert entry["bytes"] == (tmp_path / entry["file"]).stat().st_size


def test_stale_week_files_removed(tmp_path):
    run(tmp_path)
    stale = tmp_path / "front/frames/w/2020-01-05.json"
    stale.write_text("{}")
    run_again = FrontFramesCollector().collect(
        Context(data_dir=tmp_path, today=date(2026, 12, 6), sources={}, fetch=None))
    assert not stale.exists() and run_again


def test_frames_validate_against_schemas(tmp_path):
    run(tmp_path)
    rels = ["front/frames/index.json", "front/frames/w/2026-12-06.json", "front/frames/b/kostiantynivka.json"]
    assert validate_files(tmp_path, rels) == []
    from pipeline.validate import _schema_for
    assert all(_schema_for(r) for r in rels)
