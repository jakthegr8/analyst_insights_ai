"""The fixed texts of `app/texts.py` are those of docs/contracts.md, section 7."""

import re
from pathlib import Path

from app import texts
from tests.contract.schemas import api_description

CONTRACT = Path(__file__).resolve().parents[2] / "docs" / "contracts.md"


def _texts_of_the_contract() -> dict[str, str]:
    section = CONTRACT.read_text().split("\n## 7.")[1].split("\n## 8.")[0]
    keys = r"(?:label|decline|reply|notice|follow_up|notes)[a-z_.]*"
    rows = re.findall(rf"^\| `({keys})` \| (.+?) \|$", section, re.M)
    return dict(rows)


def test_the_texts_are_those_of_the_contract() -> None:
    contract = _texts_of_the_contract()
    assert len(contract) >= 27
    assert texts.TEXTS == contract


def test_a_text_with_a_slot_is_filled() -> None:
    filled = texts.text("decline.restricted", tickers="ZZBK")
    assert "ZZBK" in filled and "{" not in filled


def test_every_error_code_has_one_fixed_message() -> None:
    error = api_description()["components"]["schemas"]["Error"]
    codes = error["properties"]["error"]["properties"]["code"]["enum"]
    assert sorted(texts.ERROR_MESSAGES) == sorted(codes)
    example = error["examples"][0]["error"]
    assert texts.ERROR_MESSAGES[example["code"]] == example["message"]
