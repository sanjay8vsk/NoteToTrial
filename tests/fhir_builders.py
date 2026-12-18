"""Small builders for FHIR JSON, for edge cases that are clearer in code than in fixture files.

All data is fictional.
"""

import base64
from typing import Any


def b64(text: str | bytes) -> str:
    """Base64-encode text (as UTF-8) or raw bytes, the way FHIR attachments store data."""
    data = text.encode("utf-8") if isinstance(text, str) else text
    return base64.b64encode(data).decode("ascii")


def fhir_patient(patient_id: str = "edge-patient", **fields: Any) -> dict[str, Any]:
    return {"resourceType": "Patient", "id": patient_id, **fields}


def fhir_note(
    note_id: str = "edge-note",
    *,
    subject: str | None = "urn:uuid:edge-patient",
    text: str | bytes | None = "Edge case note.\n",
    content_type: str | None = "text/plain; charset=utf-8",
    **fields: Any,
) -> dict[str, Any]:
    """A DocumentReference with one inline text attachment, unless overridden."""
    attachment: dict[str, Any] = {}
    if content_type is not None:
        attachment["contentType"] = content_type
    if text is not None:
        attachment["data"] = b64(text)
    resource: dict[str, Any] = {
        "resourceType": "DocumentReference",
        "id": note_id,
        "status": "current",
        "date": "2020-03-01T09:30:00+00:00",
        "content": [{"attachment": attachment}],
    }
    if subject is not None:
        resource["subject"] = {"reference": subject}
    resource.update(fields)
    return resource


def fhir_bundle(*resources: dict[str, Any], bundle_type: str = "transaction") -> dict[str, Any]:
    """A Bundle whose entries use fullUrl = urn:uuid:<id>, as Synthea writes them."""
    return {
        "resourceType": "Bundle",
        "type": bundle_type,
        "entry": [
            {"fullUrl": f"urn:uuid:{r['id']}", "resource": r} if "id" in r else {"resource": r}
            for r in resources
        ],
    }
