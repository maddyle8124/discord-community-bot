import src.app.bot as bot


class FakeChannel:
    def __init__(self, name, channel_id=1, parent=None, parent_id=None):
        self.name = name
        self.id = channel_id
        self.parent = parent
        self.parent_id = parent_id


def test_my_profile_command_aliases():
    assert bot._is_my_profile_request("my profile")
    assert bot._is_my_profile_request("profile của tớ")
    assert not bot._is_my_profile_request("profile @someone")


def test_help_command_aliases_and_content():
    assert bot._is_help_request("help")
    assert bot._is_help_request("help profile")
    assert bot._is_help_request("hướng dẫn")
    help_text = bot._help_text()

    assert "@Teckie my profile" in help_text
    assert "@Teckie update my profile <context>" in help_text
    assert "@Teckie summary 6h" in help_text


def test_help_subcommand_topics():
    assert bot._help_topic("help profile") == "profile"
    assert bot._help_topic("commands summary") == "summary"
    assert "Profile commands" in bot._help_text("profile")
    assert "Summary commands" in bot._help_text("summary")
    assert "Memory & privacy" in bot._help_text("memory")
    assert "Facts & timeline" in bot._help_text("timeline")
    assert "chưa có help topic" in bot._help_text("does-not-exist")


def test_manual_profile_update_command_extracts_description():
    content = "update my profile mình đang học finance và build RetroLab"

    assert bot._is_manual_profile_update_request(content)
    assert bot._profile_update_description(content) == "mình đang học finance và build RetroLab"


def test_bare_manual_profile_update_needs_context():
    assert bot._is_manual_profile_update_request("update my profile")
    assert bot._profile_update_description("update my profile") == ""


def test_profile_privacy_command_aliases():
    assert bot._is_profile_opt_out_request("profile opt out")
    assert bot._is_profile_opt_out_request("disable my profile")
    assert bot._is_profile_opt_out_request("delete my profile")
    assert bot._is_profile_opt_in_request("profile opt in")
    assert bot._is_profile_opt_in_request("enable my profile")
    assert not bot._is_profile_opt_in_request("my profile")


def test_memory_excluded_channel_by_name(monkeypatch):
    monkeypatch.setattr(bot, "MEMORY_EXCLUDE_CHANNELS_ENABLED", True)
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_NAMES", {"teckie-bro-sandbox"})
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_IDS", set())

    assert bot._is_memory_excluded_channel(FakeChannel("teckie-bro-sandbox"))
    assert not bot._is_memory_excluded_channel(FakeChannel("general"))


def test_memory_excluded_thread_by_parent_name(monkeypatch):
    monkeypatch.setattr(bot, "MEMORY_EXCLUDE_CHANNELS_ENABLED", True)
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_NAMES", {"teckie-bro-sandbox"})
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_IDS", set())

    parent = FakeChannel("teckie-bro-sandbox", channel_id=10)
    thread = FakeChannel("test-thread", channel_id=11, parent=parent, parent_id=10)

    assert bot._is_memory_excluded_channel(thread)


def test_memory_excluded_channel_disabled_by_flag(monkeypatch):
    monkeypatch.setattr(bot, "MEMORY_EXCLUDE_CHANNELS_ENABLED", False)
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_NAMES", {"teckie-bro-sandbox"})
    monkeypatch.setattr(bot, "MEMORY_EXCLUDED_CHANNEL_IDS", set())

    assert not bot._is_memory_excluded_channel(FakeChannel("teckie-bro-sandbox"))
