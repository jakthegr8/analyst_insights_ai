"""Check a value against the contract. For the tests of every session.

from tests.contract.schemas import check, check_api

check("answer", "turn", turn.as_json())      # contracts/schemas/answer.schema.json
check_api("SessionState", reply.json())       # contracts/openapi.yaml
"""

import json
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
# The contract files refer to each other by relative paths. This base makes them absolute.
BASE = "https://contracts.invalid/"
SCHEMA_FILES = ("input", "answer", "loading", "records", "acceptance", "notes")


@cache
def schema_file(name: str) -> dict[str, Any]:
    """`contracts/schemas/<name>.schema.json`."""
    loaded: dict[str, Any] = json.loads((CONTRACTS / "schemas" / f"{name}.schema.json").read_text())
    return loaded


@cache
def api_description() -> dict[str, Any]:
    """`contracts/openapi.yaml`."""
    loaded: dict[str, Any] = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text())
    return loaded


@cache
def _registry() -> Registry[Any]:
    resources = [
        (f"{BASE}schemas/{name}.schema.json", schema_file(name)) for name in SCHEMA_FILES
    ] + [(f"{BASE}openapi.yaml", api_description())]
    return Registry().with_resources(
        (uri, Resource.from_contents(contents, default_specification=DRAFT202012))
        for uri, contents in resources
    )


def _check(ref: str, value: Any) -> None:
    validator = Draft202012Validator({"$ref": ref}, registry=_registry())
    errors = sorted(validator.iter_errors(value), key=lambda error: list(error.absolute_path))
    assert not errors, "\n".join(
        f"{'/'.join(map(str, error.absolute_path)) or '(top)'}: {error.message}" for error in errors
    )


def check(file: str, definition: str, value: Any) -> None:
    """Fail unless `value` is valid against `$defs/<definition>` of a schema file."""
    _check(f"{BASE}schemas/{file}.schema.json#/$defs/{definition}", value)


def check_api(schema: str, value: Any) -> None:
    """Fail unless `value` is valid against `components/schemas/<schema>` of the API description."""
    _check(f"{BASE}openapi.yaml#/components/schemas/{schema}", value)
