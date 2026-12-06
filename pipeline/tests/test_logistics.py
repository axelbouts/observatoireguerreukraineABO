import json
from datetime import date
from pathlib import Path

import pytest

from pipeline.collectors.logistics import (
    CLAIM_NOTES,
    OIL_TYPES,
    LogisticsStrikesCollector,
    Places,
    claim_events,
    classify,
    duplicates_oil,
    fire_near,
    from_oil,
    from_osint,
    upgrade,
)
from pipeline.collectors.osint import Gazetteer
from pipeline.core import Context
from pipeline.validate import validate_files

GAZ = Gazetteer({"Pavlohrad": {"lat": 48.53, "lon": 35.87, "stems": ["Pavlohrad", "Павлоград"]},
                 "Kyiv": {"lat": 50.45, "lon": 30.52, "stems": ["Kyiv", "Київ", "Киев"]}}, None)
PLACES = {"Pavlohrad": {"lat": 48.53, "lon": 35.87}, "Kyiv": {"lat": 50.45, "lon": 30.52}}


@pytest.mark.parametrize(("text", "kind"), [
    ("Уражено Новошахтинський НПЗ", "raffinerie"),
    ("Drones hit the Ryazan oil refinery", "raffinerie"),
    ("уразили НПС «Калейкіно»", "terminal_petrolier"),
    ("Пожежа на нафтобазі в Ростовській області", "depot_carburant"),
    ("уражено склад пального", "depot_carburant"),
    ("Знищено склад боєприпасів окупантів", "depot_munitions"),
    ("Explosions at an ammunition depot", "depot_munitions"),
    ("Удар по аеродрому Бельбек", "aerodrome"),
    ("Атака на мост в Черкассах", "pont"),
    ("Strike on the Crimean Bridge", "pont"),
    ("удар по железнодорожной станции", "ferroviaire"),
    ("Росія атакувала залізничну інфраструктуру", "ferroviaire"),
    ("уражено склад з дронами", "entrepot"),
    ("strike on a logistics hub", "entrepot"),
    # règles ajoutées pour les communiqués russes et ukrainiens (phrases tirées de nos données)
    ("нанесли удары по ... складам горючего", "depot_carburant"),
    ("поражены резервуары с ГСМ, предназначенные для обеспечения ВСУ", "depot_carburant"),
    ("уражено склад боєприпасів противника у районі Сорокиного", "depot_munitions"),
    ("поражены склады с боеприпасами", "depot_munitions"),
    ("поразили железнодорожный локомотив", "ferroviaire"),
    ("удар по тяговой подстанции", "ferroviaire"),
    ("уражено залізничний шляхопровід у районі Довжанська", "pont"),
    ("поражен Северный автотранспортный мост", "pont"),
    ("поражены объекты портовой инфраструктуры", "port"),
    ("поражен логистический центр в Днепропетровске", "entrepot"),
    ("нанесено поражение объектам транспортной, логистической и энергетической инфраструктуры", "transport"),
])
def test_classify_keyword_rules(text, kind):
    assert classify(text) == kind


@pytest.mark.parametrize("text", [
    "26-й танковий полк зі складу 47-ї ТД",  # « склад » = composition d'une unité
    "особовий склад бригади",
    "Обстріл у місті Херсон",  # « місті » = dans la ville, pas « міст » (pont)
    "Ракетний удар по енергетиці",
    # cantonnements, armes et livraisons ne sont pas des cibles logistiques
    "нанесено поражение пунктам временной дислокации украинских вооруженных формирований",
    "Барражирующий боеприпас «Ланцет» поразил грузовое судно",
    "Расчеты беспилотников сорвали доставку продовольствия и боеприпасов ВСУ",
    "уражено п'ять пунктів управління БпЛА у районах Грозового та Залізничного Запорізької області",  # village
    "Уведомления направлялись в личный кабинет на Портале государственных услуг",
])
def test_classify_avoids_false_positives(text):
    assert classify(text) is None


def test_oil_events_keep_town_and_oil_type_only():
    oil = {"towns": {"azov": {"name": "Azov", "lon": 39.42, "lat": 47.11}}, "events": [
        {"town": "azov", "date": "2026-11-16T10:00:00+00:00", "title": "уражено нафтобазу та аеродром",
         "url": "https://t.me/GeneralStaffZSU/1", "source": "État-major ukrainien", "declared_by": "UA",
         "origin": "claim", "fire": None},
        {"town": "azov", "date": "2026-11-17T10:00:00+00:00", "title": "Уражено аеродром і склад боєприпасів",
         "url": "https://t.me/GeneralStaffZSU/2", "source": "État-major ukrainien", "declared_by": "UA",
         "origin": "claim", "fire": None},
        {"town": "nowhere", "date": "2026-11-17T10:00:00+00:00", "title": "x", "url": "https://t.me/x/3",
         "source": "s", "declared_by": "UA", "origin": "claim", "fire": None}]}
    out = from_oil(oil)
    assert [e["type"] for e in out] == ["depot_carburant", "petrole"]
    assert out[0]["lon"] == 39.42 and out[0]["place"] == "Azov" and out[0]["declared_by"] == "UA"
    assert set(OIL_TYPES) >= {"raffinerie"}


def item(title, text="", declared_by="RU", url="https://t.me/rybar/1"):
    return {"title": title, "text": text, "url": url, "date": "2026-12-04T10:00:00+00:00",
            "source": {"name": "Rybar", "url": "https://t.me/rybar"}, "declared_by": declared_by, "places": []}


def test_osint_needs_target_strike_and_place_in_same_sentence():
    feed = {"places": PLACES, "items": [
        item("Удар по складу боеприпасов в Павлограде."),
        item("Обзор", "В Киеве прошли переговоры. Отдельно: удар по железнодорожной станции.",
             url="https://t.me/rybar/2"),
        item("Итоги 4 декабря", "Удар по мосту в Павлограде.", url="https://t.me/rybar/3"),
    ]}
    out = from_osint(feed, GAZ)
    assert len(out) == 1
    e = out[0]
    assert (e["type"], e["place"], e["declared_by"], e["date"]) == ("depot_munitions", "Pavlohrad", "RU", "2026-12-04")
    assert (e["lon"], e["lat"]) == (35.87, 48.53)  # centre de la localité citée, jamais affiné


def test_fire_near_within_3_km_and_2_days():
    ev = {"date": "2026-11-20", "lon": 39.42, "lat": 47.11}
    pts = [{"frp": 120.0, "lat": 47.12, "lon": 39.43, "date": "2026-11-21", "time": "0100"},  # ≈ 1,3 km
           {"frp": 900.0, "lat": 47.20, "lon": 39.42, "date": "2026-11-20", "time": "0100"},  # 10 km : trop loin
           {"frp": 500.0, "lat": 47.11, "lon": 39.42, "date": "2026-11-25", "time": "0100"},  # 5 jours : trop tard
           {"frp": 10.0, "lat": 47.11, "lon": 39.42, "date": "2026-11-20", "time": "0100"}]  # trop faible
    f = fire_near(ev, pts, 50.0)
    assert f is not None and f["frp"] == 120.0 and f["km"] < 3
    assert fire_near({**ev, "date": "2026-11-10"}, pts, 50.0) is None


def test_collector_merges_and_validates(tmp_path):
    (tmp_path / "energy").mkdir()
    (tmp_path / "energy/ru_oil.json").write_text(json.dumps({
        "towns": {"azov": {"name": "Azov", "lon": 39.42, "lat": 47.11}},
        "events": [{"town": "azov", "date": "2026-11-20T10:00:00+00:00", "title": "Уражено НПЗ",
                    "url": "https://t.me/GeneralStaffZSU/9", "source": "État-major ukrainien", "declared_by": "UA",
                    "origin": "claim", "fire": None}]}))
    (tmp_path / "firms").mkdir()
    (tmp_path / "firms/fires.json").write_text(json.dumps({"high_frp_mw": 50, "points": [
        {"frp": 80.0, "lat": 47.115, "lon": 39.425, "date": "2026-11-21", "time": "0100"}]}))
    c = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources={}, fetch=lambda u: b"")
    files = LogisticsStrikesCollector().collect(c)
    assert validate_files(tmp_path, [str(f.relative_to(tmp_path)) for f in files]) == []
    d = json.loads((tmp_path / "strikes/logistics.json").read_text())
    assert d["firms_available"] is True and len(d["events"]) == 1
    assert d["events"][0]["fire"]["frp"] == 80.0
    # FIRMS ne garde que 7 jours : une confirmation passée est conservée
    (tmp_path / "firms/fires.json").write_text(json.dumps({"high_frp_mw": 50, "points": []}))
    LogisticsStrikesCollector().collect(c)
    assert json.loads((tmp_path / "strikes/logistics.json").read_text())["events"][0]["fire"]["frp"] == 80.0


# --- revendications quotidiennes (phrases réelles de @mod_russia et @GeneralStaffZSU, 2026) -----------------------

PL = Places(Gazetteer.load(Path(__file__).parents[2] / "data" / "forces" / "sectors.geojson"))


def post(text, channel="mod_russia", pid=1):
    return {"id": pid, "url": f"https://t.me/{channel}/{pid}", "datetime": "2026-07-11T08:00:00+00:00", "text": text}


def claims(text, channel="ru_mod"):
    return [(e["type"], e["place"], e["level"]) for e in claim_events(post(text), channel, PL)]


def test_mod_claim_without_locality_is_snapped_to_oblast_and_labelled():
    # https://t.me/mod_russia/65459 : la ville (Snovsk) n'est pas dans nos répertoires -> centre de l'oblast
    out = claim_events(post("▫️ В городе Сновск Черниговской области операторы БПЛА «Герань-2 Сикер» поразили "
                            "железнодорожный локомотив."), "ru_mod", PL)
    assert len(out) == 1
    e = out[0]
    assert (e["type"], e["place"], e["level"]) == ("ferroviaire", "Oblast de Tchernihiv", "oblast")
    assert (e["declared_by"], e["side"], e["origin"]) == ("RU", "RU", "ru_mod")
    assert e["claim"] == CLAIM_NOTES["RU"] == "revendication du ministère russe de la Défense, non vérifiée"
    assert e["source"]["url"] == "https://t.me/mod_russia/1" and "centre de l'oblast" in e["precision"]


def test_mod_oblast_list_gives_one_event_per_oblast_and_no_city():
    # https://t.me/mod_russia/65495 : « Сумской » / « Днепропетровской » ne sont pas les villes de Soumy ou Dnipro
    out = claims("▫️ Расчёты «Гераней» нанесли серию ударов по объектам энергетической и логистической "
                 "инфраструктуры ВСУ в Сумской, Черниговской областях, Днепропетровской и Запорожской областях.")
    assert sorted(out) == sorted([("transport", f"Oblast de {o}", "oblast")
                                  for o in ("Soumy", "Tchernihiv", "Dnipropetrovsk", "Zaporijjia")])


def test_mod_target_then_city_keeps_cities_after_the_target():
    # https://t.me/mod_russia/65456 : les usines de Kyiv ne sont pas une cible logistique ; les ports sont à la ville
    out = claims("💥 В результате поражены предприятия украинской военной промышленности в городе Киеве, "
                 "задействованные в производстве и хранении беспилотных летательных аппаратов большой и средней "
                 "дальности, а также объекты портовой инфраструктуры в Одессе, Черноморске и Измаиле Одесской области, "
                 "используемые для доставки и хранения грузов военного назначения, горюче-смазочных материалов.")
    assert sorted(out) == [("port", "Izmaïl", "ville"), ("port", "Odesa", "ville"), ("port", "Tchornomorsk", "ville")]


@pytest.mark.parametrize("text", [
    # https://t.me/mod_russia/69642 : bilan quotidien « dans 151 districts », aucune localité
    "✈️ Оперативно-тактической авиацией, ударными беспилотными летательными аппаратами, ракетными войсками и "
    "артиллерией группировок войск Вооруженных Сил Российской Федерации нанесено поражение объектам транспортной, "
    "логистической и энергетической инфраструктуры, используемым в интересах ВСУ, цехам производства, местам "
    "хранения и запуска беспилотных летательных аппаратов, а также пунктам временной дислокации украинских "
    "вооруженных формирований и иностранных наемников в 151 районе.",
    # https://t.me/mod_russia/69647 : récapitulatif hebdomadaire
    "Успехи на фронте, боевая учеба и контроль на Балтике. Главное за неделю:\n💥 Бьем наверняка: нанесли удары по "
    "украинским предприятиям ВПК, логистическим центрам, энерго- и транспортной инфраструктуре в Одессе.",
    # navire en mer, pas une cible fixe
    "🔥 Кроме того, на переходе морем в порт Одесса поражено морское судно типа «сухогруз», доставлявшее военные "
    "грузы.",
    "▪️  Барражирующий боеприпас «Ланцет» поразил грузовое судно на рейде порта «Черноморск».",
    # cantonnement : pas de la logistique
    "Нанесено поражение пункту временной дислокации ВСУ в районе Краматорска Донецкой Народной Республики.",
    # attaque adverse rapportée par le ministère russe
    "Предотвращена попытка киевского режима атаковать железнодорожный мост в Белгородской области.",
])
def test_mod_messages_without_mappable_claim(text):
    assert claims(text) == []


def test_mod_never_maps_a_claim_on_russia_or_crimea():
    assert claims("Поражен склад с боеприпасами в Курской области.") == []


def test_gs_claims_several_targets_and_regions():
    # https://t.me/GeneralStaffZSU/40626 : chaque lieu prend la cible citée juste avant lui ; « Рівнополя » est un
    # village, pas l'oblast de Rivne
    out = claims("⚡️Також  уражено склад паливно-мастильних матеріалів противника у Мелітополі, а також три склади "
                 "матеріально-технічного забезпечення противника у районах Крупки Курської області (рф), Рівнополя "
                 "Донецької області та Новоєгорівки Харківської області.", "general_staff_ua")
    assert sorted(out) == sorted([("depot_carburant", "Melitopol", "ville"),
                                  ("entrepot", "Région de Koursk (Russie)", "oblast"),
                                  ("entrepot", "Oblast de Donetsk", "oblast"),
                                  ("entrepot", "Oblast de Kharkiv", "oblast")])


@pytest.mark.parametrize(("text", "expected"), [
    # https://t.me/GeneralStaffZSU/40553
    ("⚡️Так, уражено автомобільний міст у районі Новоазовська Донецької області, а також два залізничні мости на "
     "Луганщині.", [("pont", "Oblast de Donetsk", "oblast"), ("pont", "Oblast de Louhansk", "oblast")]),
    # https://t.me/GeneralStaffZSU/40827 : un pont, même s'il sert à transporter des munitions
    ("⚡️Окрім того, уражено залізничний шляхопровід у районі Довжанська  Луганської області, який противник "
     "використовує для перекидання особового складу, озброєння, боєприпасів та матеріально-технічних засобів.",
     [("pont", "Oblast de Louhansk", "oblast")]),
    # Prymorsk (Zaporijjia) n'est pas Primorsk (Léningrad)
    ("⚡️ Серед іншого, у Приморську Запорізької області уражено склади матеріально-технічних засобів підрозділів.",
     [("entrepot", "Oblast de Zaporijjia", "oblast")]),
    # Sievierodonetsk n'est pas Siversk
    ("У Сіверськодонецьку Луганської області уражено склад боєприпасів.",
     [("depot_munitions", "Oblast de Louhansk", "oblast")]),
    ("⚡️Окрім того, уражено склад боєприпасів противника у Донецьку та логістичний хаб у Луганську.",
     [("depot_munitions", "Donetsk", "ville"), ("entrepot", "Louhansk", "ville")]),
    # https://t.me/GeneralStaffZSU/40490 : bilan sans lieu
    ("За минулу добу авіація, ракетні війська і артилерія Сил оборони уразили десять районів зосередження живої "
     "сили, вісім пунктів управління БпЛА, склад боєприпасів та один пункт управління противника.", []),
    # bilan d'une frappe antérieure : déjà comptée le jour de la frappe
    ("За результатами оцінки ураження, завданого 28 червня 2026 року по складу боєприпасів у Донецьку, знищено.", []),
])
def test_gs_claims(text, expected):
    assert sorted(claims("Заголовок\n" + text, "general_staff_ua")) == sorted(expected)


def test_gs_title_line_is_a_summary_and_is_skipped():
    assert claims("⚡️⚡️Уражено міст у Севастополі\nІнші новини.", "general_staff_ua") == []


def test_ukrainian_oil_claim_already_in_ru_oil_is_a_duplicate():
    oil = from_oil({"towns": {"azov": {"name": "Azov", "lon": 39.42, "lat": 47.11}}, "events": [
        {"town": "azov", "date": "2026-07-10T10:00:00+00:00", "title": "уражено нафтобазу", "url": "https://t.me/G/1",
         "source": "État-major ukrainien", "declared_by": "UA", "origin": "claim", "fire": None}]})
    region = {"side": "UA", "type": "depot_carburant", "date": "2026-07-11", "lon": 41.0, "lat": 47.8,
              "source": {"url": "https://t.me/G/2"}}
    assert duplicates_oil(region, oil)  # même jour ± 1, région de Rostov
    assert not duplicates_oil({**region, "date": "2026-07-20"}, oil)
    assert not duplicates_oil({**region, "type": "pont"}, oil)
    assert oil[0]["claim"] == CLAIM_NOTES["UA"] and oil[0]["side"] == "UA"


def test_upgrade_old_events():
    e = upgrade({"id": "x", "origin": "ru_oil", "title": "t", "lon": 39.4, "lat": 47.1})
    assert (e["side"], e["level"], e["claim"]) == ("UA", "ville", None)
    assert upgrade({"id": "y", "origin": "osint", "title": "Russian drones hit a rail depot", "lon": 35.9,
                    "lat": 48.5})["side"] == "RU"


class FakeChannels:
    """Deux canaux d'un seul message chacun (pages t.me/s/<canal>)."""

    TEXTS = {"mod_russia": "💥 В результате удара поражен логистический центр в городе Запорожье.",
             "GeneralStaffZSU": "Заголовок\nТакож уражено склад боєприпасів противника у Донецьку."}

    def fetch(self, url):
        channel = url.split("/s/")[1].split("?")[0]
        if "before=" in url:
            return b"<html></html>"
        return (f'<div data-post="{channel}/5"><div class="tgme_widget_message_text js-message_text">'
                f'{self.TEXTS[channel]}</div><time datetime="2026-12-01T06:00:00+00:00"></time></div>').encode()


def test_collector_reads_both_channels_and_keeps_state(tmp_path):
    srcs = {"ru_mod": {"urls": {"feed": "https://t.me/s/mod_russia"}},
            "general_staff_ua": {"urls": {"feed": "https://t.me/s/GeneralStaffZSU"}}}
    c = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources=srcs, fetch=FakeChannels().fetch)
    files = LogisticsStrikesCollector(delay=0).collect(c)
    assert validate_files(tmp_path, [str(f.relative_to(tmp_path)) for f in files]) == []
    d = json.loads((tmp_path / "strikes/logistics.json").read_text())
    got = sorted((e["side"], e["type"], e["place"]) for e in d["events"])
    assert got == [("RU", "entrepot", "Zaporijjia"), ("UA", "depot_munitions", "Donetsk")]
    assert d["state"]["ru_mod"]["newest"] == 5 and d["source_errors"] == {}
    # un canal en panne n'efface rien
    c2 = Context(data_dir=tmp_path, today=date(2026, 12, 7), sources=srcs, fetch=lambda u: b"")
    LogisticsStrikesCollector(delay=0).collect(c2)
    d2 = json.loads((tmp_path / "strikes/logistics.json").read_text())
    assert len(d2["events"]) == 2 and set(d2["source_errors"]) == {"ru_mod", "general_staff_ua"}
