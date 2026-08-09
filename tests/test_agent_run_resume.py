import inspect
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


def test_resume_uses_agent_run_snapshot_without_following_current_binding():
    source = inspect.getsource(run_resume.resume_agent_run_from_checkpoint)

    assert "claimed_skill_snapshot" in source
    assert "run.skill_snapshot" in source
    assert "ConversationSkillBinding" not in source
    assert "CreativeSkillVersion" not in source
