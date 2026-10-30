import copy
import uuid
from types import SimpleNamespace

import pytest

from boombuble.agents.react_agent import ReactAgentRuntime


@pytest.fixture(autouse=True)
def _advertise_named_models(configured_providers):
    """Every node here names tencent/hy-image-lite.

    Admission would otherwise reject the pair as an unknown model combination
    wherever that provider carries no credentials, masking the image-geometry
    rules these tests actually cover.
    """


class _Session:
    def __init__(self, job):
        self.job = job

    async def execute(self, *_args, **_kwargs):
        return SimpleNamespace(scalar_one_or_none=lambda: self.job)

    async def get(self, *_args, **_kwargs):
        return None

    async def commit(self):
        return None


def _runtime(message, nodes=None):
    job = SimpleNamespace(
        id=uuid.uuid4(),
        meta={
            "work_mode": "agent",
            "free_graph": {"nodes": copy.deepcopy(nodes or []), "edges": []},
        },
    )
    runtime = ReactAgentRuntime(
        job_id=job.id,
        version=1,
        trace_id="image-admission-review",
        product_brief={},
        conversation=[{"role": "user", "content": message}],
        job_meta=job.meta,
        session=_Session(job),
        llm_client=SimpleNamespace(provider="test", supports_multimodal=False),
    )
    return runtime, job


def _image():
    return {
        "id": "image",
        "kind": "gen_image",
        "title": "猫",
        "prompt": "一只猫",
        "model": "hy-image-lite",
        "modelProvider": "tencent",
        "aspectRatio": "9:16",
        "imageSize": "720x1280",
    }


async def _update(runtime, tool, fields):
    arguments = {"node_id": "image", **fields}
    if tool == "canvas_patch":
        arguments = {"update_nodes": [arguments]}
    output, _ = await runtime._execute(tool, arguments)
    return output


@pytest.mark.parametrize("tool", ["canvas_update_node", "canvas_patch"])
@pytest.mark.parametrize("fields", [{"aspect_ratio": "16:9"}, {"image_size": "1280x720"}])
async def test_unconfirmed_image_geometry_cannot_change_persisted_graph(tool, fields):
    original = _image()
    runtime, job = _runtime("把猫改成狗，其他不变", [original])

    output = await _update(runtime, tool, fields)

    assert output["error"] == "image_aspect_ratio_required"
    assert job.meta["free_graph"]["nodes"] == [original]


@pytest.mark.parametrize("tool", ["canvas_update_node", "canvas_patch"])
async def test_prompt_update_preserves_persisted_image_geometry(tool):
    runtime, job = _runtime("把猫改成狗，其他不变", [_image()])

    output = await _update(runtime, tool, {"prompt": "一只狗"})

    assert not output.get("error")
    node = job.meta["free_graph"]["nodes"][0]
    assert node["prompt"] == "一只狗"
    assert node["aspectRatio"] == "9:16"
    assert node["imageSize"] == "720x1280"
    assert node["model"] == "hy-image-lite"


@pytest.mark.parametrize("tool", ["canvas_update_node", "canvas_patch"])
async def test_confirmed_ratio_clears_persisted_conflicting_pixel_size(tool):
    runtime, job = _runtime("将图片改成 16:9", [_image()])

    output = await _update(runtime, tool, {"aspect_ratio": "4:3"})

    assert not output.get("error")
    node = job.meta["free_graph"]["nodes"][0]
    assert node["aspectRatio"] == "16:9"
    assert not node.get("imageSize")


@pytest.mark.parametrize("tool", ["canvas_update_node", "canvas_patch"])
async def test_character_update_cannot_persist_a_poster(tool):
    original = {**_image(), "referenceRole": "character"}
    runtime, job = _runtime("优化角色设定图，保留人物外形", [original])

    output = await _update(runtime, tool, {"title": "宣传海报", "prompt": "电影海报"})

    assert output["error"] == "character_sheet_required"
    assert job.meta["free_graph"]["nodes"] == [original]


@pytest.mark.parametrize("tool", ["canvas_update_node", "canvas_patch"])
async def test_character_update_retains_character_reference_role(tool):
    runtime, job = _runtime("优化角色设定图，保留人物外形", [_image()])

    output = await _update(runtime, tool, {"prompt": "猫的角色设定", "reference_role": "style"})

    assert not output.get("error")
    assert job.meta["free_graph"]["nodes"][0]["referenceRole"] == "character"


async def test_batch_create_then_update_cannot_override_confirmed_ratio():
    runtime, job = _runtime("生成一张 9:16 的猫图片")

    output, _ = await runtime._execute(
        "canvas_patch",
        {
            "create_nodes": [{"id": "image", "kind": "gen_image", "prompt": "猫"}],
            "update_nodes": [{"node_id": "image", "aspect_ratio": "16:9"}],
        },
    )

    assert not output.get("error")
    assert job.meta["free_graph"]["nodes"][0]["aspectRatio"] == "9:16"


async def test_rejected_batch_does_not_persist_earlier_valid_edits():
    nodes = [_image(), {"id": "note", "kind": "text", "content": "保留"}]
    runtime, job = _runtime("修改提示词，其他不变", nodes)

    output, _ = await runtime._execute(
        "canvas_patch",
        {
            "update_nodes": [
                {"node_id": "note", "content": "修改"},
                {"node_id": "image", "aspect_ratio": "16:9"},
            ],
        },
    )

    assert output["error"] == "image_aspect_ratio_required"
    assert job.meta["free_graph"]["nodes"] == nodes


@pytest.mark.parametrize("tool", ["canvas_add_node", "canvas_patch"])
async def test_create_with_existing_id_clears_persisted_conflicting_size(tool):
    runtime, job = _runtime("将图片改成 16:9", [_image()])
    node = {"id": "image", "kind": "gen_image", "prompt": "狗", "aspect_ratio": "16:9"}

    output, _ = await runtime._execute(
        tool, {"create_nodes": [node]} if tool == "canvas_patch" else node
    )

    assert not output.get("error")
    saved = job.meta["free_graph"]["nodes"][0]
    assert saved["aspectRatio"] == "16:9"
    assert not saved.get("imageSize")


@pytest.mark.parametrize("tool", ["canvas_add_node", "canvas_patch"])
async def test_create_with_existing_id_checks_inherited_character_content(tool):
    original = {**_image(), "title": "宣传海报"}
    runtime, job = _runtime("生成一张 9:16 角色设定图", [original])
    node = {"id": "image", "kind": "gen_image", "prompt": "猫的角色设定"}

    output, _ = await runtime._execute(
        tool, {"create_nodes": [node]} if tool == "canvas_patch" else node
    )

    assert output["error"] == "character_sheet_required"
    assert job.meta["free_graph"]["nodes"] == [original]
