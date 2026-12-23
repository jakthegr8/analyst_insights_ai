"""What every model of `app/models/` shares.

A model matches one definition of `contracts/schemas/*.schema.json` or one
schema of `contracts/openapi.yaml`: the same field names, the same mandatory
fields and the same allowed values. `tests/contract/test_schemas.py` proves it.

Times and dates stay text, in the form of the schemas: `app/clock.py` writes
and reads them.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


class Model(BaseModel):
    """No unknown field. Field names and JSON names are the same."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)

    def as_json(self) -> dict[str, Any]:
        """The model as the JSON object that its schema describes."""
        return self.model_dump(mode="json")


CompanyKey = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9.\-]{1,12}:[A-Z0-9]{2,8}$")]
DocumentId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_\-]{1,64}$")]
Uuid = Annotated[str, StringConstraints(pattern=r"^[0-9a-f\-]{36}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Date = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
DateTime = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$"
    ),
]

ResearchArea = Literal["equity", "economics", "ficc"]
Role = Literal[
    "analyst", "editorial", "compliance_officer", "sales", "marketing", "trading", "administrator"
]
Side = Literal["buy", "sell", "none"]
