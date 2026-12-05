"""Collecteurs de pertes : État-major UA, Oryx, Mediazona, UALosses, déclarations saisies à la main.

Chaque source garde sa propre série : rien n'est fusionné entre sources (spec 6.3).
"""
from __future__ import annotations

import html as htmllib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.net import FetchError

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def upsert(history: list[dict], record: dict) -> list[dict]:
    """Remplace l'entrée de même date (ou l'ajoute) et trie par date."""
    out = [h for h in history if h["date"] != record["date"]] + [record]
    return sorted(out, key=lambda h: h["date"])


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


# --- État-major UA (pertes russes selon l'Ukraine) ---------------------------

UAGS_PAGE = 50
UAGS_MAX_PAGES = 60


class UaGsCollector:
    name = "losses_ua_gs"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["ua_gs"]
        path = ctx.data_dir / "losses" / "ua_gs.json"
        records: list[dict] = _load(path).get("records", [])
        # l'API est triée par date croissante : on reprend juste avant la fin connue
        offset = max(0, len(records) - 2)
        fetched = 0
        for _ in range(UAGS_MAX_PAGES):
            try:
                body = json.loads(ctx.fetch(f"{src['urls']['api']}?offset={offset}&limit={UAGS_PAGE}"))
            except FetchError:
                if fetched:  # l'API répond 422 au-delà de la dernière page
                    break
                raise
            page = (body.get("data") or {}).get("records") or []
            for r in page:
                stats = r.get("stats") or {}
                if not DATE_RE.match(str(r.get("date", ""))):
                    continue
                rec = {"date": r["date"], **{k: int(v) for k, v in stats.items() if isinstance(v, int)}}
                records = upsert(records, rec)
                fetched += 1
            if len(page) < UAGS_PAGE or not (body["data"].get("paging") or {}).get("next_url"):
                break
            offset += len(page)
        if not fetched:
            raise ValueError("API État-major : aucune donnée renvoyée")
        self.data_date = records[-1]["date"]
        write_json_atomic(path, {
            "source": source_ref(src), "declared_by": src["declared_by"], "subject": "RU",
            "updated": ctx.today.isoformat(), "records": records})
        return [path]


# --- Oryx (matériel détruit documenté) ----------------------------------------

_ORYX_TOTAL = re.compile(r"^(Russia|Ukraine) - (\d+), of which: (.+)$")
_ORYX_CAT = re.compile(r"^(.+?) \((\d+), of which (.+)\)$")
_ORYX_KIND = ("destroyed", "damaged", "abandoned", "captured")


def _kinds(s: str) -> dict[str, int]:
    found = dict(re.findall(r"(destroyed|damaged|abandoned|captured): (\d+)", s))
    return {k: int(found.get(k, 0)) for k in _ORYX_KIND}


def parse_oryx(page: str) -> dict[str, Any]:
    totals = None
    categories = []
    for h in re.findall(r"<h3[^>]*>(.*?)</h3>", page, re.S):
        t = _text(h)
        if m := _ORYX_TOTAL.match(t):
            totals = {"total": int(m[2]), **_kinds(m[3])}
        elif (m := _ORYX_CAT.match(t)) and not t.startswith("Losses of"):
            categories.append({"name": m[1], "total": int(m[2]), **_kinds(m[3])})
    if totals is None or not categories:
        raise ValueError("Oryx : mise en page inattendue (totaux ou catégories introuvables)")
    return {"totals": totals, "categories": categories}


class OryxCollector:
    name = "losses_oryx"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["oryx"]
        path = ctx.data_dir / "losses" / "oryx.json"
        current = {side: parse_oryx(ctx.fetch(src["urls"][side]).decode("utf-8", "replace")) for side in ("RU", "UA")}
        record = {"date": ctx.today.isoformat(), **{side: current[side]["totals"] for side in current}}
        history = upsert(_load(path).get("history", []), record)
        self.data_date = ctx.today.isoformat()
        write_json_atomic(path, {
            "source": source_ref(src), "declared_by": src["declared_by"], "updated": ctx.today.isoformat(),
            "current": current, "history": history})
        return [path]


# --- Compteurs nominatifs (Mediazona, UALosses) ------------------------------

_MONTHS = {m: i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
     "November", "December"], 1)}


def parse_mediazona(page: str, today: date) -> dict[str, Any]:
    m = re.search(r'og:description" content="([\d,\s]+) deaths confirmed by (\w+) (\d{1,2})', page)
    if not m or m[2] not in _MONTHS:
        raise ValueError("Mediazona : chiffre d'en-tête introuvable")
    d = date(today.year, _MONTHS[m[2]], int(m[3]))
    if d > today:
        d = d.replace(year=today.year - 1)
    return {"date": d.isoformat(), "killed": int(re.sub(r"\D", "", m[1]))}


_UAL_STATUS = {"Dead": "dead", "Missing": "missing", "Prisoner": "prisoner", "Released from captivity": "released"}


def parse_ualosses(page: str) -> dict[str, int]:
    total = re.search(r'header-stat-main">\s*(\d+) people', page)
    got = {_UAL_STATUS[alt]: int(n) for n, alt in re.findall(r'(\d+)\s*<img [^>]*alt="([^"]+)"', page)
           if alt in _UAL_STATUS}
    if not total or set(got) != set(_UAL_STATUS.values()):
        raise ValueError("UALosses : compteurs d'en-tête introuvables")
    return {"total": int(total[1]), **got}


class _CounterCollector:
    key = ""
    subject = ""
    out = ""

    data_date: str | None = None

    def parse(self, page: str, today: date) -> dict[str, Any]:
        raise NotImplementedError

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources[self.key]
        path = ctx.data_dir / "losses" / self.out
        record = self.parse(ctx.fetch(src["urls"]["site"]).decode("utf-8", "replace"), ctx.today)
        history = upsert(_load(path).get("history", []), record)
        self.data_date = history[-1]["date"]
        write_json_atomic(path, {
            "source": source_ref(src), "declared_by": src["declared_by"], "subject": self.subject,
            "updated": ctx.today.isoformat(), "history": history})
        return [path]


class MediazonaCollector(_CounterCollector):
    name = "losses_mediazona"
    key, subject, out = "mediazona", "RU", "mediazona.json"

    def parse(self, page: str, today: date) -> dict[str, Any]:
        return parse_mediazona(page, today)


class UaLossesCollector(_CounterCollector):
    name = "losses_ualosses"
    key, subject, out = "ualosses", "UA", "ualosses.json"

    def parse(self, page: str, today: date) -> dict[str, Any]:
        return {"date": today.isoformat(), **parse_ualosses(page)}


# --- Saisies manuelles (YAML édité à la main -> JSON validé par schéma) --------

class ManualYamlCollector:
    """Convertit un YAML saisi à la main (`items`, triés par date décroissante) en JSON validé."""

    def __init__(self, name: str, yaml_rel: str, json_rel: str):
        self.name, self.yaml_rel, self.json_rel = name, yaml_rel, json_rel
        self.data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.data_dir / self.yaml_rel
        raw = yaml.safe_load(src.read_text(encoding="utf-8")) if src.exists() else {}
        items = [{**it, "date": str(it["date"])} for it in (raw or {}).get("items") or []]
        items.sort(key=lambda i: i["date"], reverse=True)
        self.data_date = items[0]["date"] if items else None
        path = ctx.data_dir / self.json_rel
        write_json_atomic(path, {"items": items})
        return [path]


def StatementsCollector() -> ManualYamlCollector:  # noqa: N802 — fabrique au nom historique
    return ManualYamlCollector("losses_statements", "losses/statements.yaml", "losses/statements.json")


def DronesProductionCollector() -> ManualYamlCollector:  # noqa: N802
    return ManualYamlCollector("drones_production", "drones/production.yaml", "drones/production.json")


def GeoHighlightsCollector() -> ManualYamlCollector:  # noqa: N802
    return ManualYamlCollector("geopolitics_highlights", "geopolitics/highlights.yaml", "geopolitics/highlights.json")
