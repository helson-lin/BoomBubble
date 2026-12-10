from boombuble.agents.event_security import bounded_agent_payload, sanitize_agent_payload


def test_agent_event_payload_recursively_redacts_secrets_and_private_media():
    payload = sanitize_agent_payload(
        {
            "authorization": "Bearer private",
            "nested": {
                "api_key": "sk-secret",
                "preview": "data:image/png;base64,cHJpdmF0ZQ==",
                "url": "https://cdn.example/image.png?signature=secret#fragment",
            },
        }
    )

    assert payload["authorization"] == "[redacted]"
    assert payload["nested"]["api_key"] == "[redacted]"
    assert payload["nested"]["preview"] == "[redacted-data-url]"
    assert payload["nested"]["url"] == "https://cdn.example/image.png"


def test_agent_event_payload_has_a_hard_encoded_size_bound():
    payload = bounded_agent_payload({"items": ["x" * 3000 for _ in range(50)]})

    assert payload["truncated"] is True
    assert len(payload["summary"]) <= 16_001
