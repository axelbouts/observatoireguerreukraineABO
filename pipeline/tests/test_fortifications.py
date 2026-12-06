import io
import json
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import LineString, MultiLineString, Point, box

from pipeline.collectors import fortifications as F
from pipeline.collectors.fortifications import (
    FortificationsCollector,
    append_history,
    classify,
    simplify_m,
    tile_area,
    tile_bounds,
    tile_lines,
    tiles_for,
    to_m,
)
from pipeline.core import Context
from pipeline.net import Fetched
from pipeline.validate import validate_files

# Pixels réels d'une tuile DeepStateMap (z10/613/358, 128 × 128) : en haut un fossé antichar (jaune), des dents de
# dragon (cyan) et des tranchées (orange) ; en bas le filigrane « DeepStateMap.live » et le début d'autres tracés.
TILE = (Path(__file__).parent / "fixtures" / "deepstate_trenches_tile.webp").read_bytes()
TILE_URL = "https://st2.deepstatemap.live/trenches/{z}/{x}/{y}.webp"


def poly(w, s, e, n):
    return [[[w, s], [e, s], [e, n], [w, n], [w, s]]]


# fausse Ukraine jusqu'à 39° E (au-delà : la Russie) ; territoire occupé 37,5–38,5° E ; ligne de contact à 37,5° E
UKRAINE = poly(30, 45, 39, 52)
OCCUPIED = poly(37.5, 47.5, 38.5, 48.5)
FRONTLINE = [[[37.5, 47.5], [37.5, 48.5]]]
SECTOR = poly(37.4, 47.4, 38.6, 48.6)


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
    (tmp_path / "front" / "frames" / "w").mkdir(parents=True, exist_ok=True)
    (tmp_path / "front" / "frames" / "index.json").write_text(json.dumps({"updated": d, "dates": [d], "battles": {}}))
    (tmp_path / "front" / "frames" / "w" / f"{d}.json").write_text(json.dumps({
        "date": d, "layers": {"occupied": [OCCUPIED], "contested": [], "gained": [], "lost": []},
        "frontline": FRONTLINE}))
    (tmp_path / "geo").mkdir(exist_ok=True)
    (tmp_path / "geo" / "oblasts.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"iso": "UA-14"}, "geometry": {"type": "Polygon", "coordinates": UKRAINE}}]}))
    (tmp_path / "forces").mkdir(exist_ok=True)
    (tmp_path / "forces" / "sectors.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": "Test"}, "geometry": {"type": "Polygon", "coordinates": SECTOR}}]}))
    src = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"Name": "trenches"},
           "geometry": {"type": "MultiLineString", "coordinates": list((lines or LINES).values())}}]}
    return json.dumps(src).encode()


def sources(tiles=False):
    urls = {"site": "https://deepstatemap.live", "data": "https://deepstatemap.live/simple_trenches.geojson"}
    if tiles:
        urls["tiles"] = TILE_URL
    return {"fortifications": {"name": "DeepStateMap (lignes de défense)", "declared_by": "independent", "urls": urls}}


def run(tmp_path, raw, today=date(2026, 12, 6), tiles=False, fetch=None, split_bytes=F.SPLIT_GZIP_BYTES):
    ctx = Context(data_dir=tmp_path, today=today, sources=sources(tiles), fetch=fetch or (lambda url: raw))
    files = FortificationsCollector(pause=0, split_bytes=split_bytes).collect(ctx)
    return files, json.loads((tmp_path / "front" / "fortifications.json").read_text())


def _blank_tile():
    buf = io.BytesIO()
    Image.new("RGBA", (128, 128), (0, 0, 0, 0)).save(buf, "WEBP", lossless=True)
    return buf.getvalue()


BLANK = _blank_tile()
# tuiles z10 encrées dans les tests : l'une à cheval sur la ligne de contact (37,27–37,62° E), l'autre en zone occupée
INKED_Z10 = {(618, 355), (619, 355)}


def tile_fetch(raw_vector, log, fail=False, fail_zoom=None):
    """Tuile réelle pour les tuiles z10 de INKED_Z10 et toutes les tuiles filles demandées ; vide ailleurs."""
    def fetch(url):
        log.append(url)
        if "/trenches/" in url:
            z, x, y = (int(v) for v in url.split("/trenches/")[1].removesuffix(".webp").split("/"))
            if fail or z == fail_zoom:
                raise OSError("refusé")
            inked = z > 10 or (x, y) in INKED_Z10
            return Fetched(TILE if inked else BLANK, {"Last-Modified": "Thu, 03 Dec 2026 02:00:02 GMT"})
        return raw_vector
    return fetch


def zooms(log):
    return [int(u.split("/trenches/")[1].split("/")[0]) for u in log if "/trenches/" in u]


def all_points(out):
    return [Point(p) for band in out["lines"].values() for coords in band.values() for line in coords for p in line]


# --- Vecteur de secours (2024) : classement et règle de sécurité -------------------------------------------------

def test_classifies_by_depth_from_contact_line(tmp_path):
    _, out = run(tmp_path, setup(tmp_path))
    assert out["method"] == "vector-2024" and out["source_date"] == "2024-03-25" and out["types"] == ["untyped"]
    lons = {k: sorted({p[0] for line in v.get("untyped", []) for p in line}) for k, v in out["lines"].items()}
    assert 37.527 in lons["first"] and 37.7 in lons["second"] and 38.1 in lons["rear"] and 39.5 in lons["rear"]
    assert 37.7 not in lons["first"] and 38.1 not in lons["second"]
    km = out["stats"]["km"]
    assert 11 < km["first"] < 18          # 11,1 km (ligne à 2 km) + ≈ 4 km du morceau à cheval
    assert abs(km["second"] - 11.1) < 0.3 and abs(km["rear"] - 22.2) < 0.5
    assert km["total"] == round(km["first"] + km["second"] + km["rear"], 1)
    assert out["stats"]["by_type"]["untyped"]["total"] == km["total"]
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
    cross = [line for line in out["lines"]["first"]["untyped"] if abs(line[0][1] - 48.2) < 1e-3]
    assert cross and min(p[0] for line in cross for p in line) > 37.49


def test_drops_everything_ukrainian_even_without_a_front_line(tmp_path):
    raw = setup(tmp_path, {"ua": vline(37.3), "ua2": vline(36.0)})
    _, out = run(tmp_path, raw)
    assert out["stats"]["km"]["total"] == 0 and all(not v for v in out["lines"].values())


def test_simplify_removes_jitter_below_tolerance_and_rounds():
    assert F.SIMPLIFY_BY_ZOOM[12] == 10 and F.DECIMALS_BY_ZOOM[12] == 5 and F.SIMPLIFY_BY_ZOOM[10] == 20
    # 101 points alignés avec un bruit de ≈ 4 m : il ne reste que les extrémités (tolérance de 10 m, zoom 12)
    coords = [(37.0 + i * 0.001, 48.0 + (0.00004 if i % 2 else 0)) for i in range(101)]
    out = simplify_m(to_m(LineString(coords)))
    assert len(out) == 1 and len(out[0]) == 2
    assert out[0][0] == [37.0, 48.0] and all(len(str(v).split(".")[-1]) <= 5 for p in out[0] for v in p)
    # un vrai coude (≈ 1 km) est conservé
    bent = simplify_m(to_m(LineString([(37.0, 48.0), (37.01, 48.01), (37.02, 48.0)])))
    assert len(bent[0]) == 3


# --- Tuiles : liste, palette, vectorisation ------------------------------------------------------------------------

def test_tile_list_covers_occupied_area_plus_30_km():
    occ = box(37.5, 47.5, 38.5, 48.5)
    tiles = tiles_for(tile_area(occ), 10)
    assert 40 < len(tiles) < 80 and tiles == sorted(tiles)
    covered = [box(*tile_bounds(10, x, y)) for x, y in tiles]
    # chaque tuile touche la zone élargie ; un point à 20 km à l'ouest est couvert, pas un point à 60 km
    area = tile_area(occ)
    assert all(area.intersects(b) for b in covered)
    assert any(b.contains(Point(37.5 - 0.27, 48.0)) for b in covered)
    assert not any(b.contains(Point(37.5 - 0.8, 48.0)) for b in covered)
    assert tiles_for(tile_area(box(0, 0, 0, 0).buffer(0))) == []


def test_tile_area_adds_russian_border_belt_only():
    occ, ua = box(37.5, 47.5, 38.5, 48.5), box(30, 45, 39, 52)
    area = tile_area(occ, ukraine_deg=ua)
    assert area.contains(Point(39.5, 50.0))        # Russie, ≈ 35 km de la frontière, loin de la zone occupée
    assert area.contains(Point(35.0, 52.4))        # Russie au nord (Koursk, Briansk)
    assert not area.contains(Point(40.0, 50.0))    # ≈ 70 km de la frontière
    assert not area.contains(Point(31.0, 52.3))    # à l'ouest du tripoint : Biélorussie
    assert not area.contains(Point(35.0, 44.8))    # mer Noire, au sud de la ceinture
    assert not area.contains(Point(34.0, 49.0))    # Ukraine tenue, loin de la zone occupée
    # sans contours de l'Ukraine : la zone occupée élargie seule
    assert tile_area(occ).equals(tile_area(occ, ukraine_deg=None))


def test_tiles_entirely_in_ukrainian_held_territory_are_not_read():
    occ, ua = box(37.5, 47.5, 38.5, 48.5), box(30, 45, 39, 52)
    skip = F.held_area(to_m(occ), to_m(ua))
    area = tile_area(occ, ukraine_deg=ua)
    all_tiles, kept = tiles_for(area, 10), tiles_for(area, 10, skip)
    assert len(kept) < len(all_tiles)
    for x, y in set(all_tiles) - set(kept):
        b = box(*tile_bounds(10, x, y))
        assert ua.contains(b) and to_m(b).distance(to_m(occ)) > 1000   # en Ukraine tenue, loin de la zone occupée
    # une tuile à cheval sur la ligne de contact est gardée, comme une tuile en Russie
    assert (618, 355) in kept and any(tile_bounds(10, x, y)[0] > 39 for x, y in kept)


def test_ink_blocks_mark_inked_quarters_with_margin():
    m = np.zeros((512, 512), dtype=bool)
    m[10:20, 10:20] = True                      # bloc (0, 0)
    m[300, 260] = True                          # bloc (2, 2)
    m[383, 250] = True                          # bloc (2, 1), à 6 px du bloc (2, 2) : marge
    b = F.ink_blocks({"trenches": m, "teeth": np.zeros_like(m)})
    assert b.shape == (4, 4)
    assert {(int(r), int(c)) for r, c in zip(*np.nonzero(b), strict=True)} == {(0, 0), (2, 2), (2, 1), (3, 1), (3, 2)}
    assert not F.ink_blocks({"trenches": np.zeros_like(m)}).any()


def test_child_tiles_only_under_inked_blocks_and_inside_area():
    blocks = np.zeros((4, 4), dtype=bool)
    blocks[1, 2] = True                         # ligne 1, colonne 2
    index = {(618, 355): blocks}
    world = box(-180, -85, 180, 85)
    assert F.child_tiles(index, 10, 12, world) == [(618 * 4 + 2, 355 * 4 + 1)]
    assert F.child_tiles(index, 10, 11, world) == [(618 * 2 + 1, 355 * 2)]
    full = {(618, 355): np.ones((4, 4), dtype=bool)}
    assert len(F.child_tiles(full, 10, 12, world)) == 16 and len(F.child_tiles(full, 10, 11, world)) == 4
    # hors de la zone, ou entièrement dans la zone à ignorer : non lues
    w, s_, e, n = tile_bounds(10, 618, 355)
    west_half = box(w, s_, (w + e) / 2 - 1e-6, n)
    kids = F.child_tiles(full, 10, 12, west_half)
    assert len(kids) == 8 and all(x - 618 * 4 < 2 for x, _ in kids)
    assert len(F.child_tiles(full, 10, 12, world, skip=west_half.buffer(1e-3))) == 8


def test_tile_bounds_match_web_mercator():
    w, s, e, n = tile_bounds(10, 613, 358)
    assert abs(w - 35.5078) < 1e-3 and abs(e - 35.8594) < 1e-3 and abs(n - 47.517) < 1e-2 and s < n


def test_palette_classifies_real_tile_and_ignores_watermark():
    rgba = np.asarray(Image.open(io.BytesIO(TILE)).convert("RGBA"))
    m = classify(rgba)
    top = {k: int(v[:64].sum()) for k, v in m.items()}
    assert top["ditches"] > 150 and top["teeth"] > 150 and top["trenches"] > 100
    assert top["other"] == 0
    # le filigrane (gris et blanc semi-transparents, lettres à droite des tracés en bas) n'est classé nulle part
    assert all(int(v[96:120, 40:].sum()) == 0 for v in m.values())
    # aucun pixel n'a deux types
    assert int(sum(v.astype(int) for v in m.values()).max()) <= 1


def test_tile_lines_trace_the_ditch_across_the_tile():
    lines = tile_lines(TILE, 10, 613, 358)
    assert {"ditches", "teeth", "trenches"} <= set(lines)
    w, _, e, _ = tile_bounds(10, 613, 358)
    width_m = to_m(LineString([(w, 47.4), (e, 47.4)])).length
    assert to_m(lines["ditches"]).length > 0.8 * width_m      # fossé tracé d'un bord à l'autre
    for g in lines.values():                                   # tout reste dans l'emprise de la tuile
        assert box(*tile_bounds(10, 613, 358)).buffer(1e-9).contains(g)


def test_fetch_tiles_refuses_more_than_the_cap():
    ctx = Context(data_dir=Path("."), today=date(2026, 12, 6), sources={}, fetch=lambda url: TILE)
    with pytest.raises(ValueError):
        F.fetch_tiles(ctx, TILE_URL, [(0, i) for i in range(F.MAX_TILES + 1)], pause=0)


def _detailed(monkeypatch, max_children=None, fail_zoom=None):
    if max_children is not None:
        monkeypatch.setattr(F, "MAX_CHILDREN", max_children)
    log = []
    ctx = Context(data_dir=Path("."), today=date(2026, 12, 6), sources={},
                  fetch=tile_fetch(b"", log, fail_zoom=fail_zoom))
    typed, meta = F.fetch_detailed(ctx, TILE_URL, box(37.5, 47.5, 38.5, 48.5), pause=0)
    return typed, meta, log


def test_detail_pass_reads_zoom_12_children_of_inked_tiles_only(monkeypatch):
    typed, meta, log = _detailed(monkeypatch)
    z = zooms(log)
    n10 = len(tiles_for(box(37.5, 47.5, 38.5, 48.5), 10))
    assert z[:n10] == [10] * n10 and set(z[n10:]) == {12}
    assert meta["zoom"] == 12 and meta["index_count"] == n10 and meta["index_inked"] == len(INKED_Z10)
    # filles des seules tuiles encrées (au plus 16 chacune), toutes dans leurs parents
    kids = {tuple(int(v) for v in u.split("/trenches/12/")[1].removesuffix(".webp").split("/")) for u in log[n10:]}
    assert 0 < len(kids) <= 16 * len(INKED_Z10) and meta["count"] == len(kids)
    assert {(x // 4, y // 4) for x, y in kids} <= INKED_Z10
    assert typed["ditches"].length > 0 and meta["last_modified"] == "2026-12-03"


def test_detail_pass_falls_back_to_zoom_11_then_keeps_zoom_10(monkeypatch):
    _, meta, log = _detailed(monkeypatch, max_children=8)        # trop de filles au zoom 12 : zoom 11
    assert meta["zoom"] == 11 and set(zooms(log)) == {10, 11} and meta["count"] <= 8
    _, meta, log = _detailed(monkeypatch, max_children=1)        # trop aussi au zoom 11 : tracé du zoom 10
    assert meta["zoom"] == 10 and set(zooms(log)) == {10}
    typed, meta, log = _detailed(monkeypatch, max_children=3000, fail_zoom=12)   # passe fine refusée : zoom 10
    assert meta["zoom"] == 10 and typed["ditches"].length > 0
    assert zooms(log).count(12) == 2                             # abandon au-delà de 2 % d'échecs (min. 1)


# --- Collecteur en mode tuiles ---------------------------------------------------------------------------------------

def test_tiles_mode_is_typed_safe_and_dated(tmp_path):
    raw = setup(tmp_path)
    log = []
    files, out = run(tmp_path, raw, tiles=True, fetch=tile_fetch(raw, log))
    occ, ua = box(37.5, 47.5, 38.5, 48.5), box(30, 45, 39, 52)
    n = len(tiles_for(tile_area(occ, ukraine_deg=ua), 10, F.held_area(to_m(occ), to_m(ua))))
    z = zooms(log)
    assert z.count(10) == n and z.count(12) > 0 and not any(u.endswith(".geojson") for u in log)
    assert out["method"] == "tiles" and out["source_date"] == "2026-12-03"
    t = out["tiles"]
    assert t["zoom"] == 12 and t["index_count"] == n and t["count"] == z.count(12)
    assert t["missing"] == 0 and t["fetched"] == "2026-12-06"
    by_type = out["stats"]["by_type"]
    assert set(by_type) == set(F.TYPES)
    assert by_type["ditches"]["total"] > 0 and by_type["teeth"]["total"] > 0 and by_type["trenches"]["total"] > 0
    assert out["stats"]["km"]["total"] == pytest.approx(sum(v["total"] for v in by_type.values()), abs=0.5)
    assert set(out["stats"]["sectors"]["Test"]["by_type"]) == set(F.TYPES)
    assert out["detail"] is None                       # petit tracé : tout dans le fichier principal
    # règle de sécurité : rien en territoire tenu par l'Ukraine au-delà de 500 m de la zone occupée
    occ_m, ukr_m = to_m(occ), to_m(ua)
    pts = all_points(out)
    for p in pts:
        pm = to_m(p)
        assert pm.distance(occ_m) <= 510 or pm.distance(ukr_m) >= 2990
    assert validate_files(tmp_path, [str(f.relative_to(tmp_path)) for f in files]) == []
    hist = json.loads((tmp_path / "front" / "fortifications_history.json").read_text())
    assert hist["points"][-1]["zoom"] == 12


def test_large_output_is_split_into_overview_and_detail_cells(tmp_path):
    raw = setup(tmp_path)
    log = []
    files, out = run(tmp_path, raw, tiles=True, fetch=tile_fetch(raw, log), split_bytes=0)
    d = out["detail"]
    assert d["min_zoom"] == 9 and d["cell_zoom"] == 7 and d["cells"]
    cells = {c["id"]: json.loads((tmp_path / "front" / "fortifications" / f"{c['id']}.json").read_text())
             for c in d["cells"]}
    assert sorted(str(f.relative_to(tmp_path)) for f in files[2:]) == sorted(
        f"front/fortifications/{c}.json" for c in cells)
    assert validate_files(tmp_path, [str(f.relative_to(tmp_path)) for f in files]) == []
    # le détail porte tout le tracé (les km), la vue d'ensemble est allégée
    detail_km = sum(F.km(c) for cell in cells.values() for band in cell["lines"].values() for c in band.values())
    overview_pts = len(all_points(out))
    detail_pts = sum(len(line) for cell in cells.values() for band in cell["lines"].values()
                     for c in band.values() for line in c)
    assert detail_km == pytest.approx(out["stats"]["km"]["total"], rel=0.01) and overview_pts < detail_pts
    for c in d["cells"]:                                 # emprise : chaque tracé de la cellule y tient
        w, s_, e, n = c["bbox"]
        for band in cells[c["id"]]["lines"].values():
            for coords in band.values():
                assert all(w - 1e-4 <= p[0] <= e + 1e-4 and s_ - 1e-4 <= p[1] <= n + 1e-4 for ln in coords for p in ln)
    # règle de sécurité appliquée au détail aussi
    occ_m, ukr_m = to_m(box(37.5, 47.5, 38.5, 48.5)), to_m(box(30, 45, 39, 52))
    for cell in cells.values():
        for band in cell["lines"].values():
            for coords in band.values():
                for p in (Point(q) for ln in coords for q in ln):
                    assert to_m(p).distance(occ_m) <= 510 or to_m(p).distance(ukr_m) >= 2990
    # le lendemain, sans relire les tuiles : mêmes km, repris du détail ; une cellule obsolète est supprimée
    stale = tmp_path / "front" / "fortifications" / "1-1.json"
    stale.write_text("{}")
    n = len(log)
    _, again = run(tmp_path, raw, today=date(2026, 12, 7), tiles=True, fetch=tile_fetch(raw, log), split_bytes=0)
    assert len(log) == n and again["detail"]["cells"] == d["cells"] and not stale.exists()
    assert again["stats"]["km"]["total"] == pytest.approx(out["stats"]["km"]["total"], rel=0.02)
    # sous le seuil : plus de détail, les fichiers de cellules disparaissent
    _, small = run(tmp_path, raw, today=date(2026, 12, 8), tiles=True, fetch=tile_fetch(raw, log))
    assert small["detail"] is None and not list((tmp_path / "front" / "fortifications").glob("*.json"))
    assert small["stats"]["km"]["total"] == pytest.approx(out["stats"]["km"]["total"], rel=0.02)


def test_tiles_are_reread_at_most_weekly_and_fallback_on_failure(tmp_path):
    raw = setup(tmp_path)
    log = []
    _, first = run(tmp_path, raw, tiles=True, fetch=tile_fetch(raw, log))
    n = len(log)
    # trois jours plus tard : rien n'est relu, les lignes sont reprises et reclassées
    _, again = run(tmp_path, raw, today=date(2026, 12, 9), tiles=True, fetch=tile_fetch(raw, log))
    assert len(log) == n and again["method"] == "tiles" and again["tiles"]["fetched"] == "2026-12-06"
    assert again["stats"]["km"]["total"] == pytest.approx(first["stats"]["km"]["total"], rel=0.02)
    # une semaine plus tard, tuiles refusées : la sortie précédente (à jour) est gardée plutôt que le vecteur de 2024
    _, kept = run(tmp_path, raw, today=date(2026, 12, 13), tiles=True, fetch=tile_fetch(raw, log, fail=True))
    assert kept["method"] == "tiles" and not any(u.endswith(".geojson") for u in log)
    # sans sortie précédente : secours sur le vecteur de 2024
    (tmp_path / "front" / "fortifications.json").unlink()
    _, fb = run(tmp_path, raw, today=date(2026, 12, 14), tiles=True, fetch=tile_fetch(raw, log, fail=True))
    assert fb["method"] == "vector-2024" and log[-1].endswith("simple_trenches.geojson")


# --- Historique ----------------------------------------------------------------------------------------------------

def test_history_one_point_per_run_same_day_replaced():
    km1 = {"first": 1.0, "second": 2.0, "rear": 3.0, "total": 6.0}
    km2 = {"first": 2.0, "second": 2.0, "rear": 3.0, "total": 7.0}
    h = append_history({"points": []}, "2026-12-06", "a" * 64, km1)
    same_day = append_history(h, "2026-12-06", "a" * 64, km2, {"method": "tiles"})
    assert len(same_day["points"]) == 1 and same_day["points"][0]["km"] == km2
    assert same_day["points"][0]["method"] == "tiles"
    later = append_history(h, "2026-12-07", "a" * 64, km1)              # même source : un point quand même
    assert [p["date"] for p in later["points"]] == ["2026-12-06", "2026-12-07"]


def test_collector_outputs_are_valid_and_history_grows_per_run(tmp_path):
    raw = setup(tmp_path)
    files, _ = run(tmp_path, raw)
    run(tmp_path, raw)
    run(tmp_path, raw, today=date(2026, 12, 7))
    rels = [str(f.relative_to(tmp_path)) for f in files]
    assert rels == ["front/fortifications.json", "front/fortifications_history.json"]
    assert validate_files(tmp_path, rels) == []
    hist = json.loads((tmp_path / "front" / "fortifications_history.json").read_text())
    assert [p["date"] for p in hist["points"]] == ["2026-12-06", "2026-12-07"]
    assert hist["points"][-1]["method"] == "vector-2024" and hist["points"][-1]["front_date"] == "2026-12-04"
