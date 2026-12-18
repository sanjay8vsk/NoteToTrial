# Roadmap

We build one milestone at a time. A milestone is done only when its **Done when** checks pass and
`pytest` is green. Every milestone comes with its own tests; milestone 11 adds the formal
evaluation.

| # | Milestone | Status |
|---|---|---|
| 1 | Project foundation | Done |
| 2 | Synthetic data and ingestion | Done |
| 3 | Clinical NLP extraction | Next |
| 4 | Normalization | Planned |
| 5 | Trial ingestion | Planned |
| 6 | Criteria parsing | Planned |
| 7 | Eligibility engine | Planned |
| 8 | Knowledge graph | Planned |
| 9 | API | Planned |
| 10 | Web UI | Planned |
| 11 | Evaluation and write-up | Planned |

## 1. Project foundation

**Goal:** a clean, installable, tested skeleton.

- `src/` package layout with one empty subpackage per pipeline stage
- `pyproject.toml`, `.gitignore`, virtual environment
- README, architecture and roadmap docs
- pytest smoke tests; ruff configured

**Done when:** `python -m pip install -e ".[dev]"` succeeds, and `pytest` and `ruff check .` pass.

## 2. Synthetic data and ingestion

**Goal:** a small, reproducible synthetic cohort in `data/raw/`, and its patients and clinical
notes loaded into validated data models.

- `scripts/generate_synthea.sh`: runs Synthea with fixed seeds and dates, on one thread and in
  UTC, so every machine produces the same 20 patients
- `Patient` and `Note` models (Pydantic, immutable and strict), with deterministic IDs, a SHA-256
  of each note's exact text, and provenance back to the source file and entry
- A read-only FHIR R4 loader for patients and clinical notes (`DocumentReference`), which reports
  every problem it finds instead of skipping data silently
- `python -m notetotrial.ingestion`: a read-only summary of a load

**Scope change:** loading Synthea's structured conditions, medications and observations, planned
here as *ground truth*, moved to milestone 4. Nothing uses them before normalization measures its
mappings against them, and keeping them out made this milestone smaller and easier to review.

**Done when:** one command produces the same cohort every time; loader tests pass on small
hand-made fixtures in `tests/fixtures/`; and the local dataset loads with no errors
(`pytest -m local_data`).

## 3. Clinical NLP extraction

**Goal:** notes become facts with evidence.

- spaCy and medspaCy pipeline: sentence splitting, section detection, rule-based matching of
  conditions and medications, and ConText for negation, uncertainty, history, hypotheticals and
  family history
- `ClinicalFact` and `Evidence` models with the provenance fields from the architecture doc
- Output to `data/extracted/` as JSON Lines (one JSON record per line)

**Done when:** tests cover negation ("denies chest pain"), family history ("mother had breast
cancer") and hypotheticals ("return if fever develops"), and every fact's span matches its evidence
text in the raw note.

## 4. Normalization

**Goal:** map extracted mentions to standard codes.

- Load Synthea's structured conditions, medications and observations from FHIR as *ground truth*
  (moved here from milestone 2), with the same provenance rules as notes
- SNOMED CT for conditions, RxNorm for medications, LOINC for lab tests, where possible
- Start from a local lookup built from the codes Synthea already uses
- Unmapped mentions are kept with an empty code, never dropped
- Each mapping records how it was made (exact match, synonym, …)

**Done when:** mapping accuracy is measured against Synthea's structured data for the cohort.

## 5. Trial ingestion

**Goal:** fetch and cache trial records.

- Client for the ClinicalTrials.gov API v2 (free, no API key), with paging, polite rate limiting
  and retries
- Raw JSON responses saved to `data/raw/trials/`; parsing works offline from that cache
- `Trial` model: NCT ID, title, conditions, status, the structured eligibility fields (sex,
  minimum and maximum age, healthy volunteers) and the free-text criteria

**Done when:** tests run on saved sample responses, with no network access during tests.

## 6. Criteria parsing

**Goal:** turn free-text criteria into structured criteria.

- Split the text into inclusion and exclusion lists
- Rule-based parsing of common patterns: age, sex, diagnosis present or absent, current
  medications, lab thresholds ("HbA1c ≥ 7%")
- Every criterion keeps its original text; anything not understood is marked *unparsed*

**Done when:** parsing is measured on a small hand-labeled set of criteria from public trials.

## 7. Eligibility engine

**Goal:** patient + trial → Eligible, Ineligible or Unknown, with an explanation.

- A three-valued truth type and the combination rules from the architecture doc
- One evaluator per parsed criterion type
- A decision trace: per criterion, its value, the facts used and the reason

**Done when:** tests cover every cell of the truth tables, "missing information gives Unknown, not
False", and "unparsed criteria give Unknown".

## 8. Knowledge graph

**Goal:** explore patients, facts, concepts and trials as a graph.

- Neo4j Community Edition running locally in Docker
- A graph schema linking patients, facts, notes, concepts, trials, criteria and decisions
- A loader that rebuilds the graph from the files in `data/`, plus example Cypher queries

**Done when:** the graph can be dropped and rebuilt with one command, and integration tests run
against a local test database (they're skipped when Neo4j isn't running).

## 9. API

**Goal:** expose the pipeline over HTTP.

- FastAPI endpoints: patients, a patient's facts with evidence, trials, and "evaluate this patient
  for this trial"
- Interactive API docs at `/docs`, generated automatically by FastAPI

**Done when:** every endpoint has tests using FastAPI's test client.

## 10. Web UI

**Goal:** make decisions and their evidence easy to inspect.

- React + TypeScript app in `frontend/`
- Patient view with evidence highlighted in the note text, trial view, and decision explanation
  view

**Done when:** you can click from a decision to the exact sentence behind each criterion.

## 11. Evaluation and write-up

**Goal:** measure honestly and document the limits.

- Extraction precision and recall against Synthea's structured data
- Criteria parsing coverage, and how many decisions are Unknown and why
- A limitations section and a portfolio write-up

**Done when:** the results can be reproduced with one command and are documented.
