"""Shared test setup.

Tests marked `ollama` call the real local model. They are skipped when Ollama
isn't reachable, so the rest of the suite also runs on machines (and in CI)
without it. Run only them with `pytest -m ollama`.
"""

import httpx
import pytest

from app import config


def _ollama_reachable() -> bool:
    try:
        response = httpx.get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=2)
    except httpx.HTTPError:
        return False
    if response.status_code != 200:
        return False
    try:
        models = {
            model.get("name") for model in response.json().get("models", [])
        }
    except (ValueError, AttributeError):
        return False
    # Ollama lists a model pulled without a tag as "<name>:latest".
    return bool(
        {config.OLLAMA_MODEL, f"{config.OLLAMA_MODEL}:latest"} & models
    )


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "ollama: calls the real local Ollama model"
    )


def pytest_collection_modifyitems(config, items):
    live = [item for item in items if "ollama" in item.keywords]
    if not live or _ollama_reachable():
        return
    skip = pytest.mark.skip(reason="Ollama or its model isn't available")
    for item in live:
        item.add_marker(skip)
