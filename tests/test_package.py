"""Smoke tests for the project foundation.

These check the development environment rather than any feature: that the
package is installed in the active virtual environment and that every
subpackage imports. If they fail, the usual cause is a virtual environment
that isn't activated, or a package that wasn't installed with
``python -m pip install -e ".[dev]"``.
"""

from importlib import import_module
from importlib.metadata import version

import pytest

import notetotrial

SUBPACKAGES = [
    "models",
    "ingestion",
    "nlp",
    "normalization",
    "trials",
    "eligibility",
    "graph",
    "api",
]


def test_installed_version_matches_source() -> None:
    """The installed package reports the version written in ``notetotrial/__init__.py``.

    A mismatch means the install is stale: rerun the pip install command.
    """
    assert version("notetotrial") == notetotrial.__version__


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    """Every planned subpackage exists and imports without errors."""
    import_module(f"notetotrial.{name}")
