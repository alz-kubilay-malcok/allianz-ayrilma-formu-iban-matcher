import os
from pathlib import Path

import pytest

SCENARIOS = {
    "Bireysel Aynı Iban": {"target_key": "iban_match", "expected": True},
    "Bireysel Farklı Iban": {"target_key": "iban_match", "expected": False},
    "Kurumsal Aynı Iban": {"target_key": "iban_match", "expected": True},
    "Kurumsal Farklı Iban": {"target_key": "iban_match", "expected": False},
}


def _data_dir() -> Path | None:
    raw = os.getenv("TEST_DATA_DIR")
    if not raw:
        return None
    path = Path(raw)
    return path if path.exists() else None


@pytest.mark.skipif(_data_dir() is None, reason="TEST_DATA_DIR is not set")
def test_scenario_folders_exist():
    data_dir = _data_dir()
    missing = [name for name in SCENARIOS if not (data_dir / name).is_dir()]
    assert not missing, f"Missing scenario folders: {missing}"
