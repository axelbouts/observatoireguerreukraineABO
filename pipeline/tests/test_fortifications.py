import json
from datetime import date

from shapely.geometry import LineString, MultiLineString, Point

from pipeline.collectors.fortifications import (
    FortificationsCollector,
    append_history,
    simplify_m,
    to_m,
)
from pipeline.core import Context
from pipeline.validate import validate_files


def box(w, s, e, n):
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


# fausse Ukraine jusqu'à 39° E (au-delà : la Russie) ; territoire occupé 37,5–38,5° E ; ligne de contact à 37,5° E
UKRAINE = box(30, 45, 39, 52)
OCCUPIED = box(37.5, 47.5, 38.5, 48.5)
FRONTLINE = [[[37.5, 47.5], [37.5, 48.5]]]
SECTOR = box(37.4, 47.4, 38.6, 48.6)


def vline(lon, lat0=47.9, lat1=48.0):
    return [[lon, lat0], [lon, lat1]]


LINES = {
    "first": vline(37.527),            # ≈ 2 km derrière la ligne
    "second": vline(37.7),             # ≈ 15 km
    "rear": vline(38.1),               # ≈ 45 km
    "ua": vline(37.3),                 # territoire tenu par l'Ukraine, ≈ 15 km de la zone occupée : retiré
    "cross": [[37.45, 48.2], [37.55, 48.2]],  # à cheval sur la ligne : seule la partie occupée (± 500 m) reste
    "russia": vline(39.5),             # en Russie : gardé (arrière)
    "ua_border": vline(38.98),         # Ukraine, ≈ 1,5 km de la frontière, loin de la zone occupée : retiré
}


def setup(tmp_path, lines=None):
    d = "2026-12-04"
    (tmp_path / "front" / "frames" / "w").mkdir(parents=True)
    (tmp_path / "front" / "frames" / "index.json").write_text(json.dumps({"updated": d, "dates": [d], "battles": {}}))
    (tmp_path / "front" / "frames" / "w" / f"{d}.json").write_text(json.dumps({
        "date": d, "layers": {"occupied": [OCCUPIED], "contested": [], "gained": [], "lost": []},
        "frontline": FRONTLINE}))
    (tmp_path / "geo").mkdir()
    (tmp_path / "geo" / "oblasts.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"iso": "UA-14"}, "geometry": {"type": "Polygon", "coordinates": UKRAINE}}]}))
    (tmp_path / "forces").mkdir()
    (tmp_path / "forces" / "sectors.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Test"}, "geometry": {"type": "Polygon", "coordinates": SECTOR}}]}))
    src = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"Name": "trenches"},
           "geometry": {"type": "MultiLineString", "coordinates": list((lines or LINES).values())}}]}
    return json.dumps(src).encode()


def run(tmp_path, raw, today=date(2026, 12, 6)):
    sources = {"fortifications": {"name": "DeepStateMap (lignes de défense)", "declared_by": "independent",
                                  "urls": {"site": "https://deepstatemap.live",
                                           "data": "https://deepstatemap.live/simple_trenches.geojson"}}}
    ctx = Context(data_dir=tmp_path, today=today, sources=sources, fetch=lambda url: raw)
    files = FortificationsCollector().collect(ctx)
    return files, json.loads((tmp_path / "front" / "fortifications.json").read_text())


def all_points(out):
    return [Point(p) for band in out["lines"].values() for line in band["coordinates"] for p in line]


def test_classifies_by_depth_from_contact_line(tmp_path):
    _, out = run(tmp_path, setup(tmp_path))
    lons = {k: sorted({p[0] for line in v["coordinates"] for p in line}) for k, v in out["lines"].items()}
    assert 37.527 in lons["first"] and 37.7 in lons["second"] and 38.1 in lons["rear"] and 39.5 in lons["rear"]
    assert 37.7 not in lons["first"] and 38.1 not in lons["second"]
    km = out["stats"]["km"]
    assert 11 < km["first"] < 18          # 11,1 km (ligne à 2 km) + ≈ 4 km du morceau à cheval
    assert abs(km["second"] - 11.1) < 0.3 and abs(km["rear"] - 22.2) < 0.5
    assert km["total"] == round(km["first"] + km["second"] + km["rear"], 1)
    assert out["stats"]["sectors"]["Test"]["rear"] < km["rear"]   # la ligne en Russie est hors secteur
    assert out["source"]["declared_by"] == "independent" and out["front_date"] == "2026-12-04"


def test_safety_filter_drops_ukrainian_held_territory(tmp_path):
    _, out = run(tmp_path, setup(tmp_path))
    pts = all_points(out)
    assert not any(abs(p.x - 37.3) < 1e-6 for p in pts)      # 15 km côté ukrainien
    assert not any(abs(p.x - 38.98) < 1e-6 for p in pts)     # près de la frontière, mais en Ukraine
    # rien de gardé à plus de ≈ 500 m de la zone occupée côté ukrainien
    occ_m = to_m(MultiLineString([[(37.5, 47.5), (37.5, 48.5)]]))
    for p in pts:
        if p.x < 37.5:
            assert to_m(p).distance(occ_m) <= 510
    cross = [line for line in out["lines"]["first"]["coordinates"] if abs(line[0][1] - 48.2) < 1e-3]
    assert cross and min(p[0] for line in cross for p in line) > 37.49


def test_drops_everything_ukrainian_even_without_a_front_line(tmp_path):
    raw = setup(tmp_path, {"ua": vline(37.3), "ua2": vline(36.0)})
    _, out = run(tmp_path, raw)
    assert out["stats"]["km"]["total"] == 0 and all(not v["coordinates"] for v in out["lines"].values())


def test_simplify_removes_jitter_below_20_m_and_rounds():
    # 101 points alignés avec un bruit de ≈ 5 m : il ne reste que les extrémités
    coords = [(37.0 + i * 0.001, 48.0 + (0.00004 if i % 2 else 0)) for i in range(101)]
    out = simplify_m(to_m(LineString(coords)))
    assert len(out) == 1 and len(out[0]) == 2
    assert out[0][0] == [37.0, 48.0] and all(len(str(v).split(".")[-1]) <= 5 for p in out[0] for v in p)
    # un vrai coude (≈ 1 km) est conservé
    bent = simplify_m(to_m(LineString([(37.0, 48.0), (37.01, 48.01), (37.02, 48.0)])))
    assert len(bent[0]) == 3


def test_history_append_is_idempotent():
    km1 = {"first": 1.0, "second": 2.0, "rear": 3.0, "total": 6.0}
    km2 = {"first": 2.0, "second": 2.0, "rear": 3.0, "total": 7.0}
    h = append_history({"points": []}, "2026-12-06", "a" * 64, km1)
    assert append_history(h, "2026-12-06", "a" * 64, km1) == h
    assert append_history(h, "2026-12-13", "a" * 64, km2) == h            # source inchangée : rien
    same_day = append_history(h, "2026-12-06", "b" * 64, km2)
    assert len(same_day["points"]) == 1 and same_day["points"][0]["km"] == km2
    later = append_history(h, "2026-12-13", "b" * 64, km2)
    assert [p["date"] for p in later["points"]] == ["2026-12-06", "2026-12-13"]


def test_collector_outputs_are_valid_and_history_is_stable(tmp_path):
    raw = setup(tmp_path)
    files, _ = run(tmp_path, raw)
    run(tmp_path, raw, today=date(2026, 12, 7))
    rels = [str(f.relative_to(tmp_path)) for f in files]
    assert rels == ["front/fortifications.json", "front/fortifications_history.json"]
    assert validate_files(tmp_path, rels) == []
    hist = json.loads((tmp_path / "front" / "fortifications_history.json").read_text())
    assert [p["date"] for p in hist["points"]] == ["2026-12-06"]
