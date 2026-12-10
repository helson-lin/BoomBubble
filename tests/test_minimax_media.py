from boombuble.media.minimax import MiniMaxClient


async def test_h3_video_generation_uses_v2_protocol(monkeypatch):
    requests: list[tuple[str, str, dict | None]] = []
    responses = iter(
        [
            {"task_id": "task-h3"},
            {
                "task": {
                    "id": "task-h3",
                    "model": "MiniMax-H3",
                    "status": "succeeded",
                    "content": {"url": "https://cdn.example/h3.mp4"},
                }
            },
        ]
    )
    client = MiniMaxClient(api_key="test-key", poll_interval_sec=0)

    async def fake_request(method, path, *, json_body=None, params=None):
        requests.append((method, path, json_body))
        return next(responses)

    monkeypatch.setattr(client, "_request", fake_request)

    result = await client.generate_i2v(
        image_url="https://cdn.example/frame.png",
        prompt="镜头缓慢推进",
        duration=5,
        resolution="2K",
        model="MiniMax-H3",
    )

    assert result.video_url == "https://cdn.example/h3.mp4"
    assert requests == [
        (
            "POST",
            "/v2/video_generation",
            {
                "model": "MiniMax-H3",
                "content": [
                    {"type": "text", "text": "镜头缓慢推进"},
                    {
                        "type": "image_url",
                        "image_url": {"url": "https://cdn.example/frame.png"},
                        "role": "first_frame",
                    },
                ],
                "duration": 5,
                "resolution": "2K",
                "ratio": "adaptive",
            },
        ),
        ("GET", "/v2/query/video_generation/task-h3", None),
    ]
