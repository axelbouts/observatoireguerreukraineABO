"""Lecture de canaux Telegram publics via la prévisualisation web t.me/s/<canal> (sans compte ni API).

`crawl_channel` parcourt le canal par pages (?before=<id>) avec un budget de pages par exécution et
un état persistant :
- newest : tout ce qui est au-dessus a été vu ; n'avance que lorsque la remontée l'a rejoint ;
- gaps : intervalles [before, stop] restant à parcourir (panne plus longue que le budget) ;
- oldest / done : progression de l'historique (désactivable avec backfill_until=None).
"""
from __future__ import annotations

import html
import logging
import re
import time
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

log = logging.getLogger(__name__)

EMPTY_PAGE_PROBES = (10, 30, 100, 300)  # sondes sous une page vide avant de conclure au début du canal


def plain(fragment: str) -> str:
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
                      "text": plain(m_text.group(1)) if m_text else ""})
    return posts


def _fetch_retry(fetch: Callable[[str], bytes], url: str, retries: int = 2, pause: float = 5.0) -> bytes:
    """Une coupure réseau ponctuelle (reset, timeout) ne doit pas interrompre un long parcours."""
    for attempt in range(retries + 1):
        try:
            return fetch(url)
        except ValueError:
            raise
        except Exception as exc:
            if attempt == retries:
                raise
            log.warning("échec réseau sur %s (%s), nouvel essai", url, exc)
            time.sleep(pause * (attempt + 1))
    raise AssertionError("inatteignable")


def empty_state() -> dict[str, Any]:
    return {"newest": 0, "oldest": None, "done": False, "gaps": []}


def crawl_channel(fetch: Callable[[str], bytes], feed: str, state: dict[str, Any],
                  parse: Callable[[dict[str, Any]], Any], sink: list[Any], *, max_pages: int, delay: float,
                  backfill_until: date | None) -> None:
    """Parcourt le canal, ajoute à `sink` les résultats non nuls de `parse` pour chaque nouveau message
    et met `state` à jour en place.

    Si une page échoue, l'exception remonte mais `state` et `sink` reflètent le travail déjà fait :
    l'appelant les écrit dans un finally.
    backfill_until : date jusqu'à laquelle remonter l'historique ; None = pas d'historique.
    """
    channel = feed.rstrip("/").rsplit("/", 1)[-1]
    out = sink
    budget = [max_pages]

    def crawl(before: int | None, stop_at: int) -> tuple[int | None, bool]:
        """Descend depuis `before` jusqu'à stop_at (exclu). Retourne (plus petit id vu, terminé)."""
        lowest = None
        while budget[0] > 0:
            budget[0] -= 1
            url = feed if before is None else f"{feed}?before={before}"
            try:
                posts = parse_channel_page(_fetch_retry(fetch, url).decode("utf-8"), channel)
            except ValueError:
                if before is None:
                    raise  # la page d'accueil du canal doit toujours contenir des messages
                # Telegram renvoie parfois une page vide juste au-dessus d'une série de messages supprimés
                # (@mod_russia : ?before=53874 vide, ?before=53860 non) : on sonde plus bas avant de conclure.
                posts = []
                for step in EMPTY_PAGE_PROBES:
                    if before - step <= stop_at + 1 or budget[0] <= 0:
                        break
                    budget[0] -= 1
                    try:
                        posts = parse_channel_page(
                            _fetch_retry(fetch, f"{feed}?before={before - step}").decode("utf-8"), channel)
                        break
                    except ValueError:
                        continue
                if not posts:
                    return lowest, budget[0] > 0  # page vide : début du canal atteint (sauf budget épuisé)
            if delay:
                time.sleep(delay)
            for p in posts:
                if p["id"] > stop_at:
                    try:
                        r = parse(p)
                    except Exception as exc:  # un message anormal ne bloque jamais la collecte
                        log.warning("message %s ignoré : %s", p["url"], exc)
                        continue
                    if r:
                        out.append(r)
            before = min(p["id"] for p in posts)
            lowest = before if lowest is None else min(lowest, before)
            too_old = backfill_until is None or datetime.fromisoformat(posts[0]["datetime"]).date() < backfill_until
            if before <= stop_at + 1 or (too_old and stop_at == 0):
                return lowest, True
        return lowest, False

    st = state
    # 1) nouveaux messages, depuis le haut jusqu'au dernier id déjà vu
    prev_newest = st["newest"]
    top = parse_channel_page(fetch(feed).decode("utf-8"), channel)
    top_id = max(p["id"] for p in top)
    budget[0] += 1  # la page d'accueil est relue par crawl : ne la compter qu'une fois
    lowest, reached = crawl(None, prev_newest)
    if not reached and lowest is not None and prev_newest:
        st["gaps"].insert(0, [lowest, prev_newest])
    st["newest"] = max(prev_newest, top_id)
    if st["oldest"] is None:
        st["oldest"] = lowest
    # 2) trous laissés par une panne, en priorité sur l'historique
    while st["gaps"] and budget[0] > 0:
        before, stop = st["gaps"][0]
        low, reached = crawl(before, stop)
        if reached:
            st["gaps"].pop(0)
        elif low is not None:
            st["gaps"][0] = [low, stop]
    # 3) historique, par lots
    if backfill_until is None:
        st["done"] = True
    if not st["done"] and budget[0] > 0 and st["oldest"]:
        low, st["done"] = crawl(st["oldest"], 0)
        st["oldest"] = min(st["oldest"], low) if low else st["oldest"]
