"""Revendications russes de prise de localités, confrontées à la carte DeepStateMap.

Source : canal Telegram @mod_russia (prévisualisation t.me/s, même source que strikes_ru_mod et ru_mod_claims).
Le ministère russe annonce chaque prise : « Подразделения группировки войск «Центр» … освободили населенный пункт
Петровское Донецкой Народной Республики », « взяли под контроль населенный пункт Великая Рыбица в Сумской области »,
« Также освобождена Ильичовка … ». Les récits rétrospectifs (« рассказали об освобождении », « как проходило… »)
et les opérations « en cours » (« Завершается освобождение ») ne sont pas des revendications et sont ignorés.

Pour chaque localité revendiquée : date (heure de Moscou), nom russe, oblast indiqué, message(s) source.
Les annonces répétées (bilan du jour, « Главное за день », bilan hebdomadaire) sont fusionnées : même localité à moins
de MERGE_DAYS jours = une seule revendication, datée de la première annonce.

Rapprochement avec le répertoire des localités (OpenStreetMap, data/geo/settlements.json, noms ukrainiens) :
squelette consonantique commun RU/UA (« Петровское » et « Петрівське » -> p-t-r-v-s-k), table des anciens noms
soviétiques encore employés par Moscou (Красноармейск = Покровськ…), filtre sur l'oblast indiqué, puis choix de
l'homonyme le plus proche de la ligne de front à la date de la revendication (au plus MAX_FRONT_KM). Plusieurs
homonymes à distance comparable, ou aucun : « non localisée », jamais de choix silencieux.

Statut selon la carte DeepStateMap (data/front/daily, hebdomadaire avant octobre 2026, quotidienne ensuite) :
- occupee_avant : déjà occupée sur la carte à la date de la revendication (délai ≤ 0 : la carte précède l'annonce) ;
- confirmee : occupée sur la carte dans les WINDOW_DAYS jours qui suivent (délai > 0) ;
- confirmee_tardive : occupée plus tard ;
- contestee / non_confirmee : jamais occupée depuis, zone contestée ou contrôle ukrainien sur la dernière carte ;
- en_attente : revendication de moins de WINDOW_DAYS jours, pas encore occupée sur la carte ;
- non_localisee : nom non retrouvé ou ambigu ; hors_ukraine : localité en Russie (oblasts de Koursk, Belgorod…).
Le délai est mesuré à l'instantané : précision d'une semaine avant octobre 2026 (champ lag_precision_days).

Règle de sécurité : seules les localités que la Russie dit avoir prises sont enregistrées, avec le groupement russe
cité ; aucune unité ni position ukrainienne, aucun texte de message.
"""
from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np
import shapely
from shapely.geometry import shape

from pipeline.collectors.localities import BBOX as LOC_BBOX
from pipeline.collectors.ru_mod_claims import GROUPS
from pipeline.core import Context, source_ref, write_json_atomic
from pipeline.geo.mvt import tile_points, tiles_for_bbox
from pipeline.geo.normalize import clean
from pipeline.telegram import crawl_channel, empty_state

log = logging.getLogger(__name__)

MOSCOW_OFFSET = timedelta(hours=3)
BACKFILL_UNTIL = date(2025, 1, 1)
HISTORY_FROM = "2024-06-01"  # instantanés lus pour dater une occupation antérieure à la revendication
MERGE_DAYS = 45
WINDOW_DAYS = 30
MAX_FRONT_KM = 30.0
STALE_DAYS = 90  # homonyme déjà occupé depuis plus longtemps : ne peut être la localité annoncée
AMBIGUOUS_KM = 8.0  # deux homonymes dont les distances au front diffèrent de moins : ambiguïté
MAX_POSTS = 6  # messages conservés par revendication (le nombre total est gardé à part)
STATUSES = ("occupee_avant", "confirmee", "confirmee_tardive", "contestee", "non_confirmee", "en_attente",
            "non_localisee", "hors_ukraine")
MAP_STATUS = ("ukrainienne", "contestée", "occupée")

# --- extraction -----------------------------------------------------------------------------------------------------

OBLASTS = {  # adjectif russe (génitif/prépositionnel) -> code ISO ; RU = territoire russe
    "донецк": "UA-14", "луганск": "UA-09", "харьковск": "UA-63", "запорожск": "UA-23", "днепропетровск": "UA-12",
    "сумск": "UA-59", "херсонск": "UA-65", "николаевск": "UA-48", "черниговск": "UA-74", "полтавск": "UA-53",
    "курск": "RU", "белгородск": "RU", "брянск": "RU", "ростовск": "RU",
}
OBLAST_FR = {"UA-14": "Donetsk", "UA-09": "Louhansk", "UA-63": "Kharkiv", "UA-23": "Zaporijjia",
             "UA-12": "Dnipropetrovsk", "UA-59": "Soumy", "UA-65": "Kherson", "UA-48": "Mykolaïv",
             "UA-74": "Tchernihiv", "UA-53": "Poltava", "RU": "Russie"}
_TRIGGER = re.compile(
    r"(?<![а-я])(?:освободили|освобожден[аоы]?(?![а-я])|освобождены|взяли\s+под\s+(?:свой\s+|полный\s+)?контроль"
    r"|(?:завершили|завершено|завершение|завершения)\s+освобождени[еяю]|овладели)", re.I)
_NARRATIVE = re.compile(r"рассказа|подробност|как\s+проходил|вспомина|истори[яию]|кадры|видео|освобождал|воспомин"
                        r"|Завершается|продолжа\w+\s+освобожд|в\s+период\s+с|с\s+начала\s+года|годовщин|лет\s+назад"
                        r"|Великой\s+Отечественной|\b19[0-9]{2}\b|советск|гряд|в\s+годы|фашист|нацист|немецк|гитлер|блокад|концлагер"
                        r"|Красн\w+\s+Арми", re.I)
_NOUN = re.compile(r"(?:(?:еще\s+)?(?:один|одна|одно)\s+)?(?:населенн\w+\s+пункт\w*|город\w*|поселк\w*"
                   r"|посел\w+\s+городского\s+типа|сел[оа]|деревн\w+|микрорайон\w*)\s*[—–-]?\s+", re.I)
_WORD = r"[А-ЯЁ][а-яё'’-]*[а-яё]"
_NAME = re.compile(rf"{_WORD}(?:[\s-]+(?:{_WORD}|\d+-?[а-я]*))*")
_OBL_ADJ = re.compile(r"^([А-ЯЁ][а-яё]+?)(?:ской|цкой|ском|цком)$")
_AFTER = re.compile(r"\s*(?:,\s*)?(?:в\s+|на\s+территории\s+)?(?:"
                    r"\(?\s*(?P<abbr>ДНР|ЛНР)\s*\)?"
                    r"|(?P<adj>[А-ЯЁ][а-яё]+(?:ской|цкой|ском|цком))\s+(?i:област\w*|народн\w+\s+республик\w*)"
                    r"|[А-ЯЁ][а-яё]+ском\s+район\w*\s+(?P<adj2>[А-ЯЁ][а-яё]+(?:ской|цкой))\s+област\w*)")
_SEP = re.compile(r"\s*(?:,|\s+и\s+|\s+а\s+также\s+)\s*")
_GROUP = re.compile(r"«(Север|Запад|Центр|Восток|Днепр|Юг|Южн)\w*»")
STOP = {"Вооруженных", "Российской", "России", "Украины", "СВО", "Победы", "Минобороны", "Сил", "Также", "Подробнее",
        "Главное", "Народной", "Республики", "Республике", "Федерации", "Героя", "Герой", "Москва", "Москву",
        "Киев", "Россия", "Россию", "Европа", "Европу", "Донбасс", "Новороссия", "Новороссию", "Курскую", "Курская"}
_REGION = re.compile(r"(?i)народн|республик|^\w+(?:ская|цкая)$")  # « Донецкая Народная Республика », « Тульская »
_ACTOR = re.compile(r"подразделени|войск|группировк|ВС\s+РФ|штурмов|бойц|ДНР|ЛНР", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+|\n+|\s\|\s")


def _oblast(abbr: str | None, adj: str | None) -> str | None:
    if abbr:
        return "UA-14" if abbr == "ДНР" else "UA-09"
    if adj:
        low = adj.lower()
        for stem, iso in OBLASTS.items():
            if low.startswith(stem):
                return iso
    return None


def nominative(word: str, last: bool = True) -> str:
    """Accusatif (« освободили Зеленую Диброву ») ou instrumental (« Константиновкой ») féminin -> nominatif."""
    for acc, nom in (("ую", "ая"), ("юю", "яя"), ("у", "а"), ("ю", "я")) + ((("кой", "ка"),) if last else ()):
        if word.endswith(acc) and len(word) > 3:
            return word[: -len(acc)] + nom
    return word


def parse_names(rest: str) -> list[tuple[str, str | None, bool]]:
    """« Шевченко, Песчаное и Славянка Донецкой Народной Республики » -> [(nom, oblast, ville)…] (oblast propagé ;
    ville : précédé de « город »)."""
    items: list[list[Any]] = []
    pos = 0
    while True:
        town = False
        if noun := _NOUN.match(rest, pos):
            pos = noun.end()
            town = noun[0].lower().startswith("город")
        m = _NAME.match(rest, pos)
        if not m:
            break
        words = re.split(r"(\s+)", m[0])
        name_words, obl = [], None
        for i in range(0, len(words), 2):
            w = words[i]
            if _OBL_ADJ.match(w):  # « … Донецкой Народной Республики » : fin du nom (ou pas de nom du tout)
                a = _AFTER.match(rest, m.start() + len("".join(words[:i])))
                if a:
                    obl = _oblast(a["abbr"], a["adj"] or a["adj2"])
                    pos = a.end()
                    break
            name_words.append(w)
        else:
            pos = m.end()
        name_words = [nominative(w, last=k == len(name_words) - 1) for k, w in enumerate(name_words)]
        name = " ".join(name_words).strip(" -")
        if not name or name.split()[0] in STOP or len(name) < 3 or _REGION.search(name):
            break
        if obl is None and (a := _AFTER.match(rest, pos)):
            obl = _oblast(a["abbr"], a["adj"] or a["adj2"])
            pos = a.end()
        items.append([name, obl, town])
        s = _SEP.match(rest, pos)
        if not s:
            break
        pos = s.end()
    for i in range(len(items) - 2, -1, -1):  # « A, B и C Донецкой … » : l'oblast vaut pour toute la liste
        if items[i][1] is None:
            items[i][1] = items[i + 1][1]
    return [(n, o, t) for n, o, t in items]


def parse_post(post: dict[str, Any]) -> dict[str, Any] | None:
    """Message -> {post_id, date, mentions: [{name, oblast, group}]} ou None."""
    text = post["text"].replace("ё", "е").replace("Ё", "Е")
    if not _TRIGGER.search(text):
        return None
    day = (datetime.fromisoformat(post["datetime"]) + MOSCOW_OFFSET).date()
    out: list[dict[str, Any]] = []
    for sent in _SENT.split(text):
        if _NARRATIVE.search(sent):
            continue
        g = _GROUP.search(sent)
        group = ("Юг" if g[1].startswith("Юж") else g[1]) if g else None
        for t in _TRIGGER.finditer(sent):
            rest = sent[t.end():]
            rest = re.sub(r"^\s+", "", rest)
            for name, obl, town in parse_names(rest):
                if obl is None and group is None and not _ACTOR.search(sent):
                    continue  # ni oblast, ni groupement, ni troupes russes nommées : pas une annonce de prise
                if not any(x["name"] == name for x in out):
                    out.append({"name": name, "oblast": obl, "group": group, "town": town})
    if not out:
        return None
    return {"post_id": post["id"], "date": day.isoformat(), "mentions": out}


# --- rapprochement des noms ------------------------------------------------------------------------------------------

_CONS = {"б": "b", "в": "v", "г": "g", "ґ": "g", "д": "d", "ж": "zh", "з": "z", "к": "k", "л": "l", "м": "m", "н": "n",
         "п": "p", "р": "r", "с": "s", "т": "t", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "shch"}
# voyelles réduites à des classes : е/и/ы/і/ї/є se correspondent d'une langue à l'autre (Марьевка ~ Мар'ївка)
_VOW = {"а": "a", "я": "a", "е": "i", "є": "i", "э": "i", "и": "i", "ы": "i", "і": "i", "ї": "i", "о": "o", "у": "u",
        "ю": "u", "й": "", "ь": "", "ъ": ""}
MIN_RATIO = 0.75  # ressemblance minimale des graphies, voyelles comprises : écarte Муравка pour Марьевка
APPROX_RATIO = 0.85  # squelette à une consonne près : Петровка ne doit pas devenir Петровское
# anciens noms (soviétiques ou russes) employés par Moscou -> nom ukrainien du répertoire
ALIASES = {
    "Красноармейск": "Покровськ", "Димитров": "Мирноград", "Артемовск": "Бахмут", "Дзержинск": "Торецьк",
    "Красный Лиман": "Лиман", "Угледар": "Вугледар", "Новгородское": "Нью-Йорк", "Кировск": "Залізне",
    "Константиновка": "Костянтинівка",
}


def _prep(name: str) -> str:
    s = name.lower().replace("ё", "е")
    s = re.sub(r"['’ʼ`\s-]", "", s)
    return s.replace("сч", "щ").replace("никол", "микол")  # Песчаное ~ Піщане, Николаевка ~ Миколаївка


def skeleton(name: str) -> str:
    """Squelette consonantique commun aux graphies russe et ukrainienne (consonnes doublées réduites)."""
    out = "".join(_CONS.get(c, "") for c in _prep(name))
    return re.sub(r"(.)\1+", r"\1", out)


def latin(name: str) -> str:
    return "".join(_CONS.get(c, _VOW.get(c, "")) for c in _prep(name))


def _lev1(a: str, b: str) -> bool:
    """Distance d'édition ≤ 1."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:] or (len(a) == len(b) and a[i + 1:] == b[i + 1:])


def ru_key(name: str) -> str:
    return re.sub(r"[\s-]+", " ", name.lower().replace("ё", "е")).strip()


class Gazetteer:
    """Répertoire OSM : noms ukrainiens (`name`) et, pour la bande du front, noms russes OSM (`name_ru`)."""

    def __init__(self, items: list[dict[str, Any]], oblasts_fc: dict[str, Any]):
        self.items = items
        self.xs = np.array([s["lon"] for s in items])
        self.ys = np.array([s["lat"] for s in items])
        self.oblast = np.full(len(items), None, dtype=object)
        geoms = []
        for f in oblasts_fc["features"]:
            g = shape(f["geometry"])
            geoms.append((f["properties"]["iso"], g))
            shapely.prepare(g)
            self.oblast[shapely.contains_xy(g, self.xs, self.ys)] = f["properties"]["iso"]
        # contours simplifiés des oblasts : un point à moins de ~3 km d'un oblast lui est rattaché, au-delà : Russie
        for i in np.flatnonzero(self.oblast == None):  # noqa: E711
            pt = shapely.Point(self.xs[i], self.ys[i])
            d, iso = min((g.distance(pt), iso) for iso, g in geoms) if geoms else (1.0, None)
            self.oblast[i] = iso if d < 0.03 else "RU"
        self.by_skel: dict[str, list[int]] = defaultdict(list)
        self.by_ru: dict[str, list[int]] = defaultdict(list)
        self.by_uk: dict[str, list[int]] = defaultdict(list)
        for i, s in enumerate(items):
            self.by_skel[skeleton(s["name"])].append(i)
            self.by_uk[ru_key(s["name"])].append(i)
            if s.get("name_ru"):
                self.by_ru[ru_key(s["name_ru"])].append(i)
                if skeleton(s["name_ru"]) != skeleton(s["name"]):
                    self.by_skel[skeleton(s["name_ru"])].append(i)

    def _like(self, ref: str, i: int, threshold: float = MIN_RATIO) -> bool:
        lat = latin(ref)
        s = self.items[i]
        names = (s["name"], s.get("name_ru") or "")
        return max(SequenceMatcher(None, lat, latin(n)).ratio() for n in names) >= threshold

    def candidates(self, name: str, oblast: str | None) -> tuple[list[int], str]:
        """Localités du répertoire pouvant porter ce nom (oblast indiqué respecté) et méthode de rapprochement :
        ru (nom russe OSM identique), alias (ancien nom), exact (même squelette), approx (une consonne d'écart)."""

        def keep(ids: list[int]) -> list[int]:
            return [i for i in ids if not oblast or self.oblast[i] == oblast]

        if found := keep(self.by_ru.get(ru_key(name), [])):
            return found, "ru"
        if target := ALIASES.get(name):  # ancien nom : nom ukrainien actuel, à l'identique
            return keep(self.by_uk.get(ru_key(target), [])), "alias"
        sk, method = skeleton(name), "exact"
        found = list(dict.fromkeys(self.by_skel.get(sk, [])))
        if not found and len(sk) >= 5:
            method = "approx"
            found = list(dict.fromkeys(i for k, ids in self.by_skel.items() if _lev1(k, sk) for i in ids))
        threshold = APPROX_RATIO if method == "approx" else MIN_RATIO
        return keep([i for i in found if self._like(name, i, threshold)]), method


# --- répertoire de la bande du front (noms russes OSM) ---------------------------------------------------------------

PLACES_ZOOM = 11  # z10 omet des villages ; z12 et z13 n'en ajoutent pas sur l'échantillon testé
PLACES_REFRESH_DAYS = 90
BAND_DEG = 0.3  # ≈ 30 km de part et d'autre des lignes de contact depuis BACKFILL_UNTIL
PLACE_CLASSES = ("city", "town", "village", "hamlet")


def tile_bounds(x: int, y: int, z: int) -> tuple[float, float, float, float]:
    """(ouest, sud, est, nord) d'une tuile."""
    n = 2 ** z

    def lat(t: int) -> float:
        return float(np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * t / n)))))

    return x / n * 360 - 180, lat(y + 1), (x + 1) / n * 360 - 180, lat(y)


def band_tiles(daily: Path, days: list[str], bbox: tuple[float, float, float, float]) -> list[tuple[int, int]]:
    """Tuiles PLACES_ZOOM couvrant la bande du front : contours des zones occupée et contestée tous les ~90 jours."""
    picks: list[str] = []
    for d in (x for x in days if x >= BACKFILL_UNTIL.isoformat()):
        if not picks or (date.fromisoformat(d) - date.fromisoformat(picks[-1])).days >= 90:
            picks.append(d)
    if days and (not picks or picks[-1] != days[-1]):
        picks.append(days[-1])
    lines = []
    for d in picks:
        both = [g for g in _snapshot_layers(daily / f"{d}.geojson") if g is not None]
        if both:
            lines.append(shapely.union_all(both).boundary.simplify(0.01))
    if not lines:
        return []
    band = shapely.union_all(lines).buffer(BAND_DEG)
    shapely.prepare(band)
    return [(x, y) for x, y in tiles_for_bbox(*bbox, PLACES_ZOOM)
            if band.intersects(shapely.box(*tile_bounds(x, y, PLACES_ZOOM)))]


def parse_places(fetch: Any, template: str, tiles: list[tuple[int, int]],
                 bbox: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    south, west, north, east = bbox
    seen: dict[int, dict[str, Any]] = {}
    for x, y in tiles:
        url = template.replace("{z}", str(PLACES_ZOOM)).replace("{x}", str(x)).replace("{y}", str(y))
        for p in tile_points(fetch(url), "place", PLACES_ZOOM, x, y):
            name = p.get("name:uk") or p.get("name")
            if p.get("class") not in PLACE_CLASSES or not name or not isinstance(p.get("id"), int):
                continue
            if not (south <= p["lat"] <= north and west <= p["lon"] <= east):
                continue
            osm_id = p["id"] // 10
            seen.setdefault(osm_id, {"id": osm_id, "name": name, "name_ru": p.get("name:ru") or "",
                                     "name_en": p.get("name:en") or p.get("name:latin") or "", "place": p["class"],
                                     "lat": round(p["lat"], 5), "lon": round(p["lon"], 5)})
    return sorted(seen.values(), key=lambda s: s["id"])


def front_places(ctx: Context, daily: Path, days: list[str]) -> list[dict[str, Any]]:
    """Localités de la bande du front avec leur nom russe OSM (data/geo/places_front.json, rafraîchi tous les
    PLACES_REFRESH_DAYS jours). Source injoignable : ancien fichier, ou rien (le répertoire général suffit alors)."""
    path = ctx.data_dir / "geo" / "places_front.json"
    cached = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if cached and date.fromisoformat(cached["fetched"]) > ctx.today - timedelta(days=PLACES_REFRESH_DAYS):
        return cached["items"]
    src = ctx.sources.get("openfreemap_places")
    if not src:
        return cached["items"] if cached else []
    try:
        template = json.loads(ctx.fetch(src["urls"]["tilejson"]))["tiles"][0]
        tiles = band_tiles(daily, days, LOC_BBOX)
        items = parse_places(ctx.fetch, template, tiles, LOC_BBOX)
        if not items:
            raise ValueError("aucune localité dans les tuiles")
    except Exception as exc:  # répertoire général seul (ou ancien fichier)
        log.warning("répertoire de la bande du front indisponible : %s", exc)
        return cached["items"] if cached else []
    write_json_atomic(path, {"fetched": ctx.today.isoformat(), "source": source_ref(src),
                             "license": "© contributeurs OpenStreetMap, ODbL 1.0", "zoom": PLACES_ZOOM,
                             "tiles": len(tiles), "items": items})
    return items


# --- carte -----------------------------------------------------------------------------------------------------------

KX, KY = 111.32 * np.cos(np.radians(48.5)), 110.57


def _snapshot_layers(path: Path) -> tuple[Any, Any]:
    fc = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for layer in ("occupied", "contested"):
        geoms = [clean(shape(f["geometry"])) for f in fc["features"] if f["properties"]["layer"] == layer]
        out.append(shapely.union_all(geoms) if geoms else None)
    return out[0], out[1]


def map_history(daily: Path, xs: np.ndarray, ys: np.ndarray, dist_at: dict[str, list[int]]
                ) -> tuple[list[str], np.ndarray, dict[tuple[str, int], float]]:
    """Statut (0/1/2) de chaque point à chaque instantané depuis HISTORY_FROM ; distance (km) à la limite de la zone
    occupée ou contestée pour les points demandés à l'instantané `dist_at[jour]`."""
    days = sorted(p.stem for p in daily.glob("*.geojson") if p.stem >= HISTORY_FROM)
    st = np.zeros((len(days), len(xs)), dtype=np.int8)
    dist: dict[tuple[str, int], float] = {}
    for k, d in enumerate(days):
        occ, cont = _snapshot_layers(daily / f"{d}.geojson")
        for code, g in ((1, cont), (2, occ)):
            if g is not None and len(xs):
                shapely.prepare(g)
                st[k, shapely.contains_xy(g, xs, ys)] = code
        if d in dist_at:
            both = [g for g in (occ, cont) if g is not None]
            if both:
                edge = shapely.transform(shapely.union_all(both).boundary, lambda c: c * [KX, KY])
                idx = dist_at[d]
                pts = shapely.points(xs[idx] * KX, ys[idx] * KY)
                for i, v in zip(idx, shapely.distance(pts, edge), strict=True):
                    dist[(d, int(i))] = round(float(v), 1)
    return days, st, dist


def snapshot_at(days: list[str], d: str) -> int | None:
    """Indice du dernier instantané ≤ d."""
    k = int(np.searchsorted(days, d, side="right")) - 1
    return k if k >= 0 else None


def evaluate(claim_date: str, days: list[str], series: np.ndarray, today: str) -> dict[str, Any]:
    """Statut d'une revendication localisée d'après la série des statuts de la localité."""
    k0 = snapshot_at(days, claim_date)
    cd = date.fromisoformat(claim_date)
    out: dict[str, Any] = {"status_on_claim": MAP_STATUS[series[k0]] if k0 is not None else None,
                           "status_now": MAP_STATUS[series[-1]] if len(days) else None,
                           "lag_days": None, "lag_precision_days": None, "map_date": None}

    def lag(k: int) -> None:
        out["map_date"] = days[k]
        out["lag_days"] = (date.fromisoformat(days[k]) - cd).days
        if k > 0:
            out["lag_precision_days"] = (date.fromisoformat(days[k]) - date.fromisoformat(days[k - 1])).days

    if k0 is not None and series[k0] == 2:
        k = k0
        while k > 0 and series[k - 1] == 2:
            k -= 1
        lag(k)
        if k == 0:
            out["lag_precision_days"] = None  # occupée dès le premier instantané lu : délai minimal
        out["status"] = "occupee_avant"
        return out
    after = [k for k in range((k0 + 1) if k0 is not None else 0, len(days)) if series[k] == 2]
    if after:
        lag(after[0])
        out["status"] = "confirmee" if out["lag_days"] <= WINDOW_DAYS else "confirmee_tardive"
    elif (date.fromisoformat(today) - cd).days < WINDOW_DAYS:
        out["status"] = "en_attente"
    else:
        out["status"] = "contestee" if series[-1] == 1 else "non_confirmee"
    return out


# --- fusion et agrégats ---------------------------------------------------------------------------------------------

def merge_mentions(mentions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annonces -> revendications : même nom (squelette) et oblast compatible à moins de MERGE_DAYS jours."""
    claims: list[dict[str, Any]] = []
    open_by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for m in sorted(mentions, key=lambda m: (m["date"], m["post_id"])):
        key = skeleton(ALIASES.get(m["name"], m["name"]))
        if (key, m["post_id"]) in seen:
            continue
        seen.add((key, m["post_id"]))
        target = None
        for c in open_by_key[key]:
            compatible = not (c["oblast"] and m["oblast"] and c["oblast"] != m["oblast"])
            if compatible and (date.fromisoformat(m["date"]) - date.fromisoformat(c["last"])).days <= MERGE_DAYS:
                target = c
        if target is None:
            target = {"date": m["date"], "name_ru": m["name"], "oblast": m["oblast"], "group": m["group"],
                      "town": False, "posts": [], "n_posts": 0, "last": m["date"]}
            open_by_key[key].append(target)
            claims.append(target)
        target["oblast"] = target["oblast"] or m["oblast"]
        target["group"] = target["group"] or m["group"]
        target["town"] = target["town"] or bool(m.get("town"))
        target["last"] = m["date"]
        target["n_posts"] += 1
        if len(target["posts"]) < MAX_POSTS:
            target["posts"].append({"date": m["date"], "post_id": m["post_id"]})
    for c in claims:
        del c["last"]
    return claims


def flatten(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"date": p["date"], "post_id": p["post_id"], "name": c["name_ru"], "oblast": c["oblast"],
             "group": c["group"], "town": c.get("town", False)} for c in claims for p in c["posts"]]


CONFIRMED = ("occupee_avant", "confirmee")
LOCALISED = ("occupee_avant", "confirmee", "confirmee_tardive", "contestee", "non_confirmee")


def stats(claims: list[dict[str, Any]]) -> dict[str, Any]:
    n = defaultdict(int)
    for c in claims:
        n[c["status"]] += 1
    decided = sum(n[s] for s in LOCALISED)
    confirmed = sum(n[s] for s in CONFIRMED)
    lags = [c["lag_days"] for c in claims if c["status"] in CONFIRMED and c["lag_days"] is not None]
    return {"claims": len(claims), "by_status": {s: n[s] for s in STATUSES if n[s]}, "evaluated": decided,
            "confirmed": confirmed, "pct_confirmed": round(100 * confirmed / decided, 1) if decided else None,
            "median_lag_days": median(lags) if lags else None,
            "map_ahead": sum(1 for x in lags if x <= 0), "map_after": sum(1 for x in lags if x > 0)}


def _dist_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return float(np.hypot((lon1 - lon2) * KX, (lat1 - lat2) * KY))


class RuCaptureClaimsCollector:
    name = "ru_capture_claims"
    data_date: str | None = None

    def __init__(self, max_pages: int = 80, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        src = ctx.sources["ru_mod"]
        path = ctx.data_dir / "front" / "ru_capture_claims.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        st = prev.get("state") or empty_state()
        found: list[dict[str, Any]] = []
        error = None
        try:
            crawl_channel(ctx.fetch, src["urls"]["feed"], st, parse_post, found, max_pages=self.max_pages,
                          delay=self.delay, backfill_until=BACKFILL_UNTIL)
        except Exception as exc:  # canal en panne : on garde ce qui a été lu
            error = f"{type(exc).__name__}: {exc}"[:200]
        channel = src["urls"]["feed"].rstrip("/").rsplit("/", 1)[-1]
        mentions = flatten(prev.get("claims", []))
        mentions += [{"date": r["date"], "post_id": r["post_id"], **m} for r in found for m in r["mentions"]]
        mentions = [m for m in mentions if m["date"] >= BACKFILL_UNTIL.isoformat()]
        claims = merge_mentions(mentions)
        self.data_date = max((c["date"] for c in claims), default=None)
        self._evaluate(ctx, claims, channel)
        claims.sort(key=lambda c: (c["date"], c["name_ru"]), reverse=True)
        write_json_atomic(path, self._output(ctx, src, claims, st, error))
        return [path]

    def _evaluate(self, ctx: Context, claims: list[dict[str, Any]], channel: str) -> None:
        gaz_file = json.loads((ctx.data_dir / "geo" / "settlements.json").read_text(encoding="utf-8"))
        oblasts = json.loads((ctx.data_dir / "geo" / "oblasts.geojson").read_text(encoding="utf-8"))
        daily = ctx.data_dir / "front" / "daily"
        all_days = sorted(p.stem for p in daily.glob("*.geojson") if p.stem >= HISTORY_FROM)
        front = front_places(ctx, daily, all_days)
        ids = {s["id"] for s in front}
        gaz = Gazetteer(front + [s for s in gaz_file["items"] if s["id"] not in ids], oblasts)
        dist_at: dict[str, set[int]] = defaultdict(set)
        cands: dict[int, tuple[list[int], str]] = {}
        for n, c in enumerate(claims):
            for p in c["posts"]:
                p["url"] = f"https://t.me/{channel}/{p['post_id']}"
            if c["oblast"] == "RU":
                continue
            cands[n] = gaz.candidates(c["name_ru"], c["oblast"])
            k0 = snapshot_at(all_days, c["date"])
            if k0 is not None:
                dist_at[all_days[k0]].update(cands[n][0])
        idx = sorted({i for ids, _ in cands.values() for i in ids})
        pos = {i: j for j, i in enumerate(idx)}
        days, series, dist_local = map_history(daily, gaz.xs[idx], gaz.ys[idx],
                                               {d: sorted(pos[i] for i in v) for d, v in dist_at.items()})
        sectors = json.loads((ctx.data_dir / "forces" / "sectors.geojson").read_text(encoding="utf-8"))
        sector_geoms = [(f["properties"]["name"], shape(f["geometry"])) for f in sectors["features"]]
        battles_path = ctx.data_dir / "battles" / "battles.json"
        battles = json.loads(battles_path.read_text(encoding="utf-8"))["battles"] if battles_path.exists() else []
        today = ctx.today.isoformat()

        def sector_of(i: int) -> str | None:
            pt = shapely.Point(gaz.items[i]["lon"], gaz.items[i]["lat"])
            return next((name for name, g in sector_geoms if g.contains(pt)), None)

        for n, c in enumerate(claims):
            c["oblast_fr"] = OBLAST_FR.get(c["oblast"] or "")
            c.update({"match": None, "reason": None, "sector": None, "battle": None, "status_on_claim": None,
                      "status_now": None, "lag_days": None, "lag_precision_days": None, "map_date": None})
            if c["oblast"] == "RU":
                c.update(status="hors_ukraine", reason="localité en Russie")
                continue
            ids, method = cands[n]
            k0 = snapshot_at(all_days, c["date"])
            near = sorted((dist_local[(all_days[k0], pos[i])], i) for i in ids
                          if k0 is not None and dist_local.get((all_days[k0], pos[i]), 1e9) <= MAX_FRONT_KM)
            evals = {i: evaluate(c["date"], days, series[:, pos[i]], today) for _, i in near}
            # Moscou n'annonce pas la prise d'un village qu'elle tient depuis des mois : homonyme écarté
            fresh = [(d, i) for d, i in near
                     if not (evals[i]["status"] == "occupee_avant" and evals[i]["lag_days"] <= -STALE_DAYS)]
            group_sectors = GROUPS.get("Южная" if c["group"] == "Юг" else c["group"] or "", {}).get("sectors")
            if len(fresh) > 1 and group_sectors:  # groupement russe cité : son secteur départage les homonymes
                fresh = [x for x in fresh if sector_of(x[1]) in group_sectors] or fresh
            if len(fresh) > 1 and c["town"]:  # « город … » : une ville, pas un village homonyme
                fresh = [x for x in fresh if gaz.items[x[1]]["place"] in ("city", "town")] or fresh
            reason = None
            if not ids:
                reason = "nom absent du répertoire" + (" pour cet oblast" if c["oblast"] else "")
            elif not near:
                reason = f"aucun homonyme à moins de {MAX_FRONT_KM:.0f} km du front"
            elif not fresh:
                reason = f"seul homonyme proche du front déjà occupé depuis plus de {STALE_DAYS} jours"
            elif len(fresh) > 1 and fresh[1][0] - fresh[0][0] < AMBIGUOUS_KM:
                reason = f"{len(fresh)} homonymes près du front"
            if reason:
                c.update(status="non_localisee", reason=reason)
                continue
            front_km, i = fresh[0]
            s = gaz.items[i]
            if gaz.oblast[i] == "RU":
                c.update(status="hors_ukraine", reason="localité en Russie")
                continue
            c["match"] = {"id": s["id"], "name": s["name"], "name_en": s["name_en"], "lat": s["lat"], "lon": s["lon"],
                          "method": method, "front_km": front_km, "oblast": gaz.oblast[i]}
            c["oblast_fr"] = c["oblast_fr"] or OBLAST_FR.get(gaz.oblast[i])
            c.update(evals[i])
            c["sector"] = sector_of(i)
            inside = sorted((d, b["id"]) for b in battles
                            if (d := _dist_km(s["lon"], s["lat"], *b["center"])) <= b["radius_km"])
            c["battle"] = inside[0][1] if inside else None
        self.latest_map = days[-1] if days else None

    def _output(self, ctx: Context, src: dict[str, Any], claims: list[dict[str, Any]], st: dict[str, Any],
                error: str | None) -> dict[str, Any]:
        by_month: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_sector: dict[str, list[dict[str, Any]]] = defaultdict(list)
        by_battle: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in claims:
            by_month[c["date"][:7]].append(c)
            if c.get("sector"):
                by_sector[c["sector"]].append(c)
            if c.get("battle"):
                by_battle[c["battle"]].append(c)
        return {
            "source": source_ref(src), "declared_by": "RU",
            "map_source": {"name": "DeepStateMap", "url": "https://deepstatemap.live"},
            "updated": ctx.today.isoformat(), "error": error, "since": BACKFILL_UNTIL.isoformat(),
            "latest_map": getattr(self, "latest_map", None), "last_claim": self.data_date,
            "window_days": WINDOW_DAYS, "max_front_km": MAX_FRONT_KM,
            "note": ("Revendications du ministère russe de la Défense (non vérifiées) confrontées à la carte "
                     "DeepStateMap. Délai = date de la première carte montrant la localité occupée moins la date de "
                     "la revendication (négatif : la carte précédait l'annonce), à la précision de l'instantané."),
            "state": st, "totals": stats(claims),
            "by_month": [{"month": k, **stats(v)} for k, v in sorted(by_month.items())],
            "by_sector": {k: stats(v) for k, v in sorted(by_sector.items())},
            "by_battle": {k: stats(v) for k, v in sorted(by_battle.items())},
            "claims": claims,
        }
