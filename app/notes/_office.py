"""What an Excel file and a Word file have in common: XML parts in a ZIP file."""

import re
import zipfile
from collections.abc import Mapping
from io import BytesIO
from xml.sax.saxutils import escape

HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006"
# The characters that XML does not allow. A text that is read from a PDF can hold them.
_NOT_IN_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def clean(text: str) -> str:
    return escape(_NOT_IN_XML.sub("", text), {'"': "&quot;"})


def relations(targets: Mapping[str, tuple[str, str]]) -> str:
    """By identifier: the kind of the part and its path."""
    rows = "".join(
        f'<Relationship Id="{key}" Type="{OFFICE}/{kind}" Target="{path}"/>'
        for key, (kind, path) in targets.items()
    )
    return f'{HEAD}<Relationships xmlns="{_PACKAGE}/relationships">{rows}</Relationships>'


def package(parts: Mapping[str, str], types: Mapping[str, str]) -> bytes:
    """`parts`: path to XML. `types`: path to the content type of the part."""
    rows = "".join(
        f'<Override PartName="/{path}" ContentType="{kind}"/>' for path, kind in types.items()
    )
    listed = (
        f'{HEAD}<Types xmlns="{_PACKAGE}/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{rows}</Types>'
    )
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
        for path, content in {"[Content_Types].xml": listed, **parts}.items():
            # A fixed time: the bytes carry no time of the system clock (decision D-16).
            file.writestr(zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0)), content,
                          zipfile.ZIP_DEFLATED)
    return out.getvalue()
