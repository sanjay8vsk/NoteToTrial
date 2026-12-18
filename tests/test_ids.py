"""Internal IDs are deterministic, never collide across kinds, and never change silently."""

import re
import uuid

import pytest

from notetotrial.models import make_note_id, make_patient_id, sha256_hex, text_sha256
from notetotrial.models.ids import NOTE_ID_PATTERN, PATIENT_ID_PATTERN


def test_same_input_gives_same_id() -> None:
    assert make_patient_id("synthea", "abc") == make_patient_id("synthea", "abc")
    assert make_note_id("synthea", "n1", 0) == make_note_id("synthea", "n1", 0)


def test_golden_values_never_change() -> None:
    """If this fails, the ID scheme changed and every stored ID would change with it."""
    assert make_patient_id("synthea", "fixture-patient-a") == "pat_1bdb427b3f5c5bd898a0d0e299f17d0e"
    assert make_note_id("synthea", "fixture-note-a1", 0) == "note_91090a0c8574573da58e4028cf2e299a"


def test_ids_are_documented_uuid5_values() -> None:
    """Restates the scheme from the module docstring, independently of the implementation."""
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, "urn:notetotrial:ids:v1")
    expected = uuid.uuid5(namespace, '["Patient","synthea","fixture-patient-a"]')
    assert make_patient_id("synthea", "fixture-patient-a") == f"pat_{expected.hex}"
    assert expected.version == 5


def test_ids_have_the_expected_format() -> None:
    assert re.fullmatch(PATIENT_ID_PATTERN, make_patient_id("synthea", "x"))
    assert re.fullmatch(NOTE_ID_PATTERN, make_note_id("synthea", "x", 0))


def test_patient_and_note_ids_never_collide() -> None:
    patient_hex = make_patient_id("synthea", "same-id").removeprefix("pat_")
    note_hex = make_note_id("synthea", "same-id", 0).removeprefix("note_")
    assert patient_hex != note_hex


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (("a|b", "c"), ("a", "b|c")),  # separators inside values can't create collisions
        (("synthea", "x"), ("other-source", "x")),  # the source system is part of the identity
        (("synthea", "x"), ("synthea", "X")),  # source IDs are case-sensitive opaque strings
    ],
)
def test_different_inputs_give_different_patient_ids(
    first: tuple[str, str], second: tuple[str, str]
) -> None:
    assert make_patient_id(*first) != make_patient_id(*second)


def test_attachment_index_is_part_of_the_note_id() -> None:
    assert make_note_id("synthea", "n1", 0) != make_note_id("synthea", "n1", 1)


def test_source_ids_are_opaque_strings() -> None:
    """Synthea IDs look like UUIDs but often aren't valid ones; any non-empty string works."""
    for source_id in ("not-a-uuid", "0", "üñí çødé", "Patient/123", " spaced "):
        assert make_patient_id("synthea", source_id).startswith("pat_")


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("", "x"), ValueError),
        (("synthea", ""), ValueError),
        ((None, "x"), TypeError),
        (("synthea", 42), TypeError),
    ],
)
def test_invalid_patient_id_inputs_are_rejected(args: tuple, error: type[Exception]) -> None:
    with pytest.raises(error):
        make_patient_id(*args)


@pytest.mark.parametrize(
    ("index", "error"), [(-1, ValueError), (True, TypeError), (1.0, TypeError)]
)
def test_invalid_attachment_index_is_rejected(index: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        make_note_id("synthea", "n1", index)  # type: ignore[arg-type]


def test_sha256_matches_the_standard_test_vector() -> None:
    assert sha256_hex(b"abc") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )


def test_text_fingerprint_changes_with_any_whitespace() -> None:
    assert text_sha256("note") != text_sha256("note ")
    assert text_sha256("a\nb") != text_sha256("a\r\nb")
