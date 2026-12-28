"""Fixtures of session S5: the sample reports, loaded, and a way to run one turn on them."""

import json
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from app import clock, texts
from app.answer.numbers import with_column_names
from app.answer.pipeline import TurnContext, TurnOutcome, run_turn
from app.loading import load
from app.models.answer import Block, Turn
from app.models.api import TurnRequest, User
from app.models.base import Role
from app.policy import snapshot
from app.ports import Ports
from app.turns.release import LiveTurn
from contracts.ports import FileStore, StreamItem
from tests.contract.schemas import check, check_api

ROOT = Path(__file__).resolve().parents[2]
SCALE: list[dict[str, Any]] = json.loads(
    (ROOT / "fixtures/store/facts/ref/rating_scale.json").read_text()
)
RAIL, HOLDINGS, PIPELINES = "ZZRL:XZZA", "ZZRH:XZZA", "ZZPL:XZZA"
BANK, ZINC = "ZZBK:XZZA", "ZZ:XZZA"


def rating(order: int) -> str:
    """The name of a rating, by its place in the rating scale."""
    return str(SCALE[order - 1]["name"])


def user(role: Role = "analyst", analyst_key: str | None = "an_01") -> User:
    return User(
        user_key="u_sample0p01",
        display_name="p01",
        role=role,
        side="none",
        analyst_key=analyst_key,
    )


def claim(text: str, *passage_ids: str, **values: Any) -> dict[str, Any]:
    """A claim of the writer.

    A passage is named by its key: the writer of the Desk gives the short name in its place.
    """
    return {
        "text": text,
        "passage_ids": list(passage_ids),
        "fact_ids": [],
        "view": "firm" if passage_ids else None,
        **values,
    }


@dataclass
class Result:
    outcome: TurnOutcome
    shown: Turn
    events: list[tuple[str, Mapping[str, Any]]]

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.events]

    @property
    def sentences(self) -> list[Block]:
        return [block for block in self.shown.blocks if block.kind == "sentence"]

    @property
    def notices(self) -> list[str | None]:
        return [block.notice_kind for block in self.shown.blocks if block.kind == "notice"]

    @property
    def text(self) -> str:
        return " ".join(block.text for block in self.sentences)

    @property
    def decline(self) -> tuple[str, str]:
        assert self.shown.decline
        return self.shown.decline.reason, self.shown.decline.text

    @property
    def cited(self) -> set[str | None]:
        return {source.document_id for source in self.shown.sources}

    def failed(self, claim_no: int = 1) -> list[str]:
        """The checks that a claim did not pass."""
        results = self.outcome.claims[claim_no - 1].checks
        return [result.check for result in results if result.result == "fail"]


@dataclass
class Desk:
    """Runs one turn on the fakes. The next replies of the models are set by the test."""

    ports: Ports
    fakes: Any = field(init=False)
    search: Any = field(init=False)
    user: User = field(default_factory=user)
    emitted: Any = None  # called with each event name, before the next step
    named: dict[str, str] = field(default_factory=dict)  # see `by_name`: of the last turn

    def __post_init__(self) -> None:
        self.fakes, self.search = self.ports.models, self.ports.search
        self.fakes.stream_items = self.by_name(self.fakes.stream_items)

    def by_name(self, stream_items: Any) -> Any:
        """The writer `stream_items`, with the passages of its claims named as its prompt does.

        A test writes a claim with the key of its passage. The writer knows a passage by the
        short name of its prompt only: so each key becomes the name of the passage of the prompt
        that reads as the passage of the key does. `ask` checks that it is that passage. The key
        of a passage that the prompt does not hold stays, and so does a word that is no key: the
        claim then names a passage that was not sent.
        """

        async def writer(role: str, system: str, user: str, schema: Any) -> AsyncIterator[Any]:
            sent = json.loads(user)["passages"]

            def name(key: str) -> str:
                stored = self.search._passages.get(key)
                if stored:  # a wide table stands in the prompt with the names of its columns
                    read = with_column_names(stored["answer_text"], stored["report_date"])
                    stored = {**stored, "answer_text": read}
                for passage in sent if stored else ():
                    if all(
                        stored[k] == v
                        for k, v in passage.items()
                        if k in stored and k != "passage_id"
                    ):
                        self.named[key] = passage["passage_id"]
                        return self.named[key]
                return key

            # A writer of a test may write on with no end: it is closed when this one is.
            async with aclosing(stream_items(role, system, user, schema)) as items:
                async for item in items:
                    if item.data is not None:
                        passage_ids = [name(key) for key in item.data["passage_ids"]]
                        item = StreamItem({**item.data, "passage_ids": passage_ids}, item.usage)
                    yield item

        return writer

    def reply(self, role: str, reply: Any) -> None:
        """What a model returns from now on, whatever the prompt."""
        self.fakes.canned[role] = [{"match": "", "reply": reply}]

    def route(self, type_: str = "report_question", *companies: str, **values: Any) -> None:
        self.reply(
            "router",
            {
                "type": type_,
                "companies": list(companies),
                "unresolved_mentions": [],
                "period": None,
                "metric": None,
                "document_ref": None,
                "scope": "firm_first",
                "time_intent": "history",
                "standalone_question": "",
                "lookup": None,
                "list_owner": None,
                "analyst_ref": None,
                **values,
            },
        )
        self.fakes.canned["router"][0]["echo"] = "standalone_question" not in values

    def write(self, *claims: dict[str, Any]) -> None:
        self.reply("writer", list(claims))

    def called(self, role: str) -> list[str]:
        return [text for name, text in self.fakes.calls if name == role]

    @property
    def queries(self) -> list[Any]:
        return [argument for name, argument in self.search.calls if name == "query"]

    async def ask(
        self,
        question: str | None = None,
        *,
        report: str | None = None,
        history: Sequence[Turn] = (),
        **request: Any,
    ) -> Result:
        if question:
            for row in self.fakes.canned["router"]:
                if row.get("echo"):
                    row["reply"]["standalone_question"] = question
        asked = TurnRequest.model_validate(
            {
                "origin": "report" if report else "ask",
                "question": question,
                "scope": {"document_id": report} if report else None,
                **request,
            }
        )
        shown = Turn(
            turn_id=str(uuid.uuid4()),
            conversation_id=str(uuid.uuid4()),
            created_at=clock.to_text(clock.now()),
            origin=asked.origin,
            question="[removed]" if question else None,  # as the runner starts a turn
            action=asked.action,
            scope=asked.scope,
            status="running",
            path=None,
            label=texts.text("label"),
            source_line=None,
            blocks=[],
            sources=[],
            facts=[],
            decline=None,
            checks=None,
            suggestions=[],
            record_saved_at=None,
        )
        events: list[tuple[str, Mapping[str, Any]]] = []

        async def emit(name: str, data: Mapping[str, Any]) -> None:
            check_api("StreamEvent", {"event": name, "data": data})
            events.append((name, data))
            if self.emitted:
                await self.emitted(name)

        self.fakes.calls.clear()
        self.search.calls.clear()
        self.named.clear()
        context = TurnContext(LiveTurn(shown, emit), self.user, asked, list(history))
        outcome = await run_turn(context, emit)

        # A key of a claim of the test got the name of its own passage: `p2` is the second one.
        # A comparison has a prompt for each report, and the names start again in each of them.
        sent = [passage["passage_id"] for passage in outcome.passages]
        for key, name in self.named.items():
            of_report = [one for one in sent if one.split("_")[0] == key.split("_")[0]]
            at = int(name[1:]) - 1
            assert key in sent[at : at + 1] + of_report[at : at + 1], self.named

        # What holds for every turn.
        check("answer", "turn", shown.as_json())
        for result in outcome.claims:
            check("records", "claim_result", result.as_json())
        assert shown.status in ("answered", "declined")
        assert (shown.status == "declined") == (outcome.decline_reason is not None)
        assert [data for name, data in events if name == "block"] == [
            block.as_json() for block in shown.blocks
        ]
        numbers = {source.no for source in shown.sources}
        assert all(numbers.issuperset(block.citations) for block in shown.blocks)
        return Result(outcome, shown, events)

    async def change(self, path: str, change: Any) -> None:
        """Rewrite the rows of a list file, and read the lists again."""
        rows = [
            json.loads(line) for line in (await self.ports.files.get("facts", path)).splitlines()
        ]
        content = "".join(json.dumps(row) + "\n" for row in change(rows))
        await self.ports.files.put("facts", path, content.encode(), overwrite=True)
        await snapshot.refresh()

    async def change_passages(self, document_id: str, **values: Any) -> None:
        """Set fields of the passage file of a report."""
        path = f"{document_id}/v1.json"
        file = json.loads(await self.ports.files.get("passages", path))
        content = json.dumps(file | values).encode()
        await self.ports.files.put("passages", path, content, overwrite=True)


@pytest.fixture
async def desk(ports: Ports, fixture_store: FileStore) -> AsyncIterator[Desk]:
    await snapshot.startup()
    await load.run()
    await snapshot.refresh()
    yield Desk(ports)
    await snapshot.shutdown()
