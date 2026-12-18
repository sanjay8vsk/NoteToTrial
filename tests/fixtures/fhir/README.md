# FHIR test fixtures

Small, **hand-written and entirely fictional** FHIR R4 files for the ingestion tests.
Nothing here is copied from Synthea output or from any real record.

- IDs are readable strings such as `fixture-patient-a`, not UUIDs. That is on purpose: the
  loader must treat source IDs as opaque strings.
- Values such as `FAKE-FAMILY-NAME`, `FAKE-PHONE-NUMBER` and the SSN `000-00-0000` (never issued)
  are placeholders. They are there so the tests can check that the loader does **not** copy
  names, identifiers or addresses into its models.
- LOINC codes and FHIR/US Core URLs are public standard terminology, not data.

Tests copy these files into a temporary folder before loading them, so the committed files are
never touched.

| File | What it contains | What it tests |
|---|---|---|
| `basic_bundle.json` | Patient A (female, born 1970-01-15), an Encounter, a DiagnosticReport, 2 notes, an Observation | Mapping, exact text, no PII, `presentedForm` is not a note |
| `second_patient_bundle.json` | Patient B (deceased, born 1940-02-29), a note using a `Patient/<id>` reference, a note `entered-in-error` | Death fields, reference styles, skipped notes, non-UTC offsets |
| `standalone_patient.json` | Patient C as a bare resource, not in a Bundle | Bare resources, `deceasedBoolean: false` |
| `directory_batch.json` | A batch Bundle with an Organization and a Practitioner, like Synthea's hospital and practitioner files | Other resource types are counted but not loaded |
| `malformed.json` | Truncated JSON | Bad files are reported, not fatal |

## The note texts (decoded)

The notes are stored base64-encoded, as FHIR requires. Shown here with Python escapes:

| Note | Text |
|---|---|
| `fixture-note-a1` | `'\nHistory and physical: fictional visit.   \nPatient reports a mild cough.\nNo fever.  \n'` |
| `fixture-note-a2` | `'Follow-up at the café clinic.\r\nBP\t118/76\r\nPlan: rest.\r\n'` |
| `fixture-note-b1` | `'\nFictional note for a deceased test patient.\n'` |
| `fixture-note-b2` | `'This note was entered in error.\n'` (status `entered-in-error`, so never loaded) |

`fixture-report-a1` (a DiagnosticReport) repeats the text of `fixture-note-a1` in
`presentedForm`, as Synthea does. It must not become a second note.
