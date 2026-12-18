"""Print a summary of a FHIR folder load. Read-only: nothing is written anywhere.

    python -m notetotrial.ingestion [FOLDER]

FOLDER defaults to data/raw/synthea/fhir. The output shows counts and issue codes only, never
note text or patient details.

Exit status: 0 = loaded without errors, 1 = loaded with errors, 2 = FOLDER is not a folder.
"""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence

from notetotrial.ingestion.fhir_loader import LoadResult, load_fhir_directory
from notetotrial.ingestion.issues import SEVERITY, Severity

DEFAULT_FOLDER = "data/raw/synthea/fhir"


def _counts(counter: Counter) -> str:
    return ", ".join(f"{key} {count}" for key, count in sorted(counter.items())) or "none"


def format_summary(result: LoadResult) -> str:
    deceased = Counter(
        {True: "yes", False: "no", None: "unknown"}[p.deceased] for p in result.patients
    )
    statuses = Counter(note.status or "unknown" for note in result.notes)
    lines = [
        f"Files read:   {result.files_read}",
        f"Resources:    {sum(result.resources_seen.values())} ({len(result.resources_seen)} types)",
        f"Patients:     {len(result.patients)} (deceased: {_counts(deceased)})",
        f"Notes:        {len(result.notes)} (status: {_counts(statuses)})",
        f"Issues:       {len(result.issues)}",
    ]
    for code, count in result.issue_counts().items():
        lines.append(f"  {SEVERITY[code].value:<8} {code.value:<26} {count}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m notetotrial.ingestion",
        description="Load a folder of FHIR R4 JSON files read-only and print a summary.",
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=DEFAULT_FOLDER,
        help=f"folder with FHIR JSON files (default: {DEFAULT_FOLDER})",
    )
    args = parser.parse_args(argv)

    try:
        result = load_fhir_directory(args.folder)
    except NotADirectoryError:
        print(f"Not a folder: {args.folder}", file=sys.stderr)
        return 2

    print(f"FHIR load summary for {args.folder} (read-only)")
    print(format_summary(result))
    if result.has_errors:
        errors = sum(1 for issue in result.issues if issue.severity is Severity.ERROR)
        print(f"\n{errors} error(s): some data could not be loaded.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
