"""The brief on "my names" (docs/specs/11-lookups.md)."""

from typing import Any

from app.facts import brief, lookups
from app.models.api import Brief, BriefItem, User
from app.policy import snapshot
from app.policy.snapshot import current_snapshot
from contracts.ports import FileStore
from tests.contract.schemas import check_api
from tests.facts.catalogue import (
    BOXES,
    CATALOGUE,
    HOLDINGS,
    PIPELINES,
    RAIL,
    Row,
    change,
    code,
    name,
    put_rows,
    rows_of,
)
from tests.facts.conftest import ANALYST, KEEPER, Site

ESTIMATES = "estimates.jsonl"


async def the_brief(user: User = ANALYST) -> Brief:
    return await brief.brief(current_snapshot(), user)


def of(reply: Brief, kind: str, company_key: str = RAIL) -> list[BriefItem]:
    return [item for item in reply.items if (item.kind, item.company_key) == (kind, company_key)]


async def test_a_change_of_a_price_target(files: FileStore) -> None:
    """Scenario: A change of a price target."""
    [item] = of(await the_brief(), "target_change")
    assert item.text == (
        "Sample Rail Co.: the price target changed from $36.00 to $38.00, "
        "as the report of 26 Sep 2025 states."
    )
    assert (item.as_of, item.document_id) == ("2025-09-26", "RPT000124")
    assert (item.company_name, item.ticker) == ("Sample Rail Co.", "ZZRL")
    assert item.question == "Why did the price target on Sample Rail Co. change?"


async def test_a_restricted_company_in_the_brief(files: FileStore, clock: Any) -> None:
    """Scenario: A restricted company in the brief."""
    clock.advance(days=1)  # Sample Pipelines Co. is restricted now
    await snapshot.refresh()
    reply = await the_brief()
    assert reply.restricted == ["ZZPL"]
    assert len(reply.items) == 7
    assert PIPELINES not in {item.company_key for item in reply.items}
    assert "Pipelines" not in str(reply) and "ZZPL" not in str(reply.items)


async def test_the_brief_of_an_empty_list(files: FileStore) -> None:
    """Scenario: The brief of an empty list."""
    assert await the_brief(KEEPER) == Brief(has_names=False, items=[], restricted=[])


async def test_the_newest_items_come_first(files: FileStore) -> None:
    """Scenario: The newest items come first."""
    reply = await the_brief()
    days = [item.as_of for item in reply.items]
    assert len(days) == 8 and days == sorted(days, reverse=True)
    # The ninth and oldest item is left out: the list of this one company holds it.
    lookups.keep_my_company_keys(KEEPER, [PIPELINES])
    assert [item.kind for item in (await the_brief(KEEPER)).items] == [
        "new_report",
        "target_change",
    ]
    assert not of(reply, "target_change", PIPELINES)


async def test_the_order_of_the_items(files: FileStore) -> None:
    """The date, newest first, then the company name from A to Z, then the table."""
    reply = await the_brief()
    assert reply.has_names and reply.restricted == []
    assert [(item.as_of, item.company_key, item.kind) for item in reply.items] == [
        ("2025-09-26", RAIL, "new_report"),
        ("2025-09-26", RAIL, "target_change"),
        ("2025-09-26", RAIL, "estimate_change"),
        ("2025-09-26", RAIL, "estimate_change"),
        ("2025-09-26", RAIL, "score_change"),
        ("2025-09-26", HOLDINGS, "score_change"),
        ("2025-09-19", HOLDINGS, "estimate_change"),
        ("2025-08-14", PIPELINES, "new_report"),
    ]


async def test_a_new_report(files: FileStore) -> None:
    [item] = of(await the_brief(), "new_report")
    assert item.text == (
        'Sample Rail Co.: new report "ZZRL: Target raised after the September traffic data", '
        "of 26 Sep 2025."
    )
    assert (item.as_of, item.document_id) == ("2025-09-26", "RPT000124")
    # As the starter question of the same words: the name ends with a full stop of its own.
    assert item.question == "Summarise the new report on Sample Rail Co."


async def test_a_change_of_a_rating(files: FileStore) -> None:
    assert not of(await the_brief(), "rating_change")  # the two newest boxes state one rating
    rows = await rows_of(files, BOXES)
    earlier = next(row for row in rows if row["document_id"] == "RPT000123")
    earlier["box"]["rating_code"] = code(2)
    await put_rows(files, BOXES, rows)
    await snapshot.refresh()
    [item] = of(await the_brief(), "rating_change")
    assert item.text == (
        f"Sample Rail Co.: the rating changed from {name(2)} to {name(1)}, "
        "as the report of 26 Sep 2025 states."
    )
    assert (item.as_of, item.document_id) == ("2025-09-26", "RPT000124")
    assert item.question == "Why did the rating on Sample Rail Co. change?"


async def test_a_change_of_an_estimate(files: FileStore) -> None:
    reply = await the_brief()
    first, second = of(reply, "estimate_change")  # one item for each row, in the order of the file
    assert first.text == (
        "Sample Rail Co.: the EPS estimate for FY2025 changed from $2.00 to $2.10, "
        "as of 26 Sep 2025."
    )
    assert (first.as_of, first.document_id) == ("2025-09-26", "RPT000124")
    assert second.question == "What is the EPS estimate for Sample Rail Co. for FY2026?"
    [item] = of(reply, "estimate_change", HOLDINGS)
    assert (item.as_of, item.document_id) == ("2025-09-19", None)

    row: Row = {"metric": "Revenue", "unit": "millions", "currency": None, "as_of": "2025-09-20"}
    rows = [
        # The currency of the company; a report that names a restricted company is not opened.
        row
        | {"company_key": RAIL, "period": "Q1 2026", "value": 1240, "previous_value": 1180.5}
        | {"source_document_id": "RPT000501"},
        row | {"company_key": RAIL, "period": "Q2 2026", "value": 1300, "previous_value": 1300},
        row | {"company_key": RAIL, "period": "Q3 2026", "value": 1300, "previous_value": None},
    ]
    await put_rows(files, ESTIMATES, rows)
    await snapshot.refresh()
    [item] = of(await the_brief(), "estimate_change")
    assert item.text == (
        "Sample Rail Co.: the Revenue estimate for Q1 2026 changed from $1,180.5 million "
        "to $1,240 million, as of 20 Sep 2025."
    )
    assert item.document_id is None


async def test_a_change_of_a_model_score(files: FileStore) -> None:
    reply = await the_brief()
    [up], [down] = of(reply, "score_change"), of(reply, "score_change", HOLDINGS)
    assert up.text == (
        "Sample Rail Co.: the model score is 0.62, up 0.05 over one month, as of 26 Sep 2025."
    )
    assert down.text == (
        "Sample Rail Holdings Co.: the model score is -0.20, down 0.08 over one month, "
        "as of 26 Sep 2025."
    )
    assert (up.as_of, up.document_id) == ("2025-09-26", None)
    assert up.question == "What is the model score of Sample Rail Co.?"
    assert not of(reply, "score_change", PIPELINES)  # a change of 0.00


async def test_a_role_without_equity_research(files: FileStore) -> None:
    row = {"role": "trading", "research_areas": ["economics"], "doc_kinds": None}
    await put_rows(files, "entitlements.jsonl", [row])
    await snapshot.refresh()
    for role in ("trading", "administrator"):  # a role with another area, a role with no row
        reply = await the_brief(ANALYST.model_copy(update={"role": role}))
        assert reply == Brief(has_names=True, items=[], restricted=[])


async def test_a_title_that_names_a_restricted_company(files: FileStore) -> None:
    await change(files, CATALOGUE, "RPT000124", title="ZZRL: A target above that of Sample Bank")
    # The text of an item is screened as well, wherever a name in it comes from.
    rows = await rows_of(files, ESTIMATES)
    await put_rows(files, ESTIMATES, [rows[0] | {"metric": "Sample Bank Co. EPS"}, *rows[1:]])
    await snapshot.refresh()
    reply = await the_brief()
    # The report is closed: the newest one that the user can open takes its place.
    assert [item.document_id for item in of(reply, "new_report")] == ["RPT000123"]
    assert [item.document_id for item in of(reply, "target_change")] == [None]
    assert len(of(reply, "estimate_change")) == 1
    assert "Sample Bank" not in str(reply)


def test_the_route(site: Site) -> None:
    reply = site.get("/api/brief")
    assert reply.status_code == 200
    check_api("Brief", reply.json())
    assert reply.json()["has_names"] and len(reply.json()["items"]) == 8
    assert reply.json()["items"][1]["document_id"] == "RPT000124"
    site.user = KEEPER
    assert site.get("/api/brief").json() == {"has_names": False, "items": [], "restricted": []}
