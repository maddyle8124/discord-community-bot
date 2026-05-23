import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DiscordMessageFormatter:
    """
    Renders model-provided plain text plus structured formatting intents into
    Discord Markdown. The model never owns raw Markdown links or mentions.
    """

    max_span_length: int = 80

    INLINE_STYLES = {
        "bold": ("**", "**"),
        "italic": ("*", "*"),
        "underline": ("__", "__"),
        "strikethrough": ("~~", "~~"),
        "spoiler": ("||", "||"),
    }
    BLOCK_STYLES = {
        "header1": "# ",
        "header2": "## ",
        "header3": "### ",
        "subtext": "-# ",
    }
    MARKDOWN_CHARS = "\\`*_~|>#[]()"

    def render(
        self,
        text: str,
        formatting: list[dict[str, Any]] | None = None,
        user_profile_links: dict[str, str] | None = None,
        allowed_links: dict[str, str] | None = None,
    ) -> str:
        user_profile_links = user_profile_links or {}
        allowed_links = allowed_links or {}
        formatting = formatting or []

        text = self.strip_discord_markdown(text)
        text, placeholders = self._protect_profile_links(text, user_profile_links)
        rendered = self.escape_markdown(text)

        for item in self._safe_formatting_items(formatting):
            rendered = self._apply_item(rendered, item, allowed_links)

        for placeholder, link in placeholders.items():
            rendered = rendered.replace(placeholder, link)

        return rendered

    def escape_markdown(self, text: str) -> str:
        return "".join(f"\\{char}" if char in self.MARKDOWN_CHARS else char for char in text)

    def render_source_links(self, urls: list[str]) -> str:
        return " ".join(f"[[{index}]]({url})" for index, url in enumerate(urls, start=1))

    def strip_discord_markdown(self, text: str) -> str:
        text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"\bSources?:\s*(?:\[\d+\]\s*)+$", "", text).strip()
        replacements = [
            (r"\*\*(.*?)\*\*", r"\1"),
            (r"__(.*?)__", r"\1"),
            (r"~~(.*?)~~", r"\1"),
            (r"\|\|(.*?)\|\|", r"\1"),
            (r"`([^`]*)`", r"\1"),
            (r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1"),
        ]
        for pattern, replacement in replacements:
            previous = None
            while previous != text:
                previous = text
                text = re.sub(pattern, replacement, text)
        text = re.sub(r"^\s*[-#]+\s*", "", text)
        return text.strip()

    def _protect_profile_links(self, text: str, user_profile_links: dict[str, str]) -> tuple[str, dict[str, str]]:
        placeholders = {}

        def replace(match):
            user_id = match.group(1)
            link = user_profile_links.get(user_id)
            if not link:
                return match.group(0)
            placeholder = f"\uE000USER{len(placeholders)}\uE001"
            placeholders[placeholder] = link
            return placeholder

        return re.sub(r"<@!?(\d+)>", replace, text), placeholders

    def _safe_formatting_items(self, formatting: list[dict[str, Any]]) -> list[dict[str, str]]:
        safe = []
        seen: set[tuple[str, str]] = set()
        allowed_styles = set(self.INLINE_STYLES) | set(self.BLOCK_STYLES) | {"code", "link", "bullet"}
        for item in formatting:
            text = str(item.get("text", "")).strip()
            style = str(item.get("style", "")).strip().lower()
            if not text or style not in allowed_styles:
                continue
            if len(text) > self.max_span_length:
                continue
            key = (text, style)
            if key in seen:
                continue
            seen.add(key)
            safe.append({
                "text": text,
                "style": style,
                "url_key": str(item.get("url_key", "")).strip(),
            })
        return safe

    def _apply_item(self, rendered: str, item: dict[str, str], allowed_links: dict[str, str]) -> str:
        escaped_target = self.escape_markdown(item["text"])
        if escaped_target not in rendered:
            return rendered

        style = item["style"]
        if style in self.INLINE_STYLES:
            before, after = self.INLINE_STYLES[style]
            return rendered.replace(escaped_target, f"{before}{escaped_target}{after}", 1)

        if style == "code":
            return rendered.replace(escaped_target, f"`{escaped_target}`", 1)

        if style == "link":
            url = allowed_links.get(item["url_key"])
            if not url:
                return rendered
            return rendered.replace(escaped_target, f"[{escaped_target}]({url})", 1)

        if style in self.BLOCK_STYLES and rendered == escaped_target:
            return f"{self.BLOCK_STYLES[style]}{rendered}"

        if style == "bullet" and rendered == escaped_target:
            return f"- {rendered}"

        return rendered
