"""Indicateurs ukrainiens : combats par direction (état-major), brigades par direction (délai 7 jours), revendications
du MoD russe (décomptes seulement). Textes réels des canaux Telegram (fixtures *.json : messages tels que lus)."""
import html
import json
import re
from datetime import date
from pathlib import Path

import yaml

from pipeline.collectors.ru_mod_claims import RuModUaClaimsCollector, count_formations, parse_summary
from pipeline.collectors.ua_directions import canonical, find_direction_groups
from pipeline.collectors.ua_general_staff import (
    UaGeneralStaffCollector,
    brigade_mentions,
    paragraph_count,
    parse_gs_report,
    pick_days,
)
from pipeline.core import Context
from pipeline.validate import validate_files

FIX = Path(__file__).parent / "fixtures"
SOURCES = yaml.safe_load((Path(__file__).parents[1] / "sources.yaml").read_text(encoding="utf-8"))
GS = {p["id"]: p for p in json.loads((FIX / "generalstaff_ua_indicators.json").read_text(encoding="utf-8"))}
MOD = {p["id"]: p for p in json.loads((FIX / "modru_summaries.json").read_text(encoding="utf-8"))}


def channel_html(posts, channel):
    """Page t.me/s minimale (même balisage que la prévisualisation web) à partir de messages lus."""
    return "".join(
        f'<div class="tgme_widget_message" data-post="{channel}/{p["id"]}"><div class="tgme_widget_message_text js">'
        f'{html.escape(p["text"]).replace(chr(10), "<br/>")}</div><time datetime="{p["datetime"]}"></time></div>'
        for p in sorted(posts, key=lambda p: p["id"])).encode()


def fetcher(feed, posts, channel):
    return lambda u: channel_html(posts, channel) if u == feed else b"<html></html>"


# --- 1. combats par direction ---

def test_morning_report_counts_previous_day_by_direction():
    r = parse_gs_report(GS[43091])  # « станом на 08:00 06.12.2026 »
    assert r["date"] == "2026-12-05" and not r["partial"] and r["total"] == 117
    assert r["by_direction"] == {
        "Північно-Слобожанський": 3, "Південно-Слобожанський": 3, "Куп’янський": 0, "Лиманський": 5,
        "Слов’янський": 1, "Краматорський": 0, "Костянтинівський": 15, "Покровський": 6, "Гуляйпільський": 2,
        "Оріхівський": 1, "Олександрівський": 0, "Придніпровський": 0}


def test_evening_report_is_partial_and_ignores_losses_paragraph():
    r = parse_gs_report(GS[43089])  # 22:00 05.12
    assert r["date"] == "2026-12-05" and r["partial"] and r["total"] == 109
    assert r["by_direction"]["Костянтинівський"] == 12 and r["by_direction"]["Гуляйпільський"] == 6
    # le jour garde le bilan complet du lendemain matin
    days = pick_days([r, parse_gs_report(GS[43091])])
    assert len(days) == 1 and days[0]["total"] == 117 and days[0]["partial"] is False


def test_number_words_and_wordings():
    r = parse_gs_report(GS[42100])
    assert r["by_direction"]["Покровський"] == 31  # « Тридцять одну атаку »
    assert r["by_direction"]["Куп’янський"] == 9  # « дев’ять разів »
    assert r["by_direction"]["Придніпровський"] == 0  # « не намагався покращити свої позиції »
    assert paragraph_count("На Оріхівському напрямку окупанти проводили атаку в бік населеного пункту Лук’янівське.") == 1
    assert paragraph_count("На Придніпровському напрямку активних дій ворога не зафіксовано.") == 0
    assert paragraph_count("На Гуляйпільському напрямку окупанти один раз атакували позиції.") == 1
    assert paragraph_count("здійснив 33 обстріли позицій наших військ") is None


def test_direction_names_are_canonical():
    assert canonical("Куп'янському") == "Куп’янський"
    assert canonical("Курському") == "Північно-Слобожанський"
    assert find_direction_groups("На Олександрівському, Оріхівському та Придніпровському напрямках")[0][1] == [
        "Олександрівський", "Оріхівський", "Придніпровський"]


# --- 2. brigades ukrainiennes par direction ---

def test_brigades_attached_to_direction_without_locality():
    m = brigade_mentions(GS[42982]["text"])
    assert ("80 ОДШБр", "Олександрівський") in m and ("31 ОМБр", "Олександрівський") in m  # « Поруч … »
    assert ("72 ОМБр", "Вовчанський") in m and ("14 БрОП", "Покровський") in m
    assert ("412 ОБрБС", "Запорізький") in m
    assert not any(u.startswith(("204", "223")) for u, _ in m)  # aviation, DCA : jamais rattachées
    m2 = brigade_mentions(GS[42921]["text"])
    assert ("93 ОМБр", "Костянтинівський") in m2 and ("36 ОБрМП", "Костянтинівський") in m2
    assert ("414 ОБрБС", "Покровський") in m2  # direction dans la phrase suivante
    m3 = brigade_mentions(GS[43036]["text"])
    assert ("77 ОАеМБр", "Куп’янський") in m3 and ("66 ОМБр", "Лиманський") in m3


def test_collector_withholds_mentions_newer_than_7_days(tmp_path):
    (tmp_path / "osint").mkdir()
    feed = {"items": [
        {"declared_by": "UA", "date": "2026-12-04T10:00:00+00:00", "url": "https://t.me/DeepStateUA/1",
         "source": {"name": "DeepState"}, "title": "Воїни 155 ОМБр на Покровському напрямку", "text": ""},
        {"declared_by": "UA", "date": "2026-11-20T10:00:00+00:00", "url": "https://t.me/DeepStateUA/2",
         "source": {"name": "DeepState"}, "title": "Воїни 155 ОМБр на Покровському напрямку", "text": ""},
        {"declared_by": "RU", "date": "2026-11-20T10:00:00+00:00", "url": "https://t.me/rybar/3",
         "source": {"name": "Rybar"}, "title": "93 ОМБр на Костянтинівському напрямку", "text": ""}]}
    (tmp_path / "osint" / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    src = SOURCES["general_staff_ua"]
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources=SOURCES,
                  fetch=fetcher(src["urls"]["feed"], list(GS.values()), "GeneralStaffZSU"))
    paths = UaGeneralStaffCollector(delay=0).collect(ctx)
    assert validate_files(tmp_path, ["front/gs_engagements.json", "forces/ua_sectors.json"]) == []
    sec = json.loads(paths[1].read_text(encoding="utf-8"))
    assert sec["cutoff"] == "2026-11-29"
    assert sec["mentions"] and all(m["date"] <= "2026-11-29" for m in sec["mentions"])
    for units in sec["directions"].values():
        assert all(u["last_seen"] <= "2026-11-29" for u in units)
    units = {(m["unit"], m["direction"]) for m in sec["mentions"]}
    assert ("93 ОМБр", "Костянтинівський") in units  # 16/11
    assert ("79 ОДШБр", "Олександрівський") not in units  # message du 30/11 : retenu
    assert [m["url"] for m in sec["mentions"] if m["unit"] == "155 ОМБр"] == ["https://t.me/DeepStateUA/2"]
    assert not any("rybar" in m["url"] for m in sec["mentions"])  # sources ukrainiennes seulement
    # aucune localité citée dans le texte source ne se retrouve dans la sortie
    out = paths[1].read_text(encoding="utf-8")
    for town in ("Костянтинівк", "Дружківк", "Краматорськ", "Коренька"):
        assert town not in out
    eng = json.loads(paths[0].read_text(encoding="utf-8"))
    assert eng["declared_by"] == "UA" and eng["days"][-1]["date"] == "2026-12-05"
    # le parcours relira les messages des 7 derniers jours (pas d'enregistrement des mentions retenues)
    assert eng["state"]["newest"] < 43036


# --- 3. revendications du MoD russe ---

def test_formations_are_counted_from_enumerations():
    assert count_formations("трех механизированных, аэромобильной, двух штурмовых бригад, двух штурмовых полков ВСУ, "
                            "бригады морской пехоты, двух бригад теробороны и бригады нацгвардии") == 12
    assert count_formations("объектам топливно-энергетического комплекса") == 0


def test_mod_summary_counts_per_group():
    a, b = parse_summary(MOD[60995]), parse_summary(MOD[60996])
    assert a["date"] == b["date"] == "2026-02-08"
    assert a["groups"]["Север"]["formations"] == 9 and a["groups"]["Центр"]["formations"] == 14
    assert b["groups"]["Восток"]["formations"] == 11
    assert b["groups"]["Днепр"] == {"formations": 1, "numbered": 1}  # 128-й горно-штурмовой бригады
    assert parse_summary(MOD[57993])["groups"]["Запад"] == {"formations": 5, "numbered": 3}  # 92-й, 144-й, 14-й
    assert parse_summary(MOD[69642]) is None and parse_summary(MOD[67230]) is None  # plus de bilan détaillé


def test_mod_output_has_counts_only_no_locality(tmp_path):
    src = SOURCES["ru_mod"]
    ctx = Context(data_dir=tmp_path, today=date(2026, 12, 6), sources=SOURCES,
                  fetch=fetcher(src["urls"]["feed"], list(MOD.values()), "mod_russia"))
    path = RuModUaClaimsCollector(delay=0).collect(ctx)[0]
    assert validate_files(tmp_path, ["forces/ru_mod_claims_ua.json"]) == []
    data = json.loads(path.read_text(encoding="utf-8"))
    assert [d["date"] for d in data["days"]] == ["2025-10-30", "2026-02-08"]
    assert data["declared_by"] == "RU" and data["last_summary"] == "2026-02-08"
    out = path.read_text(encoding="utf-8")
    texts = " ".join(p["text"] for p in MOD.values())
    localities = set(re.findall(r"(?:районах?|районе)\s+населенн\w+\s+пункт\w+\s+([А-ЯЁ][а-яё-]+)", texts))
    localities |= {"Купянск", "Красноармейск", "Сидоровка", "Глушковка", "Щербаки", "Орехов", "Петровка"}
    assert len(localities) > 5
    for loc in localities:
        assert loc not in out
    assert not re.search(r"\d+-й|бригад|омбр", out, re.I)  # ni numéro d'unité, ni libellé


def test_rank_brigadier_general_is_not_a_brigade():
    text = ("Окрему увагу приділив ситуації на Костянтинівському напрямку. Заслухав доповідь командира 19-го армійського "
            "корпусу бригадного генерала Олександра Бакуліна щодо оперативної обстановки на напрямку.")
    assert brigade_mentions(text) == []
