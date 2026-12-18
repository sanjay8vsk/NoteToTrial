"""Shared data models: patients, notes, and where they came from.

Every other package depends on this one; it depends on no other NoteToTrial package.
All models are immutable, strictly typed, and reject unknown fields.
"""

from notetotrial.models.ids import make_note_id, make_patient_id, sha256_hex, text_sha256
from notetotrial.models.note import Note, NoteStatus
from notetotrial.models.patient import BirthSex, Gender, Patient
from notetotrial.models.provenance import CodedConcept, SourceIdentifier, SourceProvenance

__all__ = [
    "BirthSex",
    "CodedConcept",
    "Gender",
    "Note",
    "NoteStatus",
    "Patient",
    "SourceIdentifier",
    "SourceProvenance",
    "make_note_id",
    "make_patient_id",
    "sha256_hex",
    "text_sha256",
]
