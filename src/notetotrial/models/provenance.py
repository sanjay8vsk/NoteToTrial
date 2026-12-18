"""Where a record came from: source file, position, resource and loader version."""

import re
from typing import Self

from pydantic import field_validator, model_validator

from notetotrial.models.base import NonEmptyStr, NonNegativeInt, Sha256Hex, StrictModel

_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")


class CodedConcept(StrictModel):
    """One FHIR Coding, copied verbatim: e.g. LOINC ``34117-2`` "History and physical note"."""

    system: NonEmptyStr | None = None
    code: NonEmptyStr | None = None
    display: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _has_code_or_display(self) -> Self:
        if self.code is None and self.display is None:
            raise ValueError("a coding needs a code or a display text")
        return self


class SourceIdentifier(StrictModel):
    """One FHIR Identifier, copied verbatim."""

    system: NonEmptyStr | None = None
    value: NonEmptyStr


class SourceProvenance(StrictModel):
    """Exactly where in the raw data a record came from.

    ``source_file`` is relative to the folder that was loaded, so provenance is the same on every
    machine and never reveals local paths. Synthea puts (synthetic) patient names in its file
    names; real-world data may need file names sanitized before loading, so that identifying
    information does not end up in provenance.
    """

    source_system: NonEmptyStr
    source_file: NonEmptyStr
    source_file_sha256: Sha256Hex
    entry_index: NonNegativeInt | None  # position in Bundle.entry; None for a bare resource
    full_url: NonEmptyStr | None  # Bundle.entry.fullUrl
    resource_type: NonEmptyStr
    resource_id: NonEmptyStr
    loader: NonEmptyStr
    loader_version: NonEmptyStr

    @field_validator("source_file")
    @classmethod
    def _relative_posix_path(cls, value: str) -> str:
        parts = value.split("/")
        if (
            value.startswith("/")
            or "\\" in value
            or _WINDOWS_DRIVE.match(value)
            or any(part in ("", ".", "..") for part in parts)
        ):
            raise ValueError(
                "source_file must be a '/'-separated path relative to the loaded folder"
            )
        return value
