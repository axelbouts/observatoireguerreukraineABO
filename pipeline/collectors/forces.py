"""Forces et activité par secteur (couverture partielle, estimation).

Agrège, pour chaque secteur de data/forces/sectors.geojson :
- l'activité du fil OSINT (mentions sur 7 et 30 jours, par thème, derniers items) ;
- les unités citées dans le fil OSINT (relevé automatique par motifs : brigades, divisions, régiments…) ;
- les unités saisies à la main dans data/forces/units.yaml (avec source et date).
Aucune source ouverte fiable d'ordre de bataille : l'interface l'affiche explicitement.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.core import Context, write_json_atomic

_UA_ABBR = r"ОМБр|ОШБр|ОДШБр|ОАеМБр|ОМПБр|ОТБр|ОБрТрО|ОГШБр|ОАБр|ОБрМП|ОПДШБр|ОСШБр"
UNIT_PATTERNS: list[tuple[re.Pattern[str], str | None]] = [
    (re.compile(rf"(?<!\d)(\d{{1,3}})(?:-?\w{{0,3}})?\s+({_UA_ABBR})\b"), "UA"),
    (re.compile(r"\b(\d{1,3})(?:st|nd|rd|th) (?:Separate |Mechani[sz]ed |Assault |Airborne |Air Assault |Marine |Motori[sz]ed Rifle |"
                r"Guards |Tank |Territorial Defen[cs]e |Combined Arms |Naval Infantry |Jaeger |Mountain Assault )*"
                r"(Brigade|Division|Regiment|Corps|Army)\b"), None),
    (re.compile(r"(?<!\d)(\d{1,3})-?(?:я|й|ї|а)?\s+(?:гвардейск\w+\s+|окрем\w+\s+)?"
                r"(мотострелков\w+|танков\w+|десантно-штурмов\w+|механізован\w+|штурмов\w+|морской пехоты|морської піхоти)\s+"
                r"(бригад\w*|дивизи\w*|дивізі\w*|полк\w*)", re.I), None),
]


def find_units(text: str) -> list[tuple[str, str | None]]:
    """[(désignation normalisée, camp ou None)]"""
    out: list[tuple[str, str | None]] = []
    for rx, side in UNIT_PATTERNS:
        for m in rx.finditer(text):
            name = re.sub(r"\s+", " ", m.group(0)).strip()
            s = side
            before = text[max(0, m.start() - 30):m.start()].lower()
            if s is None and re.search(r"ukrain|україн|украин|всу|зсу", before):
                s = "UA"
            elif s is None and re.search(r"russian|росі|росс|вс рф", before):
                s = "RU"
            out.append((name, s))
    return out


class ForcesCollector:
    name = "forces"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        sectors_geo = json.loads((ctx.data_dir / "forces" / "sectors.geojson").read_text(encoding="utf-8"))
        names = [f["properties"]["name"] for f in sectors_geo["features"]]
        osint_path = ctx.data_dir / "osint" / "feed.json"
        items = json.loads(osint_path.read_text(encoding="utf-8")).get("items", []) if osint_path.exists() else []
        units_path = ctx.data_dir / "forces" / "units.yaml"
        manual = (yaml.safe_load(units_path.read_text(encoding="utf-8")) or {}).get("items") or [] if units_path.exists() else []

        end = datetime.combine(ctx.today, datetime.min.time(), UTC) + timedelta(days=1)
        d7, d30 = (end - timedelta(days=7)).isoformat(), (end - timedelta(days=30)).isoformat()
        out: dict[str, Any] = {n: {"osint_7d": 0, "osint_30d": 0, "by_tag": {}, "latest": [], "units_cited": {},
                                   "units_manual": []} for n in names}
        for it in items:  # du plus récent au plus ancien
            if it["date"] < d30:
                continue
            for sec in it["sectors"]:
                if sec not in out:
                    continue
                s = out[sec]
                s["osint_30d"] += 1
                s["osint_7d"] += it["date"] >= d7
                for t in it["tags"]:
                    s["by_tag"][t] = s["by_tag"].get(t, 0) + 1
                if len(s["latest"]) < 6:
                    s["latest"].append({k: it[k] for k in ("date", "title", "url", "declared_by")} | {"source": it["source"]["name"]})
                if len(it["sectors"]) == 1:  # unité attribuée au secteur seulement si l'item n'en cite qu'un
                    for name, side in find_units(f"{it['title']}\n{it['text']}"):
                        u = s["units_cited"].setdefault(name, {"name": name, "side": side, "mentions": 0,
                                                               "last_seen": it["date"], "url": it["url"]})
                        u["mentions"] += 1
        for u in manual:
            sec = u.get("sector")
            if sec in out:
                out[sec]["units_manual"].append({**u, "as_of": str(u["as_of"])})
        for s in out.values():
            s["units_cited"] = sorted(s["units_cited"].values(), key=lambda u: -u["mentions"])[:15]
        self.data_date = items[0]["date"][:10] if items else None
        path = ctx.data_dir / "forces" / "by_sector.json"
        write_json_atomic(path, {"updated": ctx.today.isoformat(), "sectors": out})
        return [path]
