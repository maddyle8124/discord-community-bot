from src.services.ai_service import AiService


def test_render_grounded_summary_uses_stored_jump_urls(memory_store, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    service = AiService(memory_store)
    points = [
        {
            "kind": "decision",
            "point": "<@1000> wants channel summaries with citations.",
            "evidence_message_ids": ["100", "missing"],
            "formatting": [{"text": "channel summaries", "style": "bold"}],
        }
    ]
    message_map = {
        "100": {
            "author_id": 1000,
            "author_name": "Ca",
            "jump_url": "https://discord.com/channels/1/10/100",
        }
    }

    rendered = service.render_grounded_summary(points, message_map)

    assert "<@1000> wants **channel summaries** with citations." in rendered
    assert "**Quyết định**" in rendered
    assert "Nguồn:" in rendered
    assert "[[1]](https://discord.com/channels/1/10/100)" in rendered
    assert "missing" not in rendered
    assert "- " in rendered


def test_parse_json_from_markdown_fence(memory_store, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    service = AiService(memory_store)

    parsed = service._parse_json('```json\n[{"point":"x","evidence_message_ids":["1"]}]\n```')

    assert parsed == [{"point": "x", "evidence_message_ids": ["1"]}]


def test_render_grounded_summary_groups_kinds_and_drops_ungrounded_points(memory_store, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    service = AiService(memory_store)
    points = [
        {"kind": "recap", "point": "Generic unsupported point.", "evidence_message_ids": ["missing"]},
        {"kind": "action_item", "point": "Ca sẽ refine prompt summary.", "evidence_message_ids": ["200"]},
    ]
    message_map = {
        "200": {
            "author_id": 1000,
            "author_name": "Ca",
            "jump_url": "https://discord.com/channels/1/10/200",
        }
    }

    rendered = service.render_grounded_summary(points, message_map)

    assert "Generic unsupported point" not in rendered
    assert "**Việc cần làm**" in rendered
    assert "- Ca sẽ refine prompt summary. Nguồn: [[1]](https://discord.com/channels/1/10/200)" in rendered
