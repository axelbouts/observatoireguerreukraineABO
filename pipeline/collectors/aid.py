"""Aide internationale à l'Ukraine : Kiel Institute, Ukraine Support Tracker.

Les CSV publiés par le Kiel Institute pour ses graphiques (dépôt GitHub public) : allocations mensuelles par
donateur et par type (militaire, financière, humanitaire), total mensuel, mode d'acquisition des armes
(stocks, achats, PURL de l'OTAN), matériel lourd par donateur. Montants en milliards d'euros (EUR, prix courants
tels que publiés). On ne recalcule rien : on agrège seulement par donateur et on garde les séries.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from pipeline.core import Context, source_ref, write_json_atomic

FILES = ("release_info", "data_explorer", "total_allocations", "procurement_trends", "weapons")


def read_csv(body: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))


def _f(v: str) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def build(tables: dict[str, list[dict[str, str]]]) -> dict[str, Any]:
    rel = tables["release_info"][0]
    for need, cols in (("data_explorer", {"country", "iso", "year", "month", "military", "financial", "humanitarian"}),
                       ("total_allocations", {"year", "month", "military", "financial", "humanitarian"})):
        if not tables[need] or not cols <= set(tables[need][0]):
            raise ValueError(f"Kiel : colonnes inattendues dans {need}.csv")
    donors: dict[str, dict[str, Any]] = {}
    for r in tables["data_explorer"]:
        d = donors.setdefault(r["iso"], {"iso": r["iso"], "name": r["country"], "military": 0.0, "financial": 0.0,
                                         "humanitarian": 0.0, "total": 0.0, "pct_gdp": 0.0, "last_month": ""})
        for k in ("military", "financial", "humanitarian", "total", "pct_gdp"):
            d[k] += _f(r.get(k, ""))
        d["last_month"] = max(d["last_month"], f"{int(r['year'])}-{int(r['month']):02d}")
    for d in donors.values():
        for k in ("military", "financial", "humanitarian", "total"):
            d[k] = round(d[k], 3)
        d["pct_gdp"] = round(d["pct_gdp"], 3)
    monthly = [{"month": f"{int(r['year'])}-{int(r['month']):02d}",
                **{k: round(_f(r[k]), 3) for k in ("military", "financial", "humanitarian")}}
               for r in tables["total_allocations"]]
    proc = [{"month": f"{int(r['year'])}-{int(r['month']):02d}",
             **{k: round(_f(r.get(k, "")), 3) for k in ("stockpile", "procurement", "unspecified", "nato_purl")}}
            for r in tables["procurement_trends"]]
    weapons = [{"donor": r["donor"], "category": r["category"], "count": int(_f(r["number_of_weapons"])),
                "value_eur": round(_f(r["monetary_value_eur"])), "list": r["weapons_list"]}
               for r in tables["weapons"]]
    return {"release": {"number": int(rel["release"]), "period": rel["period"], "date": rel["date"],
                        "label": rel["label"]},
            "unit": "milliards d'euros",
            "donors": sorted(donors.values(), key=lambda d: -d["total"]),
            "monthly": sorted(monthly, key=lambda m: m["month"]),
            "procurement": sorted(proc, key=lambda m: m["month"]),
            "weapons": weapons}


class KielAidCollector:
    name = "aid_kiel"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["kiel"]
        tables = {f: read_csv(ctx.fetch(f"{src['urls']['data']}{f}.csv")) for f in FILES}
        out = build(tables)
        self.data_date = out["release"]["date"]
        path = ctx.data_dir / "aid" / "kiel.json"
        write_json_atomic(path, {"source": source_ref(src), "declared_by": src["declared_by"],
                                 "updated": ctx.today.isoformat(), **out})
        return [path]
