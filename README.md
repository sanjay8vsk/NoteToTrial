# NoteToTrial

> **Research and portfolio project, not a medical device.** NoteToTrial has not been clinically
> validated. It must not be used for decisions about real patients or real trial enrollment.
> It works only with synthetic data.

NoteToTrial is a local-first clinical NLP and knowledge graph system. It turns **synthetic**
clinical notes into structured patient facts, then checks those facts against eligibility criteria
from [ClinicalTrials.gov](https://clinicaltrials.gov/). Each eligibility decision is **Eligible**,
**Ineligible** or **Unknown**, and every fact behind it points back to the exact text it came from.

## Status

**Milestones 1 and 2 of 11 are done. Next: milestone 3, clinical NLP extraction.**

- Milestone 1: the project foundation (package skeleton, tooling, tests, docs).
- Milestone 2: reproducible generation of 20 synthetic patients with Synthea, `Patient` and `Note`
  data models, and a read-only loader that reads patients and their 967 clinical notes from
  Synthea's FHIR output with full provenance.

Nothing extracts facts from the notes or evaluates eligibility yet. See
[docs/roadmap.md](docs/roadmap.md).

## Principles

- **Synthetic data only.** No real patient data in this version. Patients come from
  [Synthea](https://github.com/synthetichealth/synthea).
- **Free and open source.** No paid APIs or services. Everything runs on your own machine; the only
  network calls download public trial records.
- **Raw data stays raw.** Source notes are never modified. Extracted and normalized data live in
  separate folders and point back to their source.
- **Provenance for every fact.** Each extracted fact records the note, the character span and the
  text it came from, and which version of the pipeline produced it.
- **Three-valued eligibility.** Eligible, Ineligible or Unknown. Missing information is never
  treated as a negative finding: if a note doesn't mention a condition, the answer is Unknown, not
  "absent".
- **Explainable.** Every decision lists the criteria it checked and the evidence for each one.

## Quick start

Requirements: macOS or Linux, Python 3.12 (3.11 also works), git. Generating the synthetic
patients also needs Java 17 or newer; Synthea recommends an LTS release (17 or 25).

```bash
# 1. Create a virtual environment: an isolated Python just for this project
python3.12 -m venv .venv

# 2. Activate it. Do this in every new terminal; your prompt then starts with "(.venv)"
source .venv/bin/activate

# 3. Install the project in editable mode, plus the development tools
python -m pip install -e ".[dev]"

# 4. Run the tests
pytest

# 5. Check code style
ruff check .           # lint: find likely bugs and style problems
ruff format --check .  # formatting: report files that need reformatting
ruff format .          # ...or reformat them

# When you're done working
deactivate
```

Notes:

- Keep the quotes in `".[dev]"`. In zsh (the default macOS shell), square brackets have a special
  meaning and the command fails without them.
- `-e` means *editable*: Python runs the code in `src/` directly, so your changes take effect
  without reinstalling. Reinstall only when `pyproject.toml` changes.
- `[dev]` adds the tools listed under `dev` in `pyproject.toml` (pytest, ruff).

## Synthetic data

```bash
scripts/generate_synthea.sh       # 20 synthetic patients into data/raw/synthea/ (needs Java 17+)
python -m notetotrial.ingestion   # read-only summary: files, patients, notes, issues
pytest -m local_data              # exact checks against the generated dataset
```

Without the generated data, `pytest` skips the `local_data` tests and everything else still runs.
In Python:

```python
from notetotrial.ingestion import load_fhir_directory

result = load_fhir_directory("data/raw/synthea/fhir")
patient = result.patients[0]
notes = result.notes_for(patient.patient_id)  # this patient's notes, oldest first
print(notes[0].text)  # the note text, exactly as in the source
```

Details, including how the data was generated and how to replace it safely, are in
[data/README.md](data/README.md).

## Project layout

```
NoteToTrial/
├── pyproject.toml        package metadata, dependencies, pytest and ruff settings
├── src/notetotrial/      the Python package (subpackages stay empty until their milestone)
│   ├── models/           data models: patients, notes, provenance       (milestone 2)
│   ├── ingestion/        read-only loader for patients and notes        (milestone 2)
│   ├── nlp/              extract clinical facts from notes              (milestone 3)
│   ├── normalization/    map facts to standard medical codes            (milestone 4)
│   ├── trials/           fetch trials and parse their criteria          (milestones 5–6)
│   ├── eligibility/      three-valued eligibility engine                (milestone 7)
│   ├── graph/            Neo4j knowledge graph                          (milestone 8)
│   └── api/              FastAPI web service                            (milestone 9)
├── tests/                pytest tests
│   └── fixtures/         small hand-written, fictional test files
├── scripts/              helper scripts: generate_synthea.sh makes the synthetic patients
├── tools/                downloaded programs such as the Synthea JAR, never committed
├── data/                 local data, never committed (see data/README.md)
│   ├── raw/              source data exactly as received
│   │   └── synthea/      the generated synthetic patients (FHIR R4 JSON + CSV)
│   ├── extracted/        facts found by the NLP pipeline
│   └── normalized/       facts mapped to standard codes
└── docs/
    ├── architecture.md   how the parts fit together, and why
    └── roadmap.md        the milestones, and what "done" means for each
```

## Documentation

- [docs/architecture.md](docs/architecture.md): data flow, provenance, eligibility logic, key
  technical decisions
- [docs/roadmap.md](docs/roadmap.md): milestones and their completion checks
- [data/README.md](data/README.md): data folders and the rules for them

## License

No license has been chosen yet. Until one is added, all rights are reserved by default.
