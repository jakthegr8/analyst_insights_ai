"""The Azure models: every model call, on one Microsoft Foundry resource.

Rules: docs/specs/15-azure-adapters.md. Chat and embedding calls go to the model deployments
through the `/openai/v1/` routes of the resource, which need no version in the address. Prompt
Shields and the personal-data check are REST routes of the same resource. The sign-in is
Microsoft Entra ID: nothing here reads a key.

Needs `jsonschema` at run time: the adapter validates each reply against the schema of the call.
"""

import asyncio
import json
from base64 import b64encode
from collections.abc import AsyncIterable, AsyncIterator, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any, get_args

import tiktoken
from azure.core.exceptions import AzureError
from azure.identity.aio import get_bearer_token_provider
from jsonschema import Draft202012Validator
from openai import DEFAULT_CONNECTION_LIMITS, AsyncOpenAI, DefaultAsyncHttpx2Client, OpenAIError
from openai.lib import rate_limit_retry_budget
from openai.types import CompletionUsage
from openai.types.chat import (
    ChatCompletionChunk,
    ChatCompletionContentPartParam,
    ChatCompletionMessageParam,
)
from openai.types.shared_params import ResponseFormatJSONSchema
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from app import prompts
from app.adapters._azure import AI_SCOPE, IDLE_S, AiRest, credential, unavailable
from app.settings import settings
from contracts.ports import (
    PersonalDataResult,
    PersonalDataSpan,
    Role,
    ShieldResult,
    StreamItem,
    StructuredReply,
    Unavailable,
    Usage,
)

_SERVICE = "The model service"
_DEPLOYMENTS = (*get_args(Role), "support", "embedding")
_TIMEOUT_S = 30.0  # a question waits for the call
# The two checks of a question take about 0.1 s. One took 19 s at the service (2026-12-28).
_CHECK_AGAIN_S = 1.0
_LOAD_TIMEOUT_S = 120.0  # these two roles run at load, on the text of a whole report
_LOAD_ROLES = ("describer", "summariser")
# How long a question waits when a deployment has had its tokens of the minute. The service often
# asks for 60 seconds, and the library would wait them twice: the user gets the passages sooner.
# shortcut: `support` and `embed` still wait as long as the service asks, because a load uses them
# too. Tell the two uses apart when a record shows a question that waited there.
_RATE_WAIT_S = 10.0
# A call of the load is tried more often: a run of several reports at once meets the limit of
# the deployment, and a report that is loaded with no description is not loaded again.
_LOAD_TRIES = 6
# The most tokens of one reply. No reply of the core comes near it: it bounds what a reply that
# runs away costs, and such a reply is a fault.
_REPLY_MAX_TOKENS = 8_000
# The most stable reply that the service gives. Without it a call samples at the default of the
# service, and one question is then routed and answered in different ways from run to run.
# shortcut: a reasoning model refuses a temperature, so a deployment of one fails at its first
# call; make this a setting of the deployment when such a model is used.
_TEMPERATURE = 0

# shortcut: 36 texts a call, because 36 texts of the largest size (8,192 tokens) stay under the
# 300,000 tokens of one call with no token count. Fill a call by its tokens (up to 2,048 texts)
# when the number of calls slows a load.
_EMBED_TEXTS = 36

_SHIELD_ROUTE = "/contentsafety/text:shieldPrompt"
_SHIELD_VERSION = "2024-09-01"
_SHIELD_DOCUMENTS = 5  # in one call
# shortcut: characters as Python counts them; the documentation does not say how the service
# counts. Lower the number if a text with many emoji near the limit gets a status of 400.
_SHIELD_CHARS = 10_000  # of all documents of one call

_PII_ROUTE = "/language/:analyze-text"
_PII_VERSION = "2025-11-01"
_PII_DOCUMENTS = 5  # in one call
_PII_CHARS = 5_000  # the limit is 5,120 text elements, and a text element is a character or more
_PII_OVERLAP = 100  # a number that is cut at the end of one part is whole in the next
# The categories that the service is asked for, and the kind of the contract for each. No name
# of a person, an organisation or a place, no phone number and no date: a finding ends the turn.
_PII_KINDS = {
    "CreditCardNumber": "card_number",
    "EUDebitCardNumber": "card_number",
    "BankAccountNumber": "bank_account",
    "USBankAccountNumber": "bank_account",
    "CABankAccountNumber": "bank_account",
    "InternationalBankingAccountNumber": "bank_account",
    "USSocialSecurityNumber": "government_id",
    "USIndividualTaxpayerIdentification": "government_id",
    "USUKPassportNumber": "government_id",
    "USDriversLicenseNumber": "government_id",
    "CASocialInsuranceNumber": "government_id",
    "CAPassportNumber": "government_id",
    "CADriversLicenseNumber": "government_id",
    "PassportNumber": "government_id",
    "DriversLicenseNumber": "government_id",
}

_SUPPORT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["missing", "score"],
    "properties": {
        "missing": {"type": "string"},
        "score": {"type": "number", "minimum": 0, "maximum": 1},
    },
}

# What the structured-output mode of the service does not enforce.
_NOT_ENFORCED = (
    "minLength",
    "maxLength",
    "pattern",
    "format",
    "minimum",
    "maximum",
    "multipleOf",
    "minItems",
    "maxItems",
    "uniqueItems",
)
_KINDS = {str: "string", bool: "boolean", int: "integer", float: "number"}
_JSON = json.JSONDecoder()


@cache
def _contract_files() -> Registry[Any]:
    """The schema files of the contract, by file name: a schema of a call may refer to one."""
    folder = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
    return Registry().with_resources(
        (
            file.name,
            Resource.from_contents(
                json.loads(file.read_text(encoding="utf-8")), default_specification=DRAFT202012
            ),
        )
        for file in folder.glob("*.schema.json")
    )


def service_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """The schema in the form that the structured-output mode of the service takes.

    The service takes `type`, `properties`, `items`, `enum`, `anyOf` and a description. Every
    property must be required, and no other property is allowed. So:

    - a reference becomes the definition that it names, also one in another contract file;
    - `oneOf` becomes `anyOf`, and `const` becomes `enum`;
    - "or null" in an `enum` becomes a choice with the type `null`;
    - a limit that the service does not enforce (a length, a pattern, a number of items) moves
      into the description, for the model to read.

    The reply is validated against the schema as it was passed in, so every limit still holds.

    shortcut: a schema that refers to itself never ends here. No schema of the core does; keep
    such a reference in place when one does.
    """
    root = Resource.from_contents(schema, default_specification=DRAFT202012)
    return _strict(schema, _contract_files().resolver_with_root(root))


def _strict(schema: Mapping[str, Any], resolver: Any) -> dict[str, Any]:
    # `resolver` is the resolver of `referencing`; the library does not export its class.
    if "$ref" in schema:
        found = resolver.lookup(schema["$ref"])
        return _strict(found.contents, found.resolver)
    out: dict[str, Any] = {key: schema[key] for key in ("type", "description") if key in schema}
    if "properties" in schema:
        out["properties"] = {
            name: _strict(part, resolver) for name, part in schema["properties"].items()
        }
        out["required"] = list(schema["properties"])
        out["additionalProperties"] = False
    if "items" in schema:
        out["items"] = _strict(schema["items"], resolver)
    choices = [_strict(part, resolver) for part in schema.get("anyOf", schema.get("oneOf", ()))]
    values = schema.get("enum", [schema["const"]] if "const" in schema else None)
    if values is not None:
        named = [value for value in values if value is not None]
        kinds = sorted({_KINDS[type(value)] for value in named})
        choice = {"type": kinds[0] if len(kinds) == 1 else kinds, "enum": named}
        if len(named) == len(values):
            out |= choice
        else:
            out.pop("type", None)
            choices = [choice, {"type": "null"}]
    if choices:
        out["anyOf"] = choices
    limits = {key: schema[key] for key in _NOT_ENFORCED if key in schema}
    if limits:
        out["description"] = f"{schema.get('description', '')} Limits: {json.dumps(limits)}".strip()
    return out


def _validator(schema: Mapping[str, Any]) -> Draft202012Validator:
    return Draft202012Validator(schema, registry=_contract_files())


def _checked(data: Any, validator: Draft202012Validator) -> Any:
    """The reply, when it is valid against the schema of the call. A reply is never repaired."""
    error = next(validator.iter_errors(data), None)
    if error is not None:
        # The place only: the words of a reply do not go into an error.
        raise Unavailable(f"The reply of the model is not valid at {error.json_path}")
    return data


def _format(sent: dict[str, Any]) -> ResponseFormatJSONSchema:
    """The request for a reply that follows `sent`: a schema in the form of the service."""
    return {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": sent}}


def _messages(
    system: str, user: str, images: Sequence[bytes] = ()
) -> list[ChatCompletionMessageParam]:
    if not images:
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]
    parts: list[ChatCompletionContentPartParam] = [{"type": "text", "text": user}]
    for image in images:
        kind = "png" if image.startswith(b"\x89PNG") else "jpeg"
        url = f"data:image/{kind};base64,{b64encode(image).decode()}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return [{"role": "system", "content": system}, {"role": "user", "content": parts}]


def _usage(deployment: str, model: str, usage: CompletionUsage | None) -> Usage:
    """`model` is the deployment, which has the price. `model_version` is what the service
    reports for the call: the name of the model with its version."""
    if usage is None:
        raise Unavailable(f"{_SERVICE} gave no token counts for the call")
    # shortcut: a write to the prompt cache is not counted: the models in use bill none. Read
    # `cache_write_tokens` as well when a deployment gets a model that bills its cache writes.
    details = usage.prompt_tokens_details
    cached = (details.cached_tokens if details else 0) or 0  # the service may leave either out
    cached = min(max(cached, 0), usage.prompt_tokens)  # a part of the input: never a cost under 0
    return Usage(deployment, model, usage.prompt_tokens, usage.completion_tokens, cached)


async def read_items(
    chunks: AsyncIterable[ChatCompletionChunk], item_schema: Mapping[str, Any], deployment: str
) -> AsyncIterator[StreamItem]:
    """The items of a streamed `{"items": [...]}`: each one when its whole object arrived.

    The last item holds the usage. A stream that ends with no `stop` raises `Unavailable`: the
    content filter stopped it (`content_filter`), the reply was cut (`length`), or it broke. So
    does a stream that ends with `stop` and holds no whole list: the model refused to answer.
    """
    validator = _validator(item_schema)
    text, at, model = "", 0, ""
    usage: CompletionUsage | None = None
    finish: str | None = None
    async for chunk in chunks:
        model, usage = chunk.model or model, chunk.usage or usage
        for choice in chunk.choices:
            finish = choice.finish_reason or finish
            text += choice.delta.content or ""
        at = at or text.find("[") + 1  # the list opens at the first bracket
        while at:
            while at < len(text) and text[at] in " \t\r\n,":
                at += 1
            try:
                item, at = _JSON.raw_decode(text, at)
            except ValueError:
                break  # the next object is not whole yet, or the list ended
            yield StreamItem(_checked(item, validator))
    if finish != "stop":
        raise Unavailable(f"{_SERVICE} ended the stream early: {finish or 'no end'}")
    try:
        whole = json.loads(text)
    except ValueError:
        whole = None  # a refusal has no text; a list can end in the middle of an item
    if not isinstance(whole, dict) or not isinstance(whole.get("items"), list):
        raise Unavailable(f"{_SERVICE} gave no whole list of items")
    yield StreamItem(None, _usage(deployment, model, usage))


def _shield_calls(documents: Sequence[str]) -> list[list[tuple[int, str]]]:
    """The documents of each call, in order, each with its place in `documents`.

    A call holds at most 5 documents and 10,000 characters. A longer document is cut, and an
    empty one is in no call. There is always one call, for the question.

    shortcut: an attack that lies across a cut is not seen whole. Cut with an overlap when the
    core passes documents of that length.
    """
    calls: list[list[tuple[int, str]]] = [[]]
    for place, document in enumerate(documents):
        for start in range(0, len(document), _SHIELD_CHARS):
            part = document[start : start + _SHIELD_CHARS]
            size = sum(len(text) for _, text in calls[-1])
            if len(calls[-1]) == _SHIELD_DOCUMENTS or size + len(part) > _SHIELD_CHARS:
                calls.append([])
            calls[-1].append((place, part))
    return calls


def _shield_result(
    count: int, calls: Sequence[Sequence[tuple[int, str]]], bodies: Sequence[Any]
) -> ShieldResult:
    """One flag for the question and one for each document, from the replies of the calls."""
    in_question, flags = False, [False] * count
    try:
        for call, body in zip(calls, bodies, strict=True):
            in_question = in_question or bool(body["userPromptAnalysis"]["attackDetected"])
            # The service may leave the list out when the call held no document.
            for (place, _), found in zip(call, body.get("documentsAnalysis") or [], strict=True):
                flags[place] = flags[place] or bool(found["attackDetected"])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Unavailable("Prompt Shields gave a reply that cannot be read") from None
    return ShieldResult(in_question, tuple(flags))


def _spans(bodies: Sequence[Any]) -> PersonalDataResult:
    """The findings of the replies, in text order. The `id` of a part is where it starts."""
    found = []
    try:
        for body in bodies:
            if body["results"].get("errors"):
                raise Unavailable("The personal-data service did not read a part of the text")
            for part in body["results"]["documents"]:
                for entity in part["entities"]:
                    start = int(part["id"]) + entity["offset"]
                    kind = _PII_KINDS.get(entity["category"], "other")
                    found.append(PersonalDataSpan(start, start + entity["length"], kind))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Unavailable("The personal-data service gave a reply that cannot be read") from None
    spans: list[PersonalDataSpan] = []
    for span in sorted(found, key=lambda span: (span.start, -span.end)):
        if spans and span.start < spans[-1].end:
            # Two findings that overlap become one, so that no digit of either is left.
            last = spans.pop()
            span = PersonalDataSpan(last.start, max(last.end, span.end), last.category)
        spans.append(span)
    return PersonalDataResult(tuple(spans))


@cache
def _encoding() -> tiktoken.Encoding:
    """The encoding of the embedding models. Its file is fetched once and kept on the disk."""
    return tiktoken.get_encoding("cl100k_base")


def _count(text: str) -> int:
    # Words of a report that look like a control token are counted as plain text.
    return len(_encoding().encode(text, disallowed_special=()))


class AzureModels:
    def __init__(self, ai_url: str, deployments: Mapping[str, str]) -> None:
        missing = [name for name in _DEPLOYMENTS if not deployments.get(name)]
        if missing:
            raise ValueError(f"`azure_deployments` names no deployment for: {', '.join(missing)}")
        self._deployments = dict(deployments)
        self._support_prompt = prompts.system_prompt("support")[1]
        self._client = AsyncOpenAI(
            base_url=f"{ai_url.rstrip('/')}/openai/v1/",
            # Not a key: the library calls this before each request, for a token of the sign-in.
            api_key=get_bearer_token_provider(credential(), AI_SCOPE),
            timeout=_TIMEOUT_S,
            max_retries=2,
            # The HTTP client of the library with its defaults, but for the idle time.
            http_client=DefaultAsyncHttpx2Client(
                limits=replace(DEFAULT_CONNECTION_LIMITS, keepalive_expiry=IDLE_S)
            ),
        )
        # The same connections, with more tries: see `_LOAD_TRIES`.
        self._load_client = self._client.with_options(max_retries=_LOAD_TRIES - 1)
        self._rest = AiRest(ai_url)

    async def aclose(self) -> None:
        await self._client.close()
        await self._rest.aclose()

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _EMBED_TEXTS):
            try:
                reply = await self._client.embeddings.create(
                    model=self._deployments["embedding"],
                    input=list(texts[start : start + _EMBED_TEXTS]),
                    dimensions=settings.embedding_dimensions,
                )
            except (OpenAIError, AzureError) as error:
                raise unavailable(_SERVICE, error) from None
            vectors += [row.embedding for row in sorted(reply.data, key=lambda row: row.index)]
        return vectors

    async def count_tokens(self, text: str) -> int:
        try:
            return await asyncio.to_thread(_count, text)
        except OSError as error:  # the file of the encoding could not be fetched
            raise unavailable("The token encoding", error) from None

    async def structured(
        self,
        role: Role,
        system: str,
        user: str,
        schema: Mapping[str, Any],
        *,
        images: Sequence[bytes] = (),
    ) -> StructuredReply:
        return await self._reply(role, system, user, schema, images)

    async def _reply(
        self,
        name: str,
        system: str,
        user: str,
        schema: Mapping[str, Any],
        images: Sequence[bytes] = (),
    ) -> StructuredReply:
        """One call to the deployment `name`."""
        client = self._load_client if name in _LOAD_ROLES else self._client
        at_load = name in (*_LOAD_ROLES, "support")
        try:
            with nullcontext() if at_load else rate_limit_retry_budget(_RATE_WAIT_S):
                completion = await client.chat.completions.create(
                    model=self._deployments[name],
                    messages=_messages(system, user, images),
                    response_format=_format(service_schema(schema)),
                    max_completion_tokens=_REPLY_MAX_TOKENS,
                    temperature=_TEMPERATURE,
                    timeout=_LOAD_TIMEOUT_S if name in _LOAD_ROLES else _TIMEOUT_S,
                )
        except (OpenAIError, AzureError) as error:
            raise unavailable(_SERVICE, error) from None
        choice = completion.choices[0] if completion.choices else None
        if choice is None or choice.finish_reason != "stop" or not choice.message.content:
            # `content_filter`: the content filter stopped the reply. `length`: it was cut.
            end = choice.finish_reason if choice else "no choice"
            raise Unavailable(f"{_SERVICE} gave no whole reply: {end}")
        try:
            data = json.loads(choice.message.content)
        except ValueError:
            raise Unavailable("The reply of the model is not JSON") from None
        usage = _usage(self._deployments[name], completion.model, completion.usage)
        return StructuredReply(_checked(data, _validator(schema)), usage)

    async def stream_items(
        self, role: Role, system: str, user: str, item_schema: Mapping[str, Any]
    ) -> AsyncIterator[StreamItem]:
        # The service wants an object at the top, so the list is its one property. The schema of
        # an item is made ready on its own: its references start at its own top.
        sent = {
            "type": "object",
            "properties": {"items": {"type": "array", "items": service_schema(item_schema)}},
            "required": ["items"],
            "additionalProperties": False,
        }
        try:
            with rate_limit_retry_budget(_RATE_WAIT_S):  # ends before the first `yield`
                stream = await self._client.chat.completions.create(
                    model=self._deployments[role],
                    messages=_messages(system, user),
                    response_format=_format(sent),
                    max_completion_tokens=_REPLY_MAX_TOKENS,
                    temperature=_TEMPERATURE,
                    stream=True,
                    stream_options={"include_usage": True},
                )
            async with stream:
                async for item in read_items(stream, item_schema, self._deployments[role]):
                    yield item
        except (OpenAIError, AzureError) as error:
            raise unavailable(_SERVICE, error) from None

    async def support(self, claim: str, passages: Sequence[str]) -> float:
        # The passages stand first: the calls for the sentences of one text then start with the
        # same words, and the service bills the repeated start at its lower price.
        user = json.dumps({"passages": list(passages), "claim": claim}, ensure_ascii=False)
        reply = await self._reply("support", self._support_prompt, user, _SUPPORT)
        return float(reply.data["score"])

    async def _check(self, route: str, version: str, body: Mapping[str, Any]) -> Any:
        """One check. With no reply after `_CHECK_AGAIN_S` it goes out a second time, and the first
        good reply counts. A fault of one call waits for the other."""
        calls = [asyncio.create_task(self._post(route, version, body))]
        try:
            await asyncio.wait(calls, timeout=_CHECK_AGAIN_S)
            if not calls[0].done():
                calls.append(asyncio.create_task(self._post(route, version, body)))
            fault: Unavailable | None = None
            for call in asyncio.as_completed(calls):
                try:
                    return await call
                except Unavailable as down:
                    fault = down
            assert fault
            raise fault
        finally:
            for task in calls:
                task.cancel()
            await asyncio.gather(*calls, return_exceptions=True)

    async def _post(self, route: str, version: str, body: Mapping[str, Any]) -> Any:
        reply = await self._rest.call(
            "POST",
            route,
            params={"api-version": version},
            json=body,
            timeout_s=_TIMEOUT_S,
            reads=True,
        )
        if reply.status != 200:
            raise Unavailable(f"The AI resource answered with the status {reply.status}")
        return reply.body

    async def shield(self, question: str, documents: Sequence[str] = ()) -> ShieldResult:
        calls = _shield_calls(documents)
        bodies = await asyncio.gather(
            *(
                self._check(
                    _SHIELD_ROUTE,
                    _SHIELD_VERSION,
                    {"userPrompt": question, "documents": [text for _, text in call]},
                )
                for call in calls
            )
        )
        return _shield_result(len(documents), calls, bodies)

    async def personal_data(self, text: str) -> PersonalDataResult:
        parts = [
            {"id": str(start), "text": text[start : start + _PII_CHARS]}
            for start in range(0, len(text), _PII_CHARS - _PII_OVERLAP)
        ]
        parts = [part for part in parts if part["text"].strip()]  # the service refuses a blank
        parameters = {
            "piiCategories": list(_PII_KINDS),
            # `start` and `end` of a span count characters as Python counts them.
            "stringIndexType": "UnicodeCodePoint",
        }
        bodies = await asyncio.gather(
            *(
                self._check(
                    _PII_ROUTE,
                    _PII_VERSION,
                    {
                        "kind": "PiiEntityRecognition",
                        "parameters": parameters,
                        "analysisInput": {"documents": parts[at : at + _PII_DOCUMENTS]},
                    },
                )
                for at in range(0, len(parts), _PII_DOCUMENTS)
            )
        )
        return _spans(bodies)
