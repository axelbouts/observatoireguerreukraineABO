"""Drones ukrainiens « interceptés et détruits » au-dessus de la Russie, selon le ministère russe de la Défense.

Source : canal Telegram public @mod_russia (prévisualisation web). On ne retient que les messages
« дежурными средствами/силами ПВО … » (interceptions au-dessus du territoire russe), pas les bilans de la
zone des combats ni les récapitulatifs hebdomadaires. Chiffres déclarés par la Russie (declared_by = RU).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.telegram import crawl_channel, empty_state

MOSCOW_OFFSET = timedelta(hours=3)
BACKFILL_UNTIL = date(2023, 1, 1)

NUM_WORDS = {
    "один": 1, "одна": 1, "одного": 1, "два": 2, "две": 2, "двух": 2, "три": 3, "трех": 3, "трёх": 3,
    "четыре": 4, "четырех": 4, "четырёх": 4, "пять": 5, "пяти": 5, "шесть": 6, "шести": 6, "семь": 7, "семи": 7,
    "восемь": 8, "восьми": 8, "девять": 9, "девяти": 9, "десять": 10, "десяти": 10,
}
_WORDS = "|".join(sorted(NUM_WORDS, key=len, reverse=True))
NUM = rf"(\d+|{_WORDS})"
_TOTAL = re.compile(rf"(?<![\w-]){NUM}\s+(?:украинск\w+\s+)?беспилотн", re.I)
_LISTED = re.compile(rf"(?<![\w-]){NUM}\s+БПЛА", re.I)
_SINGLE = re.compile(r"(?:уничтожен|перехвачен|сбит)\s+(?:украинский\s+)?(?:БПЛА|беспилотный)", re.I)
_RELEVANT = re.compile(r"дежурн\w+\s+(?:средствами|силами)\s+ПВО", re.I)
_EXCLUDE = re.compile(r"недел|Главное за день", re.I)


def _n(tok: str) -> int:
    return int(tok) if tok.isdigit() else NUM_WORDS[tok.lower()]


def parse_claim(post: dict[str, Any]) -> dict[str, Any] | None:
    text = post["text"]
    if not _RELEVANT.search(text) or _EXCLUDE.search(text):
        return None
    if m := _TOTAL.search(text):
        count = _n(m[1])
    else:
        count = sum(_n(x) for x in _LISTED.findall(text)) + len(_SINGLE.findall(text))
    if count <= 0:
        return None
    local = datetime.fromisoformat(post["datetime"]) + MOSCOW_OFFSET
    return {"post_id": post["id"], "post_url": post["url"], "date": local.date().isoformat(),
            "period": "night" if re.search(r"ночи|ночь", text, re.I) else "day", "drones": count}


class RuModDronesCollector:
    name = "strikes_ru_mod"

    def __init__(self, max_pages: int = 200, delay: float = 1.0):
        self.max_pages = max_pages
        self.delay = delay
        self.data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["ru_mod"]
        path = ctx.data_dir / "strikes" / "ru_mod_drones.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = prev.get("state") or empty_state()
        claims: list[dict[str, Any]] = []
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_claim, claims,
                          max_pages=self.max_pages, delay=self.delay, backfill_until=BACKFILL_UNTIL)
        finally:
            by_id = {c["post_id"]: c for c in prev.get("claims", [])}
            by_id.update({c["post_id"]: c for c in claims})
            merged = sorted(by_id.values(), key=lambda c: c["post_id"])
            write_json_atomic(path, {
                "source": source_ref(src), "declared_by": src["declared_by"], "updated": ctx.today.isoformat(),
                "state": st, "claims": merged})
            self.data_date = max((c["date"] for c in merged), default=None)
        return [path]
