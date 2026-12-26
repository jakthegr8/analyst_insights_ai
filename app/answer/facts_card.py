"""The facts card of a turn: every value that its answer states, once."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from app.answer.reader import Reader
from app.facts import values
from app.models.answer import Fact, FactSource, Turn
from app.models.loading import CatalogDocument


class FactsCard:
    def __init__(self, shown: Turn, reader: Reader) -> None:
        self._shown = shown
        self._reader = reader

    def add(self, facts: Sequence[Fact]) -> list[Fact]:
        """Put facts on the facts card, with identifiers of this turn. Gives them as added."""
        card = self._shown.facts
        ids: dict[str, str] = {}
        added = []
        for fact in facts:
            source = fact.source.model_copy(
                update={"input_fact_ids": [ids[key] for key in fact.source.input_fact_ids]}
            )
            new = fact.model_copy(update={"source": source, "fact_id": f"f{len(card) + 1}"})
            same = next(
                (f for f in card if f.model_copy(update={"fact_id": new.fact_id}) == new), None
            )
            if same is None:
                card.append(new)
            ids[fact.fact_id] = (same or new).fact_id
            added.append(same or new)
        return added + self._add_upsides(added)

    def _add_upsides(self, facts: Sequence[Fact]) -> list[Fact]:
        """The one calculation: the upside of a target and a price of one source."""
        card = self._shown.facts
        done = {key for fact in card if fact.type == "upside" for key in fact.source.input_fact_ids}
        added = []
        for target in facts:
            if target.type != "price_target" or target.fact_id in done:
                continue
            price = next(
                (
                    fact
                    for fact in facts
                    if fact.type == "price"
                    and fact.value
                    and (fact.company_key, fact.currency, fact.source)
                    == (target.company_key, target.currency, target.source)
                ),
                None,
            )
            if price is None:
                continue
            value = values.upside(Decimal(str(target.value)), Decimal(str(price.value)))
            added.append(
                Fact(
                    fact_id=f"f{len(card) + 1}",
                    type="upside",
                    company_key=target.company_key,
                    value=float(value),
                    unit="percent",
                    currency=None,
                    period=None,
                    as_of=price.as_of,
                    label=f"{value}%",
                    source=FactSource(
                        kind="calculation",
                        document_id=None,
                        page=None,
                        input_fact_ids=[target.fact_id, price.fact_id],
                    ),
                )
            )
            card.append(added[-1])
        return added

    def add_box(self, row: CatalogDocument) -> list[Fact]:
        """What the first-page box of one report states."""
        found = self._reader.box(row.document_id, row.version)
        if found is None:
            return []
        box = found.box
        money = {"unit": "per_share", "currency": box.currency}
        stated: list[tuple[str, Any, str | None, str, dict[str, Any]]] = [
            (
                "rating",
                box.rating_code,
                self._reader.rating_name(box.rating_code),
                row.report_date,
                {},
            ),
            ("price_target", box.price_target, None, row.report_date, money),
            ("horizon", box.horizon, box.horizon, row.report_date, {}),
            ("price", box.price, None, box.price_date or row.report_date, money),
        ]
        facts = [
            Fact.model_validate(
                {
                    "fact_id": f"f{number}",
                    "type": type_,
                    "company_key": found.company_key,
                    "value": value,
                    "unit": None,
                    "currency": None,
                    "period": None,
                    "as_of": as_of,
                    "label": label or values.money(value, box.currency),
                    "source": {
                        "kind": "report_box",
                        "document_id": row.document_id,
                        "page": found.page,
                        "input_fact_ids": [],
                    },
                    **unit,
                }
            )
            for number, (type_, value, label, as_of, unit) in enumerate(stated, start=1)
            if value is not None
        ]
        return self.add(facts)
