# data/

Local working data. **Everything in these folders is ignored by git and must never be committed.**

**Synthetic data only.** This version of NoteToTrial must never contain real patient data.

Data flows in one direction:

```
raw/  ──►  extracted/  ──►  normalized/
```

| Folder | Contains | Written by | Rule |
|---|---|---|---|
| `raw/` | Source data exactly as received: Synthea output, synthetic notes, downloaded trial records (`raw/trials/`) | Generation and download scripts only; loaders only read it | Never modified after it's written |
| `extracted/` | Facts found by the NLP pipeline, each with the note ID, character span and text it came from | NLP extraction | Can be deleted and regenerated from `raw/` |
| `normalized/` | Extracted facts mapped to standard codes | Normalization | Can be deleted and regenerated from `extracted/` |

Why keep them apart: if extracted output overwrote or mixed with the source text, you could no
longer check whether a fact was really in the note.

Why ignore even synthetic data: generated data is large and can be regenerated with a fixed seed,
and the habit of never committing data protects against committing real data by mistake.

Small hand-made files used by tests go in `tests/fixtures/`, not here.

## Synthetic patients: `raw/synthea/`

Twenty fictional patients generated with [Synthea](https://github.com/synthetichealth/synthea).
Synthea simulates people from birth with models of diseases and care. Nobody in this data is real;
Synthea adds digits to names (in the style of `Jane123 Doe456`) to make that obvious.

| | |
|---|---|
| Tool | Synthea **v4.0.0**, official release: <https://github.com/synthetichealth/synthea/releases/tag/v4.0.0> |
| File | `synthea-with-dependencies.jar`, SHA-256 `ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1` (matches the digest GitHub publishes for the release) |
| Version the JAR reports | `v3.4.0-18-ga07a65555` (see *Known issues*) |
| Java used | Oracle JDK 20.0.1, run in the **UTC** timezone |
| Generated on | 2026-12-16 |
| Patients | 20 in total: 17 living, 3 deceased; 10 female, 10 male; ages 6–83; Massachusetts |
| Random seeds | patients `42`, clinicians `42` |
| Simulation date | 2026-01-01 (both the reference date and the end date) |
| Formats | **FHIR R4** JSON (primary) and CSV (for easy inspection) |
| Location | `data/raw/synthea/` (git-ignored). The JAR lives in `tools/synthea/v4.0.0/` (git-ignored). |
| Size | about 69 MB |
| Fingerprint | `eeec93bdb12598b8d66dce000d85a6769af10b93e3f687ae98e3a21afff233e7` (see *Checking a dataset*) |

### Generating

On a fresh clone, from the repository root:

```bash
scripts/generate_synthea.sh    # downloads and verifies the JAR if needed, then generates
```

The script checks for Java 17+, refuses to write into a folder that already holds data, verifies
the JAR's checksum, and runs exactly this command:

```bash
java -Duser.timezone=UTC -jar tools/synthea/v4.0.0/synthea-with-dependencies.jar \
  -p 20 -s 42 -cs 42 -r 20260101 -e 20260101 -o false \
  --generate.thread_pool_size=1 \
  --exporter.baseDirectory=data/raw/synthea/ \
  --exporter.fhir.export=true --exporter.csv.export=true \
  Massachusetts
```

| Option | Meaning | Why |
|---|---|---|
| `-Duser.timezone=UTC` | run Java in UTC, whatever the computer's timezone | Synthea uses local calendar dates in some decisions, so without this the same seed gives different patient histories in different timezones. Times in the output are all UTC (`+00:00`). |
| `-p 20` | population size | 20 patients |
| `-s 42` / `-cs 42` | random seeds for patients / for their doctors and hospitals | same patients every run |
| `-r 20260101` | reference date, used to work out birth dates | reproducibility |
| `-e 20260101` | simulation end date | without it, the simulation ends on the day you run it, so the data would change from day to day |
| `-o false` | turn off "overflow" | by default Synthea exports patients who die *and* generates replacements, giving more than 20 |
| `--generate.thread_pool_size=1` | simulate on one thread | with several threads, CSV row order and some billing values depend on timing (FHIR is unaffected) |
| `--exporter.*` | where to write, and which formats | FHIR R4 + CSV into `data/raw/synthea/` |

**Reproducibility, verified:** independent runs produced byte-for-byte identical `fhir/` and
`csv/` folders, including a run with the computer's timezone set to a different continent. Only
`metadata/` differs between runs, because it records when the run happened.

### Checking a dataset, and replacing it safely

The fingerprint is a SHA-256 over the hashes of every file in `fhir/` and `csv/`, so any change
to any file changes it:

```bash
cd data/raw/synthea
find fhir csv -type f -print0 | LC_ALL=C sort -z | xargs -0 shasum -a 256 | shasum -a 256
```

(`-print0`/`-0` matter: some Synthea file names contain apostrophes, which break plain `xargs`.
On Linux, `sha256sum` gives the same result as `shasum -a 256`.)

To regenerate, never delete the current dataset first. Generate a new copy elsewhere, check it,
and only then swap:

```bash
NEW="$(mktemp -d)"                                # 1. an empty folder outside the repository
scripts/generate_synthea.sh "$NEW"                # 2. generate the new copy there
python -m notetotrial.ingestion "$NEW/fhir"       # 3. does it load with no errors?
diff -r data/raw/synthea/fhir "$NEW/fhir"         # 4. what changed? (nothing, if the
diff -r data/raw/synthea/csv "$NEW/csv"           #    settings are unchanged)
mv data/raw/synthea data/raw/synthea.previous     # 5. swap, keeping the old copy for now
mv "$NEW" data/raw/synthea
rm -rf data/raw/synthea.previous                  # 6. only once the new copy is verified
```

### Loading it

```bash
python -m notetotrial.ingestion            # summary of data/raw/synthea/fhir (read-only)
pytest -m local_data                       # exact checks against this dataset
```

Expected summary:

```
Files read:   22
Resources:    20192 (24 types)
Patients:     20 (deceased: unknown 17, yes 3)
Notes:        967 (status: current 20, superseded 947)
Issues:       0
```

"Deceased: unknown 17" is deliberate: Synthea only marks patients who died, and a record that
doesn't say a patient died isn't evidence that they're alive.

The loader only reads these files. It records each note's source file name in its provenance.
Synthea file names contain the (fictional) patient's name, which is fine here. Real-world data may
need file names sanitized before loading, so that identifying information doesn't end up in
provenance.

### What's in it

```
raw/synthea/
├── fhir/      22 JSON files (FHIR R4 Bundles)
│   ├── <Given>_<Family>_<uuid>.json      one per patient: 20 "transaction" bundles
│   ├── hospitalInformation<time>.json    hospitals and clinics (Organization, Location)
│   └── practitionerInformation<time>.json  clinicians (Practitioner, PractitionerRole)
├── csv/       18 tables: patients, conditions, medications, observations, encounters, procedures, …
├── metadata/  one JSON record of the run: seeds, dates, version, Java version, start time
└── x12/       empty: created by Synthea's X12 (insurance claims) exporter, which wrote nothing
```

The 22 files hold 20,192 resources. The 20 patient bundles hold 19,895 of them, of 20 types:

| Resource type | Count | | Resource type | Count |
|---|---:|---|---|---:|
| Observation | 7,885 | | Immunization | 302 |
| Procedure | 2,437 | | SupplyDelivery | 148 |
| DiagnosticReport | 1,888 | | CareTeam | 68 |
| Claim | 1,766 | | CarePlan | 68 |
| ExplanationOfBenefit | 1,766 | | Device | 40 |
| Encounter | 967 | | Medication | 32 |
| **DocumentReference** (clinical notes) | 967 | | MedicationAdministration | 32 |
| MedicationRequest | 799 | | ImagingStudy | 24 |
| Condition | 652 | | Patient | 20 |
| | | | Provenance | 20 |
| | | | AllergyIntolerance | 14 |

The two directory files hold the other 297: Location 75, Organization 74, Practitioner 74 and
PractitionerRole 74.

**Clinical notes:** each of the 967 encounters has one note, stored base64-encoded as `text/plain`
inside a `DocumentReference`. The notes are 420–5,460 characters long (median 1,258) and all
different. Each patient's latest note has status `current` and all earlier ones `superseded`; in
Synthea that only marks the latest note, not a replaced one. Every note carries two LOINC type
codes, `34117-2` (History and physical note) and `51847-2` (Evaluation + Plan note).

Synthea also repeats each note's text in a `DiagnosticReport` (`presentedForm`). The loader
ignores that copy, so every note is loaded exactly once.

### Limitations and known issues

- **The notes are templated, not realistic.** Synthea writes them from its structured data, with
  fixed headings, and repeats coded terms word for word, including tags like "(finding)" and
  "(disorder)". There are a few useful patterns ("No Known Allergies", "never smoked",
  "*suspected* disease…"), but these notes are far easier than real clinical text, so NLP results on
  them will overstate real-world performance.
- **Treat FHIR as the source of truth.** The CSV export is for inspection. Its counts don't always
  match FHIR: `observations.csv` has 12,461 rows against 7,885 FHIR Observations, mostly because
  FHIR groups measurements with several values (blood pressure is one resource but two CSV rows).
- **Older history is only partly exported.** Synthea's default `exporter.years_of_history = 10`
  leaves out part of the history from more than 10 years before the simulation date. Some older
  records remain: 222 of the 967 notes are from before 2016. `0` would keep the full history.
- **Small, narrow cohort.** 20 patients from one state. Which conditions appear depends on Synthea's
  disease modules, so many conditions that trials look for will be missing.
- **The timezone setting changed one patient.** The first dataset was generated before
  `-Duser.timezone=UTC` was added, in the computer's local timezone. Rerunning in UTC left the
  patients, birth dates, genders and death times unchanged, and 19 of the 20 histories identical.
  One patient's history differed from their first visit onwards (57 visits instead of 39), so the
  dataset now has 967 notes instead of 949. Results from before the change are not comparable
  with results after it.
- **The version label says v3.4.0.** The official v4.0.0 JAR reports `v3.4.0-18-ga07a65555`. It was
  built from commit `a07a65555`, one commit before the `v4.0.0` tag. The only change in that final
  commit is the version number in `build.gradle` (`3.4.1-SNAPSHOT` → `4.0.0`), so the code is
  identical to v4.0.0.
- **Java 20 is not an LTS release.** Synthea recommends Java 17 or 25 (LTS). Generation worked and
  the output was validated, but an LTS JDK is the better long-term choice.
- **Harmless console noise.** Synthea prints `SLF4J: No SLF4J providers were found` and a
  `sun.reflect.Reflection.getCallerClass is not supported` warning. Neither affects the output.
