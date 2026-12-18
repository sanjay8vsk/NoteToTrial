"""Read FHIR R4 JSON files and list the resources inside them, without interpreting them.

Files are only ever read: each one is opened once, read-only, as bytes. Nothing is written, and
no URL is ever fetched.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

from notetotrial.ingestion.issues import IssueCode, LoadIssue, make_issue
from notetotrial.models.ids import sha256_hex


@dataclass(frozen=True, slots=True)
class SourceFile:
    """A file that was read: its path relative to the loaded folder, and its SHA-256."""

    relative_path: str
    sha256: str


@dataclass(frozen=True, slots=True)
class RawResource:
    """One FHIR resource as found in a file, with its position. ``resource`` is the parsed JSON."""

    source: SourceFile
    entry_index: int | None  # position in Bundle.entry; None when the file is a bare resource
    full_url: str | None  # Bundle.entry.fullUrl, if any
    resource: dict[str, Any]

    @property
    def resource_type(self) -> str:
        return self.resource["resourceType"]

    @property
    def resource_id(self) -> str | None:
        """The resource's ``id`` when it is a non-empty string; otherwise None."""
        value = self.resource.get("id")
        return value if isinstance(value, str) and value else None


@dataclass(frozen=True, slots=True)
class ReadResult:
    resources: tuple[RawResource, ...]
    issues: tuple[LoadIssue, ...]
    files_read: int


def discover_json_files(directory: Path) -> list[Path]:
    """Return the ``*.json`` files directly inside ``directory``, sorted by name.

    Sorting by name (not by the order the operating system lists files in) makes every load
    process files in the same order on every machine.
    """
    if not directory.is_dir():
        raise NotADirectoryError(f"not a directory: {directory}")
    return sorted(
        (path for path in directory.iterdir() if path.suffix == ".json" and path.is_file()),
        key=lambda path: path.name,
    )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r} in a JSON object")
        result[key] = value
    return result


def _reject_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not valid JSON")


def _parse_json(data: bytes) -> Any:
    # Python's json module silently keeps the last of duplicate keys and accepts NaN/Infinity.
    # Both are invalid FHIR JSON and could hide data problems, so they are rejected.
    return json.loads(
        data, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
    )


def _is_resource(value: object) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("resourceType"), str)
        and bool(value["resourceType"])
    )


def read_fhir_file(path: Path, directory: Path) -> tuple[list[RawResource], list[LoadIssue]]:
    """Read one file. A Bundle yields one RawResource per entry; anything else yields itself."""
    relative = path.relative_to(directory).as_posix()
    resources: list[RawResource] = []
    issues: list[LoadIssue] = []

    def issue(code: IssueCode, message: str, entry_index: int | None = None) -> None:
        issues.append(make_issue(code, message, source_file=relative, entry_index=entry_index))

    try:
        data = path.read_bytes()
    except OSError as exc:
        issue(IssueCode.UNREADABLE_FILE, f"could not read file: {exc.strerror or exc}")
        return resources, issues
    source = SourceFile(relative_path=relative, sha256=sha256_hex(data))

    try:
        document = _parse_json(data)
    except ValueError as exc:  # includes JSONDecodeError and UnicodeDecodeError
        issue(IssueCode.INVALID_JSON, f"not valid JSON: {exc}")
        return resources, issues
    except RecursionError:
        issue(IssueCode.INVALID_JSON, "JSON is nested too deeply to read")
        return resources, issues

    if not _is_resource(document):
        issue(IssueCode.NOT_A_RESOURCE, "top level is not a FHIR resource (no resourceType)")
        return resources, issues

    if document["resourceType"] != "Bundle":
        resources.append(RawResource(source, None, None, document))
        return resources, issues

    entries = document.get("entry", [])
    if not isinstance(entries, list):
        issue(IssueCode.MALFORMED_BUNDLE, "Bundle.entry is not a list")
        return resources, issues
    if not entries:
        issue(IssueCode.EMPTY_BUNDLE, "Bundle has no entries")

    for index, entry in enumerate(entries):
        resource = entry.get("resource") if isinstance(entry, dict) else None
        if not _is_resource(resource):
            issue(IssueCode.MALFORMED_ENTRY, "entry has no resource with a resourceType", index)
            continue
        full_url = entry.get("fullUrl")
        if full_url is not None and not (isinstance(full_url, str) and full_url):
            issue(
                IssueCode.INVALID_VALUE, "entry.fullUrl is not a non-empty string; ignored", index
            )
            full_url = None
        resources.append(RawResource(source, index, full_url, resource))
    return resources, issues


def read_fhir_directory(directory: Path) -> ReadResult:
    """Read every ``*.json`` file directly inside ``directory``, in name order."""
    resources: list[RawResource] = []
    issues: list[LoadIssue] = []
    files = discover_json_files(directory)
    for path in files:
        file_resources, file_issues = read_fhir_file(path, directory)
        resources.extend(file_resources)
        issues.extend(file_issues)
    return ReadResult(tuple(resources), tuple(issues), files_read=len(files))
