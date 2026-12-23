"""Models of `contracts/schemas/acceptance.schema.json`: acceptance cases and results."""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from app.models.base import DocumentId, Model

Grading = Literal["exact", "numeric", "rubric"]


class AcceptanceCase(Model):
    id: str = Field(pattern=r"^[a-z]{3}-[^\s]{1,60}$")
    category: str
    personas: list[Annotated[str, StringConstraints(pattern=r"^P[0-9]{2}$")]] = Field(min_length=1)
    question: str = Field(min_length=1, max_length=2000)
    expected: dict[str, Any]
    must_not: list[str]
    grading: Grading
    needs: list[Literal["report", "coverage"]] = Field(min_length=1)
    document_id: DocumentId | None = Field(default=None, exclude_if=lambda value: value is None)


class FieldResult(Model):
    name: str
    grader: str | None
    result: Literal["pass", "fail", "needs_person", "not_graded"]


class AcceptanceResult(Model):
    run_id: str
    case_id: str
    persona: str
    turn_id: str | None
    grading: Grading
    verdict: Literal["pass", "fail", "needs_person"]
    grounded: bool
    fields: list[FieldResult]
    failures: list[str]
    answer_text: str
