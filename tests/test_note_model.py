"""The Note model: exact text, consistent fingerprints and IDs, separate times."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from notetotrial.models import Note, make_note_id, text_sha256

TRICKY_TEXTS = [
    "\nStarts and ends with a newline\n",
    "Trailing spaces   \nand a tab\there\n",
    "Windows line endings\r\nkept\r\n",
    "Old Mac line ending\rkept",
    "Non-ASCII: café, naïve, µg, 😀",
    "   ",  # whitespace only is still text, kept as-is
    "﻿Starts with a byte-order mark",
]


def _with_text(note_fields: dict[str, Any], text: str) -> dict[str, Any]:
    return {**note_fields, "text": text, "text_sha256": text_sha256(text)}


def test_valid_note(note_fields: dict[str, Any]) -> None:
    note = Note(**note_fields)
    assert note.note_id == make_note_id("synthea", "fixture-note-a1", 0)


@pytest.mark.parametrize("text", TRICKY_TEXTS)
def test_text_is_kept_exactly(note_fields: dict[str, Any], text: str) -> None:
    note = Note(**_with_text(note_fields, text))
    assert note.text == text
    assert len(note.text) == len(text)


@pytest.mark.parametrize("text", TRICKY_TEXTS)
def test_text_survives_json_round_trip(note_fields: dict[str, Any], text: str) -> None:
    note = Note(**_with_text(note_fields, text))
    assert Note.model_validate_json(note.model_dump_json()).text == text


def test_json_round_trip_is_exact(note_fields: dict[str, Any]) -> None:
    note = Note(**note_fields)
    assert Note.model_validate_json(note.model_dump_json()) == note


def test_empty_text_is_rejected(note_fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Note(**_with_text(note_fields, ""))


def test_fingerprint_must_match_text(note_fields: dict[str, Any]) -> None:
    fields = {**note_fields, "text_sha256": text_sha256(note_fields["text"].strip())}
    with pytest.raises(ValidationError, match="text_sha256"):
        Note(**fields)


def test_note_id_must_match_its_source(note_fields: dict[str, Any]) -> None:
    fields = {**note_fields, "note_id": make_note_id("synthea", "fixture-note-a1", 1)}
    with pytest.raises(ValidationError, match="note_id does not match"):
        Note(**fields)


def test_patient_id_must_match_source_patient(note_fields: dict[str, Any]) -> None:
    fields = {**note_fields, "source_patient_id": "someone-else"}
    with pytest.raises(ValidationError, match="patient_id does not match"):
        Note(**fields)


@pytest.mark.parametrize(
    "change", [{"resource_type": "DiagnosticReport"}, {"resource_id": "other"}]
)
def test_provenance_must_describe_this_document(
    note_fields: dict[str, Any], change: dict[str, str]
) -> None:
    provenance = note_fields["provenance"].model_copy(update=change)
    with pytest.raises(ValidationError, match="provenance"):
        Note(**{**note_fields, "provenance": provenance})


def test_times_are_independent(note_fields: dict[str, Any]) -> None:
    """A missing written-time is not filled in from the visit, or the other way round."""
    note = Note(**{**note_fields, "note_datetime": None})
    assert note.note_datetime is None
    assert note.period_start is not None
    note = Note(**{**note_fields, "period_start": None, "period_end": None})
    assert note.note_datetime is not None


def test_period_must_not_run_backwards(note_fields: dict[str, Any]) -> None:
    fields = {**note_fields, "period_start": note_fields["period_end"]}
    assert Note(**fields).period_start == Note(**fields).period_end  # zero-length is fine
    fields = {
        **note_fields,
        "period_start": note_fields["period_end"],
        "period_end": note_fields["period_start"],
    }
    with pytest.raises(ValidationError, match="period_start is after period_end"):
        Note(**fields)


@pytest.mark.parametrize("field", ["note_datetime", "period_start", "period_end"])
def test_times_need_a_timezone(note_fields: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError, match="timezone"):
        Note(**{**note_fields, field: datetime(2020, 3, 1, 9, 30)})


@pytest.mark.parametrize("status", ["current", "superseded", None])
def test_allowed_statuses(note_fields: dict[str, Any], status: str | None) -> None:
    assert Note(**{**note_fields, "status": status}).status == status


def test_entered_in_error_is_not_a_valid_note_status(note_fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Note(**{**note_fields, "status": "entered-in-error"})


@pytest.mark.parametrize(
    "field", ["note_types", "categories", "source_identifiers", "encounter_references"]
)
def test_lists_are_not_silently_converted_to_tuples(
    note_fields: dict[str, Any], field: str
) -> None:
    with pytest.raises(ValidationError):
        Note(**{**note_fields, field: []})


def test_note_is_immutable(note_fields: dict[str, Any]) -> None:
    note = Note(**note_fields)
    with pytest.raises(ValidationError):
        note.text = "changed"  # type: ignore[misc]


def test_utc_times_compare_by_instant(note_fields: dict[str, Any]) -> None:
    note = Note(**note_fields)
    assert note.note_datetime == datetime(2020, 3, 1, 9, 30, tzinfo=UTC)
