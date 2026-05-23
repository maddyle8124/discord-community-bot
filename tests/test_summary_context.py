import json

import src.app.bot as bot

from src.app.bot import _strip_discord_markdown_from_summary_json


def test_strip_discord_markdown_from_previous_summary_blocks():
    summary_json = json.dumps([
        {
            "point": "Thảo luận về ****ngrok****, **Cloudflare Tunnel**, và `auth`.",
            "evidence_message_ids": ["1"],
            "formatting": [{"text": "ngrok", "style": "bold"}],
        }
    ])

    cleaned = json.loads(_strip_discord_markdown_from_summary_json(summary_json))

    assert cleaned == [
        {
            "point": "Thảo luận về ngrok, Cloudflare Tunnel, và auth.",
            "evidence_message_ids": ["1"],
        }
    ]


def test_strip_sources_and_links_from_legacy_rendered_summary():
    cleaned = _strip_discord_markdown_from_summary_json(
        "- [Ca](https://discord.com/users/1) bàn về **summary**. Sources: [1] [2] [3]"
    )

    assert cleaned == "Ca bàn về summary."


def test_previous_summary_context_respects_character_budget(monkeypatch):
    monkeypatch.setattr(bot, "SUMMARY_CONTEXT_MAX_CHARS", 260)
    blocks = [
        {
            "start_at": 300,
            "end_at": 400,
            "user_id": None,
            "summary_json": json.dumps([{"point": "newer " + "x" * 80, "evidence_message_ids": ["3"]}]),
            "evidence_message_ids": ["3"],
            "created_at": 1,
        },
        {
            "start_at": 200,
            "end_at": 300,
            "user_id": None,
            "summary_json": json.dumps([{"point": "older " + "y" * 80, "evidence_message_ids": ["2"]}]),
            "evidence_message_ids": ["2"],
            "created_at": 1,
        },
    ]

    context = json.loads(bot._format_summary_blocks_context(blocks))

    assert len(context["previous_summary_blocks"]) == 1
    assert "newer" in context["previous_summary_blocks"][0]["summary"]
