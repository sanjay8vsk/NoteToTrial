# NoteToTrial

> **Research and portfolio project, not a medical device.** NoteToTrial has not been clinically
> validated. It must not be used for decisions about real patients or real trial enrollment.
> It works only with synthetic data.

NoteToTrial is a local-first clinical NLP and knowledge graph system. It turns **synthetic**
clinical notes into structured patient facts, then checks those facts against eligibility criteria
from [ClinicalTrials.gov](https://clinicaltrials.gov/). Each eligibility decision is **Eligible**,
**Ineligible** or **Unknown**, and every fact behind it points back to the exact text it came from.

## Status

**Milestone 1 of 11: project foundation.** The package skeleton, tooling, tests and docs are in
place. No pipeline features exist yet. See [docs/roadmap.md](docs/roadmap.md).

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

Requirements: macOS or Linux, Python 3.12 (3.11 also works), git.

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

## Project layout

```
NoteToTrial/
├── pyproject.toml        package metadata, dependencies, pytest and ruff settings
├── src/notetotrial/      the Python package
│   ├── models/           shared data models: notes, facts, evidence     (milestone 2)
│   ├── ingestion/        load synthetic patients and notes              (milestone 2)
│   ├── nlp/              extract clinical facts from notes              (milestone 3)
│   ├── normalization/    map facts to standard medical codes            (milestone 4)
│   ├── trials/           fetch trials and parse their criteria          (milestones 5–6)
│   ├── eligibility/      three-valued eligibility engine                (milestone 7)
│   ├── graph/            Neo4j knowledge graph                          (milestone 8)
│   └── api/              FastAPI web service                            (milestone 9)
├── tests/                pytest tests
├── data/                 local data, never committed (see data/README.md)
│   ├── raw/              source data exactly as received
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
