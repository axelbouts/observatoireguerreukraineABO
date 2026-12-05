"""Brouillage GNSS (GPS) mesuré en Europe, d'après GPSJam.org (John Wiseman, données ADS-B Exchange).

GPSJam publie chaque jour, par cellule H3 de résolution 4 (~1 770 km²), le nombre d'avions dont l'ADS-B
signale une navigation de bonne qualité (`count_good_aircraft`) et dégradée (`count_bad_aircraft`).
Classement repris de GPSJam, sur la part d'avions « dégradés » : faible < 2 %, moyen 2-10 %, fort > 10 %.
Les cellules vues par moins de MIN_AIRCRAFT avions sont ignorées (trop peu d'avions pour un pourcentage).

C'est une mesure d'effet (navigation dégradée signalée par les avions), qui indique un brouillage
sans l'attribuer ni le localiser précisément : l'émetteur peut être à des centaines de km de la cellule.

Sorties :
- hybrid/gnss_daily.json : par jour depuis 2022-02-24 et par zone, cellules fortes, moyennes et part des fortes ;
- hybrid/gnss_latest.json : cellules moyennes et fortes du dernier jour dans l'emprise européenne (polygones).

Rattrapage progressif : au plus MAX_DAYS_PER_RUN jours manquants par exécution, du plus récent au plus ancien ;
les jours marqués « suspect » par GPSJam sont ignorés.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import logging
from pathlib import Path
from typing import Any

import h3
from shapely import contains_xy, prepare
from shapely.geometry import Polygon, box

from pipeline.core import Context, source_ref, write_json_atomic

log = logging.getLogger(__name__)

START = "2022-02-24"
MAX_DAYS_PER_RUN = 150
MIN_AIRCRAFT = 5
MEDIUM, HIGH = 0.02, 0.10  # seuils GPSJam sur la part d'avions à navigation dégradée
EUROPE_BBOX = (-25.0, 34.0, 45.0, 72.0)  # lon_min, lat_min, lon_max, lat_max
_EUROPE = box(*EUROPE_BBOX)
NOTE = ("Mesure la navigation dégradée signalée par les avions (ADS-B) : c'est l'indice d'un brouillage, "
        "pas son attribution ; l'émetteur peut se trouver loin des cellules touchées.")

# Zones approximatives (lon, lat) ; une cellule compte dans chaque zone qui contient son centre. Les zones régionales
# ne se recouvrent pas ; « Europe (total) » est l'emprise EUROPE_BBOX entière (elle inclut l'ouest de la Russie,
# l'Ukraine, la Turquie, Chypre et le nord du Levant, au-dessus de 34° N).
ZONES: list[tuple[str, str, Polygon]] = [
    ("baltic", "Baltique", Polygon([  # Kaliningrad, pays baltes, sud de la Finlande, mer Baltique
        (12.0, 53.9), (12.0, 56.3), (16.8, 60.8), (21.0, 61.6), (30.2, 61.6), (28.2, 59.4), (28.2, 53.9)])),
    ("poland", "Pologne", Polygon([
        (14.1, 50.9), (14.1, 53.9), (23.5, 53.9), (23.9, 52.7), (23.2, 52.2), (24.1, 50.8), (22.6, 49.1),
        (18.8, 49.4), (16.9, 50.4), (14.8, 50.8)])),
    ("black_sea", "Mer Noire / Roumanie / Moldavie", Polygon([  # + nord de la Bulgarie, ouest de la mer Noire
        (20.2, 42.2), (20.2, 48.3), (30.2, 48.5), (30.2, 46.6), (37.0, 46.6), (37.0, 41.4), (28.0, 41.4),
        (28.0, 42.2)])),
    ("north", "Finlande–Laponie / Norvège nord", Polygon([
        (12.0, 61.6), (12.0, 66.5), (16.0, 70.0), (31.3, 71.5), (31.3, 69.7), (28.8, 69.0), (29.5, 66.9),
        (31.6, 62.9), (30.2, 61.6)])),
    ("east_med", "Méditerranée orientale (Chypre, Levant)", box(29.0, 31.0, 37.0, 36.3)),
    ("europe", "Europe (total)", _EUROPE),
]
for _, _, _poly in ZONES:
    prepare(_poly)  # accélère contains_xy (préparation en place)


def gunzip_if_needed(raw: bytes) -> bytes:
    """Le serveur envoie du gzip (Content-Encoding, décodé par httpx) ; on accepte aussi des octets gzip bruts."""
    return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw


def parse_manifest(raw: bytes) -> dict[str, bool]:
    """date -> jour suspect (selon GPSJam)."""
    rows = csv.DictReader(io.StringIO(gunzip_if_needed(raw).decode("utf-8")))
    return {r["date"].strip(): r["suspect"].strip().lower() == "true" for r in rows if r.get("date")}


def parse_day(raw: bytes) -> list[tuple[str, int, int]]:
    rows = csv.DictReader(io.StringIO(gunzip_if_needed(raw).decode("utf-8")))
    return [(r["hex"], int(r["count_good_aircraft"]), int(r["count_bad_aircraft"])) for r in rows]


def classify(good: int, bad: int) -> str | None:
    """'high', 'medium', 'low' ; None si trop peu d'avions pour conclure."""
    n = good + bad
    if n < MIN_AIRCRAFT:
        return None
    share = bad / n
    return "high" if share > HIGH else "medium" if share >= MEDIUM else "low"


class _ZoneCache:
    """Zones contenant le centre de chaque cellule H3 (mémorisé : les mêmes cellules reviennent chaque jour)."""

    def __init__(self) -> None:
        self._cache: dict[str, tuple[str, ...]] = {}

    def __call__(self, cell: str) -> tuple[str, ...]:
        hit = self._cache.get(cell)
        if hit is None:
            lat, lon = h3.cell_to_latlng(cell)
            hit = tuple(zid for zid, _, poly in ZONES if contains_xy(poly, lon, lat))
            self._cache[cell] = hit
        return hit


def aggregate(cells: list[tuple[str, int, int]], zones_of: _ZoneCache | None = None) -> dict[str, list[float]]:
    """zone -> [cellules fortes, cellules moyennes, part des fortes parmi les cellules observées]."""
    zones_of = zones_of or _ZoneCache()
    acc = {zid: [0, 0, 0] for zid, _, _ in ZONES}  # high, medium, observées
    for cell, good, bad in cells:
        level = classify(good, bad)
        if level is None:
            continue
        for zid in zones_of(cell):
            a = acc[zid]
            a[2] += 1
            if level == "high":
                a[0] += 1
            elif level == "medium":
                a[1] += 1
    return {zid: [h, m, round(h / n, 4) if n else 0.0] for zid, (h, m, n) in acc.items()}


def latest_cells(cells: list[tuple[str, int, int]]) -> list[dict[str, Any]]:
    """Cellules moyennes et fortes dans l'emprise européenne, contour H3 arrondi à 3 décimales."""
    out = []
    for cell, good, bad in cells:
        level = classify(good, bad)
        if level not in ("high", "medium"):
            continue
        lat, lon = h3.cell_to_latlng(cell)
        if not contains_xy(_EUROPE, lon, lat):
            continue
        ring = [[round(x, 3), round(y, 3)] for y, x in h3.cell_to_boundary(cell)]
        out.append({"level": level, "bad_share": round(bad / (good + bad), 3), "aircraft": good + bad, "ring": ring})
    out.sort(key=lambda c: (c["level"] != "high", -c["bad_share"]))
    return out


def _day_url(src: dict[str, Any], day: str) -> str:
    return src["urls"]["day"].format(date=day)


class GnssJammingCollector:
    name = "gnss"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["gpsjam"]
        out_dir = ctx.data_dir / "hybrid"
        daily_path, latest_path = out_dir / "gnss_daily.json", out_dir / "gnss_latest.json"
        prev = json.loads(daily_path.read_text(encoding="utf-8")) if daily_path.exists() else {}

        manifest = parse_manifest(ctx.fetch(src["urls"]["manifest"]))
        today = ctx.today.isoformat()
        valid = sorted(d for d, suspect in manifest.items() if START <= d <= today and not suspect)
        if not valid:
            raise RuntimeError("manifeste GPSJam sans jour exploitable")

        # jours déjà agrégés, sauf ceux que GPSJam a depuis retirés ou marqués suspects
        days: dict[str, dict[str, list[float]]] = {}
        for i, d in enumerate(prev.get("dates", [])):
            if d in valid:
                days[d] = {z["id"]: [z["high"][i], z["medium"][i], z["share_high"][i]] for z in prev.get("zones", [])}

        latest = valid[-1]
        todo = [latest] + [d for d in reversed(valid) if d not in days and d != latest]
        todo = todo[:MAX_DAYS_PER_RUN]
        zones_of = _ZoneCache()
        errors: dict[str, str] = {}
        latest_raw: list[tuple[str, int, int]] | None = None
        for d in todo:
            try:
                cells = parse_day(ctx.fetch(_day_url(src, d)))
            except Exception as exc:  # un jour manquant ne bloque pas les autres ; réessayé au prochain passage
                log.warning("GPSJam %s en échec : %s", d, exc)
                errors[d] = f"{type(exc).__name__}: {exc}"[:200]
                continue
            days[d] = aggregate(cells, zones_of)
            if d == latest:
                latest_raw = cells
        if not days:
            raise RuntimeError(f"aucun jour GPSJam récupéré ({len(errors)} échecs)")

        dates = sorted(days)
        pending = sum(1 for d in valid if d not in days)
        common = {"source": source_ref(src), "upstream": {"name": "ADS-B Exchange", "url": src["urls"]["upstream"]},
                  "declared_by": src["declared_by"], "note": NOTE}
        write_json_atomic(daily_path, {
            "updated": today, **common,
            "method": {"resolution": 4, "min_aircraft": MIN_AIRCRAFT, "medium": MEDIUM, "high": HIGH,
                       "share_high": "cellules fortes / cellules observées (au moins min_aircraft avions)"},
            "backfill_complete": pending == 0, "pending_days": pending, "fetch_errors": errors,
            "dates": dates,
            "zones": [{"id": zid, "name": name,
                       "high": [days[d][zid][0] for d in dates],
                       "medium": [days[d][zid][1] for d in dates],
                       "share_high": [days[d][zid][2] for d in dates]} for zid, name, _ in ZONES],
        })
        files = [daily_path]
        if latest_raw is not None:
            write_json_atomic(latest_path, {"date": latest, **common, "bbox": list(EUROPE_BBOX),
                                            "cells": latest_cells(latest_raw)})
        if latest_path.exists():
            files.append(latest_path)
        self.data_date = dates[-1]
        return files
