"""The env table in docs/configuration.md must list every environment variable the app reads (and example.env must too)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"\b(?:FRAME_[A-Z0-9_]+|IMMICH_[A-Z0-9_]+|TZ)\b")


def _table_names() -> set[str]:
    rows = [ln for ln in (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8").splitlines() if ln.startswith("| `")]
    return {m.group(1) for ln in rows if (m := re.match(r"\| `([A-Z0-9_]+)`", ln))}


def test_every_env_var_in_config_py_is_in_the_configuration_table():
    source = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    read = {n for n in NAME.findall(source) if n != "TZ"}
    missing = sorted(read - _table_names())
    assert not missing, f"Add to the docs/configuration.md env table: {missing}"


def test_every_variable_in_example_env_is_in_the_configuration_table():
    names = set(re.findall(r"^([A-Z][A-Z0-9_]*)=", (ROOT / "example.env").read_text(encoding="utf-8"), re.M))
    missing = sorted(names - _table_names())
    assert not missing, f"Add to the docs/configuration.md env table: {missing}"
