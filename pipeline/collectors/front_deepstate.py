"""Collecteur DeepStateMap : un snapshot fusionné par couche et par jour."""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.collectors.attack_directions import attack_file, load_occupied, write_attack_index
from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.normalize import classify_deepstate, dissolve, simplify, to_geojson

log = logging.getLogger(__name__)
DAILY_WINDOW_DAYS = 60
RETENTION_DAYS = 365
MAX_DOWNLOADS = 400
MAX_ARROW_BACKFILL = 40  # snapshots déjà stockés re-téléchargés par exécution pour en extraire les flèches


def _created(item: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(item["createdAt"].replace("Z", "+00:00"))


def pick_daily_snapshots(history: list[dict[str, Any]], have: dict[date, int], today: date) -> dict[date, int]:
    """Dernier snapshot de chaque jour sur la fenêtre récente, dernier de chaque semaine ISO avant.

    `have` associe chaque jour stocké à l'id du snapshot utilisé : un snapshot plus récent du même jour
    (publié après la collecte du matin) remplace le fichier.
    """
    cutoff = today - timedelta(days=DAILY_WINDOW_DAYS)
    have_weeks = {d.isocalendar()[:2] for d in have}
    latest: dict[Any, dict[str, Any]] = {}
    for item in history:
        if not item.get("status", True):
            continue
        day = _created(item).date()
        if day > today:
            continue
        key = day if day >= cutoff else day.isocalendar()[:2]
        if key not in latest or _created(item) > _created(latest[key]):
            latest[key] = item
    picked = {}
    for key, item in latest.items():
        day = _created(item).date()
        if item["id"] <= have.get(day, -1) or (not isinstance(key, date) and day not in have and key in have_weeks):
            continue
        picked[day] = item["id"]
    return dict(sorted(picked.items()))


def build_snapshot(raw: dict[str, Any], src: dict[str, Any], day: date) -> dict[str, Any]:
    if raw.get("type") != "FeatureCollection" or not isinstance(raw.get("features"), list):
        raise ValueError("snapshot DeepState : FeatureCollection attendue")
    by_layer: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in raw["features"]:
        geom = f.get("geometry") or {}
        if geom.get("type") not in ("Polygon", "MultiPolygon", "GeometryCollection"):
            continue
        layer = classify_deepstate(f.get("properties") or {}, src["classify"])
        if layer:
            by_layer[layer].append(geom)
    if "occupied" not in by_layer:
        raise ValueError("snapshot DeepState sans territoire occupé : format probablement changé")
    features = []
    for layer in sorted(by_layer):
        geom = simplify(dissolve(by_layer[layer]))
        if geom.is_empty:
            continue
        features.append({"type": "Feature", "geometry": to_geojson(geom), "properties": {
            "layer": layer, "source": source_ref(src), "declared_by": src["declared_by"], "date": day.isoformat()}})
    return {"type": "FeatureCollection", "features": features}


def prune_daily(daily_dir: Path, today: date) -> None:
    """Au-delà de RETENTION_DAYS, ne garde que le fichier le plus récent de chaque semaine ISO."""
    cutoff = today - timedelta(days=RETENTION_DAYS)
    old = sorted(d for d in (date.fromisoformat(p.stem) for p in daily_dir.glob("*.geojson")) if d < cutoff)
    keep = {}
    for d in old:
        keep[d.isocalendar()[:2]] = d
    for d in old:
        if keep[d.isocalendar()[:2]] != d:
            (daily_dir / f"{d.isoformat()}.geojson").unlink()


def write_index(front_dir: Path, ids: dict[str, int] | None = None) -> Path:
    days = sorted(p.stem for p in (front_dir / "daily").glob("*.geojson"))
    path = front_dir / "index.json"
    known = ids or {}
    write_json_atomic(path, {"days": days, "ids": {d: known[d] for d in days if d in known}})
    return path


def _stored_ids(front_dir: Path, today: date) -> dict[date, int]:
    """Ids des snapshots stockés. Sans id connu (ancien index), seuls les 2 derniers jours sont revérifiés."""
    index = front_dir / "index.json"
    ids = json.loads(index.read_text()).get("ids", {}) if index.exists() else {}
    out = {}
    for p in (front_dir / "daily").glob("*.geojson"):
        d = date.fromisoformat(p.stem)
        out[d] = ids.get(p.stem, 0 if d >= today - timedelta(days=2) else 1 << 62)
    return out


def latest_of_day(history: list[dict[str, Any]]) -> dict[str, int]:
    """Id du dernier snapshot publié de chaque jour (celui que `pick_daily_snapshots` retient)."""
    best: dict[str, dict[str, Any]] = {}
    for item in history:
        if not item.get("status", True):
            continue
        d = _created(item).date().isoformat()
        if d not in best or _created(item) > _created(best[d]):
            best[d] = item
    return {d: it["id"] for d, it in best.items()}


class DeepStateCollector:
    name = "front_deepstate"
    data_date: str | None = None

    def __init__(self, max_arrow_backfill: int = MAX_ARROW_BACKFILL):
        self.max_arrow_backfill = max_arrow_backfill

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["deepstate"]
        front = ctx.data_dir / "front"
        daily = front / "daily"
        daily.mkdir(parents=True, exist_ok=True)
        history = json.loads(ctx.fetch(src["urls"]["history"]))
        if not isinstance(history, list):
            raise ValueError("historique DeepState : liste attendue")
        have = _stored_ids(front, ctx.today)
        ids = {d.isoformat(): i for d, i in have.items() if i < 1 << 62}
        todo = list(pick_daily_snapshots(history, have, ctx.today).items())
        if len(todo) > MAX_DOWNLOADS:
            log.warning("%d snapshots à rattraper, %d cette fois", len(todo), MAX_DOWNLOADS)
            todo = todo[-MAX_DOWNLOADS:]
        written, failures = [], []
        for day, sid in todo:
            try:  # un snapshot illisible est ignoré, les autres sont gardés
                raw = json.loads(ctx.fetch(src["urls"]["snapshot"].format(id=sid)))
                snap = build_snapshot(raw, src, day)
            except Exception as exc:
                log.warning("snapshot %s (%s) ignoré : %s", sid, day, exc)
                failures.append(f"{day}: {exc}")
                continue
            path = daily / f"{day.isoformat()}.geojson"
            write_json_atomic(path, snap)
            ids[day.isoformat()] = sid
            written.append(path)
            try:
                written.append(self._write_arrows(front, raw, src, day))
            except Exception as exc:  # les flèches sont un à-côté : le front reste écrit
                log.warning("flèches du %s ignorées : %s", day, exc)
        if todo and not written:
            raise ValueError(f"aucun snapshot lisible ({failures[0]})")
        prune_daily(daily, ctx.today)
        written += self._backfill_arrows(ctx, front, src, history)
        written.append(write_attack_index(front, ctx.today))
        stored = sorted(p.stem for p in daily.glob("*.geojson"))
        self.data_date = stored[-1] if stored else None
        return [p for p in written if p.exists()] + [write_index(front, ids)]

    @staticmethod
    def _write_arrows(front: Path, raw: dict[str, Any], src: dict[str, Any], day: date) -> Path:
        path = front / "attack_directions" / f"{day.isoformat()}.json"
        occupied = load_occupied(front / "daily" / f"{day.isoformat()}.geojson")
        write_json_atomic(path, attack_file(raw, src, day, occupied))
        return path

    def _backfill_arrows(self, ctx: Context, front: Path, src: dict[str, Any], history: list) -> list[Path]:
        """Flèches des jours stockés avant leur extraction : snapshot re-téléchargé (du plus récent au plus ancien)."""
        adir = front / "attack_directions"
        ids = latest_of_day(history)
        missing = sorted((p.stem for p in (front / "daily").glob("*.geojson")
                          if not (adir / f"{p.stem}.json").exists() and p.stem in ids), reverse=True)
        out = []
        for d in missing[:self.max_arrow_backfill]:
            try:
                raw = json.loads(ctx.fetch(src["urls"]["snapshot"].format(id=ids[d])))
                out.append(self._write_arrows(front, raw, src, date.fromisoformat(d)))
            except Exception as exc:  # une flèche manquante n'empêche pas la collecte du front
                log.warning("flèches du %s ignorées : %s", d, exc)
        return out
