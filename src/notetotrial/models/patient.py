"""The Patient model: only what trial eligibility needs, nothing that identifies a person."""

from datetime import date, timedelta
from typing import Literal, Self

from pydantic import AwareDatetime, model_validator

from notetotrial.models.base import NonEmptyStr, PatientId, StrictModel
from notetotrial.models.ids import make_patient_id
from notetotrial.models.provenance import SourceProvenance

Gender = Literal["male", "female", "other", "unknown"]
"""FHIR administrative gender."""

BirthSex = Literal["F", "M", "OTH", "ASKU", "UNK"]
"""US Core birth sex codes (``ASKU`` = asked but unknown, ``UNK`` = unknown)."""


class Patient(StrictModel):
    """A synthetic patient.

    Deliberately absent: names, SSN, passport and driver's licence numbers, medical record
    numbers, addresses and geolocation, phone numbers, mother's maiden name, birthplace, marital
    status, race, ethnicity, language and multiple-birth details.

    ``None`` always means *not stated in the source*. In particular ``deceased=None`` does not mean
    alive: missing information is never treated as a negative finding.
    """

    patient_id: PatientId
    source_system: NonEmptyStr
    source_patient_id: NonEmptyStr  # FHIR Patient.id, verbatim; an opaque string
    birth_date: date | None
    gender: Gender | None
    birth_sex: BirthSex | None
    deceased: bool | None
    deceased_at: AwareDatetime | None
    provenance: SourceProvenance

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.patient_id != make_patient_id(self.source_system, self.source_patient_id):
            raise ValueError("patient_id does not match source_system and source_patient_id")
        prov = self.provenance
        if (prov.source_system, prov.resource_type, prov.resource_id) != (
            self.source_system,
            "Patient",
            self.source_patient_id,
        ):
            raise ValueError("provenance does not describe this Patient resource")
        if self.deceased_at is not None and self.deceased is not True:
            raise ValueError("deceased_at is set, so deceased must be True")
        # One day of tolerance: a death time in UTC can fall on the calendar day before a birth
        # date recorded in a timezone east of UTC.
        if (
            self.deceased_at is not None
            and self.birth_date is not None
            and self.deceased_at.date() < self.birth_date - timedelta(days=1)
        ):
            raise ValueError("deceased_at is before birth_date")
        return self
