from types import SimpleNamespace

import pytest

from boombuble.orchestrator.canvas import CanvasService
from boombuble.orchestrator.canvas_ports import CanvasGraphValidationError


class _Result:
    def __init__(self, row):
        self.row = row

    def scalar_one_or_none(self):
        return self.row


class _Session:
    def __init__(self, job):
        self.job = job

    async def execute(self, *_args, **_kwargs):
        return _Result(self.job)

    async def commit(self):
        return None


def _job():
    return SimpleNamespace(
        id="job",
        meta={
            "work_mode": "free",
            "free_graph": {
                "nodes": [
                    {"id": "image", "kind": "gen_image"},
                    {"id": "video", "kind": "gen_video"},
                ],
                "edges": [{"id": "legacy", "from": "image", "to": "video"}],
            },
        },
    )


@pytest.mark.asyncio
async def test_legacy_endpoint_only_edges_are_read_with_inferred_ports():
    graph = await CanvasService(_Session(_job())).get_graph("job")

    assert graph["edges"] == [
        {
            "id": "legacy",
            "from": "image",
            "to": "video",
            "fromPort": "image",
            "toPort": "first_frame",
        }
    ]


@pytest.mark.asyncio
async def test_save_rejects_invalid_legacy_edge_instead_of_persisting_it():
    job = _job()
    job.meta["free_graph"]["edges"] = [
        {"id": "invalid", "from": "tts", "to": "image"}
    ]
    job.meta["free_graph"]["nodes"] = [
        {"id": "tts", "kind": "tts"},
        {"id": "image", "kind": "gen_image"},
    ]
    with pytest.raises(CanvasGraphValidationError):
        await CanvasService(_Session(job)).replace_graph(
            "job",
            job.meta["free_graph"]["nodes"],
            job.meta["free_graph"]["edges"],
        )
