"""The API description of the application object is that of `contracts/openapi.yaml`.

The test reads the description from the application object: no route serves it.
"""

from typing import Any

import pytest

from app.main import create_app
from tests.contract.schemas import api_description, schema_file

METHODS = ("get", "put", "post", "delete", "patch", "head", "options")
# What a parameter schema says about the values it takes.
RULES = ("type", "enum", "pattern", "minLength", "maxLength", "minimum", "maximum", "default")


def _resolve(document: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """Follow a reference: inside the document, or into a schema file of the contract."""
    while "$ref" in node:
        file, _, pointer = node["$ref"].partition("#/")
        if file:
            document = schema_file(file.removeprefix("schemas/").removesuffix(".schema.json"))
        target: Any = document
        for part in pointer.split("/"):
            target = target[part]
        node = target
    return node


def _plain(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """A schema with "or null" taken away: an optional parameter is simply left out."""
    schema = _resolve(document, schema)
    for key in ("anyOf", "oneOf"):
        choices = [_resolve(document, c) for c in schema.get(key, []) if c != {"type": "null"}]
        if len(choices) == 1:
            schema = {**{k: v for k, v in schema.items() if k != key}, **choices[0]}
    return schema


def _rules(document: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    plain = _plain(document, schema)
    rules = {name: plain[name] for name in RULES if plain.get(name) is not None}
    if "enum" in rules:
        rules.pop("type", None)  # the contract writes an enum without its type
    if plain.get("format") == "date":
        rules["format"] = "date"
    return rules


def _shape(document: dict[str, Any], schema: dict[str, Any]) -> tuple[list[str], list[str]]:
    """The fields of an object schema, and those that are mandatory."""
    plain = _plain(document, schema)
    return sorted(plain.get("properties", {})), sorted(plain.get("required", []))


def _operations(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """`operationId` to what the contract fixes of the operation."""
    found: dict[str, dict[str, Any]] = {}
    for path, item in document["paths"].items():
        for method in METHODS:
            if method not in item:
                continue
            operation = item[method]
            parameters = {}
            for parameter in item.get("parameters", []) + operation.get("parameters", []):
                parameter = _resolve(document, parameter)
                parameters[f"{parameter['in']}:{parameter['name']}"] = {
                    "required": parameter.get("required", False),
                    **_rules(document, parameter.get("schema", {})),
                }
            body = None
            if "requestBody" in operation:
                request = _resolve(document, operation["requestBody"])
                body = {
                    "required": request.get("required", False),
                    "fields": {
                        kind: _shape(document, value["schema"])
                        for kind, value in request["content"].items()
                    },
                }
            responses = {}
            for code, response in operation["responses"].items():
                content = _resolve(document, response).get("content", {})
                responses[str(code)] = {
                    kind: _shape(document, value.get("schema", {}))
                    for kind, value in content.items()
                }
            found[operation["operationId"]] = {
                "path": path,
                "method": method,
                "signed_in": operation.get("security", document.get("security", [])) != [],
                "parameters": parameters,
                "body": body,
                "responses": responses,
            }
    return found


CONTRACT = _operations(api_description())
BUILT = _operations(create_app().openapi())


def test_the_application_has_the_operations_of_the_contract() -> None:
    assert sorted(BUILT) == sorted(CONTRACT)


@pytest.mark.parametrize("operation_id", sorted(CONTRACT))
def test_an_operation_is_as_the_contract_gives_it(operation_id: str) -> None:
    built, contract = BUILT[operation_id], CONTRACT[operation_id]
    assert (built["method"], built["path"]) == (contract["method"], contract["path"])
    assert built["signed_in"] == contract["signed_in"]
    assert built["parameters"] == contract["parameters"]
    assert built["body"] == contract["body"]
    assert sorted(built["responses"]) == sorted(contract["responses"]), "response codes"
    assert built["responses"] == contract["responses"]


def test_the_session_cookie_is_the_security_scheme() -> None:
    built = create_app().openapi()["components"]["securitySchemes"]
    assert built == api_description()["components"]["securitySchemes"]


def test_the_documentation_pages(client: Any) -> None:
    """Scenario: The documentation pages (docs/specs/03-accounts-and-sessions.md)."""
    unknown = client.get("/no-such-path")
    for path in ("/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"):
        reply = client.get(path)
        assert (reply.status_code, reply.json()) == (unknown.status_code, unknown.json()), path
