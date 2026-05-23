"""
Loads bot_config.yaml from the project root.
Falls back to safe defaults if the file is missing.
"""
import os
from typing import Any

_config: dict[str, Any] | None = None

def _load() -> dict[str, Any]:
    config_path = os.path.join(os.path.dirname(__file__), "../../../bot_config.yaml")
    config_path = os.path.abspath(config_path)
    if not os.path.exists(config_path):
        return {}
    try:
        import yaml
        with open(config_path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"[config] failed to load bot_config.yaml: {e}")
        return {}

def get_config() -> dict[str, Any]:
    global _config
    if _config is None:
        _config = _load()
    return _config

def bot_name() -> str:
    return get_config().get("bot", {}).get("name") or os.getenv("BOT_NAME", "CommunityBot")

def community_name() -> str:
    return get_config().get("bot", {}).get("community") or os.getenv("COMMUNITY_NAME", "our community")

def bot_author() -> str:
    return get_config().get("bot", {}).get("author") or os.getenv("BOT_AUTHOR", "the team")

def persona_description() -> str:
    return (get_config().get("persona", {}).get("description") or "").strip()

def persona_language() -> str:
    return get_config().get("persona", {}).get("language") or "auto"

def feature_enabled(name: str) -> bool:
    return get_config().get("features", {}).get(name, True)
