import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from pipeline.collectors.geopolitics import parse_feed
from pipeline.collectors.hybrid import (
    LEVELS,
    HybridCollector,
    attribution,
    build,
    categories_in,
    classify,
    cluster,
    countries_in,
    is_event,
    jaccard,
    title_tokens,
)
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))
OFFICIAL, SUSPECTED, NONE = LEVELS
CUTOFF = "2025-12-01"

# Faux positif réel de la v1 (DeepState, 4 décembre 2026) : un débat parlementaire allemand, pas un incident.
GERMAN_DEBATE_TITLE = "Німецькі соціал-демократи вимагають від глави МВС дозволити огляд танкерів «тіньового флоту» рф"
GERMAN_DEBATE_TEXT = ("Фракція СДПН, яка входить до урядової коаліції Німеччини, тисне на міністра внутрішніх справ "
                      "Александра Добріндта, аби той розблокував зупинку та огляд підозрілих російських суден, "
                      "повідомляє Der Spiegel.")


# --- filtre « événement » ---

@pytest.mark.parametrize("title,text,cat,country", [
    ("Polish public health institute restricts IT access after cyber incident",
     "A November 30 incident forced the Poland's National Public Health Institute to take down connections.", "cyber", "PL"),
    ("Drones spotted over Copenhagen airport, flights suspended", "", "drones / espace aérien", "DK"),
    ("Finland detains tanker after Estlink 2 power cable damaged", "", "câbles / infrastructures", "FI"),
    ("Lithuania closes border crossings after balloons from Belarus violate airspace", "", "drones / espace aérien", "LT"),
    ("Man arrested in Germany on suspicion of spying for Russia", "", "espionnage", "DE"),
    ("Sabotage : deux hommes interpellés en France après l'incendie d'un poste électrique", "", "sabotage", "FR"),
    ("У Польщі затримали підозрюваних у диверсії на залізниці", "", "sabotage", "PL"),
])
def test_events_are_kept(title, text, cat, country):
    c = classify(title, text)
    assert c is not None, title
    assert cat in c["categories"] and country in c["countries"]


@pytest.mark.parametrize("title,text", [
    (GERMAN_DEBATE_TITLE, GERMAN_DEBATE_TEXT),  # régression : débat sur la flotte fantôme en Allemagne
    ("German lawmakers debate inspections of shadow fleet tankers in the Baltic", ""),
    ("Opinion: Europe must wake up to Russian sabotage after Poland rail blast", ""),
    ("Why Russia keeps targeting German railways with sabotage", ""),
    ("How to protect undersea cables in the Baltic from damage, Finland explained", ""),
    ("Lithuania urges EU to act after shadow fleet tankers spotted", ""),
    ("Poland could face more cyberattacks after hospital hacked, minister warns", ""),
    ("Baltic states and France agree to boost cooperation against hybrid threats",
     "Estonia, Latvia, Lithuania and France have pledged closer cooperation against hostile hybrid threats, "
     "including sabotage, cyberattacks and disinformation."),
    ("Ministerial Conference on Combatting the Shadow Fleet and the Circumvention of Sanctions",
     "Joint UK-France Co-Chairs' statement with Estonia, Germany, Poland."),
    ("Podcast: inside the shadow fleet that sails past Denmark", ""),
    ("Mariann Proos: Russian disinformation in Estonia needs a scientific answer", ""),
    ("Sweden's shadow fleet strategy: what we know", ""),
    ("Is Russia behind the drone sightings over Danish airports?", ""),
])
def test_debates_and_analysis_are_rejected(title, text):
    assert categories_in(f"{title}\n{text}")  # le sujet est bien hybride…
    assert countries_in(f"{title}\n{text}")  # …et européen…
    assert classify(title, text) is None  # …mais ce n'est pas un incident


# --- régressions issues des flux nationaux (LRT, Yle ; 5 décembre 2026) ---

def test_airspace_entered_is_a_drone_incident():  # LRT, 27 novembre : manqué faute de « violated »
    c = classify("Latvia, Estonia issue drone warnings overnight amid reported attacks near St Petersburg",
                 "Latvia scrambled NATO fighter jets and deployed an interceptor drone after an unidentified unmanned "
                 "aircraft briefly entered its airspace near the eastern border with Russia overnight.")
    assert c is not None and c["categories"] == ["drones / espace aérien"] and "LV" in c["countries"]
    assert categories_in("A Russian drone breached Polish airspace") == ["drones / espace aérien"]


def test_working_for_russian_services_is_espionage():  # LRT, 25 novembre : ni « spy » ni « espionage »
    c = classify("Five detained in Lithuania over suspected cooperation with Russian state media",
                 "Five people have been detained on suspicion of working against Lithuania in exchange for payment "
                 "and cooperating with Russian state media, the Prosecutor General's Office said Wednesday.")
    assert c is not None and c["categories"] == ["espionnage"] and c["countries"] == ["LT"]
    assert categories_in("Man held in Germany on suspicion of working for Russian intelligence") == ["espionnage"]
    assert categories_in("Russian state media claims Lithuania plans blockade") == []  # citer les médias ne suffit pas


def test_category_only_in_summary_is_located_where_it_is_mentioned():
    # LRT, 26 novembre : réaction lituanienne au sabotage déjoué en Estonie, pas un incident en Lituanie
    assert classify("Lithuania sees no need to close Russian border, new border guard chief says",
                    "Lithuania currently sees no reason to close its border crossing points with Russia, the country's "
                    "newly appointed border guard chief Donatas Škarnulis said Wednesday, following Estonia's decision "
                    "to shut its crossings with Russia from December over a suspected sabotage plot linked to Russian "
                    "military intelligence.") is None
    # LRT, 4 décembre : le faux verbatim vise Paris et Londres ; doublon mal localisé de l'incident FR/GB
    assert classify("Lithuania calms fears as Russia accuses Europe of plotting Kaliningrad ‘blockade’",
                    "A disinformation campaign is gaining momentum in Russia, centred on a fabricated transcript of a "
                    "conversation between French President Emmanuel Macron and UK Prime Minister Andy Burnham.") is None
    # LRT, 1er décembre : le titre nomme les deux pays, le sabotage est situé en Estonie
    c = classify("Lithuania unlikely to become main transit route after Estonia closes Russian border",
                 "Estonia closed its border with Russia for six months on Monday evening following an alleged "
                 "Russian-organised attempt to sabotage a drone factory. The move may redirect travel flows across the "
                 "region, although Lithuania's foreign minister does not believe his country to become a major route.")
    assert c is not None and c["countries"] == ["EE"]
    # la Biélorussie citée comme origine ne déplace pas l'incident
    c = classify("Lithuania closes border crossings", "Smuggling balloons from Belarus entered the airspace overnight.")
    assert c is not None and c["countries"] == ["LT"]


def test_topic_without_event_is_rejected():
    assert not is_event("Shadow fleet tankers in the Baltic Sea", "Tankers sail under flags of convenience.")
    assert is_event("Shadow fleet tanker", "Finnish police boarded the vessel on Thursday.")  # 1re phrase du résumé
    assert classify("Russian drones hit Kharkiv", "") is None  # pas de pays européen ciblé
    many = "Poland, Latvia, Estonia, Germany, France and Romania said a cable was damaged"
    assert classify("Cable damaged", many) is None  # liste de pays : pas un incident localisé


# --- attribution ---

@pytest.mark.parametrize("text,level", [
    ("Poland charges two men over railway sabotage. Prosecutors say the explosive device was planted on orders of "
     "Russian intelligence.", OFFICIAL),
    ("Germany blames Russia for cyberattack on air traffic control", OFFICIAL),
    ("Police said the suspect was working for Russian intelligence", OFFICIAL),
    ("Man arrested in Lithuania for spying on behalf of the GRU", OFFICIAL),
    ("Le parquet accuse la Russie d'avoir commandité l'incendie", OFFICIAL),
    ("France and Britain say Russia’s fake transcript marks ‘a new low for the Kremlin’", OFFICIAL),
    ("Undersea cable damaged in the Baltic; Russian sabotage suspected", SUSPECTED),
    ("Pro-Russian hackers claim DDoS attack on Danish ministries", SUSPECTED),
    ("Finland detains tanker believed to be part of Russia's shadow fleet", SUSPECTED),
    ("Investigators are examining whether the fire is linked to Russia", SUSPECTED),
    ("Drones spotted over Copenhagen airport. Russia denies involvement.", NONE),
    ("Polish hospital hacked; Russia's war in Ukraine continues", NONE),
    ("Cable damaged near Gotland", NONE),
])
def test_attribution_levels(text, level):
    assert attribution(text) == level


# --- regroupement ---

def _m(i, day, title, cats=("sabotage",), countries=("PL",), origin="general", att=NONE, name="Src"):
    return {"id": f"id{i}", "date": f"2026-11-{day:02d}T10:00:00+00:00", "title": title, "summary": "",
            "url": f"https://example.org/{i}", "name": name, "declared_by": "independent", "origin": origin,
            "categories": list(cats), "countries": list(countries), "attribution": att}


def test_cluster_merges_same_incident_across_outlets():
    a = _m(1, 20, "Railway sabotage on Warsaw-Lublin line: two men charged", att=SUSPECTED, name="OSINT")
    b = _m(2, 21, "Poland charges two men over railway sabotage on Lublin line", origin="specialist",
           att=OFFICIAL, name="Notes from Poland")
    c = _m(3, 23, "Polish prosecutors: Lublin railway sabotage ordered by Russia", name="Autre")
    d = _m(4, 22, "Arson attack on Warsaw shopping centre", cats=("sabotage",), name="Autre")  # autre fait
    incs = cluster([a, b, c, d])
    assert len(incs) == 2
    rail = next(i for i in incs if i["n_sources"] == 3)
    assert rail["id"] == "id1" and rail["date"].startswith("2026-11-20")  # le plus ancien
    assert rail["title"] == b["title"]  # source spécialisée prioritaire sur le fil général
    assert rail["attribution"] == OFFICIAL and rail["attribution_by"]["name"] == "Notes from Poland"
    assert [s["name"] for s in rail["sources"]] == ["Notes from Poland", "OSINT", "Autre"]
    assert {"name", "url", "date", "declared_by"} <= set(rail["sources"][0])


def test_cluster_keeps_distinct_incidents_apart():
    base = _m(1, 10, "Cyberattack hits Polish hospital in Krakow", cats=("cyber",))
    other_target = _m(2, 11, "Polish water utility in Gdansk hit by cyberattack", cats=("cyber",))
    too_late = _m(3, 18, "Cyberattack hits Polish hospital in Krakow again", cats=("cyber",))
    other_country = _m(4, 10, "Cyberattack hits hospital in Krakow and Brno", cats=("cyber",), countries=("CZ",))
    other_cat = _m(5, 10, "Drone over Polish hospital in Krakow", cats=("drones / espace aérien",))
    assert len(cluster([base, other_target, too_late, other_country, other_cat])) == 5
    assert jaccard(title_tokens(base["title"]), title_tokens(other_target["title"])) < 0.25


def test_cluster_by_shared_proper_noun_and_order_independence():
    a = _m(1, 2, "A fake transcript had Macron and Burnham plotting to blockade Kaliningrad", cats=("désinformation",),
           countries=("FR", "GB"))
    b = _m(2, 2, "France and Britain say Russia’s fake transcript of a call between Macron and Burnham marks a new low",
           cats=("désinformation",), countries=("FR", "GB"))
    c = _m(3, 3, "Hoax about Kaliningrad spreads on Telegram", cats=("désinformation",), countries=("GB",))
    one = cluster([a, b, c])
    assert len(one) == 1 and one[0]["n_sources"] == 3
    assert cluster([c, b, a]) == one


def test_manual_entry_keeps_its_attribution_and_title():
    auto = {"id": "x1", "date": "2026-11-20T08:00:00+00:00", "url": "https://example.org/x1", "name": "OSINT",
            "title": "Drones spotted over Danish airport in Aalborg, flights suspended", "summary": "", "declared_by": "UA",
            "origin": "general"}
    manual = _m(9, 20, "Survol de drones au-dessus de l'aéroport d'Aalborg", cats=("drones / espace aérien",),
                countries=("DK",), origin="manual", att=OFFICIAL, name="Ministère danois")
    incs = build([auto], [manual], CUTOFF)
    assert len(incs) == 1 and incs[0]["n_sources"] == 2
    assert incs[0]["title"] == manual["title"] and incs[0]["attribution"] == OFFICIAL


# --- flux réels (échantillons du 5 décembre 2026) ---

FEEDS = ("therecord", "euvsdisinfo", "notesfrompoland", "err", "lrt", "yle")


@pytest.mark.parametrize("key,n", [("therecord", 5), ("euvsdisinfo", 10), ("notesfrompoland", 12), ("err", 50),
                                   ("lrt", 25), ("yle", 9)])
def test_real_feed_fixtures_parse(key, n):
    src = SOURCES[f"hybrid_{key}"]
    items = parse_feed((FIX / f"hybrid_{key}.xml").read_bytes(), src["hosts"])
    assert len(items) == n
    assert all(i["url"].startswith("https://") and i["title"] and i["date"] for i in items)


def _fetch_fixtures(url):
    for key in FEEDS:
        if url == SOURCES[f"hybrid_{key}"]["urls"]["feed"]:
            return (FIX / f"hybrid_{key}.xml").read_bytes()
    raise RuntimeError("hors ligne")


def _run(tmp_path, fetch=_fetch_fixtures, today=date(2026, 12, 5)):
    paths = HybridCollector().collect(Context(data_dir=tmp_path, today=today, sources=SOURCES, fetch=fetch))
    return json.loads(paths[0].read_text(encoding="utf-8"))


def test_national_feed_fixtures_are_english_and_link_to_their_site():
    lrt = parse_feed((FIX / "hybrid_lrt.xml").read_bytes(), SOURCES["hybrid_lrt"]["hosts"])
    assert all(i["url"].startswith("https://www.lrt.lt/en/news-in-english/") for i in lrt)
    assert lrt[0]["title"] == "Why are press freedom advocates raising the alarm In Ukraine?"  # espaces du flux ôtés
    assert lrt[0]["summary"].startswith("Unmarked cars")  # image HTML du résumé retirée
    yle = parse_feed((FIX / "hybrid_yle.xml").read_bytes(), SOURCES["hybrid_yle"]["hosts"])
    assert all(i["url"].startswith("https://yle.fi/a/") for i in yle)
    assert yle[0]["title"] == "This Week in Finland, 4 December 2026" and yle[0]["summary"]
    assert SOURCES["hybrid_lrt"]["declared_by"] == SOURCES["hybrid_yle"]["declared_by"] == "independent"


def test_real_feeds_yield_expected_incidents(tmp_path):
    out = _run(tmp_path)
    assert out["version"] == 2 and out["source_errors"] == {}
    assert [(i["countries"], i["title"]) for i in out["incidents"]] == [
        (["PL"], "Polish public health institute restricts IT access after cyber incident"),
        (["LT"], "Russian FSB officer sentenced in absentia to seven years in Lithuania for espionage"),
        (["EE"], "Lithuania unlikely to become main transit route after Estonia closes Russian border"),
        (["LV", "EE"], "Latvia, Estonia issue drone warnings overnight amid reported attacks near St Petersburg"),
        (["LT"], "Five detained in Lithuania over suspected cooperation with Russian state media"),
        (["LT"], "Lithuanian accused of spying for Russia, gathering intelligence on Ukraine aid"),
        (["LT"], "Lithuania plans joint investigation with three EU countries into Starlink arson attacks"),
        (["LT"], "Lithuanian officials deny country’s involvement in alleged Kaliningrad attacks"),
    ]
    assert all(s["name"].startswith("LRT English") for i in out["incidents"][1:] for s in i["sources"])
    inc = out["incidents"][0]
    assert inc["countries"] == ["PL"] and inc["categories"] == ["cyber"] and inc["attribution"] == NONE
    assert inc["sources"][0]["name"].startswith("The Record") and inc["sources"][0]["declared_by"] == "independent"
    assert validate_files(tmp_path, ["hybrid/incidents.json"]) == []


def test_collector_idempotent_and_reclusters_previous_incidents(tmp_path):
    (tmp_path / "osint").mkdir()
    first = _run(tmp_path)
    assert _run(tmp_path) == first  # deux exécutions identiques : même fichier, aucun doublon
    # le lendemain : le fil OSINT reprend le même incident, les flux spécialisés sont hors ligne
    (tmp_path / "osint" / "feed.json").write_text(json.dumps({"items": [{
        "id": "o1", "date": "2026-12-05T09:00:00+00:00", "url": "https://t.me/x/1", "declared_by": "UA",
        "source": {"name": "Canal", "url": "https://t.me/x"},
        "title": "Polish public health institute IT systems hit by cyber incident", "text": ""}]}))
    second = _run(tmp_path, fetch=lambda url: (_ for _ in ()).throw(RuntimeError("hors ligne")), today=date(2026, 12, 6))
    assert len(second["incidents"]) == len(first["incidents"])  # rien de perdu quand les flux sont hors ligne
    inc = second["incidents"][0]
    assert inc["id"] == first["incidents"][0]["id"] and inc["n_sources"] == 2
    assert inc["title"] == first["incidents"][0]["title"]  # la source spécialisée garde la main
    assert set(second["source_errors"]) == {f"hybrid_{k}" for k in FEEDS}
    assert _run(tmp_path, today=date(2026, 12, 6)) == {**second, "source_errors": {}}  # flux revenus : rien de neuf


def test_v1_file_is_migrated_and_false_positive_dropped(tmp_path):
    (tmp_path / "hybrid").mkdir()
    (tmp_path / "hybrid" / "incidents.json").write_text(json.dumps({"items": [{
        "id": "29add68105f8", "date": "2026-12-04T06:15:03+00:00", "title": GERMAN_DEBATE_TITLE,
        "summary": GERMAN_DEBATE_TEXT, "url": "https://t.me/DeepStateUA/24114",
        "source": {"name": "DeepState (Telegram)", "url": "https://t.me/DeepStateUA"}, "declared_by": "UA",
        "origin": "auto", "categories": ["flotte fantôme"], "countries": ["DE"], "attribution": "Russie évoquée"}]}))
    out = _run(tmp_path, fetch=lambda url: b"<rss><channel></channel></rss>")
    assert out["incidents"] == []


def test_collector_manual_entries_and_offline_sources(tmp_path):
    (tmp_path / "hybrid").mkdir()
    (tmp_path / "hybrid" / "incidents.yaml").write_text("""items:
  - {date: 2026-11-15, title: Cyberattaque contre un hôpital, url: "https://example.org/a",
     source: {name: Ex, url: "https://example.org"}, categories: [cyber], countries: [CZ], attribution: soupçonnée}
""", encoding="utf-8")
    feed = SOURCES["hybrid_notesfrompoland"]["urls"]["feed"]

    def fetch(url):
        if url == feed:
            return (FIX / "rss_hybrid.xml").read_bytes()
        raise RuntimeError("hors ligne")
    out = _run(tmp_path, fetch=fetch)
    titles = [i["title"] for i in out["incidents"]]
    assert len(titles) == 3 and "Warsaw opens new metro line" not in titles
    sab = next(i for i in out["incidents"] if "railway" in i["title"])
    assert sab["countries"] == ["PL"] and sab["categories"] == ["sabotage"] and sab["attribution"] == OFFICIAL
    man = next(i for i in out["incidents"] if i["sources"][0]["origin"] == "manual")
    assert man["attribution"] == SUSPECTED and man["n_sources"] == 1
    assert "hybrid_therecord" in out["source_errors"]
    assert validate_files(tmp_path, ["hybrid/incidents.json"]) == []
