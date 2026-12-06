import json
from datetime import date
from pathlib import Path

import jsonschema
import pytest
from shapely.geometry import box

from pipeline.collectors.attack_directions import arrow_bearing, attack_file, destination, parse_arrows, toward
from pipeline.collectors.front_deepstate import DeepStateCollector, build_snapshot
from pipeline.tests.test_front import DS_SRC, ctx, hist
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SCHEMAS = Path(__file__).parents[1] / "schemas"


def arrow(lon, lat, icon, name="Напрямок удару /// Direction of attack /// geoJSON.status.attack_direction\n"):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat, 0]},
            "properties": {"name": name, "description": f"{{icon=arrow_{icon}}}", "styleUrl": "#icon-1899-0288D1"}}


@pytest.mark.parametrize(("icon", "bearing"), [(4, 90), (8, 180), (12, 270), (16, 0), (1, 22.5), (14, 315)])
def test_arrow_icon_to_bearing(icon, bearing):
    # icônes du site DeepState (images/custom/arrow_N.png) : pas de 22,5° dans le sens horaire, arrow_16 au nord
    assert arrow_bearing(icon) == bearing


@pytest.mark.parametrize("icon", [0, 17, -1])
def test_unknown_arrow_icon_rejected(icon):
    with pytest.raises(ValueError):
        arrow_bearing(icon)


def test_destination_moves_along_bearing():
    x, y = destination(37.0, 48.0, 90, 10)
    assert x > 37.1 and abs(y - 48.0) < 1e-9
    x, y = destination(37.0, 48.0, 0, 11.057)
    assert abs(y - 48.1) < 1e-6 and x == 37.0


def test_toward_uses_occupied_side():
    occ = box(37.0, 47.0, 39.0, 49.0)  # territoire occupé à l'est de 37° E
    assert toward(occ, 37.01, 48.0, arrow_bearing(12)) == "ukrainian_held"  # vers l'ouest : sort de la zone occupée
    assert toward(occ, 37.01, 48.0, arrow_bearing(4)) == "occupied"  # vers l'est : s'y enfonce
    assert toward(occ, 36.99, 48.0, arrow_bearing(11)) == "ukrainian_held"  # juste devant la ligne


def test_parse_arrows_keeps_only_attack_directions():
    raw = {"features": [arrow(37.5, 48.5, 12), arrow(37.6, 48.6, 3, name="Аеродром /// geoJSON.airfield.x"),
                        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [30, 50]},
                         "properties": {"name": "Київ", "description": "{icon=ukrainecapital}"}},
                        arrow(37.7, 48.7, 99)]}
    out = parse_arrows(raw)
    assert out == [{"lon": 37.5, "lat": 48.5, "icon": 12, "bearing": 270.0, "style": "0288D1"}]


def test_fixture_arrow_points_out_of_occupied_territory():
    raw = json.loads((FIX / "deepstate_snapshot.geojson").read_text())
    snap = build_snapshot(raw, DS_SRC, date(2026, 12, 5))
    from shapely.geometry import shape
    occ = next(shape(f["geometry"]) for f in snap["features"] if f["properties"]["layer"] == "occupied")
    out = attack_file(raw, DS_SRC, date(2026, 12, 5), occ)
    jsonschema.validate(out, json.loads((SCHEMAS / "front_attack_directions.schema.json").read_text()))
    assert len(out["arrows"]) == 1
    assert out["arrows"][0]["bearing"] == 337.5 and out["arrows"][0]["toward"] == "ukrainian_held"
    assert out["declared_by"] == "independent"


def test_collector_writes_arrows_and_backfills_stored_days(tmp_path):
    snap = (FIX / "deepstate_snapshot.geojson").read_bytes()
    routes = {DS_SRC["urls"]["history"]: json.dumps(hist((6, "2026-12-04T09:00:00.000Z"),
                                                         (7, "2026-12-05T09:00:00.000Z"))).encode(),
              "https://deepstatemap.live/api/history/6/geojson": snap,
              "https://deepstatemap.live/api/history/7/geojson": snap}
    # 2026-12-04 déjà stocké (id connu) mais sans flèches : re-téléchargé une fois pour les extraire
    (tmp_path / "front/daily").mkdir(parents=True)
    (tmp_path / "front/daily/2026-12-04.geojson").write_text(json.dumps(build_snapshot(json.loads(snap), DS_SRC,
                                                                                         date(2026, 12, 4))))
    (tmp_path / "front/index.json").write_text(json.dumps({"days": ["2026-12-04"], "ids": {"2026-12-04": 6}}))
    c = ctx(tmp_path, routes, {"deepstate": DS_SRC})
    files = DeepStateCollector().collect(c)
    adir = tmp_path / "front/attack_directions"
    assert adir / "2026-12-05.json" in files and adir / "2026-12-04.json" in files
    assert json.loads((adir / "index.json").read_text())["days"] == ["2026-12-04", "2026-12-05"]
    rels = [str(p.relative_to(tmp_path)) for p in files]
    assert validate_files(tmp_path, rels) == []
    assert sum("/6/" in u for u in c.calls) == 1
    # deuxième passage : rien à rattraper
    c2 = ctx(tmp_path, routes, {"deepstate": DS_SRC})
    DeepStateCollector().collect(c2)
    assert not any("/geojson" in u for u in c2.calls)


def test_arrow_files_pruned_with_daily_snapshots(tmp_path):
    from pipeline.collectors.attack_directions import write_attack_index
    (tmp_path / "front/daily").mkdir(parents=True)
    (tmp_path / "front/attack_directions").mkdir(parents=True)
    (tmp_path / "front/daily/2026-12-05.geojson").write_text("{}")
    for d in ("2026-12-04", "2026-12-05"):
        (tmp_path / f"front/attack_directions/{d}.json").write_text("{}")
    write_attack_index(tmp_path / "front", date(2026, 12, 6))
    assert not (tmp_path / "front/attack_directions/2026-12-04.json").exists()
    assert json.loads((tmp_path / "front/attack_directions/index.json").read_text())["days"] == ["2026-12-05"]
