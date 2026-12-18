"""Problems found while loading. They are reported, never silently ignored.

Messages name files, positions, resource types and IDs only. They never quote note text or
patient details.
"""

from enum import StrEnum
from typing import Final, Self

from pydantic import model_validator

from notetotrial.models.base import NonEmptyStr, NonNegativeInt, StrictModel


class Severity(StrEnum):
    ERROR = "error"  # data that should have loaded could not be
    WARNING = "warning"  # something was skipped or left unknown on purpose; worth a look
    INFO = "info"  # expected and harmless; reported for transparency


class IssueCode(StrEnum):
    # Files and JSON structure
    UNREADABLE_FILE = "unreadable_file"
    INVALID_JSON = "invalid_json"
    NOT_A_RESOURCE = "not_a_resource"
    MALFORMED_BUNDLE = "malformed_bundle"
    MALFORMED_ENTRY = "malformed_entry"
    EMPTY_BUNDLE = "empty_bundle"
    # Resources
    MISSING_ID = "missing_id"
    INVALID_VALUE = "invalid_value"
    INVALID_RESOURCE = "invalid_resource"
    DUPLICATE_IDENTICAL = "duplicate_identical"
    DUPLICATE_CONFLICT = "duplicate_conflict"
    # Notes
    ENTERED_IN_ERROR = "entered_in_error"
    UNRESOLVED_SUBJECT = "unresolved_subject"
    NO_INLINE_TEXT = "no_inline_text"
    UNSUPPORTED_CONTENT_TYPE = "unsupported_content_type"
    INVALID_BASE64 = "invalid_base64"
    UNDECODABLE_TEXT = "undecodable_text"
    EMPTY_TEXT = "empty_text"


SEVERITY: Final[dict[IssueCode, Severity]] = {
    IssueCode.UNREADABLE_FILE: Severity.ERROR,
    IssueCode.INVALID_JSON: Severity.ERROR,
    IssueCode.NOT_A_RESOURCE: Severity.ERROR,
    IssueCode.MALFORMED_BUNDLE: Severity.ERROR,
    IssueCode.MALFORMED_ENTRY: Severity.WARNING,
    IssueCode.EMPTY_BUNDLE: Severity.INFO,
    IssueCode.MISSING_ID: Severity.WARNING,
    IssueCode.INVALID_VALUE: Severity.WARNING,
    IssueCode.INVALID_RESOURCE: Severity.ERROR,
    IssueCode.DUPLICATE_IDENTICAL: Severity.INFO,
    IssueCode.DUPLICATE_CONFLICT: Severity.ERROR,
    IssueCode.ENTERED_IN_ERROR: Severity.INFO,
    IssueCode.UNRESOLVED_SUBJECT: Severity.ERROR,
    IssueCode.NO_INLINE_TEXT: Severity.WARNING,
    IssueCode.UNSUPPORTED_CONTENT_TYPE: Severity.WARNING,
    IssueCode.INVALID_BASE64: Severity.ERROR,
    IssueCode.UNDECODABLE_TEXT: Severity.ERROR,
    IssueCode.EMPTY_TEXT: Severity.WARNING,
}


class LoadIssue(StrictModel):
    """One problem, located as precisely as possible."""

    severity: Severity
    code: IssueCode
    message: NonEmptyStr
    source_file: NonEmptyStr
    entry_index: NonNegativeInt | None = None
    resource_type: NonEmptyStr | None = None
    resource_id: NonEmptyStr | None = None

    @model_validator(mode="after")
    def _severity_matches_code(self) -> Self:
        if self.severity is not SEVERITY[self.code]:
            raise ValueError(f"{self.code} issues have severity {SEVERITY[self.code]}")
        return self


def make_issue(
    code: IssueCode,
    message: str,
    *,
    source_file: str,
    entry_index: int | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
) -> LoadIssue:
    """Create an issue with the severity that belongs to its code."""
    return LoadIssue(
        severity=SEVERITY[code],
        code=code,
        message=message,
        source_file=source_file,
        entry_index=entry_index,
        resource_type=resource_type,
        resource_id=resource_id,
    )
