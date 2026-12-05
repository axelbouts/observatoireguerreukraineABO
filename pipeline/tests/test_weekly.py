import json
from pathlib import Path

import jsonschema
import pytest

from pipeline.geo.weekly import compute_weekly

SCHEMAS = Path(__file__).parents[1] / "schemas"


def box(x0, y0, x1, y1):
    return {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def write_day(d: Path, day: str, geom):
    d.mkdir(parents=True, exist_ok=True)
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": geom, "properties": {
        "layer": "occupied", "source": {"name": "t", "url": "https://t"}, "declared_by": "independent", "date": day}}]}
    (d / f"{day}.geojson").write_text(json.dumps(fc))


def sectors(path: Path, *named):
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": n}, "geometry": g} for n, g in named]}))
    return path


def test_ru_gain_and_ua_gain(tmp_path):
    d = tmp_path / "daily"
    write_day(d, "2026-11-23", box(37.0, 48.0, 37.1, 48.1))   # semaine 2026-W48
    write_day(d, "2026-11-30", box(37.05, 48.0, 37.15, 48.1))  # semaine 2026-W49 (lundi)
    out = compute_weekly(d, sectors(tmp_path / "s.geojson"))
    w = out["weeks"]
    assert [x["week"] for x in w] == ["2026-W48", "2026-W49"]
    assert w[0]["delta_km2"] is None
    # bande de 0.05° x 0.1° à 48°N ≈ 3.72 km x 11.12 km ≈ 41.4 km²
    assert w[1]["delta_km2"]["ru_gain"] == pytest.approx(41.4, rel=0.01)
    assert w[1]["delta_km2"]["ua_gain"] == pytest.approx(41.4, rel=0.01)
    assert w[1]["occupied_km2"] == pytest.approx(82.8, rel=0.01)
    jsonschema.validate(out, json.loads((SCHEMAS / "front_weekly.schema.json").read_text()))


def test_sector_split(tmp_path):
    d = tmp_path / "daily"
    write_day(d, "2026-11-23", box(37.0, 48.0, 37.1, 48.1))
    write_day(d, "2026-11-30", box(37.0, 48.0, 37.2, 48.1))  # gain de 37.1 à 37.2
    s = sectors(tmp_path / "s.geojson", ("Ouest", box(36.0, 47.0, 37.15, 49.0)), ("Est", box(37.15, 47.0, 38.0, 49.0)))
    w = compute_weekly(d, s)["weeks"][1]
    assert w["sectors"]["Ouest"]["ru_gain"] == pytest.approx(41.4, rel=0.01)
    assert w["sectors"]["Est"]["ru_gain"] == pytest.approx(41.4, rel=0.01)
    assert w["sectors"]["Est"]["ua_gain"] == 0
    assert w["sectors"]["Est"]["occupied_km2"] == pytest.approx(41.4, rel=0.01)


def test_week_uses_last_available_snapshot(tmp_path):
    d = tmp_path / "daily"
    write_day(d, "2026-11-16", box(37.0, 48.0, 37.1, 48.1))   # W47
    write_day(d, "2026-11-18", box(37.0, 48.0, 37.15, 48.1))  # W47, plus récent → retenu
    write_day(d, "2026-12-01", box(37.0, 48.0, 37.2, 48.1))   # W49 (W48 absente)
    w = compute_weekly(d, sectors(tmp_path / "s.geojson"))["weeks"]
    assert [(x["week"], x["snapshot"]) for x in w] == [("2026-W47", "2026-11-18"), ("2026-W49", "2026-12-01")]
    assert w[1]["delta_km2"]["ru_gain"] == pytest.approx(41.4, rel=0.01)


def test_invalid_geometry_repaired(tmp_path):
    d = tmp_path / "daily"
    bowtie = {"type": "Polygon", "coordinates": [[[37.0, 48.0], [37.1, 48.1], [37.1, 48.0], [37.0, 48.1], [37.0, 48.0]]]}
    write_day(d, "2026-11-23", bowtie)
    write_day(d, "2026-11-30", box(37.0, 48.0, 37.1, 48.1))
    w = compute_weekly(d, sectors(tmp_path / "s.geojson"))["weeks"]
    assert w[1]["delta_km2"]["ru_gain"] > 0
