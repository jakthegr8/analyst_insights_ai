"""Every model of `app/models/` matches its schema of the contract."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.models import acceptance, answer, api, input, loading, notes, records
from app.models.base import Model
from tests.contract.schemas import SCHEMA_FILES, api_description, check, check_api, schema_file

# Definition of a schema file to its model. None: a text or a list of values, with no model.
MODELS: dict[str, dict[str, type[Model] | None]] = {
    "input": {
        "company_key": None,
        "date": None,
        "date_time": None,
        "research_area": None,
        "company": input.Company,
        "analyst": input.Analyst,
        "coverage_row": input.CoverageRow,
        "restricted_row": input.RestrictedRow,
        "entitlement_row": input.EntitlementRow,
        "rating": input.Rating,
        "account": input.Account,
        "agent_token": input.AgentToken,
        "publishing_record": input.PublishingRecord,
        "starter_template": input.StarterTemplate,
        "estimate_row": input.EstimateRow,
        "model_score_row": input.ModelScoreRow,
        "glossary_term": input.GlossaryTerm,
    },
    "answer": {
        "router_output": answer.RouterOutput,
        "plan": answer.Plan,
        "fact": answer.Fact,
        "claim": answer.Claim,
        "suggestion_candidate": answer.SuggestionCandidate,
        "suggestion": answer.Suggestion,
        "source": answer.Source,
        "block": answer.Block,
        "decline": answer.Decline,
        "checks": answer.Checks,
        "turn": answer.Turn,
    },
    "loading": {
        "passage": loading.Passage,
        "stored_part": loading.StoredPart,
        "passage_file": loading.PassageFile,
        "box_reading": loading.BoxReading,
        "report_box": loading.ReportBox,
        "first_pages": loading.FirstPages,
        "report_results": loading.ReportResults,
        "release": loading.Release,
        "catalog_document": loading.CatalogDocument,
        "review_item": loading.ReviewItem,
        "review_closure": loading.ReviewClosure,
        "run_start": loading.RunStart,
        "load_outcome": loading.LoadOutcome,
        "fetch_job": loading.FetchJob,
        "load_job": loading.LoadJob,
    },
    "records": {
        "clause": records.ClauseModel,
        "claim_result": records.ClaimResult,
        "turn_record": records.TurnRecord,
        "turn_index": records.TurnIndex,
        "hidden_conversation": records.HiddenConversation,
        "event_record": records.EventRecord,
        "admin_event": records.AdminEvent,
        "policy_event": records.PolicyEvent,
    },
    "acceptance": {
        "acceptance_case": acceptance.AcceptanceCase,
        "acceptance_result": acceptance.AcceptanceResult,
    },
    "notes": {
        "company": api.CompanyOption,
        "note": notes.Note,
        "part": notes.Part,
        "note_passage": notes.NotePassage,
        "note_passages": notes.NotePassages,
        "note_quote": notes.NoteQuote,
        "proposal": notes.Proposal,
        "refused_value": notes.RefusedValue,
        "input_name": None,
        "model_input": notes.ModelInput,
        "nav_model": notes.NavModel,
        "nav_result": notes.NavResult,
        "draft_section": notes.DraftSection,
        "draft_sentence": notes.DraftSentence,
        "draft_source": notes.DraftSource,
        "draft": notes.Draft,
        "note_turn": notes.NoteTurn,
    },
}

# Schema of the API description to its model. `StreamEvent` has none: an event of the
# stream is a name and its data, and the data is a model of the answer schema or a small object.
API_MODELS: dict[str, type[Model] | None] = {
    "Error": api.Error,
    "SignInRequest": api.SignInRequest,
    "PasswordChangeRequest": api.PasswordChangeRequest,
    "User": api.User,
    "SessionState": api.SessionState,
    "SpeechRequest": api.SpeechRequest,
    "Transcription": api.Transcription,
    "TurnRequest": api.TurnRequest,
    "TurnAccepted": api.TurnAccepted,
    "FeedbackRequest": api.FeedbackRequest,
    "ConversationSummary": api.ConversationSummary,
    "CompanyOption": api.CompanyOption,
    "ReportListItem": api.ReportListItem,
    "ReportList": api.ReportList,
    "ReportFacets": api.ReportFacets,
    "AnalystOption": api.AnalystOption,
    "KeyFact": api.KeyFact,
    "ReportDetail": api.ReportDetail,
    "CoverageRow": api.CoverageListRow,
    "CoverageList": api.CoverageList,
    "MyList": api.MyList,
    "BriefItem": api.BriefItem,
    "Brief": api.Brief,
    "ResultsSource": api.ResultsSource,
    "ResultsQuarter": api.ResultsQuarter,
    "ResultsComparison": api.ResultsComparison,
    "ResultsFigure": api.ResultsFigure,
    "ResultsDriver": api.ResultsDriver,
    "ResultsRow": api.ResultsRow,
    "ResultsSeason": api.ResultsSeason,
    "ResultsReport": api.ResultsReport,
    "ResultsReason": api.ResultsReason,
    "ResultsChange": api.ResultsChange,
    "ResultsOneOff": api.ResultsOneOff,
    "ResultsConflict": api.ResultsConflict,
    "ResultsSegmentRow": api.ResultsSegmentRow,
    "ResultsSegments": api.ResultsSegments,
    "ResultsWatch": api.ResultsWatch,
    "ResultsGuidance": api.ResultsGuidance,
    "ResultsPoint": api.ResultsPoint,
    "ResultsHistory": api.ResultsHistory,
    "ResultsDetail": api.ResultsDetail,
    "NoteItem": notes.NoteItem,
    "NoteSummary": notes.NoteSummary,
    "NoteLimits": notes.NoteLimits,
    "NoteList": notes.NoteList,
    "NoteUse": notes.NoteUse,
    "NoteDetail": notes.NoteDetail,
    "NoteChange": notes.NoteChange,
    "ModelSummary": notes.ModelSummary,
    "ModelList": notes.ModelList,
    "ModelRequest": notes.ModelRequest,
    "InputChange": notes.InputChange,
    "ModelChange": notes.ModelChange,
    "ModelDetail": notes.ModelDetail,
    "DraftRequest": notes.DraftRequest,
    "DraftSummary": notes.DraftSummary,
    "DraftList": notes.DraftList,
    "DraftDetail": notes.DraftDetail,
    "StreamEvent": None,
}

FILE_CASES = [(file, name) for file, names in MODELS.items() for name in names]


def _names(model: type[Model]) -> tuple[set[str], set[str]]:
    """The JSON names of the fields of a model, and those that are mandatory."""
    fields = {field.alias or name: field for name, field in model.model_fields.items()}
    return set(fields), {name for name, field in fields.items() if field.is_required()}


def _same_fields(model: type[Model], schema: dict[str, Any]) -> None:
    names, mandatory = _names(model)
    assert names == set(schema["properties"]), "the model and the schema have other fields"
    assert mandatory == set(schema.get("required", [])), "other fields are mandatory"
    assert schema.get("additionalProperties") is False
    assert model.model_config.get("extra") == "forbid"


def _holds(value: Any, example: Any) -> bool:
    """True when `value` holds everything of `example`: a model may add an empty default."""
    if isinstance(example, dict):
        return isinstance(value, dict) and all(
            key in value and _holds(value[key], item) for key, item in example.items()
        )
    if isinstance(example, list):
        return (
            isinstance(value, list)
            and len(value) == len(example)
            and all(_holds(a, b) for a, b in zip(value, example, strict=True))
        )
    return bool(value == example)


def test_every_definition_of_the_contract_is_listed() -> None:
    for file in SCHEMA_FILES:
        assert set(schema_file(file)["$defs"]) == set(MODELS[file]), file
    assert set(api_description()["components"]["schemas"]) == set(API_MODELS)


@pytest.mark.parametrize(("file", "name"), FILE_CASES)
def test_a_model_has_the_fields_of_its_schema(file: str, name: str) -> None:
    model = MODELS[file][name]
    if model is not None:
        _same_fields(model, schema_file(file)["$defs"][name])


@pytest.mark.parametrize(("file", "name"), FILE_CASES)
def test_a_model_reads_and_writes_the_examples_of_its_schema(file: str, name: str) -> None:
    model = MODELS[file][name]
    examples = schema_file(file)["$defs"][name].get("examples", [])
    if model is None:
        return
    assert examples, "a schema with no example cannot be checked"
    for example in examples:
        check(file, name, example)  # the example itself is valid
        written = model.model_validate(example).as_json()
        check(file, name, written)
        assert _holds(written, example)


@pytest.mark.parametrize("name", sorted(API_MODELS))
def test_an_api_model_matches_its_schema(name: str) -> None:
    model = API_MODELS[name]
    if model is None:
        return
    schema = api_description()["components"]["schemas"][name]
    _same_fields(model, schema)
    for example in schema.get("examples", []):
        check_api(name, example)
        written = model.model_validate(example).as_json()
        check_api(name, written)
        assert _holds(written, example)


@pytest.mark.parametrize(("file", "name"), FILE_CASES)
def test_a_model_takes_no_unknown_field(file: str, name: str) -> None:
    model = MODELS[file][name]
    if model is None:
        return
    example = schema_file(file)["$defs"][name]["examples"][0]
    with pytest.raises(ValidationError):
        model.model_validate({**example, "not_in_the_contract": 1})


def test_the_label_of_a_turn_is_the_fixed_text() -> None:
    example = schema_file("answer")["$defs"]["turn"]["examples"][0]
    with pytest.raises(ValidationError):
        answer.Turn.model_validate({**example, "label": "Another text."})
