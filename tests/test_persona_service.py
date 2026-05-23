from src.services.persona_service import (
    apply_profile_redactions,
    compact_profile_context,
    default_profile,
    merge_profile_update,
    normalize_profile,
    profile_narrative_prompt,
    render_profile,
)


def test_merge_profile_update_into_target_categories():
    profile = default_profile(1, "Ca")
    update = {
        "basic_info": {"name": "Ca", "age": "24"},
        "background": {
            "industry": "AI",
            "role": "backend engineer",
            "seniority": "senior",
            "education": "self-taught",
        },
        "hobby": {
            "pets": ["has a corgi"],
            "entertainment": ["anime"],
            "activities": ["gym"],
        },
        "side_hustle": ["content creation"],
        "interests": ["system design", "AI"],
        "fun_facts": ["lived in Japan"],
    }

    merged = merge_profile_update(profile, update)

    assert merged["basic_info"] == {"name": "Ca", "age": "24"}
    assert merged["background"]["role"] == "backend engineer"
    assert merged["hobby"]["pets"] == ["has a corgi"]
    assert merged["side_hustle"] == ["content creation"]
    assert merged["interests"] == ["system design", "AI"]
    assert merged["fun_facts"] == ["lived in Japan"]


def test_merge_profile_update_respects_self_fields():
    profile = default_profile(1, "Ca")
    profile["basic_info"]["name"] = "Ca"
    profile["self_fields"] = ["basic_info.name"]

    merged = merge_profile_update(profile, {"basic_info": {"name": "Other"}})

    assert merged["basic_info"]["name"] == "Ca"


def test_merge_profile_update_removes_redacted_items():
    profile = default_profile(1, "Ca")
    profile["side_hustle"] = ["private movie streaming website", "retrolab.com.vn AI pipeline"]
    profile["fun_facts"] = ["Mentions a private movie streaming project"]

    merged = merge_profile_update(profile, {"remove": ["movie streaming"]})

    assert merged["side_hustle"] == ["retrolab.com.vn AI pipeline"]
    assert merged["fun_facts"] == []


def test_merge_profile_update_applies_tool_like_operations():
    profile = default_profile(1, "Ca")
    profile["background"]["role"] = "engineer"
    profile["side_hustle"] = ["private movie streaming website", "retrolab.com.vn AI pipeline"]
    profile["interests"] = ["AI"]

    merged = merge_profile_update(profile, {
        "operations": [
            {"op": "set", "path": "background.role", "value": "student"},
            {"op": "remove", "path": "side_hustle", "match": "movie streaming"},
            {"op": "add", "path": "interests", "value": "quant trading"},
            {"op": "clear", "path": "hobby.entertainment"},
            {"op": "set", "path": "user_id", "value": "999"},
        ]
    })

    assert merged["background"]["role"] == "student"
    assert merged["side_hustle"] == ["retrolab.com.vn AI pipeline"]
    assert merged["interests"] == ["AI", "quant trading"]
    assert merged["user_id"] == "1"


def test_merge_profile_update_operations_respect_self_fields():
    profile = default_profile(1, "Ca")
    profile["basic_info"]["name"] = "Ca"
    profile["self_fields"] = ["basic_info.name"]

    merged = merge_profile_update(profile, {
        "operations": [{"op": "set", "path": "basic_info.name", "value": "Other"}]
    })

    assert merged["basic_info"]["name"] == "Ca"


def test_apply_profile_redactions_removes_private_movie_context():
    profile = default_profile(1, "Ca")
    profile["side_hustle"] = ["movie streaming website with auto skip ads"]
    profile["fun_facts"] = ["Ca does not want the private movie site associated with them"]

    redacted = apply_profile_redactions(profile, "Quan trọng: không muốn trang phim riêng tư bị gắn với danh tính của em")

    assert redacted["side_hustle"] == []
    assert redacted["fun_facts"] == []


def test_compact_and_render_profile():
    profile = normalize_profile({
        "basic_info": {"name": "Ca"},
        "background": {"role": "backend engineer", "industry": "AI"},
        "interests": ["DevOps"],
        "fun_facts": ["has a corgi"],
    }, 1, "Ca")

    compact = compact_profile_context(profile)
    rendered = render_profile(profile)

    assert "backend engineer" in compact
    assert "DevOps" in compact
    assert "**Nền tảng & hướng quan tâm**" in rendered
    assert "- **Basic info:** Cậu có tên được ghi nhận là Ca." in rendered
    assert "- **Professional background:** Cậu hiện được hiểu là backend engineer, gắn nhiều với AI." in rendered
    assert "**Chủ đề hay thảo luận**\n- **Recurring topics:** DevOps." in rendered


def test_render_profile_does_not_show_none_strings_and_labels_background():
    profile = normalize_profile({
        "basic_info": {"name": "None"},
        "background": {
            "role": "None",
            "seniority": "None",
            "industry": "tài chính / chứng khoán",
            "education": "None",
        },
        "hobby": {"entertainment": ["None"]},
        "side_hustle": ["lophim.online streaming project"],
    }, 1, "Ca")

    rendered = render_profile(profile)

    assert "None" not in rendered
    assert "- **Professional background:** Cậu thường nói về hoặc đang gắn với tài chính / chứng khoán." in rendered
    assert "**Tech projects & side hustles**\n- **lophim.online:** streaming project." in rendered
    assert "**Sở thích & đời sống**" not in rendered


def test_normalize_repairs_project_hobbies_and_invalid_seniority():
    profile = normalize_profile({
        "background": {"seniority": "tài chính / chứng khoán", "industry": "tài chính / chứng khoán"},
        "hobby": {
            "entertainment": ["movie streaming (lophim.online project)", "anime"],
            "activities": ["retrolab.com.vn AI pipeline"],
        },
    }, 1, "Ca")

    assert profile["background"]["seniority"] is None
    assert profile["background"]["industry"] == "tài chính / chứng khoán"
    assert profile["hobby"]["entertainment"] == ["anime"]
    assert "movie streaming (lophim.online project)" in profile["side_hustle"]
    assert "retrolab.com.vn AI pipeline" in profile["side_hustle"]


def test_prompt_separates_built_projects_from_entertainment_hobbies():
    prompt = __import__("src.services.persona_service", fromlist=["profile_update_prompt"]).profile_update_prompt(
        default_profile(1, "Ca"),
        [{"message_id": "1", "timestamp": "21/05 10:00", "content": "lophim.online là project streaming tao build"}],
    )

    assert "put it in side_hustle, not hobby.entertainment" in prompt
    assert "operations[]" in prompt
    assert '"op":"set|add|remove|clear"' in prompt


def test_profile_narrative_prompt_asks_for_story_not_schema():
    profile = normalize_profile({
        "background": {"role": "student", "industry": "finance"},
        "side_hustle": ["retrolab.com.vn - AI pipeline project"],
        "interests": ["AI", "quant trading", "Discord bot development"],
    }, 1, "Ca")

    prompt = profile_narrative_prompt(profile)

    assert "Tell the story of the person" in prompt
    assert "Do not expose or mirror the database schema" in prompt
    assert "Merge related details" in prompt
    assert "Do not mention private/redaction preferences" in prompt
    assert "retrolab.com.vn" in prompt
