"""Unités russes placées par DeepStateMap : marqueurs ponctuels des snapshots téléchargés par le collecteur du front.

Chaque snapshot DeepState porte ~270 points d'unités russes (et quelques biélorusses) : nom ukrainien, nom anglais et,
depuis 2024, un jeton « geoJSON.units.<type>.<numéro>-<spécialité> », séparés par « /// ». Avant 2024, pas de jeton :
l'unité se reconnaît à son icône (`{icon=enemy}`, `{icon=headquarter}`). Ces points sont des POSITIONS INDICATIVES
publiées par DeepStateMap (secteur d'engagement de l'unité ou de son état-major), pas des positions précises.

DeepState ne publie aucune position d'unité ukrainienne, et l'Observatoire n'en déduit aucune : seuls les points
d'unités ennemies (icônes enemy / headquarter / *blorussia, ou jeton geoJSON.units.*) sont lus.

Sorties : forces/ru_units/<jour>.json (positions du jour, compactes), forces/ru_units/index.json (jours, catalogue des
unités : désignation, échelon, type, formation de rattachement) et forces/ru_units_tracks.json (déplacements > 2 km).
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from pipeline.core import source_ref, write_json_atomic
from pipeline.geo.weekly import GEOD

MOVE_KM = 2.0
NOTE = ("Position indicative publiée par DeepStateMap (secteur de l'unité ou de son état-major), "
        "pas une position précise.")
UNIT_ICONS = {"enemy", "headquarter", "iblorussia", "eblorussia"}
_ICON = re.compile(r"\{icon=([a-z_]+)")
_TOKEN = re.compile(r"geoJSON\.units\.([\w.\-]+)")

# échelon du jeton (geoJSON.units.<type>) → échelon de l'Observatoire
_TOKEN_ECHELON = {"division": "division", "brigade": "brigade", "regiment": "régiment", "battalion": "bataillon",
                  "bars": "détachement", "bars-13": "détachement", "storm-z": "détachement", "storm-v": "détachement",
                  "akhmat": "détachement", "pidors-43": "détachement"}
ECHELON_CODE = {"armée": "army", "corps": "corps", "division": "division", "brigade": "brigade", "régiment": "regiment",
                "bataillon": "battalion", "détachement": "detachment", "autre": "other"}
# (motif sur nom anglais + jeton, en minuscules ; type) : premier qui correspond
_KIND_RX = [
    (r"belarus", "forces biélorusses"),
    (r"storm-?[zv]|шторм", "Storm-Z"),
    (r"\bbars\b|барс", "BARS (volontaires)"),
    (r"akhmat|ахмат", "Akhmat"),
    (r"wagner|вагнер", "Wagner"),
    (r"operational assignment|rosguard|rosgvard", "Rosgvardia"),
    (r"airborne|air assault|air-assault|paratroop|parachute|desant", "aéroporté"),
    (r"marine|naval infantry|coast", "infanterie de marine"),
    (r"special purpose|special-purpose|spetsnaz|special forces|\bspecial\b|pidors", "forces spéciales"),
    (r"reconnaissance|intelligence|recon", "reconnaissance"),
    (r"artiller|gun-artillery", "artillerie"),
    (r"motori[sz]ed|motor rifle|motor-rifle|motorizedrifle", "motorisé"),
    (r"\btank|panzer|отб", "blindé"),
    (r"engineer|sapper", "génie"),
    (r"territorial", "défense territoriale"),
    (r"\brifle\b|-rifle", "infanterie"),
    (r"assault", "assaut"),
    (r"combined[- ]arms|tank army", "interarmes"),
]
# noms des snapshots de 2022, en ukrainien seulement
_KIND_RX_UK = [
    (r"шторм", "Storm-Z"), (r"барс", "BARS (volontaires)"), (r"ахмат", "Akhmat"), (r"вагнер", "Wagner"),
    (r"росгвард|оперативного призначення", "Rosgvardia"), (r"десант|парашут", "aéroporté"),
    (r"морськ|берегової оборони", "infanterie de marine"),
    (r"спеціального призначення|спецпризнач", "forces spéciales"),
    (r"розвідувальн", "reconnaissance"), (r"артилер", "artillerie"), (r"мотостріл", "motorisé"),
    (r"танков|отб", "blindé"), (r"інженерн|сапер", "génie"), (r"територіальн", "défense territoriale"),
    (r"стрілецьк", "infanterie"), (r"штурмов", "assaut"), (r"загальновійськов", "interarmes"),
]
_ECHELON_RX_EN = [
    (r"\bcorps\b", "corps"), (r"\barmy\b", "armée"), (r"\bdivision\b", "division"), (r"\bbrigade\b", "brigade"),
    (r"\bregiment\b", "régiment"), (r"\bbattalion\b", "bataillon"),
    (r"\bsquad\b|\bdetachment\b|\bcompany\b|storm-?[zv]|akhmat|\bbars\b", "détachement"),
    (r"military base", "division")]
_ECHELON_RX_UK = [
    (r"корпус", "corps"), (r"арм[іи][яї]", "armée"), (r"дивізі", "division"), (r"бригад", "brigade"),
    (r"полк", "régiment"), (r"батальйон", "bataillon"), (r"\bрот[аи]\b|загін|барс|шторм", "détachement"),
    (r"військова база", "division")]
_SLUG_NOISE = re.compile(r"\b(battalion|brigade|regiment|division|separate|units? of the|the)\b", re.I)
KIND_CODE = {"forces biélorusses": "belarus", "Storm-Z": "storm-z", "BARS (volontaires)": "bars", "Akhmat": "akhmat",
             "Wagner": "wagner",
             "Rosgvardia": "rosgvardia", "aéroporté": "airborne", "infanterie de marine": "naval-infantry",
             "forces spéciales": "spetsnaz", "reconnaissance": "recon", "artillerie": "artillery",
             "motorisé": "motorized", "blindé": "tank", "génie": "engineer", "défense territoriale": "territorial",
             "infanterie": "rifle", "assaut": "assault", "interarmes": "combined-arms", "autre": "other"}
# formation de rattachement : « (from the composition of 150 MRD) », « from the 47th TD, 1st TA »,
# « according to the 51st Parachute Regiment », « of the 29th army » (seulement avec un numéro)
_PARENT_EN = re.compile(r"\(?\s*\b(?:from the composition of|from the|from|according to the|according to)\s+"
                        r"([^()]*?\d[^()]*?)\s*\)?\s*$", re.I)
_PARENT_OF = re.compile(r"\s+of the\s+(\d+\w*\s+[^()]+?)\s*$", re.I)
_PARENT_UK = re.compile(r"\(?\s*зі складу\s+([^()]+?)\s*\)?\s*$", re.I)
_NUM = re.compile(r"^\D{0,12}?(\d{1,4})(?:st|nd|rd|th|-?th|-й|-а|-я|-ма|-та|-га|-тя|-ша)?\b", re.I)
_SPACES = re.compile(r"\s+")


def _clean(s: str) -> str:
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", s).replace("\xa0", " ")).strip(" /")


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]


def split_name(name: str) -> tuple[str, str, str | None]:
    """(nom ukrainien, nom anglais, jeton sans « geoJSON.units. ») ; le dernier jeton l'emporte."""
    tokens = _TOKEN.findall(name)
    parts = [_clean(p) for p in re.split(r"/{3,}", name)]
    parts = [p for p in parts if p and "geoJSON." not in p]
    uk = parts[0] if parts else ""
    en = parts[1] if len(parts) > 1 else uk
    return uk, en, tokens[-1].strip(".-") if tokens else None


def parse_parent(en: str, uk: str = "") -> tuple[str, str | None]:
    """(désignation sans la formation de rattachement, formation de rattachement ou None)."""
    m = _PARENT_EN.search(en)
    if m:
        return en[:m.start()].strip(" ,("), _clean(m[1]).rstrip(" ,")
    m = _PARENT_OF.search(en)
    if m:
        return en[:m.start()].strip(" ,"), _clean(m[1])
    m = _PARENT_UK.search(uk)
    return en, (_clean(m[1]) if m else None)


def _first(rules: list[tuple[str, str]], text: str) -> str | None:
    return next((v for rx, v in rules if re.search(rx, text)), None)


def classify(en: str, token: str | None, uk: str = "") -> tuple[str, str]:
    """(échelon, type). Échelon : jeton d'abord (type déclaré par DeepState), sinon nom anglais puis ukrainien, sans
    la formation de rattachement. Type : nom anglais et jeton, sinon nom ukrainien (snapshots de 2022)."""
    low = f"{en} {token or ''}".lower()
    kind = _first(_KIND_RX, low) or _first(_KIND_RX_UK, uk.lower()) or "autre"
    head = token.split(".")[0] if token else ""
    if head == "army":
        echelon = "corps" if "corps" in low else "armée"
    elif head in _TOKEN_ECHELON:
        echelon = _TOKEN_ECHELON[head]
    elif head == "belarus":
        echelon = "autre"
    else:
        echelon = _first(_ECHELON_RX_EN, en.lower()) or _first(_ECHELON_RX_UK, uk.lower()) or "autre"
    if kind == "autre" and echelon in ("armée", "corps"):
        kind = "interarmes"
    return echelon, kind


def unit_number(en: str, token: str | None) -> int | None:
    m = _NUM.match(en)
    if m:
        return int(m[1])
    m = re.search(r"\.(\d{1,4})(?:-|$)", token or "")
    return int(m[1]) if m else None


def unit_id(echelon: str, kind: str, number: int | None, parent: str | None, token: str | None, en: str) -> str:
    """Identifiant stable, identique avant et après l'apparition des jetons (2024) pour les unités numérotées."""
    head = f"{ECHELON_CODE[echelon]}-"
    if number is not None:
        pnum = re.search(r"\d{1,4}", parent or "")
        return f"{head}{number}-{KIND_CODE[kind]}" + (f"-p{pnum[0]}" if pnum and echelon == "bataillon" else "")
    code = KIND_CODE[kind]
    tail = _slug((token.split(".", 1)[1] if "." in token else token) if token else _SLUG_NOISE.sub(" ", en))
    return f"{head}{code}" + (f"-{tail}" if tail and tail != code else "")


def parse_unit(feature: dict[str, Any]) -> dict[str, Any] | None:
    geom = feature.get("geometry") or {}
    props = feature.get("properties") or {}
    if geom.get("type") != "Point":
        return None
    name = str(props.get("name") or "")
    icon = _ICON.search(str(props.get("description") or ""))
    icon_name = icon[1] if icon else None
    if "geoJSON.units." not in name and icon_name not in UNIT_ICONS:
        return None
    if icon_name is not None and icon_name not in UNIT_ICONS and "geoJSON.units." not in name:
        return None
    uk, en, token = split_name(name)
    if not en:
        return None
    base, parent = parse_parent(en, uk)
    belarus = icon_name in ("iblorussia", "eblorussia") or (token or "").startswith("belarus")
    uk_base = _PARENT_UK.sub("", uk)
    echelon, kind = classify(f"{base} belarus" if belarus else base, token, uk_base)
    if belarus:
        kind = "forces biélorusses"
    number = unit_number(base, token)
    lon, lat = (float(x) for x in geom["coordinates"][:2])
    u = {"id": unit_id(echelon, kind, number, parent, token, base), "echelon": echelon, "kind": kind,
         "number": number, "parent": parent, "name_en": en, "name_uk": uk, "token": token, "lon": round(lon, 4),
         "lat": round(lat, 4)}
    if belarus:
        u["belarus"] = True
    u["label"] = label_fr(u)
    return u


def parse_units(raw: dict[str, Any]) -> list[dict[str, Any]]:
    out = [u for f in raw.get("features") or [] if (u := parse_unit(f))]
    return sorted(out, key=lambda u: (u["id"], u["lon"], u["lat"]))


_FIELDS = ("label", "echelon", "kind", "number", "parent", "name_en", "name_uk", "token")
_FEMININE = {"brigade", "division", "armée"}
_NOUN = {"armée": "armée", "corps": "corps", "division": "division", "brigade": "brigade", "régiment": "régiment",
         "bataillon": "bataillon"}
_COMPLEMENT = {"motorisé": "de fusiliers motorisés", "blindé": "de chars", "artillerie": "d'artillerie",
               "infanterie de marine": "d'infanterie de marine", "forces spéciales": "de forces spéciales",
               "reconnaissance": "de reconnaissance", "génie": "du génie", "infanterie": "d'infanterie",
               "assaut": "d'assaut", "défense territoriale": "de défense territoriale", "interarmes": "interarmes",
               "Rosgvardia": "de la Rosgvardia", "forces biélorusses": "biélorusse"}


def label_fr(u: dict[str, Any]) -> str:
    """Désignation française courte (« 103e régiment de fusiliers motorisés »), sinon le nom anglais de DeepState."""
    n, ech, kind = u.get("number"), u["echelon"], u["kind"]
    if kind == "BARS (volontaires)":
        return f"BARS-{n}" if n is not None else _clean(u["name_en"].replace('"', ""))
    if kind == "Storm-Z":
        return "Storm-V" if "storm-v" in u["name_en"].lower() else "Storm-Z"
    if kind == "Akhmat":
        m = re.search(r"akhmat[\w-]*", u["name_en"], re.I)
        return f"{m[0] if m else 'Akhmat'} (Rosgvardia)"
    if kind == "forces biélorusses" and (n is None or ech not in _NOUN):
        return "Concentration de forces biélorusses"
    if n is None or ech not in _NOUN:
        return _clean(u["name_en"])[:80]
    comp = _COMPLEMENT.get(kind, "")
    if kind == "aéroporté":
        comp = "aéroportée" if ech in _FEMININE else "aéroporté"
    if ech == "corps" and kind == "interarmes":
        comp = "d'armée"
    num = "1re" if n == 1 and ech in _FEMININE else f"{n}e"
    return f"{num} {_NOUN[ech]} {comp}".strip()


def units_file(raw: dict[str, Any], src: dict[str, Any], day: date,
               snapshot_id: int | None) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """(fichier du jour : positions compactes [id, lon, lat], fiches des unités vues ce jour-là pour le catalogue)."""
    units = parse_units(raw)
    cat: dict[str, dict[str, Any]] = {}
    for u in units:
        cat.setdefault(u["id"], {k: u[k] for k in _FIELDS} | ({"belarus": True} if u.get("belarus") else {})
                       | {"named_on": day.isoformat()})
    snap = src["urls"]["snapshot"].format(id=snapshot_id) if snapshot_id else None
    return {"date": day.isoformat(), "snapshot_id": snapshot_id, "snapshot_url": snap, "source": source_ref(src),
            "declared_by": src["declared_by"], "note": NOTE,
            "positions": [[u["id"], u["lon"], u["lat"]] for u in units]}, cat


def _dist_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return GEOD.inv(a[0], a[1], b[0], b[1])[2] / 1000


def build_tracks(days: list[tuple[str, list[list[Any]]]], threshold_km: float = MOVE_KM) -> dict[str, dict[str, Any]]:
    """Par unité : points [jour, lon, lat] retenus quand le marqueur a bougé de plus de `threshold_km`.

    Un identifiant présent plusieurs fois le même jour (marqueurs génériques « Storm-Z », formations biélorusses…)
    n'est pas suivi ce jour-là (`multi`) : impossible de savoir quel marqueur est lequel.
    """
    out: dict[str, dict[str, Any]] = {}
    for day, positions in sorted(days):
        count = Counter(p[0] for p in positions)
        for uid, lon, lat in positions:
            t = out.setdefault(uid, {"first_seen": day, "last_seen": day, "days_seen": 0, "points": []})
            if t["last_seen"] != day or t["days_seen"] == 0:
                t["days_seen"] += 1
            t["last_seen"] = day
            if count[uid] > 1:
                t["multi"] = True
                continue
            pts = t["points"]
            if not pts or _dist_km((pts[-1][1], pts[-1][2]), (lon, lat)) > threshold_km:
                pts.append([day, lon, lat])
    for t in out.values():
        pts = t["points"]
        t["track_km"] = round(sum(_dist_km((a[1], a[2]), (b[1], b[2])) for a, b in zip(pts, pts[1:], strict=False)), 1)
    return out


def _stored_unit_days(udir: Path) -> list[Path]:
    return sorted(p for p in udir.glob("????-??-??.json"))


def merge_catalog(old: dict[str, dict[str, Any]], new: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Catalogue des unités : pour chaque id, la fiche du jour le plus récent (désignations corrigées par DeepState)."""
    out = dict(old)
    for uid, meta in new.items():
        if uid not in out or meta["named_on"] >= out[uid].get("named_on", ""):
            out[uid] = meta
    return out


def write_units_outputs(data_dir: Path, today: date, src: dict[str, Any],
                        new_meta: dict[str, dict[str, Any]] | None = None) -> list[Path]:
    """Supprime les jours dont le snapshot du front n'est plus stocké ; réécrit index.json et ru_units_tracks.json.

    Le catalogue (désignations) vit dans index.json et s'enrichit des fiches des jours lus pendant cette exécution.
    """
    udir = data_dir / "forces" / "ru_units"
    udir.mkdir(parents=True, exist_ok=True)
    stored = {p.stem for p in (data_dir / "front" / "daily").glob("*.geojson")}
    for p in _stored_unit_days(udir):
        if p.stem not in stored:
            p.unlink()
    files = [json.loads(p.read_text(encoding="utf-8")) for p in _stored_unit_days(udir)]
    ipath = udir / "index.json"
    old = json.loads(ipath.read_text(encoding="utf-8")).get("units", {}) if ipath.exists() else {}
    seen = {p[0] for f in files for p in f["positions"]}
    catalog = {k: v for k, v in sorted(merge_catalog(old, new_meta or {}).items()) if k in seen}
    tracks = build_tracks([(f["date"], f["positions"]) for f in files])
    days = [f["date"] for f in files]
    latest = Counter(catalog[p[0]]["echelon"] for f in files[-1:] for p in f["positions"] if p[0] in catalog)
    common = {"updated": today.isoformat(), "source": source_ref(src), "declared_by": src["declared_by"], "note": NOTE}
    write_json_atomic(ipath, common | {"days": days, "snapshot_ids": {f["date"]: f["snapshot_id"] for f in files},
                                       "latest_by_echelon": dict(sorted(latest.items())), "units": catalog})
    tpath = data_dir / "forces" / "ru_units_tracks.json"
    write_json_atomic(tpath, common | {"threshold_km": MOVE_KM, "tracks": tracks})
    return [ipath, tpath]
