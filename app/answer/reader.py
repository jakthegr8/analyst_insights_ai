"""What the user of a turn may read, by the lists in force at the moment of the call."""

from collections.abc import Mapping, Sequence
from typing import Any

from app.facts import companies as matching
from app.facts import lookups
from app.facts.index import index
from app.models.answer import Fact, StatedValues
from app.models.api import User
from app.models.input import Company
from app.models.loading import CatalogDocument, ReportBox
from app.models.notes import Note
from app.notes import store as notes
from app.policy import snapshot as policy

Passage = Mapping[str, Any]


def is_of_note(passage: Passage) -> bool:
    """A passage of a private note, and not of a published report."""
    return bool(passage["collection"] == "internal")


class Reader:
    def __init__(self, user: User) -> None:
        self.user = user
        self._current: dict[str, StatedValues | None] = {}
        self.notes_owner = notes.owner_of(user)  # whose notes the user reads

    @property
    def snapshot(self) -> policy.Snapshot:
        """The snapshot of this moment: a grant or a restriction may change during a turn."""
        return policy.current_snapshot()

    # --- The lists in force ------------------------------------------------------

    def company(self, key: str) -> Company | None:
        return lookups.company_of(key)

    def company_name(self, key: str) -> str:
        """`Sample Rail Co. (ZZRL)`."""
        ticker = key.partition(":")[0]
        company = self.company(key)
        return f"{company.name} ({ticker})" if company else ticker

    def live_report(self, document_id: str) -> CatalogDocument | None:
        """The live version of a report that the user may read."""
        rows = index().reports.get(document_id, ())
        return next((row for row in rows if self._may_open(row)), None)

    def live_reports(self) -> list[CatalogDocument]:
        """The live reports that the user may read, newest first. One that names a restricted
        company is there as well, as for a search: its passages are screened one by one."""
        return [row for row in index().newest if self._may_open(row)]

    def _may_open(self, row: CatalogDocument) -> bool:
        snapshot = self.snapshot
        return snapshot.is_live(row.document_id, row.version) and snapshot.may_read(
            self.user.role, row.research_area, row.doc_kind
        )

    def box(self, document_id: str, version: int) -> ReportBox | None:
        return index().boxes.get((document_id, version))

    def rating_name(self, code: str | None) -> str | None:
        ratings = policy.current_lists().ratings
        return next((rating.name for rating in ratings if rating.code == code), None)

    def reads_equity(self) -> bool:
        return lookups.reads_equity(self.snapshot, self.user.role)

    async def current(self, company_key: str | None) -> StatedValues | None:
        """The rating and the target of the coverage list, for a user who may read equity."""
        if company_key is None or not self.reads_equity():
            return None
        if company_key not in self._current:
            found = await lookups.current_rating(self.snapshot, self.user.role, company_key)
            facts = {f.type: f for f in found.facts if f.source.kind == "coverage_list"}
            rating, target = facts.get("rating"), facts.get("price_target")
            newest = rating or target
            self._current[company_key] = (
                StatedValues(
                    rating_name=rating.label if rating else None,
                    price_target=float(target.value) if target else None,
                    currency=target.currency if target else None,
                    as_of=newest.as_of,
                )
                if newest
                else None
            )
        return self._current[company_key]

    # --- The restricted screen ------------------------------------------------------

    def any_restricted(self, company_keys: Sequence[str]) -> bool:
        return not self.snapshot.restricted_keys().isdisjoint(company_keys)

    def passage_is_restricted(self, passage: Passage) -> bool:
        """By the keys that the loader gave it, and by its words: a name that entered the company
        list after the load is in no key."""
        restricted = self.snapshot.restricted_keys()
        return lookups.names_restricted(
            restricted, passage["company_keys"], passage["tickers"]
        ) or self.names_restricted(f"{passage['text']}\n|\n{passage['answer_text']}")

    def names_restricted(self, text: str) -> bool:
        """Check 6: the matching rule finds a restricted company in the text."""
        return matching.names_restricted(self.snapshot, text)

    # --- Check 8: is it live now ------------------------------------------------------

    def fact_is_live(self, fact: Fact) -> bool:
        """Check 8 for a fact that a report states."""
        document_id = fact.source.document_id
        return document_id is None or self.live_report(document_id) is not None

    def passage_is_live(self, passage: Passage) -> bool:
        """Check 8 for a passage."""
        if is_of_note(passage):
            return self.note(passage) is not None
        snapshot = self.snapshot
        return snapshot.is_live(passage["document_id"], passage["version"]) and snapshot.may_read(
            self.user.role, passage["research_area"], passage["doc_kind"]
        )

    def note(self, passage: Passage) -> Note | None:
        """The note of a passage, when it is of this owner, not deleted and not changed since."""
        owner = self.notes_owner
        if owner is None or passage["author_ids"] != [owner]:
            return None
        note = notes.shelf(owner).notes.get(passage["document_id"])
        same = note and not note.deleted_at and note.version == passage["version"]
        return note if same else None

    def can_open(self, document_id: str) -> bool:
        """Whether `getReport` gives the report. One that names a restricted company may be cited,
        but it does not open."""
        try:
            lookups.readable_report(self.snapshot, self.user.role, document_id)
        except (lookups.ReportNotFound, lookups.ReportRestricted):
            return False
        return True
