"""Read source data into NoteToTrial models, without changing it.

Milestone 2 loads patients and clinical notes from FHIR R4 JSON (Synthea output). Source files
are only read: raw data stays exactly as it is, and the loader writes nothing.

Run ``python -m notetotrial.ingestion`` for a read-only summary of the local Synthea data.
"""

from notetotrial.ingestion.fhir_loader import FhirLoadError, LoadResult, load_fhir_directory
from notetotrial.ingestion.issues import IssueCode, LoadIssue, Severity

__all__ = [
    "FhirLoadError",
    "IssueCode",
    "LoadIssue",
    "LoadResult",
    "Severity",
    "load_fhir_directory",
]
