"""The Azure models adapter (docs/specs/15-azure-adapters.md). No test here calls a service.

The model calls end in `Wire`: a transport of the HTTP library that answers from recorded
replies. The REST routes end in a stand-in for `AiRest.call`.
"""

import asyncio
import copy
import json
from collections.abc import AsyncIterator, Callable
from typing import Any, get_args

import httpx2
import openai
import pytest
from azure.core.exceptions import ClientAuthenticationError
from jsonschema import Draft202012Validator
from openai.types.chat import ChatCompletionChunk

from app import prompts
from app.adapters import azure_models
from app.adapters._azure import Reply
from app.adapters.azure_models import AzureModels, read_items, service_schema
from app.loading import enrich, first_pages
from app.models.answer import Claim, Plan, RouterOutput
from app.suggestions import engine
from contracts.ports import PersonalDataSpan, Role, Unavailable, Usage
from tests.contract.schemas import check, schema_file

URL = "https://resource.example"
DEPLOYMENTS = {role: f"chat-{role}" for role in get_args(Role)} | {
    "support": "chat-support",
    "embedding": "embed-large",
}
MODEL = "sample-chat-2026-01-01"  # what the service reports: the model with its version
ANSWER = schema_file("answer")["$defs"]
CARD = "4111 1111 1111 1111"  # the published test number of the card schemes
CLAIMS: list[dict[str, Any]] = [
    {
        "text": 'Margins "rose" to {12%} [see note 3], up from 11%.',
        "passage_ids": ["RPT000123_v1_0004"],
        "fact_ids": [],
        "view": "management",
    },
    {
        "text": "The price target is [[fact:f1]].",
        "passage_ids": [],
        "fact_ids": ["f1"],
        "view": None,
    },
]
# Every schema that the core passes, and those of the conformance set.
SCHEMAS = {
    "router": RouterOutput.model_json_schema(),
    "planner": Plan.model_json_schema(),
    "writer": Claim.model_json_schema(),
    "suggester": engine._Reply.model_json_schema(),
    "describer": enrich._REPLY,
    "first pages": first_pages._REPLY,
    "support": azure_models._SUPPORT,
    "router file": ANSWER["router_output"],
    "planner file": ANSWER["plan"],
    "writer file": ANSWER["claim"],
}


class Wire:
    """Answers each request of the model client from `replies`; the last one is used again."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []
        self.replies: list[tuple[int, Any]] = []  # status, then a JSON body or the bytes of one

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        status, body = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(body, bytes):
            return httpx2.Response(status, content=body, headers={"retry-after-ms": "1"})
        return httpx2.Response(status, json=body, headers={"retry-after-ms": "1"})

    def body(self, number: int = 0) -> Any:
        return json.loads(self.requests[number].content)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Wire:
    """No sign-in, no model service and no fetch of the encoding file."""
    wire = Wire()

    def client(**settings: Any) -> httpx2.AsyncClient:
        return openai.DefaultAsyncHttpx2Client(**settings, transport=httpx2.MockTransport(wire))

    async def token() -> str:
        return "sample"

    class Words:
        def encode(self, text: str, *, disallowed_special: Any) -> list[int]:
            assert disallowed_special == ()
            return [0] * len(text.split())

    monkeypatch.setattr(azure_models, "DefaultAsyncHttpx2Client", client)
    monkeypatch.setattr(azure_models, "get_bearer_token_provider", lambda *_: token)
    monkeypatch.setattr(azure_models, "_encoding", Words)
    return wire


@pytest.fixture
async def models() -> AsyncIterator[AzureModels]:
    adapter = AzureModels(f"{URL}/", DEPLOYMENTS)
    yield adapter
    await adapter.aclose()


def _completion(content: Any, finish: str = "stop") -> dict[str, Any]:
    text = content if isinstance(content, str) else json.dumps(content)
    return {
        "id": "1",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL,
        "choices": [
            {
                "index": 0,
                "finish_reason": finish,
                "message": {"role": "assistant", "content": text},
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
    }


def _chunk(text: str = "", finish: str | None = None, usage: Any = None) -> dict[str, Any]:
    choice = {"index": 0, "delta": {"content": text} if text else {}, "finish_reason": finish}
    return {
        "id": "1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": MODEL,
        "choices": [choice] if text or finish else [],
        "usage": usage,
    }


def _recorded(text: str, finish: str | None = "stop", usage: bool = True) -> list[dict[str, Any]]:
    """A stream as the service sends it: a chunk with no choice (the content filter on the
    prompt), the text in pieces of 7 characters, the end, and the usage with no choice."""
    chunks = [_chunk(), *(_chunk(text[at : at + 7]) for at in range(0, len(text), 7))]
    if finish:
        chunks.append(_chunk(finish=finish))
    if usage:
        chunks.append(
            _chunk(usage={"prompt_tokens": 40, "completion_tokens": 9, "total_tokens": 49})
        )
    return chunks


async def _chunks(recorded: list[dict[str, Any]]) -> AsyncIterator[ChatCompletionChunk]:
    for chunk in recorded:
        yield ChatCompletionChunk.model_validate(chunk)


def _sse(recorded: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in recorded]
    return "".join([*lines, "data: [DONE]\n\n"]).encode()


def _rest(
    monkeypatch: pytest.MonkeyPatch,
    models: AzureModels,
    answer: Callable[[Any], Any],
    status: int = 200,
) -> list[dict[str, Any]]:
    """Stand in for `AiRest.call`. Returns the list that gets each call."""
    calls: list[dict[str, Any]] = []

    async def call(method: str, path: str, **request: Any) -> Reply:
        calls.append({"method": method, "path": path, **request})
        return Reply(status, {}, answer(request["json"]), b"")

    monkeypatch.setattr(models._rest, "call", call)
    return calls


# --- The deployments -----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["writer", "support", "embedding"])
def test_a_role_with_no_deployment_stops_the_start(name: str) -> None:
    deployments = {key: value for key, value in DEPLOYMENTS.items() if key != name}
    with pytest.raises(ValueError, match=name):
        AzureModels(URL, deployments)
    with pytest.raises(ValueError, match=name):
        AzureModels(URL, DEPLOYMENTS | {name: ""})


# --- The connections -----------------------------------------------------------------------


async def test_an_idle_connection_to_the_models_stays_open_for_60_seconds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Scenario: An idle connection."""
    # The HTTP client as the adapter builds it: here no wire stands in for it.
    monkeypatch.setattr(azure_models, "DefaultAsyncHttpx2Client", openai.DefaultAsyncHttpx2Client)
    models = AzureModels(URL, DEPLOYMENTS)
    http = models._client._client
    assert isinstance(http._transport, httpx2.AsyncHTTPTransport)
    pool = http._transport._pool
    assert pool._keepalive_expiry == 60
    # The other defaults of the library stay: its limits, and a redirect is followed.
    usual = openai.DEFAULT_CONNECTION_LIMITS
    assert pool._max_keepalive_connections == usual.max_keepalive_connections
    assert pool._max_connections == usual.max_connections and http.follow_redirects
    # The load client is on the same connections, so one close ends them all.
    assert models._load_client._client is http
    await models.aclose()
    assert http.is_closed


# --- The schema that goes to the service ---------------------------------------------------

_TAKEN = {"type", "description", "properties", "required", "additionalProperties", "items"}


def _refused(schema: Any, depth: int = 1) -> list[str]:
    """What the structured-output mode of the service refuses in a schema."""
    faults = [f"keyword {key}" for key in schema.keys() - _TAKEN - {"enum", "anyOf"}]
    if "properties" in schema:
        if depth > 5:
            faults.append("more than 5 levels")
        if schema["required"] != list(schema["properties"]):
            faults.append("a property that is not required")
        if schema["additionalProperties"] is not False:
            faults.append("other properties allowed")
        for part in schema["properties"].values():
            faults += _refused(part, depth + 1)
    elif schema.get("type") == "object":
        faults.append("an object with no properties")
    for part in [*schema.get("anyOf", []), *([schema["items"]] if "items" in schema else [])]:
        faults += _refused(part, depth)
    return faults


@pytest.mark.parametrize("name", SCHEMAS)
def test_the_service_takes_every_schema_of_the_core(name: str) -> None:
    before = copy.deepcopy(SCHEMAS[name])
    sent = service_schema(SCHEMAS[name])
    assert sent["type"] == "object" and "anyOf" not in sent
    assert _refused(sent) == []
    assert json.dumps(sent).count('"type": "object"') <= 100
    assert SCHEMAS[name] == before  # the schema of the caller is not changed


@pytest.mark.parametrize("definition", ["router_output", "plan", "claim", "suggestion_candidate"])
def test_the_examples_of_the_contract_fit_the_schema_that_is_sent(definition: str) -> None:
    validator = Draft202012Validator(service_schema(ANSWER[definition]))
    for example in ANSWER[definition]["examples"]:
        assert validator.is_valid(example)


def test_what_changes_in_a_schema_before_it_is_sent() -> None:
    sent = service_schema(ANSWER["router_output"])["properties"]
    # A reference to another contract file becomes the definition, and its pattern a hint.
    assert sent["companies"]["items"]["type"] == "string"
    assert "[A-Z0-9]{2,8}" in sent["companies"]["items"]["description"]
    assert '"maxItems": 10' in sent["companies"]["description"]
    assert [part.get("type") for part in sent["period"]["anyOf"]] == ["null", "object"]  # oneOf
    assert sent["list_owner"]["anyOf"] == [
        {"type": "string", "enum": ["me", "named_analyst", "firm"]},
        {"type": "null"},
    ]
    one_value = {"type": "object", "properties": {"a": {"const": "estimate"}}, "required": ["a"]}
    assert service_schema(one_value)["properties"]["a"]["enum"] == ["estimate"]  # const
    optional = {"type": "object", "properties": {"a": {"type": "integer", "minimum": 1}}}
    assert service_schema(optional) == {
        "type": "object",
        "properties": {"a": {"type": "integer", "description": 'Limits: {"minimum": 1}'}},
        "required": ["a"],
        "additionalProperties": False,
    }


# --- A structured reply --------------------------------------------------------------------


async def test_a_structured_call_asks_for_the_schema_and_holds_no_key(
    models: AzureModels, no_network: Wire
) -> None:
    """Scenario: A structured reply."""
    example = ANSWER["router_output"]["examples"][0]
    no_network.replies = [(200, _completion(example))]
    reply = await models.structured(
        "router", "Sort it.", '{"question": "?"}', ANSWER["router_output"]
    )
    check("answer", "router_output", reply.data)
    # The deployment has the price; the model of the call is in the version.
    assert reply.usage == Usage("chat-router", MODEL, 12, 5)
    (request,) = no_network.requests
    assert request.url == f"{URL}/openai/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer sample"
    assert "api-key" not in request.headers
    body = no_network.body()
    # A limit on the reply, and the most stable reply: the same question, the same route.
    names = {"model", "messages", "response_format", "max_completion_tokens", "temperature"}
    assert body.keys() == names
    assert body["max_completion_tokens"] == 8_000 and body["temperature"] == 0
    assert body["model"] == "chat-router"
    assert body["messages"] == [
        {"role": "system", "content": "Sort it."},
        {"role": "user", "content": '{"question": "?"}'},
    ]
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "reply",
            "strict": True,
            "schema": service_schema(ANSWER["router_output"]),
        },
    }


@pytest.mark.parametrize(
    ("image", "url"),
    [
        (b"\x89PNG", "data:image/png;base64,iVBORw=="),
        (b"\xff\xd8\xff", "data:image/jpeg;base64,/9j/"),
    ],
)
async def test_a_picture_goes_to_the_describer_with_its_type(
    models: AzureModels, no_network: Wire, image: bytes, url: str
) -> None:
    no_network.replies = [(200, _completion({"text": "A chart of carloads."}))]
    await models.structured("describer", "Describe.", "{}", enrich._REPLY, images=[image])
    text, picture = no_network.body()["messages"][1]["content"]
    assert text == {"type": "text", "text": "{}"}
    assert picture == {"type": "image_url", "image_url": {"url": url}}


@pytest.mark.parametrize(
    "completion",
    [
        _completion({"steps": [ANSWER["plan"]["examples"][0]["steps"][0]] * 5}),  # 5 steps
        _completion({"steps": []}),
        _completion('{"steps": ['),
        _completion("", finish="content_filter"),
        _completion(ANSWER["plan"]["examples"][0], finish="length"),
        _completion(ANSWER["plan"]["examples"][0]) | {"usage": None},
    ],
)
async def test_a_reply_that_is_not_valid_or_was_stopped_is_a_fault(
    models: AzureModels, no_network: Wire, completion: dict[str, Any]
) -> None:
    no_network.replies = [(200, completion)]
    with pytest.raises(Unavailable):
        await models.structured("planner", "Plan.", "{}", Plan.model_json_schema())


# --- Faults --------------------------------------------------------------------------------


async def test_a_prompt_that_the_content_filter_stops_is_a_fault(
    models: AzureModels, no_network: Wire
) -> None:
    error = {"message": "The response was filtered", "code": "content_filter", "status": 400}
    no_network.replies = [(400, {"error": error})]
    with pytest.raises(Unavailable) as fault:
        await models.structured("router", "Sort it.", "{}", ANSWER["router_output"])
    assert str(fault.value) == "The model service did not answer: BadRequestError"
    assert len(no_network.requests) == 1


@pytest.mark.parametrize("status", [429, 500])
async def test_a_service_fault_is_tried_three_times(
    models: AzureModels, no_network: Wire, status: int
) -> None:
    """Scenario: A service fault."""
    no_network.replies = [(status, {"error": {"message": "secret detail"}})]
    with pytest.raises(Unavailable) as fault:
        await models.embed(["Carloads rose."])
    assert "secret" not in str(fault.value)
    assert len(no_network.requests) == 3
    stream = models.stream_items("writer", "Write.", "{}", ANSWER["claim"])
    with pytest.raises(Unavailable):
        await anext(stream)


async def test_a_question_does_not_wait_a_minute_for_the_limit_of_a_deployment(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A deployment has had its tokens of the minute."""
    sent = []

    async def refuse(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(429, json={}, headers={"retry-after": "60"})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(refuse))
    monkeypatch.setattr(models, "_client", models._client.with_options(http_client=client))
    async with asyncio.timeout(5):
        with pytest.raises(Unavailable):
            await anext(models.stream_items("writer", "Write.", "{}", ANSWER["claim"]))
        with pytest.raises(Unavailable):
            await models.structured("router", "Sort it.", "{}", ANSWER["router_output"])
    assert len(sent) == 2
    await client.aclose()


async def test_a_call_that_does_not_answer_in_time_is_a_fault(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    limits = []

    async def create(**request: Any) -> None:
        limits.append(request["timeout"])
        raise openai.APITimeoutError(request=httpx2.Request("POST", URL))

    monkeypatch.setattr(models._client.chat.completions, "create", create)
    monkeypatch.setattr(models._load_client.chat.completions, "create", create)
    assert models._client.timeout == 30.0 and models._client.max_retries == 2
    assert models._load_client.max_retries == 5  # a load waits out the limit of the deployment
    with pytest.raises(Unavailable):
        await models.structured("router", "Sort it.", "{}", ANSWER["router_output"])
    with pytest.raises(Unavailable):
        await models.support("Carloads rose.", ["Carloads rose."])
    with pytest.raises(Unavailable):
        await models.structured("summariser", "Sum up.", "{}", enrich._REPLY)
    assert limits == [30.0, 30.0, 120.0]  # only a call at load may wait longer


async def test_a_laptop_with_no_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A laptop with no Azure sign-in."""

    async def token() -> str:
        raise ClientAuthenticationError("tenant 1234 said no: token abc")

    monkeypatch.setattr(azure_models, "get_bearer_token_provider", lambda *_: token)
    models = AzureModels(URL, DEPLOYMENTS)
    for call in (
        models.embed(["Carloads rose."]),
        models.structured("router", "Sort it.", "{}", ANSWER["router_output"]),
        anext(models.stream_items("writer", "Write.", "{}", ANSWER["claim"])),
    ):
        with pytest.raises(Unavailable) as fault:
            await call
        assert "sign-in" in str(fault.value)
        assert "1234" not in str(fault.value) and "abc" not in str(fault.value)
    await models.aclose()


# --- A stream of claims --------------------------------------------------------------------


async def test_an_item_is_given_when_its_whole_object_arrived() -> None:
    """Scenario: A stream of claims."""
    recorded = _recorded(json.dumps({"items": CLAIMS}))
    before = arrived = ""

    async def chunks() -> AsyncIterator[ChatCompletionChunk]:
        nonlocal before, arrived
        for chunk in recorded:
            before = arrived
            arrived += "".join(choice["delta"].get("content", "") for choice in chunk["choices"])
            yield ChatCompletionChunk.model_validate(chunk)

    items = []
    async for item in read_items(chunks(), ANSWER["claim"], "chat-writer"):
        if item.data is not None:
            check("answer", "claim", item.data)
            # Given with the chunk that closed the object: not sooner, not later.
            assert json.dumps(item.data) in arrived and json.dumps(item.data) not in before
            assert item.usage is None
        items.append(item)
    assert [item.data for item in items] == [*CLAIMS, None]
    assert items[-1].usage == Usage("chat-writer", MODEL, 40, 9)


def test_a_claim_holds_its_sentence_its_evidence_and_its_view_only() -> None:
    """An item leaves the stream when its object closes, and its checks start then: each more
    field of a claim makes its sentence later, the first one too."""
    fields = ["text", "passage_ids", "fact_ids", "view"]
    sent = service_schema(Claim.model_json_schema())
    assert list(sent["properties"]) == sent["required"] == fields
    assert list(ANSWER["claim"]["properties"]) == ANSWER["claim"]["required"] == fields


async def test_an_empty_list_gives_only_the_usage() -> None:
    items = [item async for item in read_items(_chunks(_recorded('{"items":[]}')), {}, "d")]
    assert [item.data for item in items] == [None]


@pytest.mark.parametrize(
    ("recorded", "given"),
    [
        (_recorded(json.dumps({"items": CLAIMS})[:-40], finish="content_filter"), 1),
        (_recorded(json.dumps({"items": CLAIMS})[:-40], finish="length"), 1),
        (_recorded(json.dumps({"items": CLAIMS}), finish=None), 2),  # the stream broke
        (_recorded(json.dumps({"items": CLAIMS}), usage=False), 2),
        (_recorded(json.dumps({"items": [CLAIMS[0], CLAIMS[1] | {"text": "x" * 601}]})), 1),
        (_recorded(json.dumps({"items": [CLAIMS[0] | {"view": "analyst"}]})), 0),
        # The stream ends with `stop`, and holds no whole list: the model refused to answer.
        (_recorded(""), 0),
        (_recorded('{"claims": "none"}'), 0),
        (_recorded(json.dumps({"items": CLAIMS})[:-40]), 1),
    ],
)
async def test_a_stream_that_was_stopped_or_is_not_valid_is_a_fault(
    recorded: list[dict[str, Any]], given: int
) -> None:
    items = []
    with pytest.raises(Unavailable):
        async for item in read_items(_chunks(recorded), ANSWER["claim"], "chat-writer"):
            items.append(item)
    assert [item.data for item in items] == CLAIMS[:given]


async def test_the_writer_stream_asks_for_a_list_and_for_the_usage(
    models: AzureModels, no_network: Wire
) -> None:
    no_network.replies = [(200, _sse(_recorded(json.dumps({"items": CLAIMS}))))]
    stream = models.stream_items("writer", "Write.", "{}", Claim.model_json_schema())
    items = [item async for item in stream]
    assert [item.data for item in items] == [*CLAIMS, None]
    assert items[-1].usage == Usage("chat-writer", MODEL, 40, 9)
    body = no_network.body()
    assert body.keys() == {
        "model",
        "messages",
        "response_format",
        "max_completion_tokens",
        "temperature",
        "stream",
        "stream_options",
    }
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
    assert body["temperature"] == 0
    sent = body["response_format"]["json_schema"]["schema"]
    assert sent["required"] == ["items"] and _refused(sent) == []
    assert sent["properties"]["items"]["items"] == service_schema(Claim.model_json_schema())


async def test_a_stream_that_breaks_is_a_fault(models: AzureModels, no_network: Wire) -> None:
    cut = _sse(_recorded(json.dumps({"items": CLAIMS})))[:-200]
    no_network.replies = [(200, cut)]
    with pytest.raises(Unavailable):
        [item async for item in models.stream_items("writer", "Write.", "{}", ANSWER["claim"])]


# --- Cached tokens -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("details", "cached"),
    [
        ({"cached_tokens": 1152, "audio_tokens": 0}, 1152),
        ({"cached_tokens": 0}, 0),
        ({"cached_tokens": None}, 0),
        ({"cached_tokens": 5000}, 1356),  # never more than the input
        ({}, 0),
        (None, 0),  # the service gives no details
    ],
)
async def test_the_service_reports_cached_tokens(
    models: AzureModels, no_network: Wire, details: dict[str, Any] | None, cached: int
) -> None:
    """Scenario: The service reports cached tokens."""
    usage: dict[str, Any] = {"prompt_tokens": 1356, "completion_tokens": 9, "total_tokens": 1365}
    if details is not None:
        usage["prompt_tokens_details"] = details
    no_network.replies = [(200, _completion({"text": "A chart of carloads."}) | {"usage": usage})]
    reply = await models.structured("describer", "Describe.", "{}", enrich._REPLY)
    assert reply.usage == Usage("chat-describer", MODEL, 1356, 9, cached_input_tokens=cached)

    stream = [*_recorded('{"items":[]}', usage=False), _chunk(usage=usage)]
    no_network.replies = [(200, _sse(stream))]
    items = [
        item
        async for item in models.stream_items("writer", "Write.", "{}", Claim.model_json_schema())
    ]
    assert items[-1].usage == Usage("chat-writer", MODEL, 1356, 9, cached_input_tokens=cached)
    # The service caches the start of a prompt by itself: no call asks for it.
    assert not any("cache" in name for request in (0, 1) for name in no_network.body(request))


# --- Embeddings and tokens -----------------------------------------------------------------


async def test_a_long_list_of_texts_is_split_and_keeps_its_order(
    models: AzureModels, no_network: Wire
) -> None:
    """Scenario: An embedding."""

    def rows(first: int, count: int) -> dict[str, Any]:
        # The rows come back in another order, each with its place in the call.
        data = [
            {"object": "embedding", "index": place, "embedding": [first + place] + [0.0] * 1023}
            for place in reversed(range(count))
        ]
        usage = {"prompt_tokens": 1, "total_tokens": 1}
        return {"object": "list", "model": "sample-embedding", "data": data, "usage": usage}

    no_network.replies = [(200, rows(0, 36)), (200, rows(36, 4))]
    vectors = await models.embed([f"text {number}" for number in range(40)])
    assert [len(vector) for vector in vectors] == [1024] * 40
    assert [vector[0] for vector in vectors] == list(range(40))
    first, second = no_network.body(0), no_network.body(1)
    assert first["model"] == "embed-large" and first["dimensions"] == 1024
    assert first["input"] == [f"text {number}" for number in range(36)]
    assert second["input"] == [f"text {number}" for number in range(36, 40)]
    assert str(no_network.requests[0].url) == f"{URL}/openai/v1/embeddings"


async def test_an_empty_list_makes_no_call(models: AzureModels, no_network: Wire) -> None:
    assert await models.embed([]) == []
    assert no_network.requests == []


async def test_tokens_are_counted_with_no_call(
    models: AzureModels, no_network: Wire, monkeypatch: pytest.MonkeyPatch
) -> None:
    short = await models.count_tokens("Carloads rose.")
    assert 0 < short < await models.count_tokens("Carloads rose in the second quarter of 2025.")
    assert no_network.requests == []

    def no_file() -> None:
        raise ConnectionError("https://host.example/encoding")

    monkeypatch.setattr(azure_models, "_encoding", no_file)
    with pytest.raises(Unavailable, match="did not answer: ConnectionError$"):
        await models.count_tokens("Carloads rose.")


# --- The support check ---------------------------------------------------------------------


async def test_support_is_one_call_with_the_prompt_file(
    models: AzureModels, no_network: Wire
) -> None:
    """Scenario: A quote and other words."""
    no_network.replies = [(200, _completion({"missing": "", "score": 0.9}))]
    assert await models.support("Carloads rose 6.2%.", ["Carloads rose 6.2%.", "More."]) == 0.9
    (request,) = no_network.requests
    system, user = no_network.body()["messages"]
    assert no_network.body()["model"] == "chat-support"
    assert system["content"] == prompts.system_prompt("support")[1]
    assert json.loads(user["content"]) == {
        "claim": "Carloads rose 6.2%.",
        "passages": ["Carloads rose 6.2%.", "More."],
    }
    # The passages first: the calls for the sentences of one summary share their start.
    assert list(json.loads(user["content"])) == ["passages", "claim"]


@pytest.mark.parametrize("score", [1.4, -0.1, "high"])
async def test_a_score_outside_0_to_1_is_a_fault(
    models: AzureModels, no_network: Wire, score: Any
) -> None:
    no_network.replies = [(200, _completion({"missing": "", "score": score}))]
    with pytest.raises(Unavailable):
        await models.support("Carloads rose.", ["Carloads rose."])


# --- Prompt Shields ------------------------------------------------------------------------


def _shield(body: Any) -> Any:
    """What Prompt Shields answers: here an attack is a text that holds `ATTACK`."""
    return {
        "userPromptAnalysis": {"attackDetected": "ATTACK" in body["userPrompt"]},
        "documentsAnalysis": [{"attackDetected": "ATTACK" in text} for text in body["documents"]],
    }


async def test_the_shield_has_one_flag_for_each_document_over_many_calls(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    documents = [
        "a" * 4000,
        "b" * 4000,
        "c" * 4000,
        "",
        "d" * 12000 + "ATTACK",
        *"efghij",
        "ATTACK",
    ]
    calls = _rest(monkeypatch, models, _shield)
    result = await models.shield("How far did carloads rise?", documents)
    assert not result.attack_in_question
    assert result.attack_in_documents == (*[False] * 4, True, *[False] * 6, True)
    assert len(calls) > 2
    sent = []
    for call in calls:
        assert call["method"] == "POST" and call["path"] == "/contentsafety/text:shieldPrompt"
        assert call["reads"] is True  # a check changes nothing: it can be sent again
        assert call["params"] == {"api-version": "2024-09-01"}
        assert call["json"]["userPrompt"] == "How far did carloads rise?"
        assert len(call["json"]["documents"]) <= 5
        assert sum(len(text) for text in call["json"]["documents"]) <= 10_000
        sent += call["json"]["documents"]
    assert "".join(sent) == "".join(documents)  # every character, in order


async def test_the_shield_reads_the_question_alone(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _rest(monkeypatch, models, _shield)
    alone = await models.shield("ATTACK")
    assert alone.attack_in_question and alone.attack_in_documents == ()
    # A reply with no list of documents is whole when the call held none.
    _rest(monkeypatch, models, lambda body: {"userPromptAnalysis": {"attackDetected": False}})
    assert not (await models.shield("How far did carloads rise?")).attack_in_question
    assert [call["json"] for call in calls] == [{"userPrompt": "ATTACK", "documents": []}]


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (lambda body: {"userPromptAnalysis": {"attackDetected": False}}, 200),
        (lambda body: _shield(body) | {"documentsAnalysis": []}, 200),
        (lambda body: None, 200),
        (lambda body: {"error": {"code": "InvalidRequestBody"}}, 400),
        (_shield, 403),
    ],
)
async def test_a_shield_reply_that_cannot_be_read_is_a_fault(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch, answer: Any, status: int
) -> None:
    _rest(monkeypatch, models, answer, status)
    with pytest.raises(Unavailable):
        await models.shield("How far did carloads rise?", ["Carloads rose."])


# --- Personal data -------------------------------------------------------------------------


def _pii(findings: Callable[[str], list[dict[str, Any]]]) -> Callable[[Any], Any]:
    """What the personal-data service answers, from the findings of each text."""

    def answer(body: Any) -> Any:
        parts = [
            {
                "id": part["id"],
                "redactedText": "",
                "entities": findings(part["text"]),
                "warnings": [],
            }
            for part in body["analysisInput"]["documents"]
        ]
        return {
            "kind": "PiiEntityRecognitionResults",
            "results": {"documents": parts, "errors": [], "modelVersion": "2021-01-15"},
        }

    return answer


def _cards(text: str) -> list[dict[str, Any]]:
    found = {"category": "CreditCardNumber", "length": len(CARD), "confidenceScore": 0.8}
    return [found | {"text": CARD, "offset": text.index(CARD)}] if CARD in text else []


async def test_an_emoji_stands_before_a_card_number(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A text with characters outside the basic plane."""
    # A thumb with a skin tone: one text element, two code points, four UTF-16 units.
    text = f"\U0001f44d\U0001f3fd My card is {CARD}, what is the target?"
    # Recorded for `UnicodeCodePoint`. The service says 13 by default and 16 for UTF-16.
    found = {"text": CARD, "category": "CreditCardNumber", "offset": 14, "length": 19}
    calls = _rest(monkeypatch, models, _pii(lambda text: [found | {"confidenceScore": 0.8}]))
    (span,) = (await models.personal_data(text)).spans
    assert text[span.start : span.end] == CARD
    assert span.category == "card_number"
    (call,) = calls
    assert call["path"] == "/language/:analyze-text"
    assert call["params"] == {"api-version": "2025-11-01"}
    assert call["json"]["kind"] == "PiiEntityRecognition"
    assert call["json"]["parameters"]["stringIndexType"] == "UnicodeCodePoint"
    assert call["json"]["analysisInput"]["documents"] == [{"id": "0", "text": text}]


async def test_only_the_three_kinds_are_asked_for(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A question with a company name."""
    calls = _rest(monkeypatch, models, _pii(lambda text: []))
    question = "How far did carloads rise at Sample Rail Co. in 2025?"
    assert (await models.personal_data(question)).spans == ()
    asked = calls[0]["json"]["parameters"]["piiCategories"]
    assert asked == list(azure_models._PII_KINDS)
    assert set(azure_models._PII_KINDS.values()) == {"card_number", "government_id", "bank_account"}
    for category in asked:
        assert any(
            word in category
            for word in ("Card", "Bank", "Passport", "License", "Social", "Taxpayer")
        )
    assert "USIndividualTaxpayerIdentification" in asked
    assert (await models.personal_data("  ")).spans == () and len(calls) == 1  # no call


async def test_a_long_text_is_read_in_parts(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The first card lies across the end of the first part; the second is in the last part.
    text = "x" * 4990 + CARD + "y" * 24000 + CARD + "z"
    calls = _rest(monkeypatch, models, _pii(_cards))
    spans = (await models.personal_data(text)).spans
    assert [text[span.start : span.end] for span in spans] == [CARD, CARD]
    assert [span.start for span in spans] == [4990, 4990 + len(CARD) + 24000]
    assert len(calls) == 2
    for call in calls:
        parts = call["json"]["analysisInput"]["documents"]
        assert len(parts) <= 5 and all(len(part["text"]) <= 5000 for part in parts)


def test_findings_come_in_text_order_and_do_not_overlap() -> None:
    def part(start: int, *entities: tuple[int, int, str]) -> Any:
        found = [{"offset": at, "length": size, "category": kind} for at, size, kind in entities]
        return {"results": {"documents": [{"id": str(start), "entities": found}], "errors": []}}

    result = azure_models._spans(
        [
            part(100, (30, 9, "USBankAccountNumber"), (5, 11, "USSocialSecurityNumber")),
            part(0, (10, 19, "CreditCardNumber"), (20, 12, "PhoneNumber")),
        ]
    )
    assert result.spans == (
        PersonalDataSpan(10, 32, "card_number"),  # two findings that overlap are one
        PersonalDataSpan(105, 116, "government_id"),
        PersonalDataSpan(130, 139, "bank_account"),
    )
    other = azure_models._spans([part(0, (0, 4, "ZZNewCategory"))])
    assert other.spans == (PersonalDataSpan(0, 4, "other"),)


@pytest.mark.parametrize(
    "body",
    [
        None,
        {
            "results": {
                "documents": [],
                "errors": [{"id": "0", "error": {"code": "InvalidDocument"}}],
            }
        },
        {"results": {"documents": [{"id": "0"}], "errors": []}},
        {"results": {"documents": [{"id": "0", "entities": [{"offset": 1}]}], "errors": []}},
    ],
)
async def test_a_personal_data_reply_that_cannot_be_read_is_a_fault(
    models: AzureModels, monkeypatch: pytest.MonkeyPatch, body: Any
) -> None:
    _rest(monkeypatch, models, lambda request: body)
    with pytest.raises(Unavailable):
        await models.personal_data("My card is 4111.")


# --- A check that hangs --------------------------------------------------------------------


@pytest.mark.parametrize("check", ["shield", "personal_data"])
@pytest.mark.parametrize(
    ("replies", "sent", "good"),
    [
        ([(0, 200)], 1, True),  # the usual case: one call
        ([(0, 403)], 1, False),  # a fast fault is not sent again
        ([(9, 200), (0, 200)], 2, True),  # the first hangs
        ([(0.1, 200), (9, 200)], 2, True),  # the first is late, and still the sooner one
        ([(0.1, 200), (0, 403)], 2, True),  # the fault of one call waits for the other
        ([(0.1, 403), (0, 403)], 2, False),
    ],
)
async def test_a_check_that_hangs_goes_out_once_more(
    models: AzureModels,
    monkeypatch: pytest.MonkeyPatch,
    check: str,
    replies: list[tuple[float, int]],
    sent: int,
    good: bool,
) -> None:
    monkeypatch.setattr(azure_models, "_CHECK_AGAIN_S", 0.02)
    answer = _shield if check == "shield" else _pii(_cards)
    begun = ended = 0

    async def call(method: str, path: str, **request: Any) -> Reply:
        nonlocal begun, ended
        wait_s, status = replies[begun]
        begun += 1
        try:
            await asyncio.sleep(wait_s)
        finally:
            ended += 1
        return Reply(status, {}, answer(request["json"]), b"")

    monkeypatch.setattr(models._rest, "call", call)
    async with asyncio.timeout(3):
        if good:
            await getattr(models, check)("How far did carloads rise?")
        else:
            with pytest.raises(Unavailable):
                await getattr(models, check)("How far did carloads rise?")
    assert begun == ended == sent  # no call is left behind
