"""Shared building blocks for every data model."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from notetotrial.models.ids import NOTE_ID_PATTERN, PATIENT_ID_PATTERN, SHA256_PATTERN


class StrictModel(BaseModel):
    """Base class for all NoteToTrial models.

    - frozen: an object can't be changed after it is created.
    - extra="forbid": unknown fields are rejected, so nothing (a name, an SSN) slips in unnoticed.
    - strict: values are never converted silently; a string is not accepted as a date, a list is
      not accepted as a tuple, a datetime without a timezone is rejected.

    Strings are never stripped or otherwise altered.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


NonEmptyStr = Annotated[str, StringConstraints(min_length=1)]
NonNegativeInt = Annotated[int, Field(ge=0)]
Sha256Hex = Annotated[str, StringConstraints(pattern=SHA256_PATTERN)]
PatientId = Annotated[str, StringConstraints(pattern=PATIENT_ID_PATTERN)]
NoteId = Annotated[str, StringConstraints(pattern=NOTE_ID_PATTERN)]
