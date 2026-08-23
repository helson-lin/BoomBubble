from pathlib import Path

from scripts.check_migration_chain import validate_migration_chain

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "release-gates.yml"
E2E_WORKFLOW = ROOT / ".github" / "workflows" / "dashboard-e2e.yml"
DASHBOARD_VITE_CONFIG = ROOT / "apps" / "dashboard" / "vite.config.ts"


def test_release_workflow_exposes_every_required_gate():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    e2e_workflow = E2E_WORKFLOW.read_text(encoding="utf-8")
    all_gates = workflow + e2e_workflow

    for job in (
        "backend:",
        "dashboard:",
        "contracts:",
        "agent-behavior:",
        "manual-canvas:",
        "real-worker-smoke:",
    ):
        assert job in all_gates
    for command in (
        "python -m ruff check .",
        "python -m pytest -q",
        "npm test -- --run",
        "npm run build",
        "npm run lint",
        "python scripts/check_migration_chain.py",
        "tests/test_openapi.py",
        "alembic upgrade head",
        "tests/test_real_worker_smoke.py",
        "tests/test_agent_behavior_eval.py",
        "python -m evals.agent_behavior.run",
        "evals/agent_behavior/baseline-v1.json",
        "--fail-on-regression",
        "npm run test:e2e",
    ):
        assert command in all_gates
    assert "if: failure()" in e2e_workflow
    assert "playwright-report" in e2e_workflow
    assert "test-results/e2e" in e2e_workflow
    assert "postgres:16-alpine" in workflow
    assert "redis:7-alpine" in workflow
    assert "agent-behavior-report" in workflow
    assert "if: always()" in workflow


def test_alembic_revisions_are_one_complete_linear_chain():
    head, count = validate_migration_chain()

    assert head == "020"
    assert count == 20


def test_dashboard_loads_repository_level_public_turnstile_key():
    config = DASHBOARD_VITE_CONFIG.read_text(encoding="utf-8")

    assert 'envDir: path.resolve(rootDir, "../..")' in config
