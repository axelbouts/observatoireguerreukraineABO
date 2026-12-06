"""Valide les fichiers de /data contre leur JSON Schema. python -m pipeline.validate data"""
from __future__ import annotations

import json
import sys
from pathlib import Path, PurePosixPath

import jsonschema

SCHEMAS = Path(__file__).with_name("schemas")
RULES = [
    ("front/daily/*.geojson", "front_snapshot.schema.json"),
    ("front/isw.geojson", "front_snapshot.schema.json"),
    ("front/weekly.json", "front_weekly.schema.json"),
    ("strikes/daily.json", "strikes.schema.json"),
    ("strikes/ru_mod_drones.json", "strikes_ru_mod.schema.json"),
    ("strikes/alerts_by_oblast.json", "strikes_alerts.schema.json"),
    ("losses/ua_gs.json", "losses_history.schema.json"),
    ("losses/mediazona.json", "losses_history.schema.json"),
    ("losses/ualosses.json", "losses_history.schema.json"),
    ("losses/oryx.json", "losses_oryx.schema.json"),
    ("losses/statements.json", "losses_statements.schema.json"),
    ("drones/production.json", "drones_production.schema.json"),
    ("osint/feed.json", "osint.schema.json"),
    ("geopolitics/feed.json", "geopolitics.schema.json"),
    ("forces/by_sector.json", "forces.schema.json"),
    ("battles/battles.json", "battles.schema.json"),
    ("hybrid/incidents.json", "hybrid.schema.json"),
    ("hybrid/gnss_daily.json", "gnss_daily.schema.json"),
    ("hybrid/gnss_latest.json", "gnss_latest.schema.json"),
    ("firms/fires.json", "firms.schema.json"),
    ("front/localities.json", "localities.schema.json"),
    ("geo/settlements.json", "settlements.schema.json"),
    ("energy/ukrenergo.json", "energy_ukrenergo.schema.json"),
    ("energy/ru_oil.json", "energy_ru_oil.schema.json"),
    ("aid/kiel.json", "aid_kiel.schema.json"),
    ("geopolitics/highlights.json", "geopolitics_highlights.schema.json"),
    ("battles/forces.json", "battle_forces.schema.json"),
    ("front/frames/index.json", "front_frames_index.schema.json"),
    ("front/frames/w/*.json", "front_frame.schema.json"),
    ("front/frames/b/*.json", "battle_frames.schema.json"),
    ("front/attack_directions/index.json", "front_attack_index.schema.json"),
    ("front/attack_directions/*.json", "front_attack_directions.schema.json"),
    ("strikes/logistics.json", "strikes_logistics.schema.json"),
    ("front/fortifications.json", "fortifications.schema.json"),
    ("front/fortifications_history.json", "fortifications_history.schema.json"),
    ("forces/ru_units/index.json", "ru_units_index.schema.json"),
    ("forces/ru_units/????-??-??.json", "ru_units_day.schema.json"),
    ("forces/ru_units_tracks.json", "ru_units_tracks.schema.json"),
    ("front/fortifications/*.json", "fortifications_cell.schema.json"),
    ("front/gs_engagements.json", "gs_engagements.schema.json"),
    ("forces/ua_sectors.json", "ua_sectors.schema.json"),
    ("forces/ru_mod_claims_ua.json", "ru_mod_claims_ua.schema.json"),
    ("front/ru_capture_claims.json", "ru_capture_claims.schema.json"),
    ("geo/places_front.json", "places_front.schema.json"),
]


def _schema_for(rel: str) -> str | None:
    for pattern, schema_name in RULES:
        if PurePosixPath(rel).match(pattern):
            return schema_name
    return None


def validate_files(data_dir: Path, rels: list[str]) -> list[tuple[str, str]]:
    """(chemin relatif, message) pour chaque fichier invalide parmi `rels`."""
    errors = []
    for rel in sorted(rels):
        schema_name = _schema_for(rel)
        if not schema_name:
            continue
        schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
        try:
            jsonschema.validate(json.loads((Path(data_dir) / rel).read_text(encoding="utf-8")), schema)
        except (json.JSONDecodeError, jsonschema.ValidationError) as exc:
            errors.append((rel, str(exc).splitlines()[0]))
    return errors


def validate_dir(data_dir: Path) -> list[str]:
    rels = [p.relative_to(data_dir).as_posix() for pattern, _ in RULES for p in Path(data_dir).glob(pattern)]
    return [f"{rel}: {msg}" for rel, msg in validate_files(data_dir, rels)]


def main(argv: list[str]) -> int:
    """`data` : échoue si un fichier est invalide. `data --invalid-paths` : liste les fichiers invalides (code 0)."""
    args = [a for a in argv if not a.startswith("--")]
    data_dir = Path(args[0] if args else "data")
    if "--invalid-paths" in argv:
        for e in validate_dir(data_dir):
            print(e.split(": ", 1)[0])
        return 0
    errors = validate_dir(data_dir)
    for e in errors:
        print(e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
