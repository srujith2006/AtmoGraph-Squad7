"""Automated test suite validating test coverage threshold enforcement and Codecov gates.

Validates:
- pytest.ini enforces a minimum 85% test coverage threshold with --cov-fail-under=85.
- .codecov.yml defines project and patch status checks targeting >= 85%.
- .coveragerc configures branch coverage and source directories.
- src.main CLI entrypoint can be executed cleanly.
"""

from pathlib import Path
from unittest.mock import patch
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTEST_INI_PATH = REPO_ROOT / "pytest.ini"
CODECOV_YML_PATH = REPO_ROOT / ".codecov.yml"
COVERAGERC_PATH = REPO_ROOT / ".coveragerc"


@pytest.mark.unit
def test_pytest_ini_enforces_coverage_threshold():
    """Verify pytest.ini strictly configures pytest-cov with an 85% fail-under threshold."""
    assert PYTEST_INI_PATH.exists(), "pytest.ini is missing"
    content = PYTEST_INI_PATH.read_text(encoding="utf-8")

    assert "--cov=src" in content, "pytest.ini missing --cov=src"
    assert "--cov-fail-under=85" in content, "pytest.ini missing --cov-fail-under=85 threshold"
    assert "--cov-report=term-missing" in content
    assert "--cov-report=xml" in content


@pytest.mark.unit
def test_codecov_yaml_configuration():
    """Verify .codecov.yml specifies production status checks and 85% coverage targets."""
    assert CODECOV_YML_PATH.exists(), ".codecov.yml is missing"

    with open(CODECOV_YML_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    assert "coverage" in data
    assert "status" in data["coverage"]
    status = data["coverage"]["status"]

    # Project coverage gate
    assert "project" in status
    assert status["project"]["default"]["target"] == "85%"

    # Patch coverage gate
    assert "patch" in status
    assert status["patch"]["default"]["target"] == "85%"


@pytest.mark.unit
def test_coveragerc_configuration():
    """Verify .coveragerc configures branch coverage and exclusion patterns."""
    assert COVERAGERC_PATH.exists(), ".coveragerc is missing"
    content = COVERAGERC_PATH.read_text(encoding="utf-8")

    assert "branch = True" in content
    assert "source = src" in content
    assert "fail_under = 85" in content
    assert "pragma: no cover" in content


@pytest.mark.unit
def test_cli_main_entrypoint_mock():
    """Verify src.main.start executes uvicorn.run with loaded settings."""
    from src.main import start

    with patch("uvicorn.run") as mock_run:
        start()
        assert mock_run.called
        call_kwargs = mock_run.call_args[1]
        assert "host" in call_kwargs
        assert "port" in call_kwargs
