"""Deterministic internal identifiers and content fingerprints.

Internal IDs are *derived* from where a record came from, never generated at random. Loading the
same source twice, on any machine, therefore gives the same IDs.

Each ID is a prefix plus a UUID version 5: a hash of a fixed namespace and a name. The name is the
record kind, source system and source ID, written as a JSON array, so different inputs can never
produce the same name (``("a|b", "c")`` and ``("a", "b|c")`` stay distinct). The prefix makes the
kind of an ID visible at a glance: ``pat_…`` for patients, ``note_…`` for notes.

These are identifiers, not security tokens.

Never change ``ID_NAMESPACE`` or the name format: every ID derived so far would change.
"""

import hashlib
import json
import uuid
from typing import Final

ID_NAMESPACE: Final = uuid.uuid5(uuid.NAMESPACE_URL, "urn:notetotrial:ids:v1")

PATIENT_ID_PREFIX: Final = "pat_"
NOTE_ID_PREFIX: Final = "note_"
PATIENT_ID_PATTERN: Final = r"^pat_[0-9a-f]{32}$"
NOTE_ID_PATTERN: Final = r"^note_[0-9a-f]{32}$"
SHA256_PATTERN: Final = r"^[0-9a-f]{64}$"


def _require_non_empty(value: object, what: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{what} must be a string, not {type(value).__name__}")
    if not value:
        raise ValueError(f"{what} must not be empty")


def _derive(*parts: str | int) -> str:
    name = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return uuid.uuid5(ID_NAMESPACE, name).hex


def make_patient_id(source_system: str, source_patient_id: str) -> str:
    """Return the internal ID for a patient, e.g. ``pat_3f2a…`` (32 hex characters)."""
    _require_non_empty(source_system, "source_system")
    _require_non_empty(source_patient_id, "source_patient_id")
    return PATIENT_ID_PREFIX + _derive("Patient", source_system, source_patient_id)


def make_note_id(source_system: str, source_note_id: str, attachment_index: int) -> str:
    """Return the internal ID for the note in one attachment of a FHIR DocumentReference."""
    _require_non_empty(source_system, "source_system")
    _require_non_empty(source_note_id, "source_note_id")
    # bool is a subclass of int in Python; True must not quietly become attachment 1.
    if type(attachment_index) is not int:
        raise TypeError("attachment_index must be an int")
    if attachment_index < 0:
        raise ValueError("attachment_index must not be negative")
    return NOTE_ID_PREFIX + _derive(
        "DocumentReference", source_system, source_note_id, attachment_index
    )


def sha256_hex(data: bytes) -> str:
    """SHA-256 of raw bytes, as 64 lowercase hex characters."""
    return hashlib.sha256(data).hexdigest()


def text_sha256(text: str) -> str:
    """SHA-256 of a text's UTF-8 bytes. Any change to the text, even whitespace, changes it."""
    return sha256_hex(text.encode("utf-8"))
