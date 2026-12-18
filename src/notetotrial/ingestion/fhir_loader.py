"""Load patients and notes from a folder of FHIR R4 JSON files (for example Synthea output).

The loader only reads. It never writes, modifies or moves source files, never fetches URLs and
does not depend on a database or web framework.

How a load works:

1. Read every ``*.json`` file directly in the folder, in name order (see ``fhir_reader``).
2. Find duplicates: the same Patient or DocumentReference ID appearing more than once. Identical
   copies are harmless; the first is kept. Copies that differ are all dropped and reported as
   errors, because choosing one would be a guess.
3. Pass 1: map every Patient.
4. Pass 2: map every DocumentReference, linking each to a patient from pass 1. A note whose
   patient can't be found exactly is reported and skipped, never attached to a guessed patient.

Problems never stop a load: every one is collected into ``LoadResult.issues`` so a single bad
file can't hide the rest. With ``strict=True`` the load still scans everything, then raises
``FhirLoadError`` if there were errors.

The result is deterministic: the same files always give equal results, in the same order, with
no timestamps and no absolute paths.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Final

from notetotrial.ingestion.fhir_mapping import map_document_reference, map_patient
from notetotrial.ingestion.fhir_reader import RawResource, read_fhir_directory
from notetotrial.ingestion.issues import IssueCode, LoadIssue, Severity, make_issue
from notetotrial.models import Note, Patient
from notetotrial.models.base import NonEmptyStr, NonNegativeInt, StrictModel

LOADED_RESOURCE_TYPES: Final = frozenset({"Patient", "DocumentReference"})
_PATIENT_REFERENCE_PREFIX: Final = "Patient/"


class LoadResult(StrictModel):
    """Everything one load produced, in a stable order."""

    source_system: NonEmptyStr
    files_read: NonNegativeInt
    resources_seen: dict[str, NonNegativeInt]  # resourceType -> count, all files, before dedup
    patients: tuple[Patient, ...]  # sorted by patient_id
    notes: tuple[Note, ...]  # sorted by patient, then note time (unknown last), then note_id
    issues: tuple[LoadIssue, ...]  # sorted by file, then position

    @property
    def has_errors(self) -> bool:
        return any(issue.severity is Severity.ERROR for issue in self.issues)

    def notes_for(self, patient_id: str) -> tuple[Note, ...]:
        """All notes of one patient, in the same order as ``notes``."""
        return tuple(note for note in self.notes if note.patient_id == patient_id)

    def issue_counts(self) -> dict[IssueCode, int]:
        """Issue code -> count, sorted by code."""
        return dict(sorted(Counter(issue.code for issue in self.issues).items()))


class FhirLoadError(Exception):
    """Raised by a strict load that found errors. The full result is in ``result``."""

    def __init__(self, result: LoadResult) -> None:
        errors = Counter(i.code.value for i in result.issues if i.severity is Severity.ERROR)
        summary = ", ".join(f"{code} x{count}" for code, count in sorted(errors.items()))
        super().__init__(f"FHIR load found {sum(errors.values())} error(s): {summary}")
        self.result = result


def _canonical(resource: dict) -> str:
    """One string per distinct JSON value, regardless of key order (and true != 1)."""
    return json.dumps(resource, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _issue_for(raw: RawResource, code: IssueCode, message: str) -> LoadIssue:
    return make_issue(
        code,
        message,
        source_file=raw.source.relative_path,
        entry_index=raw.entry_index,
        resource_type=raw.resource_type,
        resource_id=raw.resource_id,
    )


def _deduplicate(
    resources: Iterable[RawResource],
) -> tuple[list[RawResource], list[LoadIssue]]:
    """Keep one copy of identical duplicates; drop every copy of conflicting ones."""
    groups: dict[tuple[str, str], list[RawResource]] = defaultdict(list)
    kept: list[RawResource] = []
    for raw in resources:
        if raw.resource_type not in LOADED_RESOURCE_TYPES:
            continue
        if raw.resource_id is None:
            kept.append(raw)  # mapping reports the missing id
            continue
        group = groups[(raw.resource_type, raw.resource_id)]
        if not group:
            kept.append(raw)  # placeholder position; removed below if the group conflicts
        group.append(raw)

    issues: list[LoadIssue] = []
    conflicting: set[tuple[str, str]] = set()
    for key, group in groups.items():
        if len(group) == 1:
            continue
        first, *others = group
        if all(_canonical(raw.resource) == _canonical(first.resource) for raw in others):
            for raw in others:
                issues.append(
                    _issue_for(
                        raw,
                        IssueCode.DUPLICATE_IDENTICAL,
                        f"identical copy of an earlier {key[0]} (first in "
                        f"{first.source.relative_path}); this copy ignored",
                    )
                )
        else:
            conflicting.add(key)
            for raw in group:
                issues.append(
                    _issue_for(
                        raw,
                        IssueCode.DUPLICATE_CONFLICT,
                        f"{len(group)} different versions of this {key[0]} id exist; "
                        "all versions dropped, none chosen",
                    )
                )
    kept = [
        raw
        for raw in kept
        if raw.resource_id is None or (raw.resource_type, raw.resource_id) not in conflicting
    ]
    return kept, issues


def _patient_full_urls(resources: Iterable[RawResource]) -> dict[tuple[str, str], str | None]:
    """Map (file, fullUrl) of every Patient entry to its id; None when a fullUrl is ambiguous.

    Built from all copies, including identical duplicates, so each file's own references work.
    """
    index: dict[tuple[str, str], str | None] = {}
    for raw in resources:
        if raw.resource_type != "Patient" or raw.full_url is None or raw.resource_id is None:
            continue
        key = (raw.source.relative_path, raw.full_url)
        if key in index and index[key] != raw.resource_id:
            index[key] = None
        else:
            index.setdefault(key, raw.resource_id)
    return index


def _note_sort_key(note: Note) -> tuple[str, bool, datetime | None, str]:
    # The tuple compares "is the time unknown?" before the time, so unknown times sort last
    # and None is never compared with a datetime.
    return (note.patient_id, note.note_datetime is None, note.note_datetime, note.note_id)


def _issue_sort_key(issue: LoadIssue) -> tuple[str, int, str, str, str, str]:
    return (
        issue.source_file,
        -1 if issue.entry_index is None else issue.entry_index,
        issue.code.value,
        issue.resource_type or "",
        issue.resource_id or "",
        issue.message,
    )


def load_fhir_directory(
    directory: str | Path, *, source_system: str = "synthea", strict: bool = False
) -> LoadResult:
    """Load all patients and notes from the ``*.json`` files directly inside ``directory``.

    Raises ``NotADirectoryError`` if ``directory`` isn't a folder, and, when ``strict`` is true,
    ``FhirLoadError`` after the whole folder was scanned if any error was found.
    """
    if not isinstance(source_system, str) or not source_system:
        raise ValueError("source_system must be a non-empty string")
    folder = Path(directory)
    read = read_fhir_directory(folder)
    issues: list[LoadIssue] = list(read.issues)

    unique, duplicate_issues = _deduplicate(read.resources)
    issues.extend(duplicate_issues)

    # Pass 1: patients.
    patients: dict[str, Patient] = {}  # source patient id -> Patient
    for raw in unique:
        if raw.resource_type == "Patient":
            patient, found = map_patient(raw, source_system=source_system)
            issues.extend(found)
            if patient is not None:
                patients[patient.source_patient_id] = patient

    # Pass 2: notes, linked only to patients that loaded.
    full_urls = _patient_full_urls(read.resources)

    def resolve_subject(reference: str, note: RawResource) -> str | None:
        if reference.startswith(_PATIENT_REFERENCE_PREFIX):
            source_id: str | None = reference.removeprefix(_PATIENT_REFERENCE_PREFIX)
        else:
            source_id = full_urls.get((note.source.relative_path, reference))
        return source_id if source_id in patients else None

    notes: list[Note] = []
    for raw in unique:
        if raw.resource_type == "DocumentReference":
            found_notes, found = map_document_reference(
                raw, source_system=source_system, resolve_subject=resolve_subject
            )
            notes.extend(found_notes)
            issues.extend(found)

    result = LoadResult(
        source_system=source_system,
        files_read=read.files_read,
        resources_seen=dict(sorted(Counter(r.resource_type for r in read.resources).items())),
        patients=tuple(sorted(patients.values(), key=lambda p: p.patient_id)),
        notes=tuple(sorted(notes, key=_note_sort_key)),
        issues=tuple(sorted(issues, key=_issue_sort_key)),
    )
    if strict and result.has_errors:
        raise FhirLoadError(result)
    return result
