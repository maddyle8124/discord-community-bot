def test_channel_summary_state_defaults(memory_store):
    state = memory_store.get_channel_summary_state(1, 10)

    assert state == {
        "compacted_summary": "",
        "recent_messages": [],
        "last_processed_message_id": 0,
        "updated_at": 0,
    }


def test_save_and_get_channel_summary_state(memory_store):
    recent_messages = [
        {
            "guild_id": 1,
            "channel_id": 10,
            "message_id": "100",
            "author_id": 20,
            "author_name": "Maddy",
            "content": "Let's add grounded summaries.",
            "created_at": 123,
            "timestamp": "20/05 12:00",
            "jump_url": "https://discord.com/channels/1/10/100",
        }
    ]

    memory_store.save_channel_summary_state(
        guild_id=1,
        channel_id=10,
        compacted_summary='{"active_topics":[]}',
        recent_messages=recent_messages,
        last_processed_message_id=100,
    )

    state = memory_store.get_channel_summary_state(1, 10)
    assert state["compacted_summary"] == '{"active_topics":[]}'
    assert state["recent_messages"] == recent_messages
    assert state["last_processed_message_id"] == 100
    assert state["updated_at"] > 0


def test_save_and_get_channel_message_map(memory_store):
    messages = [
        {
            "guild_id": 1,
            "channel_id": 10,
            "parent_channel_id": 10,
            "thread_id": None,
            "thread_name": "",
            "message_id": "100",
            "author_id": 20,
            "author_name": "Maddy",
            "content": "Ground this point.",
            "created_at": 123,
            "jump_url": "https://discord.com/channels/1/10/100",
            "reference_message_id": None,
        },
        {
            "guild_id": 1,
            "channel_id": 11,
            "parent_channel_id": 10,
            "thread_id": 11,
            "thread_name": "Design thread",
            "message_id": "101",
            "author_id": 21,
            "author_name": "Cath",
            "content": "Thread context matters too.",
            "created_at": 124,
            "jump_url": "https://discord.com/channels/1/11/101",
            "reference_message_id": "100",
        },
    ]

    memory_store.save_channel_messages(messages)
    loaded = memory_store.get_channel_message_map(1, ["100", "101", "999"])

    assert set(loaded) == {"100", "101"}
    assert loaded["100"]["jump_url"] == "https://discord.com/channels/1/10/100"
    assert loaded["101"]["thread_id"] == 11
    assert loaded["101"]["reference_message_id"] == "100"


def test_save_and_get_channel_summary_blocks(memory_store):
    memory_store.save_channel_summary_block(
        guild_id=1,
        channel_id=10,
        start_at=100,
        end_at=200,
        user_id=None,
        summary_json='[{"point":"General channel summary","evidence_message_ids":["100"]}]',
        evidence_message_ids=["100"],
    )
    memory_store.save_channel_summary_block(
        guild_id=1,
        channel_id=10,
        start_at=150,
        end_at=250,
        user_id=42,
        summary_json='[{"point":"User summary","evidence_message_ids":["101"]}]',
        evidence_message_ids=["101"],
    )

    general_blocks = memory_store.get_channel_summary_blocks(1, 10, 90, 210)
    user_blocks = memory_store.get_channel_summary_blocks(1, 10, 90, 260, user_id=42)

    assert len(general_blocks) == 1
    assert general_blocks[0]["user_id"] is None
    assert general_blocks[0]["evidence_message_ids"] == ["100"]
    assert len(user_blocks) == 2
    assert {block["user_id"] for block in user_blocks} == {None, 42}
