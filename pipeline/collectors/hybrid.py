"""Observatoire de la guerre hybride en Europe : sabotages, survols de drones, brouillage GNSS, câbles,
cyberattaques, désinformation, espionnage, flotte fantôme, instrumentalisation des frontières.

Unité de compte : l'INCIDENT, pas l'article. Chaque article retenu (« membre ») est regroupé avec les autres articles
qui décrivent le même fait ; un incident garde la liste de ses sources (`sources`, `n_sources`).

Origines des articles, par ordre de priorité (le titre d'un incident vient du membre le plus prioritaire) :
- manual : data/hybrid/incidents.yaml, saisi à la main avec source (catégories, pays, attribution fournis) ;
- specialist : flux spécialisés (sources.yaml, kind: hybrid) ;
- general : fils OSINT et géopolitique déjà collectés (data/osint, data/geopolitics).

Règles de sélection d'un article automatique (tables de regex ci-dessous, transparentes et testées) :
1. au moins une CATÉGORIE (CATEGORIES) dans titre + résumé ;
2. au moins un PAYS européen ciblé (COUNTRIES, hors Ukraine/Russie) dans le titre, sinon dans le résumé
   (plus de 4 pays dans le résumé = liste de participants, rejeté) ; si la catégorie n'apparaît que dans le résumé,
   seuls restent les pays nommés près d'elle (même phrase, NEAR caractères ; la Biélorussie, acteur, ne compte pas) :
   aucun = réaction d'un pays à un fait survenu ailleurs, rejeté ;
3. un SIGNAL D'ÉVÉNEMENT (EVENT : arrêté, détecté, abattu, endommagé, coupé, suspendu, explosion, piraté, brouillé…,
   en EN/FR/UA/RU) dans le titre ou la première phrase du résumé : il faut que quelque chose se soit produit ;
4. aucun MARQUEUR DE COMMENTAIRE dans le titre (NOT_EVENT : opinion, analyse, podcast, interview, explainer, débat,
   « calls for », « urges », « demands », conditionnel could/should/would, « how to », « why », question,
   tribune signée « Prénom Nom: … », accord/conférence/projet de loi…) : un débat sur un sujet n'est pas un incident.

Attribution, trois niveaux (repérage textuel, jamais une preuve ; le membre qui l'emporte est cité dans
`attribution_by` avec son déclarant) :
- « attribuée officiellement » : une autorité (gouvernement, ministère, police, parquet, renseignement, ou un État
  nommé comme sujet) est rapportée comme accusant la Russie / la Biélorussie, ou les faits sont décrits comme commis
  « pour le compte / sur ordre » des services russes, ou un service russe est nommé (GRU, FSB, SVR) ;
- « soupçonnée » : la Russie est citée dans un contexte de soupçon (suspected, believed, likely, linked to,
  pro-Russian…) ;
- « non attribuée » : sinon, y compris quand la Russie est seulement mentionnée.
L'incident prend le niveau le plus fort de ses membres. Les saisies manuelles gardent leur propre champ.

Regroupement en incidents (lien simple, transitif, déterministe) : deux membres sont liés s'ils sont à 3 jours
ou moins l'un de l'autre, partagent une catégorie ET un pays, et ont des titres proches : indice de Jaccard ≥ 0,25
sur les mots normalisés (minuscules, sans accents, ≥ 3 lettres, hors mots vides et noms de pays) OU un nom propre
distinctif commun (mot à majuscule hors début de titre, ni pays, ni « Russie/Kremlin… », ni mot générique). Identifiant de l'incident = id
du membre le plus ancien ; date = la plus ancienne. À chaque exécution, les membres déjà publiés (relus depuis
incidents.json) et les nouveaux sont reclassés puis regroupés à partir de zéro : le résultat ne dépend que de
l'ensemble des articles, pas de l'ordre d'arrivée (idempotent, sans doublon).
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from pipeline.collectors.geopolitics import parse_feed
from pipeline.collectors.osint import item_id
from pipeline.core import Context, write_json_atomic

log = logging.getLogger(__name__)
RETENTION_DAYS = 365
VERSION = 2
CLUSTER_DAYS = 3
JACCARD_MIN = 0.25
NEAR = 150  # rayon (caractères) autour d'une catégorie citée dans le résumé pour en trouver le pays

CATEGORIES: dict[str, str] = {
    "sabotage": r"sabota|arson|incendiar|rail(?:way)? (?:line )?(?:explosion|blast|damage)|explosive device|parcel bomb|"
                r"диверс|підпал|поджог|диверсі",
    "drones / espace aérien": r"drone (?:sighting|incursion|overflight)s?|drones? (?:\w+ ){0,2}(?:over|near|above) (?:the |an? )?"
                              r"(?:\w+ ){0,2}(?:airport|air ?base|base|military|power plant|port|naval|nuclear)|"
                              r"airport (?:closed|shut|suspend)|airspace (?:violation|violated|incursion)|"
                              r"(?:violated|entered|breached) .{0,20}airspace|shot down .{0,30}drone over|scrambled jets|"
                              r"balloons? from Belarus|"
                              r"порушенн\w+ повітрян|нарушени\w+ воздушн",
    "brouillage GNSS": r"GPS (?:jamming|interference|spoofing)|GNSS|jamming of (?:GPS|navigation)|spoofing",
    "câbles / infrastructures": r"undersea cable|subsea cable|data cable|power cable|Balticconnector|Estlink|pipeline damage|"
                                r"anchor drag|cable (?:damage|cut|severed)|critical infrastructure (?:attack|incident)",
    "cyber": r"cyber[- ]?(?:attack|incident)|hacker|hacked|ransomware|DDoS|APT ?28|APT ?29|Sandworm|Fancy Bear|Cozy Bear|"
             r"NoName057|hacktivist|кібератак|кибератак",
    "désinformation": r"disinformation|influence (?:operation|campaign)|Doppelg[aä]nger|Storm-1516|Matryoshka|Pravda network|"
                      r"election (?:interference|meddling)|fake news campaign|bot network|deepfake|"
                      r"fake (?:transcript|video|recording|call|conversation|letter|document|website|account)s?|"
                      r"дезінформ|дезинформ|фейков",
    "espionnage": r"\bspy\b|spies|espionage|spying|charged with (?:spying|treason)|GRU (?:agent|officer|unit)|"
                  r"FSB (?:agent|officer)|intelligence (?:officer|agent)s? (?:expelled|arrested)|"
                  r"(?:work|cooperat|collaborat)\w* (?:with|for) (?:the )?Russian (?:state media|intelligence|"
                  r"special services|secret services|security services)|шпигун|шпион",
    "flotte fantôme": r"shadow fleet|dark fleet|sanctioned tanker|Eagle S|тіньов\w+ флот|теневого флота",
    "frontière / migrants": r"instrumentali[sz]|weaponi[sz](?:ed|ing) migra|migrants? (?:pushed|crossing) .{0,30}Belarus|"
                            r"border (?:provocation|incident) .{0,30}(?:Belarus|Russia)",
}
_CAT_RE = {k: re.compile(v, re.I) for k, v in CATEGORIES.items()}

# Pays européens suivis (hors Ukraine et Russie) : iso2 -> (nom FR, motifs EN/FR/UA/RU, centre lon/lat)
COUNTRIES: dict[str, tuple[str, str, tuple[float, float]]] = {
    "PL": ("Pologne", r"Poland|Polish|Warsaw|Pologne|Польщ|Польш|Польськ|Польск", (19.4, 52.1)),
    "LT": ("Lituanie", r"Lithuania|Vilnius|Lituanie|Литв|Литовськ|Литовск", (23.9, 55.3)),
    "LV": ("Lettonie", r"Latvia|Riga\b|Lettonie|Латві|Латви", (24.6, 56.9)),
    "EE": ("Estonie", r"Estonia|Tallinn|Estonie|Естоні|Эстони|Естонськ|Эстонск", (25.0, 58.7)),
    "FI": ("Finlande", r"Finland|Finnish|Helsinki|Finlande|Фінлянд|Финлянд", (25.7, 62.5)),
    "SE": ("Suède", r"Sweden|Swedish|Stockholm|Suède|Швеці|Швеци", (15.5, 60.5)),
    "NO": ("Norvège", r"Norway|Norwegian|Oslo|Norvège|Норвег", (9.5, 61.0)),
    "DK": ("Danemark", r"Denmark|Danish|Copenhagen|Danemark|Дані|Дани", (9.5, 56.0)),
    "DE": ("Allemagne", r"Germany|German\b|Berlin|Munich|Allemagne|Німеччин|Германи|Німецьк|Немецк", (10.4, 51.2)),
    "FR": ("France", r"France|French|Paris\b|Франці|Франци|Французьк|Французск", (2.4, 46.6)),
    "GB": ("Royaume-Uni", r"Britain|British|\bUK\b|United Kingdom|London|Royaume-Uni|Британі|Британи", (-1.9, 52.5)),
    "NL": ("Pays-Bas", r"Netherlands|Dutch|Amsterdam|Pays-Bas|Нідерланд|Нидерланд", (5.3, 52.2)),
    "BE": ("Belgique", r"Belgium|Belgian|Brussels|Belgique|Бельгі", (4.5, 50.6)),
    "CZ": ("Tchéquie", r"Czech|Prague|Tchèque|Чехі|Чехи", (15.3, 49.8)),
    "SK": ("Slovaquie", r"Slovakia|Slovak|Bratislava|Словаччин|Словаки", (19.5, 48.7)),
    "HU": ("Hongrie", r"Hungary|Hungarian|Budapest|Hongrie|Угорщин|Венгри", (19.4, 47.2)),
    "RO": ("Roumanie", r"Romania|Romanian|Bucharest|Roumanie|Румуні|Румыни", (24.9, 45.9)),
    "MD": ("Moldavie", r"Moldova|Moldovan|Chișinău|Chisinau|Moldavie|Молдов", (28.4, 47.2)),
    "BG": ("Bulgarie", r"Bulgaria|Bulgarian|Sofia\b|Bulgarie|Болгар", (25.5, 42.7)),
    "IT": ("Italie", r"Italy|Italian|Rome\b|Italie|Італі|Итали", (12.5, 42.8)),
    "ES": ("Espagne", r"Spain|Spanish|Madrid|Espagne|Іспані|Испани", (-3.7, 40.4)),
    "AT": ("Autriche", r"Austria|Austrian|Vienna|Autriche|Австрі|Австри", (14.5, 47.5)),
    "IE": ("Irlande", r"Ireland|Irish|Dublin|Irlande|Ірланд|Ирланд", (-8.0, 53.4)),
    "GE": ("Géorgie", r"Georgia(?!n? \(US)|Tbilisi|Géorgie|Грузі|Грузи", (43.4, 42.3)),
    "BY": ("Biélorussie", r"Belarus|Minsk|Lukashenko|Biélorussie|Білорус|Беларус", (28.0, 53.7)),
}
_COUNTRY_RE = {k: re.compile(v[1]) for k, v in COUNTRIES.items()}

# --- Signal d'événement : quelque chose s'est produit (titre ou 1re phrase du résumé) ---
EVENT = re.compile("|".join([
    # EN
    r"\b(?:arrest(?:ed|s)?|detain(?:ed|s)?|charg(?:ed|es)|indict(?:ed|ment)|convict(?:ed|ion)|sentenced|jailed|expel(?:led|s)|"
    r"deport(?:ed|s)|detect(?:ed|s)?|spotted|sighted|shot down|downed|intercepted|crash(?:ed|es)|damag(?:ed|es)|"
    r"sever(?:ed|s)|cut|cuts|ruptured|closed|closes|shut(?:s| down)?|suspend(?:ed|s)|halt(?:ed|s)|disrupt(?:ed|s|ion)|"
    r"outages?|attack(?:ed|s)?|explosions?|blasts?|explod(?:ed|es)|fires?|blaze|arson|burn(?:ed|t)|hack(?:ed|s)|"
    r"breach(?:ed|es)?|leak(?:ed|s)?|jammed|spoofed|raid(?:ed|s)?|seiz(?:ed|es)|boarded|discovered|uncovered|foiled|"
    r"thwarted|dismantled|incidents?|violat(?:ed|es|ion)|intrusions?|incursions?|evacuat(?:ed|ion)|"
    r"knock(?:ed|s) offline|taken? (?:down|offline)|circulat(?:ed|ing)|deepfake|forged|fabricated)\b",
    r"\bfake (?:transcript|video|recording|call|conversation|letter|document|website|account)s?\b",
    r"\bcyber-?attacks? (?:on|against|hit|targeting)|hit by (?:a )?cyber",
    # FR
    r"\b(?:arrêtée?s?|interpellée?s?|inculpée?s?|mise? en examen|condamnée?s?|détectée?s?|repérée?s?|abattue?s?|"
    r"endommagée?s?|sectionnée?s?|coupée?s?|fermée?s?|suspendue?s?|attaquée?s?|explosion|incendie|expulsée?s?|"
    r"piratée?s?|divulguée?s?|perturbée?s?|brouillée?s?|saisie?s?|déjouée?s?|démantelée?s?)\b",
    # UA
    r"затрима\w*|заарешт\w*|повідомили? про підозру|засуд\w*|виявил\w*|помітил\w*|зафіксува\w*|збил\w*|збито|"
    r"пошкод\w*|перерізал\w*|закрил\w*|призупин\w*|атакува\w*|вибух\w*|пожеж\w*|підпал\w*|вислал\w*|видвор\w*|"
    r"зламал\w*|витік|глушил\w*|порушил\w*",
    # RU
    r"задерж\w*|арестова\w*|обвин\w*|осужд\w*|обнаруж\w*|замечен\w*|сбит\w*|сбил\w*|поврежд\w*|перерез\w*|закрыл\w*|"
    r"приостанов\w*|атакова\w*|взрыв\w*|пожар\w*|поджог\w*|высла\w*|взлома\w*|утечк\w*|глушил\w*|нарушил\w*",
]), re.I)

# --- Marqueurs de commentaire, analyse, débat, projet (cherchés dans le TITRE seulement) ---
NOT_EVENT = re.compile("|".join([
    r"\b(?:opinion|analysis|podcast|interview|explainer|explained|debates?|debated|commentary|column|op-ed|editorial|"
    r"Q&A|newsletter|calls? for|urg(?:e|es|ed)|demand(?:s|ed)?|could|should|would|might|plans? to|pledg\w*|agree\w*|"
    r"vow\w*|consider\w*|propos\w*|bill|conference|summit|anniversary|how to|why|what we know|lessons)\b",
    r"^(?:How|Why|What|Who|Is|Are|Can|Will|Should|Could)\b",  # titre interrogatif ou explicatif
    r"\?\s*$",
    r"\b(?:tribune|analyse|entretien|débat|décryptage|éditorial|appelle à|exige\w*|pourrait|devrait|pourquoi)\b",
    r"вимага\w*|заклика\w*|аналіз\w*|інтерв|подкаст|дебат\w*|обговор\w*|\bможе\b|можуть|пропону\w*|колонка|думка",
    r"требу\w*|призыва\w*|анализ\w*|интервью|подкаст|дебат\w*|обсужд\w*|\bможет\b|могут|предлага\w*|мнение|колонка",
]), re.I)
_BYLINE = re.compile(r"^[A-ZÀ-Þ][a-zà-ÿ'’-]+ [A-ZÀ-Þ][a-zà-ÿ'’-]+: ")  # tribune signée « Prénom Nom: … » (ERR…)

# --- Attribution ---
_RU = (r"(?:Russia\w*|Russian\w*|Belarus\w*|Moscow\w*|Kremlin\w*|Lukashenko|GRU|FSB|SVR|Russie|russes?|Moscou|"
       r"Біл[оа]рус\w*|рф|РФ|Росі\w*|Росси\w*|Кремл\w*|Белорус\w*)")
_STATES = "|".join(re.sub(r"\W.*", "", v[1]) for k, v in COUNTRIES.items() if k != "BY")  # Poland|Lithuania|…
_AUTH = (r"(?:government|ministry|minister|police|prosecutors?|investigators|intelligence(?: service| agency)?|"
         r"security service|counter-?intelligence|authorities|officials|president|prime minister|chancellor|"
         r"Downing Street|Élysée|Elysee|ABW|KAPO|SUPO|MI5|BfV|DGSI|AIVD|Säpo|"
         rf"{_STATES}|UK|London|Paris|Berlin|Warsaw|Vilnius|Riga|Tallinn|Helsinki|Stockholm|Oslo|Copenhagen|"
         r"уряд\w*|поліці\w*|прокурат\w*|СБУ|правительств\w*|полици\w*|прокуратур\w*|gouvernement|parquet|ministère)")
OFFICIAL = re.compile("|".join([
    rf"\b{_AUTH}\b[^.;]{{0,60}}?\b(?:blam\w*|accus\w*|attribut\w*|point\w* (?:the )?finger|h[eo]ld\w* responsible)"
    rf"[^.;]{{0,60}}?\b{_RU}",
    rf"\b{_AUTH}\b[^.;]{{0,40}}?\b(?:say|says|said|confirm\w*)\s+(?:that\s+)?(?:the\s+)?{_RU}",
    rf"\b(?:on (?:the )?orders? of|on behalf of|at the behest of|working for|spying for|acting for|recruited by|"
    rf"commissioned by|tasked by)\s+(?:the\s+)?{_RU}",
    r"\b(?:GRU|FSB|SVR|Unit 29155)\b",
    r"official (?:joint )?statement[^.;]{0,80}Kremlin",
    r"pour le compte (?:des services |du renseignement )?(?:russes?|de la Russie)|accus\w* (?:la Russie|Moscou)|"
    r"attribu\w* à (?:la Russie|Moscou)",
    r"на замовлення (?:рф|росі\w*)|на користь (?:рф|росі\w*)|за завданням (?:російськ\w* )?спецслужб|ГРУ|ФСБ|"
    r"по заданию (?:российск\w* )?спецслужб|в пользу (?:РФ|России)",
]), re.I)
SUSPECTED = re.compile("|".join([
    rf"\b(?:suspect\w*|believed|likely|probabl\w*|possibl\w*|alleged\w*|presumed|reportedly|linked to|ties to|tied to|"
    rf"connected to|traced to|behind)\b[^.;]{{0,60}}?\b{_RU}",
    rf"\b{_RU}[^.;]{{0,30}}?\b(?:suspected|believed|likely|alleged)\b",
    r"pro-?(?:Russian|Kremlin)|(?:Russia|Russian|Kremlin|Moscow)-(?:linked|backed|affiliated|aligned)|Russian-speaking",
    r"soupçonn\w*[^.;]{0,60}(?:Russie|russes?)|pro-?russes?",
    r"підозр\w*[^.;]{0,60}(?:рф|росі\w*)|проросійськ\w*|подозрева\w*[^.;]{0,60}росси\w*|пророссийск\w*",
]), re.I)
LEVELS = ("attribuée officiellement", "soupçonnée", "non attribuée")
LEVEL_HELP = {
    "attribuée officiellement": "Une autorité (gouvernement, police, parquet, renseignement) est rapportée comme "
                                "accusant la Russie ou la Biélorussie, ou les faits sont décrits comme commis pour le "
                                "compte de services russes. C'est une accusation officielle, pas une preuve publique.",
    "soupçonnée": "La Russie est citée dans un contexte de soupçon (« suspecté », « probablement », « lié à », "
                  "« prorusse ») sans accusation officielle rapportée.",
    "non attribuée": "Aucune attribution repérée dans les articles, même si la Russie y est mentionnée.",
}
ORIGIN_RANK = {"manual": 0, "specialist": 1, "general": 2}


def categories_in(text: str) -> list[str]:
    return [k for k, rx in _CAT_RE.items() if rx.search(text)]


def countries_in(text: str) -> list[str]:
    return [k for k, rx in _COUNTRY_RE.items() if rx.search(text)]


def _sentences(text: str) -> list[str]:
    return re.split(r"(?<=[.!?])\s", text.strip())


def _near_categories(text: str) -> list[str]:
    """Contexte de chaque mention de catégorie : même phrase, à NEAR caractères au plus."""
    return [sent[max(0, m.start() - NEAR):m.end() + NEAR]
            for sent in _sentences(text) for rx in _CAT_RE.values() for m in rx.finditer(sent)]


def _first_sentence(text: str) -> str:
    return _sentences(text)[0][:300]


def is_event(title: str, text: str) -> bool:
    """Un fait qui s'est produit : signal d'événement (titre ou 1re phrase) et aucun marqueur de commentaire (titre)."""
    if NOT_EVENT.search(title) or _BYLINE.search(title):
        return False
    return bool(EVENT.search(title) or EVENT.search(_first_sentence(text)))


def attribution(text: str) -> str:
    if OFFICIAL.search(text):
        return LEVELS[0]
    if SUSPECTED.search(text):
        return LEVELS[1]
    return LEVELS[2]


def classify(title: str, text: str) -> dict[str, Any] | None:
    """Catégories, pays ciblés et attribution d'un article ; None s'il ne décrit pas un incident hybride en Europe."""
    blob = f"{title}\n{text}"
    cats = categories_in(blob)
    if not cats:
        return None
    countries = countries_in(title)
    if not countries:
        countries = countries_in(text)
        if len(countries) > 4:  # liste de participants (réunion, déclaration commune) : pas un incident localisé
            return None
    if not categories_in(title):  # catégorie dans le résumé seulement : le lieu est celui de la mention
        place = [c for c in countries_in(" ".join(_near_categories(text))) if c != "BY"]
        if place:
            countries = [c for c in countries if c in place]  # vide = réaction d'un autre pays à un fait ailleurs
    countries = [c for c in countries if c != "BY"] or countries  # la Biélorussie seule = acteur, pas cible
    if not countries or not is_event(title, text):
        return None
    return {"categories": cats, "countries": countries, "attribution": attribution(blob)}


# --- Regroupement ---
_STOP = set("""the and for with from into over after amid about against than that this then there their they them
were was been being has have had will would can could said says say new more most also its not but are who what when
where which while two three one first last week day days year years per via les des une pour par sur dans avec aux est
son ses qui que pas plus après selon contre entre russia russian russians kremlin moscow""".split())
_GENERIC_PROPER = set("""nato europe european eu baltic ukraine ukrainian president minister prime ministry police army
navy government foreign defence defense interior sea north south east west prosecutors prosecutor court parliament
intelligence security authorities officials media state national public""".split())


def _norm(word: str) -> str:
    w = unicodedata.normalize("NFKD", word.lower())
    return "".join(ch for ch in w if not unicodedata.combining(ch))


def _is_country_word(word: str) -> bool:
    return any(rx.search(word) for rx in _COUNTRY_RE.values())


def title_tokens(title: str) -> set[str]:
    """Mots normalisés du titre, hors mots vides et noms de pays (le pays commun est déjà exigé)."""
    return {_norm(w) for w in re.findall(r"\w+", title)
            if len(w) >= 3 and not w.isdigit() and _norm(w) not in _STOP and not _is_country_word(w)}


def proper_nouns(title: str) -> set[str]:
    """Noms propres distinctifs : mots à majuscule hors début de titre, ni pays ni Russie, ni mots génériques."""
    out = set()
    for m in re.finditer(r"\b[A-ZÀ-ÞА-ЯІЇЄҐ][\w]{3,}", title):
        if m.start() == 0:
            continue
        w = m.group(0)
        if _is_country_word(w) or re.fullmatch(_RU, w, re.I):
            continue
        n = _norm(w)
        if n not in _GENERIC_PROPER and n not in _STOP:
            out.add(n)
    return out


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _day(m: dict[str, Any]) -> date:
    return date.fromisoformat(m["date"][:10])


def same_incident(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if abs((_day(a) - _day(b)).days) > CLUSTER_DAYS:
        return False
    if not set(a["categories"]) & set(b["categories"]) or not set(a["countries"]) & set(b["countries"]):
        return False
    return (jaccard(title_tokens(a["title"]), title_tokens(b["title"])) >= JACCARD_MIN
            or bool(proper_nouns(a["title"]) & proper_nouns(b["title"])))


def _member_key(m: dict[str, Any]) -> tuple[Any, ...]:
    return (ORIGIN_RANK[m["origin"]], m["date"], m["id"])


def cluster(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Membres classés -> incidents (lien simple, indépendant de l'ordre d'entrée), du plus récent au plus ancien."""
    ms = sorted(members, key=lambda m: (m["date"], m["id"]))
    parent = list(range(len(ms)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(ms)):
        for j in range(i + 1, len(ms)):
            if same_incident(ms[i], ms[j]):
                parent[find(j)] = find(i)
    groups: dict[int, list[dict[str, Any]]] = {}
    for i, m in enumerate(ms):
        groups.setdefault(find(i), []).append(m)
    incidents = [_incident(g) for g in groups.values()]
    return sorted(incidents, key=lambda i: (i["date"], i["id"]), reverse=True)


def _incident(group: list[dict[str, Any]]) -> dict[str, Any]:
    earliest = min(group, key=lambda m: (m["date"], m["id"]))
    lead = min(group, key=_member_key)
    best = min(group, key=lambda m: (LEVELS.index(m["attribution"]), *_member_key(m)))
    cats = {c for m in group for c in m["categories"]}
    countries = {c for m in group for c in m["countries"]}
    sources = [{k: m[k] for k in SOURCE_KEYS + ("attribution",)} for m in sorted(group, key=_member_key)]
    by = None if best["attribution"] == LEVELS[2] else {"name": best["name"], "declared_by": best["declared_by"]}
    return {
        "id": earliest["id"], "date": earliest["date"], "title": lead["title"], "summary": lead["summary"],
        "url": lead["url"],
        "categories": [c for c in CATEGORIES if c in cats] + sorted(cats - set(CATEGORIES)),
        "countries": [c for c in COUNTRIES if c in countries] + sorted(countries - set(COUNTRIES)),
        "attribution": best["attribution"], "attribution_by": by,
        "n_sources": len(group), "sources": sources,
    }


SOURCE_KEYS = ("id", "name", "url", "date", "declared_by", "origin", "title", "summary")


def _raw(raw: dict[str, Any], name: str, declared_by: str, origin: str) -> dict[str, Any]:
    return {"id": item_id(raw["url"]), "date": raw["date"], "title": raw["title"],
            "summary": (raw.get("summary") or "")[:400], "url": raw["url"], "name": name, "declared_by": declared_by,
            "origin": origin}


def _manual_attribution(value: str | None) -> str:
    if value in LEVELS:
        return value
    if value == "Russie évoquée":  # ancien libellé (v1)
        return LEVELS[1]
    log.warning("attribution manuelle inconnue %r : « non attribuée »", value)
    return LEVELS[2]


def _previous_members(prev: dict[str, Any]) -> list[dict[str, Any]]:
    """Articles automatiques déjà publiés (v2 : sources des incidents ; v1 : items), reclassés à chaque exécution."""
    if prev.get("version") == VERSION:
        return [{k: s[k] for k in SOURCE_KEYS}
                for inc in prev.get("incidents", []) for s in inc["sources"] if s["origin"] != "manual"]
    return [{"id": i["id"], "date": i["date"], "title": i["title"], "summary": i.get("summary", ""), "url": i["url"],
             "name": i["source"]["name"], "declared_by": i["declared_by"], "origin": "general"}
            for i in prev.get("items", []) if i.get("origin") == "auto"]


def build(raw_members: list[dict[str, Any]], manual: list[dict[str, Any]], cutoff: str) -> list[dict[str, Any]]:
    """Fonction pure : articles bruts automatiques + saisies manuelles -> incidents."""
    manual_ids = {m["id"] for m in manual}
    by_id: dict[str, dict[str, Any]] = {}
    for m in sorted(raw_members, key=lambda m: (ORIGIN_RANK[m["origin"]], m["id"])):
        by_id.setdefault(m["id"], m)  # même URL vue par deux canaux : on garde l'origine la plus prioritaire
    members = [m for m in manual if m["date"] >= cutoff]
    for m in by_id.values():
        if m["id"] not in manual_ids and m["date"] >= cutoff and (cls := classify(m["title"], m["summary"])):
            members.append({**m, **cls})
    return cluster(members)


def _manual(path: Path) -> list[dict[str, Any]]:
    entries = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("items") or [] if path.exists() else []
    return [{"id": item_id(m["url"]), "date": f"{m['date']}T00:00:00+00:00", "title": m["title"],
             "summary": m.get("summary", ""), "url": m["url"], "name": m["source"]["name"],
             "declared_by": m.get("declared_by", "independent"), "origin": "manual",
             "categories": m["categories"], "countries": m["countries"],
             "attribution": _manual_attribution(m.get("attribution"))} for m in entries]


class HybridCollector:
    name = "hybrid"
    data_date: str | None = None

    def collect(self, ctx: Context) -> list[Path]:
        path = ctx.data_dir / "hybrid" / "incidents.json"
        prev = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        raw = _previous_members(prev)
        errors: dict[str, str] = {}
        for key, src in ctx.sources.items():
            if src.get("kind") != "hybrid":
                continue
            try:
                raw += [_raw(r, src["name"], src["declared_by"], "specialist")
                        for r in parse_feed(ctx.fetch(src["urls"]["feed"]), src["hosts"])]
            except Exception as exc:  # une source en panne ne bloque pas les autres
                log.warning("source hybride %s en échec : %s", key, exc)
                errors[key] = f"{type(exc).__name__}: {exc}"[:200]
        for rel, text_key in (("osint/feed.json", "text"), ("geopolitics/feed.json", "summary")):
            p = ctx.data_dir / rel
            for it in (json.loads(p.read_text(encoding="utf-8")).get("items", []) if p.exists() else []):
                summary = it.get(text_key, "")
                raw.append(_raw({**it, "summary": summary}, it["source"]["name"], it["declared_by"], "general"))

        cutoff = (datetime.combine(ctx.today, datetime.min.time(), UTC) - timedelta(days=RETENTION_DAYS)).isoformat()
        incidents = build(raw, _manual(ctx.data_dir / "hybrid" / "incidents.yaml"), cutoff)
        self.data_date = max((i["date"] for i in incidents), default=None)
        self.data_date = self.data_date[:10] if self.data_date else None
        write_json_atomic(path, {
            "version": VERSION, "updated": ctx.today.isoformat(), "source_errors": errors,
            "categories": list(CATEGORIES),
            "countries": {k: {"name": v[0], "lon": v[2][0], "lat": v[2][1]} for k, v in COUNTRIES.items()},
            "attribution_levels": [{"level": k, "help": LEVEL_HELP[k]} for k in LEVELS],
            "incidents": incidents})
        return [path]
