import discord
import os
import json
import re
from typing import Any
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv

UTC7 = timezone(timedelta(hours=7))
LOG_PATH = os.path.join(os.path.dirname(__file__), "../../logs/memory.md")
BOT_NAME = os.getenv("BOT_NAME", "CommunityBot")
SUMMARY_USAGE = (
    f"Usage: `@{BOT_NAME} summary 6h`, `@{BOT_NAME} summary today`, "
    f"`@{BOT_NAME} summary @user`, or `@{BOT_NAME} summary @user 12h`."
)

from src.services.ai_service import AiService
from src.services.discord_formatter import DiscordMessageFormatter
from src.services.persona_service import (
    apply_profile_redactions,
    default_profile,
    merge_profile_update,
    normalize_profile,
)

load_dotenv()

def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError:
        print(f"[config] invalid int for {name}={value!r}; using {default}")
        return default

def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}

def _env_csv(name: str, default: str = "") -> set[str]:
    value = os.getenv(name, default)
    return {item.strip().lower() for item in value.split(",") if item.strip()}

TOKEN = os.getenv("DISCORD_TOKEN")
SUMMARY_DEFAULT_USER_HOURS = _env_int("SUMMARY_DEFAULT_USER_HOURS", 24)
SUMMARY_MAX_HOURS = _env_int("SUMMARY_MAX_HOURS", 168)
SUMMARY_MAX_MESSAGES = _env_int("SUMMARY_MAX_MESSAGES", 300)
SUMMARY_MAX_CHARS = _env_int("SUMMARY_MAX_CHARS", 24000)
SUMMARY_CONTEXT_LOOKBACK_DAYS = _env_int("SUMMARY_CONTEXT_LOOKBACK_DAYS", 7)
SUMMARY_CONTEXT_BLOCK_LIMIT = _env_int("SUMMARY_CONTEXT_BLOCK_LIMIT", 5)
SUMMARY_CONTEXT_MAX_CHARS = _env_int("SUMMARY_CONTEXT_MAX_CHARS", 4000)
PROFILE_REFRESH_BATCH_SIZE = _env_int("PROFILE_REFRESH_BATCH_SIZE", 100)
PROFILE_INITIAL_LOOKBACK_MESSAGES = _env_int("PROFILE_INITIAL_LOOKBACK_MESSAGES", 500)
PROFILE_MESSAGE_MAX_CHARS = _env_int("PROFILE_MESSAGE_MAX_CHARS", 300)
MEMORY_EXCLUDE_CHANNELS_ENABLED = _env_bool("MEMORY_EXCLUDE_CHANNELS_ENABLED", False)
MEMORY_EXCLUDED_CHANNEL_NAMES = _env_csv("MEMORY_EXCLUDED_CHANNEL_NAMES", "teckie-bro-sandbox")
MEMORY_EXCLUDED_CHANNEL_IDS = _env_csv("MEMORY_EXCLUDED_CHANNEL_IDS", "")
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
client = discord.Client(intents=intents)

def _create_memory_store():
    backend = os.getenv("MEMORY_BACKEND", "supabase").lower()
    if backend == "supabase" and os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_KEY"):
        from src.memory.supabase_memory_store import SupabaseMemoryStore
        return SupabaseMemoryStore()

    if backend == "supabase":
        print("[config] Supabase env missing; falling back to SQLite memory.db")
    from src.memory.sqlite_memory_store import SqliteMemoryStore
    return SqliteMemoryStore()

memory_store = _create_memory_store()
ai_service = AiService(memory_store)
discord_formatter = DiscordMessageFormatter()

# guild_id → {name_lower: user_id}
member_cache: dict[int, dict[str, int]] = {}
# guild_id → {user_id: display_name}
member_names: dict[int, dict[int, str]] = {}

@client.event
async def on_ready():
    print(f"Logged in as {client.user} id={client.user.id} mention=<@{client.user.id}>")
    for guild in client.guilds:
        await _build_member_cache(guild)
    print(f"{BOT_NAME} is online.")

@client.event
async def on_member_join(member):
    _cache_member(member)

@client.event
async def on_member_update(before, after):
    _cache_member(after)

def _cache_member(member):
    import re as _re
    gid = member.guild.id
    if gid not in member_cache:
        member_cache[gid] = {}
        member_names[gid] = {}
    for name in [member.display_name, member.name]:
        clean = _re.sub(r'[^\w\s]', '', name).strip().lower()
        member_cache[gid][name.lower()] = member.id
        if clean:
            member_cache[gid][clean] = member.id
    member_names[gid][member.id] = member.display_name

async def _build_member_cache(guild):
    member_cache[guild.id] = {}
    member_names[guild.id] = {}
    async for member in guild.fetch_members(limit=None):
        _cache_member(member)
    print(f"Cached {len(member_cache[guild.id])} members for {guild.name}")

@client.event
async def on_error(event, *args, **kwargs):
    import traceback
    print(f"Error in {event}:")
    traceback.print_exc()

@client.event
async def on_message(message):
    if message.author == client.user:
        return
    if not message.guild:
        return
    if client.user not in message.mentions:
        if message.mentions:
            mention_ids = ", ".join(f"{u}={u.id}" for u in message.mentions)
            print(
                f"[ignored mention] expected=<@{client.user.id}> "
                f"got=[{mention_ids}] content={message.content[:120]!r}"
            )
        return
    print(f"[{message.guild.name}] {message.author}: {message.content}")

    content = message.content \
        .replace(f'<@{client.user.id}>', '') \
        .replace(f'<@!{client.user.id}>', '') \
        .strip()

    if not content:
        return

    first_word = content.split()[0].lower()
    rest = content[len(first_word):].strip()

    guild_id = message.guild.id
    user_id = message.author.id
    memory_excluded_channel = _is_memory_excluded_channel(message.channel)

    if _is_help_request(content):
        await _send_chunks(message.channel, _help_text(_help_topic(content)))

    elif _is_profile_opt_out_request(content):
        reply = _opt_out_own_profile(message)
        await message.channel.send(reply)

    elif _is_profile_opt_in_request(content):
        reply = _opt_in_own_profile(message)
        await message.channel.send(reply)

    elif _is_manual_profile_update_request(content):
        reply = await _update_own_profile_from_description(message, _profile_update_description(content))
        await _send_chunks(message.channel, reply)

    elif _is_my_profile_request(content):
        reply = await _refresh_own_profile(message)
        await _send_chunks(message.channel, reply)

    elif first_word == 'profile':
        reply = await _handle_profile_command(message)
        await _send_chunks(message.channel, reply)

    elif _is_profile_refresh_request(content):
        reply = await _refresh_own_profile(message)
        await _send_chunks(message.channel, reply)

    elif first_word == 'timeline':
        args_parts = rest.split()
        msgs = []
        async for msg in message.channel.history(limit=500):
            if msg.id == message.id:
                continue
            local_dt = msg.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7)
            msgs.append({
                "author": msg.author.display_name,
                "content": msg.content,
                "timestamp": local_dt.strftime("%d/%m %H:%M"),
                "date": local_dt.strftime("%d/%m"),
                "time": local_dt.strftime("%H:%M")
            })
        msgs.reverse()

        # @BOT_NAME timeline DD/MM HH:MM HH:MM → deep dive specific date + time
        if len(args_parts) == 3 and "/" in args_parts[0] and ":" in args_parts[1] and ":" in args_parts[2]:
            date, start, end = args_parts[0], args_parts[1], args_parts[2]
            filtered = [m for m in msgs if m["date"] == date and start <= m["time"] <= end]
            if not filtered:
                await message.channel.send(f"Không có message nào ngày {date} từ {start} đến {end}.")
            else:
                reply = await ai_service.deep_dive(filtered, f"{date} {start}", f"{date} {end}")
                await message.channel.send(reply)

        # @BOT_NAME timeline HH:MM HH:MM → deep dive today by time
        elif len(args_parts) == 2 and ":" in args_parts[0] and ":" in args_parts[1]:
            start, end = args_parts[0], args_parts[1]
            today = message.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7).strftime("%d/%m")
            filtered = [m for m in msgs if m["date"] == today and start <= m["time"] <= end]
            if not filtered:
                await message.channel.send(f"Không có message nào hôm nay từ {start} đến {end}.")
            else:
                reply = await ai_service.deep_dive(filtered, start, end)
                await message.channel.send(reply)

        elif args_parts:
            await message.channel.send(f"Format: `@{BOT_NAME} timeline` hoặc `@{BOT_NAME} timeline 15/05 10:30 11:00`")

        else:
            reply = await ai_service.timeline(msgs)
            await message.channel.send(reply)

    elif first_word == 'summary':
        if memory_excluded_channel:
            await message.channel.send("Channel này đang bị loại khỏi memory/summary.")
            return
        ai_service.rate_limiter.check(user_id)
        reply = await _summarize_current_chat(message, rest)
        await _send_chunks(message.channel, reply)

    elif first_word == 'facts':
        other_mentions = [u for u in message.mentions if u != client.user and not u.bot]
        target = other_mentions[0] if other_mentions else message.author
        facts = memory_store.get_facts(guild_id, target.id)
        if not facts:
            await message.channel.send(f"Chưa biết gì về {target.display_name} hết.")
        else:
            header = f"**{target.display_name}**\n"
            items = [f"• {f}" for f in facts.values()]
            chunk, chunks = header, []
            for item in items:
                if len(chunk) + len(item) + 1 > 1900:
                    chunks.append(chunk)
                    chunk = item + "\n"
                else:
                    chunk += item + "\n"
            chunks.append(chunk)
            for c in chunks:
                await message.channel.send(c)

    elif first_word == 'reset':
        ai_service.reset_user(guild_id, user_id)
        await message.channel.send("Xong. Quên hết rồi.")
        _log_reset(message.guild.name, str(message.author))

    else:
        # resolve @mentions OR names found in text via member cache
        other_mentions = [u for u in message.mentions if u != client.user and not u.bot]
        if not other_mentions:
            other_mentions = _resolve_names_from_text(content, guild_id)

        if other_mentions and not memory_excluded_channel:
            mentioned = [{"id": u.id, "name": u.display_name} for u in other_mentions]
            facts_by_user = await ai_service.extract_facts_for_mentioned(content, mentioned)
            for uid, facts in facts_by_user.items():
                if not facts:
                    continue
                existing = memory_store.get_facts(guild_id, uid)
                updated = dict(existing)
                for fact in facts:
                    sig = ai_service._fact_signature(fact)
                    updated[sig] = fact
                memory_store.save_facts(guild_id, uid, updated)
                target = next((u for u in other_mentions if u.id == uid), None)
                target_name = target.display_name if target else str(uid)
                _log_facts(message.guild.name, str(message.author), content, facts, about=target_name)

        mentioned = [{"id": u.id, "name": u.display_name} for u in other_mentions]
        reply, saved_facts = await ai_service.ask(
            guild_id, user_id, content,
            mentioned=mentioned,
            sender_name=message.author.display_name,
            persist_memory=not memory_excluded_channel,
        )
        if reply and reply.strip():
            await message.channel.send(reply)
        if saved_facts:
            _log_facts(message.guild.name, str(message.author), content, saved_facts)


def _resolve_names_from_text(text: str, guild_id: int) -> list:
    cache = member_cache.get(guild_id, {})
    names_map = member_names.get(guild_id, {})
    found: dict[int, object] = {}
    text_lower = text.lower()
    for name, uid in cache.items():
        if len(name) >= 2 and name in text_lower:
            if uid not in found:
                found[uid] = type("M", (), {"id": uid, "display_name": names_map.get(uid, name), "bot": False})()
    return list(found.values())

def _is_help_request(content: str) -> bool:
    low = content.lower().strip()
    return (
        low in {"help", "commands", "command", "hướng dẫn", "huong dan", "trợ giúp", "tro giup"}
        or low.startswith("help ")
        or low.startswith("commands ")
        or low.startswith("hướng dẫn ")
        or low.startswith("huong dan ")
    )

def _help_topic(content: str) -> str:
    low = content.lower().strip()
    for prefix in ("help", "commands", "command", "hướng dẫn", "huong dan", "trợ giúp", "tro giup"):
        if low == prefix:
            return ""
        if low.startswith(prefix + " "):
            return low[len(prefix):].strip()
    return ""

def _help_text(topic: str = "") -> str:
    topic = topic.lower().strip()
    if topic in {"profile", "profiles", "persona"}:
        return _help_profile_text()
    if topic in {"summary", "summaries", "summarize"}:
        return _help_summary_text()
    if topic in {"chat", "ask"}:
        return _help_chat_text()
    if topic in {"memory", "privacy", "opt", "optout", "opt-out"}:
        return _help_memory_text()
    if topic in {"timeline", "facts", "other"}:
        return _help_other_text()
    if topic:
        return (
            f"Tớ chưa có help topic `{topic}`.\n"
            "Có: `profile`, `summary`, `chat`, `memory`, `timeline`."
        )
    return (
        f"**{BOT_NAME} commands**\n"
        f"- `@{BOT_NAME} help chat`: chat và mention user.\n"
        f"- `@{BOT_NAME} help profile`: profile/persona commands.\n"
        f"- `@{BOT_NAME} help summary`: summary commands.\n"
        f"- `@{BOT_NAME} help memory`: privacy, opt in/out, reset.\n"
        f"- `@{BOT_NAME} help timeline`: facts/timeline commands.\n\n"
        "**All commands**\n"
        f"- `@{BOT_NAME} <message>`\n"
        f"- `@{BOT_NAME} @user <message>`\n"
        f"- `@{BOT_NAME} my profile`\n"
        f"- `@{BOT_NAME} update my profile <context>`\n"
        f"- `@{BOT_NAME} profile @user`\n"
        f"- `@{BOT_NAME} profile opt out`\n"
        f"- `@{BOT_NAME} profile opt in`\n"
        f"- `@{BOT_NAME} summary 6h`\n"
        f"- `@{BOT_NAME} summary today`\n"
        f"- `@{BOT_NAME} summary @user 12h`\n"
        f"- `@{BOT_NAME} facts`\n"
        f"- `@{BOT_NAME} facts @user`\n"
        f"- `@{BOT_NAME} timeline`\n"
        f"- `@{BOT_NAME} timeline 10:30 11:00`\n"
        f"- `@{BOT_NAME} timeline 15/05 10:30 11:00`\n"
        f"- `@{BOT_NAME} reset`"
    )

def _help_chat_text() -> str:
    return (
        "**Chat commands**\n"
        f"- `@{BOT_NAME} <message>`: hỏi Teckie bình thường.\n"
        f"- `@{BOT_NAME} @user <message>`: hỏi với context về user được tag.\n"
        "- Trong channel bị exclude khỏi memory, Teckie vẫn trả lời nhưng không lưu conversation/facts."
    )

def _help_profile_text() -> str:
    return (
        "**Profile commands**\n"
        f"- `@{BOT_NAME} my profile`: xem/refresh profile của cậu từ message gần đây.\n"
        f"- `@{BOT_NAME} update my profile <context>`: sửa profile bằng context cậu đưa.\n"
        f"- `@{BOT_NAME} profile @user`: xem profile người khác; nếu chưa có thì onboard từ message gần đây.\n"
        f"- `@{BOT_NAME} profile opt out`: tắt profile; không ai xem được profile của cậu.\n"
        f"- `@{BOT_NAME} profile opt in`: bật profile lại.\n"
        f"- `@{BOT_NAME} delete my profile`: alias của opt out."
    )

def _help_summary_text() -> str:
    return (
        "**Summary commands**\n"
        f"- `@{BOT_NAME} summary 6h`: tóm tắt channel/thread trong 6 giờ gần nhất.\n"
        f"- `@{BOT_NAME} summary today`: tóm tắt hôm nay.\n"
        f"- `@{BOT_NAME} summary yesterday`: tóm tắt hôm qua.\n"
        f"- `@{BOT_NAME} summary @user`: tóm tắt user đó trong 24 giờ gần nhất.\n"
        f"- `@{BOT_NAME} summary @user 12h`: tóm tắt user đó trong 12 giờ.\n"
        "- Có thể dùng `hôm nay`, `hôm qua`, `6h`, `2d`."
    )

def _help_memory_text() -> str:
    return (
        "**Memory & privacy**\n"
        f"- `@{BOT_NAME} profile opt out`: tắt profile tracking/rendering.\n"
        f"- `@{BOT_NAME} profile opt in`: bật profile lại.\n"
        f"- `@{BOT_NAME} reset`: xoá conversation/facts của cậu với Teckie.\n"
        f"- `@{BOT_NAME} update my profile <context>`: sửa hoặc xoá persona facts bằng lời tự nhiên.\n"
        f"- Ví dụ: `@{BOT_NAME} update my profile đừng nhắc tới project phim riêng tư nữa`."
    )

def _help_other_text() -> str:
    return (
        "**Facts & timeline**\n"
        f"- `@{BOT_NAME} facts`: xem stored facts cũ của cậu.\n"
        f"- `@{BOT_NAME} facts @user`: xem facts của user được tag.\n"
        f"- `@{BOT_NAME} timeline`: timeline topic từ 500 message gần nhất.\n"
        f"- `@{BOT_NAME} timeline 10:30 11:00`: deep-dive hôm nay theo giờ.\n"
        f"- `@{BOT_NAME} timeline 15/05 10:30 11:00`: deep-dive theo ngày + giờ."
    )

def _is_memory_excluded_channel(channel) -> bool:
    if not MEMORY_EXCLUDE_CHANNELS_ENABLED:
        return False

    channel_ids = {
        str(getattr(channel, "id", "")),
        str(getattr(channel, "parent_id", "")),
    }
    if channel_ids & MEMORY_EXCLUDED_CHANNEL_IDS:
        return True

    names = {str(getattr(channel, "name", "")).lower()}
    parent = getattr(channel, "parent", None)
    if parent:
        names.add(str(getattr(parent, "name", "")).lower())
    return bool(names & MEMORY_EXCLUDED_CHANNEL_NAMES)

def _is_profile_refresh_request(content: str) -> bool:
    low = content.lower()
    return low in {"refresh my profile", "refresh profile"}

def _is_my_profile_request(content: str) -> bool:
    low = content.lower()
    return low in {"my profile", "profile me", "profile của tớ", "profile cua to", "profile của mình", "profile cua minh"}

def _is_manual_profile_update_request(content: str) -> bool:
    low = content.lower().strip()
    return low == "update my profile" or low.startswith("update my profile ")

def _profile_update_description(content: str) -> str:
    return content[len("update my profile"):].strip()

def _is_profile_delete_request(content: str) -> bool:
    low = content.lower()
    return low in {
        "stop tracking my profile",
        "delete my profile",
        "xoá profile của tớ",
        "xoa profile cua to",
        "xóa profile của tớ",
    }

def _is_profile_opt_out_request(content: str) -> bool:
    low = content.lower()
    return _is_profile_delete_request(content) or low in {
        "profile opt out",
        "opt out profile",
        "disable my profile",
        "turn off my profile",
        "tắt profile",
        "tat profile",
    }

def _is_profile_opt_in_request(content: str) -> bool:
    low = content.lower()
    return low in {
        "profile opt in",
        "opt in profile",
        "enable my profile",
        "turn on my profile",
        "bật profile",
        "bat profile",
    }

def _opt_out_own_profile(message) -> str:
    memory_store.opt_out_user_profile(message.guild.id, message.author.id, message.author.display_name)
    return "Xong. Profile của cậu đã tắt; Teckie sẽ không update hoặc hiển thị profile này nữa."

def _opt_in_own_profile(message) -> str:
    existing = memory_store.get_user_profile(message.guild.id, message.author.id)
    profile = normalize_profile(existing, message.author.id, message.author.display_name)
    profile["opted_out"] = False
    profile["display_name"] = message.author.display_name
    memory_store.save_user_profile(message.guild.id, message.author.id, profile)
    return f"Xong. Profile của cậu đã bật lại. Dùng `@{BOT_NAME} my profile` để refresh."

async def _handle_profile_command(message) -> str:
    other_mentions = [u for u in message.mentions if u != client.user and not u.bot]
    if other_mentions:
        target = other_mentions[0]
        profile = memory_store.get_user_profile(message.guild.id, target.id)
        if profile:
            profile = normalize_profile(profile, target.id, target.display_name)
            if profile.get("opted_out"):
                return f"{target.display_name} đã tắt profile."
            return await ai_service.render_profile_narrative(profile)
        return await _onboard_member_profile(message, target)

    return await _refresh_own_profile(message)

async def _onboard_member_profile(message, target) -> str:
    guild_id = message.guild.id
    profile = normalize_profile(None, target.id, target.display_name)
    print(f"[profile] onboarding guild={guild_id} target={target.id} requested_by={message.author.id}")

    messages = await _collect_profile_messages(message.guild, target, None, message.id)
    if messages:
        update = await ai_service.extract_profile_update(profile, messages)
        profile = merge_profile_update(profile, update)
        profile["last_checkpoint_id"] = str(messages[-1]["message_id"])
        print(f"[profile] onboarded guild={guild_id} target={target.id} messages={len(messages)}")
    else:
        print(f"[profile] onboarded empty guild={guild_id} target={target.id}")

    profile["display_name"] = target.display_name
    memory_store.save_user_profile(guild_id, target.id, profile)
    return await ai_service.render_profile_narrative(profile)

async def _refresh_own_profile(message) -> str:
    guild_id = message.guild.id
    user_id = message.author.id
    existing = memory_store.get_user_profile(guild_id, user_id)
    profile = normalize_profile(existing, user_id, message.author.display_name)
    if profile.get("opted_out"):
        return "Cậu đã opt out profile tracking rồi. Tớ không update profile nữa."

    messages = await _collect_profile_messages(message.guild, message.author, profile.get("last_checkpoint_id"), message.id)
    if not messages:
        memory_store.save_user_profile(guild_id, user_id, profile)
        return await ai_service.render_profile_narrative(profile)

    update = await ai_service.extract_profile_update(profile, messages)
    updated = merge_profile_update(profile, update)
    updated["last_checkpoint_id"] = str(messages[-1]["message_id"])
    updated["display_name"] = message.author.display_name
    memory_store.save_user_profile(guild_id, user_id, updated)

    if len(messages) >= PROFILE_REFRESH_BATCH_SIZE:
        print(
            f"[profile] reached batch limit guild={guild_id} user={user_id} "
            f"messages={len(messages)}"
        )
    return await ai_service.render_profile_narrative(updated)

async def _update_own_profile_from_description(message, description: str) -> str:
    if not description:
        return f"Dùng: `@{BOT_NAME} update my profile mình đang học finance và build RetroLab...`"

    guild_id = message.guild.id
    user_id = message.author.id
    existing = memory_store.get_user_profile(guild_id, user_id)
    profile = normalize_profile(existing, user_id, message.author.display_name)
    if profile.get("opted_out"):
        return "Cậu đã opt out profile tracking rồi. Tớ không update profile nữa."

    local_dt = message.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7)
    manual_message = {
        "message_id": str(message.id),
        "channel_id": message.channel.id,
        "timestamp": local_dt.strftime("%d/%m %H:%M"),
        "content": description[:PROFILE_MESSAGE_MAX_CHARS * 4],
    }
    update = await ai_service.extract_profile_update(profile, [manual_message])
    updated = merge_profile_update(profile, update)
    updated = apply_profile_redactions(updated, description)
    updated["display_name"] = message.author.display_name
    memory_store.save_user_profile(guild_id, user_id, updated)
    narrative = await ai_service.render_profile_narrative(updated)
    return narrative

async def _collect_profile_messages(guild, author, last_checkpoint_id: str | None, command_message_id: int) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    after = discord.Object(id=int(last_checkpoint_id)) if last_checkpoint_id else None

    for channel in getattr(guild, "text_channels", []):
        if _is_memory_excluded_channel(channel):
            continue
        if not channel.permissions_for(guild.me).read_message_history:
            continue
        limit = PROFILE_REFRESH_BATCH_SIZE if last_checkpoint_id else PROFILE_INITIAL_LOOKBACK_MESSAGES
        try:
            async for msg in channel.history(limit=limit, after=after, oldest_first=bool(after)):
                if msg.id == command_message_id or msg.author.id != author.id or msg.author.bot:
                    continue
                record = _message_to_profile_record(msg)
                if record:
                    candidates.append(record)
        except (discord.Forbidden, discord.HTTPException):
            continue

    candidates = sorted(candidates, key=lambda item: int(item["message_id"]))
    if not last_checkpoint_id and len(candidates) > PROFILE_INITIAL_LOOKBACK_MESSAGES:
        candidates = candidates[-PROFILE_INITIAL_LOOKBACK_MESSAGES:]
    return candidates[:PROFILE_REFRESH_BATCH_SIZE]

def _message_to_profile_record(msg) -> dict[str, Any] | None:
    content = (msg.content or "").strip()
    if not content:
        return None
    local_dt = msg.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7)
    return {
        "message_id": str(msg.id),
        "channel_id": msg.channel.id,
        "timestamp": local_dt.strftime("%d/%m %H:%M"),
        "content": content[:PROFILE_MESSAGE_MAX_CHARS],
    }

async def _summarize_current_chat(message, args_text: str) -> str:
    print(f"[summary] request guild={message.guild.id} channel={message.channel.id} author={message.author.id} args={args_text!r}")
    request = _parse_summary_request(message, args_text)
    if request.get("error"):
        print(f"[summary] rejected guild={message.guild.id} channel={message.channel.id} reason={request['error']}")
        return request["error"]

    scope_channel_id = _summary_scope_channel_id(message.channel)
    print(
        "[summary] parsed "
        f"scope_channel={scope_channel_id} "
        f"start={request['local_start'].strftime('%Y-%m-%d %H:%M')} "
        f"end={request['local_end'].strftime('%Y-%m-%d %H:%M')} "
        f"user_id={request.get('target_user_id') or 'all'}"
    )
    print("[summary] fetching discord history")
    messages = await _collect_summary_messages(
        message,
        request["start_dt"],
        request["end_dt"],
        request.get("target_user_id"),
    )
    print(f"[summary] fetched {len(messages)} matching non-bot messages")
    messages, trim_note = _trim_summary_messages(messages)
    if trim_note:
        print(f"[summary] trimmed input: {trim_note}; remaining={len(messages)}")

    if not messages:
        print("[summary] no matching messages")
        return "Không có message nào khớp với yêu cầu đó."

    print("[summary] saving canonical message records")
    memory_store.save_channel_messages(messages)

    start_at = int(request["start_dt"].timestamp())
    end_at = int(request["end_dt"].timestamp())
    print("[summary] loading previous summary blocks")
    context_blocks = memory_store.get_channel_summary_blocks(
        message.guild.id,
        scope_channel_id,
        start_at - SUMMARY_CONTEXT_LOOKBACK_DAYS * 24 * 60 * 60,
        start_at,
        request.get("target_user_id"),
        limit=SUMMARY_CONTEXT_BLOCK_LIMIT,
    )
    print(f"[summary] loaded {len(context_blocks)} previous summary blocks")

    context_summary = _format_summary_blocks_context(context_blocks)
    print("[summary] waiting for model summary")
    points = await ai_service.summarize_grounded_channel(context_summary, messages)
    print(f"[summary] model returned {len(points)} summary points")
    evidence_ids = _collect_evidence_ids(points, context_summary)
    print(f"[summary] resolving {len(evidence_ids)} evidence message ids")
    message_map = memory_store.get_channel_message_map(message.guild.id, evidence_ids)
    full_map = {str(m["message_id"]): m for m in messages}
    full_map.update(message_map)
    guild_member_links = {str(uid): f"<@{uid}>" for uid in member_names.get(message.guild.id, {})}
    reply = ai_service.render_grounded_summary(points, full_map, member_links=guild_member_links)

    points_json = json.dumps(points, ensure_ascii=False)
    print("[summary] saving summary block")
    memory_store.save_channel_summary_block(
        message.guild.id,
        scope_channel_id,
        start_at,
        end_at,
        request.get("target_user_id"),
        points_json,
        evidence_ids,
    )

    header = _summary_header(request, len(messages), trim_note)
    print(f"[summary] done guild={message.guild.id} channel={message.channel.id}")
    return f"{header}\n{reply}"

def _parse_summary_request(message, args_text: str) -> dict[str, Any]:
    args_text = _normalize_summary_args(args_text)
    tokens = args_text.split()
    if not tokens:
        return {"error": SUMMARY_USAGE}

    local_now = message.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7)
    start_dt = None
    end_dt = local_now
    target_user = None
    unrecognized = []

    mentions = [u for u in message.mentions if u != client.user and not u.bot]
    if mentions:
        target_user = mentions[0]

    for token in tokens:
        low = token.lower().strip()
        if re.fullmatch(r"<@!?\d+>", low):
            continue

        parsed_start, parsed_end = _parse_summary_time_token(low, local_now)
        if parsed_start and parsed_end:
            if start_dt is not None:
                return {"error": f"Chọn một mốc thời gian thôi. {SUMMARY_USAGE}"}
            start_dt, end_dt = parsed_start, parsed_end
            continue

        if low.isdigit() and len(low) >= 15:
            target_user = type("M", (), {
                "id": int(low),
                "display_name": member_names.get(message.guild.id, {}).get(int(low), low),
            })()
            continue

        unrecognized.append(token)

    if target_user is None and unrecognized:
        resolved = _resolve_names_from_text(" ".join(unrecognized), message.guild.id)
        if resolved:
            target_user = resolved[0]
            remaining = " ".join(unrecognized).lower()
            target_name = target_user.display_name.lower()
            if target_name in remaining:
                remaining = remaining.replace(target_name, "").strip()
            if remaining and not any(part in target_name for part in remaining.split()):
                # Keep parsing forgiving: unknown filler words are ignored after a name match.
                pass
        elif unrecognized:
            return {"error": f"Tớ không hiểu `{unrecognized[0]}`. {SUMMARY_USAGE}"}

    if start_dt is None and target_user is not None:
        start_dt = local_now - timedelta(hours=SUMMARY_DEFAULT_USER_HOURS)

    if start_dt is None:
        return {"error": SUMMARY_USAGE}

    hours = (end_dt - start_dt).total_seconds() / 3600
    if hours > SUMMARY_MAX_HOURS:
        return {"error": f"Tối đa {SUMMARY_MAX_HOURS}h thôi. Server ồn quá là cháy tiền."}

    return {
        "start_dt": start_dt.astimezone(timezone.utc),
        "end_dt": end_dt.astimezone(timezone.utc),
        "local_start": start_dt,
        "local_end": end_dt,
        "target_user_id": target_user.id if target_user else None,
        "target_user_name": target_user.display_name if target_user else "",
    }

def _normalize_summary_args(args_text: str) -> str:
    normalized = args_text
    replacements = {
        "hôm nay": "today",
        "hom nay": "today",
        "hôm qua": "yesterday",
        "hom qua": "yesterday",
    }
    for source, target in replacements.items():
        normalized = re.sub(source, target, normalized, flags=re.IGNORECASE)
    return normalized

def _parse_summary_time_token(token: str, local_now: datetime) -> tuple[datetime | None, datetime | None]:
    if token in {"today", "homnay", "hômnay", "nay"}:
        start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, local_now

    if token in {"yesterday", "homqua", "hômqua", "qua"}:
        start = (local_now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)

    match = re.fullmatch(r"(\d+)\s*([hd])", token)
    if not match:
        return None, None

    amount = int(match.group(1))
    unit = match.group(2)
    if amount <= 0:
        return None, None
    delta = timedelta(hours=amount) if unit == "h" else timedelta(days=amount)
    return local_now - delta, local_now

def _summary_scope_channel_id(channel) -> int:
    if isinstance(channel, discord.Thread) and channel.parent_id:
        return channel.id
    return channel.id

async def _collect_summary_messages(command_message, start_dt: datetime, end_dt: datetime, target_user_id: int | None) -> list[dict[str, Any]]:
    sources = [command_message.channel]
    records: list[dict[str, Any]] = []

    for source in sources:
        if _is_memory_excluded_channel(source):
            continue
        try:
            async for msg in source.history(limit=None, after=start_dt, before=end_dt, oldest_first=True):
                if msg.id == command_message.id:
                    continue
                if target_user_id is not None and msg.author.id != target_user_id:
                    continue
                record = _message_to_summary_record(msg)
                if record:
                    records.append(record)
        except (discord.Forbidden, discord.HTTPException):
            continue

    return _dedupe_messages(sorted(records, key=lambda item: int(item["message_id"])))

def _message_to_summary_record(msg) -> dict[str, Any] | None:
    if msg.author.bot:
        return None
    if _is_memory_excluded_channel(msg.channel):
        return None

    content = (msg.content or "").strip()
    attachments = [attachment.url for attachment in getattr(msg, "attachments", [])]
    if attachments:
        content = f"{content}\nAttachments: " + " ".join(attachments)
    if not content:
        return None

    channel = msg.channel
    is_thread = isinstance(channel, discord.Thread)
    local_dt = msg.created_at.replace(tzinfo=timezone.utc).astimezone(UTC7)
    reference_message_id = None
    if msg.reference and msg.reference.message_id:
        reference_message_id = str(msg.reference.message_id)

    return {
        "guild_id": msg.guild.id,
        "channel_id": channel.id,
        "parent_channel_id": channel.parent_id if is_thread else channel.id,
        "thread_id": channel.id if is_thread else None,
        "thread_name": channel.name if is_thread else "",
        "message_id": str(msg.id),
        "author_id": msg.author.id,
        "author_name": msg.author.display_name,
        "content": content,
        "created_at": int(msg.created_at.timestamp()),
        "timestamp": local_dt.strftime("%d/%m %H:%M"),
        "jump_url": msg.jump_url,
        "reference_message_id": reference_message_id,
    }

def _dedupe_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for message in messages:
        by_id[str(message["message_id"])] = message
    return sorted(by_id.values(), key=lambda item: int(item["message_id"]))

def _trim_summary_messages(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    original_count = len(messages)
    trimmed = messages[-SUMMARY_MAX_MESSAGES:]
    chars = 0
    kept_reversed = []
    for message in reversed(trimmed):
        chars += len(message.get("content", ""))
        if chars > SUMMARY_MAX_CHARS:
            break
        kept_reversed.append(message)
    kept = list(reversed(kept_reversed))

    notes = []
    if original_count > len(trimmed):
        notes.append(f"lấy {len(trimmed)} tin mới nhất trong {original_count} tin")
    if len(trimmed) > len(kept):
        notes.append(f"cắt theo giới hạn {SUMMARY_MAX_CHARS} ký tự")
    return kept, "; ".join(notes)

def _format_summary_blocks_context(blocks: list[dict[str, Any]]) -> str:
    if not blocks:
        return ""
    compact = []
    total_chars = 0
    for block in blocks:
        item = {
            "start_at": block["start_at"],
            "end_at": block["end_at"],
            "user_id": block["user_id"],
            "summary": _strip_discord_markdown_from_summary_json(block["summary_json"]),
            "evidence_message_ids": block["evidence_message_ids"],
        }
        item_chars = len(json.dumps(item, ensure_ascii=False))
        if compact and total_chars + item_chars > SUMMARY_CONTEXT_MAX_CHARS:
            break
        compact.append(item)
        total_chars += item_chars
    compact.reverse()
    return json.dumps({"previous_summary_blocks": compact}, ensure_ascii=False)

def _strip_discord_markdown_from_summary_json(summary_json: str) -> str:
    try:
        parsed = json.loads(summary_json)
    except json.JSONDecodeError:
        return _strip_discord_markdown(summary_json)

    def clean(value):
        if isinstance(value, dict):
            cleaned = {}
            for key, inner in value.items():
                if key == "formatting":
                    continue
                cleaned[key] = clean(inner)
            return cleaned
        if isinstance(value, list):
            return [clean(inner) for inner in value]
        if isinstance(value, str):
            return _strip_discord_markdown(value)
        return value

    return json.dumps(clean(parsed), ensure_ascii=False)

def _strip_discord_markdown(text: str) -> str:
    return discord_formatter.strip_discord_markdown(text)

def _summary_header(request: dict[str, Any], message_count: int, trim_note: str) -> str:
    local_start = request["local_start"].strftime("%d/%m %H:%M")
    local_end = request["local_end"].strftime("%d/%m %H:%M")
    who = f" của {request['target_user_name']}" if request.get("target_user_name") else ""
    note = f" ({trim_note})" if trim_note else ""
    return f"**Summary{who} từ {local_start} đến {local_end}** - {message_count} messages{note}"

def _collect_evidence_ids(points: list[dict], compacted_summary: str) -> list[str]:
    ids: set[str] = set()
    for point in points:
        for message_id in point.get("evidence_message_ids", []):
            ids.add(str(message_id))

    # Include IDs retained inside compacted memory so old citations can still resolve
    # even when the final model chooses a nested/older item as evidence.
    import json
    try:
        parsed = json.loads(compacted_summary) if compacted_summary else {}
    except json.JSONDecodeError:
        parsed = {}

    def walk(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                if key == "evidence_message_ids" and isinstance(inner, list):
                    ids.update(str(item) for item in inner)
                else:
                    walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    walk(parsed)
    return list(ids)

def _now() -> str:
    return datetime.now(UTC7).strftime("%Y-%m-%d %H:%M")

def _log_facts(guild: str, author: str, message: str, facts: list[str], about: str = ""):
    subject = f"about {about}" if about else "(self)"
    lines = [
        f"\n## {_now()} — {author} @ {guild} [{subject}]",
        f"**Message:** {message[:300]}",
        "**Facts saved:**",
        *[f"- {f}" for f in facts],
    ]
    _append(lines)

def _log_reset(guild: str, author: str):
    _append([f"\n## {_now()} — {author} @ {guild}", "**reset**"])


def _append(lines: list[str]):
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

async def _send_chunks(channel, content: str, limit: int = 1900) -> None:
    if len(content) <= limit:
        await channel.send(content, allowed_mentions=discord.AllowedMentions.none())
        return

    chunk = ""
    for line in content.splitlines():
        addition = line + "\n"
        if len(chunk) + len(addition) > limit:
            if chunk.strip():
                await channel.send(chunk.rstrip(), allowed_mentions=discord.AllowedMentions.none())
            chunk = addition
        else:
            chunk += addition

    if chunk.strip():
        await channel.send(chunk.rstrip(), allowed_mentions=discord.AllowedMentions.none())

if __name__ == "__main__":
    client.run(TOKEN)
