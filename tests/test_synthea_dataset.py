"""Checks against the locally generated Synthea dataset (data/raw/synthea/fhir).

The dataset is never committed, so these tests are skipped when it is absent. Generate it with
``scripts/generate_synthea.sh``; the fixed seeds, dates and UTC timezone make it identical on
every machine, which is why exact counts can be checked here. See data/README.md.

Run only these tests with ``pytest -m local_data``.
"""

import base64
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from notetotrial.ingestion import LoadResult, load_fhir_directory

FHIR_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "synthea" / "fhir"

pytestmark = [
    pytest.mark.local_data,
    pytest.mark.skipif(
        not FHIR_DIR.is_dir(), reason="local Synthea dataset not generated (data/raw/synthea/fhir)"
    ),
]


def _file_hashes() -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(FHIR_DIR.glob("*.json"))
    }


@pytest.fixture(scope="module")
def loaded() -> tuple[LoadResult, dict[str, str], dict[str, str]]:
    before = _file_hashes()
    result = load_fhir_directory(FHIR_DIR, strict=True)  # raises if anything is an error
    return result, before, _file_hashes()


def test_expected_counts(loaded) -> None:
    result, _, _ = loaded
    assert result.files_read == 22
    assert sum(result.resources_seen.values()) == 20_192
    assert len(result.patients) == 20
    assert len(result.notes) == 967
    assert result.issues == ()


def test_note_statuses_and_death(loaded) -> None:
    result, _, _ = loaded
    assert Counter(n.status for n in result.notes) == {"current": 20, "superseded": 947}
    assert Counter(p.deceased for p in result.patients) == {None: 17, True: 3}
    assert all(p.deceased_at is not None for p in result.patients if p.deceased)


def test_every_patient_has_notes_and_one_current_note(loaded) -> None:
    result, _, _ = loaded
    for patient in result.patients:
        notes = result.notes_for(patient.patient_id)
        assert notes
        assert [n.status for n in notes].count("current") == 1


def test_note_text_equals_an_independent_decode(loaded) -> None:
    """Re-decode every DocumentReference with plain json + base64 and compare exactly."""
    result, _, _ = loaded
    expected: dict[str, str] = {}
    for path in sorted(FHIR_DIR.glob("*.json")):
        bundle = json.loads(path.read_text(encoding="utf-8"))
        for entry in bundle.get("entry", []):
            resource = entry["resource"]
            if resource["resourceType"] == "DocumentReference":
                data = resource["content"][0]["attachment"]["data"]
                expected[resource["id"]] = base64.b64decode(data).decode("utf-8")
    assert {n.source_note_id: n.text for n in result.notes} == expected


def test_times_are_consistent(loaded) -> None:
    result, _, _ = loaded
    for note in result.notes:
        assert note.note_datetime is not None
        assert note.period_start <= note.note_datetime <= note.period_end


def test_source_files_unchanged(loaded) -> None:
    _, before, after = loaded
    assert len(before) == 22
    assert after == before


def test_loading_is_deterministic(loaded) -> None:
    result, _, _ = loaded
    assert load_fhir_directory(FHIR_DIR).model_dump_json() == result.model_dump_json()
