from src.services.discord_formatter import DiscordMessageFormatter


def test_formatter_applies_whitelisted_styles_and_escapes_raw_markdown():
    formatter = DiscordMessageFormatter()

    rendered = formatter.render(
        "Use summary 6h and **do not trust raw markdown**.",
        formatting=[
            {"text": "summary 6h", "style": "code"},
            {"text": "raw markdown", "style": "bold"},
        ],
    )

    assert "`summary 6h`" in rendered
    assert "**raw markdown**" in rendered
    assert "do not trust **raw markdown**" in rendered


def test_formatter_replaces_mentions_with_app_owned_mentions():
    formatter = DiscordMessageFormatter()

    rendered = formatter.render(
        "<@123> discussed the summary feature.",
        user_profile_links={"123": "<@123>"},
    )

    assert rendered == "<@123> discussed the summary feature."


def test_formatter_source_links_render_with_visible_brackets():
    formatter = DiscordMessageFormatter()

    rendered = formatter.render_source_links([
        "https://discord.com/channels/1/2/3",
        "https://discord.com/channels/1/2/4",
    ])

    assert rendered == "[[1]](https://discord.com/channels/1/2/3) [[2]](https://discord.com/channels/1/2/4)"


def test_formatter_strips_model_markdown_before_applying_intents():
    formatter = DiscordMessageFormatter()

    rendered = formatter.render(
        "Discussed ****ngrok**** and **Cloudflare Tunnel**.",
        formatting=[
            {"text": "ngrok", "style": "bold"},
            {"text": "Cloudflare Tunnel", "style": "bold"},
        ],
    )

    assert rendered == "Discussed **ngrok** and **Cloudflare Tunnel**."
    assert "****" not in rendered
