"""Frappes signalées sur la logistique militaire, des deux côtés, vue par ses effets.

Règle de sécurité : on ne localise jamais un dépôt ou un site actif. On ne reprend que des frappes ou incendies
déjà publiés par une source attribuée, avec le camp qui les déclare, à la position que donne cette source et jamais
plus fine : centre de la ville citée, sinon centre de l'oblast (ou de la région russe) citée. Aucun détail n'est
ajouté à ce que dit la source ; une phrase sans ville ni région (« dans 151 districts ») n'est pas cartographiée.

Entrées :
- energy/ru_oil.json : frappes ukrainiennes revendiquées sur des sites pétroliers russes, ville du site ;
- revendications quotidiennes lues ici même dans deux canaux Telegram publics (état de lecture conservé dans
  strikes/logistics.json) :
  * ministère russe de la Défense (@mod_russia) : frappes russes sur la logistique ukrainienne — toujours présentées
    comme « revendication du ministère russe de la Défense, non vérifiée » ;
  * état-major ukrainien (@GeneralStaffZSU) : frappes ukrainiennes (munitions, aérodromes, ponts, rail, entrepôts,
    ports, carburant en zone occupée) — une frappe pétrolière déjà dans energy/ru_oil.json n'est pas recomptée ;
- osint/feed.json : messages du fil OSINT dont une phrase décrit une frappe sur une cible logistique, rattachés à la
  localité citée ; le fichier est cumulatif (le fil ne garde que quelques jours) ;
- firms/fires.json : feux de forte puissance (NASA FIRMS) à moins de FIRE_KM d'un événement, à ± FIRE_DAYS jours
  -> « feu confirmé par satellite ». Un feu n'est pas une preuve de frappe : seulement une concordance.

Classement par mots-clés (UA / RU / EN) sur la cible, premier type trouvé dans l'ordre de TYPES : raffinerie,
terminal ou station de pompage pétrolier, dépôt de carburant, dépôt de munitions, aérodrome, pont, infrastructure
ferroviaire (y compris sous-stations de traction), entrepôt / base logistique, port, infrastructure de transport ou
logistique sans précision. Pour une revendication, la phrase est découpée en segments (« , а также », « ; »), la
proposition de finalité (« используемые для… », « який противник використовує для… ») est retirée — c'est la cible
frappée qui compte, pas ce qu'elle transporte — et chaque lieu prend la cible citée juste avant lui (« склад ПММ у
Мелітополі, … склади МТЗ у … Курської області »). Ne sont PAS de la logistique : « пункты временной дислокации »
(cantonnements), postes de commandement, ateliers de drones, énergie sans lien logistique déclaré, navires en mer.
Sont écartés : bilans hebdomadaires, bilans d'une frappe antérieure, attaques adverses rapportées par le déclarant.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from shapely.geometry import shape

from pipeline.collectors.energy import OIL_TOWNS
from pipeline.collectors.osint import Gazetteer
from pipeline.core import Context, write_json_atomic
from pipeline.geo.oblasts import OBLASTS_PATH, oblast_of, oblast_positions
from pipeline.geo.weekly import GEOD
from pipeline.telegram import crawl_channel, empty_state

log = logging.getLogger(__name__)

FIRE_KM = 3.0
FIRE_DAYS = 2
PRECISION = "ville ou localité citée par la source"
PRECISION_CITY = "ville citée par la source (centre-ville)"
PRECISION_REGION = "région citée par la source, aucune localité : point au centre de l'oblast"
CLAIMS_BACKFILL_UNTIL = date(2025, 1, 1)

TYPES: list[tuple[str, str, re.Pattern[str]]] = [
    ("raffinerie", "Raffinerie", re.compile(r"НПЗ|нафтопереробн|нефтеперераб|refiner", re.I)),
    ("terminal_petrolier", "Terminal ou station de pompage pétrolier", re.compile(
        r"(?:нафтов|нефтян|нафто|нефте|oil)\w*\s+термінал|терминал|oil\s+terminal|\bНПС\b|нафтоперекачувальн|"
        r"нефтеперекачивающ|pumping\s+station|перекачувальн", re.I)),
    ("depot_carburant", "Dépôt de carburant", re.compile(
        r"нафтобаз|нефтебаз|fuel\s+(?:depot|storage)|oil\s+depot|\bПММ\b|паливно-мастильн|горюче-смазочн|\bГСМ\b|"
        r"склад\w*\s+(?:пального|палива|топлива|горючего)|резервуар\w*\s+(?:с|з|із)\s+(?:ГСМ|ПММ|горюч|пальн|топлив)",
        re.I)),
    # un dépôt, pas une arme (« барражирующие боеприпасы ») ni une livraison (« доставка боеприпасов »)
    ("depot_munitions", "Dépôt de munitions", re.compile(
        r"(?:склад|сховищ|хранилищ|баз[аиуы]\b|пункт\w*\s+(?:зберігання|хранения)|мест\w*\s+хранения)\w*\s+"
        r"(?:\w+\s+){0,2}(?:боєприпас|боеприпас|БК\b|БЭК\b)|арсенал|arsenal|"
        r"(?:ammunition|ammo|munitions?)\s+(?:depot|dump|storage|warehouse|stockpile)", re.I)),
    ("aerodrome", "Aérodrome", re.compile(r"аеродром|аэродром|airfield|air\s?base|авіабаз|авиабаз", re.I)),
    ("pont", "Pont", re.compile(
        r"\bміст\b|\bмости\b|\bмост(?:а|у|ом|ы|ів|і|и|ов)?\b|\bbridges?\b|переправ|шляхопровід|путепровод|viaduct",
        re.I)),
    ("ferroviaire", "Infrastructure ferroviaire", re.compile(
        r"(?-i:залізнич|железнодорож)|railway|\brail(?:road)?\b|локомотив|locomotive|ешелон|эшелон|\bдепо\b|"
        r"тягов\w+\s+(?:подстанц|підстанц)|traction\s+substation", re.I)),
    ("entrepot", "Entrepôt ou base logistique", re.compile(
        r"\bсклад(?:и|ів|у|ах|ом|ы|ов)?\s+(?:з\s|із\s|для\s|с\s|зброї|вооружени|техніки|техники|матеріальн|материальн|"
        r"МТЗ|БпЛА|БПЛА|дронів|дронов|ракет)|складськ|складск|warehouse|логістичн\w*\s+(?:центр|хаб|вузол|об.єкт)|"
        r"логистическ\w*\s+(?:центр|хаб|узел|объект)|logistics?\s+(?:hub|cent(?:er|re)|base|facility)|"
        r"supply\s+(?:depot|hub|base)", re.I)),
    ("port", "Port ou infrastructure portuaire", re.compile(
        r"\bпорт(?:а|у|ом|ы|ов|ах|і|и)?\b|\bпортов\w+|\bпортов|морськ\w+\s+порт|\bports?\b|seaport|harbou?r", re.I)),
    ("transport", "Infrastructure de transport ou logistique (sans précision)", re.compile(
        r"(?:транспортн|логистическ|логістичн)\w*(?:[\s,]+(?:и\s+|та\s+|і\s+|й\s+)?[\w-]+){0,3}?\s+"
        r"(?:инфраструктур|інфраструктур)|логістичн\w+\s+мереж|логистическ\w+\s+сет|"
        r"(?:transport|logistics)\s+infrastructure", re.I)),
]
TYPE_LABELS = {k: label for k, label, _ in TYPES} | {"petrole": "Site pétrolier (sans précision)"}
OIL_TYPES = ("raffinerie", "terminal_petrolier", "depot_carburant")
_STRIKE = re.compile(r"удар|ураж|уразил|атак|влучан|вибух|взрыв|пожеж|пожар|знищ|уничтож|поражен|"
                     r"\bhit\b|struck|strike|attack|explosion|blaze|\bfire\b|destroy", re.I)


def classify(text: str, only: tuple[str, ...] | None = None) -> str | None:
    """Type de cible logistique d'un texte (premier type de TYPES trouvé, parmi `only` si donné), None si aucun."""
    for key, _, rx in TYPES:
        if (only is None or key in only) and rx.search(text):
            return key
    return None


_IN_PORT = re.compile(r"(?:\b[ву]|территории|території)\s+$", re.I)
# Navires en mer (« на переходе морем в порт Одесса ») : ni un port ni une cible fixe.
_AT_SEA = re.compile(r"(?:на|при)\s+переход\w*\s+морем|\d+\s*км\s+\w+\s+порт|в\s+акватори|на\s+рейде", re.I)


def targets(text: str) -> list[tuple[int, str]]:
    """Toutes les mentions de cibles logistiques : [(position, type)], dans l'ordre du texte.

    « в порту » est un lieu, pas une cible, si le segment cite une autre cible (« в порту Одесса … резервуары »)."""
    found = sorted((m.start(), key) for key, _, rx in TYPES for m in rx.finditer(text))
    if all(k == "port" for _, k in found):
        return found
    return [(p, k) for p, k in found if not (k == "port" and _IN_PORT.search(text[:p]))]


def assign(found: list[tuple[int, str]], locs: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """Associe chaque lieu à sa cible : « cible у/в lieu », donc la dernière cible citée avant le lieu.

    Si aucun lieu ne suit une cible (« в Одессе поражен логистический центр »), chaque lieu prend la première cible
    citée après lui ; sinon les lieux cités avant toute cible (« заводы в Киеве и порт в Одессе ») sont écartés."""
    if not found:
        return []
    first = found[0][0]
    after = [x for x in locs if x["pos"] > first]
    if after:
        return [(x, [k for p, k in found if p < x["pos"]][-1]) for x in after]
    return [(x, next(k for p, k in found if p > x["pos"])) for x in locs]


def _id(url: str, place: str) -> str:
    return hashlib.sha1(f"{url}|{place}".encode()).hexdigest()[:12]


def from_oil(oil: dict[str, Any]) -> list[dict[str, Any]]:
    """Frappes sur des sites pétroliers (energy/ru_oil.json) : ville du site telle que nommée par la source.

    Le titre peut citer d'autres cibles (aérodrome…) situées ailleurs : seuls les types pétroliers sont retenus."""
    towns = oil.get("towns", {})
    out = []
    for e in oil.get("events", []):
        town = towns.get(e["town"])
        if not town:
            continue
        out.append({"id": _id(e["url"], e["town"]), "date": e["date"][:10], "lon": town["lon"], "lat": town["lat"],
                    "place": town["name"], "precision": PRECISION, "level": "ville",
                    "type": classify(e["title"], OIL_TYPES) or "petrole",
                    "title": e["title"], "source": {"name": e["source"], "url": e["url"]},
                    "declared_by": e["declared_by"], "side": "UA",
                    "claim": CLAIM_NOTES["UA"] if e.get("origin") == "claim" else None, "origin": "ru_oil"})
    return out


# --- Revendications quotidiennes (ministère russe de la Défense, état-major ukrainien) ------------------------

CLAIM_NOTES = {"RU": "revendication du ministère russe de la Défense, non vérifiée",
               "UA": "revendication de l'état-major ukrainien, non vérifiée"}
# clé sources.yaml -> (camp déclarant = camp qui frappe, nom affiché, origine)
CHANNELS: dict[str, tuple[str, str, str]] = {
    "ru_mod": ("RU", "Ministère russe de la Défense (Telegram)", "ru_mod"),
    "general_staff_ua": ("UA", "État-major ukrainien (Telegram)", "ua_gs"),
}
# canaux dont la première ligne résume le corps du message (« Уражено міст, … та інші об'єкти ») : ignorée
TITLE_IS_SUMMARY = {"general_staff_ua"}
# Régions russes citées par l'état-major ukrainien : nom, adjectif UA/RU (suivi de « області / области / краї »),
# forme autonome éventuelle (« Курщина », « Кубань », « Татарстан »), centre approximatif de la région.
RU_REGIONS: dict[str, tuple[str, str, str | None, float, float]] = {
    "RU-KRS": ("Région de Koursk (Russie)", r"Курськ|Курск", r"Курщин", 36.1, 51.6),
    "RU-BEL": ("Région de Belgorod (Russie)", r"Бєлгородськ|Белгородск", r"Бєлгородщин|Белгородчин", 37.4, 50.7),
    "RU-BRY": ("Région de Briansk (Russie)", r"Брянськ|Брянск", r"Брянщин", 33.4, 52.9),
    "RU-VOR": ("Région de Voronej (Russie)", r"Воронезьк|Воронежск", None, 40.0, 51.0),
    "RU-ROS": ("Région de Rostov (Russie)", r"Ростовськ|Ростовск", r"Ростовщин", 41.0, 47.8),
    "RU-KDA": ("Kraï de Krasnodar (Russie)", r"Краснодарськ|Краснодарск", r"Кубан", 39.4, 45.3),
    "RU-ORL": ("Région d'Orel (Russie)", r"Орловськ|Орловск", None, 36.3, 52.8),
    "RU-LIP": ("Région de Lipetsk (Russie)", r"Липецьк|Липецк", None, 39.2, 52.6),
    "RU-TAM": ("Région de Tambov (Russie)", r"Тамбовськ|Тамбовск", None, 41.5, 52.7),
    "RU-TUL": ("Région de Toula (Russie)", r"Тульськ|Тульск", None, 37.6, 53.9),
    "RU-KLU": ("Région de Kalouga (Russie)", r"Калузьк|Калужск", None, 35.4, 54.4),
    "RU-SMO": ("Région de Smolensk (Russie)", r"Смоленськ|Смоленск", None, 32.9, 54.9),
    "RU-MOS": ("Région de Moscou (Russie)", r"Московськ|Московск", r"Підмосков|Подмосков", 37.6, 55.6),
    "RU-RYA": ("Région de Riazan (Russie)", r"Рязанськ|Рязанск", None, 40.6, 54.4),
    "RU-VGG": ("Région de Volgograd (Russie)", r"Волгоградськ|Волгоградск", None, 44.0, 49.5),
    "RU-SAR": ("Région de Saratov (Russie)", r"Саратовськ|Саратовск", None, 46.5, 51.6),
    "RU-SAM": ("Région de Samara (Russie)", r"Самарськ|Самарск", None, 50.4, 53.4),
    "RU-AST": ("Région d'Astrakhan (Russie)", r"Астраханськ|Астраханск", None, 47.2, 47.2),
    "RU-NIZ": ("Région de Nijni Novgorod (Russie)", r"Нижньогородськ|Нижегородск", None, 44.5, 56.5),
    "RU-LEN": ("Région de Léningrad (Russie)", r"Ленінградськ|Ленинградск", None, 31.0, 59.8),
    "RU-TA": ("Tatarstan (Russie)", r"Татарстан", r"Татарстан", 50.7, 55.4),
    "RU-BA": ("Bachkortostan (Russie)", r"Башкортостан", r"Башкортостан|Башкири", 56.0, 54.2),
}
_REGION_WORD = r"(?:област\w*|обл\.|кра(?:й|я|ю|ї|е|єм|ем)\b|Народн\w+\s+Республик\w*)"
_RU_REGION_RX = {k: re.compile(rf"(?<![\w-])(?:(?:{adj})\w*\s+{_REGION_WORD}" + (rf"|(?:{alone})\w*" if alone else "")
                               + ")", re.I) for k, (_, adj, alone, _, _) in RU_REGIONS.items()}
_DNR_LNR = {"UA-43": re.compile(r"(?<![\w-])(?:Крим|Крым|Crimea)", re.I),
            "UA-14": re.compile(r"\bДНР\b|Донецк\w+\s+Народн", re.I),
            "UA-09": re.compile(r"\bЛНР\b|Луганск\w+\s+Народн", re.I)}
# Villes ukrainiennes de la logistique (ports, nœuds ferroviaires) souvent citées par les deux ministères et absentes
# du répertoire OSINT : nom, débuts de mots UA/RU/EN, centre-ville.
EXTRA_CITIES: dict[str, tuple[str, float, float]] = {
    "Tchornomorsk": (r"Чорноморськ(?:а|у|ом|і)?\b|Черноморск(?:а|е|у|ом)?\b|Chornomorsk", 30.65, 46.30),
    "Izmaïl": (r"Ізмаїл|Измаил|Izmail", 28.84, 45.35),
    "Reni": (r"Рені\b|Рени\b|\bReni\b", 28.28, 45.46),
    "Bilhorod-Dnistrovskyï": (r"Білгород-Дністровськ|Белгород-Днестровск|Bilhorod-Dnistrovsk", 30.35, 46.19),
    "Poltava": (r"Полтав[аіуеи]\b|Полтаві|Poltava\b", 34.55, 49.59),
    "Krementchouk": (r"Кременчу[кгц]|Kremenchuk", 33.42, 49.07),
    "Konotop": (r"Конотоп|Konotop", 33.20, 51.24),
    "Chostka": (r"Шостк|Shostka", 33.48, 51.87),
    "Fastiv": (r"Фастов|Фастів|Fastiv", 29.92, 50.08),
    "Koziatyn": (r"Козятин|Kozia?tyn", 28.83, 49.72),
    "Jmerynka": (r"Жмеринк|Zhmerynka", 28.11, 49.04),
    "Kovel": (r"Ковел|Kovel", 24.71, 51.21),
    "Lozova": (r"Лозов[аоуі]|Lozova", 36.32, 48.89),
    "Izioum": (r"Ізюм|Изюм|Izium", 37.26, 49.21),
    "Kropyvnytskyï": (r"Кропивницьк|Кропивницк|Kropyvnytskyi", 32.26, 48.51),
    "Vinnytsia": (r"Вінниц[яію]|Винниц[аеу]|Vinnytsia", 28.47, 49.23),
    "Jytomyr": (r"Житомир[іеау]?\b|Zhytomyr", 28.66, 50.25),
    "Tcherkassy": (r"Черкас(?:и|ах|сы|сах)\b|Cherkasy", 32.06, 49.44),
}
# villes russes (du répertoire OSINT et des villes pétrolières) : jamais visées par une revendication russe
RU_CITIES = {v[0] for k, v in OIL_TOWNS.items() if k not in ("feodosia", "sevastopol")} | {
    "Belgorod", "Koursk", "Briansk", "Moscou", "Novorossiïsk", "Touapsé", "Engels"}
CRIMEA_CITIES = {"Sébastopol", "Sébastopol (Crimée)", "Féodossia (Crimée)"}
# Groupes nominaux qui contiennent un nom de ville sans désigner la ville : adjectifs de région, rivières,
# directions du front, port « Днепро-Бугский ».
_ADJ = r"[\w'’-]+(?:ск|цк|зск|ськ|цьк|зьк)\w*"
_REGION_PHRASE = re.compile(rf"(?:{_ADJ}\s*(?:,\s*|\s+(?:и|і|та|й)\s+))*[\w'’-]+\s+{_REGION_WORD}|"
                            r"[\w'’-]*(?:щин|чин)[аіиуою]\w*|\bДНР\b|\bЛНР\b|"
                            r"Республик\w+\s+Крым|АР\s+Крим|Кубан\w*", re.I)
_NOISE = re.compile(r"Днепро-Бугск\w*|Дніпро-Бузьк\w*|Залізн\w+\s+Порт\w*|Железн\w+\s+Порт\w*|"
                    r"(?:группировк|угрупован)\w*\s+(?:войск\s+|військ\s+)?«[^»]*»|"
                    r"(?:\bр\.|\bрек[аиеуо]\w*|\bрічк[аиуоі]\w*)\s*[\w'’-]+|[\w'’-]+\s+(?:направлени|напрям)\w*", re.I)
# Noms entre guillemets (entreprise « ФМ Логистик Днепр », croiseur « Москва ») : masqués, sauf après « порт » ou
# « аэродром » où ils désignent la ville (порт « Одесса »).
_QUOTED_NAME = re.compile(r"(?<!порт )(?<!порту )(?<!порта )(?<!портах )(?<!портов )(?<!портів )(?<!порти )"
                          r"(?<!аэродром )(?<!аеродром )«(?![^»]*порт)[^»]*»", re.I)
# Proposition de finalité : ce que la cible transporte ou sert, pas la cible elle-même.
_PURPOSE = re.compile(r",?\s*(?:котор|используем|использовавш|задействован|предназначен|обеспечива|осуществля|"
                      r"доставля|доставивш|перевозивш|находивш|"
                      r"який|яка|які|якого|якому|використову|задіян)\w*\b.*$", re.I | re.S)
_SEGMENT = re.compile(r",?\s+а\s+также\s+|,?\s+а\s+також\s+|;\s*|\n+|,?\s+(?:Кроме того|Окрім того|Також)\s*,?\s+",
                      re.I)
# Bilans d'une frappe antérieure (« за результатами оцінки ураження, завданого 28 червня ») : déjà comptée ce jour-là.
_RETRO = re.compile(r"оцінк\w*\s+(?:наслідк|ураж)|за\s+результатами|внаслідок\s+ураження|по\s+результатам|"
                    r"^\W*\d{1,2}\s+\w+\s+20\d\d\s+(?:року|года)", re.I)
_CLAIM_HIT = re.compile(r"поражен|поразил|удар|ураж|уразил|знищ|уничтож|влучан|атакова", re.I)
# Phrases qui ne sont pas une frappe du camp déclarant : interceptions, attaques adverses, « tentatives ».
_NOT_OWN_STRIKE = re.compile(
    r"попытк|перехвач|\bсбит|предотвращ|террористическ|киевск\w+\s+режим|"
    r"ВСУ\s+(?:атаковал|нанесл|обстрелял)|украинск\w+\s+(?:боевик|формирован)\w*\s+(?:атаковал|нанесл|обстрелял)|"
    r"(?:противник|окупант\w*|ворог|росіян\w*|рф)\s+(?:атакува|завда|обстріля)|збит|перехопл", re.I)
# Messages qui ne rapportent pas une frappe du jour : récapitulatifs, anniversaires, archives.
_POST_RECAP = re.compile(r"Главное за|#СобытияНедели|#ВэтотДень|#ДеньВИстории|лет назад|років тому|"
                         r"В течение (?:прошедшей )?недели|протягом (?:минулого )?тижня|за тиждень|итоги|підсумк|"
                         r"\bsince\b|anniversar|річниц|годовщин|дайджест|digest|recap", re.I)
_SENTENCE = re.compile(r"(?<=[.!?\n])\s+")


@cache
def oblast_centres() -> dict[str, tuple[str, float, float]]:
    """iso -> (nom, lon, lat) : centroïde de l'oblast (point intérieur s'il tombe hors du polygone)."""
    fc = json.loads(OBLASTS_PATH.read_text(encoding="utf-8"))
    out = {}
    for f in fc["features"]:
        iso, g = f["properties"]["iso"], shape(f["geometry"])
        c = g.centroid if g.contains(g.centroid) else g.representative_point()
        name = f["properties"].get("fr") or iso
        out[iso] = ("Crimée" if iso == "UA-43" else f"Oblast de {name}", round(c.x, 2), round(c.y, 2))
    return out


def _stems(stems: list[str]) -> re.Pattern[str]:
    """Débuts de mots, sauf dans un nom composé russe (« Слов'янськ-на-Кубані » n'est pas Sloviansk)."""
    alts = "|".join(re.escape(s) for s in stems)
    return re.compile(rf"(?<![\w-])(?:{alts})(?![\w'’]*-на-|одонецьк|одонецк)", re.I)


class Places:
    """Villes (répertoire OSINT, villes logistiques, villes pétrolières russes) et régions citées dans un texte.

    locate() rend des dictionnaires {place, lon, lat, level, region} ; region = iso de l'oblast ukrainien, ou
    « RU » pour la Russie."""

    def __init__(self, gazetteer: Gazetteer):
        self.cities: dict[str, tuple[float, float, re.Pattern[str]]] = {}
        for name, p in gazetteer.places.items():
            if name != "Crimée":  # une région, pas une ville
                self.cities[name] = (p["lon"], p["lat"], _stems(p["stems"]))
        extra = {name: (lon, lat, re.compile(rf"(?<![\w-])(?:{rx})", re.I)) for name, (rx, lon, lat) in
                 EXTRA_CITIES.items()} | {name: (lon, lat, re.compile(rf"(?<![\w-])(?:{rx})", re.I))
                                          for name, rx, lon, lat in OIL_TOWNS.values()}
        for name, (lon, lat, rx) in extra.items():
            if not any(abs(lon - x) < 0.1 and abs(lat - y) < 0.1 for x, y, _ in self.cities.values()):
                self.cities[name] = (lon, lat, rx)

    @staticmethod
    def _region(name: str, lon: float, lat: float) -> str:
        if name in RU_CITIES:
            return "RU"
        return "UA-43" if name in CRIMEA_CITIES else (oblast_of(lon, lat) or "RU")

    def _region_ok(self, name: str, lon: float, lat: float, following: str) -> bool:
        """Faux si la ville est immédiatement suivie d'une région (« … області ») qui n'est pas la sienne."""
        m = re.match(rf"[\w'’]*\W*(?:{_ADJ}\s+{_REGION_WORD}|{_ADJ}\s+(?:и|і|та)\s)", following, re.I)
        if not m:
            return True
        region = self._region(name, lon, lat)
        isos = oblast_positions(m.group())
        if region == "RU":
            return not isos
        return region in isos or not isos and not any(rx.search(m.group()) for rx in _RU_REGION_RX.values())

    def locate(self, segment: str) -> list[dict[str, Any]]:
        """Villes citées, puis régions citées qui ne contiennent aucune de ces villes (centre de la région).

        Chaque lieu porte `pos`, sa position dans le segment (les masques conservent les longueurs)."""
        def blank(m: re.Match[str]) -> str:
            return " " * len(m.group())
        text = _QUOTED_NAME.sub(blank, _NOISE.sub(blank, segment))
        city_text = _REGION_PHRASE.sub(blank, text)
        out = []
        for name, (lon, lat, rx) in self.cities.items():
            if (m := rx.search(city_text)) and self._region_ok(name, lon, lat, text[m.end():m.end() + 60]):
                out.append({"place": name, "lon": lon, "lat": lat, "level": "ville",
                            "region": self._region(name, lon, lat), "pos": m.start()})
        covered = {c["region"] for c in out}
        centres = oblast_centres()
        # une oblast n'est retenue que nommée comme telle (« Донецької області », « Луганщина », « Крим ») : un
        # village « Рівнополе » n'est pas l'oblast de Rivne
        isos: dict[str, int] = {}
        for m in _REGION_PHRASE.finditer(text):
            for iso, pos in oblast_positions(m.group()).items():
                isos.setdefault(iso, m.start() + pos)
        isos |= {iso: m.start() for iso, rx in _DNR_LNR.items() if (m := rx.search(text))}
        for iso, pos in sorted(isos.items()):
            if iso in centres and iso not in covered:
                name, lon, lat = centres[iso]
                out.append({"place": name, "lon": lon, "lat": lat, "level": "oblast", "region": iso, "pos": pos})
        ru_cities = [c for c in out if c["region"] == "RU"]
        for k, rx in _RU_REGION_RX.items():
            name, _, _, lon, lat = RU_REGIONS[k]
            # une ville russe citée dans la région (à ~2° de son centre) suffit
            if (m := rx.search(text)) and \
                    not any(abs(c["lon"] - lon) < 2.5 and abs(c["lat"] - lat) < 1.5 for c in ru_cities):
                out.append({"place": name, "lon": lon, "lat": lat, "level": "oblast", "region": "RU", "pos": m.start()})
        return out


def claim_events(post: dict[str, Any], channel: str, places: Places) -> list[dict[str, Any]]:
    """Revendications d'un message (ministère russe ou état-major ukrainien) : une par segment × lieu cité.

    Il faut, dans la même phrase, une frappe du camp déclarant, une cible logistique et une ville ou une région."""
    side, source_name, origin = CHANNELS[channel]
    text = post.get("text", "")
    if not text or _POST_RECAP.search(text):
        return []
    day = datetime.fromisoformat(post["datetime"]).date().isoformat()
    title = re.sub(r"^[^\w«\"(]+", "", text.split("\n", 1)[0]).strip()[:200] or "(sans titre)"
    body = text.split("\n", 1)[1] if channel in TITLE_IS_SUMMARY and "\n" in text.strip() else text
    out, seen = [], set()
    for sentence in _SENTENCE.split(body):
        if not _CLAIM_HIT.search(sentence) or _NOT_OWN_STRIKE.search(sentence) or _RETRO.search(sentence):
            continue
        for segment in _SEGMENT.split(sentence):
            target = _PURPOSE.sub("", segment)
            if _AT_SEA.search(target):
                continue
            found = targets(target)
            if not found:
                continue
            for loc, kind in assign(found, places.locate(target)):
                if side == "RU" and loc["region"] in ("RU", "UA-43"):
                    continue  # le ministère russe ne revendique pas ici de frappe hors du territoire qu'il vise
                key = (loc["place"], kind)
                if key in seen:
                    continue
                seen.add(key)
                level = loc["level"]
                out.append({"id": _id(f"{origin}|{day}|{kind}", loc["place"]), "date": day, "lon": loc["lon"],
                            "lat": loc["lat"], "place": loc["place"],
                            "precision": PRECISION_CITY if level == "ville" else PRECISION_REGION, "level": level,
                            "type": kind, "title": title, "excerpt": sentence.strip()[:280],
                            "source": {"name": source_name, "url": post["url"]}, "declared_by": side, "side": side,
                            "claim": CLAIM_NOTES[side], "origin": origin})
    return out


# --- Fil OSINT --------------------------------------------------------------------------------------------------

_RU_STRIKER = re.compile(r"росі\w+\s+(?:атак|удар|вдар|обстр)|russia\w*\s+(?:attack|strike|struck|hit|shell)|"
                         r"russian\s+(?:drone|missile|strike|attack|forces)|ВС\s+РФ|Вооруженн\w+\s+Сил\w*\s+(?:России|"
                         r"Российской|РФ)|Геран|Shahed|шахед|окупант\w*\s+(?:атак|вдар|удар)", re.I)
_UA_STRIKER = re.compile(r"Сил\w*\s+оборони|ЗСУ\s+(?:уразил|атакува)|ukrainian\s+(?:drone|strike|forces|missile)|"
                         r"ВСУ\s+(?:атаковал|нанесл)|украинск\w+\s+(?:беспилотник|БПЛА|дрон)|ukraine\s+(?:hit|struck)",
                         re.I)


def striker(sentence: str, lon: float, lat: float) -> str:
    """Camp qui frappe, d'après la phrase ; à défaut, d'après le lieu (en Ukraine : frappe russe)."""
    if _UA_STRIKER.search(sentence):
        return "UA"
    if _RU_STRIKER.search(sentence):
        return "RU"
    return "RU" if oblast_of(lon, lat) else "UA"


def from_osint(feed: dict[str, Any], gazetteer: Gazetteer) -> list[dict[str, Any]]:
    """Messages du fil OSINT décrivant une frappe sur une cible logistique.

    Une même phrase doit contenir la cible (TYPES), un verbe de frappe et une localité du répertoire OSINT : la
    position est celle de cette localité (centre-ville), une seule par message et par localité.
    """
    places = feed.get("places", {})
    out, seen = [], set()
    for it in feed.get("items", []):
        if _POST_RECAP.search(it["title"]):
            continue
        for sentence in _SENTENCE.split(f"{it['title']}\n{it.get('text', '')}"):
            kind = classify(sentence)
            if not kind or not _STRIKE.search(sentence):
                continue
            for place in gazetteer.find(sentence):
                if place not in places or (it["url"], place) in seen:
                    continue
                seen.add((it["url"], place))
                lon, lat = places[place]["lon"], places[place]["lat"]
                out.append({"id": _id(it["url"], place), "date": it["date"][:10], "lon": lon, "lat": lat,
                            "place": place, "precision": PRECISION, "level": "ville", "type": kind,
                            "title": it["title"][:200], "excerpt": sentence.strip()[:280],
                            "source": {"name": it["source"]["name"], "url": it["url"]},
                            "declared_by": it["declared_by"], "side": striker(sentence, lon, lat), "claim": None,
                            "origin": "osint"})
    return out


def fire_near(event: dict[str, Any], points: list[dict[str, Any]], min_frp: float) -> dict[str, Any] | None:
    """Feu FIRMS de forte puissance le plus intense à ≤ FIRE_KM de l'événement, à ± FIRE_DAYS jours.

    Pas de concordance pour un point placé au centre d'une région : la distance n'y a pas de sens."""
    if event.get("level") == "oblast":
        return None
    d0 = date.fromisoformat(event["date"])
    best = None
    for p in points:
        if p["frp"] < min_frp or abs(date.fromisoformat(p["date"]) - d0) > timedelta(days=FIRE_DAYS):
            continue
        km = GEOD.inv(event["lon"], event["lat"], p["lon"], p["lat"])[2] / 1000
        if km <= FIRE_KM and (best is None or p["frp"] > best["frp"]):
            best = {"frp": p["frp"], "lat": p["lat"], "lon": p["lon"], "km": round(km, 1), "date": p["date"]}
    return best


OIL_DUP_KM = 300


def duplicates_oil(e: dict[str, Any], oil_events: list[dict[str, Any]]) -> bool:
    """Revendication ukrainienne sur du pétrole déjà connue par energy/ru_oil.json (même message, ou même jour
    ± 1 et à moins de OIL_DUP_KM : la revendication peut ne citer que la région)."""
    if e["side"] != "UA" or e["type"] not in (*OIL_TYPES, "petrole"):
        return False
    d0 = date.fromisoformat(e["date"])
    return any(o["source"]["url"] == e["source"]["url"] or
               abs(date.fromisoformat(o["date"]) - d0) <= timedelta(days=1) and
               GEOD.inv(e["lon"], e["lat"], o["lon"], o["lat"])[2] / 1000 <= OIL_DUP_KM for o in oil_events)


def upgrade(e: dict[str, Any]) -> dict[str, Any]:
    """Événement d'un fichier antérieur au camp (side), au niveau de précision et à la mention de revendication."""
    side = e.get("side") or ("UA" if e["origin"] == "ru_oil" else
                             striker(e.get("excerpt") or e["title"], e["lon"], e["lat"]))
    return {"level": "ville", "claim": None, **e, "side": side}


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


class LogisticsStrikesCollector:
    name = "strikes_logistics"
    data_date: str | None = None

    def __init__(self, max_pages: int = 60, delay: float = 1.0):
        self.max_pages, self.delay = max_pages, delay

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "strikes" / "logistics.json"
        prev = _read(path)
        firms = _read(ctx.data_dir / "firms" / "fires.json")
        points, min_frp = firms.get("points", []), firms.get("high_frp_mw", 50.0)
        by_id = {e["id"]: upgrade(e) for e in prev.get("events", [])}
        gazetteer = Gazetteer.load(ctx.data_dir / "forces" / "sectors.geojson")
        places = Places(gazetteer)
        oil = _read(ctx.data_dir / "energy" / "ru_oil.json")
        oil_events = from_oil(oil)
        states: dict[str, Any] = dict(prev.get("state", {}))
        errors: dict[str, str] = {}
        claims: list[list[dict[str, Any]]] = []
        for key in CHANNELS:
            src = ctx.sources.get(key)
            if not src:
                continue
            st = states.get(key) or empty_state()
            states[key] = st
            try:
                crawl_channel(ctx.fetch, src["urls"]["feed"], st, lambda p, k=key: claim_events(p, k, places),
                              claims, max_pages=self.max_pages, delay=self.delay, backfill_until=CLAIMS_BACKFILL_UNTIL)
            except Exception as exc:  # un canal en panne n'empêche pas d'écrire ce qui a été lu
                log.warning("canal %s : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]
        fresh = oil_events + from_osint(_read(ctx.data_dir / "osint" / "feed.json"), gazetteer)
        # revendications : un événement par jour × lieu × type, même si plusieurs messages le répètent ; le pétrole
        # ukrainien déjà présent via energy/ru_oil.json n'est pas compté deux fois
        fresh += [e for group in claims for e in group if e["id"] not in by_id and not duplicates_oil(e, oil_events)]
        for e in fresh:
            old = by_id.get(e["id"], {})
            by_id[e["id"]] = {**e, "fire": fire_near(e, points, min_frp) or old.get("fire")}
        events = sorted(by_id.values(), key=lambda e: (e["date"], e["id"]), reverse=True)
        self.data_date = events[0]["date"] if events else None
        write_json_atomic(path, {
            "updated": ctx.today.isoformat(), "types": TYPE_LABELS, "fire_km": FIRE_KM, "fire_days": FIRE_DAYS,
            "firms_available": bool(firms), "claims_since": CLAIMS_BACKFILL_UNTIL.isoformat(), "state": states,
            "source_errors": errors, "events": events})
        return [path]
