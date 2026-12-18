"""The Patient model: strict, immutable, consistent, and free of identifying fields."""

from datetime import UTC, date, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from notetotrial.models import CodedConcept, Patient, SourceProvenance, make_patient_id

ALLOWED_FIELDS = {
    "patient_id",
    "source_system",
    "source_patient_id",
    "birth_date",
    "gender",
    "birth_sex",
    "deceased",
    "deceased_at",
    "provenance",
}


def test_valid_patient(patient_fields: dict[str, Any]) -> None:
    patient = Patient(**patient_fields)
    assert patient.patient_id == make_patient_id("synthea", "fixture-patient-a")
    assert patient.birth_date == date(1970, 1, 15)


def test_model_has_no_identifying_fields() -> None:
    """Adding a field (a name, an address...) must be a deliberate change to this test."""
    assert set(Patient.model_fields) == ALLOWED_FIELDS


@pytest.mark.parametrize("field", ["name", "ssn", "address", "telecom", "mrn", "race"])
def test_identifying_fields_are_rejected(patient_fields: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError, match="extra"):
        Patient(**patient_fields, **{field: "x"})


def test_patient_is_immutable(patient_fields: dict[str, Any]) -> None:
    patient = Patient(**patient_fields)
    with pytest.raises(ValidationError):
        patient.gender = "male"  # type: ignore[misc]


def test_unknown_values_are_none(patient_fields: dict[str, Any]) -> None:
    fields = {**patient_fields, "birth_date": None, "gender": None, "birth_sex": None}
    patient = Patient(**fields)
    assert (patient.birth_date, patient.gender, patient.birth_sex, patient.deceased) == (
        None,
        None,
        None,
        None,
    )


@pytest.mark.parametrize(
    ("deceased", "deceased_at"),
    [
        (True, datetime(2010, 5, 1, 12, 0, tzinfo=UTC)),
        (True, None),  # death stated, time unknown
        (False, None),  # explicitly alive
        (None, None),  # not stated: unknown
    ],
)
def test_valid_death_combinations(
    patient_fields: dict[str, Any], deceased: bool | None, deceased_at: datetime | None
) -> None:
    patient = Patient(**{**patient_fields, "deceased": deceased, "deceased_at": deceased_at})
    assert patient.deceased is deceased


@pytest.mark.parametrize("deceased", [None, False])
def test_death_time_requires_deceased_true(
    patient_fields: dict[str, Any], deceased: bool | None
) -> None:
    fields = {
        **patient_fields,
        "deceased": deceased,
        "deceased_at": datetime(2010, 5, 1, tzinfo=UTC),
    }
    with pytest.raises(ValidationError, match="deceased must be True"):
        Patient(**fields)


def test_death_before_birth_is_rejected(patient_fields: dict[str, Any]) -> None:
    fields = {
        **patient_fields,
        "deceased": True,
        "deceased_at": datetime(1960, 1, 1, tzinfo=UTC),
    }
    with pytest.raises(ValidationError, match="before birth_date"):
        Patient(**fields)


def test_death_one_utc_day_before_birth_date_is_tolerated(patient_fields: dict[str, Any]) -> None:
    """Born 00:30 on 15 Jan in UTC+02:00 is 22:30 on 14 Jan in UTC."""
    fields = {
        **patient_fields,
        "deceased": True,
        "deceased_at": datetime(1970, 1, 14, 23, 0, tzinfo=UTC),
    }
    assert Patient(**fields).deceased is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("birth_date", "1970-01-15"),  # strings are not silently converted to dates
        ("birth_date", datetime(1970, 1, 15, tzinfo=UTC)),
        ("deceased_at", datetime(2010, 5, 1)),  # no timezone
        ("gender", "Female"),
        ("gender", "f"),
        ("birth_sex", "female"),
        ("deceased", "true"),
        ("deceased", 1),
    ],
)
def test_wrong_types_and_values_are_rejected(
    patient_fields: dict[str, Any], field: str, value: object
) -> None:
    fields = {**patient_fields, field: value}
    if field == "deceased_at":
        fields["deceased"] = True
    with pytest.raises(ValidationError):
        Patient(**fields)


def test_patient_id_must_match_its_source(patient_fields: dict[str, Any]) -> None:
    fields = {**patient_fields, "patient_id": make_patient_id("synthea", "someone-else")}
    with pytest.raises(ValidationError, match="patient_id does not match"):
        Patient(**fields)


@pytest.mark.parametrize(
    "change",
    [{"resource_type": "Observation"}, {"resource_id": "other"}, {"source_system": "other"}],
)
def test_provenance_must_describe_this_patient(
    patient_fields: dict[str, Any], change: dict[str, str]
) -> None:
    provenance = patient_fields["provenance"].model_copy(update=change)
    with pytest.raises(ValidationError, match="provenance"):
        Patient(**{**patient_fields, "provenance": provenance})


def test_json_round_trip_is_exact(patient_fields: dict[str, Any]) -> None:
    patient = Patient(
        **{**patient_fields, "deceased": True, "deceased_at": datetime(2010, 5, 1, tzinfo=UTC)}
    )
    assert Patient.model_validate_json(patient.model_dump_json()) == patient


# ---------------------------------------------------------------------------------------------
# Provenance and codings
# ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["/abs/file.json", "../file.json", "a/../b.json", "./file.json", "a//b.json", "a\\b.json",
     "C:/file.json", "folder/"],
)  # fmt: skip
def test_provenance_rejects_paths_outside_the_loaded_folder(
    patient_fields: dict[str, Any], path: str
) -> None:
    data = {**patient_fields["provenance"].model_dump(), "source_file": path}
    with pytest.raises(ValidationError, match="relative"):
        SourceProvenance.model_validate(data)


@pytest.mark.parametrize("path", ["file.json", "sub/file.json", "O'Brien_file.json"])
def test_provenance_accepts_relative_paths(patient_fields: dict[str, Any], path: str) -> None:
    data = {**patient_fields["provenance"].model_dump(), "source_file": path}
    assert SourceProvenance.model_validate(data).source_file == path


def test_provenance_rejects_malformed_hash(patient_fields: dict[str, Any]) -> None:
    data = {**patient_fields["provenance"].model_dump(), "source_file_sha256": "ABC"}
    with pytest.raises(ValidationError):
        SourceProvenance.model_validate(data)


def test_coding_needs_a_code_or_display() -> None:
    assert CodedConcept(system="http://loinc.org", code="34117-2").code == "34117-2"
    assert CodedConcept(display="Clinical Note").display == "Clinical Note"
    with pytest.raises(ValidationError, match="code or a display"):
        CodedConcept(system="http://loinc.org")
