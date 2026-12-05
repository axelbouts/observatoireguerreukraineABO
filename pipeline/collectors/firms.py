"""Feux actifs détectés par satellite (NASA FIRMS, VIIRS 375 m) sur l'Ukraine et la Russie occidentale.

Fichiers CSV publics (fenêtre glissante de 48 h, sans clé), dédoublonnés d'une exécution à l'autre.
Agrégats journaliers par secteur du front et par oblast ; feux de forte puissance (FRP) hors Ukraine,
signature typique d'un site industriel en feu (dépôt, raffinerie) plutôt que d'un brûlis agricole.
Un feu détecté n'est pas une frappe : brûlis, incendies de forêt et torchères sont aussi captés.
"""
from __future__ import annotations

import csv
import io
import json
import logging
from datetime import timedelta
from pathlib import Path
from typing import Any

from shapely.geometry import Point, shape
from shapely.prepared import prep

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.oblasts import oblast_of

log = logging.getLogger(__name__)

BBOX = (22.0, 44.0, 50.0, 58.0)  # lon min, lat min, lon max, lat max : Ukraine + Russie occidentale
FILES = ("npp_europe", "npp_russia", "n20_europe", "n20_russia")
HIGH_FRP = 50.0  # MW
KEEP_DAYS = 120


def parse_csv(body: bytes) -> list[dict[str, Any]]:
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8", "replace"))))
    if rows and not {"latitude", "longitude", "acq_date", "acq_time", "frp", "confidence"} <= set(rows[0]):
        raise ValueError("FIRMS : colonnes inattendues")
    out = []
    for r in rows:
        try:
            lat, lon, frp = float(r["latitude"]), float(r["longitude"]), float(r["frp"] or 0)
        except ValueError:
            continue
        if not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]) or r["confidence"].lower() in ("l", "low"):
            continue
        out.append({"lat": round(lat, 4), "lon": round(lon, 4), "frp": round(frp, 1), "date": r["acq_date"],
                    "time": r["acq_time"].zfill(4), "sat": r.get("satellite", "")})
    return out


def _key(p: dict[str, Any]) -> str:
    return f"{p['date']}T{p['time']}|{p['lat']:.4f}|{p['lon']:.4f}|{p['sat']}"


class FirmsCollector:
    name = "firms"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["firms"]
        path = ctx.data_dir / "firms" / "fires.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        sectors_fc = json.loads((ctx.data_dir / "forces" / "sectors.geojson").read_text(encoding="utf-8"))
        sectors = [(f["properties"]["name"], prep(shape(f["geometry"]))) for f in sectors_fc["features"]]

        points: list[dict[str, Any]] = []
        errors = {}
        for key in FILES:
            try:
                points += parse_csv(ctx.fetch(src["urls"][key]))
            except Exception as exc:  # un fichier manquant (ex. NOAA-20 en maintenance) ne bloque pas les autres
                log.warning("FIRMS %s en échec : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]
        if len(errors) == len(FILES):
            raise RuntimeError("FIRMS : aucun fichier lu ; " + "; ".join(errors.values()))

        # La fenêtre glissante de 48 h couvre une date en partie au début, entièrement ensuite : pour chaque date,
        # on garde l'agrégat de l'exécution qui a vu le plus de points (pas d'état de dédoublonnage à publier).
        days: dict[str, Any] = prev.get("days", {})
        by_date: dict[str, dict[str, Any]] = {}
        for p in points:
            pt = Point(p["lon"], p["lat"])
            p["sector"] = next((n for n, g in sectors if g.contains(pt)), None)
            p["oblast"] = oblast_of(p["lon"], p["lat"], max_deg=0.0)
            d = by_date.setdefault(p["date"], {"total": 0, "sectors": {}, "oblasts": {}, "outside_ua": 0,
                                                "outside_ua_high_frp": 0})
            d["total"] += 1
            if p["sector"]:
                d["sectors"][p["sector"]] = d["sectors"].get(p["sector"], 0) + 1
            if p["oblast"]:
                d["oblasts"][p["oblast"]] = d["oblasts"].get(p["oblast"], 0) + 1
            else:
                d["outside_ua"] += 1
                d["outside_ua_high_frp"] += p["frp"] >= HIGH_FRP
        for d, agg in by_date.items():
            if agg["total"] >= days.get(d, {}).get("total", 0):
                days[d] = agg

        cutoff = (ctx.today - timedelta(days=KEEP_DAYS)).isoformat()
        days = {d: days[d] for d in sorted(days) if d >= cutoff}
        # points affichés sur la carte : 7 derniers jours, zone du front ou forte puissance, dédoublonnés
        d7 = (ctx.today - timedelta(days=7)).isoformat()
        shown_by_key = {_key(p): p for p in prev.get("points", []) + points
                        if p["date"] >= d7 and (p["sector"] or p["frp"] >= HIGH_FRP)}
        shown = sorted(shown_by_key.values(), key=lambda p: (p["date"], p["time"]), reverse=True)
        self.data_date = max(days) if days else None
        write_json_atomic(path, {
            "source": source_ref(src), "declared_by": src["declared_by"], "updated": ctx.today.isoformat(),
            "source_errors": errors, "high_frp_mw": HIGH_FRP, "days": days, "points": shown[:4000]})
        return [path]
