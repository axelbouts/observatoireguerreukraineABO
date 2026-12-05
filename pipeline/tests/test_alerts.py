from pipeline.collectors.strikes_airforce import add_threats, parse_post, parse_threat
from pipeline.geo.oblasts import find_oblasts, oblast_of


def post(text, pid=1, dt="2026-12-04T22:30:00+00:00"):
    return {"id": pid, "datetime": dt, "url": f"https://t.me/kpszsu/{pid}", "text": text}


def test_find_oblasts_forms():
    assert find_oblasts("постраждали Харківщина, Сумщина та Одещина") == ["UA-63", "UA-51", "UA-59"]
    assert find_oblasts("КАБи на Запоріжжя") == ["UA-23"]
    assert find_oblasts("Балістична ракета на Київ з півночі") == ["UA-32"]
    assert find_oblasts("з Брянська") == []


def test_oblast_of_point():
    assert oblast_of(30.52, 50.45) == "UA-32"  # Kyiv-ville (trou du polygone)
    assert oblast_of(37.6, 55.7) is None  # Moscou


def test_parse_threat_weapons_and_date():
    t = parse_threat(post("🏍 Житомирщина: реактивний БпЛА курсом на Овруч зі сходу."))
    assert t["weapon"] == "drone à réaction" and t["oblasts"] == ["UA-18"] and t["date"] == "2026-12-05"
    assert parse_threat(post("💣 КАБи на північ Харківщини"))["weapon"] == "bombe guidée"
    assert parse_threat(post("🚀Балістична ракета зі сходу Київщини на Черкащину"))["oblasts"] == ["UA-71", "UA-32"]
    assert parse_threat(post("🛵 Харківщина: БпЛА курсом на Рогань/Чугуїв"))["weapon"] == "drone"
    assert parse_threat(post("☄️ Загроза застосування балістичного озброєння з Брянська.")) is None  # pas de région


def test_report_is_not_a_threat():
    report = post("⚡️ ЗБИТО/ПОДАВЛЕНО 92 ВОРОЖІ БПЛА\nУ ніч на 05 грудня противник атакував 123 ударними БпЛА "
                  "типу Shahed з Курська. Харківщина.\nПовітряний напад відбивали")
    assert parse_threat(report) is None and parse_post(report)["kind"] == "report"


def test_add_threats_dedups_same_text_same_day():
    days: dict = {}
    t = parse_threat(post("💣 КАБи на Запоріжжя", 1))
    add_threats(days, [t, {**t, "id": 2}, parse_threat(post("💣 КАБи на Запоріжжя та Дніпропетровщину", 3))])
    assert days == {"2026-12-05": {"UA-23": {"bombe guidée": 2}, "UA-12": {"bombe guidée": 1}}}
