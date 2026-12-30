"""The policy wording and the claims manual, split into their sections."""

import re

from backend.store import DATA

DOCUMENTS = ["policy_wording", "claims_manual"]
SECTION = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
NOTE = re.compile(r"^\*\*(.+?)\.\*\*", re.MULTILINE)


def split(document: str) -> tuple[str, dict[int, tuple[str, str]]]:
    """Return a document's opening text, and its sections' titles and text."""
    text = (DATA / f"{document}.md").read_text(encoding="utf-8")
    opening, *parts = SECTION.split(text)
    sections = {
        int(number): (title, body.strip())
        for number, title, body in zip(
            parts[::3], parts[1::3], parts[2::3], strict=True
        )
    }
    return opening.strip(), sections


def contents() -> list[dict[str, object]]:
    """Return each document's opening text and its list of sections."""
    documents: list[dict[str, object]] = []
    for document in DOCUMENTS:
        opening, sections = split(document)
        listed = [
            {"section": number, "title": title, "notes": NOTE.findall(body)}
            for number, (title, body) in sections.items()
        ]
        documents.append({"document": document, "opening": opening, "sections": listed})
    return documents


def find_section(document: str, section: int) -> dict[str, object] | None:
    """Return one section, or None when there is no such section."""
    if document not in DOCUMENTS:
        return None
    _, sections = split(document)
    if section not in sections:
        return None
    title, text = sections[section]
    return {"document": document, "section": section, "title": title, "text": text}
