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


def box(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


# fausse Ukraine : sa frontière est passe à 38,7° (bord est de BIG) ; GAIN (39,5°) est sur une île à part
UKRAINE = [box(30, 46, 38.7, 52), box(39.3, 48.3, 40, 48.7)]


def oblasts(tmp_path):
    (tmp_path / "geo").mkdir(exist_ok=True)
    (tmp_path / "geo" / "oblasts.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"iso": f"UA-{i}"}, "geometry": g} for i, g in enumerate(UKRAINE)]}))


def run(tmp_path, snaps=None):
    daily = tmp_path / "front" / "daily"
    daily.mkdir(parents=True, exist_ok=True)
    (tmp_path / "battles").mkdir(exist_ok=True)
    oblasts(tmp_path)
    for day, occ in (snaps or {"2024-01-07": [BIG], "2026-11-29": None, "2026-12-06": [BIG, GAIN]}).items():
        if occ is None:
            snap(daily / f"{day}.geojson", [BIG], contested=square(37.6, 48.6, 0.05))
        else:
            snap(daily / f"{day}.geojson", occ)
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
    assert all(round(v, 4) == v for v in flat(f["layers"]["occupied"]))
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


def ml(coords):
    return shape({"type": "MultiLineString", "coordinates": coords})


def test_frontline_is_contact_line_only(tmp_path):
    """Le contour de BIG longe la frontière à l'est : seuls les trois autres côtés sont la ligne de front."""
    run(tmp_path)
    f = json.loads((tmp_path / "front/frames/w/2026-11-29.json").read_text())
    line = ml(f["frontline"])
    assert not line.is_empty
    assert all(x < 38.68 for x, _ in (c for g in f["frontline"] for c in g))
    assert 3 * 1.6 * 0.9 < line.length < 3 * 1.6 * 1.05   # ouest + nord + sud de BIG (degrés)
    assert all(round(v, 4) == v for v in flat(f["frontline"]))


def test_frontline_ignores_small_border_artifacts(tmp_path):
    """Une poche collée à la frontière, ni longue ni profonde, n'est pas une ligne de front."""
    run(tmp_path, {"2026-11-29": [square(30.04, 50, 0.02)]})
    f = json.loads((tmp_path / "front/frames/w/2026-11-29.json").read_text())
    assert f["frontline"] == []


def test_battle_frontline_never_follows_clip_circle(tmp_path):
    east = box(37.68, 47.5, 38.7, 49.5)   # moitié est de la zone occupée : front vertical à 37,68°
    run(tmp_path, {"2026-11-29": [east], "2026-12-06": [box(37.60, 47.5, 38.7, 49.5)]})
    b = json.loads((tmp_path / "front/frames/b/kostiantynivka.json").read_text())
    first, second = b["frames"]
    assert first["frontline"] and all(abs(x - 37.68) < 1e-3 for g in first["frontline"] for x, _ in g)
    assert ml(first["frontline"]).length < 0.62  # corde de 64 km ≈ 0,58° de latitude
    assert first["gained"] == [] and first["lost"] == []
    assert 300 < km2(mp(second["gained"])) < 420 and second["lost"] == []
    zone = circle(37.68, 48.53, 32.5)
    assert mp(second["gained"]).within(zone)


def test_battle_lost_when_front_recedes(tmp_path):
    run(tmp_path, {"2026-11-29": [box(37.60, 47.5, 38.7, 49.5)], "2026-12-06": [box(37.68, 47.5, 38.7, 49.5)]})
    b = json.loads((tmp_path / "front/frames/b/kostiantynivka.json").read_text())
    assert b["frames"][1]["gained"] == [] and 300 < km2(mp(b["frames"][1]["lost"])) < 420


def test_without_oblasts_whole_outline_is_kept(tmp_path):
    run(tmp_path)
    (tmp_path / "geo" / "oblasts.geojson").unlink()
    FrontFramesCollector().collect(Context(data_dir=tmp_path, today=date(2026, 12, 6), sources={}, fetch=None))
    f = json.loads((tmp_path / "front/frames/w/2026-11-29.json").read_text())
    assert ml(f["frontline"]).length > 4 * 1.6 * 0.9


def left_of(a, b, d=0.01):
    """Point à gauche du milieu du segment a→b (le sens de parcours compte)."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = (dx * dx + dy * dy) ** 0.5
    return mx - dy / n * d, my + dx / n * d


def test_frontline_has_occupied_territory_on_its_left(tmp_path):
    """La scène dessine un dégradé du côté occupé (décalage de ligne à gauche) : le sens de la ligne est fixé,
    quel que soit le sens des anneaux dans la source (ici un anneau horaire et un trou)."""
    cw = {"type": "Polygon", "coordinates": [list(reversed(BIG["coordinates"][0])),
                                             [[37.5, 48.4], [37.5, 48.6], [37.7, 48.6], [37.7, 48.4], [37.5, 48.4]]]}
    run(tmp_path, {"2026-11-29": [cw], "2026-12-06": [BIG]})
    occ = shape(cw)
    for path in ("front/frames/w/2026-11-29.json", "front/frames/w/2026-12-06.json"):
        f = json.loads((tmp_path / path).read_text())
        segs = [(a, b) for g in f["frontline"] for a, b in zip(g, g[1:], strict=False)]
        assert segs
        inside = sum(shape({"type": "Point", "coordinates": left_of(a, b)}).within(occ) for a, b in segs)
        assert inside == len(segs), path
    b = json.loads((tmp_path / "front/frames/b/kostiantynivka.json").read_text())
    segs = [(p, q) for g in b["frames"][0]["frontline"] for p, q in zip(g, g[1:], strict=False)]
    assert segs and all(shape({"type": "Point", "coordinates": left_of(p, q, 0.002)}).within(occ) for p, q in segs)
