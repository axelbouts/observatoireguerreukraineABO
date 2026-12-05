"""Valide les fichiers de /data contre leur JSON Schema. python -m pipeline.validate data"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import jsonschema

SCHEMAS = Path(__file__).with_name("schemas")
RULES = [
    ("front/daily/*.geojson", "front_snapshot.schema.json"),
    ("front/isw.geojson", "front_snapshot.schema.json"),
    ("front/weekly.json", "front_weekly.schema.json"),
    ("strikes/daily.json", "strikes.schema.json"),
]


def validate_dir(data_dir: Path) -> list[str]:
    errors = []
    for pattern, schema_name in RULES:
        schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
        for path in sorted(Path(data_dir).glob(pattern)):
            rel = path.relative_to(data_dir).as_posix()
            try:
                jsonschema.validate(json.loads(path.read_text(encoding="utf-8")), schema)
            except (json.JSONDecodeError, jsonschema.ValidationError) as exc:
                errors.append(f"{rel}: {str(exc).splitlines()[0]}")
    return errors


def main(argv: list[str]) -> int:
    errors = validate_dir(Path(argv[0] if argv else "data"))
    for e in errors:
        print(e, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
