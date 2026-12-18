"""Loading whole folders: linking, duplicates, strictness, determinism and read-only access."""

import hashlib
import stat
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from fhir_builders import fhir_bundle, fhir_note, fhir_patient
from notetotrial.ingestion import FhirLoadError, LoadResult, load_fhir_directory
from notetotrial.models import make_patient_id

ALL_VALID_FIXTURES = (
    "basic_bundle.json",
    "second_patient_bundle.json",
    "standalone_patient.json",
    "directory_batch.json",
)
WriteJson = Callable[[str, Any], Path]


def codes(result: LoadResult) -> list[str]:
    return [issue.code.value for issue in result.issues]


@pytest.fixture
def fixtures_folder(fixture_copy: Callable[..., Path]) -> Path:
    return fixture_copy(*ALL_VALID_FIXTURES)


# ---------------------------------------------------------------------------------------------
# The fixture folder end to end
# ---------------------------------------------------------------------------------------------


def test_fixture_folder_loads(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)

    assert result.files_read == 4
    assert result.resources_seen == {
        "DiagnosticReport": 1,
        "DocumentReference": 4,
        "Encounter": 1,
        "Observation": 1,
        "Organization": 1,
        "Patient": 3,
        "Practitioner": 1,
    }
    assert sorted(p.source_patient_id for p in result.patients) == [
        "fixture-patient-a",
        "fixture-patient-b",
        "fixture-patient-c",
    ]
    assert sorted(n.source_note_id for n in result.notes) == [
        "fixture-note-a1",
        "fixture-note-a2",
        "fixture-note-b1",
    ]
    assert not result.has_errors
    (issue,) = result.issues
    assert (issue.code.value, issue.severity.value, issue.resource_id) == (
        "entered_in_error",
        "info",
        "fixture-note-b2",
    )
    assert (issue.source_file, issue.entry_index) == ("second_patient_bundle.json", 2)


def test_diagnostic_report_text_is_not_a_second_note(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    a1 = next(n for n in result.notes if n.source_note_id == "fixture-note-a1")
    assert [n.text for n in result.notes].count(a1.text) == 1
    assert all(n.provenance.resource_type == "DocumentReference" for n in result.notes)


def test_notes_are_linked_to_their_patients(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    patient_a = make_patient_id("synthea", "fixture-patient-a")
    patient_b = make_patient_id("synthea", "fixture-patient-b")
    patient_c = make_patient_id("synthea", "fixture-patient-c")

    assert [n.source_note_id for n in result.notes_for(patient_a)] == [
        "fixture-note-a1",  # 2020, before
        "fixture-note-a2",  # 2021
    ]
    (b1,) = result.notes_for(patient_b)  # linked through a "Patient/<id>" reference
    assert b1.note_datetime.utcoffset() == timedelta(hours=-5)
    assert result.notes_for(patient_c) == ()


def test_death_states_across_the_fixtures(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    deceased = {p.source_patient_id: p.deceased for p in result.patients}
    assert deceased == {
        "fixture-patient-a": None,  # not stated: unknown, not alive
        "fixture-patient-b": True,
        "fixture-patient-c": False,
    }


def test_output_is_sorted(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    ids = [p.patient_id for p in result.patients]
    assert ids == sorted(ids)
    assert [n.patient_id for n in result.notes] == sorted(n.patient_id for n in result.notes)


def test_provenance_is_relative_and_matches_the_file(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    file_hash = hashlib.sha256((fixtures_folder / "basic_bundle.json").read_bytes()).hexdigest()
    a1 = next(n for n in result.notes if n.source_note_id == "fixture-note-a1")
    assert a1.provenance.source_file == "basic_bundle.json"
    assert a1.provenance.source_file_sha256 == file_hash
    assert a1.provenance.entry_index == 3
    assert str(fixtures_folder.parent) not in result.model_dump_json()


# ---------------------------------------------------------------------------------------------
# Determinism and read-only access
# ---------------------------------------------------------------------------------------------


def test_same_files_give_equal_results_in_any_location(fixture_copy: Callable[..., Path]) -> None:
    first = load_fhir_directory(fixture_copy(*ALL_VALID_FIXTURES, folder_name="one"))
    second = load_fhir_directory(fixture_copy(*ALL_VALID_FIXTURES, folder_name="two"))
    assert first == second
    assert first.model_dump_json() == second.model_dump_json()


def test_result_survives_a_json_round_trip(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder)
    assert LoadResult.model_validate_json(result.model_dump_json()) == result


def _snapshot(folder: Path) -> dict[str, tuple[str, int, int]]:
    return {
        path.name: (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_mtime_ns,
            stat.S_IMODE(path.stat().st_mode),
        )
        for path in sorted(folder.iterdir())
    }


def test_source_files_are_never_modified(fixtures_folder: Path) -> None:
    for path in fixtures_folder.iterdir():
        path.chmod(0o444)  # read-only: any attempt to write would fail loudly
    before = _snapshot(fixtures_folder)

    load_fhir_directory(fixtures_folder)

    assert _snapshot(fixtures_folder) == before  # same names, bytes, mtimes and permissions


# ---------------------------------------------------------------------------------------------
# Duplicates
# ---------------------------------------------------------------------------------------------


def test_identical_duplicate_patient_is_kept_once(write_json: WriteJson) -> None:
    patient = fhir_patient("p1", gender="female")
    folder = write_json(
        "a.json", fhir_bundle(patient, fhir_note("n1", subject="urn:uuid:p1"))
    ).parent
    write_json("b.json", fhir_bundle(patient, fhir_note("n2", subject="urn:uuid:p1")))

    result = load_fhir_directory(folder)
    assert [p.source_patient_id for p in result.patients] == ["p1"]
    assert result.patients[0].provenance.source_file == "a.json"  # first copy kept
    assert sorted(n.source_note_id for n in result.notes) == ["n1", "n2"]  # both link
    assert "duplicate_identical" in codes(result)
    assert not result.has_errors


def test_key_order_does_not_make_a_conflict(write_json: WriteJson) -> None:
    folder = write_json("a.json", {"resourceType": "Patient", "id": "p1", "gender": "male"}).parent
    write_json("b.json", {"gender": "male", "id": "p1", "resourceType": "Patient"})
    result = load_fhir_directory(folder)
    assert len(result.patients) == 1
    assert codes(result) == ["duplicate_identical"]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ({"gender": "male"}, {"gender": "female"}),
        ({"deceasedBoolean": True}, {"deceasedBoolean": 1}),  # true and 1 are different JSON
        ({}, {"birthDate": "1970-01-01"}),
    ],
)
def test_conflicting_duplicates_are_all_dropped(
    write_json: WriteJson, first: dict[str, Any], second: dict[str, Any]
) -> None:
    folder = write_json("a.json", fhir_bundle(fhir_patient("p1", **first))).parent
    write_json(
        "b.json",
        fhir_bundle(fhir_patient("p1", **second), fhir_note("n1", subject="urn:uuid:p1")),
    )
    write_json("c.json", fhir_patient("p2"))
    result = load_fhir_directory(folder)

    assert [p.source_patient_id for p in result.patients] == ["p2"]  # neither p1 chosen
    assert codes(result).count("duplicate_conflict") == 2  # one per copy, each located
    assert result.notes == ()
    assert "unresolved_subject" in codes(result)
    assert result.has_errors


def test_conflicting_duplicate_notes_are_all_dropped(write_json: WriteJson) -> None:
    folder = write_json(
        "a.json", fhir_bundle(fhir_patient("p1"), fhir_note("n1", subject="urn:uuid:p1"))
    ).parent
    write_json(
        "b.json",
        fhir_bundle(fhir_note("n1", subject="Patient/p1", text="A different text.\n")),
    )
    result = load_fhir_directory(folder)
    assert result.notes == ()
    assert codes(result).count("duplicate_conflict") == 2


def test_duplicates_of_types_not_loaded_are_ignored(write_json: WriteJson) -> None:
    observation = {"resourceType": "Observation", "id": "o1", "status": "final"}
    folder = write_json("a.json", fhir_bundle(observation)).parent
    write_json("b.json", fhir_bundle({**observation, "status": "amended"}))
    result = load_fhir_directory(folder)
    assert result.issues == ()
    assert result.resources_seen == {"Observation": 2}


# ---------------------------------------------------------------------------------------------
# Linking notes to patients
# ---------------------------------------------------------------------------------------------


def test_urn_references_only_resolve_inside_their_own_bundle(write_json: WriteJson) -> None:
    folder = write_json("a.json", fhir_bundle(fhir_patient("p1"))).parent
    write_json("b.json", fhir_bundle(fhir_note("n1", subject="urn:uuid:p1")))
    result = load_fhir_directory(folder)
    assert result.notes == ()
    assert codes(result) == ["unresolved_subject"]


def test_patient_references_resolve_across_files(write_json: WriteJson) -> None:
    folder = write_json("a.json", fhir_bundle(fhir_patient("p1"))).parent
    write_json("b.json", fhir_bundle(fhir_note("n1", subject="Patient/p1")))
    result = load_fhir_directory(folder)
    assert [n.source_patient_id for n in result.notes] == ["p1"]
    assert result.issues == ()


def test_ambiguous_full_url_is_never_guessed(write_json: WriteJson) -> None:
    bundle = {
        "resourceType": "Bundle",
        "entry": [
            {"fullUrl": "urn:uuid:shared", "resource": fhir_patient("p1")},
            {"fullUrl": "urn:uuid:shared", "resource": fhir_patient("p2")},
            {"fullUrl": "urn:uuid:n1", "resource": fhir_note("n1", subject="urn:uuid:shared")},
        ],
    }
    result = load_fhir_directory(write_json("a.json", bundle).parent)
    assert len(result.patients) == 2
    assert result.notes == ()
    assert codes(result) == ["unresolved_subject"]


@pytest.mark.parametrize(
    "subject",
    ["Patient/p1/_history/1", "http://example.org/fhir/Patient/p1", "patient/p1", "p1"],
)
def test_unsupported_reference_forms_are_not_guessed(write_json: WriteJson, subject: str) -> None:
    result = load_fhir_directory(
        write_json(
            "a.json", fhir_bundle(fhir_patient("p1"), fhir_note("n1", subject=subject))
        ).parent
    )
    assert result.notes == ()
    assert codes(result) == ["unresolved_subject"]


def test_note_of_a_patient_that_failed_to_load_is_skipped(write_json: WriteJson) -> None:
    patient = fhir_patient("p1", birthDate="2000-01-01", deceasedDateTime="1990-01-01T00:00:00Z")
    result = load_fhir_directory(
        write_json("a.json", fhir_bundle(patient, fhir_note("n1", subject="urn:uuid:p1"))).parent
    )
    assert (result.patients, result.notes) == ((), ())
    assert codes(result) == ["invalid_resource", "unresolved_subject"]


def test_note_times_unknown_sort_last(write_json: WriteJson) -> None:
    undated = fhir_note("n-undated", subject="urn:uuid:p1")
    del undated["date"]
    early = fhir_note("n-early", subject="urn:uuid:p1", date="2001-01-01T00:00:00Z")
    late = fhir_note("n-late", subject="urn:uuid:p1", date="2002-01-01T00:00:00Z")
    result = load_fhir_directory(
        write_json("a.json", fhir_bundle(undated, late, fhir_patient("p1"), early)).parent
    )
    assert [n.source_note_id for n in result.notes] == ["n-early", "n-late", "n-undated"]


# ---------------------------------------------------------------------------------------------
# Errors and strict mode
# ---------------------------------------------------------------------------------------------


def test_bad_file_is_reported_and_the_rest_still_load(fixture_copy: Callable[..., Path]) -> None:
    result = load_fhir_directory(fixture_copy("malformed.json", "basic_bundle.json"))
    assert len(result.notes) == 2
    assert "invalid_json" in codes(result)
    assert result.has_errors


def test_strict_load_raises_after_scanning_everything(fixture_copy: Callable[..., Path]) -> None:
    folder = fixture_copy("malformed.json", *ALL_VALID_FIXTURES)
    with pytest.raises(FhirLoadError, match="invalid_json x1") as caught:
        load_fhir_directory(folder, strict=True)
    assert len(caught.value.result.notes) == 3  # the full scan still happened


def test_strict_load_accepts_info_and_warnings(fixtures_folder: Path) -> None:
    result = load_fhir_directory(fixtures_folder, strict=True)
    assert codes(result) == ["entered_in_error"]


def test_empty_folder_loads_nothing(tmp_path: Path) -> None:
    result = load_fhir_directory(tmp_path)
    assert (result.files_read, result.patients, result.notes, result.issues) == (0, (), (), ())


def test_missing_folder_raises(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        load_fhir_directory(tmp_path / "missing")


@pytest.mark.parametrize("source_system", ["", None])
def test_source_system_must_be_given(tmp_path: Path, source_system: object) -> None:
    with pytest.raises(ValueError, match="source_system"):
        load_fhir_directory(tmp_path, source_system=source_system)  # type: ignore[arg-type]
