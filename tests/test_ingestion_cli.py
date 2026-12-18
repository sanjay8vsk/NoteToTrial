"""The read-only summary command: python -m notetotrial.ingestion [FOLDER]."""

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from notetotrial.ingestion.__main__ import main

VALID = (
    "basic_bundle.json",
    "second_patient_bundle.json",
    "standalone_patient.json",
    "directory_batch.json",
)


def test_summary_of_valid_folder(
    fixture_copy: Callable[..., Path], capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main([str(fixture_copy(*VALID))])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "Files read:   4" in out
    assert "Resources:    12 (7 types)" in out
    assert "Patients:     3 (deceased: no 1, unknown 1, yes 1)" in out
    assert "Notes:        3 (status: current 1, superseded 2)" in out
    assert "info     entered_in_error" in out


def test_summary_never_prints_note_text_or_patient_details(
    fixture_copy: Callable[..., Path], capsys: pytest.CaptureFixture[str]
) -> None:
    main([str(fixture_copy(*VALID))])
    out = capsys.readouterr().out
    for private in ("fictional visit", "café", "FAKE-", "000-00-0000", "fixture-patient"):
        assert private not in out


def test_errors_give_exit_code_1(
    fixture_copy: Callable[..., Path], capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main([str(fixture_copy("malformed.json", "basic_bundle.json"))])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "error    invalid_json" in captured.out
    assert "1 error(s)" in captured.err


def test_missing_folder_gives_exit_code_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "missing")]) == 2
    assert "Not a folder" in capsys.readouterr().err


def test_runs_as_a_module(fixture_copy: Callable[..., Path]) -> None:
    folder = fixture_copy(*VALID)
    completed = subprocess.run(
        [sys.executable, "-m", "notetotrial.ingestion", str(folder)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "Notes:        3" in completed.stdout
