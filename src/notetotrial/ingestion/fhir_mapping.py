"""Map single FHIR R4 resources to NoteToTrial models.

Rules:

- Only ``Patient`` resources become patients, and only ``DocumentReference`` text attachments
  become notes. Other resources that carry text (for example ``DiagnosticReport.presentedForm``,
  which in Synthea repeats every note) are never notes.
- Note text is decoded exactly (base64, then the declared charset, strictly) and never altered.
- A value that is missing or can't be read becomes ``None`` (unknown). It is never guessed, and
  never replaced by a value from another field.
- Patient identifiers such as names, SSNs, addresses and phone numbers are never read.

Each function returns what it could build plus the issues it found; it never raises for bad
input data.
"""

import base64
import binascii
import codecs
import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any, get_args

from pydantic import ValidationError

from notetotrial import __version__
from notetotrial.ingestion.fhir_reader import RawResource
from notetotrial.ingestion.issues import IssueCode, LoadIssue, make_issue
from notetotrial.models import (
    BirthSex,
    CodedConcept,
    Gender,
    Note,
    NoteStatus,
    Patient,
    SourceIdentifier,
    SourceProvenance,
    make_note_id,
    make_patient_id,
    text_sha256,
)

LOADER_NAME = "notetotrial.ingestion"
US_CORE_BIRTH_SEX_URL = "http://hl7.org/fhir/us/core/StructureDefinition/us-core-birthsex"

SubjectResolver = Callable[[str, RawResource], str | None]
"""Given a subject reference and the note's RawResource, return the patient's source ID or None."""

_GENDERS = frozenset(get_args(Gender))
_BIRTH_SEXES = frozenset(get_args(BirthSex))
_NOTE_STATUSES = frozenset(get_args(NoteStatus))
_FHIR_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_FHIR_PARTIAL_DATE = re.compile(r"\d{4}(-\d{2})?")
_FHIR_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})")
_BASE64_WHITESPACE = re.compile(r"[ \t\r\n]")


class _Issues:
    """Collects issues for one resource, filling in where it was found."""

    def __init__(self, raw: RawResource) -> None:
        self._raw = raw
        self.items: list[LoadIssue] = []

    def add(self, code: IssueCode, message: str) -> None:
        self.items.append(
            make_issue(
                code,
                message,
                source_file=self._raw.source.relative_path,
                entry_index=self._raw.entry_index,
                resource_type=self._raw.resource_type,
                resource_id=self._raw.resource_id,
            )
        )


def _provenance(raw: RawResource, source_system: str, resource_id: str) -> SourceProvenance:
    return SourceProvenance(
        source_system=source_system,
        source_file=raw.source.relative_path,
        source_file_sha256=raw.source.sha256,
        entry_index=raw.entry_index,
        full_url=raw.full_url,
        resource_type=raw.resource_type,
        resource_id=resource_id,
        loader=LOADER_NAME,
        loader_version=__version__,
    )


def _short(exc: ValidationError) -> str:
    """A one-line summary of a validation error, without echoing input values."""
    return "; ".join(err["msg"] for err in exc.errors(include_input=False, include_url=False))


# ---------------------------------------------------------------------------------------------
# FHIR primitive values
# ---------------------------------------------------------------------------------------------


def _date(value: object, field: str, issues: _Issues) -> date | None:
    """FHIR ``date``. Only full dates (YYYY-MM-DD) are kept; partial dates become None."""
    if value is None:
        return None
    if isinstance(value, str) and _FHIR_DATE.fullmatch(value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    elif isinstance(value, str) and _FHIR_PARTIAL_DATE.fullmatch(value):
        issues.add(IssueCode.INVALID_VALUE, f"{field} is a partial date; stored as unknown")
        return None
    issues.add(IssueCode.INVALID_VALUE, f"{field} is not a valid FHIR date; stored as unknown")
    return None


def _datetime(value: object, field: str, issues: _Issues) -> datetime | None:
    """FHIR ``dateTime``/``instant`` with a time and a timezone; anything else becomes None."""
    if value is None:
        return None
    if isinstance(value, str) and _FHIR_DATETIME.fullmatch(value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    issues.add(
        IssueCode.INVALID_VALUE,
        f"{field} is not a full date-time with a timezone; stored as unknown",
    )
    return None


def _optional_text(value: object, field: str, issues: _Issues) -> str | None:
    """A FHIR string kept verbatim; a missing or empty value is None."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return value
    issues.add(IssueCode.INVALID_VALUE, f"{field} is not a string; ignored")
    return None


def _codings(concepts: list[Any], field: str, issues: _Issues) -> tuple[CodedConcept, ...]:
    """Every Coding of every CodeableConcept, in order, copied verbatim."""
    result: list[CodedConcept] = []
    for concept in concepts:
        codings = concept.get("coding", []) if isinstance(concept, dict) else None
        if not isinstance(codings, list):
            issues.add(IssueCode.INVALID_VALUE, f"{field} is not a valid CodeableConcept; ignored")
            continue
        for coding in codings:
            if not isinstance(coding, dict):
                issues.add(IssueCode.INVALID_VALUE, f"a {field} coding is not an object; ignored")
                continue
            try:
                result.append(
                    CodedConcept(
                        system=_optional_text(coding.get("system"), f"{field}.system", issues),
                        code=_optional_text(coding.get("code"), f"{field}.code", issues),
                        display=_optional_text(coding.get("display"), f"{field}.display", issues),
                    )
                )
            except ValidationError as exc:
                issues.add(IssueCode.INVALID_VALUE, f"a {field} coding is unusable: {_short(exc)}")
    return tuple(result)


def _list(value: object, field: str, issues: _Issues) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    issues.add(IssueCode.INVALID_VALUE, f"{field} is not a list; ignored")
    return []


# ---------------------------------------------------------------------------------------------
# Patient
# ---------------------------------------------------------------------------------------------


def _gender(value: object, issues: _Issues) -> Gender | None:
    if value is None:
        return None
    # isinstance first: "in" on a set raises TypeError for unhashable values such as lists.
    if isinstance(value, str) and value in _GENDERS:
        return value  # type: ignore[return-value]
    issues.add(IssueCode.INVALID_VALUE, "gender is not a FHIR administrative gender; unknown")
    return None


def _birth_sex(extensions: list[Any], issues: _Issues) -> BirthSex | None:
    values = [
        ext.get("valueCode")
        for ext in extensions
        if isinstance(ext, dict) and ext.get("url") == US_CORE_BIRTH_SEX_URL
    ]
    if not values:
        return None
    if not all(isinstance(value, str) and value in _BIRTH_SEXES for value in values):
        issues.add(IssueCode.INVALID_VALUE, "birth sex extension has an unknown code; unknown")
        return None
    if len(set(values)) > 1:
        issues.add(IssueCode.INVALID_VALUE, "conflicting birth sex extensions; unknown")
        return None
    return values[0]


def _death(resource: dict[str, Any], issues: _Issues) -> tuple[bool | None, datetime | None]:
    """Death is only recorded when the source states it. Silence means unknown, not alive."""
    has_time = resource.get("deceasedDateTime") is not None
    has_flag = resource.get("deceasedBoolean") is not None
    if has_time and has_flag:
        issues.add(IssueCode.INVALID_VALUE, "both deceasedBoolean and deceasedDateTime; unknown")
        return None, None
    if has_time:  # death is stated even if the time can't be read
        return True, _datetime(resource["deceasedDateTime"], "deceasedDateTime", issues)
    if has_flag:
        flag = resource["deceasedBoolean"]
        if isinstance(flag, bool):
            return flag, None
        issues.add(IssueCode.INVALID_VALUE, "deceasedBoolean is not true or false; unknown")
    return None, None


def map_patient(raw: RawResource, *, source_system: str) -> tuple[Patient | None, list[LoadIssue]]:
    """Map a FHIR Patient. Only eligibility-relevant, non-identifying fields are read."""
    issues = _Issues(raw)
    source_id = raw.resource_id
    if source_id is None:
        issues.add(IssueCode.MISSING_ID, "Patient has no id; skipped")
        return None, issues.items

    resource = raw.resource
    deceased, deceased_at = _death(resource, issues)
    try:
        patient = Patient(
            patient_id=make_patient_id(source_system, source_id),
            source_system=source_system,
            source_patient_id=source_id,
            birth_date=_date(resource.get("birthDate"), "birthDate", issues),
            gender=_gender(resource.get("gender"), issues),
            birth_sex=_birth_sex(_list(resource.get("extension"), "extension", issues), issues),
            deceased=deceased,
            deceased_at=deceased_at,
            provenance=_provenance(raw, source_system, source_id),
        )
    except ValidationError as exc:
        issues.add(IssueCode.INVALID_RESOURCE, f"Patient is inconsistent: {_short(exc)}; skipped")
        return None, issues.items
    return patient, issues.items


# ---------------------------------------------------------------------------------------------
# DocumentReference -> Notes
# ---------------------------------------------------------------------------------------------


def _parse_content_type(content_type: str) -> tuple[str, dict[str, str]]:
    """Split ``"text/plain; charset=utf-8"`` into ``("text/plain", {"charset": "utf-8"})``."""
    media_type, *parameters = content_type.split(";")
    params: dict[str, str] = {}
    for parameter in parameters:
        key, sep, value = parameter.partition("=")
        if sep:
            params[key.strip().lower()] = value.strip().strip('"')
    return media_type.strip().lower(), params


def _attachment_text(attachment: dict[str, Any], index: int, issues: _Issues) -> str | None:
    """Decode one attachment's inline text exactly, or explain why it can't be used."""
    where = f"content[{index}]"
    content_type = attachment.get("contentType")
    if not isinstance(content_type, str) or not content_type.strip():
        issues.add(IssueCode.UNSUPPORTED_CONTENT_TYPE, f"{where} has no contentType; not loaded")
        return None
    media_type, params = _parse_content_type(content_type)
    if media_type != "text/plain":
        issues.add(
            IssueCode.UNSUPPORTED_CONTENT_TYPE,
            f"{where} is {media_type!r}, not text/plain; not loaded",
        )
        return None

    data = attachment.get("data")
    if data is None:
        detail = "only a url, which is never fetched" if "url" in attachment else "no data"
        issues.add(IssueCode.NO_INLINE_TEXT, f"{where} has {detail}; not loaded")
        return None
    if not isinstance(data, str):
        issues.add(IssueCode.INVALID_BASE64, f"{where} data is not a string; not loaded")
        return None
    try:
        # Whitespace inside base64 is layout, not content: removing it can't change the text.
        payload = base64.b64decode(_BASE64_WHITESPACE.sub("", data), validate=True)
    except (binascii.Error, ValueError):
        issues.add(IssueCode.INVALID_BASE64, f"{where} data is not valid base64; not loaded")
        return None

    charset = params.get("charset", "utf-8")  # FHIR text is UTF-8 unless stated otherwise
    try:
        codecs.lookup(charset)
        text = payload.decode(charset)  # strict: invalid bytes are an error, never replaced
    except LookupError:
        issues.add(IssueCode.UNDECODABLE_TEXT, f"{where} has unknown charset {charset!r}")
        return None
    except UnicodeError:  # UnicodeDecodeError, or plain UnicodeError from codecs like punycode
        issues.add(IssueCode.UNDECODABLE_TEXT, f"{where} is not valid {charset}; not loaded")
        return None

    if text == "":
        issues.add(IssueCode.EMPTY_TEXT, f"{where} is empty; not loaded")
        return None
    return text


def _identifiers(value: object, issues: _Issues) -> tuple[SourceIdentifier, ...]:
    result: list[SourceIdentifier] = []
    for item in _list(value, "identifier", issues):
        if isinstance(item, dict) and isinstance(item.get("value"), str) and item["value"]:
            system = _optional_text(item.get("system"), "identifier.system", issues)
            result.append(SourceIdentifier(system=system, value=item["value"]))
        else:
            issues.add(IssueCode.INVALID_VALUE, "an identifier has no value; ignored")
    return tuple(result)


def _encounter_references(context: dict[str, Any], issues: _Issues) -> tuple[str, ...]:
    result: list[str] = []
    for item in _list(context.get("encounter"), "context.encounter", issues):
        reference = item.get("reference") if isinstance(item, dict) else None
        if isinstance(reference, str) and reference:
            result.append(reference)
        else:
            issues.add(IssueCode.INVALID_VALUE, "a context.encounter has no reference; ignored")
    return tuple(result)


def map_document_reference(
    raw: RawResource, *, source_system: str, resolve_subject: SubjectResolver
) -> tuple[list[Note], list[LoadIssue]]:
    """Map a FHIR DocumentReference to one Note per usable inline ``text/plain`` attachment."""
    issues = _Issues(raw)
    source_id = raw.resource_id
    if source_id is None:
        issues.add(IssueCode.MISSING_ID, "DocumentReference has no id; skipped")
        return [], issues.items
    resource = raw.resource

    status = resource.get("status")
    if status == "entered-in-error":
        issues.add(IssueCode.ENTERED_IN_ERROR, "status is entered-in-error; skipped")
        return [], issues.items
    if not (isinstance(status, str) and status in _NOTE_STATUSES):
        detail = "has no status" if status is None else "has an unknown status"
        issues.add(IssueCode.INVALID_VALUE, f"DocumentReference {detail}; status unknown")
        status = None

    subject = resource.get("subject")
    reference = subject.get("reference") if isinstance(subject, dict) else None
    if not isinstance(reference, str) or not reference:
        issues.add(IssueCode.UNRESOLVED_SUBJECT, "no subject reference; skipped")
        return [], issues.items
    source_patient_id = resolve_subject(reference, raw)
    if source_patient_id is None:
        issues.add(
            IssueCode.UNRESOLVED_SUBJECT,
            f"subject {reference!r} is not a loaded Patient (missing, invalid or conflicting); "
            "skipped, never guessed",
        )
        return [], issues.items

    content = resource.get("content")
    if not isinstance(content, list) or not content:
        issues.add(IssueCode.NO_INLINE_TEXT, "DocumentReference has no content; skipped")
        return [], issues.items

    # Fields shared by every attachment of this document, each read exactly once.
    context = resource.get("context")
    if context is not None and not isinstance(context, dict):
        issues.add(IssueCode.INVALID_VALUE, "context is not an object; ignored")
    context = context if isinstance(context, dict) else {}
    period = context.get("period")
    period = period if isinstance(period, dict) else {}
    note_type = resource.get("type")
    shared = {
        "note_datetime": _datetime(resource.get("date"), "date", issues),
        "period_start": _datetime(period.get("start"), "context.period.start", issues),
        "period_end": _datetime(period.get("end"), "context.period.end", issues),
        "encounter_references": _encounter_references(context, issues),
        "note_types": _codings([] if note_type is None else [note_type], "type", issues),
        "categories": _codings(
            _list(resource.get("category"), "category", issues), "category", issues
        ),
        "source_identifiers": _identifiers(resource.get("identifier"), issues),
    }

    notes: list[Note] = []
    for index, item in enumerate(content):
        attachment = item.get("attachment") if isinstance(item, dict) else None
        if not isinstance(attachment, dict):
            issues.add(IssueCode.NO_INLINE_TEXT, f"content[{index}] has no attachment; not loaded")
            continue
        text = _attachment_text(attachment, index, issues)
        if text is None:
            continue
        try:
            notes.append(
                Note(
                    note_id=make_note_id(source_system, source_id, index),
                    patient_id=make_patient_id(source_system, source_patient_id),
                    source_system=source_system,
                    source_note_id=source_id,
                    source_patient_id=source_patient_id,
                    attachment_index=index,
                    text=text,
                    text_sha256=text_sha256(text),
                    content_type=attachment["contentType"],
                    status=status,
                    provenance=_provenance(raw, source_system, source_id),
                    **shared,
                )
            )
        except ValidationError as exc:
            issues.add(
                IssueCode.INVALID_RESOURCE,
                f"content[{index}] gives an inconsistent note: {_short(exc)}; not loaded",
            )
    return notes, issues.items
