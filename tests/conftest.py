import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def sample(tmp_path_factory):
    from asksql import sampledb
    from datetime import date
    target = tmp_path_factory.mktemp("db") / "sample.db"
    sampledb.build(target, end=date(2026, 12, 26), log=lambda m: None)
    return target


@pytest.fixture()
def no_keys(monkeypatch, tmp_path):
    from asksql import paths
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(paths, "DATA", tmp_path / "data")
    monkeypatch.setattr(paths, "SETTINGS", tmp_path / ".env")
    return tmp_path
