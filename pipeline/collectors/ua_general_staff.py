"""Indicateurs ukrainiens tirés de sources ukrainiennes publiques (declared_by = UA).

1. Combats par direction (`data/front/gs_engagements.json`) : le bilan quotidien de l'état-major général
   (Telegram @GeneralStaffZSU, « Оперативна інформація станом на 08:00 … ») donne le nombre total de « бойових
   зіткнень » de la veille et, paragraphe par paragraphe, le nombre d'attaques russes repoussées par direction
   (« На Костянтинівському напрямку зафіксовано 12 атак », « Тридцять одну атаку здійснив ворог на Покровському
   напрямку », « противник штурмових дій не проводив » = 0). Le bilan de 08:00 du jour J porte sur J-1 ; à défaut,
   celui de 22:00 de J (partiel, marqué `partial`).
2. Brigades ukrainiennes par direction (`data/forces/ua_sectors.json`) : brigades nommées avec une direction dans les
   messages de l'état-major (remerciements hebdomadaires…) et dans les items ukrainiens du fil OSINT. Règles de
   sécurité : jamais de position ni de localité enregistrée (seulement la direction), seulement des sources
   ukrainiennes déjà publiées, et AUCUNE mention de moins de 7 jours (retenue jusqu'à ce délai : l'état du parcours
   relit les 7 derniers jours à chaque collecte au lieu de les conserver).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.collectors.ua_directions import DIRECTIONS, canonical, find_direction_groups, info, town_direction
from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.telegram import crawl_channel, empty_state

KYIV_OFFSET = timedelta(hours=2)  # heure d'hiver ; le jour du bilan est lu dans son en-tête de toute façon
BACKFILL_UNTIL = date(2025, 6, 1)
DELAY_DAYS = 7

# --- nombres ukrainiens (toutes formes de cas usuelles) ---
_UNITS = {
    "один": 1, "одна": 1, "одну": 1, "одне": 1, "одного": 1, "однієї": 1, "одній": 1,
    "два": 2, "дві": 2, "двох": 2, "двічі": 2, "три": 3, "трьох": 3, "тричі": 3,
    "чотири": 4, "читири": 4, "чотирьох": 4,
    "пять": 5, "пяти": 5, "шість": 6, "шести": 6, "сім": 7, "семи": 7, "вісім": 8, "восьми": 8,
    "девять": 9, "девяти": 9, "десять": 10, "десяти": 10, "одинадцять": 11, "одинадцяти": 11,
    "дванадцять": 12, "дванадцяти": 12, "тринадцять": 13, "тринадцяти": 13, "чотирнадцять": 14,
    "чотирнадцяти": 14, "пятнадцять": 15, "пятнадцяти": 15, "шістнадцять": 16,
    "шістнадцяти": 16, "сімнадцять": 17, "сімнадцяти": 17, "вісімнадцять": 18, "вісімнадцяти": 18,
    "девятнадцять": 19, "девятнадцяти": 19,
}
_TENS = {"двадцять": 20, "двадцяти": 20, "тридцять": 30, "тридцяти": 30, "сорок": 40, "сорока": 40,
         "пятдесят": 50, "пятдесяти": 50, "шістдесят": 60, "шістдесяти": 60}
_APOS = re.compile(r"[’'ʼ`]")


def _w(words: dict[str, int]) -> str:
    return "|".join(sorted((re.escape(k) for k in words), key=len, reverse=True))


_NUM = rf"(?:\d+|(?:{_w(_TENS)})(?:\s+(?:{_w(_UNITS)}))?|{_w(_UNITS)})"


def number(tok: str) -> int:
    tok = _APOS.sub("", tok.lower())
    if tok.isdigit():
        return int(tok)
    parts = tok.split()
    if parts[0] in _TENS:
        return _TENS[parts[0]] + (_UNITS[parts[1]] if len(parts) > 1 else 0)
    return _UNITS[parts[0]]


_FILL = r"(?:(?!обстріл|авіа|удар|окупант|осіб|одиниц)[а-яіїєґ]+\s+){0,2}"
_ATTACK = (r"(?:атак|штурм|спроб|раз(?:и|ів)?\b|бойов\w*\s+зіткнен|боєзіткнен|наступальн\w*\s+ді|штурмов\w*\s+ді"
           r"|атакува|відбил)")
_COUNT = re.compile(rf"(?<![\w-])({_NUM})\s+{_FILL}{_ATTACK}", re.I)
_ONCE = re.compile(r"(?<![\w-])(?:один|одну)\s+раз\b|(?<![\w-])(двічі|тричі)(?![\w-])", re.I)
_ZERO = re.compile(r"(?:штурмов|наступальн|активн|атакувальн)\w*\s+(?:наступальн\w*\s+)?ді\w*\s+(?:\w+\s+)?не\s+"
                   r"(?:проводи|здійснюва|вів|вела|вели|зафіксован|відбувал)"
                   r"|не\s+намагав\w*\s+(?:покращ|просун|атакува)|не\s+атакува|атакувати\s+не\s+намагав"
                   r"|не\s+проводи\w*\s+(?:штурм|наступ|атак)", re.I)
# sans nombre : une seule attaque (« здійснив атаку », « зупинили ворожий штурм », « атакував в бік … »)
_ONE = re.compile(r"(?<![\w-])(?:атаку|штурм|спробу|наступальну\s+дію|штурмову\s+дію|боєзіткнення)(?![\w-])"
                  r"|(?<![\w-])(?:атакува|штурмува)\w*|намагав\w*\s+(?:покращити|просунутися)", re.I)
_TOTAL = re.compile(r"(?:зафіксовано|відбул\w*|відбувся|відбулося)\s+(\d[\d\s]*?)\s+бойов\w*\s+зіткнен", re.I)
_HEADER = re.compile(r"Оперативна інформація станом на (\d{1,2})[:.](\d{2})\s+(\d{2})\.(\d{2})\.(\d{4})")


def _norm_text(text: str) -> str:
    return _APOS.sub("", text)


def paragraph_count(par: str) -> int | None:
    """Nombre d'attaques annoncé dans un paragraphe de direction ; 0 si « pas d'action offensive » ; None sinon."""
    p = _norm_text(par)
    once, count = _ONCE.search(p), _COUNT.search(p)
    if once and (not count or once.start() < count.start()):
        return {"двічі": 2, "тричі": 3}.get((once[1] or "").lower(), 1)
    if count:
        return number(count[1])
    if _ZERO.search(p):
        return 0
    if _ONE.search(p):
        return 1
    return None


def parse_gs_report(post: dict[str, Any]) -> dict[str, Any] | None:
    """Bilan opérationnel de l'état-major -> {date, report, partial, total, by_direction, url, post_id}."""
    text = post["text"]
    h = _HEADER.search(text[:300])
    if not h:
        return None
    hour = int(h[1])
    day = date(int(h[5]), int(h[4]), int(h[3]))
    morning = hour < 12
    report_date = day - timedelta(days=1) if morning else day
    total: int | None = None
    by_dir: dict[str, int] = {}
    for par in re.split(r"\n\s*", text):
        groups = find_direction_groups(par)
        if not groups:
            if total is None and (m := _TOTAL.search(par)):
                total = int(re.sub(r"\s", "", m[1]))
            continue
        dirs = groups[0][1]
        if any(d in ("Волинський", "Поліський") for d in dirs):
            continue  # « ознак формування наступальних угруповань не виявлено » : pas un bilan de combats
        n = paragraph_count(par)
        if n is None:
            continue
        keys = dirs if n == 0 else [" + ".join(dirs)]
        for k in keys:
            by_dir[k] = by_dir.get(k, 0) + n
    if total is None and not by_dir:
        return None
    return {"date": report_date.isoformat(), "report": f"{hour:02d}:{h[2]}", "partial": not morning,
            "total": total, "by_direction": by_dir, "url": post["url"], "post_id": post["id"]}


DAY_KEYS = ("date", "total", "by_direction", "partial", "url", "post_id")


def pick_days(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Un bilan par jour : celui de 08:00 du lendemain (le plus récent s'il y en a deux), sinon celui de 22:00."""
    best: dict[str, dict[str, Any]] = {}
    for r in reports:
        cur = best.get(r["date"])
        if cur is None or (not r["partial"], r["post_id"]) > (not cur["partial"], cur["post_id"]):
            best[r["date"]] = r
    return [{k: r[k] for k in DAY_KEYS} for _, r in sorted(best.items())]


# --- brigades ukrainiennes ---
# type -> (sigle ukrainien, libellé français) ; premier motif qui correspond aux adjectifs qui précèdent « бригада »
BRIGADE_TYPES: list[tuple[str, str, str]] = [
    (r"важк\w*\s+механізован", "ОВМБр", "brigade mécanisée lourde"),
    (r"десантно-штурмов", "ОДШБр", "brigade d'assaut aéroportée"),
    (r"гірсько-штурмов", "ОГШБр", "brigade d'assaut de montagne"),
    (r"аеромобільн", "ОАеМБр", "brigade aéromobile"),
    (r"повітрянодесантн", "ОПДБр", "brigade aéroportée"),
    (r"морської\s+піхоти", "ОБрМП", "brigade d'infanterie de marine"),
    (r"мотопіхотн", "ОМПБр", "brigade d'infanterie motorisée"),
    (r"механізован", "ОМБр", "brigade mécanisée"),
    (r"штурмов", "ОШБр", "brigade d'assaut"),
    (r"танков", "ОТБр", "brigade blindée"),
    (r"єгерськ", "ОЄБр", "brigade de chasseurs"),
    (r"територіальної\s+оборони", "ОБрТрО", "brigade de défense territoriale"),
    (r"безпілотних\s+систем", "ОБрБС", "brigade de systèmes de drones"),
    (r"оперативного\s+призначення", "БрОП", "brigade d'intervention (Garde nationale)"),
    (r"артилерійськ", "ОАБр", "brigade d'artillerie"),
    (r"прикордонн", "ПрикЗ", "brigade de gardes-frontières"),
]
ABBR = {a: fr for _, a, fr in BRIGADE_TYPES}
ABBR.update({"ОМБР": "brigade mécanisée", "ОШБР": "brigade d'assaut", "ОДШБР": "brigade d'assaut aéroportée"})
# unités hors ligne de front (défense aérienne, aviation, radar) : jamais rattachées à une direction
_NOT_FRONT = re.compile(r"зенітн|авіаці|радіотехнічн|ракетн|крил", re.I)
_ORD = r"(?:-?\s?(?:ша|га|тя|ма|та|ту|му|тю|гу|шу|ї|й|ої|ій|у|а|те|ме|го|ого))?"
_NAME_WORDS = r"(?:[«\"][^»\"]{1,40}[»\"]\s+|[А-ЯІЇЄҐ][\w’ʼ'-]+\s+|(?:окрем|важк|механізован|десантно-штурмов|" \
    r"гірсько-штурмов|аеромобільн|повітрянодесантн|мотопіхотн|штурмов|танков|єгерськ|артилерійськ|прикордонн)\w*\s+){0,4}"
BRIGADE_RX = re.compile(
    rf"(?<![\w-])(\d{{1,3}}){_ORD}\s+({_NAME_WORDS})бригад(?:а|и|у|ою|і)?(?![\w-])((?:\s+(?:морської\s+піхоти|територіальної\s+оборони|"
    rf"безпілотних\s+систем|оперативного\s+призначення|тактичної\s+авіації))?)", re.I)
ABBR_RX = re.compile(r"(?<![\w-])(\d{1,3})(?:-?\s?\w{1,3})?\s+(ОВМБр|ОДШБр|ОГШБр|ОАеМБр|ОБрМП|ОМПБр|ОМБр|ОШБр|ОТБр|"
                     r"ОЄБр|ОБрТрО|ОБрБС|ОАБр|ОПДБр)(?![\w])", re.I)
EN_RX = re.compile(r"\b(\d{1,3})(?:st|nd|rd|th)\s+((?:Separate\s+|Heavy\s+|Mechani[sz]ed\s+|Assault\s+|"
                   r"Air\s+Assault\s+|Airmobile\s+|Mountain\s+Assault\s+|Marine\s+|Motori[sz]ed\s+Infantry\s+|Tank\s+|Jaeger\s+|"
                   r"Territorial\s+Defen[cs]e\s+|Artillery\s+)*)Brigade\b", re.I)
EN_TYPES = [(r"heavy\s+mechani", "ОВМБр"), (r"air\s+assault", "ОДШБр"), (r"mountain", "ОГШБр"),
            (r"airmobile", "ОАеМБр"), (r"marine", "ОБрМП"), (r"motori", "ОМПБр"), (r"mechani", "ОМБр"),
            (r"assault", "ОШБр"), (r"tank", "ОТБр"), (r"jaeger", "ОЄБр"), (r"territorial", "ОБрТрО"),
            (r"artillery", "ОАБр")]
EN_DIRECTION_RX = re.compile(r"\b(Kostiantynivka|Kostyantynivka|Pokrovsk|Kupiansk|Kupyansk|Lyman|Huliaipole|Hulyaipole|"
                             r"Orikhiv|Sloviansk|Kramatorsk|Siversk|Toretsk|Novopavlivka|Oleksandrivka|Zaporizhzhia|"
                             r"Kherson|Vovchansk|Dobropillia)\s+(?:direction|sector|axis|front)\b", re.I)
EN_DIR = {"kostiantynivka": "Костянтинівський", "kostyantynivka": "Костянтинівський", "pokrovsk": "Покровський",
          "kupiansk": "Куп’янський", "kupyansk": "Куп’янський", "lyman": "Лиманський", "huliaipole": "Гуляйпільський",
          "hulyaipole": "Гуляйпільський", "orikhiv": "Оріхівський", "sloviansk": "Слов’янський",
          "kramatorsk": "Краматорський", "siversk": "Сіверський", "toretsk": "Торецький",
          "novopavlivka": "Новопавлівський", "oleksandrivka": "Олександрівський", "zaporizhzhia": "Запорізький",
          "kherson": "Херсонський", "vovchansk": "Вовчанський", "dobropillia": "Добропільський"}


def unit_key(num: str, abbr: str) -> str:
    return f"{int(num)} {abbr}"


def unit_label(key: str) -> str:
    num, abbr = key.split(" ", 1)
    return f"{num}e {ABBR.get(abbr, 'brigade')}"


def find_brigades(text: str) -> list[tuple[int, str]]:
    """[(position, clé « 93 ОМБр »)] des brigades de manœuvre nommées dans le texte (pas la DCA ni l'aviation)."""
    out: list[tuple[int, str]] = []
    for m in BRIGADE_RX.finditer(text):
        words = f"{m[2]} {m[3]}"
        if _NOT_FRONT.search(words):
            continue
        abbr = next((a for rx, a, _ in BRIGADE_TYPES if re.search(rx, words, re.I)), "Бр")
        out.append((m.start(), unit_key(m[1], abbr)))
    for m in ABBR_RX.finditer(text):
        abbr = next((a for a in ABBR if a.lower() == m[2].lower()), m[2])
        out.append((m.start(), unit_key(m[1], {"ОМБР": "ОМБр", "ОШБР": "ОШБр", "ОДШБР": "ОДШБр"}.get(abbr, abbr))))
    for m in EN_RX.finditer(text):
        abbr = next((a for rx, a in EN_TYPES if re.search(rx, m[2], re.I)), "Бр")
        out.append((m.start(), unit_key(m[1], abbr)))
    return sorted(set(out))


_SENTENCE = re.compile(r"(?<=[.!?…])\s+")


def _sentence_direction(sentence: str, pos: int) -> str | None:
    """Direction nommée dans la phrase : la dernière avant `pos`, sinon la première après."""
    groups = [(p, ds[0]) for p, ds in find_direction_groups(sentence) if len(ds) == 1]
    groups += [(m.start(), EN_DIR[m[1].lower()]) for m in EN_DIRECTION_RX.finditer(sentence)]
    groups.sort()
    before = [d for p, d in groups if p <= pos]
    after = [d for p, d in groups if p > pos]
    return before[-1] if before else (after[0] if after else None)


def brigade_mentions(text: str) -> list[tuple[str, str]]:
    """[(brigade, direction)]. Une brigade prend la direction nommée dans sa phrase ; sinon celle de la phrase
    précédente du même paragraphe ; sinon, si le paragraphe n'en nomme qu'une, celle-ci ; sinon la direction qui
    porte le nom d'une ville citée dans le paragraphe (« у самій Костянтинівці »). Aucune localité n'est retournée."""
    out: list[tuple[str, str]] = []
    for par in re.split(r"\n\s*", text):
        if not find_brigades(par):
            continue
        sentences = _SENTENCE.split(par)
        own = [_sentence_direction(s, len(s)) for s in sentences]
        named = {d for d in own if d}
        single = named.pop() if len(named) == 1 else None
        fallback = single or (town_direction(par) if not named else None)
        last: str | None = None
        for sent, d_own in zip(sentences, own, strict=True):
            for pos, unit in find_brigades(sent):
                d = _sentence_direction(sent, pos) or last or fallback
                if d and (unit, d) not in out:
                    out.append((unit, d))
            last = d_own or last
    return out


def merge_mentions(prev: list[dict[str, Any]], new: list[dict[str, Any]], cutoff: str) -> list[dict[str, Any]]:
    """Mentions dédoublonnées (brigade, direction, url), sans aucune mention postérieure à `cutoff`."""
    by = {(m["unit"], m["direction"], m["url"]): m for m in prev + new if m["date"] <= cutoff}
    return sorted(by.values(), key=lambda m: (m["date"], m["unit"], m["url"]))


def aggregate(mentions: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for m in mentions:
        u = out.setdefault(m["direction"], {}).setdefault(m["unit"], {
            "unit": m["unit"], "label": unit_label(m["unit"]), "first_seen": m["date"], "last_seen": m["date"],
            "n_mentions": 0, "sources": []})
        u["n_mentions"] += 1
        u["first_seen"], u["last_seen"] = min(u["first_seen"], m["date"]), max(u["last_seen"], m["date"])
        if len(u["sources"]) < 5 and m["url"] not in [s["url"] for s in u["sources"]]:
            u["sources"].append({"name": m["source"], "url": m["url"], "date": m["date"]})
    return {d: sorted(us.values(), key=lambda u: (-u["n_mentions"], u["last_seen"]), reverse=False)
            for d, us in sorted(out.items())}


def _local_date(iso: str) -> str:
    return (datetime.fromisoformat(iso) + KYIV_OFFSET).date().isoformat()


class UaGeneralStaffCollector:
    """Parcourt le canal de l'état-major (état persistant) ; écrit les combats par direction et les brigades."""

    name = "ua_general_staff"
    data_date: str | None = None

    def __init__(self, max_pages: int = 80, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["general_staff_ua"]
        eng_path = ctx.data_dir / "front" / "gs_engagements.json"
        sec_path = ctx.data_dir / "forces" / "ua_sectors.json"
        prev_e = json.loads(eng_path.read_text(encoding="utf-8")) if eng_path.exists() else {}
        prev_s = json.loads(sec_path.read_text(encoding="utf-8")) if sec_path.exists() else {}
        st = prev_e.get("state") or empty_state()
        cutoff = (ctx.today - timedelta(days=DELAY_DAYS)).isoformat()
        seen: list[dict[str, Any]] = []

        def parse(post: dict[str, Any]) -> dict[str, Any]:
            return {"id": post["id"], "date": _local_date(post["datetime"]), "report": parse_gs_report(post),
                    "brigades": brigade_mentions(post["text"]), "url": post["url"]}

        error = None
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse, seen, max_pages=self.max_pages,
                          delay=self.delay, backfill_until=BACKFILL_UNTIL)
        except Exception as exc:  # canal en panne : on écrit ce qui a été lu
            error = f"{type(exc).__name__}: {exc}"[:200]
        # retenue de 7 jours : la prochaine collecte relira les messages récents au lieu de les garder ici
        recent = [p["id"] for p in seen if p["date"] > cutoff]
        if recent:
            st["newest"] = min(st["newest"], min(recent) - 1)
        days = pick_days(prev_e.get("days", []) + [p["report"] for p in seen if p["report"]])
        self.data_date = days[-1]["date"] if days else None
        write_json_atomic(eng_path, {
            "source": source_ref(src), "declared_by": "UA", "updated": ctx.today.isoformat(), "error": error,
            "state": st, "directions": {d: info(d) for d in sorted({k for r in days for k in r["by_direction"]})},
            "days": days})
        gs_name = "État-major ukrainien (Telegram)"
        new = [{"unit": u, "direction": d, "date": p["date"], "url": p["url"], "source": gs_name}
               for p in seen for u, d in p["brigades"]]
        new += osint_mentions(ctx.data_dir / "osint" / "feed.json")
        mentions = merge_mentions(prev_s.get("mentions", []), new, cutoff)
        write_json_atomic(sec_path, {
            "updated": ctx.today.isoformat(), "declared_by": "UA", "delay_days": DELAY_DAYS, "cutoff": cutoff,
            "note": ("Brigades ukrainiennes nommées avec une direction par des sources ukrainiennes publiques ; "
                     "aucune position, aucune localité ; mentions de moins de 7 jours retenues."),
            "directions_info": {d: info(d) for d in sorted({m["direction"] for m in mentions})},
            "directions": aggregate(mentions), "mentions": mentions})
        return [eng_path, sec_path]


def osint_mentions(feed_path: Path) -> list[dict[str, Any]]:
    """Mentions tirées des items ukrainiens du fil OSINT (fenêtre de 30 jours du fil, cumulée dans ua_sectors)."""
    if not feed_path.exists():
        return []
    items = json.loads(feed_path.read_text(encoding="utf-8")).get("items", [])
    out = []
    for it in items:
        if it.get("declared_by") != "UA":
            continue
        for u, d in brigade_mentions(f"{it['title']}\n{it['text']}"):
            out.append({"unit": u, "direction": d, "date": it["date"][:10], "url": it["url"],
                        "source": it["source"]["name"]})
    return out


__all__ = ["DIRECTIONS", "UaGeneralStaffCollector", "brigade_mentions", "canonical", "parse_gs_report"]
