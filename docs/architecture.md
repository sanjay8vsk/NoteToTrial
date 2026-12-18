# Architecture

> **Status:** written at milestone 1 as a plan. Milestone 2 implemented the data models and
> ingestion (see *Data models and ingestion*); everything after that is still planned.
> Update this file whenever a milestone changes the design.

## Purpose and scope

NoteToTrial answers one question for a synthetic patient and a clinical trial: *based on what the
patient's notes say, is the patient Eligible, Ineligible, or is the answer Unknown?* It also shows
the evidence behind the answer.

Out of scope for now:

- real patient data of any kind
- clinical use or clinical decision support
- training machine learning models
- multi-user deployment, logins, hosting

## Pipeline

```mermaid
flowchart LR
    S[Synthea<br/>synthetic patients] --> R[(data/raw)]
    CT[ClinicalTrials.gov<br/>API v2] --> R
    R --> X[NLP extraction<br/>spaCy + medspaCy]
    X --> XE[(data/extracted)]
    XE --> N[Normalization<br/>standard codes]
    N --> NN[(data/normalized)]
    R --> P[Criteria parsing]
    P --> E[Eligibility engine<br/>Eligible / Ineligible / Unknown]
    NN --> E
    NN --> G[(Neo4j graph)]
    E --> G
    G --> A[FastAPI]
    E --> A
    A --> U[React UI]
```

| Stage | Reads | Writes | Package | Milestone |
|---|---|---|---|---|
| Ingestion | Synthea FHIR R4 output in `data/raw/` | nothing: in-memory `Patient` and `Note` models | `ingestion` | 2 |
| Extraction | raw notes | facts with evidence → `data/extracted/` | `nlp` | 3 |
| Normalization | extracted facts | facts with codes → `data/normalized/` | `normalization` | 4 |
| Trial ingestion | ClinicalTrials.gov API v2 | trial records → `data/raw/trials/` | `trials` | 5 |
| Criteria parsing | criteria text | structured criteria | `trials` | 6 |
| Eligibility | normalized facts + structured criteria | decision + explanation | `eligibility` | 7 |
| Knowledge graph | facts, trials, decisions | Neo4j graph | `graph` | 8 |
| API and UI | all of the above | HTTP endpoints, web pages | `api`, `frontend/` | 9–10 |

## Data zones

Data moves through three folders, in one direction only: `raw → extracted → normalized`.

- `raw/` is written once, by the Synthea script or (later) the trial downloader, and never
  modified afterwards. The ingestion loader only reads it.
- Each later stage reads the previous zone and writes only to its own.
- Each note gets a stable ID (`note_id`) and a SHA-256 hash of its exact text (`text_sha256`).
  Downstream records store both, so a fact pointing at a note that has since changed can be
  detected.
- `extracted/` and `normalized/` can be deleted and regenerated from `raw/` at any time.
- Downloaded trial records are saved in `raw/trials/`, so later runs work offline and give the
  same results.

**Why:** if extracted output overwrote or mixed with the source text, there would be no way to
check that a fact was really in the note.

## Provenance: every fact carries its evidence

The planned shape of an extracted fact is below. Field names may change when it's implemented in
milestone 3.

| Field | Example | Purpose |
|---|---|---|
| `patient_id` | `pat_1bdb…` | whose fact this is (see *Internal IDs*) |
| `concept_text` | `type 2 diabetes` | the concept as found in the text |
| `code` | SNOMED CT `44054006` | standard code, added in milestone 4 (may be empty) |
| `assertion` | `present`, `negated`, `possible`, `historical`, `hypothetical`, `family` | context from medspaCy's ConText |
| `note_id`, `text_sha256` | `note_9109…` | which note, and which version of its text |
| `span_start`, `span_end` | `112`, `128` | character offsets in the raw note |
| `evidence_text` | `hx of T2DM` | the exact text at that span |
| `section` | `Past Medical History` | note section it appeared in |
| `extractor`, `extractor_version` | `nlp.condition_rules`, `0.3.0` | what produced it |
| `extracted_at` | timestamp | when |

Rule: **a fact without evidence is never stored.**

## Data models and ingestion (milestone 2)

### Models

All models live in `notetotrial.models` and are Pydantic models that are:

- **frozen:** they can't be changed after creation;
- **strict:** values are never converted silently. A string isn't accepted as a date, a list
  isn't accepted as a tuple, and a time without a timezone is rejected;
- **closed** (`extra="forbid"`): an unknown field is an error, so nothing slips in unnoticed.

| Model | Holds | Deliberately does not hold |
|---|---|---|
| `Patient` | IDs, birth date, administrative gender, birth sex, `deceased` (True / False / None), time of death, provenance | names, SSN and other identifiers, MRN, address, phone, race, ethnicity, language, marital status |
| `Note` | IDs, the exact text and its SHA-256, content type, when it was written, the visit period, encounter references, status, every type and category coding, source identifiers, provenance | anything derived from the text |
| `SourceProvenance` | source system, file path (relative), file SHA-256, position in the Bundle, `fullUrl`, resource type and ID, loader name and version | absolute paths, timestamps |

`None` always means *not stated in the source*. `Patient.deceased` is `None` unless the source
says the patient died (or explicitly says they didn't): Synthea only marks deaths, and silence is
not evidence of being alive.

A note's text is stored exactly as decoded: never stripped, re-wrapped or normalized, because
milestone 3 points into it by character offset. The three times are kept apart and never
substituted for each other: `note_datetime` (when the note was written) and `period_start` /
`period_end` (the visit). Times keep the UTC offset they had in the source.

### Internal IDs

IDs are derived from the source, never random, so the same data always gets the same IDs:

```
pat_  + uuid5(NS, '["Patient","<source system>","<Patient.id>"]').hex
note_ + uuid5(NS, '["DocumentReference","<source system>","<DocumentReference.id>",<attachment index>]').hex
NS = uuid5(NAMESPACE_URL, "urn:notetotrial:ids:v1")
```

The name is a JSON array, so no two different inputs give the same name. Source IDs are treated as
opaque strings (Synthea's look like UUIDs but often aren't valid ones). Changing the namespace or
format would change every ID, so tests pin known values.

### Loader rules

`load_fhir_directory(folder)` in `notetotrial.ingestion`:

1. **Reads only.** Each `*.json` file directly in the folder is opened once, read-only, in name
   order. Nothing is written, and URLs in the data are never fetched.
2. **Finds duplicates** among Patients and DocumentReferences (same type and ID). Identical copies
   are harmless: the first is kept. If the copies differ, **all** are dropped with an error;
   choosing one would be a guess.
3. **Pass 1** maps every Patient.
4. **Pass 2** maps every DocumentReference to one `Note` per inline `text/plain` attachment, and
   links it to a patient from pass 1. A subject reference resolves only through the same Bundle's
   `fullUrl` or as `Patient/<id>`. Anything else is an error, and the note is skipped, never
   attached to a guessed patient.
5. **Only `DocumentReference` makes notes.** Synthea repeats every note in
   `DiagnosticReport.presentedForm`; loading both would count every note twice.
6. **Problems are collected, not raised.** Each one becomes a `LoadIssue` with a code, a severity
   (error, warning or info) and its location. Messages never quote note text. One bad file can't
   hide the rest; `strict=True` raises `FhirLoadError` after the full scan if any error was found.
7. **Deterministic output.** Patients, notes and issues come back in a fixed order, with no
   timestamps and no absolute paths, so two loads of the same files are equal.

Notes with status `entered-in-error` are skipped (info). A missing or unreadable value becomes
`None` with a warning. Structured conditions, medications and observations are not loaded until
milestone 4.

**File names end up in provenance.** Paths are stored relative to the loaded folder, so they are
the same on every machine. Synthea file names contain the (fictional) patient's name. With
real-world data, file names may need to be sanitized before loading, so that identifying
information doesn't end up in provenance.

## Eligibility: three values, never a guess

For each criterion, the engine answers one of three values:

- **True:** evidence says the criterion is met, e.g. the note says "history of type 2 diabetes".
- **False:** evidence says the criterion is not met. An explicit negation such as "denies
  diabetes" counts as evidence.
- **Unknown:** no evidence either way, conflicting evidence (both pieces are shown), or a
  criterion the parser couldn't understand.

The key distinction is **documented absence versus absence of documentation**. "No diabetes"
written in a note is evidence and gives False. A note that never mentions diabetes is not evidence,
so the answer is Unknown.

### Combining criteria

Results are combined with three-valued logic (Kleene logic). This is how AND works:

| AND | True | Unknown | False |
|---|---|---|---|
| **True** | True | Unknown | False |
| **Unknown** | Unknown | Unknown | False |
| **False** | False | False | False |

For a whole trial:

- **Ineligible** if any inclusion criterion is False, or any exclusion criterion is True.
- **Eligible** only if every inclusion criterion is True and every exclusion criterion is False.
- **Unknown** in every other case.

One definite failing criterion is enough for Ineligible, whatever else is unknown.

**Criteria the parser can't understand become Unknown and are never skipped.** Skipping them would
make patients look more eligible than they are.

Every decision includes a trace: for each criterion, its value, the facts it used and a short
reason. A decision without a trace is never returned.

## Package dependencies

```
api, graph  ──►  eligibility, trials, normalization, nlp, ingestion  ──►  models
```

Arrows point toward what a package may import. `models` imports nothing else from the project.
`eligibility` works on plain Python objects and doesn't know Neo4j or FastAPI exist. `graph` and
`api` are adapters at the edges.

**Why:** the eligibility logic, the most important part, can then be tested with pytest in
milliseconds without starting a database or web server. Neo4j or FastAPI could also be replaced
without touching it.

## Key technical decisions

1. **Python 3.12.** spaCy and medspaCy contain compiled code, and new Python releases are often
   unsupported for months. 3.12 is mature and well supported; we confirm this when spaCy is
   installed in milestone 3.
2. **`src/` layout.** The package lives in `src/notetotrial/`, not at the project root. Tests then
   import the *installed* package rather than whatever folder is nearby, which catches packaging
   mistakes early.
3. **One `pyproject.toml`.** The standard Python configuration file holds metadata, dependencies
   and tool settings in one place.
4. **`venv` and `pip`.** Both ship with Python, so there's nothing extra to install or learn.
   Faster tools such as uv can be adopted later without changing `pyproject.toml`.
5. **Dependencies arrive with the milestone that needs them.** Milestone 1 installed only pytest
   and ruff; milestone 2 added Pydantic. That keeps each install small and each change easy to
   review.
6. **Ruff** for linting and formatting: one fast, free tool in place of flake8, isort and black.
7. **Rules before machine learning.** medspaCy's rule matching and its ConText algorithm give
   results that trace back to a specific pattern and span, which makes provenance and debugging
   straightforward. Statistical models can be added later and measured against the rules.
8. **Core logic is independent of infrastructure.** See *Package dependencies* above.
9. **Files are the source of truth; Neo4j is a view.** The graph is built from the files in
   `data/` and can be dropped and rebuilt at any time, so it never needs backups or migrations.
10. **Local-first.** All processing happens on your machine. The only outbound network calls
    download public trial records, and those are cached in `data/raw/trials/`.
11. **Pydantic v2 for data models.** It validates data where it enters the system, so later
    stages can trust it, and it serializes models to and from JSON. Strict, frozen models with
    unknown fields forbidden turn data problems into clear errors instead of silent
    conversions. FastAPI (milestone 9) is built on Pydantic, so the same models can be used
    there.
12. **Deterministic, derived IDs.** See *Internal IDs*. Random IDs would change on every load and
    break every reference to them.
13. **Synthea runs in UTC.** Synthea uses local calendar dates in some decisions, so the same
    seed gave different histories in different timezones. Running Java with
    `-Duser.timezone=UTC` makes the cohort identical everywhere (see `data/README.md`).

## Known limitations, by design

- Synthea's notes are templated and much simpler than real clinical notes. Results on them say
  little about performance on real notes.
- Trial criteria are written for people, and many can't be structured reliably by rules ("in the
  opinion of the investigator…"). Those stay Unknown.
- Time-based criteria ("within the last 6 months") will be Unknown until temporal reasoning is
  added.

## Open questions

- **License** for the code.
- **Note source:** milestone 2 loads Synthea's generated notes only. Should hand-written
  synthetic notes be added to test harder language (abbreviations, negation, family history)?
  Decide in milestone 3.
- **Terminologies:** SNOMED CT and the UMLS Metathesaurus are free of charge but require accepting
  a license through an NLM account. Synthea already emits SNOMED CT, RxNorm and LOINC codes, which
  may be enough. Decide in milestone 4.
