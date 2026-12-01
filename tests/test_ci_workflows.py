"""Automated test suite validating GitHub Actions CI/CD workflows and matrix definitions.

Validates:
- .github/workflows/ci.yml structure, trigger events, matrix configurations, and services.
- .github/workflows/lint.yml code quality, flake8/black checks, and frontend lint steps.
"""

from pathlib import Path
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CI_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "ci.yml"
LINT_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "lint.yml"


@pytest.mark.unit
def test_ci_workflow_existence_and_triggers():
    """Verify ci.yml exists and defines correct push/pull_request triggers for core branches."""
    assert CI_WORKFLOW_PATH.exists(), ".github/workflows/ci.yml does not exist"

    with open(CI_WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow = yaml.safe_load(f)

    assert "name" in workflow
    triggers = workflow.get("on") or workflow.get(True)
    assert triggers is not None, "No triggers defined in workflow"
    assert "push" in triggers
    assert "pull_request" in triggers

    # Verify branches
    push_branches = triggers["push"]["branches"]
    assert "main" in push_branches
    assert "Samarth---ITD" in push_branches

    pr_branches = triggers["pull_request"]["branches"]
    assert "main" in pr_branches
    assert "Samarth---ITD" in pr_branches


@pytest.mark.unit
def test_ci_workflow_matrix_and_services():
    """Verify backend-test-matrix defines python matrix and Neo4j service container."""
    with open(CI_WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow = yaml.safe_load(f)

    jobs = workflow.get("jobs", {})
    assert "backend-test-matrix" in jobs
    matrix_job = jobs["backend-test-matrix"]

    # Matrix strategy
    strategy = matrix_job.get("strategy", {})
    assert "matrix" in strategy
    python_versions = strategy["matrix"].get("python-version", [])
    assert "3.11" in python_versions
    assert "3.12" in python_versions

    # Neo4j service container
    services = matrix_job.get("services", {})
    assert "neo4j" in services
    neo4j_service = services["neo4j"]
    assert "neo4j:5.15" in neo4j_service["image"]
    assert 7474 in [int(str(p).split(":")[0]) for p in neo4j_service["ports"]]
    assert 7687 in [int(str(p).split(":")[0]) for p in neo4j_service["ports"]]
    assert "--health-cmd" in neo4j_service.get("options", "")

    # Steps check
    steps = matrix_job.get("steps", [])
    step_runs = [s.get("run", "") for s in steps]
    assert any("pytest" in r and "--cov" in r for r in step_runs)


@pytest.mark.unit
def test_ci_workflow_frontend_and_docker_jobs():
    """Verify frontend build and docker validation jobs exist in ci.yml."""
    with open(CI_WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow = yaml.safe_load(f)

    jobs = workflow.get("jobs", {})
    assert "frontend-build" in jobs
    frontend_job = jobs["frontend-build"]
    frontend_steps = [s.get("run", "") for s in frontend_job.get("steps", [])]
    assert any("npm run build" in r for r in frontend_steps)

    assert "docker-validate" in jobs
    docker_job = jobs["docker-validate"]
    docker_steps = [s.get("run", "") for s in docker_job.get("steps", [])]
    assert any("docker compose config" in r for r in docker_steps)


@pytest.mark.unit
def test_lint_workflow_structure():
    """Verify lint.yml defines python and frontend lint jobs."""
    assert LINT_WORKFLOW_PATH.exists(), ".github/workflows/lint.yml does not exist"

    with open(LINT_WORKFLOW_PATH, "r", encoding="utf-8") as f:
        workflow = yaml.safe_load(f)

    assert "name" in workflow
    jobs = workflow.get("jobs", {})
    assert "python-lint" in jobs
    assert "frontend-lint" in jobs

    # Python lint steps
    python_steps = [s.get("run", "") for s in jobs["python-lint"].get("steps", [])]
    assert any("flake8" in r for r in python_steps)
