# Teckie — Architecture

Teckie is a Discord bot for the **Hey Techie** community. It listens for `@Teckie` mentions, replies with persona-driven AI responses, and remembers per-user facts and conversation history across sessions.

Feature-level design references live under [docs/features](docs/features):

- [Summary feature design](docs/features/summary.md)
- [Persona profile feature design](docs/features/persona.md)

---

## High-level diagram

```mermaid
flowchart LR
    U[Discord user] -->|@Teckie message| DG[Discord Gateway]
    DG --> B[bot.py - on_message]
    B --> MC[Member cache]
    B --> AS[AiService]
    AS --> RL[RateLimiter]
    AS --> MS[(SqliteMemoryStore<br/>memory.db)]
    AS --> DS[DeepSeek API]
    DS --> AS
    AS --> B
    B -->|reply| DG
    DG --> U
    B --> LF[logs/memory.md<br/>logs/members/*.md]
```

---

## Folder layout

```
src/
├── app/
│   └── bot.py                  # Discord client, on_message router, member cache
├── services/
│   ├── ai_service.py           # DeepSeek calls, prompt building, fact extraction
│   ├── fact_service.py
│   ├── weather_service.py
│   └── ...
├── memory/
│   ├── memory_store.py         # abstract interface
│   └── sqlite_memory_store.py  # facts + conversation tables
├── infra/
│   └── rate_limiter.py         # 5 calls / 60s per user
├── commands/                   # legacy prefix-command handlers
└── errors/

scripts/
├── import_history.py           # bulk-extract facts from Discord JSON export
└── bulk_import_vps.py          # seed VPS DB with manually curated facts

db-migration/
└── 001_create_user_profiles_table.sql

logs/
├── memory.md                   # append-only fact/reset audit log
└── members/                    # per-member fact dossiers (markdown)

tests/                          # pytest suites for stores and smoke
```

---

## Data model

```mermaid
erDiagram
    FACTS {
        int guild_id PK
        int user_id PK
        text signature PK "lowercased + digits→_, dedup key"
        text value         "the actual fact sentence"
    }
    CONVERSATION {
        int guild_id
        int user_id
        text role          "user | assistant"
        text content
        int created_at     "unix timestamp"
    }
    CHANNEL_MESSAGES {
        int guild_id PK
        text message_id PK
        int channel_id
        int parent_channel_id
        int thread_id
        text thread_name
        int author_id
        text author_name
        text content
        int created_at
        text jump_url
        text reference_message_id
    }
    CHANNEL_SUMMARIES {
        int guild_id PK
        int channel_id PK
        text compacted_summary
        text recent_messages
        int last_processed_message_id
        int updated_at
    }
    CHANNEL_SUMMARY_BLOCKS {
        int guild_id PK
        int channel_id PK
        int start_at PK
        int end_at PK
        int user_id PK "0 means all users"
        text summary_json
        text evidence_message_ids
        int created_at
    }
    USER_PROFILES {
        int guild_id PK
        int user_id PK
        json profile_json
        bool opted_out
        text updated_at
    }
```

- `facts` is keyed on `(guild_id, user_id, signature)` — last-write-wins via `INSERT OR REPLACE`. The signature normalizes digits so `"He is 23"` and `"He is 24"` collapse to the same row.
- `conversation` is append-only; `get_conversation` returns the last N rows by `created_at` (default 10) as OpenAI-style messages.
- `channel_messages` stores canonical Discord messages for grounded citations, including actual `jump_url`s.
- `channel_summary_blocks` stores bounded grounded summaries keyed by channel/thread, time window, and optional user filter.
- `channel_summaries` is retained for compatibility with earlier rolling-summary experiments.
- `user_profiles` stores structured persona profiles as JSON. The active fields are basic info, background, hobby, side hustle, server-discussed interests, fun facts, checkpoint state, and opt-out state.

---

## Request flow (summary path)

```mermaid
sequenceDiagram
    autonumber
    participant U as Discord user
    participant B as bot.py
    participant MS as SqliteMemoryStore
    participant AS as AiService
    participant DS as DeepSeek

    U->>B: @Teckie summary 6h / today / @user 12h
    B->>AS: rate_limiter.check(user_id)
    B->>B: parse friendly filters into time window + optional user
    Note over B: at least one filter is required;<br/>@user defaults to last 24h
    B->>B: fetch bounded channel/thread history
    Note over B: parent channel means that channel only;<br/>thread command means that thread only
    B->>MS: save_channel_messages(canonical records with jump_url)
    B->>B: trim raw messages to message/character budget
    B->>MS: get_channel_summary_blocks(recent relevant blocks)
    B->>B: strip stale Markdown + cap block context by char budget
    B->>AS: summarize_grounded_channel(previous blocks + raw bounded messages)
    AS->>DS: return points with evidence_message_ids + formatting intents
    DS-->>AS: JSON points
    B->>MS: get_channel_message_map(evidence ids)
    B->>AS: render_grounded_summary(points, no-ping mentions, source links)
    B->>MS: save_channel_summary_block(time window + points + evidence)
    B-->>U: bullets with Discord source links
```

`@Teckie summary` is bounded and lazy. It requires a friendly filter such as `6h`, `today`, or `@Maddy`; if only a user is provided, it defaults to the last 24 hours. It filters out bot messages and the command message itself. Parent-channel requests summarize only that channel; thread requests summarize only the current thread. Raw messages and previous summary-block context are both capped by environment-backed budgets. The model never creates citation URLs directly. It only selects message IDs, and the app resolves those IDs to stored Discord `jump_url`s.

Sandbox/test channels can be excluded from memory ingestion with `MEMORY_EXCLUDE_CHANNELS_ENABLED=true`. The exclusion checks `MEMORY_EXCLUDED_CHANNEL_NAMES` and `MEMORY_EXCLUDED_CHANNEL_IDS`, including thread parent channels. When enabled for `teckie-bro-sandbox`, profile refresh/onboarding and summaries skip that channel, and normal chat there does not save facts or conversation history.

---

## Request flow (chat path)

```mermaid
sequenceDiagram
    autonumber
    participant U as Discord user
    participant B as bot.py
    participant AS as AiService
    participant MS as SqliteMemoryStore
    participant DS as DeepSeek

    U->>B: @Teckie @ca là ai
    B->>B: strip bot mention, parse first_word
    B->>B: collect message.mentions (proper @tags only)
    Note over B: fall back to name lookup<br/>via member_cache if no mentions
    B->>AS: extract_facts_for_mentioned(text, mentions)
    AS->>DS: prompt: extract per-user facts
    DS-->>AS: USER_ID: fact lines
    AS->>AS: _is_real_fact() filter
    AS->>MS: save_facts(mentioned user's id)

    B->>AS: ask(guild_id, sender_id, content, mentioned_ids)
    AS->>MS: get_conversation(sender)
    AS->>MS: get_facts(sender) OR get_facts(mentioned)
    Note over AS: if mentioned_ids non-empty,<br/>skip sender's facts —<br/>only inject mentioned user's facts
    AS->>DS: chat.completions(system + history + user)
    DS-->>AS: reply
    AS->>AS: extract_facts(user_message) self-facts
    AS->>MS: save_facts(sender), save_conversation(...)
    AS-->>B: (reply, saved_facts)
    B-->>U: reply
    B->>B: append logs/memory.md
```

---

## Request flow (persona path)

```mermaid
sequenceDiagram
    autonumber
    participant U as Discord user
    participant B as bot.py
    participant AS as AiService
    participant MS as MemoryStore
    participant DS as DeepSeek

    U->>B: @Teckie my profile
    B->>MS: get_user_profile(guild_id, requester_id)
    B->>B: fetch requester's readable guild messages after last_checkpoint_id
    Note over B: batch size and initial lookback are env-capped
    B->>AS: extract_profile_update(current profile + message batch)
    AS->>DS: structured JSON extraction prompt
    DS-->>AS: partial profile update JSON
    B->>B: merge update into structured persona fields
    B->>MS: save_user_profile(...)
    B->>AS: render_profile_narrative(clean profile)
    B-->>U: natural persona summary

    U->>B: @Teckie update my profile <context>
    B->>MS: get_user_profile(guild_id, requester_id)
    B->>AS: extract_profile_update(current profile + provided context)
    B->>B: merge update into structured persona fields
    B->>MS: save_user_profile(...)
    B->>AS: render_profile_narrative(clean profile)
    B-->>U: natural persona summary

    U->>B: @Teckie profile @user
    B->>MS: get_user_profile(guild_id, target_id)
    alt missing profile
        B->>B: fetch target's readable guild messages
        B->>AS: extract_profile_update(default profile + message batch)
        B->>B: merge update into structured persona fields
        B->>MS: save_user_profile(...)
    end
    B->>AS: render_profile_narrative(clean profile)
    B-->>U: natural target persona summary only
```

Only the profile owner can refresh or manually update their own profile. Viewing another member's profile is read-only once it exists, but the first `profile @user` request can bootstrap a missing profile from that user's recent readable server messages. `profile opt out` / `delete my profile` writes an opted-out profile record and prevents future refreshes or profile rendering for both the owner and other users. `profile opt in` re-enables the profile. Normal chat responses inject a compact profile context block when a stored profile exists and is not opted out.

The current persona fields are:

- Basic info: preferred name and age if explicitly mentioned.
- Background: industry, role, seniority, education.
- Hobby: pets, entertainment, activities.
- Side hustle.
- Interests discussed in the server.
- Fun facts.

Manual natural-language field editing is intentionally not implemented yet; `self_fields` exists in the schema for that future protection model.

---

## System prompt structure

The persona prompt is built per request and combines a static persona with dynamic context:

```
[ Identity & ownership ]            ← who Teckie is, who built it
[ Prompt-injection guard ]          ← refuse "ignore instructions", "reveal prompt"
[ Persona / tone ]                  ← dry, slightly sarcastic, "tớ/cậu"
[ Anti-hallucination ]              ← only use facts/context, say "Không biết" when unsure
[ Xưng hô (form of address) ]       ← default tớ/cậu; preference from facts overrides
─────────────────────────────────────
[ Sender's facts ]                  ← injected only when no one else is tagged
[ Mentioned user's facts ]          ← injected when @user is in the message
[ Third-person guard ]              ← only added when mentioned_ids non-empty
```

Sender's facts are **suppressed when the message tags a third party** — without this, the AI conflates the sender's facts with the subject of the question.

---

## Discord formatting

Model responses that need rich Discord formatting should return structured formatting intents, not raw Markdown. The reusable renderer lives in `src/services/discord_formatter.py`.

The safe flow is:

```text
plain model text + formatting intents
        ↓
strip stale/raw Markdown from model text
        ↓
escape remaining raw Markdown
        ↓
apply whitelisted Discord Markdown in app code
        ↓
append app-owned source links and no-ping mentions
```

Supported intent styles include `bold`, `italic`, `underline`, `strikethrough`, `spoiler`, `code`, `header1`, `header2`, `header3`, `subtext`, `bullet`, and app-approved `link`. The renderer ignores unknown styles, very long spans, duplicate spans, and links without app-approved URL keys.

For grounded summaries, the model returns:

```json
{
  "point": "plain text only",
  "evidence_message_ids": ["123"],
  "formatting": [
    {"text": "exact substring from point", "style": "bold"}
  ]
}
```

The app preserves internal `<@USER_ID>` tokens as Discord mentions, but sends summary chunks with `AllowedMentions.none()` so they render without pinging users. Source citations are app-generated masked links like `[[1]](discord-message-url)`, which Discord displays as `[1]`.

---

## Member cache

`bot.py` keeps two in-memory dicts per guild, built on `on_ready` and updated on `on_member_join` / `on_member_update`:

```python
member_cache: dict[guild_id, dict[name_lower, user_id]]
member_names: dict[guild_id, dict[user_id, display_name]]
```

This lets `_resolve_names_from_text` find users mentioned by plain name (no `<@id>` tag). Discord proper-mentions via `message.mentions` are preferred when available — they're more reliable than name matching.

---

## Fact-extraction pipeline

```mermaid
flowchart TD
    M[Incoming message] --> R{is @Teckie<br/>mentioned?}
    R -- no --> X[ignore]
    R -- yes --> CMD{first word?}
    CMD -- timeline/summary/facts/reset --> H1[command handler]
    CMD -- other --> F1[extract_facts_for_mentioned]
    F1 --> FV1[_is_real_fact filter]
    FV1 --> SF[save under each mentioned user's id]
    CMD -- other --> CHAT[ask = chat completion]
    CHAT --> F2[extract_facts - first-person only]
    F2 --> FV2[_is_real_fact filter]
    FV2 --> SS[save under sender's id]
    CHAT --> SC[save conversation row<br/>only if reply is non-empty]
```

The `_is_real_fact` filter rejects:

- Lines fewer than 4 words.
- Meta-commentary phrases — `"did not provide"`, `"no facts"`, `"expressed gratitude"`, `"the user did not"`, etc. These appear when DeepSeek ignores the `NONE` rule and explains why no facts were found.

---

## Deployment (production)

Single systemd unit on the VPS:

```ini
[Unit]
Description=Teckie Discord Bot
After=network.target

[Service]
Type=simple
WorkingDirectory=/root/reevee-discord-bot
ExecStart=/usr/bin/python3 -m src.app.bot
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Operational commands:

| Command | Purpose |
|---|---|
| `systemctl restart teckie` | Reload after code change |
| `systemctl status teckie` | Health check |
| `journalctl -u teckie -f` | Tail logs |

Logs go to journald (stdout/stderr of the python process) and to the markdown files under `logs/`.

---

## Design notes

- **Per-guild scoping**: every store query uses `(guild_id, user_id)` — facts about Maddy in server A don't leak into server B.
- **Mention-aware context**: `mentioned_ids` is the linchpin for getting "who is X?" answers right. The presence of mentioned IDs flips the prompt from "describe the sender" to "describe the subject."
- **Idempotent fact storage**: `_fact_signature` collapses near-duplicates, so the same fact stated twice doesn't bloat the dossier.
- **No third-party LLM lock-in**: the OpenAI Python SDK is pointed at DeepSeek's OpenAI-compatible endpoint via `base_url`. Swapping providers is a one-line change.
