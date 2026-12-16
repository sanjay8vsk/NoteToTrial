# Architecture

> **Status:** planned design, written at milestone 1. The code doesn't implement any of this yet.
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
| Ingestion | Synthea output, synthetic notes | `data/raw/` | `ingestion` | 2 |
| Extraction | raw notes | facts with evidence → `data/extracted/` | `nlp` | 3 |
| Normalization | extracted facts | facts with codes → `data/normalized/` | `normalization` | 4 |
| Trial ingestion | ClinicalTrials.gov API v2 | trial records → `data/raw/trials/` | `trials` | 5 |
| Criteria parsing | criteria text | structured criteria | `trials` | 6 |
| Eligibility | normalized facts + structured criteria | decision + explanation | `eligibility` | 7 |
| Knowledge graph | facts, trials, decisions | Neo4j graph | `graph` | 8 |
| API and UI | all of the above | HTTP endpoints, web pages | `api`, `frontend/` | 9–10 |

## Data zones

Data moves through three folders, in one direction only: `raw → extracted → normalized`.

- `raw/` is written once by ingestion and never modified afterwards.
- Each later stage reads the previous zone and writes only to its own.
- Each raw document gets a stable ID and a SHA-256 hash of its contents. Downstream records store
  both, so a fact pointing at a note that has since changed can be detected.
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
| `patient_id` | Synthea patient UUID | whose fact this is |
| `concept_text` | `type 2 diabetes` | the concept as found in the text |
| `code` | SNOMED CT `44054006` | standard code, added in milestone 4 (may be empty) |
| `assertion` | `present`, `negated`, `possible`, `historical`, `hypothetical`, `family` | context from medspaCy's ConText |
| `document_id`, `document_sha256` | | which raw note, and which version of it |
| `span_start`, `span_end` | `112`, `128` | character offsets in the raw note |
| `evidence_text` | `hx of T2DM` | the exact text at that span |
| `section` | `Past Medical History` | note section it appeared in |
| `extractor`, `extractor_version` | `nlp.condition_rules`, `0.3.0` | what produced it |
| `extracted_at` | timestamp | when |

Rule: **a fact without evidence is never stored.**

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
5. **Dependencies arrive with the milestone that needs them.** Milestone 1 installs only pytest
   and ruff. That keeps each install small and each change easy to review.
6. **Ruff** for linting and formatting: one fast, free tool in place of flake8, isort and black.
7. **Rules before machine learning.** medspaCy's rule matching and its ConText algorithm give
   results that trace back to a specific pattern and span, which makes provenance and debugging
   straightforward. Statistical models can be added later and measured against the rules.
8. **Core logic is independent of infrastructure.** See *Package dependencies* above.
9. **Files are the source of truth; Neo4j is a view.** The graph is built from the files in
   `data/` and can be dropped and rebuilt at any time, so it never needs backups or migrations.
10. **Local-first.** All processing happens on your machine. The only outbound network calls
    download public trial records, and those are cached in `data/raw/trials/`.

## Known limitations, by design

- Synthea's notes are templated and much simpler than real clinical notes. Results on them say
  little about performance on real notes.
- Trial criteria are written for people, and many can't be structured reliably by rules ("in the
  opinion of the investigator…"). Those stay Unknown.
- Time-based criteria ("within the last 6 months") will be Unknown until temporal reasoning is
  added.

## Open questions

- **License** for the code.
- **Note source:** use only Synthea's generated notes, or also write synthetic notes by hand to
  test harder language (abbreviations, negation, family history)? Decide in milestone 2.
- **Terminologies:** SNOMED CT and the UMLS Metathesaurus are free of charge but require accepting
  a license through an NLM account. Synthea already emits SNOMED CT, RxNorm and LOINC codes, which
  may be enough. Decide in milestone 4.
