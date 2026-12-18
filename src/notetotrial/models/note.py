"""The Note model: one clinical note's exact text, with its source and timing."""

from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, StringConstraints, model_validator

from notetotrial.models.base import (
    NonEmptyStr,
    NonNegativeInt,
    NoteId,
    PatientId,
    Sha256Hex,
    StrictModel,
)
from notetotrial.models.ids import make_note_id, make_patient_id, text_sha256
from notetotrial.models.provenance import CodedConcept, SourceIdentifier, SourceProvenance

NoteStatus = Literal["current", "superseded"]
"""FHIR DocumentReference status. ``entered-in-error`` notes are never loaded.

In Synthea data, ``superseded`` marks every note except a patient's latest one; it does not mean
the note was replaced or withdrawn.
"""

NoteText = Annotated[str, StringConstraints(min_length=1)]


class Note(StrictModel):
    """The text of one attachment of a FHIR DocumentReference, exactly as decoded.

    ``text`` is never stripped, re-wrapped or normalized: later stages point into it by character
    offset, so even a removed trailing space would break them. ``text_sha256`` must match it.

    The three times are kept apart and never substituted for one another:
    ``note_datetime`` is when the note was written (DocumentReference.date); ``period_start`` and
    ``period_end`` are the visit it belongs to (DocumentReference.context.period).
    """

    note_id: NoteId
    patient_id: PatientId
    source_system: NonEmptyStr
    source_note_id: NonEmptyStr  # FHIR DocumentReference.id, verbatim; an opaque string
    source_patient_id: NonEmptyStr  # the Patient.id that DocumentReference.subject resolved to
    attachment_index: NonNegativeInt  # position in DocumentReference.content
    text: NoteText
    text_sha256: Sha256Hex
    content_type: NonEmptyStr  # verbatim, e.g. "text/plain; charset=utf-8"
    note_datetime: AwareDatetime | None
    period_start: AwareDatetime | None
    period_end: AwareDatetime | None
    encounter_references: tuple[NonEmptyStr, ...]  # context.encounter references, verbatim
    status: NoteStatus | None
    note_types: tuple[CodedConcept, ...]  # every DocumentReference.type coding
    categories: tuple[CodedConcept, ...]  # every DocumentReference.category coding
    source_identifiers: tuple[SourceIdentifier, ...]
    provenance: SourceProvenance

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.note_id != make_note_id(
            self.source_system, self.source_note_id, self.attachment_index
        ):
            raise ValueError("note_id does not match source_system, source_note_id and attachment")
        if self.patient_id != make_patient_id(self.source_system, self.source_patient_id):
            raise ValueError("patient_id does not match source_system and source_patient_id")
        if self.text_sha256 != text_sha256(self.text):
            raise ValueError("text_sha256 does not match text")
        prov = self.provenance
        if (prov.source_system, prov.resource_type, prov.resource_id) != (
            self.source_system,
            "DocumentReference",
            self.source_note_id,
        ):
            raise ValueError("provenance does not describe this DocumentReference")
        if (
            self.period_start is not None
            and self.period_end is not None
            and self.period_start > self.period_end
        ):
            raise ValueError("period_start is after period_end")
        return self
