import json

from pipeline.validate import validate_dir


def test_validate_detects_bad_file(tmp_path):
    (tmp_path / "front").mkdir()
    (tmp_path / "front/weekly.json").write_text(json.dumps({"weeks": [{"week": "bad"}]}))
    errors = validate_dir(tmp_path)
    assert len(errors) == 1 and "front/weekly.json" in errors[0]


def test_validate_accepts_good_and_ignores_unknown(tmp_path):
    (tmp_path / "front").mkdir()
    (tmp_path / "front/weekly.json").write_text(json.dumps({"weeks": []}))
    (tmp_path / "meta.json").write_text("{}")
    assert validate_dir(tmp_path) == []


def test_cli_lists_invalid_paths(tmp_path, capsys):
    from pipeline.validate import main
    (tmp_path / "front").mkdir()
    (tmp_path / "front/weekly.json").write_text('{"weeks": [{"week": "bad"}]}')
    assert main([str(tmp_path), "--invalid-paths"]) == 0
    assert capsys.readouterr().out.strip() == "front/weekly.json"
