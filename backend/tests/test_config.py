import runpy
from pathlib import Path

import pytest

CONFIG = Path(__file__).parents[1] / "app" / "config.py"


def load_config() -> dict:
    """Run config.py from scratch, so each test sees its own environment."""
    return runpy.run_path(str(CONFIG))


def test_default_model_is_gemma(monkeypatch):
    monkeypatch.delenv("GEMMA_MODEL_OVERRIDE", raising=False)
    assert load_config()["GEMMA_MODEL"] == "gemma-4-31b-it"


def test_model_can_be_overridden_with_another_gemma(monkeypatch):
    monkeypatch.setenv("GEMMA_MODEL_OVERRIDE", "gemma-4-26b-a4b-it")
    assert load_config()["GEMMA_MODEL"] == "gemma-4-26b-a4b-it"


def test_non_gemma_model_is_refused(monkeypatch):
    monkeypatch.setenv("GEMMA_MODEL_OVERRIDE", "other-model")
    with pytest.raises(RuntimeError, match="other-model"):
        load_config()


def test_frontend_origin_is_added_to_cors(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://example.test")
    assert load_config()["CORS_ORIGINS"] == ["http://localhost:5173", "https://example.test"]
