import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


PROFILE_ARRAY_FIELDS = [
    ("hobby", "pets"),
    ("hobby", "entertainment"),
    ("hobby", "activities"),
    ("side_hustle",),
    ("interests",),
    ("fun_facts",),
]

PROFILE_SCALAR_FIELDS = [
    ("basic_info", "name"),
    ("basic_info", "age"),
    ("background", "industry"),
    ("background", "role"),
    ("background", "seniority"),
    ("background", "education"),
]

PROFILE_ALLOWED_PATHS = {
    ".".join(path): path
    for path in [*PROFILE_SCALAR_FIELDS, *PROFILE_ARRAY_FIELDS]
}

SENIORITY_VALUES = {"junior", "mid", "senior", "lead"}
EMPTY_STRINGS = {"", "none", "null", "n/a", "na", "unknown", "chưa có", "chua co", "không rõ", "khong ro"}
PROJECT_HINTS = {
    "project",
    "startup",
    "side hustle",
    "freelance",
    "client",
    "built",
    "build",
    "run",
    "website",
    "app",
    "pipeline",
    "platform",
    "product",
    "repo",
    "open-source",
}


def default_profile(user_id: int | str, display_name: str) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    return {
        "user_id": str(user_id),
        "display_name": display_name,
        "basic_info": {"name": None, "age": None},
        "background": {
            "industry": None,
            "role": None,
            "seniority": None,
            "education": None,
        },
        "hobby": {
            "pets": [],
            "entertainment": [],
            "activities": [],
        },
        "side_hustle": [],
        "interests": [],
        "fun_facts": [],
        "self_fields": [],
        "last_checkpoint_id": None,
        "last_updated": None,
        "opted_out": False,
        "created_at": now,
    }


def normalize_profile(profile: dict[str, Any] | None, user_id: int | str, display_name: str) -> dict[str, Any]:
    normalized = default_profile(user_id, display_name)
    if not profile:
        return normalized

    merged = _deep_merge(normalized, profile)
    merged["user_id"] = str(user_id)
    merged["display_name"] = display_name or merged.get("display_name") or str(user_id)
    return _clean_profile_values(merged)


def merge_profile_update(profile: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(profile)
    protected = set(merged.get("self_fields", []))
    _apply_profile_operations(merged, update.get("operations"), protected)
    _apply_profile_removals(merged, update.get("remove"))

    for path in PROFILE_SCALAR_FIELDS:
        value = _get_nested(update, path)
        value = _clean_scalar(value)
        if value is None:
            continue
        dotted = ".".join(path)
        if dotted in protected:
            continue
        if path == ("background", "seniority"):
            value = str(value).lower()
            if value not in SENIORITY_VALUES:
                continue
        _set_nested(merged, path, value)

    for path in PROFILE_ARRAY_FIELDS:
        values = _get_nested(update, path)
        if not values:
            continue
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, list):
            continue
        existing = _get_nested(merged, path) or []
        _set_nested(merged, path, _dedupe_strings([*existing, *values]))

    merged["last_updated"] = datetime.now(timezone.utc).isoformat()
    return _clean_profile_values(merged)


def apply_profile_redactions(profile: dict[str, Any], text: str) -> dict[str, Any]:
    redaction_terms = _extract_redaction_terms(text)
    if not redaction_terms:
        return profile

    updated = deepcopy(profile)
    for path in PROFILE_ARRAY_FIELDS:
        existing = _safe_list(_get_nested(updated, path))
        kept = [item for item in existing if not _matches_any_redaction(item, redaction_terms)]
        _set_nested(updated, path, kept)
    return _clean_profile_values(updated)


def compact_profile_context(profile: dict[str, Any]) -> str:
    if not profile or profile.get("opted_out"):
        return ""

    profile = _clean_profile_values(profile)
    name = profile.get("basic_info", {}).get("name") or profile.get("display_name")
    bg = profile.get("background", {})
    hobby = profile.get("hobby", {})
    parts = []

    background_bits = [bg.get("seniority"), bg.get("role"), bg.get("industry"), bg.get("education")]
    background = ", ".join(bit for bit in background_bits if bit)
    if background:
        parts.append(f"Background: {background}")

    hobby_bits = [
        *_safe_list(hobby.get("pets")),
        *_safe_list(hobby.get("entertainment")),
        *_safe_list(hobby.get("activities")),
    ]
    if hobby_bits:
        parts.append(f"Hobby: {', '.join(hobby_bits[:6])}")

    side_hustle = _safe_list(profile.get("side_hustle"))
    if side_hustle:
        parts.append(f"Side: {', '.join(side_hustle[:4])}")

    interests = _safe_list(profile.get("interests"))
    if interests:
        parts.append(f"Into: {', '.join(interests[:8])}")

    fun_facts = _safe_list(profile.get("fun_facts"))
    if fun_facts:
        parts.append(f"Fun: {', '.join(fun_facts[:3])}")

    if not parts:
        return ""
    return f"[User profile: {name} | " + " | ".join(parts) + "]"


def render_profile(profile: dict[str, Any]) -> str:
    if not profile:
        return "Chưa có profile."
    profile = _clean_profile_values(profile)
    if profile.get("opted_out"):
        return "User này đã opt out khỏi profile tracking."

    basic = profile.get("basic_info", {})
    bg = profile.get("background", {})
    hobby = profile.get("hobby", {})
    display_name = profile.get("display_name", profile.get("user_id"))

    lines = [f"**Profile: {display_name}**"]
    lines.append("Dựa trên những gì cậu đã nói trong server, đây là persona hiện tại tớ hiểu được:")

    sections = []
    sections.append(_render_profile_section("Nền tảng & hướng quan tâm", _render_background_digest(basic, bg)))
    sections.append(_render_profile_section("Tech projects & side hustles", _render_projects_digest(_safe_list(profile.get("side_hustle")))))
    sections.append(_render_profile_section("Sở thích & đời sống", _render_hobby_digest(hobby)))
    sections.append(_render_profile_section("Chủ đề hay thảo luận", _render_interests_digest(_safe_list(profile.get("interests")))))
    sections.append(_render_profile_section("Context thú vị", _render_fun_facts_digest(_safe_list(profile.get("fun_facts")))))

    rendered_sections = [section for section in sections if section]
    if rendered_sections:
        for section in rendered_sections:
            lines.extend(section)
    else:
        lines.append("Chưa có đủ thông tin rõ ràng để dựng profile.")

    if profile.get("last_updated"):
        lines.append(f"_Updated: {profile['last_updated']}_")
    return "\n".join(lines)


def profile_update_prompt(profile: dict[str, Any], messages: list[dict[str, Any]]) -> str:
    clean_profile = deepcopy(profile)
    clean_profile.pop("created_at", None)
    formatted_messages = "\n".join(
        f"[id={m['message_id']} time={m['timestamp']}] {m['content'][:300].replace(chr(10), ' ')}"
        for m in messages
    )
    return (
        "Update this Discord member persona profile from their own messages.\n"
        "Return ONLY a valid JSON object containing fields with clear evidence.\n"
        "Do not guess. Do not infer from weak hints. Empty update is {}.\n"
        "Schema fields allowed:\n"
        "- basic_info.name, basic_info.age\n"
        "- background.industry, background.role, background.seniority (junior|mid|senior|lead), background.education\n"
        "- hobby.pets[], hobby.entertainment[], hobby.activities[]\n"
        "- side_hustle[]\n"
        "- interests[] topics they actively discuss in this server\n"
        "- fun_facts[] catch-all interesting facts\n"
        "- remove[] redaction terms/items the user says should be removed, hidden, not associated with them, not mentioned, or corrected away\n\n"
        "Preferred tool-like edit contract:\n"
        "- For explicit user corrections, return operations[] instead of only appending fields.\n"
        "- operations[] items look like {\"op\":\"set|add|remove|clear\",\"path\":\"...\",\"value\":\"...\",\"match\":\"...\"}.\n"
        "- Allowed paths: basic_info.name, basic_info.age, background.industry, background.role, background.seniority, background.education, hobby.pets, hobby.entertainment, hobby.activities, side_hustle, interests, fun_facts.\n"
        "- Use set/replace for scalar corrections: {\"op\":\"set\",\"path\":\"background.role\",\"value\":\"student\"}.\n"
        "- Use add for new array facts: {\"op\":\"add\",\"path\":\"interests\",\"value\":\"quant trading\"}.\n"
        "- Use remove for specific outdated/private/wrong array items: {\"op\":\"remove\",\"path\":\"side_hustle\",\"match\":\"movie streaming\"}.\n"
        "- Use clear only when the user clearly says a whole field is wrong/should be empty.\n\n"
        "Field boundaries:\n"
        "- hobby.entertainment is ONLY media they consume/enjoy (movies, anime, games, music), not products they build.\n"
        "- hobby.activities is ONLY non-work activities they personally do.\n"
        "- side_hustle is for projects, products, startups, freelance work, content, open-source, or websites they build/run outside main work.\n"
        "- interests is for topics they discuss or learn about in the server, not necessarily jobs.\n"
        "- background.industry is the domain/industry (finance, AI, education, media, game dev).\n"
        "- background.role is their job/function (backend engineer, designer, student, founder).\n"
        "- background.seniority must be exactly one of junior, mid, senior, lead. If unsure, omit it.\n"
        "- Never output null/None strings. Omit unknown fields entirely.\n"
        "- If a streaming/movie website is something they built, put it in side_hustle, not hobby.entertainment.\n\n"
        "Manual correction/privacy rules:\n"
        "- If the user says something should not be mentioned, should not be tied to them, is private, is wrong, or should be removed, put the relevant phrase in remove[].\n"
        "- Also add operations[] remove edits for the most likely fields that already contain that item.\n"
        "- Do NOT preserve privacy instructions as fun_facts.\n"
        "- Do NOT add facts like 'does not want X associated with them'. That is a redaction instruction, not persona content.\n\n"
        "Current profile:\n"
        f"{json.dumps(clean_profile, ensure_ascii=False)}\n\n"
        "New messages:\n"
        f"{formatted_messages}"
    )


def profile_narrative_prompt(profile: dict[str, Any]) -> str:
    clean_profile = _clean_profile_values(profile)
    public_profile = deepcopy(clean_profile)
    for key in ("last_checkpoint_id", "created_at", "self_fields", "opted_out"):
        public_profile.pop(key, None)
    return (
        "Write a natural Discord profile summary about this community member, similar to a 'what I know about you' memory summary.\n"
        "Use Vietnamese by default, with natural phrasing and a calm Gemini-like structure.\n"
        "Return only the final Discord message. Do not return JSON.\n\n"
        "Style requirements:\n"
        "- Tell the story of the person. Do not expose or mirror the database schema.\n"
        "- Use thematic sections with bold headings.\n"
        "- Use concise bullets under each section. Each bullet should have a bold label followed by a full-sentence explanation.\n"
        "- Merge related details instead of listing every stored item separately.\n"
        "- Do not repeat boilerplate like 'this is a topic they discuss' on every bullet.\n"
        "- Do not mention fields that are empty, null, None, unknown, or weak.\n"
        "- Do not invent facts. Only use the supplied profile data.\n"
        "- Do not mention private/redaction preferences or say the user does not want something associated with them.\n"
        "- If information is thin, be honest and keep the profile short.\n"
        "- Avoid saying 'database', 'schema', 'field', or 'stored profile'.\n"
        "- Keep it under 1600 Discord characters.\n\n"
        "Suggested section style, only when relevant:\n"
        "**Professional Background & Direction**\n"
        "- **Software/AI projects:** ...\n"
        "**Tech Projects & Side Hustles**\n"
        "- **RetroLab:** ...\n"
        "**Interests & Learning**\n"
        "- **Finance and quant trading:** ...\n\n"
        "Cleaned profile data:\n"
        f"{json.dumps(public_profile, ensure_ascii=False)}"
    )


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _get_nested(data: dict[str, Any], path: tuple[str, ...]):
    current = data
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _set_nested(data: dict[str, Any], path: tuple[str, ...], value):
    current = data
    for key in path[:-1]:
        current = current.setdefault(key, {})
    current[path[-1]] = value


def _apply_profile_operations(profile: dict[str, Any], operations, protected: set[str]) -> None:
    if not isinstance(operations, list):
        return

    for operation in operations:
        if not isinstance(operation, dict):
            continue
        op = str(operation.get("op", "")).strip().lower()
        path_name = str(operation.get("path", "")).strip()
        path = PROFILE_ALLOWED_PATHS.get(path_name)
        if not path or path_name in protected:
            continue

        if op in {"set", "replace"}:
            _operation_set(profile, path, operation.get("value"))
        elif op == "add":
            _operation_add(profile, path, operation.get("value"))
        elif op == "remove":
            _operation_remove(profile, path, operation.get("match") or operation.get("value"))
        elif op == "clear":
            _operation_clear(profile, path)


def _operation_set(profile: dict[str, Any], path: tuple[str, ...], value) -> None:
    if path in PROFILE_ARRAY_FIELDS:
        values = value if isinstance(value, list) else [value]
        _set_nested(profile, path, _dedupe_strings(values))
        return

    clean = _clean_scalar(value)
    if path == ("background", "seniority") and clean:
        clean = clean.lower()
        if clean not in SENIORITY_VALUES:
            return
    _set_nested(profile, path, clean)


def _operation_add(profile: dict[str, Any], path: tuple[str, ...], value) -> None:
    if path not in PROFILE_ARRAY_FIELDS:
        _operation_set(profile, path, value)
        return
    values = value if isinstance(value, list) else [value]
    existing = _safe_list(_get_nested(profile, path))
    _set_nested(profile, path, _dedupe_strings([*existing, *values]))


def _operation_remove(profile: dict[str, Any], path: tuple[str, ...], match) -> None:
    if path in PROFILE_ARRAY_FIELDS:
        terms = _dedupe_strings(_redaction_variants(str(match)) if not isinstance(match, list) else [
            variant for item in match for variant in _redaction_variants(str(item))
        ])
        existing = _safe_list(_get_nested(profile, path))
        kept = [item for item in existing if not _matches_any_redaction(item, terms)]
        _set_nested(profile, path, kept)
        return

    current = _clean_scalar(_get_nested(profile, path))
    terms = _redaction_variants(str(match))
    if current and _matches_any_redaction(current, terms):
        _set_nested(profile, path, None)


def _operation_clear(profile: dict[str, Any], path: tuple[str, ...]) -> None:
    _set_nested(profile, path, [] if path in PROFILE_ARRAY_FIELDS else None)


def _apply_profile_removals(profile: dict[str, Any], removals) -> None:
    if not removals:
        return
    if isinstance(removals, str):
        removals = [removals]
    if not isinstance(removals, list):
        return

    terms = []
    for removal in removals:
        terms.extend(_redaction_variants(str(removal)))
    terms = _dedupe_strings(terms)
    if not terms:
        return

    for path in PROFILE_ARRAY_FIELDS:
        existing = _safe_list(_get_nested(profile, path))
        kept = [item for item in existing if not _matches_any_redaction(item, terms)]
        _set_nested(profile, path, kept)


def _dedupe_strings(values: list[Any]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean_scalar(value)
        if text is None:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _safe_list(value) -> list[str]:
    if isinstance(value, list):
        return [clean for item in value if (clean := _clean_scalar(item))]
    clean = _clean_scalar(value)
    if clean:
        return [clean]
    return []


def _extract_redaction_terms(text: str) -> list[str]:
    low = text.lower()
    redaction_markers = [
        "không muốn",
        "khong muon",
        "đừng",
        "dung",
        "don't",
        "do not",
        "not mention",
        "remove",
        "delete",
        "private",
        "riêng tư",
        "rieng tu",
        "không gắn",
        "khong gan",
        "not associate",
        "not tied",
    ]
    if not any(marker in low for marker in redaction_markers):
        return []

    terms = []
    for pattern in (
        r"\b[a-z0-9-]+(?:\.[a-z]{2,})+\b",
        r"(?:private|riêng tư|rieng tu)\s+([^.,;]+)",
        r"(?:not mention|remove|delete|đừng nhắc|dung nhac|không nhắc|khong nhac)\s+([^.,;]+)",
    ):
        terms.extend(match.strip() for match in re.findall(pattern, low, flags=re.IGNORECASE) if match.strip())

    if "movie" in low or "phim" in low or "streaming" in low:
        terms.extend(["movie", "phim", "streaming", "trang phim", "movie streaming", "private movie"])
    return _dedupe_strings([variant for term in terms for variant in _redaction_variants(term)])


def _redaction_variants(term: str) -> list[str]:
    clean = _clean_scalar(term)
    if not clean:
        return []
    variants = [clean]
    low = clean.lower()
    if "movie" in low or "phim" in low or "streaming" in low:
        variants.extend(["movie", "phim", "streaming", "movie streaming", "trang phim", "private movie"])
    domain = re.search(r"\b[a-z0-9-]+(?:\.[a-z]{2,})+\b", low)
    if domain:
        variants.append(domain.group(0))
    return variants


def _matches_any_redaction(value: str, terms: list[str]) -> bool:
    low = value.lower()
    return any(term.lower() in low for term in terms if term)


def _join_present(values: list[Any]) -> str:
    return ", ".join(clean for value in values if (clean := _clean_scalar(value)))


def _age_label(age) -> str:
    age = _clean_scalar(age)
    if not age:
        return ""
    return f"{age} tuổi" if str(age).isdigit() else str(age)


def _clean_scalar(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in EMPTY_STRINGS:
        return None
    return text


def _clean_profile_values(profile: dict[str, Any]) -> dict[str, Any]:
    cleaned = deepcopy(profile)
    for path in PROFILE_SCALAR_FIELDS:
        _set_nested(cleaned, path, _clean_scalar(_get_nested(cleaned, path)))
    for path in PROFILE_ARRAY_FIELDS:
        _set_nested(cleaned, path, _dedupe_strings(_get_nested(cleaned, path) or []))
    seniority = _clean_scalar(_get_nested(cleaned, ("background", "seniority")))
    if seniority and seniority.lower() not in SENIORITY_VALUES:
        _set_nested(cleaned, ("background", "seniority"), None)
    _move_project_hobbies_to_side_hustle(cleaned)
    return cleaned


def _move_project_hobbies_to_side_hustle(profile: dict[str, Any]) -> None:
    hobby = profile.get("hobby", {})
    side_hustle = _safe_list(profile.get("side_hustle"))
    for key in ("entertainment", "activities"):
        kept = []
        for item in _safe_list(hobby.get(key)):
            if _looks_like_project(item):
                side_hustle.append(item)
            else:
                kept.append(item)
        hobby[key] = _dedupe_strings(kept)
    profile["side_hustle"] = _dedupe_strings(side_hustle)


def _looks_like_project(value: str) -> bool:
    low = value.lower()
    has_domain = bool(re.search(r"\b[a-z0-9-]+\.[a-z]{2,}\b", low))
    return has_domain or any(hint in low for hint in PROJECT_HINTS)


def _render_profile_section(title: str, items: list[str | None]) -> list[str]:
    visible = [item for item in items if item]
    if not visible:
        return []
    return [f"**{title}**", *visible]


def _render_background_digest(basic: dict[str, Any], bg: dict[str, Any]) -> list[str | None]:
    name = _clean_scalar(basic.get("name"))
    age = _age_label(basic.get("age"))
    industry = _clean_scalar(bg.get("industry"))
    role = _clean_scalar(bg.get("role"))
    seniority = _clean_scalar(bg.get("seniority"))
    education = _clean_scalar(bg.get("education"))
    items = []

    if name or age:
        bits = []
        if name:
            bits.append(f"tên được ghi nhận là {name}")
        if age:
            bits.append(f"{age}")
        items.append(f"- **Basic info:** Cậu có {', '.join(bits)}.")

    if industry or role or seniority:
        role_bits = []
        if seniority and role:
            role_bits.append(f"{seniority} {role}")
        elif role:
            role_bits.append(role)
        if industry and role_bits:
            role_bits.append(f"gắn nhiều với {industry}")
            items.append(f"- **Professional background:** Cậu hiện được hiểu là {', '.join(role_bits)}.")
        elif industry:
            items.append(f"- **Professional background:** Cậu thường nói về hoặc đang gắn với {industry}.")
        else:
            items.append(f"- **Professional background:** Cậu hiện được hiểu là {', '.join(role_bits)}.")

    if education:
        items.append(f"- **Education:** {education}.")

    return items


def _render_projects_digest(projects: list[str]) -> list[str | None]:
    return [_project_item(project) for project in _dedupe_strings(projects)]


def _render_hobby_digest(hobby: dict[str, Any]) -> list[str | None]:
    items = []
    pets = _safe_list(hobby.get("pets"))
    entertainment = _safe_list(hobby.get("entertainment"))
    activities = _safe_list(hobby.get("activities"))
    if pets:
        items.append(f"- **Pets:** {_join_natural(pets)}.")
    if entertainment:
        items.append(f"- **Entertainment:** {_join_natural(entertainment)}.")
    if activities:
        items.append(f"- **Activities:** {_join_natural(activities)}.")
    return items


def _render_interests_digest(interests: list[str]) -> list[str | None]:
    interests = _dedupe_strings(interests)
    if not interests:
        return []
    primary = interests[:8]
    extra_count = len(interests) - len(primary)
    suffix = f", cùng {extra_count} topic khác" if extra_count > 0 else ""
    return [f"- **Recurring topics:** {_join_natural(primary)}{suffix}."]


def _render_fun_facts_digest(fun_facts: list[str]) -> list[str | None]:
    return [_fact_item(fact) for fact in _dedupe_strings(fun_facts)]


def _project_item(value: str) -> str | None:
    value = _clean_scalar(value)
    if not value:
        return None
    label = _guess_item_label(value)
    detail = _strip_redundant_label(value, label)
    if detail:
        return f"- **{label}:** {detail}."
    return f"- **{label}:** {value}."


def _fact_item(value: str) -> str | None:
    value = _clean_scalar(value)
    if not value:
        return None
    label = _guess_item_label(value)
    if label.lower() == value.lower():
        return f"- **{label}**"
    detail = _strip_redundant_label(value, label)
    return f"- **{label}:** {_sentence(detail) if detail else _sentence(value)}"


def _profile_item(label: str, value: Any, context: str = "") -> str | None:
    value = _clean_scalar(value)
    if not value:
        return None
    sentence = _sentence(value)
    suffix = f" {context}" if context else ""
    return f"- **{label}:** {sentence}{suffix}"


def _descriptive_item(value: Any, context: str = "") -> str | None:
    value = _clean_scalar(value)
    if not value:
        return None
    label = _guess_item_label(value)
    if label.lower() == value.lower():
        return f"- **{label}:** {context}" if context else f"- **{label}**"
    sentence = _sentence(value)
    suffix = f" {context}" if context else ""
    return f"- **{label}:** {sentence}{suffix}"


def _list_with_prefix(label: str, values: list[str], context: str = "") -> list[str]:
    return [_profile_item(label, value, context) for value in _dedupe_strings(values)]


def _guess_item_label(value: str) -> str:
    text = value.strip()
    before_colon = text.split(":", 1)[0].strip()
    if before_colon and before_colon != text and len(before_colon) <= 40:
        return before_colon

    domain = re.search(r"\b[a-zA-Z0-9-]+(?:\.[a-zA-Z]{2,})+\b", text)
    if domain:
        return domain.group(0)

    lower = text.lower()
    if lower.startswith("movie streaming website"):
        return "Movie streaming website"
    if lower.startswith("private movie streaming"):
        return "Private movie streaming project"

    for separator in (" with ", " that ", " using ", " for "):
        if separator in lower:
            idx = lower.index(separator)
            candidate = text[:idx].strip()
            if 3 <= len(candidate) <= 40:
                return candidate

    parenthetical = re.match(r"^(.+?)\s*\(", text)
    if parenthetical and len(parenthetical.group(1).strip()) <= 40:
        return parenthetical.group(1).strip()

    words = text.split()
    return " ".join(words[:4]).strip(".,") if words else "Note"


def _strip_redundant_label(value: str, label: str) -> str:
    detail = value.strip()
    if detail.lower().startswith(label.lower()):
        detail = detail[len(label):].strip(" :-")
    return detail.strip()


def _join_natural(values: list[str]) -> str:
    values = [value for value in values if value]
    if len(values) <= 1:
        return values[0] if values else ""
    if len(values) == 2:
        return f"{values[0]} và {values[1]}"
    return ", ".join(values[:-1]) + f", và {values[-1]}"


def _sentence(value: str) -> str:
    return value if value.endswith((".", "!", "?")) else f"{value}."
