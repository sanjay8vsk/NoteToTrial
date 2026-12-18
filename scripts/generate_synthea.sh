#!/usr/bin/env bash
# Generate the NoteToTrial synthetic patient cohort with Synthea.
#
# Usage (from anywhere):  scripts/generate_synthea.sh [OUTPUT_DIR]
#
#   OUTPUT_DIR defaults to data/raw/synthea (git-ignored). Pass another, empty folder (for example
#   a temporary one) to generate a fresh copy for checking without touching the existing dataset.
#   A relative OUTPUT_DIR is taken relative to the folder you run the script from.
#
# What it does:
#   1. Checks that Java 17 or newer is installed.
#   2. Refuses to run if OUTPUT_DIR already holds data (raw data is never modified).
#   3. Downloads the pinned Synthea release JAR from the official GitHub release into
#      tools/synthea/<version>/ (git-ignored), unless it's already there.
#   4. Verifies the JAR's SHA-256 checksum against the digest GitHub publishes.
#   5. Generates the cohort into OUTPUT_DIR.
#
# Same Synthea version + same settings below = the same patients, whatever day you run it and
# whatever your computer's timezone. To regenerate in place, delete data/raw/synthea/ yourself first.
#
# Every generated patient is fictional. This is not real patient data.

set -euo pipefail

# ---- Pinned settings. Change them only on purpose, and update data/README.md to match. ----
SYNTHEA_VERSION="v4.0.0"
SYNTHEA_SHA256="ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1"
SYNTHEA_URL="https://github.com/synthetichealth/synthea/releases/download/${SYNTHEA_VERSION}/synthea-with-dependencies.jar"

POPULATION=20        # patients exported in total, living or deceased (see -o false below)
SEED=42              # random seed for the patients
CLINICIAN_SEED=42    # random seed for the doctors and hospitals assigned to them
SIM_DATE=20260101    # simulation "today" (YYYYMMDD): both reference date (-r) and end date (-e)
STATE="Massachusetts"  # Synthea's default state, stated explicitly

# ---- Paths. JAR is relative to the repository root. ----
JAR="tools/synthea/${SYNTHEA_VERSION}/synthea-with-dependencies.jar"
DEFAULT_OUTPUT_DIR="data/raw/synthea"
(($# <= 1)) || { echo "usage: $0 [OUTPUT_DIR]" >&2; exit 2; }
if [[ $# -eq 0 ]]; then
  OUTPUT_DIR="$DEFAULT_OUTPUT_DIR"
elif [[ "$1" = /* ]]; then
  OUTPUT_DIR="$1"
else
  OUTPUT_DIR="${PWD}/$1"   # relative to where the script was run from, fixed before the cd below
fi

die() {
  echo "error: $*" >&2
  exit 1
}

sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1   # Linux
  else
    shasum -a 256 "$1" | cut -d' ' -f1  # macOS
  fi
}

# Run from the repository root, so every path above (and in the docs) means the same thing.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# 1. Java 17 or newer. "java -version" prints e.g.: java version "20.0.1" 2023-04-18
command -v java >/dev/null 2>&1 || die "Java not found. Synthea needs a JDK, version 17 or newer."
JAVA_MAJOR="$(java -version 2>&1 | awk -F'"' '/version/ {print $2; exit}' | cut -d. -f1)"
[[ "$JAVA_MAJOR" =~ ^[0-9]+$ ]] || die "couldn't read the Java version from 'java -version'."
((JAVA_MAJOR >= 17)) || die "found Java ${JAVA_MAJOR}; Synthea ${SYNTHEA_VERSION} needs 17 or newer."
echo "Java ${JAVA_MAJOR} found."

# 2. Never overwrite or add to existing raw data.
if [[ -d "$OUTPUT_DIR" && -n "$(ls -A "$OUTPUT_DIR")" ]]; then
  die "${OUTPUT_DIR}/ already contains data. Raw data is never modified: delete that folder yourself to regenerate."
fi

# 3. Download the JAR once. A partial download never takes the final name.
if [[ ! -f "$JAR" ]]; then
  echo "Downloading Synthea ${SYNTHEA_VERSION} from the official GitHub release (about 190 MB)..."
  mkdir -p "$(dirname "$JAR")"
  curl -fL --proto '=https' --tlsv1.2 -o "${JAR}.part" "$SYNTHEA_URL"
  mv "${JAR}.part" "$JAR"
fi

# 4. Verify it is exactly the file the Synthea team published.
ACTUAL_SHA256="$(sha256_of "$JAR")"
[[ "$ACTUAL_SHA256" == "$SYNTHEA_SHA256" ]] ||
  die "checksum mismatch for ${JAR} (expected ${SYNTHEA_SHA256}, got ${ACTUAL_SHA256}). Delete the file and rerun."
echo "Synthea ${SYNTHEA_VERSION} JAR checksum verified."

# 5. Generate.
#   -o false : export exactly POPULATION patients. By default Synthea exports patients who die
#              during the simulation AND generates replacements, so you'd get more than asked for.
#   -r / -e  : both needed for reproducibility. -r alone fixes birth dates, but the simulation
#              would still end on the day you run it.
#   thread_pool_size=1 : one simulation thread. With several threads (the default), FHIR output is
#              still identical, but CSV row order and some billing values (claim transaction IDs,
#              payment methods, payer revenue totals) depend on which thread finishes first.
#   -Duser.timezone=UTC : Synthea writes dates and times in the JVM's timezone, which defaults to
#              the computer's. Without this, the same command on machines in different timezones
#              gives different timestamps, different dates inside some notes, different note IDs,
#              and can even change a patient's history (see data/README.md).
CMD=(
  java -Duser.timezone=UTC -jar "$JAR"
  -p "$POPULATION"
  -s "$SEED"
  -cs "$CLINICIAN_SEED"
  -r "$SIM_DATE"
  -e "$SIM_DATE"
  -o false
  --generate.thread_pool_size=1
  "--exporter.baseDirectory=${OUTPUT_DIR}/"
  --exporter.fhir.export=true
  --exporter.csv.export=true
  "$STATE"
)
echo "Running: ${CMD[*]}"
"${CMD[@]}"

echo
echo "Done. Synthetic cohort written to ${OUTPUT_DIR}/. Never commit generated patient data."
