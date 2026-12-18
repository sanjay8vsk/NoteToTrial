"""Mapping single FHIR resources: exact note text, unknown stays unknown, no identifiers kept."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from conftest import FIXTURES_DIR
from fhir_builders import b64, fhir_note, fhir_patient
from notetotrial.ingestion.fhir_mapping import map_document_reference, map_patient
from notetotrial.ingestion.fhir_reader import RawResource, SourceFile

FILE_HASH = "a" * 64


def raw(resource: dict[str, Any], *, entry_index: int | None = 0) -> RawResource:
    full_url = f"urn:uuid:{resource['id']}" if isinstance(resource.get("id"), str) else None
    return RawResource(SourceFile("test.json", FILE_HASH), entry_index, full_url, resource)


def fixture_resource(file_name: str, resource_id: str) -> dict[str, Any]:
    bundle = json.loads((FIXTURES_DIR / file_name).read_text(encoding="utf-8"))
    return next(e["resource"] for e in bundle["entry"] if e["resource"]["id"] == resource_id)


def resolve_edge_patient(reference: str, _: RawResource) -> str | None:
    known = {"urn:uuid:edge-patient", "Patient/edge-patient"}
    return "edge-patient" if reference in known else None


def notes_from(resource: dict[str, Any]):
    return map_document_reference(
        raw(resource), source_system="synthea", resolve_subject=resolve_edge_patient
    )


def codes(issues) -> list[str]:
    return [issue.code.value for issue in issues]


# ---------------------------------------------------------------------------------------------
# Patient
# ---------------------------------------------------------------------------------------------


def test_fixture_patient_is_mapped() -> None:
    resource = fixture_resource("basic_bundle.json", "fixture-patient-a")
    patient, issues = map_patient(raw(resource), source_system="synthea")

    assert issues == []
    assert patient is not None
    assert patient.source_patient_id == "fixture-patient-a"
    assert (patient.birth_date, patient.gender, patient.birth_sex) == (
        date(1970, 1, 15),
        "female",
        "F",
    )
    assert (patient.deceased, patient.deceased_at) == (None, None)
    prov = patient.provenance
    assert (prov.source_file, prov.source_file_sha256, prov.entry_index, prov.full_url) == (
        "test.json",
        FILE_HASH,
        0,
        "urn:uuid:fixture-patient-a",
    )
    assert prov.loader == "notetotrial.ingestion"


def test_no_identifying_details_reach_the_patient() -> None:
    resource = fixture_resource("basic_bundle.json", "fixture-patient-a")
    patient, _ = map_patient(raw(resource), source_system="synthea")
    dumped = patient.model_dump_json()
    for secret in ("FAKE-", "000-00-0000", "00000", "hospital.smarthealthit.org"):
        assert secret not in dumped


@pytest.mark.parametrize(
    ("fields", "deceased", "deceased_at"),
    [
        ({}, None, None),  # silence is unknown, not alive
        ({"deceasedBoolean": False}, False, None),
        ({"deceasedBoolean": True}, True, None),
        (
            {"deceasedDateTime": "2019-06-30T14:00:00+00:00"},
            True,
            datetime(2019, 6, 30, 14, tzinfo=UTC),
        ),
        ({"deceasedDateTime": None}, None, None),  # JSON null is treated as absent
    ],
)
def test_death_is_only_what_the_source_states(
    fields: dict[str, Any], deceased: bool | None, deceased_at: datetime | None
) -> None:
    patient, issues = map_patient(raw(fhir_patient(**fields)), source_system="synthea")
    assert (patient.deceased, patient.deceased_at) == (deceased, deceased_at)
    assert issues == []


def test_death_time_keeps_its_offset() -> None:
    patient, _ = map_patient(
        raw(fhir_patient(deceasedDateTime="2019-06-30T14:00:00+02:00")), source_system="synthea"
    )
    assert patient.deceased_at.utcoffset() == timedelta(hours=2)
    assert patient.deceased_at == datetime(2019, 6, 30, 12, tzinfo=UTC)


def test_unreadable_death_time_still_records_death() -> None:
    patient, issues = map_patient(
        raw(fhir_patient(deceasedDateTime="2019")), source_system="synthea"
    )
    assert (patient.deceased, patient.deceased_at) == (True, None)
    assert codes(issues) == ["invalid_value"]


@pytest.mark.parametrize(
    "fields",
    [
        {"deceasedBoolean": False, "deceasedDateTime": "2019-06-30T14:00:00+00:00"},
        {"deceasedBoolean": "yes"},
    ],
)
def test_contradictory_or_invalid_death_is_unknown(fields: dict[str, Any]) -> None:
    patient, issues = map_patient(raw(fhir_patient(**fields)), source_system="synthea")
    assert (patient.deceased, patient.deceased_at) == (None, None)
    assert codes(issues) == ["invalid_value"]


@pytest.mark.parametrize("birth_date", ["1985", "1985-07", "1985-13-01", "1985-02-30", 19850101])
def test_partial_or_invalid_birth_date_is_unknown(birth_date: object) -> None:
    patient, issues = map_patient(raw(fhir_patient(birthDate=birth_date)), source_system="synthea")
    assert patient.birth_date is None
    assert codes(issues) == ["invalid_value"]


@pytest.mark.parametrize("gender", ["F", "Female", ["female"], {"code": "female"}, 1])
def test_invalid_gender_is_unknown_and_never_crashes(gender: object) -> None:
    patient, issues = map_patient(raw(fhir_patient(gender=gender)), source_system="synthea")
    assert patient.gender is None
    assert codes(issues) == ["invalid_value"]


def birth_sex_extension(code: object) -> dict[str, Any]:
    return {
        "url": "http://hl7.org/fhir/us/core/StructureDefinition/us-core-birthsex",
        "valueCode": code,
    }


@pytest.mark.parametrize(
    ("extensions", "expected", "issue_codes"),
    [
        ([birth_sex_extension("M")], "M", []),
        ([birth_sex_extension("UNK")], "UNK", []),
        ([birth_sex_extension("M"), birth_sex_extension("M")], "M", []),
        ([birth_sex_extension("M"), birth_sex_extension("F")], None, ["invalid_value"]),
        ([birth_sex_extension("male")], None, ["invalid_value"]),
        ([birth_sex_extension({"code": "M"})], None, ["invalid_value"]),
        ([{"url": "http://example.org/other", "valueCode": "M"}], None, []),
    ],
)
def test_birth_sex(extensions: list, expected: str | None, issue_codes: list[str]) -> None:
    patient, issues = map_patient(raw(fhir_patient(extension=extensions)), source_system="synthea")
    assert patient.birth_sex == expected
    assert codes(issues) == issue_codes


def test_patient_without_id_is_skipped() -> None:
    patient, issues = map_patient(raw({"resourceType": "Patient"}), source_system="synthea")
    assert patient is None
    assert codes(issues) == ["missing_id"]


def test_inconsistent_patient_is_skipped_with_an_error() -> None:
    resource = fhir_patient(birthDate="2000-01-01", deceasedDateTime="1990-01-01T00:00:00Z")
    patient, issues = map_patient(raw(resource), source_system="synthea")
    assert patient is None
    assert codes(issues) == ["invalid_resource"]
    assert issues[0].severity.value == "error"


def test_source_system_is_part_of_the_patient_id() -> None:
    a, _ = map_patient(raw(fhir_patient()), source_system="synthea")
    b, _ = map_patient(raw(fhir_patient()), source_system="other")
    assert a.patient_id != b.patient_id
    assert b.provenance.source_system == "other"


# ---------------------------------------------------------------------------------------------
# DocumentReference
# ---------------------------------------------------------------------------------------------


def test_fixture_note_is_mapped_completely() -> None:
    resource = fixture_resource("basic_bundle.json", "fixture-note-a1")
    notes, issues = map_document_reference(
        raw(resource, entry_index=3),
        source_system="synthea",
        resolve_subject=lambda ref, _: "fixture-patient-a" if ref.endswith("patient-a") else None,
    )

    assert issues == []
    (note,) = notes
    assert note.text == (
        "\nHistory and physical: fictional visit.   \nPatient reports a mild cough.\nNo fever.  \n"
    )
    assert note.source_patient_id == "fixture-patient-a"
    assert note.status == "superseded"
    assert note.content_type == "text/plain; charset=utf-8"
    assert note.note_datetime == datetime(2020, 3, 1, 9, 30, 0, 123000, tzinfo=UTC)
    assert (note.period_start, note.period_end) == (
        datetime(2020, 3, 1, 9, tzinfo=UTC),
        datetime(2020, 3, 1, 10, tzinfo=UTC),
    )
    assert note.encounter_references == ("urn:uuid:fixture-encounter-a1",)
    assert [(c.system, c.code, c.display) for c in note.note_types] == [
        ("http://loinc.org", "34117-2", "History and physical note"),
        ("http://loinc.org", "51847-2", "Evaluation + Plan note"),
    ]
    assert [c.code for c in note.categories] == ["clinical-note"]
    assert [(i.system, i.value) for i in note.source_identifiers] == [
        ("urn:ietf:rfc:3986", "urn:uuid:fixture-report-a1")
    ]
    assert (note.provenance.entry_index, note.provenance.resource_type) == (
        3,
        "DocumentReference",
    )


@pytest.mark.parametrize(
    "text",
    [
        "Follow-up at the café clinic.\r\nBP\t118/76\r\nPlan: rest.\r\n",
        "\n\n  leading and trailing whitespace  \n\n",
        "   ",
        "﻿byte-order mark kept",
        "emoji 😀 and µg",
        "no final newline",
    ],
)
def test_text_is_decoded_exactly(text: str) -> None:
    (note,), issues = notes_from(fhir_note(text=text))
    assert issues == []
    assert note.text == text


def test_base64_line_breaks_are_not_part_of_the_text() -> None:
    text = "A note long enough to wrap when base64 is split into lines.\n"
    data = b64(text)
    wrapped = "\n".join(data[i : i + 20] for i in range(0, len(data), 20))
    resource = fhir_note()
    resource["content"][0]["attachment"]["data"] = wrapped
    (note,), _ = notes_from(resource)
    assert note.text == text


@pytest.mark.parametrize(
    ("raw_bytes", "content_type", "expected"),
    [
        ("café".encode("latin-1"), "text/plain; charset=ISO-8859-1", "café"),
        ("café".encode(), "text/plain", "café"),  # FHIR text defaults to UTF-8
        ("café".encode(), 'text/plain;charset="UTF-8"', "café"),
        ("café".encode(), "TEXT/PLAIN; Charset=utf-8", "café"),
    ],
)
def test_charset_comes_from_the_content_type(
    raw_bytes: bytes, content_type: str, expected: str
) -> None:
    (note,), issues = notes_from(fhir_note(text=raw_bytes, content_type=content_type))
    assert issues == []
    assert note.text == expected
    assert note.content_type == content_type  # kept verbatim


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"content_type": None}, "unsupported_content_type"),
        ({"content_type": "application/pdf"}, "unsupported_content_type"),
        ({"content_type": "text/html"}, "unsupported_content_type"),
        ({"text": None}, "no_inline_text"),
        ({"text": ""}, "empty_text"),
        ({"text": b"caf\xe9"}, "undecodable_text"),  # Latin-1 bytes labelled as UTF-8
        ({"content_type": "text/plain; charset=no-such-charset"}, "undecodable_text"),
        ({"content_type": "text/plain; charset=base64"}, "undecodable_text"),  # not a text codec
        # Some codecs raise UnicodeError rather than UnicodeDecodeError; both must be reported.
        ({"text": b"abc-9", "content_type": "text/plain; charset=punycode"}, "undecodable_text"),
    ],
)
def test_unusable_attachments_are_reported(change: dict[str, Any], code: str) -> None:
    notes, issues = notes_from(fhir_note(**change))
    assert notes == []
    assert codes(issues) == [code]


@pytest.mark.parametrize("data", ["not base64!", "QUJD=", 12345])
def test_invalid_base64_is_an_error(data: object) -> None:
    resource = fhir_note()
    resource["content"][0]["attachment"]["data"] = data
    notes, issues = notes_from(resource)
    assert notes == []
    assert codes(issues) == ["invalid_base64"]
    assert issues[0].severity.value == "error"


def test_url_only_attachment_is_never_fetched() -> None:
    resource = fhir_note(text=None)
    resource["content"][0]["attachment"]["url"] = "http://example.invalid/note.txt"
    notes, issues = notes_from(resource)
    assert notes == []
    assert codes(issues) == ["no_inline_text"]
    assert "never fetched" in issues[0].message


@pytest.mark.parametrize("content", [None, [], "text", [{"format": {}}], ["x"]])
def test_missing_content_is_reported(content: object) -> None:
    resource = fhir_note()
    if content is None:
        del resource["content"]
    else:
        resource["content"] = content
    notes, issues = notes_from(resource)
    assert notes == []
    assert codes(issues) == ["no_inline_text"]


def test_each_text_attachment_is_its_own_note() -> None:
    resource = fhir_note()
    resource["content"] = [
        {"attachment": {"contentType": "text/plain", "data": b64("first\n")}},
        {"attachment": {"contentType": "application/pdf", "data": b64("%PDF")}},
        {"attachment": {"contentType": "text/plain", "data": b64("third\n")}},
    ]
    notes, issues = notes_from(resource)
    assert [(n.attachment_index, n.text) for n in notes] == [(0, "first\n"), (2, "third\n")]
    assert len({n.note_id for n in notes}) == 2
    assert codes(issues) == ["unsupported_content_type"]


def test_entered_in_error_is_skipped_as_info() -> None:
    notes, issues = notes_from(fhir_note(status="entered-in-error"))
    assert notes == []
    assert [(i.code.value, i.severity.value) for i in issues] == [("entered_in_error", "info")]


@pytest.mark.parametrize("status", [None, "preliminary", ["current"]])
def test_missing_or_unknown_status_is_unknown(status: object) -> None:
    resource = fhir_note(status=status)
    if status is None:
        del resource["status"]
    (note,), issues = notes_from(resource)
    assert note.status is None
    assert codes(issues) == ["invalid_value"]


@pytest.mark.parametrize("subject", [None, "urn:uuid:someone-else", "Patient/someone-else", ""])
def test_note_without_a_known_patient_is_skipped(subject: str | None) -> None:
    notes, issues = notes_from(fhir_note(subject=subject))
    assert notes == []
    assert codes(issues) == ["unresolved_subject"]
    assert issues[0].severity.value == "error"


def test_patient_reference_styles_both_resolve() -> None:
    for subject in ("urn:uuid:edge-patient", "Patient/edge-patient"):
        (note,), _ = notes_from(fhir_note(subject=subject))
        assert note.source_patient_id == "edge-patient"


@pytest.mark.parametrize(
    "value", ["2020-03-01", "2020-03", "2020-03-01T09:30:00", "2020-03-01T09:30Z", "yesterday"]
)
def test_note_time_without_full_time_and_zone_is_unknown(value: str) -> None:
    (note,), issues = notes_from(fhir_note(date=value))
    assert note.note_datetime is None
    assert codes(issues) == ["invalid_value"]


def test_note_time_is_never_taken_from_the_visit() -> None:
    resource = fhir_note(context={"period": {"start": "2020-03-01T09:00:00Z"}})
    del resource["date"]
    (note,), issues = notes_from(resource)
    assert note.note_datetime is None
    assert note.period_start == datetime(2020, 3, 1, 9, tzinfo=UTC)
    assert note.period_end is None
    assert issues == []


def test_backwards_visit_period_is_an_error() -> None:
    period = {"start": "2020-03-01T10:00:00Z", "end": "2020-03-01T09:00:00Z"}
    notes, issues = notes_from(fhir_note(context={"period": period}))
    assert notes == []
    assert codes(issues) == ["invalid_resource"]


def test_untidy_codings_and_references_are_reported_not_fatal() -> None:
    resource = fhir_note(
        type={"coding": [{"system": "http://loinc.org", "code": "34117-2"}, "junk", {}]},
        category="not-a-list",
        identifier=[{"system": "urn:x"}],
        context={"encounter": [{"display": "no reference"}, {"reference": "Encounter/e1"}]},
    )
    (note,), issues = notes_from(resource)
    assert [c.code for c in note.note_types] == ["34117-2"]
    assert note.categories == ()
    assert note.source_identifiers == ()
    assert note.encounter_references == ("Encounter/e1",)
    assert codes(issues) == ["invalid_value"] * 5


def test_note_without_id_is_skipped() -> None:
    resource = fhir_note()
    del resource["id"]
    notes, issues = notes_from(resource)
    assert notes == []
    assert codes(issues) == ["missing_id"]


def test_issue_messages_never_contain_note_text() -> None:
    secret = "FICTIONAL-SECRET-NOTE-TEXT"
    resources = [
        fhir_note(subject="urn:uuid:nobody", text=secret),
        fhir_note(text=secret, content_type="application/pdf"),
        fhir_note(text=secret.encode("utf-16"), content_type="text/plain; charset=ascii"),
    ]
    for resource in resources:
        _, issues = notes_from(resource)
        assert issues
        for issue in issues:
            assert secret not in issue.model_dump_json()
            assert b64(secret) not in issue.model_dump_json()
