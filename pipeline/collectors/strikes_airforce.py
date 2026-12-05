"""Frappes aériennes russes selon les bilans de l'armée de l'air ukrainienne (canal Telegram public).

Lecture via la prévisualisation web t.me/s/<canal> : pas de compte, pas d'API. Le texte est réduit
à du texte brut avant analyse. Les chiffres sont ceux déclarés par l'Ukraine (declared_by = UA).
"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.core import Context, source_ref, write_json_atomic

WAR_START = date(2022, 2, 24)
KYIV_OFFSET = timedelta(hours=2)

NUM_WORDS = {
    "одна": 1, "одну": 1, "однією": 1, "одною": 1, "два": 2, "дві": 2, "двома": 2, "три": 3, "трьома": 3,
    "чотири": 4, "чотирма": 4, "п'ять": 5, "п’ять": 5, "п'ятьма": 5, "п’ятьма": 5, "шість": 6, "шістьма": 6,
    "сім": 7, "сімома": 7, "вісім": 8, "вісьмома": 8, "дев'ять": 9, "дев’ять": 9, "дев'ятьма": 9,
    "дев’ятьма": 9, "десять": 10, "десятьма": 10,
}
_WORDS = "|".join(sorted((re.escape(w) for w in NUM_WORDS), key=len, reverse=True))
NUM = rf"(\d+(?:-[а-яії]+)?|{_WORDS})"
MONTHS = {"січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5, "червня": 6, "липня": 7,
          "серпня": 8, "вересня": 9, "жовтня": 10, "листопада": 11, "грудня": 12}
MODELS = ["Х-101", "Х-59", "Х-69", "Х-22", "Х-31", "Х-35", "Калібр", "Циркон", "Іскандер-М", "Іскандер-К",
          "Кинджал", "KN-23", "С-300", "С-400"]
_MODEL_RE = "|".join(re.escape(m) for m in MODELS)


def _n(token: str) -> int:
    token = token.lower()
    return NUM_WORDS[token] if token in NUM_WORDS else int(re.match(r"\d+", token).group())


def _plain(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", fragment)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def parse_channel_page(page: str, channel: str) -> list[dict[str, Any]]:
    chunks = page.split('data-post="')[1:]
    if not chunks:
        raise ValueError("page Telegram sans messages : format probablement changé")
    posts = []
    for chunk in chunks:
        m_id = re.match(rf"{re.escape(channel)}/(\d+)\"", chunk)
        m_text = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        m_time = re.search(r'<time datetime="([^"]+)"', chunk)
        if not (m_id and m_time):
            continue
        pid = int(m_id.group(1))
        posts.append({"id": pid, "datetime": m_time.group(1), "url": f"https://t.me/{channel}/{pid}",
                      "text": _plain(m_text.group(1)) if m_text else ""})
    return posts


def _report_date(text: str, posted: datetime) -> date:
    m = re.search(r"У ніч на (\d{1,2}) ([а-яії]+)", text)
    local = (posted + KYIV_OFFSET).date()
    if m and m.group(2) in MONTHS:
        d = date(local.year, MONTHS[m.group(2)], int(m.group(1)))
        return d if d <= local else date(local.year - 1, d.month, d.day)
    return local


def _missiles_partial(attack: str) -> bool:
    """Vrai si un type de missile est cité sans nombre (ex. « балістичними ракетами Іскандер-М »)."""
    for m in re.finditer(rf"ракет\w*\s+[^\n;]{{0,15}}?({_MODEL_RE})", attack, re.I):
        before = attack[max(0, m.start() - 40):m.start()].split()[-3:]
        if not any(re.fullmatch(NUM, w.strip("–-(\"«»“”"), re.I) for w in before):
            return True
    return False


def parse_report(post: dict[str, Any]) -> dict[str, Any] | None:
    text = post["text"]
    m_enemy = re.search(r"противник (атакував|завдав)", text)
    if not m_enemy:
        return None
    start = text.rfind("\n", 0, m_enemy.start()) + 1  # début de la ligne, après le titre
    cut = re.search(r"Повітряний напад відбивали|💥|Станом на", text[start:])
    end = start + cut.start() if cut else len(text)
    attack, rest = text[start:end], text[end:]
    m_drones = re.search(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?(?:БпЛА|безпілотник)", attack, re.I)
    if not m_drones and "ракет" not in attack:
        return None
    missiles = sum(_n(m.group(1)) for m in re.finditer(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?ракет", attack, re.I))
    by_model: dict[str, int] = {}
    for m in re.finditer(rf"{NUM}\s+[^\d\n;:()]{{0,40}}?({_MODEL_RE})", attack, re.I):
        by_model[m.group(2)] = by_model.get(m.group(2), 0) + _n(m.group(1))

    headline = text.split("\n", 1)[0]
    d_m = d_d = None
    zones = (headline, rest) if re.search(r"ЗБИТО|ПОДАВЛЕНО", headline) else (rest,)
    for zone in zones:  # le titre (« ЗБИТО … ») d'abord, sinon le corps
        d_m = re.search(rf"{NUM}\s+(?:[а-яії]+\s+)?ракет", zone, re.I)
        d_d = re.search(rf"{NUM}\s+(?:[а-яії]+\s+){{0,2}}?(?:БпЛА|безпілотник)", zone, re.I)
        if d_m or d_d:
            break
    hits = re.search(r"влучання[^.]*?на\s+(\d+)\s+локаці", text)
    posted = datetime.fromisoformat(post["datetime"])
    return {
        "date": _report_date(text, posted).isoformat(),
        "period": "day" if re.search(r"Протягом дня", text[:200]) else "night",
        "launched": {"missiles": missiles, "drones": _n(m_drones.group(1)) if m_drones else 0},
        "destroyed": {"missiles": _n(d_m.group(1)) if d_m else None, "drones": _n(d_d.group(1)) if d_d else None},
        "by_model": by_model,
        "hits_locations": int(hits.group(1)) if hits else None,
        "partial": _missiles_partial(attack),
        "post_id": post["id"],
        "post_url": post["url"],
    }


def _total(d: dict[str, Any]) -> int:
    return d["launched"]["missiles"] + d["launched"]["drones"]


def merge_days(existing: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un bilan par jour et par période (nuit/jour) : le plus important, les mises à jour étant plus petites."""
    def key(d: dict[str, Any]) -> tuple[str, str]:
        return d["date"], d.get("period", "night")

    by_key: dict[tuple[str, str], dict[str, Any]] = {key(d): d for d in existing}
    for d in new:
        cur = by_key.get(key(d))
        if cur is None or (_total(d), d["post_id"]) > (_total(cur), cur["post_id"]):
            by_key[key(d)] = d
    return [by_key[k] for k in sorted(by_key, key=lambda k: (k[0], k[1] != "night"))]


class AirforceCollector:
    name = "strikes_airforce"

    def __init__(self, max_pages: int = 300, delay: float = 1.0):
        self.max_pages = max_pages
        self.delay = delay

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["airforce_ua"]
        feed = src["urls"]["feed"]
        channel = feed.rstrip("/").rsplit("/", 1)[-1]
        path = ctx.data_dir / "strikes" / "daily.json"
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        newest, oldest = state.get("newest_post_id", 0), state.get("oldest_post_id")
        done = state.get("backfill_complete", False)
        reports: list[dict[str, Any]] = []
        budget = self.max_pages

        def crawl(before: int | None, stop_at: int) -> tuple[int | None, bool]:
            """Remonte les pages jusqu'à stop_at (exclu). Retourne (plus petit id vu, fin atteinte)."""
            nonlocal budget
            lowest = None
            while budget > 0:
                budget -= 1
                url = feed if before is None else f"{feed}?before={before}"
                posts = parse_channel_page(ctx.fetch(url).decode("utf-8"), channel)
                if self.delay:
                    time.sleep(self.delay)
                if not posts:
                    return lowest, True
                for p in posts:
                    if p["id"] > stop_at:
                        r = parse_report(p)
                        if r:
                            reports.append(r)
                before = min(p["id"] for p in posts)
                lowest = before if lowest is None else min(lowest, before)
                too_old = datetime.fromisoformat(posts[0]["datetime"]).date() < WAR_START
                if before <= stop_at + 1 or too_old:
                    return lowest, True
            return lowest, False

        top_page = parse_channel_page(ctx.fetch(feed).decode("utf-8"), channel)
        top_id = max(p["id"] for p in top_page)
        lowest, _ = crawl(None, newest)            # 1) rattrapage des nouveaux messages
        if oldest is None:
            oldest = lowest
        if not done and budget > 0 and oldest:    # 2) historique, par lots
            low, done = crawl(oldest, 0)
            oldest = min(oldest, low) if low else oldest

        out = {
            "source": source_ref(src), "declared_by": src["declared_by"],
            "updated": ctx.today.isoformat(), "newest_post_id": max(newest, top_id),
            "oldest_post_id": oldest, "backfill_complete": done,
            "days": merge_days(state.get("days", []), reports),
        }
        write_json_atomic(path, out)
        return [path]
