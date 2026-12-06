"""Fortifications russes : lignes de défense cartographiées par DeepStateMap, typées et classées par profondeur.

Source principale : les tuiles raster à jour de DeepStateMap (`st2.deepstatemap.live/trenches/{z}/{x}/{y}.webp`,
512 px, couleurs typées : orange tranchées, jaune fossés antichars, cyan dents de dragon, magenta caponnières, noir
autres). On lit le zoom 10 (≈ 50 m par pixel) sur les seules tuiles qui touchent le territoire occupé élargi de 30 km,
on classe les pixels par couleur, on les amincit en traits d'un pixel (Zhang-Suen) et on relie les pixels voisins en
lignes. Les tuiles sont relues au plus une fois par `REFRESH_DAYS` (la source change chaque semaine) ; entre-temps,
les lignes déjà filtrées sont reprises et reclassées avec la ligne de front du jour.
Secours, seulement si la lecture des tuiles échoue : l'ancien vecteur non typé `simple_trenches.geojson` (mars 2024).

Règle de sécurité (impérative) : on ne cartographie jamais de positions ukrainiennes. Ne sont gardés que les
morceaux situés en territoire occupé (ou à moins de `UA_TOLERANCE_M` de lui, imprécision des tracés) et en Russie
(hors de l'Ukraine élargie de `BORDER_MARGIN_M`, contours d'oblasts grossiers) ; tout le reste est retiré.

Classement par profondeur depuis la ligne de contact (`frontline` de la dernière image du théâtre) : première ligne
(< 5 km), deuxième ligne (5–25 km), arrière (> 25 km). Mesures en mètres dans une projection métrique (LAEA Europe).

- front/fortifications.json : lignes par bande et par type (MultiLineString simplifiés ≈ 20 m, 4 décimales), km par
  type × bande et par secteur ;
- front/fortifications_history.json : un point par collecte (km par bande et par type).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import time
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Polygon, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipeline.core import Context, write_json_atomic
from pipeline.geo.normalize import clean
from pipeline.geo.weekly import GEOD

log = logging.getLogger(__name__)

BANDS = ("first", "second", "rear")
FIRST_KM, SECOND_KM = 5, 25
UA_TOLERANCE_M = 500      # au-delà, un morceau en territoire tenu par l'Ukraine est retiré
BORDER_MARGIN_M = 3000    # la « Russie » commence à 3 km hors des contours (grossiers) de l'Ukraine
SIMPLIFY_M = 20
DECIMALS = 4                # ≈ 11 m : bien en deçà du pixel des tuiles (≈ 50 m)
MIN_PIECE_M = 25          # éclats de découpe

# Tuiles : types et couleurs (relevées sur les tuiles, proches de la légende `defenceStructures` du site)
TYPES = ("trenches", "ditches", "teeth", "caponiers", "other")
UNTYPED = "untyped"       # vecteur de secours de 2024, non typé
PALETTE: dict[str, tuple[int, int, int]] = {
    "trenches": (255, 85, 0), "ditches": (255, 255, 0), "teeth": (0, 255, 255),
    "caponiers": (255, 86, 254), "other": (0, 0, 0),
}
MIN_ALPHA = 192           # le filigrane « DeepStateMap.live » est gris ou blanc semi-transparent (alpha ≤ 163)
MAX_COLOR_DIST = 100      # au-delà : bord antialiasé ou mélange de deux couleurs, ignoré
BLACK_MAX = 60            # « autres » : noir franc (le filigrane gris est à ≈ 95)
TILE_ZOOM = 10
TILE_BUFFER_KM = 30
MAX_TILES = 1000
TILE_PAUSE_S = 0.2
MAX_MISSING = 0.02        # au-delà de 2 % de tuiles en échec, la lecture est abandonnée
REFRESH_DAYS = 7
VECTOR_2024_DATE = "2024-03-25"

_TO_M = Transformer.from_crs(4326, 3035, always_xy=True)
_TO_DEG = Transformer.from_crs(3035, 4326, always_xy=True)


def to_m(g: BaseGeometry) -> BaseGeometry:
    return shapely.transform(g, lambda c: _stack(*_TO_M.transform(c[:, 0], c[:, 1])))


def to_deg(g: BaseGeometry) -> BaseGeometry:
    return shapely.transform(g, lambda c: _stack(*_TO_DEG.transform(c[:, 0], c[:, 1])))


def _stack(x: Any, y: Any) -> Any:
    return np.column_stack([x, y])


def _polys(mp: list) -> BaseGeometry:
    return shapely.make_valid(MultiPolygon([Polygon(p[0], p[1:]) for p in mp])) if mp else Polygon()


def ukraine_area(oblasts_path: Path) -> BaseGeometry | None:
    """Territoire de l'Ukraine (oblasts réunis, interstices et trous bouchés) ; None si le fichier manque."""
    if not oblasts_path.exists():
        return None
    fc = json.loads(oblasts_path.read_text(encoding="utf-8"))
    union = unary_union([clean(shape(f["geometry"])) for f in fc["features"]]).buffer(0.02).buffer(-0.02)
    return MultiPolygon([Polygon(p.exterior) for p in getattr(union, "geoms", [union]) if isinstance(p, Polygon)])


def _lines(g: BaseGeometry) -> list[LineString]:
    """Morceaux linéaires d'une géométrie quelconque (résultat d'intersection)."""
    if g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    return [x for part in getattr(g, "geoms", []) for x in _lines(part)]


def safe_lines(lines_m: BaseGeometry, occupied_m: BaseGeometry, ukraine_m: BaseGeometry | None) -> BaseGeometry:
    """Règle de sécurité : ne garde que le territoire occupé (± `UA_TOLERANCE_M`) et la Russie."""
    if lines_m.is_empty:
        return MultiLineString()
    allowed = occupied_m.buffer(UA_TOLERANCE_M)
    if ukraine_m is not None:
        x0, y0, x1, y1 = lines_m.bounds
        outside = box(x0 - 1e5, y0 - 1e5, x1 + 1e5, y1 + 1e5).difference(ukraine_m.buffer(BORDER_MARGIN_M))
        allowed = allowed.union(outside)
    return MultiLineString([x for x in _lines(lines_m.intersection(allowed)) if x.length >= MIN_PIECE_M])


def split_bands(lines_m: BaseGeometry, frontline_m: BaseGeometry) -> dict[str, BaseGeometry]:
    """Découpe en bandes de profondeur depuis la ligne de contact ; tout à l'arrière s'il n'y a pas de ligne."""
    if frontline_m.is_empty:
        return {"first": MultiLineString(), "second": MultiLineString(), "rear": lines_m}
    b1 = frontline_m.buffer(FIRST_KM * 1000)
    b2 = frontline_m.buffer(SECOND_KM * 1000)
    out = {"first": lines_m.intersection(b1), "second": lines_m.intersection(b2.difference(b1)),
           "rear": lines_m.difference(b2)}
    return {k: MultiLineString([x for x in _lines(v) if x.length >= MIN_PIECE_M]) for k, v in out.items()}


def simplify_m(lines_m: BaseGeometry, tolerance_m: float = SIMPLIFY_M, decimals: int = DECIMALS) -> list:
    """Simplifie en mètres, repasse en degrés, arrondit ; coordonnées MultiLineString GeoJSON."""
    if lines_m.is_empty:
        return []
    g = to_deg(shapely.simplify(lines_m, tolerance_m))
    out = []
    for line in _lines(g):
        pts: list[list[float]] = []
        for x, y in line.coords:
            p = [round(x, decimals), round(y, decimals)]
            if not pts or pts[-1] != p:
                pts.append(p)
        if len(pts) >= 2:
            out.append(pts)
    return out


def km(coords: list) -> float:
    return GEOD.geometry_length(MultiLineString(coords)) / 1000 if coords else 0.0


def append_history(history: dict[str, Any], day: str, digest: str, kms: dict[str, float],
                   extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Un point par collecte ; une seconde collecte le même jour remplace le point du jour."""
    points = list(history.get("points", []))
    point = {"date": day, "source_sha256": digest, "km": kms, **(extra or {})}
    if points and points[-1]["date"] == day:
        points[-1] = point
    else:
        points.append(point)
    return {"points": points}


# --- Tuiles ------------------------------------------------------------------------------------------------------

def tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """(ouest, sud, est, nord) en degrés d'une tuile web Mercator."""
    n = 2 ** z

    def lat(yy: float) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))

    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def tiles_for(area_deg: BaseGeometry, z: int = TILE_ZOOM) -> list[tuple[int, int]]:
    """Tuiles (x, y) du zoom `z` qui touchent la zone (degrés), dans l'ordre (x, y)."""
    if area_deg.is_empty:
        return []
    n = 2 ** z
    w, s, e, nb = area_deg.bounds

    def tx(lon: float) -> int:
        return min(n - 1, max(0, int((lon + 180) / 360 * n)))

    def ty(lat: float) -> int:
        r = math.radians(lat)
        return min(n - 1, max(0, int((1 - math.asinh(math.tan(r)) / math.pi) / 2 * n)))

    shapely.prepare(area_deg)
    return [(x, y) for x in range(tx(w), tx(e) + 1) for y in range(ty(nb), ty(s) + 1)
            if area_deg.intersects(box(*tile_bounds(z, x, y)))]


def tile_area(occupied_deg: BaseGeometry, buffer_km: float = TILE_BUFFER_KM) -> BaseGeometry:
    """Territoire occupé élargi de `buffer_km` (en mètres, puis repassé en degrés)."""
    return to_deg(shapely.simplify(to_m(occupied_deg), 200).buffer(buffer_km * 1000))


def classify(rgba: np.ndarray) -> dict[str, np.ndarray]:
    """Masque booléen par type : pixels opaques proches d'une couleur de la palette (filigrane ignoré)."""
    rgb = rgba[..., :3].astype(np.int32)
    opaque = rgba[..., 3] >= MIN_ALPHA
    names = list(PALETTE)
    pal = np.array([PALETTE[k] for k in names], dtype=np.int32)
    d2 = ((rgb[..., None, :] - pal[None, None, :, :]) ** 2).sum(-1)
    best = d2.argmin(-1)
    near = d2.min(-1) <= MAX_COLOR_DIST ** 2
    black = rgb.max(-1) <= BLACK_MAX
    out = {}
    for i, k in enumerate(names):
        m = opaque & near & (best == i)
        out[k] = m & black if k == "other" else m & ~black
    return out


def _dilate(m: np.ndarray) -> np.ndarray:
    """Dilatation 3 × 3 : relie les tirets d'un même tracé avant l'amincissement."""
    p = np.pad(m, 1)
    h, w = m.shape
    out = np.zeros_like(m)
    for dy in range(3):
        for dx in range(3):
            out |= p[dy:dy + h, dx:dx + w]
    return out


def thin(mask: np.ndarray) -> np.ndarray:
    """Amincissement de Zhang-Suen (vectorisé) : traits d'un pixel."""
    img = np.pad(mask.astype(bool), 1)
    while True:
        changed = False
        for step in (0, 1):
            p = img
            p2, p3, p4 = p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:]
            p5, p6, p7 = p[2:, 2:], p[2:, 1:-1], p[2:, :-2]
            p8, p9 = p[1:-1, :-2], p[:-2, :-2]
            nb = [p2, p3, p4, p5, p6, p7, p8, p9]
            b = sum(x.astype(np.uint8) for x in nb)
            seq = nb + [p2]
            a = sum(((~seq[i]) & seq[i + 1]).astype(np.uint8) for i in range(8))
            if step == 0:
                c1, c2 = p2 & p4 & p6, p4 & p6 & p8
            else:
                c1, c2 = p2 & p4 & p8, p2 & p6 & p8
            rm = p[1:-1, 1:-1] & (b >= 2) & (b <= 6) & (a == 1) & ~c1 & ~c2
            if rm.any():
                img = img.copy()
                img[1:-1, 1:-1] &= ~rm
                changed = True
        if not changed:
            return img[1:-1, 1:-1]


def skeleton_segments(sk: np.ndarray) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Segments entre pixels voisins du squelette (colonne + 0,5, ligne + 0,5) ; diagonales redondantes omises."""
    segs = []

    def add(mask: np.ndarray, dr: int, dc: int, r0: int = 0, c0: int = 0) -> None:
        for r, c in zip(*np.nonzero(mask), strict=True):
            r, c = r + r0, c + c0
            segs.append(((c + 0.5, r + 0.5), (c + dc + 0.5, r + dr + 0.5)))

    s = sk
    add(s[:, :-1] & s[:, 1:], 0, 1)
    add(s[:-1, :] & s[1:, :], 1, 0)
    add(s[:-1, :-1] & s[1:, 1:] & ~s[:-1, 1:] & ~s[1:, :-1], 1, 1)
    add(s[:-1, 1:] & s[1:, :-1] & ~s[:-1, :-1] & ~s[1:, 1:], 1, -1, 0, 1)
    return segs


def tile_lines(raw: bytes, z: int, x: int, y: int) -> dict[str, BaseGeometry]:
    """Lignes (degrés) par type d'une tuile raster."""
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    size = im.size[0]
    rgba = np.asarray(im)
    n = 2 ** z
    out: dict[str, BaseGeometry] = {}
    for k, m in classify(rgba).items():
        if not m.any():
            continue
        segs = skeleton_segments(thin(_dilate(m)))
        if not segs:
            continue
        merged = shapely.line_merge(MultiLineString(segs))
        lines = [ln for ln in _lines(merged) if ln.length >= 2]   # au moins 2 px (≈ 100 m) : pas de points isolés
        if not lines:
            continue

        def to_lonlat(c: np.ndarray) -> np.ndarray:
            gx, gy = (x + c[:, 0] / size) / n, (y + c[:, 1] / size) / n
            return np.column_stack([gx * 360 - 180, np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * gy))))])

        out[k] = shapely.transform(MultiLineString(lines), to_lonlat)
    return out


def fetch_tiles(ctx: Context, template: str, tiles: list[tuple[int, int]], z: int = TILE_ZOOM,
                pause: float = TILE_PAUSE_S) -> tuple[dict[str, BaseGeometry], dict[str, Any]]:
    """Lit les tuiles une à une (pause entre deux) ; lignes par type et métadonnées (dernière modification…)."""
    if len(tiles) > MAX_TILES:
        raise ValueError(f"{len(tiles)} tuiles : au-delà du plafond de {MAX_TILES}")
    parts: dict[str, list[LineString]] = {k: [] for k in TYPES}
    digests, missing, last = [], 0, None
    for i, (x, y) in enumerate(tiles):
        if i and pause:
            time.sleep(pause)
        try:
            raw = ctx.fetch(template.format(z=z, x=x, y=y))
        except Exception as exc:  # noqa: BLE001 — une tuile en échec n'arrête pas la lecture
            log.warning("tuile %s/%s/%s en échec : %s", z, x, y, exc)
            missing += 1
            if missing > max(1, MAX_MISSING * len(tiles)):
                raise
            continue
        digests.append(hashlib.sha256(raw).hexdigest())
        lm = getattr(raw, "headers", {}).get("last-modified")
        if lm:
            d = parsedate_to_datetime(lm).date()
            last = d if last is None or d > last else last
        for k, g in tile_lines(raw, z, x, y).items():
            parts[k].extend(_lines(g))
    meta = {"zoom": z, "count": len(tiles), "missing": missing, "last_modified": last.isoformat() if last else None,
            "sha256": hashlib.sha256("".join(digests).encode()).hexdigest()}
    return {k: MultiLineString(v) for k, v in parts.items()}, meta


# --- Collecteur ----------------------------------------------------------------------------------------------------

def _previous_typed(prev: dict[str, Any]) -> dict[str, BaseGeometry]:
    """Lignes déjà filtrées de la sortie précédente, toutes bandes réunies, par type."""
    out: dict[str, list] = {}
    for band in BANDS:
        for k, coords in prev["lines"].get(band, {}).items():
            out.setdefault(k, []).extend(coords)
    return {k: MultiLineString(v) for k, v in out.items()}


def _km_row(lines: dict[str, list]) -> dict[str, float]:
    return {b: round(km(lines[b]), 1) for b in BANDS} | {"total": round(sum(km(lines[b]) for b in BANDS), 1)}


class FortificationsCollector:
    name = "fortifications"
    data_date: str | None = None

    def __init__(self, pause: float = TILE_PAUSE_S):
        self.pause = pause

    def _typed_lines(self, ctx: Context, src: dict, occupied: BaseGeometry, prev: dict | None):
        """(lignes en degrés par type, méthode, métadonnées des tuiles, empreinte de la source)."""
        tiles_prev = (prev or {}).get("tiles") or {}
        if prev and prev.get("method") == "tiles" and tiles_prev.get("fetched"):
            age = (ctx.today - date.fromisoformat(tiles_prev["fetched"])).days
            if 0 <= age < REFRESH_DAYS:
                return _previous_typed(prev), "tiles", tiles_prev, tiles_prev["sha256"]
        template = src["urls"].get("tiles")
        if template:
            try:
                tiles = tiles_for(tile_area(occupied))
                log.info("fortifications : %d tuiles au zoom %d", len(tiles), TILE_ZOOM)
                typed, meta = fetch_tiles(ctx, template, tiles, pause=self.pause)
                return typed, "tiles", meta | {"fetched": ctx.today.isoformat()}, meta["sha256"]
            except Exception as exc:  # noqa: BLE001 — secours : sortie précédente, puis vecteur de 2024
                log.warning("tuiles des fortifications illisibles : %s", exc)
                if prev and prev.get("method") == "tiles":
                    return _previous_typed(prev), "tiles", tiles_prev, tiles_prev["sha256"]
        raw = ctx.fetch(src["urls"]["data"])
        fc = json.loads(raw)
        parts = [shape(f["geometry"]) for f in fc["features"] if f.get("geometry")]
        lines = MultiLineString([x for g in parts for x in _lines(g)])
        if lines.is_empty:
            raise ValueError("aucune ligne dans la source des fortifications")
        return {UNTYPED: lines}, "vector-2024", None, hashlib.sha256(raw).hexdigest()

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["fortifications"]
        idx = json.loads((ctx.data_dir / "front" / "frames" / "index.json").read_text(encoding="utf-8"))
        front_date = idx["dates"][-1]
        frame = json.loads((ctx.data_dir / "front" / "frames" / "w" / f"{front_date}.json").read_text(encoding="utf-8"))
        occupied = _polys(frame["layers"]["occupied"])
        if occupied.is_empty:
            raise ValueError("pas de territoire occupé dans la dernière image du front")
        frontline_m = to_m(MultiLineString(frame.get("frontline", [])))
        ukraine = ukraine_area(ctx.data_dir / "geo" / "oblasts.geojson")
        ukraine_m = to_m(ukraine) if ukraine is not None else None
        occupied_m = to_m(occupied)

        out_path = ctx.data_dir / "front" / "fortifications.json"
        prev = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else None
        if prev and any(not isinstance(v, dict) or "type" in v for v in prev.get("lines", {}).values()):
            prev = None   # ancien format (vecteur par bande seulement)
        typed, method, tiles_meta, digest = self._typed_lines(ctx, src, occupied, prev)

        # lines[bande][type] : coordonnées MultiLineString filtrées, simplifiées
        lines: dict[str, dict[str, list]] = {b: {} for b in BANDS}
        for k, g in typed.items():
            kept = safe_lines(to_m(g), occupied_m, ukraine_m)
            for b, part in split_bands(kept, frontline_m).items():
                coords = simplify_m(part)
                if coords:
                    lines[b][k] = coords
        types = list(TYPES) if method == "tiles" else [UNTYPED]
        by_type = {k: _km_row({b: lines[b].get(k, []) for b in BANDS}) for k in types}
        kms = {b: round(sum(by_type[k][b] for k in types), 1) for b in BANDS}
        kms["total"] = round(sum(kms[b] for b in BANDS), 1)

        sectors: dict[str, dict[str, Any]] = {}
        sec_path = ctx.data_dir / "forces" / "sectors.geojson"
        if sec_path.exists():
            for f in json.loads(sec_path.read_text(encoding="utf-8"))["features"]:
                poly = clean(shape(f["geometry"]))
                cut = {b: {k: _coords(MultiLineString(c).intersection(poly)) for k, c in lines[b].items()}
                       for b in BANDS}
                row: dict[str, Any] = {b: round(sum(km(c) for c in cut[b].values()), 1) for b in BANDS}
                row["total"] = round(sum(row[b] for b in BANDS), 1)
                row["by_type"] = {k: round(sum(km(cut[b].get(k, [])) for b in BANDS), 1) for k in types}
                sectors[f["properties"]["name"]] = row

        source_date = (tiles_meta or {}).get("last_modified") or (tiles_meta or {}).get("fetched") \
            if method == "tiles" else VECTOR_2024_DATE
        write_json_atomic(out_path, {
            "updated": ctx.today.isoformat(), "front_date": front_date,
            "source": {"name": src["name"], "url": src["urls"]["site"], "declared_by": src["declared_by"]},
            "method": method, "source_date": source_date, "tiles": tiles_meta, "types": types,
            "bands_km": {"first": [0, FIRST_KM], "second": [FIRST_KM, SECOND_KM], "rear": [SECOND_KM, None]},
            "lines": lines,
            "stats": {"km": kms, "by_type": by_type, "sectors": sectors},
        })
        hist_path = ctx.data_dir / "front" / "fortifications_history.json"
        history = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {"points": []}
        extra = {"method": method, "front_date": front_date, "by_type": {k: v["total"] for k, v in by_type.items()}}
        write_json_atomic(hist_path, append_history(history, ctx.today.isoformat(), digest, kms, extra))
        self.data_date = front_date
        return [out_path, hist_path]


def _coords(g: BaseGeometry) -> list:
    return [list(x.coords) for x in _lines(g)]
