"""Shared test helpers.

All data here is fictional and hand-made. Nothing is copied from generated Synthea output.
"""

import json
import shutil
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from notetotrial.models import SourceProvenance, make_note_id, make_patient_id, text_sha256

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "fhir"

# ---------------------------------------------------------------------------------------------
# Model field sets: valid keyword arguments for Patient(...) and Note(...)
# ---------------------------------------------------------------------------------------------


def _provenance(resource_type: str, resource_id: str) -> SourceProvenance:
    return SourceProvenance(
        source_system="synthea",
        source_file="basic_bundle.json",
        source_file_sha256="0" * 64,
        entry_index=0,
        full_url=f"urn:uuid:{resource_id}",
        resource_type=resource_type,
        resource_id=resource_id,
        loader="tests",
        loader_version="0",
    )


@pytest.fixture
def patient_fields() -> dict[str, Any]:
    """Keyword arguments for a valid Patient. Copy and override to make variations."""
    return {
        "patient_id": make_patient_id("synthea", "fixture-patient-a"),
        "source_system": "synthea",
        "source_patient_id": "fixture-patient-a",
        "birth_date": date(1970, 1, 15),
        "gender": "female",
        "birth_sex": "F",
        "deceased": None,
        "deceased_at": None,
        "provenance": _provenance("Patient", "fixture-patient-a"),
    }


NOTE_TEXT = "\nVisit note.  \nPatient denies chest pain.\n"


@pytest.fixture
def note_fields() -> dict[str, Any]:
    """Keyword arguments for a valid Note. Copy and override to make variations."""
    return {
        "note_id": make_note_id("synthea", "fixture-note-a1", 0),
        "patient_id": make_patient_id("synthea", "fixture-patient-a"),
        "source_system": "synthea",
        "source_note_id": "fixture-note-a1",
        "source_patient_id": "fixture-patient-a",
        "attachment_index": 0,
        "text": NOTE_TEXT,
        "text_sha256": text_sha256(NOTE_TEXT),
        "content_type": "text/plain; charset=utf-8",
        "note_datetime": datetime(2020, 3, 1, 9, 30, tzinfo=UTC),
        "period_start": datetime(2020, 3, 1, 9, 0, tzinfo=UTC),
        "period_end": datetime(2020, 3, 1, 10, 0, tzinfo=UTC),
        "encounter_references": ("urn:uuid:fixture-encounter-a1",),
        "status": "current",
        "note_types": (),
        "categories": (),
        "source_identifiers": (),
        "provenance": _provenance("DocumentReference", "fixture-note-a1"),
    }


@pytest.fixture
def write_json(tmp_path: Path) -> Callable[[str, Any], Path]:
    """Write a JSON document into a fresh folder (tmp_path/fhir) and return its path."""
    folder = tmp_path / "fhir"
    folder.mkdir(exist_ok=True)

    def write(name: str, document: Any) -> Path:
        path = folder / name
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    return write


@pytest.fixture
def fixture_copy(tmp_path: Path) -> Callable[..., Path]:
    """Copy chosen files from tests/fixtures/fhir into an isolated folder and return the folder.

    Tests load the copy, so the committed fixtures can never be modified by a test.
    """

    def copy(*names: str, folder_name: str = "fhir") -> Path:
        folder = tmp_path / folder_name
        folder.mkdir(exist_ok=True)
        for name in names:
            shutil.copy2(FIXTURES_DIR / name, folder / name)
        return folder

    return copy
