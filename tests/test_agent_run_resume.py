import uuid
from types import SimpleNamespace

from boombuble.agents import run_resume


class _SessionContext:
    def __init__(self, run):
        self.run = run

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def scalar(self, _statement):
        return self.run


class _Factory:
    def __init__(self, run):
        self.run = run

    def __call__(self):
        return _SessionContext(self.run)


async def test_resume_worker_skips_superseded_generation(monkeypatch):
    run = SimpleNamespace(
        status="superseded",
        resume_generation=3,
    )
    monkeypatch.setattr(run_resume, "get_session_factory", lambda: _Factory(run))

    result = await run_resume.resume_agent_run_from_checkpoint(uuid.uuid4(), 3)

    assert result == {"ok": True, "skipped": True}
