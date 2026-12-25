"""The fixtures of session S6."""

import pytest

from app.settings import settings
from tests.turns.support import loaded, run_as, suggester_prompt, web

__all__ = ["loaded", "run_as", "suggester_prompt", "web"]


@pytest.fixture(autouse=True)
def no_filling(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test sees what the model and the rules give. The tests of the filling turn it on."""
    monkeypatch.setattr(settings, "suggestions_least", 0)
