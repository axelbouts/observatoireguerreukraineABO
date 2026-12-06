"""Directions d'attaque dessinées par DeepStateMap (flèches), extraites de chaque snapshot téléchargé.

Chaque snapshot porte des points « Напрямок удару /// Direction of attack /// geoJSON.status.attack_direction » dont
la description désigne une icône `{icon=arrow_N}`, N de 1 à 16. Les icônes du site (images/custom/arrow_N.png) sont
une même flèche tournée par pas de 22,5° dans le sens horaire : arrow_4 vers l'est, arrow_8 vers le sud, arrow_12 vers
l'ouest, arrow_16 vers le nord. Cap = (N × 22,5) mod 360. Vérifié sur 467 flèches de 12 snapshots (2022-2026) :
97 % pointent du territoire occupé vers le territoire tenu par l'Ukraine (test : la profondeur dans le territoire
occupé diminue en avançant de 4 km dans le sens de la flèche).

DeepState n'utilise qu'un seul style de flèche (icône rouge, style « icon-1899-0288D1 ») : pas de flèches distinctes
pour les contre-attaques ukrainiennes. Les rares flèches qui pointent vers l'intérieur du territoire occupé sont
gardées et marquées `toward: "occupied"` (contre-attaque ukrainienne probable, interprétation de l'Observatoire).
La couleur du style est conservée (`style`) pour repérer un futur style distinct.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Any

from shapely import prepared
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipeline.core import source_ref, write_json_atomic

ARROW_STEP = 22.5
ARROW_COUNT = 16
PROBE_KM = 4.0
_ICON = re.compile(r"\{icon=arrow_(\d+)")
_STYLE = re.compile(r"icon-\d+-([0-9A-Fa-f]{6})")
_ATTACK = re.compile(r"attack_direction|Direction of attack|Напрямок удару", re.I)


def arrow_bearing(icon: int) -> float:
    """Cap (degrés, sens horaire depuis le nord) de l'icône DeepState arrow_N (1 ≤ N ≤ 16)."""
    if not 1 <= icon <= ARROW_COUNT:
        raise ValueError(f"icône de flèche inconnue : arrow_{icon}")
    return (icon * ARROW_STEP) % 360


def destination(lon: float, lat: float, bearing: float, km: float) -> tuple[float, float]:
    """Point à `km` dans la direction `bearing` (approximation plane, suffisante pour quelques km)."""
    b = math.radians(bearing)
    return (lon + km * math.sin(b) / (111.32 * math.cos(math.radians(lat))), lat + km * math.cos(b) / 110.57)


def toward(occupied: BaseGeometry, lon: float, lat: float, bearing: float) -> str:
    """"ukrainian_held" si la flèche sort du territoire occupé, "occupied" si elle s'y enfonce."""
    prep = prepared.prep(occupied)
    boundary = occupied.boundary

    def depth(x: float, y: float) -> float:  # > 0 dans le territoire occupé
        p = Point(x, y)
        d = boundary.distance(p)
        return d if prep.contains(p) else -d

    ahead = depth(*destination(lon, lat, bearing, PROBE_KM))
    behind = depth(*destination(lon, lat, bearing, -PROBE_KM))
    return "ukrainian_held" if ahead < behind else "occupied"


def parse_arrows(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """Flèches « direction d'attaque » d'un snapshot DeepState brut : position, icône, cap, couleur du style."""
    out = []
    for f in raw.get("features") or []:
        geom = f.get("geometry") or {}
        props = f.get("properties") or {}
        if geom.get("type") != "Point":
            continue
        m = _ICON.search(str(props.get("description", "")))
        if not m or not _ATTACK.search(str(props.get("name", ""))):
            continue
        icon = int(m[1])
        if not 1 <= icon <= ARROW_COUNT:
            continue
        lon, lat = geom["coordinates"][:2]
        style = _STYLE.search(str(props.get("styleUrl", "")))
        out.append({"lon": round(float(lon), 4), "lat": round(float(lat), 4), "icon": icon,
                    "bearing": arrow_bearing(icon), "style": style[1].upper() if style else None})
    return out


def attack_file(raw: dict[str, Any], src: dict[str, Any], day: date, occupied: BaseGeometry) -> dict[str, Any]:
    arrows = parse_arrows(raw)
    if not occupied.is_empty:
        for a in arrows:
            a["toward"] = toward(occupied, a["lon"], a["lat"], a["bearing"])
    else:
        for a in arrows:
            a["toward"] = "ukrainian_held"
    arrows.sort(key=lambda a: (a["lon"], a["lat"]))
    return {"date": day.isoformat(), "source": source_ref(src), "declared_by": src["declared_by"], "arrows": arrows}


def write_attack_index(front_dir: Path, today: date) -> Path:
    """Index des jours disponibles ; supprime les fichiers dont le snapshot du jour n'est plus stocké."""
    adir = front_dir / "attack_directions"
    adir.mkdir(parents=True, exist_ok=True)
    stored = {p.stem for p in (front_dir / "daily").glob("*.geojson")}
    for p in adir.glob("????-??-??.json"):
        if p.stem not in stored:
            p.unlink()
    days = sorted(p.stem for p in adir.glob("????-??-??.json"))
    path = adir / "index.json"
    write_json_atomic(path, {"updated": today.isoformat(), "days": days})
    return path


def load_occupied(daily_path: Path) -> BaseGeometry:
    """Territoire occupé d'un snapshot journalier déjà normalisé (front/daily/<jour>.geojson)."""
    fc = json.loads(daily_path.read_text(encoding="utf-8"))
    parts = [shape(f["geometry"]) for f in fc["features"] if f["properties"].get("layer") == "occupied"]
    return unary_union(parts) if parts else Point().buffer(0)
