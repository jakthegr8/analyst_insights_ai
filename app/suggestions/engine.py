"""Follow-up suggestions and starters. Stub: S6 builds it (docs/specs/07-suggestions.md).

Neither function ever raises: no suggestion is better than a late or a weak one.
"""

from typing import Literal

from app.answer.pipeline import TurnContext, TurnOutcome
from app.models.answer import Suggestion
from app.models.api import User


async def suggest(context: TurnContext, turn: TurnOutcome) -> list[Suggestion]:
    """Up to 3 follow-up questions for an answered turn. Empty for any other turn."""
    return []


async def starters(
    user: User, screen: Literal["ask", "report", "coverage"], document_id: str | None
) -> list[Suggestion]:
    """Up to 3 starter questions for a screen, filled from the templates."""
    return []
