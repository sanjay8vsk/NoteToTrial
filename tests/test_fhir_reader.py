"""Reading FHIR files: discovery order, Bundles, bare resources and broken files."""

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from fhir_builders import fhir_bundle, fhir_patient
from notetotrial.ingestion.fhir_reader import (
    discover_json_files,
    read_fhir_directory,
    read_fhir_file,
)

WriteJson = Callable[[str, Any], Path]


def codes(issues) -> list[str]:
    return [issue.code.value for issue in issues]


def test_discovers_only_json_files_directly_in_the_folder_in_name_order(tmp_path: Path) -> None:
    for name in ["b.json", "a.json", "C.json", "notes.txt", "data.JSON.bak"]:
        (tmp_path / name).write_text("{}")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "nested.json").write_text("{}")
    (tmp_path / "folder.json").mkdir()  # a folder named like a file is not a file

    assert [p.name for p in discover_json_files(tmp_path)] == ["C.json", "a.json", "b.json"]


def test_missing_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        discover_json_files(tmp_path / "missing")
    (tmp_path / "file.json").write_text("{}")
    with pytest.raises(NotADirectoryError):
        discover_json_files(tmp_path / "file.json")


def test_bundle_entries_become_resources_with_positions(write_json: WriteJson) -> None:
    path = write_json("bundle.json", fhir_bundle(fhir_patient("p1"), fhir_patient("p2")))
    resources, issues = read_fhir_file(path, path.parent)

    assert issues == []
    assert [(r.entry_index, r.full_url, r.resource_id) for r in resources] == [
        (0, "urn:uuid:p1", "p1"),
        (1, "urn:uuid:p2", "p2"),
    ]
    assert resources[0].source.relative_path == "bundle.json"
    assert resources[0].source.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_bare_resource_has_no_entry_index(write_json: WriteJson) -> None:
    path = write_json("patient.json", fhir_patient("p1"))
    resources, issues = read_fhir_file(path, path.parent)
    assert issues == []
    assert (resources[0].entry_index, resources[0].full_url) == (None, None)


def test_file_names_with_quotes_and_spaces_work(write_json: WriteJson) -> None:
    """Synthea file names contain patient names, and some names contain apostrophes."""
    path = write_json("O'Brien Test_1.json", fhir_patient("p1"))
    resources, _ = read_fhir_file(path, path.parent)
    assert resources[0].source.relative_path == "O'Brien Test_1.json"


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b'{"resourceType": "Patient", "id": ', "invalid_json"),
        (b"", "invalid_json"),
        (b'{"resourceType": "Patient", "id": "a", "id": "b"}', "invalid_json"),  # duplicate key
        (b'{"resourceType": "Observation", "valueQuantity": {"value": NaN}}', "invalid_json"),
        (b'{"resourceType": "Patient", "id": "caf\xe9"}', "invalid_json"),  # Latin-1, not UTF-8
        (b'[{"resourceType": "Patient"}]', "not_a_resource"),
        (b'{"id": "no-type"}', "not_a_resource"),
        (b'{"resourceType": ""}', "not_a_resource"),
        (b'{"resourceType": "Bundle", "entry": {}}', "malformed_bundle"),
    ],
)
def test_broken_files_are_reported_not_raised(tmp_path: Path, content: bytes, code: str) -> None:
    path = tmp_path / "broken.json"
    path.write_bytes(content)
    resources, issues = read_fhir_file(path, tmp_path)
    assert resources == []
    assert codes(issues) == [code]
    assert issues[0].source_file == "broken.json"


def test_deeply_nested_json_is_reported_not_raised(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text("[" * 100_000 + "]" * 100_000)
    _, issues = read_fhir_file(path, tmp_path)
    assert codes(issues) == ["invalid_json"]


def test_bad_entries_are_skipped_and_the_rest_kept(write_json: WriteJson) -> None:
    bundle = {
        "resourceType": "Bundle",
        "entry": [
            "not an object",
            {"fullUrl": "urn:uuid:x"},
            {"resource": {"id": "no-type"}},
            {"fullUrl": 42, "resource": fhir_patient("p1")},
        ],
    }
    path = write_json("bundle.json", bundle)
    resources, issues = read_fhir_file(path, path.parent)

    assert [r.resource_id for r in resources] == ["p1"]
    assert resources[0].full_url is None  # the invalid fullUrl is ignored, not kept
    assert [(i.code.value, i.entry_index) for i in issues] == [
        ("malformed_entry", 0),
        ("malformed_entry", 1),
        ("malformed_entry", 2),
        ("invalid_value", 3),
    ]


def test_empty_bundle_is_only_informational(write_json: WriteJson) -> None:
    path = write_json("empty.json", {"resourceType": "Bundle", "type": "batch"})
    resources, issues = read_fhir_file(path, path.parent)
    assert resources == []
    assert [(i.code.value, i.severity.value) for i in issues] == [("empty_bundle", "info")]


def test_one_broken_file_does_not_stop_the_others(fixture_copy: Callable[..., Path]) -> None:
    folder = fixture_copy("malformed.json", "standalone_patient.json")
    result = read_fhir_directory(folder)
    assert result.files_read == 2
    assert [r.resource_id for r in result.resources] == ["fixture-patient-c"]
    assert codes(result.issues) == ["invalid_json"]


def test_resource_id_must_be_a_non_empty_string(write_json: WriteJson) -> None:
    path = write_json(
        "b.json",
        {
            "resourceType": "Bundle",
            "entry": [
                {"resource": {"resourceType": "Patient", "id": ""}},
                {"resource": {"resourceType": "Patient", "id": 7}},
                {"resource": {"resourceType": "Patient"}},
            ],
        },
    )
    resources, _ = read_fhir_file(path, path.parent)
    assert [r.resource_id for r in resources] == [None, None, None]
